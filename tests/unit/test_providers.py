"""Test dei parser dei provider sulle fixture con struttura reale verificata,
piu' i casi di errore: HTML al posto di CSV, timeout, 403, 429, CSV malformato.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import unittest
from datetime import date
from pathlib import Path

import requests

from app.models.core import AssetType, ETFMetadata, ReplicationMethod
from app.networking.http import HttpClient, HttpError, HttpResponse
from app.providers.amundi import AmundiProvider, _replication
from app.providers.base import ProviderError
from app.providers.ishares import ISharesProvider
from app.providers.manual import ManualProvider, auto_mapping, guess_header_row, read_table
from app.providers.spdr import SPDRProvider
from app.providers.vaneck import VanEckProvider
from app.providers.wisdomtree import WisdomTreeProvider
from app.providers.xtrackers import XtrackersProvider

FIX = Path(__file__).resolve().parents[1] / "fixtures"


class TestISharesParser(unittest.TestCase):
    def setUp(self):
        self.p = ISharesProvider(HttpClient(), None)
        self.meta = ETFMetadata(isin="IE00B4L5Y983", provider_key="251882")

    def test_json_colonnare(self):
        s = self.p._parse_json(self.meta, (FIX / "ishares_holdings.json").read_text())
        self.assertEqual(s.n_holdings, 7)
        self.assertEqual(s.holdings_date, date(2026, 9, 10))
        h = s.holdings[0]
        self.assertEqual(h.name, "NVIDIA")
        self.assertEqual(h.security_isin, "US67066G1040")
        self.assertEqual(h.country_normalized, "United States")
        self.assertEqual(h.sector_normalized, "Information Technology")
        self.assertEqual(h.asset_type, AssetType.EQUITY)
        cash = s.holdings[-1]
        self.assertEqual(cash.asset_type, AssetType.CASH)
        self.assertIsNone(cash.security_isin)

    def test_csv_ufficiale(self):
        s = self.p._parse_csv(self.meta, (FIX / "ishares_holdings.csv").read_text())
        self.assertEqual(s.n_holdings, 7)
        self.assertEqual(s.holdings_date, date(2026, 9, 10))
        self.assertIsNone(s.holdings[0].security_isin)
        self.assertTrue(any("ISIN" in w for w in s.warnings))

    def test_json_struttura_inattesa(self):
        with self.assertRaises(ProviderError):
            self.p._parse_json(self.meta, json.dumps({"qualcosa": "altro"}))

    def test_json_non_valido(self):
        with self.assertRaises(ProviderError):
            self.p._parse_json(self.meta, "<html>errore</html>")


class TestAmundiParser(unittest.TestCase):
    def setUp(self):
        self.p = AmundiProvider(HttpClient(), None)

    def test_composizione(self):
        meta = ETFMetadata(isin="IE000BI8OT95", replication=ReplicationMethod.PHYSICAL)
        s = self.p.parse_payload(meta, (FIX / "amundi_composition.json").read_text())
        self.assertEqual(s.n_holdings, 3)
        self.assertEqual(s.holdings_date, date(2026, 9, 9))
        self.assertAlmostEqual(s.holdings[0].weight, 5.6131, places=3)
        self.assertEqual(s.holdings[0].ticker, "NVDA")
        self.assertEqual(s.holdings[1].country_normalized, "Netherlands")

    def test_isin_diverso_viene_rifiutato(self):
        meta = ETFMetadata(isin="IE00XXXXXXX1")
        with self.assertRaises(ProviderError):
            self.p.parse_payload(meta, (FIX / "amundi_composition.json").read_text())

    def test_metodo_di_replica(self):
        self.assertEqual(_replication("Indirect(Swap Based)"), ReplicationMethod.SYNTHETIC)
        self.assertEqual(_replication("Direct(Physical)"), ReplicationMethod.PHYSICAL)
        self.assertEqual(_replication(None), ReplicationMethod.UNKNOWN)


class TestXtrackersParser(unittest.TestCase):
    def test_xlsx_constituent(self):
        p = XtrackersProvider(HttpClient(), None)
        s = p.parse_workbook(ETFMetadata(isin="IE00BJ0KDQ92"),
                             (FIX / "xtrackers_constituent.xlsx").read_bytes())
        # La fixture e' il file XLSX reale scaricato il 13/09/2026 (93.650 byte,
        # 1268 costituenti). I pesi nel file sono FRAZIONI: 0,0552723895 per
        # NVIDIA, convertite in 5,5272% dall'unita' dichiarata dal provider.
        self.assertEqual(s.n_holdings, 1268)
        self.assertIsNone(s.holdings_date)  # la data del foglio e' quella dell'export
        self.assertEqual(s.holdings[0].security_isin, "US67066G1040")
        self.assertAlmostEqual(s.holdings[0].weight, 5.527239, places=5)
        self.assertAlmostEqual(s.sum_weights, 100.0, places=4)


class TestSPDRParser(unittest.TestCase):
    def test_xlsx_holdings(self):
        p = SPDRProvider(HttpClient(), None)
        s = p.parse_workbook(ETFMetadata(isin="IE000XZSV718"),
                             (FIX / "spdr_holdings.xlsx").read_bytes())
        self.assertEqual(s.n_holdings, 4)
        self.assertEqual(s.holdings_date, date(2026, 9, 10))
        self.assertEqual(s.holdings[0].sedol, "2379504")

    def test_file_di_un_altro_etf_viene_rifiutato(self):
        p = SPDRProvider(HttpClient(), None)
        with self.assertRaises(ProviderError):
            p.parse_workbook(ETFMetadata(isin="IE00B4L5Y983"),
                             (FIX / "spdr_holdings.xlsx").read_bytes())


class TestVanEckParser(unittest.TestCase):
    PCF = (
        "TRADE_DATE,20260914,VESMPR, ,VanEck Semiconductor UCITS ETF,SMHPR,SMHPR,USD,"
        "INSTRUCTION_ASSET,IE00BMC38736\r\n"
        "CREATION_UNIT_SIZE,83400000,DOMICILE,\"\",ESTIMATED_DIVIDENDS,0\r\n"
        "NAV,106.7134,UNDISTRIBUTED_NET_INCOME_PER_SHARE,.54\r\n"
        "CUSIP,TICKER,SEDOL,ISIN,DESCRIPTION,CUR,ISO,SHARES,ORIGINAL_FACE,INTEREST,"
        "LOCAL_PRICE,LOCAL_MV,FOREX,BASE_PRICE,BASE_MV,WEIGHT\r\n"
        "007903107,AMD,2007849,US0079031078,ADVANCED MICRO DEVICES,USD,US,1966862,,0,"
        "516.13,1015156484.06,1,516.13,1015156484.06,11.40919035\r\n"
        "11135F101,AVGO,BDZ78H9,US11135F1012,BROADCOM INC,USD,US,2391316,,0,"
        "361.99,865632478.84,1,361.99,865632478.84,9.72871265\r\n"
    )

    def test_pcf(self):
        p = VanEckProvider(HttpClient(), None)
        s = p.parse_pcf(ETFMetadata(isin="IE00BMC38736"), self.PCF,
                        content_disposition="attachment; filename=PCF_SMHPR.20260911.CSV")
        self.assertEqual(s.n_holdings, 2)
        self.assertEqual(s.holdings_date, date(2026, 9, 11))
        self.assertEqual(s.holdings[0].security_isin, "US0079031078")
        self.assertEqual(s.holdings[0].country_normalized, "United States")
        self.assertIsNone(s.holdings[0].sector_normalized)
        self.assertTrue(any("settor" in w.lower() for w in s.warnings))

    def test_etf_diverso_rifiutato(self):
        p = VanEckProvider(HttpClient(), None)
        with self.assertRaises(ProviderError):
            p.parse_pcf(ETFMetadata(isin="IE00B4L5Y983"), self.PCF)


class TestWisdomTreeParser(unittest.TestCase):
    DATA = json.dumps([
        {"dt": "2026-09-10T00:00:00.000Z", "wtClassID": 1123138, "fundTicker": "WTAI LN",
         "sectorName": "Information Technology", "assetGroup": "EQ",
         "securityTicker": "AMD US", "securityName": "Advanced Micro Devices",
         "shares": 142104, "marketValueBase": 71563574.4, "wgt": 0.0506966,
         "figi": "BBG000BBQCY0"},
        {"dt": "2026-09-10T00:00:00.000Z", "wtClassID": 1123138, "fundTicker": "WTAI LN",
         "sectorName": "Information Technology", "assetGroup": "EQ",
         "securityTicker": "MRVL US", "securityName": "Marvell Technology Inc",
         "shares": 100000, "marketValueBase": 5000000.0, "wgt": 0.0448,
         "figi": "BBG000BBQ123"},
    ])

    def test_holdings(self):
        p = WisdomTreeProvider(HttpClient(), None)
        s = p.parse_payload(ETFMetadata(isin="IE00BDVPNG13"), self.DATA)
        self.assertEqual(s.n_holdings, 2)
        self.assertEqual(s.holdings_date, date(2026, 9, 10))
        self.assertEqual(s.holdings[0].ticker, "AMD")
        self.assertIsNone(s.holdings[0].country_normalized)
        self.assertEqual(s.holdings[0].figi, "BBG000BBQCY0")
        self.assertTrue(any("paese" in w.lower() for w in s.warnings))


class TestImportManuale(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())

    def test_csv_punto_e_virgola_e_virgola_decimale(self):
        p = self.tmp / "h.csv"
        p.write_text("Security Name;ISIN;Weight (%);Country;Sector\n"
                     "APPLE INC;US0378331005;5,29;United States;Information Technology\n"
                     "NVIDIA;US67066G1040;5,53;United States;Technology\n",
                     encoding="utf-8")
        s = ManualProvider.import_file("IE00B4L5Y983", p)
        self.assertEqual(s.n_holdings, 2)
        self.assertAlmostEqual(s.holdings[0].weight, 5.29, places=4)
        self.assertEqual(s.holdings[0].security_isin, "US0378331005")

    def test_csv_malformato_solleva_errore(self):
        p = self.tmp / "bad.csv"
        p.write_text("questo non e' un file holdings\nsolo testo libero\n",
                     encoding="utf-8")
        with self.assertRaises(Exception):
            ManualProvider.import_file("IE00B4L5Y983", p)

    def test_riconoscimento_intestazioni(self):
        rows = [["Fund Name:", "Test"], [], ["Security Name", "ISIN", "Weight"],
                ["A", "US0378331005", "1"]]
        hr = guess_header_row(rows)
        self.assertEqual(hr, 2)
        m = auto_mapping(rows[hr])
        self.assertIn("name", m)
        self.assertIn("weight", m)
        self.assertIn("isin", m)

    def test_lettura_xlsx(self):
        rows, fmt = read_table(FIX / "spdr_holdings.xlsx")
        self.assertEqual(fmt, "xlsx")
        self.assertGreater(len(rows), 4)


class _FakeResponse:
    def __init__(self, status, content=b"", headers=None, url="http://x"):
        self.status_code = status
        self.content = content
        self.headers = headers or {}
        self.url = url


class TestHttpErrori(unittest.TestCase):
    """Errori di rete: HTML al posto di CSV, 403, 429, timeout."""

    def setUp(self):
        # robots.txt spento: qui si contano le richieste alla sessione finta
        # (il controllo del robots.txt ha i suoi test in test_versione_1_11_0).
        self.c = HttpClient(retries=1, rate_limit=0.0, rispetta_robots=False)

    def _patch(self, fn):
        self.c.session.request = fn

    def test_html_al_posto_di_csv(self):
        self._patch(lambda *a, **k: _FakeResponse(
            200, b"<!DOCTYPE html><html><head></head></html>",
            {"Content-Type": "text/html"}))
        with self.assertRaises(HttpError):
            self.c.get("http://x", expect="csv")

    def test_html_al_posto_di_json(self):
        self._patch(lambda *a, **k: _FakeResponse(
            200, b"<html><head><title>errore</title></head></html>",
            {"Content-Type": "text/html"}))
        with self.assertRaises(HttpError):
            self.c.get("http://x", expect="json")

    def test_contenuto_non_xlsx(self):
        self._patch(lambda *a, **k: _FakeResponse(200, b"non uno zip", {}))
        with self.assertRaises(HttpError):
            self.c.get("http://x", expect="xlsx")

    def test_403_non_viene_ritentato_e_solleva(self):
        calls = []

        def fn(*a, **k):
            calls.append(1)
            return _FakeResponse(403, b"", {})
        self._patch(fn)
        with self.assertRaises(HttpError) as ctx:
            self.c.get("http://x")
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(len(calls), 1)

    def test_429_viene_ritentato(self):
        calls = []

        def fn(*a, **k):
            calls.append(1)
            if len(calls) == 1:
                return _FakeResponse(429, b"", {"Retry-After": "0"})
            return _FakeResponse(200, b"ok", {"Content-Type": "text/csv"})
        self._patch(fn)
        r = self.c.get("http://x")
        self.assertEqual(r.status, 200)
        self.assertEqual(len(calls), 2)

    def test_timeout_diventa_httperror(self):
        def fn(*a, **k):
            raise requests.exceptions.Timeout("timeout simulato")
        self._patch(fn)
        with self.assertRaises(HttpError):
            self.c.get("http://x")

    def test_decodifica_e_hash(self):
        r = HttpResponse(url="u", status=200, content="citta'à".encode("utf-8"),
                         content_type="text/csv; charset=utf-8", headers={}, elapsed=0.0)
        self.assertIn("citt", r.text)
        self.assertEqual(len(r.sha256), 64)


if __name__ == "__main__":
    unittest.main()
