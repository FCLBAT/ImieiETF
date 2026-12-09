"""Regressioni dell'audit del 25/10/2026 (versione 1.2.0).

Ogni test corrisponde a un problema osservato davvero sul PC dell'utente o
sulle fonti reali, descritto nel rapporto di verifica del 25/10/2026.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from app.models.core import (
    AssetType, BasketKind, ETFMetadata, FetchStatus, Holding, HoldingsSnapshot,
    Portfolio, PortfolioPosition, ReplicationMethod, SourceType, parse_enum,
)


def _tmpdir() -> str:
    d = tempfile.mkdtemp()
    os.environ["ETFPA_DATA_DIR"] = d
    return d


def H(name, w, isin=None, country=None, at=AssetType.EQUITY, sedol=None):
    return Holding(etf_isin="X", name=name, weight=w, security_isin=isin,
                   country_normalized=country, asset_type=at, sedol=sedol)


def snap(holdings, d=date(2026, 10, 20), isin="IE00B4L5Y983", **kw):
    return HoldingsSnapshot(etf_isin=isin, holdings=holdings, holdings_date=d,
                            download_timestamp=datetime.now(), **kw)


# ---------------------------------------------------------------- database
class TestDatabaseCondivisoFraVersioni(unittest.TestCase):
    """Il 20/09 e il 25/10 la 1.0.0 e la 1.1.0 hanno usato lo stesso database."""

    def setUp(self):
        _tmpdir()
        from app.database.store import Store
        self.Store = Store
        self.store = Store()

    def test_parse_enum_non_solleva(self):
        self.assertEqual(parse_enum(BasketKind, "valore_futuro", BasketKind.UNKNOWN),
                         BasketKind.UNKNOWN)
        self.assertEqual(parse_enum(BasketKind, "portfolio", BasketKind.UNKNOWN),
                         BasketKind.PORTFOLIO)
        self.assertEqual(parse_enum(BasketKind, None, BasketKind.UNKNOWN), BasketKind.UNKNOWN)

    def test_valori_sconosciuti_scritti_da_altre_versioni_non_bloccano(self):
        s = snap([H(f"S{i}", 1.0) for i in range(100)], file_hash="h",
                 basket_kind=BasketKind.PORTFOLIO, replication=ReplicationMethod.PHYSICAL)
        sid = self.store.save_snapshot(s)
        c = self.store.conn
        c.execute("UPDATE holdings_snapshot SET basket_kind='paniere_del_futuro', "
                  "replication='quantistica', source_type='nuova_fonte' WHERE id=?", (sid,))
        c.execute("UPDATE holding SET asset_type='nuovo_tipo', country_origin='boh' "
                  "WHERE snapshot_id=?", (sid,))
        c.commit()
        letto = self.store.latest_snapshot("IE00B4L5Y983")   # prima: ValueError
        self.assertEqual(letto.basket_kind, BasketKind.UNKNOWN)
        self.assertEqual(letto.replication, ReplicationMethod.UNKNOWN)
        self.assertEqual(letto.holdings[0].asset_type, AssetType.UNKNOWN)
        self.assertFalse(letto.lookthrough_reliable())       # prudenza: fuori dalle aggregazioni

    def test_versione_piu_recente_rilevata(self):
        self.store.conn.execute("INSERT OR REPLACE INTO schema_info(key,value) "
                                "VALUES('app_version_max','9.9.9')")
        self.store.conn.commit()
        self.store.close()
        self.assertEqual(self.Store().newer_version_seen, "9.9.9")

    def test_versione_riscritta_dalla_100_non_cancella_l_anagrafica(self):
        s = snap([H("APPLE", 5.0, isin="US0378331005", country="United States")],
                 file_hash="x", provider="iShares / BlackRock")
        self.store.registra_anagrafica(s)
        self.assertEqual(self.store.conta_anagrafica()[1], 1)
        self.store.conn.execute("UPDATE schema_info SET value='1' WHERE key='version'")
        self.store.conn.commit()
        self.store.close()
        st = self.Store()
        self.assertEqual(st.conta_anagrafica()[1], 1)

    def test_righe_dws_della_100_escluse_e_avviso_non_duplicato(self):
        s = snap([H(f"S{i}", 1.0) for i in range(100)], isin="IE00BJ0KDQ92",
                 file_hash="z", provider="Xtrackers / DWS",
                 method="XLSX ufficiale 'constituent' per ISIN",
                 basket_kind=BasketKind.PORTFOLIO, d=date(2026, 10, 25))
        self.store.save_snapshot(s)
        self.store.close()
        for _ in range(3):
            st = self.Store()
            st.close()
        st = self.Store()
        r = st.conn.execute("SELECT holdings_date, basket_kind, warnings FROM holdings_snapshot "
                            "WHERE etf_isin='IE00BJ0KDQ92'").fetchone()
        self.assertIsNone(r["holdings_date"])
        self.assertEqual(r["basket_kind"], "unknown")
        self.assertEqual(sum("Cache DWS precedente" in w for w in json.loads(r["warnings"])), 1)

    def test_snapshot_senza_hash_non_si_duplicano(self):
        for _ in range(3):
            self.store.save_snapshot(snap([H("A", 60.0), H("B", 40.0)]))
        n = self.store.conn.execute("SELECT COUNT(*) FROM holdings_snapshot").fetchone()[0]
        self.assertEqual(n, 1)

    def test_registro_controlli(self):
        self.assertIsNone(self.store.last_check_ok("IE00B4L5Y983"))
        t = datetime(2026, 10, 25, 16, 0, 0)
        self.store.record_check("IE00B4L5Y983", ok=True, status="ok", when=t)
        self.store.record_check("IE00B4L5Y983", ok=False, status="failed", error="x",
                                when=t + timedelta(hours=1))
        self.assertEqual(self.store.last_check_ok("IE00B4L5Y983"), t)
        self.assertEqual(self.store.check_info("IE00B4L5Y983")["last_status"], "failed")


# ------------------------------------------------------------ classificazione
class TestReteBenchmark(unittest.TestCase):
    """La terza rete di sicurezza escludeva ETF fisici validi."""

    def _zero_usa(self):
        return snap([H(f"S{i}", 1.0, country="Japan") for i in range(100)])

    def test_world_ex_usa_non_escluso(self):
        from app.data_quality.validation import classify_basket
        for nome in ("iShares MSCI World ex USA UCITS ETF", "Xtrackers MSCI World ex USA",
                     "Vanguard FTSE All-World ex-US", "iShares MSCI EM Latin America"):
            kind, _ = classify_basket(self._zero_usa(), ReplicationMethod.UNKNOWN,
                                      benchmark_hint=nome)
            self.assertEqual(kind, BasketKind.PORTFOLIO, nome)

    def test_replica_fisica_dichiarata_prevale(self):
        from app.data_quality.validation import classify_basket
        kind, _ = classify_basket(self._zero_usa(), ReplicationMethod.PHYSICAL,
                                  benchmark_hint="Amundi Global Aggregate Green Bond")
        self.assertEqual(kind, BasketKind.PORTFOLIO)

    def test_contraddizione_ancora_rilevata_se_replica_non_dichiarata(self):
        from app.data_quality.validation import classify_basket
        kind, _ = classify_basket(self._zero_usa(), ReplicationMethod.UNKNOWN,
                                  benchmark_hint="Scalable MSCI AC World")
        self.assertEqual(kind, BasketKind.SUBSTITUTE_BASKET)


# ----------------------------------------------------------------- rete/HTTP
class TestSondeSenzaRetry(unittest.TestCase):
    def test_retries_zero_una_sola_richiesta(self):
        from app.networking.http import HttpClient, HttpError
        http = HttpClient(retries=3, rate_limit=0.0, rispetta_robots=False)
        risposta = mock.Mock(status_code=500, headers={}, content=b"", url="http://x")
        with mock.patch.object(http.session, "request", return_value=risposta) as req:
            with self.assertRaises(HttpError):
                http.get("http://x/sonda", retries=0)
            self.assertEqual(req.call_count, 1)

    def test_xtrackers_resolve_legge_solo_le_sitemap_e_non_riprova_subito(self):
        """Dalla 1.11.0 Xtrackers non ha più la sonda sull'API (/api/ è escluso dal
        robots.txt di DWS): il riconoscimento usa solo le sitemap, e dopo un
        errore non le richiede di nuovo a ogni ISIN."""
        from app.providers.xtrackers import XtrackersProvider
        http = mock.Mock()
        http.get.side_effect = RuntimeError("HTTP 500")
        p = XtrackersProvider(http)
        self.assertIsNone(p.resolve_etf("IE00BDVPNG13"))
        self.assertIsNone(p.resolve_etf("IE00BJ0KDQ92"))
        indirizzi = [c.args[0] for c in http.get.call_args_list]
        self.assertEqual(len(indirizzi), 3)
        for url in indirizzi:
            self.assertTrue(url.endswith("/sitemap.xml"), url)
            self.assertNotIn("/api/", url)


class TestWisdomTreeBloccato(unittest.TestCase):
    def test_dopo_un_blocco_non_si_interroga_di_nuovo(self):
        from app.networking.http import HttpError
        from app.providers.wisdomtree import AntiBotChallenge, WisdomTreeProvider
        http = mock.Mock()
        http.get.side_effect = HttpError("403", status=403)
        p = WisdomTreeProvider(http, None)
        for _ in range(3):
            with self.assertRaises(AntiBotChallenge):
                p._resolve_from_isin("IE00BDVPNG13")
        self.assertEqual(http.get.call_count, 1)

    def test_messaggio_dice_che_wisdomtree_e_bloccato(self):
        _tmpdir()
        from app.database.store import Store
        from app.providers.resolver import Resolver
        from app.providers.wisdomtree import AntiBotChallenge
        r = Resolver(mock.Mock(), Store())

        class Bloccato:
            key = "wisdomtree"
            display_name = "WisdomTree"

            def resolve_etf(self, isin, hint=None):
                raise AntiBotChallenge("anti-bot")

        class Nessuno:
            key = "altro"
            display_name = "Altro"

            def resolve_etf(self, isin, hint=None):
                return None

        r.providers = [Nessuno(), Bloccato()]
        out = r.refresh(PortfolioPosition("IE00BDVPNG13", 1000))
        self.assertEqual(out.status, FetchStatus.NOT_SUPPORTED)
        self.assertIn("WisdomTree", out.message)
        self.assertIn("anti-bot", out.message)


# ------------------------------------------------------------------- Vanguard
class TestImprontaVanguard(unittest.TestCase):
    def test_hash_stabile_e_indipendente_dall_ordine(self):
        from app.providers.base import SourceCandidate
        from app.providers.vanguard import VanguardProvider
        items = [{"securityLongDescription": f"T{i}", "marketValuePercentage": 10.0,
                  "effectiveDate": "2026-09-30", "sedol1": f"S{i}",
                  "securityType": "EQ", "bloombergIsoCountry": "US"} for i in range(10)]

        def provider(ordine):
            p = VanguardProvider(mock.Mock(), None)
            p._gql = lambda q, v: {"funds": [{"profile": {}}], "borHoldings": [
                {"holdings": {"items": ordine, "totalHoldings": 10, "lastItemKey": None}}]}
            return p

        cand = SourceCandidate("http://v", SourceType.OFFICIAL_ENDPOINT, "gql")
        meta = ETFMetadata(isin="IE00BK5BQT80", provider_key="9679")
        a = provider(items).fetch_and_parse(meta, cand)
        b = provider(list(reversed(items))).fetch_and_parse(meta, cand)
        self.assertTrue(a.file_hash)
        self.assertEqual(a.file_hash, b.file_hash)


# ------------------------------------------------------------ controllo/stato
def _rep(isin="IE00B4L5Y983", provider="iShares / BlackRock", d=date(2026, 10, 23),
         status=FetchStatus.OK, checked=None, cadence="daily", amount=10000.0,
         reliable=True, n=500, message=""):
    from app.analytics.aggregation import ETFReport
    r = ETFReport(isin=isin, name="ETF", provider=provider, amount=amount, method=None,
                  source_url=None, source_type=None, holdings_date=d)
    r.status = status
    r.checked_at = checked
    r.cadence = cadence
    r.n_holdings = n
    r.sum_weights = 100.0
    r.lookthrough_reliable = reliable
    r.basket_kind = BasketKind.PORTFOLIO if reliable else BasketKind.SUBSTITUTE_BASKET
    r.message = message
    r.age_days = (date(2026, 10, 25) - d).days if d else None
    return r


class TestCentroDiControllo(unittest.TestCase):
    NOW = datetime(2026, 10, 25, 16, 0)

    def _v(self, rep, offline=False):
        from app.analytics.controllo import valuta_etf
        return valuta_etf(rep, today=self.NOW.date(), now=self.NOW, offline=offline)

    def test_vanguard_mensile_aggiornato_non_e_rosso(self):
        from app.analytics.controllo import Livello, Stato
        s = self._v(_rep(provider="Vanguard", d=date(2026, 9, 30), cadence="monthly",
                         checked=self.NOW - timedelta(minutes=5)))
        self.assertEqual(s.stato, Stato.ULTIMA_PUBBLICAZIONE)
        self.assertEqual(s.livello, Livello.OK)

    def test_dato_giornaliero_di_25_giorni_e_vecchio(self):
        from app.analytics.controllo import Stato
        s = self._v(_rep(d=date(2026, 9, 30), checked=self.NOW))
        self.assertEqual(s.stato, Stato.VECCHIO)

    def test_dato_recente_non_controllato_da_30_ore(self):
        from app.analytics.controllo import Stato
        s = self._v(_rep(checked=self.NOW - timedelta(hours=30)))
        self.assertEqual(s.stato, Stato.DA_RICONTROLLARE)
        s = self._v(_rep(checked=self.NOW - timedelta(hours=2)))
        self.assertEqual(s.stato, Stato.AGGIORNATO)

    def test_cache_offline_con_controllo_recente_resta_verde(self):
        from app.analytics.controllo import Stato
        s = self._v(_rep(status=FetchStatus.CACHED_STALE, checked=self.NOW - timedelta(hours=3),
                         message="Modalita' offline: dati dalla cache locale"), offline=True)
        self.assertEqual(s.stato, Stato.AGGIORNATO)

    def test_fonte_non_raggiunta(self):
        from app.analytics.controllo import Stato
        s = self._v(_rep(status=FetchStatus.CACHED_STALE, checked=self.NOW - timedelta(days=2),
                         message="Aggiornamento fallito. Ultimi dati disponibili: 2026-10-23"))
        self.assertEqual(s.stato, Stato.NON_RAGGIUNTA)

    def test_avvisi_ordinati_e_critico_per_etf_non_supportato(self):
        from app.analytics.aggregation import AnalysisResult
        from app.analytics.controllo import Livello, Priorita, riepiloga
        res = AnalysisResult(portfolio_value=30000, analysed_value=20000, excluded_value=10000)
        res.etfs = [_rep(checked=self.NOW),
                    _rep(isin="IE00BDVPNG13", provider=None, d=None,
                         status=FetchStatus.NOT_SUPPORTED, n=0, reliable=False,
                         message="WisdomTree bloccato"),
                    _rep(isin="LU1681043599", reliable=False, checked=self.NOW)]
        res.coverage_country = res.coverage_sector = 66.0
        ctl = riepiloga(res, now=self.NOW)
        self.assertEqual(ctl.avvisi[0].priorita, Priorita.CRITICO)
        self.assertEqual(ctl.livello_generale, Livello.PROBLEMA)
        self.assertEqual(ctl.n_ok, 2)
        self.assertTrue(any("escluso" in a.titolo for a in ctl.avvisi))
        self.assertEqual([a.priorita for a in ctl.avvisi],
                         sorted(a.priorita for a in ctl.avvisi))


# ------------------------------------------------------------------- servizio
class TestServizio(unittest.TestCase):
    def setUp(self):
        self.dir = _tmpdir()
        from app.service import AppService
        self.svc = AppService()

    def tearDown(self):
        self.svc.close()

    def test_interruzione_ferma_l_aggiornamento(self):
        chiamate = []

        def finto_refresh(pos, **kw):
            from app.providers.resolver import RefreshOutcome
            chiamate.append(pos.isin)
            self.svc.request_cancel()          # l'utente chiude durante il primo ETF
            return RefreshOutcome(pos.isin, None, None, FetchStatus.FAILED, "x")

        self.svc.portfolio = Portfolio([PortfolioPosition("IE00B4L5Y983", 1),
                                        PortfolioPosition("IE00B6YX5C33", 1)])
        with mock.patch.object(self.svc.resolver, "refresh", side_effect=finto_refresh):
            rep = self.svc.refresh_all()
        self.assertTrue(rep.cancelled)
        self.assertEqual(chiamate, ["IE00B4L5Y983"])

    def test_riferimento_recente_riusato_senza_rete(self):
        s = snap([H("A", 100.0, isin="US0378331005")], isin="IE00BDBRDM35", file_hash="r",
                 basket_kind=BasketKind.PORTFOLIO)
        self.svc.store.save_snapshot(s)
        self.svc.store.record_check("IE00BDBRDM35", ok=True, status="ok")
        self.assertIsNotNone(self.svc._riferimento_recente("IE00BDBRDM35"))
        self.svc.store.record_check("IE00BDBRDM35", ok=True, status="ok",
                                    when=datetime.now() - timedelta(hours=30))
        self.assertIsNone(self.svc._riferimento_recente("IE00BDBRDM35"))

    def test_portafoglio_salvato_e_riaperto(self):
        self.svc.add_position("IE00B4L5Y983", 12345.0)
        self.assertIsNotNone(self.svc.autosave())
        from app.service import AppService
        altro = AppService()
        try:
            self.assertTrue(altro.load_autosave())
            self.assertEqual(altro.portfolio.positions[0].amount, 12345.0)
        finally:
            altro.close()

    def test_export_con_controllo(self):
        from openpyxl import load_workbook
        self.svc.portfolio = Portfolio([PortfolioPosition("IE00B4L5Y983", 1000.0)])
        s = snap([H(f"S{i}", 1.0, country="United States") for i in range(100)],
                 file_hash="e", basket_kind=BasketKind.PORTFOLIO, status=FetchStatus.OK)
        self.svc.snapshots = {"IE00B4L5Y983": s}
        self.svc.analyse()
        out = Path(self.dir) / "exp"
        paths = self.svc.export_csv(out)
        self.assertTrue(any(p.name == "controllo.csv" for p in paths))
        xls = self.svc.export_excel(out / "a.xlsx")
        wb = load_workbook(xls, read_only=True)
        self.assertEqual(wb.sheetnames[1], "Controllo")
        wb.close()


if __name__ == "__main__":
    unittest.main()
