"""Regressioni su stato, export e dati non utilizzabili; nessuna rete."""
import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import csv
import argparse
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app.analytics.aggregation import ETFReport, analyse
from app.data_quality.validation import validate_snapshot
from app.models.core import (
    AssetType, BasketKind, FetchStatus, Holding, HoldingsSnapshot,
    Portfolio, PortfolioPosition,
)
from app.providers.resolver import Resolver, RefreshOutcome
from app.service import AppService
from app.utils.parsing import parse_number


def snapshot(weight=100.0, **kwargs):
    return HoldingsSnapshot(
        etf_isin="ETF", basket_kind=BasketKind.PORTFOLIO,
        holdings=[Holding("ETF", "Company", weight, asset_type=AssetType.EQUITY,
                          security_isin="SEC", country_normalized="Italy",
                          sector_normalized="Industrials")], **kwargs)


class TestRegressions(unittest.TestCase):
    def test_invalid_portfolio_amounts_are_rejected(self):
        for amount in (float("nan"), float("inf"), -1):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                Portfolio.from_dict({"positions": [{"isin": "ETF", "amount": amount}]})

    def test_invalid_update_preserves_current_position(self):
        svc = self.service()
        with self.assertRaises(ValueError):
            svc.add_position("ETF", float("nan"))
        self.assertEqual(svc.portfolio.total_amount, 100)

    def test_cli_rejects_invalid_input(self):
        from app.cli import _parse_add
        for spec in ("bad=10", "IE00B4L5Y983=nan", "IE00B4L5Y983=-1",
                     "IE00B4L5Y983=abc"):
            with self.subTest(spec=spec), self.assertRaises(argparse.ArgumentTypeError):
                _parse_add(spec)

    def service(self):
        svc = AppService(store=Mock(), http=Mock())
        svc.add_position("ETF", 100)
        svc.snapshots["ETF"] = snapshot()
        self.addCleanup(svc.close)
        return svc

    def test_nonfinite_numbers_are_missing(self):
        for value in (float("inf"), float("-inf"), float("nan"), "1e999"):
            with self.subTest(value=value):
                self.assertIsNone(parse_number(value))

    def test_invalid_weight_rejects_entire_snapshot(self):
        for value in (float("nan"), float("inf"), None, "bad"):
            with self.subTest(value=value):
                snap = snapshot(value)
                snap.holdings.append(Holding("ETF", "Valid", 100))
                self.assertFalse(validate_snapshot(snap).ok)

    def test_suspect_and_failed_snapshots_are_excluded(self):
        for status in (FetchStatus.SUSPECT, FetchStatus.FAILED):
            result = analyse(Portfolio([PortfolioPosition("ETF", 100)]),
                             {"ETF": snapshot(status=status)})
            self.assertEqual(result.excluded_value, 100)
            self.assertEqual(result.companies, [])

    def test_manual_invalid_snapshot_keeps_suspect_status(self):
        resolver = Resolver(store=Mock(), http=Mock())
        with patch("app.providers.manual.ManualProvider.import_file",
                   return_value=snapshot(500)):
            out = resolver.import_manual("ETF", "unused.csv")
        self.assertEqual(out.snapshot.status, FetchStatus.SUSPECT)
        self.assertFalse(out.snapshot.lookthrough_reliable())
        resolver.store.save_snapshot.assert_not_called()

    def test_analysis_does_not_mutate_previous_reports(self):
        svc = self.service()
        rep = ETFReport("ETF", "ETF", None, 0, None, None, None, None,
                        warnings=["Warning from refresh"])
        svc.reports["ETF"] = rep
        first = svc.analyse()
        svc.add_position("ETF", 200)
        second = svc.analyse()
        self.assertEqual(first.etfs[0].amount, 100)
        self.assertEqual(second.etfs[0].amount, 200)
        self.assertEqual(rep.amount, 0)
        self.assertIn("Warning from refresh", second.etfs[0].warnings)

    def test_export_after_amount_change_uses_new_analysis(self):
        svc = self.service()
        svc.analyse()
        svc.add_position("ETF", 200)
        with tempfile.TemporaryDirectory() as tmp:
            svc.export_csv(tmp)
            with (Path(tmp) / "companies.csv").open(encoding="utf-8-sig") as stream:
                row = next(csv.DictReader(stream, delimiter=";"))
            # dalla 1.7.0 i CSV hanno la virgola decimale (Excel italiano)
            from app.exporters.celle import numero_da_csv
            self.assertEqual(numero_da_csv(row["exposure_eur"]), 200)
            self.assertEqual(row["exposure_eur"], "200,00")

    def test_replace_portfolio_discards_old_data(self):
        svc = self.service()
        svc.analyse()
        svc.ripartizioni["ETF"] = object()
        svc.set_portfolio(Portfolio())
        self.assertIsNone(svc.last_result)
        self.assertFalse(svc.snapshots)
        self.assertFalse(svc.ripartizioni)

    def test_refresh_invalidates_analysis(self):
        svc = self.service()
        svc.analyse()
        svc._store_outcome(RefreshOutcome("ETF", None, snapshot(50), FetchStatus.OK, "OK"))
        self.assertIsNone(svc.last_result)

    def test_security_counts_unique_etfs(self):
        snap = snapshot(50)
        snap.holdings.append(snap.holdings[0])
        result = analyse(Portfolio([PortfolioPosition("ETF", 100)]), {"ETF": snap})
        self.assertEqual(result.securities[0].etf_count, 1)
        self.assertEqual(result.securities[0].exposure, 100)

    def test_missing_sedol_only_rows_trigger_enrichment(self):
        svc = self.service()
        holding = svc.snapshots["ETF"].holdings[0]
        holding.security_isin = None
        holding.sedol = "1234567"
        holding.country_normalized = None
        self.assertEqual(svc._righe_incomplete(), 1)

    def test_bond_without_sector_does_not_trigger_downloads(self):
        svc = self.service()
        holding = svc.snapshots["ETF"].holdings[0]
        holding.asset_type = AssetType.BOND
        holding.sector_normalized = None
        # Dalla 1.4.0 per un'obbligazione conta la CATEGORIA dell'emittente
        # (Stato, banca, impresa...), non il settore GICS che non esiste.
        holding.bond_sector = "government"
        self.assertEqual(svc._righe_incomplete(), 0)
        holding.bond_sector = None
        holding.sector_raw = "Other"      # la fonte la dichiara: nessun download
        self.assertEqual(svc._righe_incomplete(), 0)
        holding.sector_raw = None         # la fonte tace (UBS, SPDR): si completa
        self.assertEqual(svc._righe_incomplete(), 1)

    def test_reference_downloads_stop_when_all_rows_complete(self):
        svc = self.service()
        svc.snapshots["ETF"].holdings[0].country_normalized = None
        svc.resolver.refresh = Mock(return_value=RefreshOutcome(
            "REF", None, snapshot(), FetchStatus.OK, "OK"))
        def complete(snap, store):
            if svc.resolver.refresh.called:
                snap.holdings[0].country_normalized = "Italy"
        with patch("app.analytics.anagrafica.completa", side_effect=complete):
            self.assertEqual(svc.completa_dati_mancanti(), 0)
        self.assertEqual(svc.resolver.refresh.call_count, 1)
