"""Test di cache SQLite, refresh intelligente, validazione e dati vecchi."""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import tempfile
import unittest
from datetime import date, datetime

from app.config import SETTINGS
from app.data_quality.validation import (
    classify_basket, is_suspicious_vs_cache, validate_snapshot,
)
from app.models.core import (
    AssetType, BasketKind, ETFMetadata, FetchStatus, Holding, HoldingsSnapshot,
    ReplicationMethod, SourceType,
)


def _tmpdir():
    d = tempfile.mkdtemp()
    os.environ["ETFPA_DATA_DIR"] = d
    return d


def H(name, w, isin=None, at=AssetType.EQUITY):
    return Holding(etf_isin="X", name=name, weight=w, security_isin=isin, asset_type=at)


def mk(holdings, d=date(2026, 9, 10), **kw):
    return HoldingsSnapshot(etf_isin="IE00B4L5Y983", holdings=holdings,
                            holdings_date=d, download_timestamp=datetime.now(), **kw)


class TestValidazione(unittest.TestCase):
    def test_dataset_valido(self):
        s = mk([H(f"S{i}", 1.0, None) for i in range(100)])
        r = validate_snapshot(s, today=date(2026, 9, 12))
        self.assertTrue(r.ok)
        self.assertEqual(r.errors, [])

    def test_dataset_vuoto(self):
        r = validate_snapshot(mk([]), today=date(2026, 9, 12))
        self.assertFalse(r.ok)

    def test_somma_pesi_impossibile(self):
        r = validate_snapshot(mk([H("A", 500.0)]), today=date(2026, 9, 12))
        self.assertFalse(r.ok)

    def test_data_nel_futuro(self):
        s = mk([H(f"S{i}", 1.0) for i in range(100)], d=date(2027, 1, 1))
        r = validate_snapshot(s, today=date(2026, 9, 12))
        self.assertFalse(r.ok)

    def test_isin_non_corrispondente(self):
        s = mk([H(f"S{i}", 1.0) for i in range(100)])
        r = validate_snapshot(s, today=date(2026, 9, 12), expected_isin="IE00XXXXXXX1")
        self.assertFalse(r.ok)

    def test_somma_pesi_bassa_e_solo_warning(self):
        s = mk([H("A", 30.0), H("B", 20.0)])
        r = validate_snapshot(s, today=date(2026, 9, 12))
        self.assertTrue(r.ok)
        self.assertTrue(any("bassa" in w for w in r.warnings))

    def test_data_mancante_e_warning(self):
        s = mk([H(f"S{i}", 1.0) for i in range(100)], d=None)
        r = validate_snapshot(s, today=date(2026, 9, 12))
        self.assertTrue(r.ok)
        self.assertTrue(any("Data" in w for w in r.warnings))


class TestClassificazionePaniere(unittest.TestCase):
    def test_replica_fisica_dichiarata(self):
        s = mk([H(f"S{i}", 1.0) for i in range(100)])
        kind, _ = classify_basket(s, ReplicationMethod.PHYSICAL)
        self.assertEqual(kind, BasketKind.PORTFOLIO)

    def test_replica_sintetica_dichiarata(self):
        s = mk([H(f"S{i}", 1.0) for i in range(100)])
        kind, notes = classify_basket(s, ReplicationMethod.SYNTHETIC)
        self.assertEqual(kind, BasketKind.SUBSTITUTE_BASKET)
        self.assertTrue(any("sintetica" in n for n in notes))

    def test_swap_dominante_rilevato_anche_senza_dichiarazione(self):
        s = mk([H("TRS", 95.0, at=AssetType.SWAP), H("A", 5.0)])
        kind, notes = classify_basket(s, ReplicationMethod.UNKNOWN)
        self.assertEqual(kind, BasketKind.UNKNOWN)
        self.assertTrue(any("swap" in n.lower() for n in notes))

    def test_tipo_non_dichiarato_resta_titolo(self):
        s = mk([H(f"S{i}", 1.0, at=AssetType.UNKNOWN) for i in range(100)])
        kind, _ = classify_basket(s, ReplicationMethod.UNKNOWN)
        self.assertEqual(kind, BasketKind.PORTFOLIO)


