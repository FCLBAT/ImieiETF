"""iShares: il ramo dell'API dipende dal sito su cui il prodotto e' pubblicato.

Contesto (bug reale, misurato il 2026-09-13): le holdings venivano sempre
chieste con locale=en_GB / targetSite=ishares-uk. Per DE0002635299 (iShares
STOXX Europe Select Dividend 30 UCITS ETF (DE), domicilio tedesco, pubblicato
sul sito italiano) quella combinazione risponde HTTP 400, e l'ETF risultava
non aggiornabile. Con locale=it_IT / targetSite=ishares-it lo stesso
portfolioId (251971) risponde 200 con 53 righe.

Le fixture di questo file sono state catturate realmente da quella risposta.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import unittest
from datetime import date
from pathlib import Path

from app.models.core import AssetType, DataOrigin, ETFMetadata
from app.networking.http import HttpClient
from app.providers.base import ProviderError
from app.providers.ishares import (
    DEFAULT_SITE, SITE_LOCALES, ISharesProvider, holdings_urls,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures"
ISIN = "DE0002635299"
PID = "251971"


class _StoreFinto:
    """Indice minimo: serve solo a dire su quale sito sta il prodotto."""

    def __init__(self, site: str | None):
        self.site = site

    def lookup_provider_index(self, isin, provider_key):
        if self.site is None:
            return None
        return {"provider_key": PID, "name": None, "ticker": None,
                "payload": {"site": self.site}}


class TestCostruzioneURL(unittest.TestCase):
    def test_sito_uk_usa_locale_inglese(self):
        j, c = holdings_urls(PID, "ishares-uk")
        self.assertIn("locale=en_GB", j)
        self.assertIn("targetSite=ishares-uk", j)
        self.assertIn("locale=en_GB", c)
        self.assertIn("targetSite=ishares-uk", c)

    def test_sito_italiano_usa_locale_italiano(self):
        j, c = holdings_urls(PID, "ishares-it")
        self.assertIn("locale=it_IT", j)
        self.assertIn("targetSite=ishares-it", j)
        self.assertIn("locale=it_IT", c)
        self.assertIn("targetSite=ishares-it", c)

    def test_locale_e_sito_non_si_mescolano_mai(self):
        """en_GB con ishares-it risponde 400: la coppia deve restare coerente."""
        for site, locale in SITE_LOCALES.items():
            j, c = holdings_urls(PID, site)
            for url in (j, c):
                self.assertIn(f"targetSite={site}", url)
                self.assertIn(f"locale={locale}", url)
                altri = [l for s, l in SITE_LOCALES.items() if s != site]
                for altro in altri:
                    self.assertNotIn(f"locale={altro}", url)

    def test_sito_sconosciuto_ricade_sul_default(self):
        j, _ = holdings_urls(PID, "ishares-xx")
        self.assertIn(f"targetSite={DEFAULT_SITE}", j)

    def test_il_ramo_api_resta_uk_retail01_per_tutti(self):
        """Verificato sul campo: it-retail01 e de-retail01 rispondono 503."""
        for site in SITE_LOCALES:
            j, c = holdings_urls(PID, site)
            self.assertIn("/varnish-api/uk-retail01-product-data/", j)
            self.assertIn("/varnish-api/uk-retail01-product-data/", c)


class TestOrdineDelleFonti(unittest.TestCase):
    def _cands(self, site):
        p = ISharesProvider(HttpClient(), _StoreFinto(site))
        return p.discover_holdings_source(ETFMetadata(isin=ISIN, provider_key=PID))

    def test_prodotto_italiano_prova_prima_il_locale_italiano(self):
        c = self._cands("ishares-it")
        self.assertIn("locale=it_IT", c[0].url)
        self.assertEqual(c[0].kind, "primary")

    def test_prodotto_uk_prova_prima_il_locale_inglese(self):
        c = self._cands("ishares-uk")
        self.assertIn("locale=en_GB", c[0].url)

    def test_laltro_locale_resta_come_ripiego(self):
        urls = " ".join(x.url for x in self._cands("ishares-it"))
        self.assertIn("locale=en_GB", urls)

    def test_senza_indice_si_usa_il_default_ma_si_prova_anche_laltro(self):
        c = self._cands(None)
        self.assertIn(f"targetSite={DEFAULT_SITE}", c[0].url)
        self.assertIn("locale=it_IT", " ".join(x.url for x in c))

    def test_il_csv_arriva_dopo_tutti_i_json(self):
        c = self._cands("ishares-it")
        tipi = [x.fetch_kwargs.get("fmt") for x in c]
        self.assertEqual(tipi, sorted(tipi, key=lambda t: 0 if t == "json" else 1))


class TestJsonItaliano(unittest.TestCase):
    """Il JSON in locale it_IT: numeri inglesi nel campo 'value',
    etichette italiane nei testi."""

    def setUp(self):
        self.p = ISharesProvider(HttpClient(), None)
        self.meta = ETFMetadata(isin=ISIN, provider_key=PID)
        self.text = (FIX / "ishares_holdings_it.json").read_text(encoding="utf-8")
        self.snap = self.p._parse_json(self.meta, self.text)

    def test_righe_e_data(self):
        self.assertEqual(self.snap.n_holdings, 12)
        self.assertEqual(self.snap.holdings_date, date(2026, 9, 10))

    def test_pesi_letti_dal_campo_numerico_non_da_quello_formattato(self):
        """formattedValue vale "5,68%": se qualcuno lo interpretasse come
        numero inglese verrebbe 568, cioe' 100 volte il peso reale."""
        h = self.snap.holdings[0]
        self.assertAlmostEqual(h.weight, 5.68149, places=5)
        self.assertLess(max(x.weight for x in self.snap.holdings), 100.0)

    def test_etichette_italiane_normalizzate(self):
        h = self.snap.holdings[0]
        self.assertEqual(h.sector_raw, "Finanziari")
        self.assertEqual(h.sector_normalized, "Financials")
        self.assertEqual(h.country_raw, "Regno unito")
        self.assertEqual(h.country_normalized, "United Kingdom")
        self.assertEqual(h.sector_origin, DataOrigin.NORMALIZED)

    def test_tutti_i_settori_italiani_della_fixture_sono_mappati(self):
        for h in self.snap.holdings:
            self.assertIsNotNone(h.sector_normalized, h.sector_raw)
            self.assertIsNotNone(h.country_normalized, h.country_raw)

    def test_isin_dei_titoli_presenti(self):
        self.assertEqual(self.snap.holdings[0].security_isin, "GB0005603997")
        self.assertTrue(all(h.security_isin for h in self.snap.holdings))

    def test_asset_class_azionario(self):
        self.assertTrue(all(h.asset_type == AssetType.EQUITY for h in self.snap.holdings))

    def test_fail_closed_se_il_file_e_di_un_altro_prodotto(self):
        meta_sbagliato = ETFMetadata(isin="IE00B4L5Y983", provider_key="251882")
        with self.assertRaises(ProviderError) as ctx:
            self.p._parse_json(meta_sbagliato, self.text)
        self.assertIn("251971", str(ctx.exception))

    def test_senza_pesi_numerici_fallisce_invece_di_usare_il_formattato(self):
        import json
        d = json.loads(self.text)
        dp = d["componentsByNameMap"]["holdings"]["containersByNameMap"]["all"]["dataPointsByNameMap"]
        del dp["holdingPercent"]["value"]
        with self.assertRaises(ProviderError):
            self.p._parse_json(self.meta, json.dumps(d))


