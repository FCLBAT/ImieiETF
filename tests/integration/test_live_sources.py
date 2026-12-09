"""Test di INTEGRAZIONE sulle fonti live.

Questi test richiedono una connessione Internet e contattano davvero i siti
degli emittenti. Sono separati dagli unit test proprio per questo.

ESECUZIONE (devono essere abilitati esplicitamente):

    Windows:  set ETFPA_LIVE=1 && python -m pytest tests/integration -v
    Linux:    ETFPA_LIVE=1 python -m pytest tests/integration -v
    senza pytest:  ETFPA_LIVE=1 python -m unittest discover -s tests/integration -t . -v

Senza la variabile ETFPA_LIVE i test vengono saltati. Come tutti i test, lavorano in una
cartella dati di prova (tests/__init__.py): mai i dati veri di chi li lancia.

NOTA IMPORTANTE sui valori attesi: il numero di holdings e le date cambiano
ogni giorno. I test verificano quindi INVARIANTI strutturali (l'endpoint
risponde, il formato e' quello atteso, la somma dei pesi e' plausibile, la
data e' recente), non valori fissi.
"""
from __future__ import annotations

import os
import unittest
from datetime import date, timedelta

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
from app.database.store import Store
from app.models.core import ETFMetadata
from app.networking.http import HttpClient
from app.providers.amundi import AmundiProvider
from app.providers.ishares import ISharesProvider
from app.providers.spdr import SPDRProvider
from app.providers.vaneck import VanEckProvider
from app.providers.xtrackers import XtrackersProvider

LIVE = os.environ.get("ETFPA_LIVE") == "1"
SKIP = "Test live disabilitati. Imposta ETFPA_LIVE=1 per eseguirli."

# ETF reali e popolari usati per la verifica
ISHARES_ISIN = "IE00B4L5Y983"     # iShares Core MSCI World UCITS ETF
ISHARES_ISIN_2 = "IE00B5BMR087"   # iShares Core S&P 500 UCITS ETF
AMUNDI_PHYS = "IE000BI8OT95"      # Amundi Core MSCI World UCITS ETF Acc (fisico)
AMUNDI_SWAP = "LU1681043599"      # Amundi MSCI World Swap UCITS ETF (sintetico)
XTRACKERS_ISIN = "IE00BJ0KDQ92"   # Xtrackers MSCI World UCITS ETF 1C
SPDR_ISIN = "IE000XZSV718"        # State Street SPDR S&P 500 UCITS ETF (Acc)
VANECK_ISIN = "IE00BMC38736"      # VanEck Semiconductor UCITS ETF (hint: smh)


def _check_common(tc: unittest.TestCase, snap, isin: str, min_rows: int = 10):
    tc.assertGreaterEqual(snap.n_holdings, min_rows,
                          f"{isin}: troppe poche holdings ({snap.n_holdings})")
    tc.assertIsNotNone(snap.holdings_date, f"{isin}: data holdings mancante")
    tc.assertLessEqual(snap.holdings_date, date.today(),
                       f"{isin}: data holdings nel futuro")
    tc.assertGreaterEqual(snap.holdings_date, date.today() - timedelta(days=120),
                          f"{isin}: data holdings piu' vecchia di 120 giorni")
    tc.assertGreater(snap.sum_weights, 80.0, f"{isin}: somma pesi troppo bassa")
    tc.assertLess(snap.sum_weights, 130.0, f"{isin}: somma pesi troppo alta")
    named = sum(1 for h in snap.holdings if h.name)
    tc.assertGreater(named, snap.n_holdings * 0.9, f"{isin}: molti nomi mancanti")
    print(f"\n  [{isin}] {snap.n_holdings} holdings | data {snap.holdings_date} | "
          f"somma pesi {snap.sum_weights:.2f}% | fonte {snap.source_url}")


@unittest.skipUnless(LIVE, SKIP)
class TestISharesLive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = HttpClient()
        cls.store = Store()
        cls.p = ISharesProvider(cls.http, cls.store)

    def test_01_risoluzione_isin(self):
        meta = self.p.resolve_etf(ISHARES_ISIN)
        self.assertIsNotNone(meta, "iShares non ha riconosciuto l'ISIN")
        self.assertTrue(meta.provider_key, "portfolioId non risolto")
        print(f"\n  {ISHARES_ISIN} -> {meta.name} (portfolioId {meta.provider_key})")

    def test_02_download_e_parsing(self):
        meta = self.p.resolve_etf(ISHARES_ISIN)
        snap = self.p.get_holdings(meta)
        self.assertEqual(snap.status.value, "ok", snap.message)
        _check_common(self, snap, ISHARES_ISIN, min_rows=500)
        con_isin = sum(1 for h in snap.holdings if h.security_isin)
        self.assertGreater(con_isin, snap.n_holdings * 0.9,
                           "il JSON iShares deve contenere gli ISIN dei titoli")

    def test_03_secondo_etf(self):
        meta = self.p.resolve_etf(ISHARES_ISIN_2)
        self.assertIsNotNone(meta)
        snap = self.p.get_holdings(meta)
        _check_common(self, snap, ISHARES_ISIN_2, min_rows=400)

    def test_04_coerenza_top_holdings(self):
        """Le prime posizioni devono essere ordinabili e coerenti fra loro."""
        meta = self.p.resolve_etf(ISHARES_ISIN)
        snap = self.p.get_holdings(meta)
        top = sorted(snap.holdings, key=lambda h: -h.weight)[:10]
        self.assertGreater(top[0].weight, top[-1].weight)
        self.assertLess(top[0].weight, 25.0, "peso massimo implausibile")
        print("\n  Top 5:", [(h.name, round(h.weight, 2)) for h in top[:5]])