class TestDatasetSospetto(unittest.TestCase):
    def test_crollo_numero_holdings(self):
        cached = mk([H(f"S{i}", 1.0) for i in range(100)])
        nuovo = mk([H(f"S{i}", 1.0) for i in range(10)])
        self.assertTrue(is_suspicious_vs_cache(nuovo, cached))

    def test_data_piu_vecchia(self):
        cached = mk([H(f"S{i}", 1.0) for i in range(100)], d=date(2026, 9, 10))
        nuovo = mk([H(f"S{i}", 1.0) for i in range(100)], d=date(2026, 8, 1))
        self.assertTrue(is_suspicious_vs_cache(nuovo, cached))

    def test_dataset_normale_non_sospetto(self):
        cached = mk([H(f"S{i}", 1.0) for i in range(100)], d=date(2026, 9, 9))
        nuovo = mk([H(f"S{i}", 1.0) for i in range(101)], d=date(2026, 9, 10))
        self.assertEqual(is_suspicious_vs_cache(nuovo, cached), [])


class TestCacheSQLite(unittest.TestCase):
    def setUp(self):
        _tmpdir()
        from app.database.store import Store
        self.store = Store()

    def test_salva_e_rilegge_metadati(self):
        m = ETFMetadata(isin="IE00B4L5Y983", name="iShares Core MSCI World",
                        provider="iShares / BlackRock", provider_key="251882",
                        replication=ReplicationMethod.PHYSICAL)
        self.store.save_metadata(m)
        got = self.store.get_metadata("IE00B4L5Y983")
        self.assertEqual(got.name, m.name)
        self.assertEqual(got.provider_key, "251882")
        self.assertEqual(got.replication, ReplicationMethod.PHYSICAL)

    def test_salva_e_rilegge_snapshot(self):
        s = mk([H("NVIDIA", 5.53, "US67066G1040")], source_type=SourceType.OFFICIAL_JSON,
               provider="iShares", file_hash="abc", basket_kind=BasketKind.PORTFOLIO)
        self.store.save_snapshot(s)
        got = self.store.latest_snapshot("IE00B4L5Y983")
        self.assertEqual(got.n_holdings, 1)
        self.assertEqual(got.holdings[0].security_isin, "US67066G1040")
        self.assertEqual(got.holdings_date, date(2026, 9, 10))
        self.assertEqual(got.source_type, SourceType.OFFICIAL_JSON)

    def test_riconosce_snapshot_gia_presente(self):
        s = mk([H("A", 1.0)], file_hash="hash1")
        self.store.save_snapshot(s)
        self.assertTrue(self.store.has_snapshot("IE00B4L5Y983", date(2026, 9, 10), "hash1"))
        self.assertFalse(self.store.has_snapshot("IE00B4L5Y983", date(2026, 9, 11), "hash1"))

    def test_tiene_solo_la_versione_piu_recente(self):
        # Dalla 1.3.2 (richiesta dell'utente): i dati superati per lo stesso
        # ISIN si cancellano da soli, niente piu' cronologia di 8 versioni.
        self.store.save_snapshot(mk([H("A", 1.0)], d=date(2026, 9, 9), file_hash="h1"))
        self.store.save_snapshot(mk([H("A", 1.0), H("B", 1.0)],
                                    d=date(2026, 9, 10), file_hash="h2"))
        got = self.store.latest_snapshot("IE00B4L5Y983")
        self.assertEqual(got.holdings_date, date(2026, 9, 10))
        self.assertEqual(got.n_holdings, 2)
        self.assertEqual(self.store.snapshot_dates("IE00B4L5Y983"), ["2026-09-10"])

    def test_indice_provider(self):
        self.store.save_provider_index("ishares", [
            {"isin": "IE00B4L5Y983", "provider_key": "251882", "name": "X",
             "ticker": "SWDA", "payload": {"a": 1}}])
        rec = self.store.lookup_provider_index("IE00B4L5Y983", "ishares")
        self.assertEqual(rec["provider_key"], "251882")
        self.assertEqual(rec["payload"]["a"], 1)
        self.assertIsNotNone(self.store.provider_index_age_hours("ishares"))

    def test_salva_file_raw(self):
        p = self.store.save_raw("IE00B4L5Y983", "ishares", date(2026, 9, 10),
                                b"contenuto", "csv")
        self.assertIsNotNone(p)
        self.assertTrue(str(p).endswith("2026-09-10.csv"))


