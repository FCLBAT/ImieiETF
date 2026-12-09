"""Test di parsing numeri, percentuali, date, ISIN, tipi di strumento.

Scritti con unittest: funzionano sia con `pytest` sia con `python -m unittest`.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import unittest
from datetime import date

from app.models.core import AssetType
from app.utils.parsing import (
    classify_asset_type, is_valid_isin, normalize_weight_series, parse_date,
    parse_number, weights_are_fractions,
)


class TestNumbers(unittest.TestCase):
    def test_decimale_europeo(self):
        self.assertAlmostEqual(parse_number("1.234,56"), 1234.56)
        self.assertAlmostEqual(parse_number("4,82"), 4.82)
        self.assertAlmostEqual(parse_number("0,05"), 0.05)

    def test_decimale_us(self):
        self.assertAlmostEqual(parse_number("1,234.56"), 1234.56)
        self.assertAlmostEqual(parse_number("5.53"), 5.53)

    def test_simbolo_percentuale(self):
        self.assertAlmostEqual(parse_number("4,82%"), 4.82)
        self.assertAlmostEqual(parse_number("  7.50 % "), 7.50)

    def test_separatori_esotici(self):
        self.assertAlmostEqual(parse_number("1 234,56"), 1234.56)
        self.assertAlmostEqual(parse_number("1'234.56"), 1234.56)
        self.assertAlmostEqual(parse_number("1.234.567,89"), 1234567.89)

    def test_negativi_e_parentesi(self):
        self.assertAlmostEqual(parse_number("(1.5)"), -1.5)
        self.assertAlmostEqual(parse_number("-0,25"), -0.25)

    def test_valori_non_numerici(self):
        for v in ["-", "--", "", "n/a", "N/A", None, "None"]:
            self.assertIsNone(parse_number(v), msg=repr(v))

    def test_passthrough_numerico(self):
        self.assertAlmostEqual(parse_number(1234.5), 1234.5)
        self.assertAlmostEqual(parse_number(7), 7.0)


class TestWeights(unittest.TestCase):
    def test_riconosce_frazioni(self):
        self.assertTrue(weights_are_fractions([0.5, 0.3, 0.2]))
        self.assertFalse(weights_are_fractions([50.0, 30.0, 20.0]))

    def test_converte_frazioni_in_percentuali(self):
        self.assertEqual(normalize_weight_series([0.5, 0.3, 0.2]), [50.0, 30.0, 20.0])

    def test_lascia_invariate_le_percentuali(self):
        self.assertEqual(normalize_weight_series([50.0, 30.0, 20.0]), [50.0, 30.0, 20.0])

    def test_gestisce_i_none(self):
        self.assertEqual(normalize_weight_series([0.5, None, 0.5]), [50.0, None, 50.0])


class TestDates(unittest.TestCase):
    def test_formati_emittenti(self):
        casi = {
            "2026-09-10": date(2026, 9, 10),
            "20260910": date(2026, 9, 10),
            "10/09/2026": date(2026, 9, 10),
            "10.09.2026": date(2026, 9, 10),
            "10-Sep-2026": date(2026, 9, 10),
            '"10/Sept/2026"': date(2026, 9, 10),
            "Sep 10, 2026": date(2026, 9, 10),
            "2026-09-10T00:00:00.000Z": date(2026, 9, 10),
            "31 JUL 2026": date(2026, 7, 31),
        }
        for k, v in casi.items():
            self.assertEqual(parse_date(k), v, msg=k)

    def test_valori_non_data(self):
        for v in ["", None, "non una data", "-"]:
            self.assertIsNone(parse_date(v), msg=repr(v))


class TestISIN(unittest.TestCase):
    def test_isin_validi(self):
        for i in ["IE00B4L5Y983", "US67066G1040", "LU1681043599", "IE00BJ0KDQ92",
                  "NL0010273215", "JP3633400001"]:
            self.assertTrue(is_valid_isin(i), msg=i)

    def test_isin_non_validi(self):
        for i in ["IE00B4L5Y984", "IE00B4L5Y98", "", None, "XXXX", "1E00B4L5Y983"]:
            self.assertFalse(is_valid_isin(i), msg=repr(i))


class TestAssetType(unittest.TestCase):
    def test_classificazione(self):
        self.assertEqual(classify_asset_type("Equity"), AssetType.EQUITY)
        self.assertEqual(classify_asset_type("EQUITY_ORDINARY"), AssetType.EQUITY)
        self.assertEqual(classify_asset_type("Cash and/or Derivatives"), AssetType.CASH)
        self.assertEqual(classify_asset_type("Total Return Swap"), AssetType.SWAP)
        self.assertEqual(classify_asset_type("Government Bond"), AssetType.BOND)
        self.assertEqual(classify_asset_type(None, name="USD CASH"), AssetType.CASH)
        self.assertEqual(classify_asset_type(None), AssetType.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
