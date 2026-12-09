"""Test offline del provider Franklin Templeton su fixture con dati reali.

Le fixture sono risposte vere dell'API GraphQL ufficiale
(https://www.franklintempleton.lu/api/pds/price-and-performance) catturate il
2026-11-27, posizioni del 26/11/2026:
  franklin_holdings_equity.json  IE00BHZRQZ17 Franklin FTSE India UCITS ETF
                                 (280 righe ridotte a 26: le prime 20 azioni
                                 piu' tutte le righe non azionarie)
  franklin_holdings_bond.json    IE00BFWXDY69 Franklin Euro Short Maturity
                                 UCITS ETF (96 righe ridotte a 14)
I valori delle righe rimaste non sono stati modificati.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import unittest
from datetime import date
from pathlib import Path

from app.models.core import (
    AssetType, BasketKind, DataOrigin, ETFMetadata, ReplicationMethod, SourceType,
)
from app.networking.http import HttpClient
from app.providers.base import NotSupported, ProviderError
from app.providers.franklin import (
    API_URL, SITEMAP_URL, WEIGHT_UNIT, FranklinProvider, parse_sitemap,
)
from app.utils.parsing import WeightUnit

FIX = Path(__file__).resolve().parents[1] / "fixtures"
ISIN_EQ = "IE00BHZRQZ17"
ISIN_BOND = "IE00BFWXDY69"

#: Estratto reale della sitemap prodotti (27/11/2026): due classi ETF e un
#: fondo comune (percorso senza "-etfs"), che non va catalogato.
SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.franklintempleton.lu/our-funds/price-and-performance-etfs/products/27853/SINGLCLASS/franklin-ftse-india-ucits-etf/IE00BHZRQZ17</loc></url>
<url><loc>https://www.franklintempleton.lu/our-funds/price-and-performance-etfs/products/27049/ETD/franklin-euro-short-maturity-ucits-etf/IE00BFWXDY69</loc></url>
<url><loc>https://www.franklintempleton.lu/our-funds/price-and-performance/products/4345/S/franklin-india-fund/LU0231205856</loc></url>
</urlset>"""