class TestFreschezza(unittest.TestCase):
    def test_soglie(self):
        f = SETTINGS.freshness
        self.assertEqual(f.level(0), "green")
        self.assertEqual(f.level(f.green_max_days), "green")
        self.assertEqual(f.level(f.green_max_days + 1), "yellow")
        self.assertEqual(f.level(f.yellow_max_days + 1), "red")
        self.assertEqual(f.level(None), "unknown")

    def test_eta_dati(self):
        s = mk([H("A", 1.0)], d=date(2026, 8, 2))
        self.assertEqual(s.age_days(date(2026, 9, 12)), 41)


class TestRefreshDecisionale(unittest.TestCase):
    """Il refresh deve usare la cache solo se non ci sono dati piu' recenti."""

    def setUp(self):
        _tmpdir()
        from app.database.store import Store
        from app.networking.http import HttpClient
        from app.providers.resolver import Resolver
        self.store = Store()
        self.resolver = Resolver(HttpClient(), self.store)

    def _fake_provider(self, snap_to_return, display="FakeProv"):
        from app.providers.base import ETFProvider, SourceCandidate

        class Fake(ETFProvider):
            key = "fake"
            display_name = display
            verified = True

            def resolve_etf(self, isin, hint=None):
                return ETFMetadata(isin=isin, name="Fake ETF", provider=display,
                                   provider_key="k")

            def discover_holdings_source(self, meta):
                return [SourceCandidate("http://fake", SourceType.OFFICIAL_JSON, "fake")]

            def fetch_and_parse(self, meta, cand):
                return snap_to_return

        return Fake(self.resolver.http, self.store)

    def test_scarica_se_online_piu_recente(self):
        from app.models.core import PortfolioPosition
        vecchio = mk([H(f"S{i}", 1.0) for i in range(100)], d=date(2026, 9, 9),
                     file_hash="h1", basket_kind=BasketKind.PORTFOLIO)
        self.store.save_snapshot(vecchio)
        nuovo = mk([H(f"S{i}", 1.0) for i in range(100)], d=date(2026, 9, 11),
                   file_hash="h2", basket_kind=BasketKind.PORTFOLIO)
        self.resolver.providers = [self._fake_provider(nuovo)]
        out = self.resolver.refresh(PortfolioPosition("IE00B4L5Y983", 1000),
                                    today=date(2026, 9, 12))
        self.assertEqual(out.status, FetchStatus.OK)
        self.assertFalse(out.used_cache)
        self.assertEqual(out.snapshot.holdings_date, date(2026, 9, 11))

    def test_mantiene_cache_se_contenuto_identico(self):
        from app.models.core import PortfolioPosition
        s = mk([H(f"S{i}", 1.0) for i in range(100)], d=date(2026, 9, 10),
               file_hash="hh", basket_kind=BasketKind.PORTFOLIO)
        self.store.save_snapshot(s)
        stesso = mk([H(f"S{i}", 1.0) for i in range(100)], d=date(2026, 9, 10),
                    file_hash="hh", basket_kind=BasketKind.PORTFOLIO)
        self.resolver.providers = [self._fake_provider(stesso)]
        out = self.resolver.refresh(PortfolioPosition("IE00B4L5Y983", 1000),
                                    today=date(2026, 9, 12))
        self.assertTrue(out.used_cache)
        self.assertIn("hash", out.message.lower())

    def test_dataset_sospetto_non_sovrascrive_la_cache(self):
        from app.models.core import PortfolioPosition
        buono = mk([H(f"S{i}", 1.0) for i in range(100)], d=date(2026, 9, 10),
                   file_hash="ok", basket_kind=BasketKind.PORTFOLIO)
        self.store.save_snapshot(buono)
        rotto = mk([H("A", 1.0)], d=date(2026, 9, 11), file_hash="bad",
                   basket_kind=BasketKind.PORTFOLIO)
        self.resolver.providers = [self._fake_provider(rotto)]
        out = self.resolver.refresh(PortfolioPosition("IE00B4L5Y983", 1000),
                                    today=date(2026, 9, 12))
        self.assertEqual(out.status, FetchStatus.CACHED_STALE)
        self.assertTrue(out.used_cache)
        self.assertEqual(out.snapshot.n_holdings, 100)
        self.assertIn("sospetto", out.message.lower())

    def test_download_fallito_mostra_cache_dichiarandola_non_aggiornata(self):
        from app.models.core import PortfolioPosition
        from app.providers.base import ETFProvider, ProviderError, SourceCandidate
        buono = mk([H(f"S{i}", 1.0) for i in range(100)], d=date(2026, 9, 10),
                   file_hash="ok", basket_kind=BasketKind.PORTFOLIO)
        self.store.save_snapshot(buono)

        class Rotto(ETFProvider):
            key, display_name, verified = "rotto", "Rotto", True

            def resolve_etf(self, isin, hint=None):
                return ETFMetadata(isin=isin, provider="Rotto", provider_key="k")

            def discover_holdings_source(self, meta):
                return [SourceCandidate("http://x", SourceType.OFFICIAL_JSON, "x")]

            def fetch_and_parse(self, meta, cand):
                raise ProviderError("sito non raggiungibile")

        self.resolver.providers = [Rotto(self.resolver.http, self.store)]
        out = self.resolver.refresh(PortfolioPosition("IE00B4L5Y983", 1000),
                                    today=date(2026, 9, 12))
        self.assertEqual(out.status, FetchStatus.CACHED_STALE)
        self.assertTrue(out.used_cache)
        self.assertIn("fallit", out.message.lower())

    def test_isin_non_valido(self):
        from app.models.core import PortfolioPosition
        out = self.resolver.refresh(PortfolioPosition("NONVALIDO123", 1000))
        self.assertEqual(out.status, FetchStatus.FAILED)

    def test_fallback_su_fonte_secondaria(self):
        from app.models.core import PortfolioPosition
        from app.providers.base import ETFProvider, ProviderError, SourceCandidate
        ok = mk([H(f"S{i}", 1.0) for i in range(100)], d=date(2026, 9, 10),
                file_hash="s", basket_kind=BasketKind.PORTFOLIO)

        class DueFonti(ETFProvider):
            key, display_name, verified = "due", "Due Fonti", True

            def resolve_etf(self, isin, hint=None):
                return ETFMetadata(isin=isin, provider="Due Fonti", provider_key="k")

            def discover_holdings_source(self, meta):
                return [SourceCandidate("http://primary", SourceType.OFFICIAL_JSON,
                                        "primaria", "primary"),
                        SourceCandidate("http://secondary", SourceType.OFFICIAL_FILE,
                                        "secondaria", "secondary")]

            def fetch_and_parse(self, meta, cand):
                if "primary" in cand.url:
                    raise ProviderError("primaria non disponibile")
                return ok

        self.resolver.providers = [DueFonti(self.resolver.http, self.store)]
        out = self.resolver.refresh(PortfolioPosition("IE00B4L5Y983", 1000),
                                    today=date(2026, 9, 12))
        self.assertEqual(out.status, FetchStatus.OK)
        self.assertTrue(any("secondaria" in w for w in out.snapshot.warnings))


if __name__ == "__main__":
    unittest.main()
