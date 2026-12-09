"""Test del provider Invesco sulle fixture con dati reali (API dng-api.invesco.com).

Fixture scaricate il 27/11/2026:
- invesco_shareclass_IE00B3YCGJ38.json   scheda della classe (S&P 500, sintetico)
- invesco_shareclass_IE00B579F325.json   scheda di un ETC fisico (oro)
- invesco_shareclass_not_invesco.json    risposta "{}" per un ISIN iShares
- invesco_holdings_IE00B3YCGJ38.json     paniere sostitutivo, prime 30 di 566 righe
- invesco_holdings_IE00BF2FN646.json     US Treasury 7-10 anni, completo (14 righe)
- invesco_holdings_IE00B579F325.json     ETC oro: una riga senza ISIN, data 2019
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import unittest
from datetime import date
from pathlib import Path

from app.models.core import (
    AssetType, BasketKind, DataOrigin, ETFMetadata, FetchStatus, ReplicationMethod,
)
from app.data_quality.validation import classify_basket
from app.networking.http import HttpClient
from app.providers.base import NotSupported, ProviderError
from app.providers.invesco import (
    HOLDINGS_URL, SHARECLASS_URL, WEIGHT_UNIT, InvescoProvider,
)
from app.utils.parsing import WeightUnit

FIX = Path(__file__).resolve().parents[1] / "fixtures"
SP500 = "IE00B3YCGJ38"
TREASURY = "IE00BF2FN646"
GOLD = "IE00B579F325"
ISHARES = "IE00B4L5Y983"


def _read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


class _Resp:
    def __init__(self, text: str):
        self.text = text
        self.content = text.encode("utf-8")
        self.sha256 = "0" * 64
        self.headers = {}
        self.status = 200


class _FakeHttp:
    """Risponde solo agli URL previsti e registra le richieste."""

    def __init__(self, pages: dict[str, str]):
        self.pages = pages
        self.calls: list[str] = []

    def get(self, url, **kw):
        self.calls.append(url)
        return _Resp(self.pages[url])

    def is_forced(self):
        return False


class TestInvescoResolve(unittest.TestCase):
    def setUp(self):
        self.p = InvescoProvider(HttpClient(), None)

    def test_scheda_sintetico(self):
        meta = self.p.parse_shareclass(SP500, _read("invesco_shareclass_IE00B3YCGJ38.json"))
        self.assertIsNotNone(meta)
        self.assertEqual(meta.isin, SP500)
        self.assertEqual(meta.name, "Invesco S&P 500 UCITS ETF Acc")  # non "S&amp;P"
        self.assertEqual(meta.replication, ReplicationMethod.SYNTHETIC)
        self.assertEqual(meta.ticker, "SPXS")
        self.assertEqual(meta.domicile, "IE")
        self.assertEqual(meta.currency, "USD")
        self.assertEqual(meta.asset_class, "Equity")
        self.assertAlmostEqual(meta.ter, 0.05)
        self.assertEqual(meta.provider, "Invesco")

    def test_isin_di_un_altro_emittente_da_none(self):
        """Per un ISIN non Invesco l'API risponde '{}'."""
        self.assertEqual(json.loads(_read("invesco_shareclass_not_invesco.json")), {})
        self.assertIsNone(self.p.parse_shareclass(
            ISHARES, _read("invesco_shareclass_not_invesco.json")))

    def test_scheda_di_un_altro_isin_non_viene_rivendicata(self):
        """La scheda deve dichiarare lo stesso ISIN richiesto."""
        self.assertIsNone(self.p.parse_shareclass(
            ISHARES, _read("invesco_shareclass_IE00B3YCGJ38.json")))

    def test_risposta_non_json(self):
        self.assertIsNone(self.p.parse_shareclass(SP500, "<html>errore</html>"))

    def test_resolve_una_sola_richiesta_e_hint_ignorato(self):
        http = _FakeHttp({SHARECLASS_URL.format(isin=ISHARES):
                          _read("invesco_shareclass_not_invesco.json")})
        p = InvescoProvider(http, None)
        self.assertIsNone(p.resolve_etf(ISHARES, hint="invesco"))
        self.assertEqual(len(http.calls), 1)

    def test_resolve_isin_non_valido_senza_richieste(self):
        http = _FakeHttp({})
        self.assertIsNone(InvescoProvider(http, None).resolve_etf("NONUNISIN", hint="x"))
        self.assertEqual(http.calls, [])

    def test_resolve_errore_di_rete_da_none(self):
        class _Down:
            def get(self, url, **kw):
                raise RuntimeError("rete assente")
        self.assertIsNone(InvescoProvider(_Down(), None).resolve_etf(SP500))