class TestCsvItaliano(unittest.TestCase):
    """Il CSV in it_IT usa la virgola decimale: "5,68" e "79.449.505,09"."""

    def setUp(self):
        self.p = ISharesProvider(HttpClient(), None)
        self.meta = ETFMetadata(isin=ISIN, provider_key=PID)
        self.text = (FIX / "ishares_holdings_it.csv").read_text(encoding="utf-8")
        self.snap = self.p._parse_csv(self.meta, self.text)

    def test_intestazione_e_data_italiane(self):
        self.assertEqual(self.snap.holdings_date, date(2026, 9, 10))
        self.assertEqual(self.snap.n_holdings, 13)

    def test_virgola_decimale_non_scambiata_per_migliaia(self):
        h = self.snap.holdings[0]
        self.assertAlmostEqual(h.weight, 5.68, places=2)
        self.assertAlmostEqual(h.market_value, 79449505.09, places=2)

    def test_pesi_negativi_della_liquidita_conservati(self):
        neg = [h for h in self.snap.holdings if h.weight < 0]
        self.assertEqual(len(neg), 2)
        self.assertAlmostEqual(min(h.weight for h in neg), -0.03, places=2)

    def test_colonne_italiane_mappate(self):
        h = self.snap.holdings[0]
        self.assertEqual(h.ticker, "LGEN")
        self.assertEqual(h.name, "LEGAL AND GENERAL GROUP PLC")
        self.assertEqual(h.currency, "GBP")
        self.assertEqual(h.exchange, "London Stock Exchange")
        self.assertEqual(h.country_normalized, "United Kingdom")

    def test_liquidita_classificata_come_cassa_e_senza_settore(self):
        cash = [h for h in self.snap.holdings if h.name.endswith("CASH")]
        self.assertTrue(cash)
        for h in cash:
            self.assertEqual(h.asset_type, AssetType.CASH)
            self.assertIsNone(h.sector_normalized)

    def test_csv_senza_isin_dei_titoli_e_dichiarato(self):
        self.assertTrue(all(h.security_isin is None for h in self.snap.holdings))
        self.assertTrue(any("ISIN" in w for w in self.snap.warnings))

    def test_un_csv_inglese_non_viene_letto_con_le_regole_italiane(self):
        """Regressione: "5.68" col parser italiano deve essere rifiutato,
        non letto come 568."""
        en = ('Fund Holdings as of,"10/Sept/2026"\n\n'
              'Ticker,Name,Sector,Asset Class,Market Value,Weight (%),Notional Value,'
              'Shares,Price,Location,Exchange,Market Currency\n'
              '"LGEN","LEGAL AND GENERAL GROUP PLC","Financials","Equity",'
              '"79,449,505.09","5.68","79,449,505.09","23,878,808.00","3.33",'
              '"United Kingdom","London Stock Exchange","GBP"\n')
        s = self.p._parse_csv(self.meta, en)
        self.assertAlmostEqual(s.holdings[0].weight, 5.68, places=2)
        self.assertEqual(s.holdings_date, date(2026, 9, 10))

    def test_intestazione_irriconoscibile_fallisce(self):
        with self.assertRaises(ProviderError):
            self.p._parse_csv(self.meta, "colonna1,colonna2\n1,2\n")