class _FakeStore:
    """Solo il catalogo provider_index, in memoria."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.saved = 0

    def provider_index_age_hours(self, provider):
        return 0.0 if self.rows else None

    def save_provider_index(self, provider, rows):
        self.saved += 1
        self.rows = {r["isin"]: dict(r) for r in rows}
        return len(rows)

    def lookup_provider_index(self, isin, provider=None):
        return self.rows.get(isin)

    def save_raw(self, *a, **k):
        return None


class _Resp:
    def __init__(self, text):
        self.text = text
        self.content = text.encode("utf-8")
        self.sha256 = "0" * 64
        self.headers = {}
        self.status = 200


class _FakeHttp:
    """Registra le richieste e risponde con i dati di fixture."""

    def __init__(self, sitemap=SITEMAP, payload=""):
        self.sitemap, self.payload = sitemap, payload
        self.calls: list[tuple] = []

    def get(self, url, **kw):
        self.calls.append(("GET", url, kw))
        return _Resp(self.sitemap)

    def post(self, url, **kw):
        self.calls.append(("POST", url, kw))
        return _Resp(self.payload)

    def is_forced(self):
        return False


class TestFranklinParserAzionario(unittest.TestCase):
    def setUp(self):
        self.p = FranklinProvider(HttpClient(), None)
        self.meta = ETFMetadata(isin=ISIN_EQ, provider_key="27853/SINGLCLASS")
        self.text = (FIX / "franklin_holdings_equity.json").read_text(encoding="utf-8")
        self.snap = self.p.parse_payload(self.meta, self.text)

    def test_parsing_di_base(self):
        s = self.snap
        self.assertEqual(s.n_holdings, 26)
        h = s.holdings[0]
        self.assertEqual(h.name, "HDFC BANK LIMITED INR 1")
        self.assertEqual(h.security_isin, "INE040A01034")
        self.assertEqual(h.ticker, "HDFCB")
        self.assertEqual(h.sedol, "BK1N461")
        self.assertIsNone(h.cusip)
        self.assertEqual(h.currency, "INR")
        self.assertEqual(h.asset_type, AssetType.EQUITY)
        self.assertAlmostEqual(h.shares, 15595183.0)
        self.assertAlmostEqual(h.market_value, 145416730.59)

    def test_unita_dei_pesi_dichiarata_percentuale(self):
        """pctofnetassets "5.90" = 5,90%: nessun fattore 100."""
        self.assertIs(WEIGHT_UNIT, WeightUnit.PERCENT)
        self.assertAlmostEqual(self.snap.holdings[0].weight, 5.90, places=6)
        self.assertLess(max(h.weight for h in self.snap.holdings), 100.0)
        # estratto di 26 righe su 280: 43,02% del fondo
        self.assertAlmostEqual(self.snap.sum_weights, 43.02, places=2)

    def test_data_dalla_fonte(self):
        """La data e' quella delle posizioni (asofdatestd), non il download."""
        self.assertEqual(self.snap.holdings_date, date(2026, 11, 26))

    def test_data_dal_formato_locale_se_manca_quella_iso(self):
        doc = json.loads(self.text)
        for r in doc["data"]["Portfolio"]["portfolio"]["dailyholdings"]:
            r.pop("asofdatestd")
        s = self.p.parse_payload(ETFMetadata(isin=ISIN_EQ), json.dumps(doc))
        self.assertEqual(s.holdings_date, date(2026, 11, 26))   # "26/11/2026"

    def test_anagrafica_e_replica_dichiarate_dalla_fonte(self):
        self.assertEqual(self.meta.name, "Franklin FTSE India UCITS ETF")
        self.assertEqual(self.meta.ticker, "FLXI")
        self.assertEqual(self.meta.currency, "USD")
        self.assertEqual(self.meta.domicile, "Ireland")
        self.assertAlmostEqual(self.meta.ter, 0.19)
        self.assertEqual(self.meta.replication, ReplicationMethod.PHYSICAL)
        self.assertEqual(self.snap.replication, ReplicationMethod.PHYSICAL)
        self.assertEqual(self.snap.basket_kind, BasketKind.PORTFOLIO)

    def test_righe_tecniche_classificate(self):
        by_name = {h.name: h for h in self.snap.holdings}
        self.assertEqual(by_name["IFSC NIFTY 50 FUT Dec26"].asset_type, AssetType.FUTURE)
        self.assertEqual(by_name["INDIAN RUPEE"].asset_type, AssetType.CASH)
        self.assertEqual(by_name["CASH"].asset_type, AssetType.CASH)
        nca = by_name["Net Current Assets"]
        self.assertEqual(nca.asset_type, AssetType.CASH)
        self.assertAlmostEqual(nca.weight, -1.05)
        self.assertIsNone(nca.shares)            # "—" nella fonte
        self.assertEqual(by_name["INR CGT ADJ"].asset_type, AssetType.OTHER)
        self.assertIsNone(by_name["INR CGT ADJ"].security_isin)
        self.assertIsNone(by_name["INR CGT ADJ"].sedol)   # "INR CGT" non e' un SEDOL

    def test_segnaposto_non_diventano_dati(self):
        """La fonte non pubblica paese ne' settore ("—"): restano mancanti."""
        for h in self.snap.holdings:
            self.assertIsNone(h.sector_raw)
            self.assertIsNone(h.country_raw)
            self.assertEqual(h.sector_origin, DataOrigin.MISSING)
            self.assertEqual(h.country_origin, DataOrigin.MISSING)
            self.assertNotEqual(h.ticker, "—")
        self.assertTrue(any("paese" in w for w in self.snap.warnings))

    def test_dati_di_un_altro_isin_scartati(self):
        with self.assertRaises(ProviderError):
            self.p.parse_payload(ETFMetadata(isin="IE00BHZRR147"), self.text)

    def test_risposta_senza_isin_scartata(self):
        doc = json.loads(self.text)
        doc["data"]["Overview"] = None
        with self.assertRaises(ProviderError):
            self.p.parse_payload(ETFMetadata(isin=ISIN_EQ), json.dumps(doc))

    def test_errori_graphql_e_risposte_vuote(self):
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.meta, '{"errors":[{"message":"boom"}],"data":null}')
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.meta, "<html>blocked</html>")
        doc = json.loads(self.text)
        doc["data"]["Portfolio"]["portfolio"]["dailyholdings"] = []
        with self.assertRaises(ProviderError):
            self.p.parse_payload(ETFMetadata(isin=ISIN_EQ), json.dumps(doc))


