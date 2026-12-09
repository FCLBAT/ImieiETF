"""VanEck dal solo ISIN (aggiunto il 28/11/2026): catalogo del fund explorer.

Senza la scelta "tipo di investitore" il sito restituisce UN solo prodotto;
il programma la dichiara una volta e richiede il catalogo.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json

import pytest

from app.providers.base import ProviderError
from app.providers.vaneck import CATALOG_MIN_ROWS, VanEckProvider


def _catalogo(n: int) -> str:
    fondi = [{"FundID": "UCTSMH", "ISIN": "IE00BMC38736", "TickerGroup": "ETF",
              "FundName": "VanEck Semiconductor UCITS ETF"},
             {"FundID": "TDIV", "ISIN": "NL0011683594", "TickerGroup": "ETF",
              "FundName": "VanEck Morningstar Developed Markets Dividend Leaders UCITS ETF"},
             {"FundID": "EDSOV", "ISIN": "PEP790058007", "TickerGroup": "ETF",
              "FundName": "Peru Soberano"},
             {"FundID": "UCTGDX", "ISIN": "IE00BQQP9F84", "TickerGroup": "ETF",
              "FundName": "VanEck Gold Miners UCITS ETF"},
             {"FundID": "UCTEMLC", "ISIN": "IE00BDS67326", "TickerGroup": "ETF",
              "FundName": "VanEck J.P. Morgan EM Local Currency Bond UCITS ETF"}]
    return json.dumps({"Success": True, "Result": {"FundSet": fondi[:n]}})


class _Risposta:
    def __init__(self, text):
        self.text = text


class _HttpVanEck:
    def __init__(self, accetta=True):
        self.dichiarato = False
        self.accetta = accetta
        self.chiamate = []

    def post(self, url, **kw):
        self.chiamate.append("POST")
        return _Risposta(_catalogo(5 if self.dichiarato and self.accetta else 1))

    def get(self, url, **kw):
        self.chiamate.append("GET " + url)
        self.dichiarato = True
        return _Risposta("")


def test_catalogo_conserva_la_sigla_del_fondo():
    rows = VanEckProvider.parse_catalog(_catalogo(5))
    by_isin = {r["isin"]: r for r in rows}
    # "SMH" senza "UCT" e' l'ETF americano omonimo: la chiave conserva la sigla intera
    assert by_isin["IE00BMC38736"]["provider_key"].upper().endswith("UCTSMH")
    assert by_isin["IE00BMC38736"]["ticker"] == "SMH"


def test_catalogo_incompleto_dichiara_il_tipo_di_investitore_una_volta():
    http = _HttpVanEck()
    rows = VanEckProvider(http, store=None)._catalog_rows()
    assert len(rows) >= CATALOG_MIN_ROWS
    assert [c.split(" ")[0] for c in http.chiamate] == ["POST", "GET", "POST"]
    assert "audience=retail" in http.chiamate[1]


def test_catalogo_che_resta_incompleto_non_viene_salvato():
    with pytest.raises(ProviderError):
        VanEckProvider(_HttpVanEck(accetta=False), store=None)._catalog_rows()