@unittest.skipUnless(LIVE, SKIP)
class TestAmundiLive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = AmundiProvider(HttpClient(), Store())

    def test_01_etf_fisico(self):
        meta = self.p.resolve_etf(AMUNDI_PHYS)
        self.assertIsNotNone(meta)
        self.assertEqual(meta.replication.value, "physical", "atteso Direct(Physical)")
        snap = self.p.get_holdings(meta)
        self.assertEqual(snap.status.value, "ok", snap.message)
        _check_common(self, snap, AMUNDI_PHYS, min_rows=500)
        self.assertTrue(snap.lookthrough_reliable())

    def test_02_etf_sintetico_riconosciuto(self):
        """L'ETF swap deve essere riconosciuto come paniere sostitutivo."""
        meta = self.p.resolve_etf(AMUNDI_SWAP)
        self.assertIsNotNone(meta)
        self.assertEqual(meta.replication.value, "synthetic",
                         "atteso Indirect(Swap Based)")
        snap = self.p.get_holdings(meta)
        self.assertEqual(snap.basket_kind.value, "substitute_basket")
        self.assertFalse(snap.lookthrough_reliable(),
                         "un ETF swap non deve risultare affidabile per il look-through")
        print(f"\n  {AMUNDI_SWAP}: {snap.n_holdings} righe, "
              f"paniere = {snap.basket_kind.value}")


@unittest.skipUnless(LIVE, SKIP)
class TestXtrackersLive(unittest.TestCase):
    def test_riconoscimento_senza_scarico(self):
        """Dalla 1.11.0: ETF riconosciuto dalle sitemap, posizioni solo con l'import manuale."""
        p = XtrackersProvider(HttpClient(), Store())
        meta = p.resolve_etf(XTRACKERS_ISIN)
        self.assertIsNotNone(meta, "le sitemap di DWS non hanno riconosciuto l'ISIN")
        self.assertTrue(p.solo_import_manuale)
        snap = p.get_holdings(meta)
        self.assertEqual(snap.status.value, "failed")
        self.assertEqual(snap.n_holdings, 0)


@unittest.skipUnless(LIVE, SKIP)
class TestSPDRLive(unittest.TestCase):
    def test_fundfinder_e_holdings(self):
        p = SPDRProvider(HttpClient(), Store())
        meta = p.resolve_etf(SPDR_ISIN)
        self.assertIsNotNone(meta, "fund finder non ha risolto l'ISIN")
        self.assertTrue(meta.provider_key)
        snap = p.get_holdings(meta)
        self.assertEqual(snap.status.value, "ok", snap.message)
        _check_common(self, snap, SPDR_ISIN, min_rows=300)


@unittest.skipUnless(LIVE, SKIP)
class TestVanEckLive(unittest.TestCase):
    def test_pcf_con_hint(self):
        p = VanEckProvider(HttpClient(), Store())
        meta = p.resolve_etf(VANECK_ISIN, hint="smh")
        if meta is None:
            self.skipTest("VanEck non raggiungibile o slug cambiato")
        snap = p.get_holdings(meta)
        self.assertEqual(snap.status.value, "ok", snap.message)
        _check_common(self, snap, VANECK_ISIN, min_rows=10)


@unittest.skipUnless(LIVE, SKIP)
class TestRiconciliazione(unittest.TestCase):
    """Confronta la distribuzione geografica e settoriale derivata dalle holdings
    con quella dichiarata dal provider, quando disponibile."""

    def test_coerenza_interna_ishares(self):
        p = ISharesProvider(HttpClient(), Store())
        meta = p.resolve_etf(ISHARES_ISIN)
        snap = p.get_holdings(meta)
        paesi = {}
        for h in snap.holdings:
            if h.country_normalized:
                paesi[h.country_normalized] = paesi.get(h.country_normalized, 0) + h.weight
        usa = paesi.get("United States", 0)
        self.assertGreater(usa, 50.0,
                           "MSCI World deve avere oltre il 50% di esposizione USA")
        self.assertLess(usa, 90.0)
        print(f"\n  MSCI World - USA dalle holdings: {usa:.2f}%")
        totale_classificato = sum(paesi.values())
        self.assertGreater(totale_classificato, 90.0,
                           "copertura geografica troppo bassa")


if __name__ == "__main__":
    unittest.main(verbosity=2)