class TestFranklinParserObbligazionario(unittest.TestCase):
    def setUp(self):
        self.p = FranklinProvider(HttpClient(), None)
        self.meta = ETFMetadata(isin=ISIN_BOND, provider_key="27049/ETD")
        text = (FIX / "franklin_holdings_bond.json").read_text(encoding="utf-8")
        self.snap = self.p.parse_payload(self.meta, text)

    def test_obbligazioni_e_future(self):
        s = self.snap
        self.assertEqual(s.n_holdings, 14)
        self.assertEqual(s.holdings_date, date(2026, 11, 26))
        h = s.holdings[0]
        self.assertEqual(h.name, "BUNDES 1.3% 15/10/27")
        self.assertEqual(h.security_isin, "DE0001030740")
        self.assertEqual(h.asset_type, AssetType.BOND)
        self.assertAlmostEqual(h.weight, 13.43)
        fut = [x for x in s.holdings if x.asset_type == AssetType.FUTURE]
        self.assertEqual({x.name for x in fut},
                         {"EURO-BOBL FUTURE Dec26", "EURO-SCHATZ FUT Dec26"})
        self.assertTrue(all(x.sedol is None and x.cusip is None for x in fut))
        self.assertAlmostEqual(s.sum_weights, 53.20, places=2)

    def test_replica_non_dichiarata_resta_sconosciuta(self):
        """ETF attivo: la fonte non ha la voce 'Product Structure'."""
        self.assertEqual(self.meta.replication, ReplicationMethod.UNKNOWN)
        self.assertEqual(self.meta.share_class, "(Dis)")
        self.assertEqual(self.meta.currency, "EUR")


class TestFranklinCatalogoERisoluzione(unittest.TestCase):
    def test_sitemap_solo_classi_etf(self):
        rows = {r["isin"]: r for r in parse_sitemap(SITEMAP)}
        self.assertEqual(set(rows), {ISIN_EQ, ISIN_BOND})
        self.assertEqual(rows[ISIN_EQ]["provider_key"], "27853/SINGLCLASS")
        self.assertEqual(rows[ISIN_BOND]["provider_key"], "27049/ETD")
        self.assertEqual(rows[ISIN_EQ]["name"], "Franklin FTSE India UCITS ETF")

    def test_resolve_dal_catalogo_con_una_sola_richiesta(self):
        http, store = _FakeHttp(), _FakeStore()
        p = FranklinProvider(http, store)
        m = p.resolve_etf(" ie00bhzrqz17 ")
        self.assertIsNotNone(m)
        self.assertEqual(m.isin, ISIN_EQ)
        self.assertEqual(m.provider_key, "27853/SINGLCLASS")
        self.assertEqual(m.provider, "Franklin Templeton")
        self.assertTrue(m.product_page_url.endswith("/" + ISIN_EQ))
        self.assertEqual([c[:2] for c in http.calls], [("GET", SITEMAP_URL)])
        # secondo ISIN: catalogo gia' in memoria, nessuna richiesta in piu'
        self.assertIsNotNone(p.resolve_etf(ISIN_BOND))
        self.assertEqual(len(http.calls), 1)

    def test_isin_di_un_altro_emittente_da_none(self):
        http, store = _FakeHttp(), _FakeStore()
        p = FranklinProvider(http, store)
        self.assertIsNone(p.resolve_etf("IE00B4L5Y983"))          # iShares
        self.assertIsNone(p.resolve_etf("LU0231205856"))          # fondo comune FT, non ETF
        self.assertEqual(len(http.calls), 1)                      # solo il catalogo

    def test_hint_non_basta_a_rivendicare_un_isin(self):
        p = FranklinProvider(_FakeHttp(), _FakeStore())
        self.assertIsNone(p.resolve_etf("IE00B4L5Y983", hint="27853/SINGLCLASS"))
        self.assertIsNone(FranklinProvider(_FakeHttp(), None).resolve_etf(ISIN_EQ, hint="x"))

    def test_catalogo_non_raggiungibile_da_none_senza_eccezioni(self):
        class _Down(_FakeHttp):
            def get(self, url, **kw):
                raise RuntimeError("rete assente")
        self.assertIsNone(FranklinProvider(_Down(), _FakeStore()).resolve_etf(ISIN_EQ))

    def test_fetch_chiama_l_api_con_fundid_e_classe(self):
        payload = (FIX / "franklin_holdings_equity.json").read_text(encoding="utf-8")
        http, store = _FakeHttp(payload=payload), _FakeStore()
        p = FranklinProvider(http, store)
        meta = p.resolve_etf(ISIN_EQ)
        cands = p.discover_holdings_source(meta)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].source_type, SourceType.OFFICIAL_ENDPOINT)
        snap = p.get_holdings(meta)
        self.assertEqual(snap.n_holdings, 26)
        self.assertEqual(snap.source_url, API_URL)
        method, url, kw = http.calls[-1]
        self.assertEqual((method, url), ("POST", API_URL))
        self.assertEqual(kw["json_body"]["variables"],
                         {"fundid": "27853", "shareclasscode": "SINGLCLASS",
                          "countrycode": "LU", "languagecode": "en_GB"})

    def test_senza_chiave_prodotto_nessuna_fonte(self):
        p = FranklinProvider(_FakeHttp(), None)
        with self.assertRaises(NotSupported):
            p.discover_holdings_source(ETFMetadata(isin=ISIN_EQ))


if __name__ == "__main__":
    unittest.main()