class TestInvescoHoldings(unittest.TestCase):
    def setUp(self):
        self.p = InvescoProvider(HttpClient(), None)
        self.synt = ETFMetadata(isin=SP500, provider_key=SP500, asset_class="Equity",
                                replication=ReplicationMethod.SYNTHETIC)
        self.bond = ETFMetadata(isin=TREASURY, provider_key=TREASURY,
                                asset_class="Fixed Income",
                                replication=ReplicationMethod.PHYSICAL)

    def test_unita_dei_pesi_dichiarata(self):
        self.assertIs(WEIGHT_UNIT, WeightUnit.PERCENT)

    def test_parsing_paniere_sintetico(self):
        s = self.p.parse_payload(self.synt, _read("invesco_holdings_IE00B3YCGJ38.json"))
        self.assertEqual(s.n_holdings, 30)
        self.assertEqual(s.holdings_date, date(2026, 11, 24))
        h = s.holdings[0]
        self.assertEqual(h.name, "APPLE INC")
        self.assertEqual(h.security_isin, "US0378331005")
        self.assertEqual(h.currency, "USD")
        # 8.23 nella fonte = 8,23%: nessuna moltiplicazione per 100
        self.assertAlmostEqual(h.weight, 8.23, places=6)
        self.assertAlmostEqual(s.sum_weights, 66.68, places=4)

    def test_somma_non_normalizzata(self):
        """Le 30 righe sono un estratto: la somma non viene forzata a 100."""
        s = self.p.parse_payload(self.synt, _read("invesco_holdings_IE00B3YCGJ38.json"))
        self.assertLess(s.sum_weights, 100.0)

    def test_sintetico_classificato_paniere_sostitutivo(self):
        s = self.p.parse_payload(self.synt, _read("invesco_holdings_IE00B3YCGJ38.json"))
        kind, notes = classify_basket(s, ReplicationMethod.SYNTHETIC)
        self.assertEqual(kind, BasketKind.SUBSTITUTE_BASKET)
        self.assertTrue(notes)

    def test_obbligazionario_fisico_completo(self):
        s = self.p.parse_payload(self.bond, _read("invesco_holdings_IE00BF2FN646.json"))
        self.assertEqual(s.n_holdings, 14)
        self.assertEqual(s.holdings_date, date(2026, 11, 25))
        self.assertAlmostEqual(s.sum_weights, 100.0, places=2)
        first, cash = s.holdings[0], s.holdings[-1]
        self.assertEqual(first.security_isin, "US91282CMM00")
        self.assertEqual(first.asset_type, AssetType.BOND)
        self.assertAlmostEqual(first.weight, 8.58, places=6)
        self.assertEqual(cash.name, "Cash and/or Derivatives")
        self.assertIsNone(cash.security_isin)
        self.assertEqual(cash.asset_type, AssetType.CASH)
        kind, _ = classify_basket(s, ReplicationMethod.PHYSICAL)
        self.assertEqual(kind, BasketKind.PORTFOLIO)

    def test_paese_e_settore_dichiarati_mancanti(self):
        s = self.p.parse_payload(self.synt, _read("invesco_holdings_IE00B3YCGJ38.json"))
        for h in s.holdings:
            self.assertIsNone(h.country_raw)
            self.assertIsNone(h.sector_raw)
            self.assertEqual(h.country_origin, DataOrigin.MISSING)
            self.assertEqual(h.sector_origin, DataOrigin.MISSING)
        self.assertTrue(any("settore e paese" in w for w in s.warnings))

    def test_data_assente_non_sostituita(self):
        payload = json.loads(_read("invesco_holdings_IE00BF2FN646.json"))
        del payload["effectiveDate"]
        s = self.p.parse_payload(self.bond, json.dumps(payload))
        self.assertIsNone(s.holdings_date)
        self.assertTrue(any("effectiveDate" in w for w in s.warnings))

    def test_risposta_vuota(self):
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.synt, "{}")

    def test_json_non_valido(self):
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.synt, "<html>disclaimer</html>")

    def test_errore_api(self):
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.synt, json.dumps(
                {"message": "Resource Not Found", "status": "error"}))

    def test_pesi_non_numerici_scartati(self):
        """Un peso in formato stringa sarebbe un cambio di formato: la riga
        viene scartata, non reinterpretata."""
        payload = json.loads(_read("invesco_holdings_IE00BF2FN646.json"))
        for r in payload["holdings"]:
            r["weight"] = str(r["weight"]).replace(".", ",")
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.bond, json.dumps(payload))


