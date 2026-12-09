"""Lettura delle ripartizioni pubblicate da SPDR / State Street.

VERIFICATO REALMENTE IL 19/09/2026 su IE00BFY0GT14 (SPDR MSCI World UCITS
ETF Acc), pagina ssga.com/uk/en_gb/intermediary/etfs/...

La pagina è resa dal server e porta i due dati in forma JSON dentro campi
nascosti, che è la forma migliore in cui trovarli: ci sono i valori a piena
precisione, non solo quelli arrotondati della tabella.

  <input type="hidden" id="fund-geographical-breakdown" value="{...}">
  <input type="hidden" id="fund-sector-breakdown"       value="{...}">

  {"label":"Fund Geographical Weights",
   "asOfDate":"as of 17 Sep 2026",
   "attrArray":[{"name":{"value":"United States"},
                 "weight":{"value":"72.53%","originalValue":"72.526819"}}, ...]}

Due cose lette e non dedotte: l'etichetta comincia per **Fund**, quindi
descrive il portafoglio del fondo e non l'indice (i campi corrispondenti
dell'indice si chiamano `index-...`); e la data, 17 Sep 2026, è la stessa
delle posizioni scaricate lo stesso giorno.
"""
from __future__ import annotations

import html
import json
import logging
import re
from datetime import datetime

from app.emittente.modelli import (
    RIF_FONDO, RIF_INDICE, RIF_SCONOSCIUTO, RipartizionePubblicata, VocePubblicata,
)
from app.i18n import N_

log = logging.getLogger(__name__)

CAMPO_PAESI = "fund-geographical-breakdown"
CAMPO_SETTORI = "fund-sector-breakdown"

_INPUT = r'<input[^>]*id="{campo}"[^>]*value="([^"]*)"'
_DATA = re.compile(r"(\d{1,2})\s+([A-Za-z]{3,})\s+(\d{4})")

_MESI = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
         "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}

VOCI_MINIME = 3
SOMMA_MIN, SOMMA_MAX = 95.0, 105.0


def _blocco(html_pagina: str, campo: str) -> dict | None:
    m = re.search(_INPUT.format(campo=re.escape(campo)), html_pagina)
    if not m:
        return None
    try:
        return json.loads(html.unescape(m.group(1)))
    except ValueError as exc:
        log.info("SPDR: campo %s non interpretabile (%s)", campo, exc)
        return None


def _voci(blocco: dict) -> list[VocePubblicata]:
    out = []
    for v in blocco.get("attrArray") or []:
        nome = ((v.get("name") or {}).get("value") or "").strip()
        peso = (v.get("weight") or {})
        grezzo = peso.get("originalValue") or peso.get("value") or ""
        try:
            valore = float(str(grezzo).replace("%", "").replace(",", "").strip())
        except ValueError:
            continue
        if nome:
            out.append(VocePubblicata(etichetta_fonte=nome, percentuale=valore))
    return out


def _riferimento(blocco: dict) -> str:
    etichetta = str(blocco.get("label") or "").strip().lower()
    if etichetta.startswith("fund"):
        return RIF_FONDO
    if etichetta.startswith("index") or "benchmark" in etichetta:
        return RIF_INDICE
    return RIF_SCONOSCIUTO


def _data(blocco: dict):
    m = _DATA.search(str(blocco.get("asOfDate") or blocco.get("asOfDateSimple") or ""))
    if not m:
        return None
    mese = _MESI.get(m.group(2)[:3].lower())
    if not mese:
        return None
    try:
        return datetime(int(m.group(3)), mese, int(m.group(1))).date()
    except ValueError:
        return None


def _accettabile(voci: list[VocePubblicata]) -> bool:
    if len(voci) < VOCI_MINIME:
        return False
    return SOMMA_MIN <= sum(v.percentuale for v in voci) <= SOMMA_MAX


def leggi(html_pagina: str, etf_isin: str, fonte_url: str) -> RipartizionePubblicata | None:
    bp = _blocco(html_pagina, CAMPO_PAESI)
    bs = _blocco(html_pagina, CAMPO_SETTORI)
    if bp is None and bs is None:
        return None

    paesi = _voci(bp) if bp else []
    settori = _voci(bs) if bs else []
    if not _accettabile(paesi):
        paesi = []
    if not _accettabile(settori):
        settori = []
    if not paesi and not settori:
        return None

    riferimenti = {_riferimento(b) for b, v in ((bp, paesi), (bs, settori)) if b and v}
    rif = riferimenti.pop() if len(riferimenti) == 1 else RIF_SCONOSCIUTO
    data = _data(bp if paesi and bp else bs)

    note = []
    if not paesi:
        note.append(N_("SPDR non pubblica qui una ripartizione geografica leggibile."))
    if not settori:
        note.append(N_("SPDR non pubblica qui una ripartizione settoriale leggibile."))

    _r = RipartizionePubblicata(
        etf_isin=etf_isin, documento=N_("Pagina di prodotto - Sector / Geographical Weights"),
        fonte_url=fonte_url, data=data, riferimento=rif,
        paesi=paesi, settori=settori, note=note)
    _r.calcola_decimali()
    return _r