if __name__ == "__main__":
    unittest.main()


class TestSitoOlandese(unittest.TestCase):
    """Terzo sito indicizzato: 43 ETF che non compaiono ne' su UK ne' su Italia.

    Misure del 13/09/2026 su DE000A0F5UG3 (iShares Dow Jones Eurozone Leaders
    Screened UCITS ETF (DE), portfolioId 251706), pubblicato solo su ishares-nl:
      locale=nl_NL -> 200, 97 posizioni, somma pesi 100%, dati al 10/09/2026
      locale=it_IT o en_GB (con qualunque targetSite) -> 400
    """

    def test_il_sito_olandese_e_nell_indice(self):
        from app.providers.ishares import SCREENER_SITES
        siti = {x["site"] for x in SCREENER_SITES}
        self.assertIn("ishares-nl", siti)
        self.assertEqual(SITE_LOCALES["ishares-nl"], "nl_NL")

    def test_url_olandese_coerente(self):
        j, c = holdings_urls("251706", "ishares-nl")
        for url in (j, c):
            self.assertIn("locale=nl_NL", url)
            self.assertIn("targetSite=ishares-nl", url)

    def test_il_sito_svizzero_non_viene_interrogato(self):
        """Aggiungerebbe 180 voci, ma il campione controllato erano fondi
        indicizzati senza blocco holdings: fuori, e scritto perche'."""
        from app.providers.ishares import SCREENER_SITES
        self.assertNotIn("ishares-ch", {x["site"] for x in SCREENER_SITES})

    def test_etichette_olandesi_normalizzate(self):
        """Con locale nl_NL i testi arrivano in olandese: vanno mappati sulla
        stessa tassonomia, altrimenti quegli ETF risulterebbero senza settore."""
        from app.analytics.normalization import normalize_country, normalize_sector
        from app.utils.parsing import AssetType, classify_asset_type
        attesi = {
            "Financiële waarden": "Financials",
            "Luxe-consumentengoederen": "Consumer Discretionary",
            "Basis-consumentengoederen": "Consumer Staples",
            "Communicatie": "Communication Services",
            "Industrie": "Industrials",
            "Materialen": "Materials",
            "Gezondheidszorg": "Health Care",
            "Vastgoed": "Real Estate",
            "Energie": "Energy",
            "Nutsbedrijven": "Utilities",
            "IT": "Information Technology",
        }
        for grezzo, canonico in attesi.items():
            self.assertEqual(normalize_sector(grezzo), canonico, grezzo)
        for non_settore in ("Liquide middelen en/of derivaten", "Ministerie van Financiën"):
            self.assertIsNone(normalize_sector(non_settore), non_settore)

        paesi = {
            "Verenigde Staten": "United States", "Verenigd Koninkrijk": "United Kingdom",
            "Duitsland": "Germany", "Nederland": "Netherlands", "België": "Belgium",
            "Zwitserland": "Switzerland", "Frankrijk": "France", "Spanje": "Spain",
            "Italië": "Italy", "Ierland": "Ireland", "Oostenrijk": "Austria",
            "Zweden": "Sweden", "Denemarken": "Denmark", "Zuid-Korea": "South Korea",
            "Australië": "Australia",
        }
        for grezzo, canonico in paesi.items():
            self.assertEqual(normalize_country(grezzo), canonico, grezzo)
        self.assertIsNone(normalize_country("Europese Unie"))

        self.assertEqual(classify_asset_type("Aandelen"), AssetType.EQUITY)
        self.assertEqual(classify_asset_type("Obligaties"), AssetType.BOND)
        self.assertEqual(classify_asset_type("Liquiditeiten"), AssetType.CASH)

    def test_nessuna_etichetta_tradotta_a_caso(self):
        """Una parola olandese mai osservata resta non classificata."""
        from app.analytics.normalization import normalize_sector
        self.assertIsNone(normalize_sector("Bedrijfstak die niemand kent"))
