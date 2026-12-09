"""ETF sintetici UBS: collaterale, non esposizione economica (requisito #14).

Caso reale misurato il 2026-09-13:
  IE00B50XJX92  "UBS CMCI Composite SF UCITS ETF hGBP acc"
  - getConstituentsExcel -> blocco VUOTO (l'ETF e' swap-based, le posizioni
    non esistono)
  - getCollateralExcel   -> US DOLLAR, AssetType Cash, peso 100,00

Il collaterale e' quindi il 100% liquidita': non ha nulla a che vedere con
l'indice CMCI sulle materie prime. Presentarlo come esposizione del portafoglio
sarebbe una falsificazione. Il programma lo marca COLLATERAL, lo esclude dal
look-through e lo dichiara.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import unittest
from datetime import date
from pathlib import Path

from app.models.core import AssetType, BasketKind, ETFMetadata
from app.networking.http import HttpClient
from app.providers.base import ProviderError
from app.providers.ubs import UBSProvider

FIX = Path(__file__).resolve().parents[1] / "fixtures"
ISIN = "IE00B50XJX92"


class TestCollateraleUBS(unittest.TestCase):
    def setUp(self):
        self.p = UBSProvider(HttpClient(), None)
        self.meta = ETFMetadata(isin=ISIN, provider_key="815051")
        self.text = (FIX / "ubs_collateral_en.json").read_text(encoding="utf-8")

    def test_parsing_del_collaterale(self):
        s = self.p.parse_collateral(self.meta, self.text)
        self.assertEqual(s.n_holdings, 1)
        self.assertEqual(s.holdings_date, date(2026, 9, 10))
        h = s.holdings[0]
        self.assertEqual(h.name, "US DOLLAR")
        self.assertAlmostEqual(h.weight, 100.0, places=4)
        self.assertEqual(h.asset_type, AssetType.CASH)

    def test_avviso_esplicito_che_non_e_esposizione(self):
        s = self.p.parse_collateral(self.meta, self.text)
        testo = " ".join(s.warnings).upper()
        self.assertIn("COLLATERALE", testo)
        self.assertIn("NON È L'ESPOSIZIONE ECONOMICA", testo)

    def test_constituents_vuoti_danno_messaggio_comprensibile(self):
        vuoto = json.dumps({"data": {"getConstituentsExcel": {
            "isin": {"value": ISIN},
            "etfFundHoldingsLargestConstituents": {"date": "2026-09-10", "row": []}}}})
        with self.assertRaises(ProviderError) as ctx:
            self.p.parse_payload(self.meta, vuoto)
        msg = str(ctx.exception).lower()
        self.assertIn("sintetic", msg)
        self.assertIn("collaterale", msg)

    def test_mismatch_isin_rifiutato_anche_sul_collaterale(self):
        payload = json.loads(self.text)
        payload["data"]["getCollateralExcel"]["isin"]["value"] = "IE00BD4TXV59"
        with self.assertRaises(ProviderError):
            self.p.parse_collateral(self.meta, json.dumps(payload))

    def test_collaterale_assente_non_diventa_dato_vuoto(self):
        payload = {"data": {"getCollateralExcel": {
            "isin": {"value": ISIN},
            "etfFundDetailTop10CollateralHoldings": None}}}
        with self.assertRaises(ProviderError) as ctx:
            self.p.parse_collateral(self.meta, json.dumps(payload))
        self.assertIn("look-through non è possibile", str(ctx.exception))

    def test_due_fonti_dichiarate_primaria_e_collaterale(self):
        cands = self.p.discover_holdings_source(self.meta)
        self.assertEqual(len(cands), 2)
        self.assertIn("Constituents", cands[0].method)
        self.assertIn("Collateral", cands[1].method)
        self.assertEqual(cands[1].kind, "secondary")


class TestEsclusioneDalLookthrough(unittest.TestCase):
    """Un paniere di collaterale non deve mai finire nel calcolo delle aziende."""

    def test_snapshot_collaterale_non_e_affidabile(self):
        from app.models.core import HoldingsSnapshot
        s = HoldingsSnapshot(etf_isin=ISIN, basket_kind=BasketKind.COLLATERAL)
        self.assertFalse(s.lookthrough_reliable())

    def test_solo_il_portafoglio_reale_e_affidabile(self):
        from app.models.core import HoldingsSnapshot
        for kind, atteso in ((BasketKind.PORTFOLIO, True),
                             (BasketKind.COLLATERAL, False),
                             (BasketKind.SUBSTITUTE_BASKET, False),
                             (BasketKind.INDEX_CONSTITUENTS, False),
                             (BasketKind.UNKNOWN, False)):
            s = HoldingsSnapshot(etf_isin=ISIN, basket_kind=kind)
            self.assertEqual(s.lookthrough_reliable(), atteso, msg=kind.value)
