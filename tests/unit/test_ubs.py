"""Test del provider UBS sulle fixture con dati reali (instId 1694907).

Le due fixture contengono la STESSA risposta reale richiesta con due locale
diversi: en_IT_RETL (punto decimale) e it_IT_RETL (virgola decimale). Servono a
bloccare per sempre l'errore di interpretazione numerica descritto nel
requisito #41.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import unittest
from datetime import date
from pathlib import Path

from app.models.core import DataOrigin, ETFMetadata
from app.networking.http import HttpClient
from app.providers.base import ProviderError
from app.providers.ubs import LOCALE, SGMT_KEY, UBSProvider, parse_dot_decimal

FIX = Path(__file__).resolve().parents[1] / "fixtures"
ISIN = "IE00BD4TXV59"


class TestUBSParser(unittest.TestCase):
    def setUp(self):
        self.p = UBSProvider(HttpClient(), None)
        self.meta = ETFMetadata(isin=ISIN, provider_key="1694907")
        self.en = (FIX / "ubs_constituents_en.json").read_text(encoding="utf-8")
        self.it = (FIX / "ubs_constituents_it.json").read_text(encoding="utf-8")

    def test_parsing_di_base(self):
        s = self.p.parse_payload(self.meta, self.en)
        self.assertEqual(s.n_holdings, 10)
        self.assertEqual(s.holdings_date, date(2026, 9, 9))
        h = s.holdings[0]
        self.assertEqual(h.name, "NVIDIA CORP")
        self.assertEqual(h.security_isin, "US67066G1040")
        self.assertEqual(h.sedol, "2379504")
        self.assertEqual(h.currency, "USD")
        self.assertAlmostEqual(h.weight, 5.67481, places=5)

    def test_etichetta_dieci_non_limita_le_righe(self):
        """La fonte etichetta il blocco '10 Largest Basket Positions' ma contiene
        tutte le posizioni (1180 nella risposta reale). Il parser conta le righe,
        non si fida dell'etichetta."""
        payload = json.loads(self.en)
        block = payload["data"]["getConstituentsExcel"]["etfFundHoldingsLargestConstituents"]
        self.assertIn("10", block["label"])
        s = self.p.parse_payload(self.meta, self.en)
        self.assertEqual(s.n_holdings, len([r for r in block["row"] if r["type"] == "data"]))

    # ------------------------------------------------------------------
    # REQUISITO #41 - formato decimale. Questo e' il test critico.
    # ------------------------------------------------------------------
    def test_parser_a_punto_decimale(self):
        self.assertAlmostEqual(parse_dot_decimal("5.67481"), 5.67481, places=5)
        self.assertAlmostEqual(parse_dot_decimal("1,027.77"), 1027.77, places=2)
        self.assertAlmostEqual(parse_dot_decimal("12"), 12.0)
        self.assertAlmostEqual(parse_dot_decimal(3.5), 3.5)

    def test_virgola_decimale_rifiutata_non_reinterpretata(self):
        """Il caso che causerebbe l'errore da 100.000x.

        '5,67481' in formato italiano vale 5,67. Un parser che togliesse le
        virgole leggerebbe 567481. Qui deve restituire None: dato mancante e
        warning, mai un numero sbagliato accettato in silenzio.
        """
        self.assertIsNone(parse_dot_decimal("5,67481"))
        self.assertIsNone(parse_dot_decimal("1.234,56"))

    def test_payload_italiano_non_produce_pesi_gonfiati(self):
        """Con la fixture in locale italiano il parser rifiuta tutte le righe
        invece di produrre una somma pesi di 9.874.280."""
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.meta, self.it)

    def test_somma_pesi_non_normalizzata(self):
        """Le 10 righe sono un estratto: la somma non viene forzata a 100."""
        s = self.p.parse_payload(self.meta, self.en)
        self.assertLess(s.sum_weights, 100.0)
        self.assertGreater(s.sum_weights, 0.0)

    # ------------------------------------------------------------------
    def test_due_classi_alphabet_hanno_isin_distinti(self):
        s = self.p.parse_payload(self.meta, self.en)
        alpha = [h for h in s.holdings if h.name.startswith("ALPHABET")]
        self.assertEqual(len(alpha), 2)
        self.assertEqual({h.security_isin for h in alpha},
                         {"US02079K3059", "US02079K1079"})

    def test_settore_e_paese_dichiarati_mancanti(self):
        """UBS non pubblica settore e paese: devono restare MISSING, non
        essere dedotti."""
        s = self.p.parse_payload(self.meta, self.en)
        for h in s.holdings:
            self.assertIsNone(h.sector_raw)
            self.assertIsNone(h.country_raw)
            self.assertEqual(h.sector_origin, DataOrigin.MISSING)
            self.assertEqual(h.country_origin, DataOrigin.MISSING)
        self.assertTrue(any("settore e paese" in w for w in s.warnings))

    def test_mismatch_isin_rifiutato_fail_closed(self):
        """Se il file appartiene a un altro ETF i dati vanno rifiutati, non usati."""
        payload = json.loads(self.en)
        payload["data"]["getConstituentsExcel"]["isin"]["value"] = "IE00B4L5Y983"
        with self.assertRaises(ProviderError) as ctx:
            self.p.parse_payload(self.meta, json.dumps(payload))
        self.assertIn("Mismatch", str(ctx.exception))

    def test_json_non_valido(self):
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.meta, "<html>disclaimer</html>")

    def test_errori_graphql_propagati(self):
        payload = json.dumps({"errors": [{"message": "Missing or invalid Authorization header"}]})
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.meta, payload)

    def test_blocco_vuoto(self):
        payload = json.dumps({"data": {"getConstituentsExcel": {
            "isin": {"value": ISIN},
            "etfFundHoldingsLargestConstituents": {"date": "2026-09-09", "row": []}}}})
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.meta, payload)

    def test_costanti_di_segmento(self):
        """Valori letti dalla configurazione pubblica della pagina UBS."""
        self.assertEqual(SGMT_KEY, "etf.emwh")
        self.assertTrue(LOCALE.startswith("en_"),
                        "il locale deve essere inglese per avere il punto decimale")
