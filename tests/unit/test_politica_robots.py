"""Politica verso le fonti che chiedono cautela agli agenti automatici.

Fino alla 1.10.0 (decisione del 2026-09-13) il programma scaricava il file dei
costituenti Xtrackers anche se il robots.txt di etf.dws.com lo esclude
(`Disallow: /etfdata/*`), limitandosi agli ETF in portafoglio e a un intervallo
lungo. Dalla 1.11.0 il programma rispetta il robots.txt di ogni sito: da DWS
legge solo le sitemap del catalogo (che il robots.txt indica ai programmi) e
le posizioni Xtrackers si importano a mano.

Questi test impediscono che la politica venga persa in una modifica futura.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import unittest
from unittest import mock

from app.models.core import ETFMetadata
from app.networking.http import HttpClient, HttpResponse, RateLimiter
from app.networking.robots import RegoleRobots
from app.providers.base import SoloImportManuale
from app.providers.xtrackers import (
    CONSTITUENT_URL, HOLDINGS_API, HOST, HOST_MIN_INTERVAL, META_API, XtrackersProvider,
)

#: Righe del robots.txt di etf.dws.com ed etf.deutsche-am.com che contano qui
#: (lette il 06/12/2026).
ROBOTS_DWS = """User-agent: *
Disallow: /etfdata/*
Disallow: /export/*
Disallow: /api/
Sitemap: https://etf.deutsche-am.com/it-it/sitemap.xml
"""

SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://etf.dws.com/it-it/IE00BJ0KDQ92-msci-world-ucits-etf-1c/</loc></url>
<url><loc>https://etf.dws.com/it-it/LU0274211480-dax-ucits-etf-1c/</loc></url>
</urlset>"""


class TestIntervalloPerHost(unittest.TestCase):
    def test_intervallo_dedicato_applicato(self):
        http = HttpClient()
        XtrackersProvider(http, None)
        self.assertGreaterEqual(http.limiter.interval_for(HOST), HOST_MIN_INTERVAL)

    def test_e_piu_severo_di_quello_generale(self):
        http = HttpClient()
        XtrackersProvider(http, None)
        self.assertGreater(http.limiter.interval_for(HOST), http.limiter.min_interval)

    def test_gli_altri_host_non_sono_rallentati(self):
        http = HttpClient()
        XtrackersProvider(http, None)
        self.assertEqual(http.limiter.interval_for("www.ishares.com"),
                         http.limiter.min_interval)

    def test_non_si_puo_impostare_un_intervallo_piu_permissivo(self):
        lim = RateLimiter(2.0)
        lim.set_host_interval("x.example", 0.1)
        self.assertEqual(lim.interval_for("x.example"), 2.0)


class TestXtrackersSoloPercorsiConsentiti(unittest.TestCase):
    def setUp(self):
        self.regole = RegoleRobots(ROBOTS_DWS)

    def test_gli_indirizzi_di_prima_sono_vietati(self):
        isin = "IE00BJ0KDQ92"
        for url in (CONSTITUENT_URL.format(isin=isin), META_API.format(isin=isin),
                    HOLDINGS_API.format(isin=isin)):
            self.assertFalse(self.regole.consentito(url, "etfportfolioanalyzer"), url)

    def test_riconoscimento_e_import_non_fanno_richieste_vietate(self):
        """Riconoscimento dell'ETF, aggiornamento e profilo: tutte le richieste
        fatte devono essere consentite dal robots.txt di DWS."""
        http = mock.Mock()
        http.get.side_effect = lambda url, **kw: HttpResponse(
            url, 200, SITEMAP.encode(), "application/xml", {}, 0)
        p = XtrackersProvider(http, None)
        meta = p.resolve_etf("IE00BJ0KDQ92")
        self.assertIsNotNone(meta)
        self.assertEqual(meta.name, "Xtrackers MSCI World UCITS ETF 1C")
        self.assertIsNone(p.resolve_etf("IE00B4L5Y983"))      # non Xtrackers
        with self.assertRaises(SoloImportManuale):
            p.discover_holdings_source(meta)
        self.assertIsNone(p.profilo(meta))
        self.assertIsNone(p.ripartizione_pubblicata(meta, refresh=True))
        indirizzi = [c.args[0] for c in http.get.call_args_list]
        self.assertEqual(len(indirizzi), 3)                    # tre sitemap, una volta
        for url in indirizzi:
            self.assertTrue(self.regole.consentito(url, "etfportfolioanalyzer"), url)

    def test_il_file_si_apre_solo_nel_browser(self):
        p = XtrackersProvider(mock.Mock(), None)
        info = p.scarica_dal_sito(ETFMetadata(isin="IE00BJ0KDQ92"), "de")
        self.assertEqual(info["url"], CONSTITUENT_URL.format(isin="IE00BJ0KDQ92"))
        self.assertIn("/de-de/", info["pagina"])
        self.assertEqual(info["file"], "Constituent_IE00BJ0KDQ92")
        p.http.get.assert_not_called()
        p.http.request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