class TestInvescoETC(unittest.TestCase):
    """ETC fisico (oro): l'ISIN e' Invesco ma non esiste una composizione."""

    def setUp(self):
        self.p = InvescoProvider(HttpClient(), None)
        self.meta = self.p.parse_shareclass(GOLD, _read("invesco_shareclass_IE00B579F325.json"))

    def test_riconosciuto_come_invesco(self):
        self.assertIsNotNone(self.meta)
        self.assertEqual(self.meta.name, "Invesco Physical Gold ETC")
        self.assertEqual(self.meta.asset_class, "Physically Backed Commodity")

    def test_discovery_rifiuta_con_messaggio_chiaro(self):
        with self.assertRaises(NotSupported) as ctx:
            self.p.discover_holdings_source(self.meta)
        self.assertIn("ETC", str(ctx.exception))

    def test_get_holdings_non_scomponibile_senza_richieste(self):
        """Nella 1.6.0 un ETC resta non scomponibile: nessuna riga inventata
        e nessuna richiesta alla fonte."""
        http = _FakeHttp({})
        snap = InvescoProvider(http, None).get_holdings(self.meta)
        self.assertEqual(snap.status, FetchStatus.FAILED)
        self.assertEqual(snap.n_holdings, 0)
        self.assertIn("ETC", snap.message)
        self.assertEqual(http.calls, [])

    def test_riga_unica_senza_isin_rifiutata_anche_dal_parser(self):
        """Difesa in profondita': anche se i metadati non dicessero che e' un
        ETC, la riga 'SPOT PHYSICAL GOLD' 100% del 2019 non diventa holdings."""
        meta = ETFMetadata(isin=GOLD, provider_key=GOLD)
        with self.assertRaises(NotSupported):
            self.p.parse_payload(meta, _read("invesco_holdings_IE00B579F325.json"))


class TestInvescoFetch(unittest.TestCase):
    def test_catena_completa_offline(self):
        http = _FakeHttp({
            SHARECLASS_URL.format(isin=SP500): _read("invesco_shareclass_IE00B3YCGJ38.json"),
            HOLDINGS_URL.format(isin=SP500): _read("invesco_holdings_IE00B3YCGJ38.json"),
        })
        p = InvescoProvider(http, None)
        meta = p.resolve_etf(SP500)
        snap = p.get_holdings(meta)
        self.assertEqual(snap.status, FetchStatus.OK)
        self.assertEqual(snap.provider, "Invesco")
        self.assertEqual(snap.source_url, HOLDINGS_URL.format(isin=SP500))
        self.assertEqual(snap.replication, ReplicationMethod.SYNTHETIC)
        self.assertEqual(snap.basket_kind, BasketKind.SUBSTITUTE_BASKET)
        self.assertFalse(snap.lookthrough_reliable())
        self.assertEqual(len(http.calls), 2)


if __name__ == "__main__":
    unittest.main()
