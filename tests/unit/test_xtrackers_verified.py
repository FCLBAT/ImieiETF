"""Fixture DWS reali del 19/09/2026: fisico, swap e Scalable ibrido."""
import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import copy
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

from app.analytics.aggregation import analyse
from app.database.store import Store
from app.emittente.pagina_xtrackers import API_PRODUCT, breakdown, metadata
from app.emittente.modelli import RIF_INDICE, RIF_FONDO
from app.emittente.report import render_published
from app.models.core import (
    BasketKind, ETFMetadata, FetchStatus, Holding, HoldingsSnapshot,
    Portfolio, PortfolioPosition, ReplicationMethod,
)
from app.networking.http import HttpResponse
from app.providers.resolver import Resolver
from app.providers.xtrackers import XtrackersProvider

FIX = Path(__file__).resolve().parents[1] / "fixtures"
HYBRID = "LU2903252349"
PHYSICAL = "IE00BJ0KDQ92"
SWAP = "LU0274210672"


def product(kind):
    return json.loads((FIX / f"xtrackers_{kind}_metadata.json").read_text(encoding="utf-8"))


def response(url, content):
    return HttpResponse(url, 200, content, "application/json", {}, 0)


class TestDwsVerified(unittest.TestCase):
    def test_replication_and_identity_for_three_real_products(self):
        for kind, isin, expected in (("hybrid", HYBRID, ReplicationMethod.HYBRID),
                                     ("physical", PHYSICAL, ReplicationMethod.PHYSICAL),
                                     ("swap", SWAP, ReplicationMethod.SYNTHETIC)):
            with self.subTest(kind=kind):
                meta = metadata(product(kind), isin)
                self.assertEqual(meta.replication, expected)
                self.assertEqual(meta.currency, "USD")
                self.assertTrue(meta.name)

    def test_wrong_isin_is_rejected(self):
        with self.assertRaises(ValueError):
            metadata(product("physical"), HYBRID)

    def test_hybrid_index_data_is_separate_and_dated(self):
        data = product("hybrid")
        rip = breakdown(data, metadata(data, HYBRID))
        self.assertEqual(rip.riferimento, RIF_INDICE)
        self.assertEqual(rip.data, date(2026, 6, 30))
        self.assertFalse(rip.completa)
        self.assertFalse(rip.confrontabile_col_fondo)
        us = next(x for x in rip.paesi if x.etichetta_fonte == "United States")
        self.assertAlmostEqual(us.percentuale, 62.80722928735908)
        self.assertAlmostEqual(rip.componenti[0].percentuale, 4.451523011305198)
        self.assertAlmostEqual(sum(x.percentuale for x in rip.paesi), 100)
        self.assertIn("30/06/2026", render_published({HYBRID: rip}))
        self.assertIn("indice", render_published({HYBRID: rip}))

    def test_physical_breakdown_is_fund_data(self):
        data = product("physical")
        rip = breakdown(data, metadata(data, PHYSICAL))
        self.assertEqual(rip.riferimento, RIF_FONDO)
        self.assertEqual(rip.data, date(2026, 9, 17))

    # Dalla 1.11.0 le posizioni Xtrackers arrivano solo dal file scaricato
    # dall'utente con il browser (robots.txt di DWS): stessi file veri di prima,
    # letti dall'import manuale.
    def importa(self, kind="hybrid", replica=None, nome=None, data=None):
        from app.providers.manual import importa_file_xtrackers
        isin = {"hybrid": HYBRID, "physical": PHYSICAL, "swap": SWAP}[kind]
        path = FIX / ("xtrackers_constituent.xlsx" if kind == "physical"
                      else "xtrackers_hybrid_constituent.xlsx")
        meta = ETFMetadata(isin, name=nome, replication=replica or ReplicationMethod.UNKNOWN)
        return importa_file_xtrackers(isin, path, holdings_date=data, meta=meta), isin

    def test_real_hybrid_is_not_a_full_physical_portfolio(self):
        snap, isin = self.importa("hybrid", ReplicationMethod.HYBRID,
                                  data=date(2026, 9, 17))
        self.assertEqual(snap.status, FetchStatus.MANUAL)
        self.assertEqual(snap.n_holdings, 749)
        self.assertTrue(any("HONG KONG DOLLAR" in note for note in snap.warnings))
        self.assertAlmostEqual(snap.sum_weights, 100, places=4)
        self.assertEqual(snap.holdings_date, date(2026, 9, 17))
        self.assertEqual(snap.basket_kind, BasketKind.HYBRID_BASKET)
        self.assertFalse(snap.lookthrough_reliable())
        result = analyse(Portfolio([PortfolioPosition(isin, 1000)]), {isin: snap})
        self.assertEqual(result.excluded_value, 1000)
        self.assertEqual(result.companies, [])

    def test_undeclared_replication_on_global_index_is_excluded(self):
        """Senza la scheda DWS la replica può non essere nota: il paniere ibrido
        di un indice globale con pochi titoli USA resta escluso (sostitutivo)."""
        snap, _isin = self.importa("hybrid", nome="Scalable MSCI AC World Xtrackers UCITS ETF 1C")
        self.assertEqual(snap.replication, ReplicationMethod.UNKNOWN)
        self.assertEqual(snap.basket_kind, BasketKind.SUBSTITUTE_BASKET)
        self.assertFalse(snap.lookthrough_reliable())

    def test_swap_in_the_official_name_means_synthetic(self):
        snap, _isin = self.importa("swap", nome="Xtrackers MSCI World Swap UCITS ETF 1C")
        self.assertEqual(snap.replication, ReplicationMethod.SYNTHETIC)
        self.assertEqual(snap.basket_kind, BasketKind.SUBSTITUTE_BASKET)

    def test_export_date_is_used_only_with_an_explicit_warning(self):
        """Il file non scrive la data delle posizioni: senza una data scelta
        dall'utente si usa quella di esportazione (nome del foglio), detta."""
        snap, _isin = self.importa("hybrid", ReplicationMethod.HYBRID)
        self.assertEqual(snap.holdings_date, date(2026, 9, 19))
        self.assertTrue(any("data di esportazione" in w for w in snap.warnings))
        snap, _isin = self.importa("hybrid", ReplicationMethod.HYBRID, data=date(2026, 9, 18))
        self.assertEqual(snap.holdings_date, date(2026, 9, 18))
        self.assertFalse(any("data di esportazione" in w for w in snap.warnings))

    def test_refresh_never_downloads_and_keeps_the_last_data(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"ETFPA_DATA_DIR": tmp}):
            store = Store(Path(tmp) / "cache.db")
            try:
                http = Mock()
                resolver = Resolver(http, store)
                meta = ETFMetadata(PHYSICAL, name="Xtrackers MSCI World UCITS ETF 1C",
                                   provider="Xtrackers / DWS", provider_key=PHYSICAL,
                                   replication=ReplicationMethod.PHYSICAL)
                store.save_metadata(meta)
                out = resolver.refresh(PortfolioPosition(PHYSICAL, 1000))
                self.assertEqual(out.status, FetchStatus.NOT_SUPPORTED)
                self.assertIn("robots.txt", out.message)
                self.assertIn("Import manuale", out.message)
                # dati scaricati da una versione precedente: restano, con la data
                store.save_snapshot(HoldingsSnapshot(
                    PHYSICAL, [Holding(PHYSICAL, "NVIDIA", 100)],
                    holdings_date=date(2026, 12, 4), provider="Xtrackers / DWS",
                    basket_kind=BasketKind.PORTFOLIO, replication=ReplicationMethod.PHYSICAL,
                    method="DWS v2", file_hash="x"))
                out = resolver.refresh(PortfolioPosition(PHYSICAL, 1000))
                self.assertEqual(out.status, FetchStatus.CACHED_STALE)
                self.assertIn("04/12/2026", out.message)
                self.assertIsNotNone(out.snapshot)
                http.get.assert_not_called()
                http.request.assert_not_called()
            finally:
                store.close()

    def test_get_holdings_makes_no_request(self):
        http = Mock()
        snap = XtrackersProvider(http).get_holdings(
            ETFMetadata(HYBRID, replication=ReplicationMethod.PHYSICAL))
        self.assertNotEqual(snap.status, FetchStatus.OK)
        self.assertFalse(snap.lookthrough_reliable())
        http.get.assert_not_called()

    def test_replication_correction_survives_file_failure_and_offline_reload(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"ETFPA_DATA_DIR": tmp}):
            store = Store(Path(tmp) / "cache.db")
            try:
                cached = HoldingsSnapshot(HYBRID, [Holding(HYBRID, "ASML", 100)],
                    holdings_date=date(2026, 9, 17), provider="Xtrackers / DWS",
                    basket_kind=BasketKind.PORTFOLIO, replication=ReplicationMethod.PHYSICAL,
                    method="DWS v2: precedente", file_hash="same")
                store.save_snapshot(cached)
                resolver = Resolver(Mock(), store)
                meta = metadata(product("hybrid"), HYBRID)
                resolver.resolve = Mock(return_value=meta)
                provider = Mock(key="xtrackers")
                provider.get_holdings.return_value = HoldingsSnapshot(HYBRID, status=FetchStatus.FAILED)
                resolver.provider_for = Mock(return_value=provider)
                out = resolver.refresh(PortfolioPosition(HYBRID, 1000))
                self.assertFalse(out.snapshot.lookthrough_reliable())
                self.assertFalse(resolver.load_from_cache(HYBRID).snapshot.lookthrough_reliable())
            finally:
                store.close()

    def test_percentage_scale_change_is_rejected(self):
        data = product("hybrid")
        data["pdpResult"]["pageSections"]["indexPortfolio"]["charts"]["cards"][0]["data"][0]["weighting"] = 4.45
        with self.assertRaises(ValueError):
            breakdown(data, metadata(data, HYBRID))

    def test_legacy_cache_is_preserved_but_not_used_as_exposure(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"ETFPA_DATA_DIR": tmp}):
            path = Path(tmp) / "cache.db"
            store = Store(path)
            old = HoldingsSnapshot(HYBRID, [Holding(HYBRID, "ASML", 100)],
                                   holdings_date=date(2026, 9, 19),
                                   provider="Xtrackers / DWS", basket_kind=BasketKind.PORTFOLIO)
            store.save_snapshot(old)
            store.conn.execute("UPDATE schema_info SET value='3' WHERE key='version'")
            store.conn.commit()
            store.close()
            store = Store(path)
            try:
                cached = store.latest_snapshot(HYBRID)
                self.assertIsNone(cached.holdings_date)
                self.assertFalse(cached.lookthrough_reliable())
                self.assertEqual(cached.n_holdings, 1)
                fresh = copy.deepcopy(old)
                fresh.holdings_date = date(2026, 9, 17)
                fresh.basket_kind = BasketKind.HYBRID_BASKET
                fresh.replication = ReplicationMethod.HYBRID
                fresh.method = "DWS v2: verificato"
                store.save_snapshot(fresh)
                self.assertEqual(store.latest_snapshot(HYBRID).holdings_date, date(2026, 9, 17))
            finally:
                store.close()
