"""Lettura della "Market allocation" dalla pagina di prodotto Vanguard.

VERIFICATO REALMENTE IL 18/09/2026 su
  https://www.vanguard.co.uk/professional/product/etf/equity/9679/
      ftse-all-world-ucits-etf-usd-accumulating
  (portId 9679, Vanguard FTSE All-World UCITS ETF USD Acc)

La pagina è resa dal server: la tabella "Market allocation" è già nell'HTML,
dentro <europe-core-market-allocation-container>, e ha quattro colonne
dichiarate nell'intestazione:

    Country | Region | Fund | Benchmark | Variance +/-

La colonna **Fund** è il portafoglio del fondo: è quella confrontabile. La
colonna Benchmark è l'indice e viene letta ma tenuta separata. La data è
scritta nel blocco ("As at 31 Aug 2026") e coincide con quella delle
posizioni, che da Vanguard sono mensili: confronto a parità di data.

MISURATO, e importante: la tabella dei SETTORI ("Weighted exposure") NON è
nell'HTML: il contenitore è vuoto e viene riempito dal JavaScript. Il
programma non esegue JavaScript, quindi per i settori dichiara "non
pubblicato" invece di inventare. Anche volendo, Vanguard scrive accanto a
quella tabella che le sue categorie seguono l'**ICB**, mentre il programma
usa il GICS che Vanguard stessa pubblica riga per riga nel file delle
posizioni: sarebbero due tassonomie diverse, non due misure della stessa cosa.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime

from app.emittente.modelli import RIF_FONDO, RipartizionePubblicata, VocePubblicata
from app.i18n import N_

log = logging.getLogger(__name__)

_SEZIONE_INIZIO = "<europe-core-market-allocation-container>"
_SEZIONE_FINE = "</europe-core-market-allocation-container>"
_DATA = re.compile(r"as at\s+(\d{1,2}\s+\w{3,}\s+\d{4})", re.I)
_TAG = re.compile(r"<[^>]+>")
_RIGA = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_CELLA = re.compile(r"<(th|td)\b[^>]*>(.*?)</\1>", re.S | re.I)
_PCT = re.compile(r"^-?\d{1,3}(?:[.,]\d+)?\s*%$")

VOCI_MINIME = 3
#: L'HTML servito contiene solo le PRIME voci (misurato: 15 paesi, somma
#: 94,31 % su IE00BK5BQY34); il resto lo aggiunge il JavaScript. La tabella
#: parziale e' comunque utile - ogni voce presente e' esatta - ma non deve
#: essere scambiata per completa, ne' una somma bassa per un errore di
#: lettura. Sotto SOMMA_MIN si scarta: li' e' davvero rotta.
SOMMA_MIN, SOMMA_MAX = 50.0, 105.0
SOMMA_COMPLETA = 99.0

_MESI = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
         "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def _testo(html: str) -> str:
    return " ".join(_TAG.sub(" ", html).replace("&amp;", "&").split())


def _numero(cella: str) -> float | None:
    t = _testo(cella)
    if not _PCT.match(t):
        return None
    try:
        return float(t.rstrip("% ").replace(",", "."))
    except ValueError:
        return None


def _data(sez: str):
    m = _DATA.search(_testo(sez))
    if not m:
        return None
    pezzi = m.group(1).split()
    if len(pezzi) != 3:
        return None
    mese = _MESI.get(pezzi[1][:3].lower())
    if not mese:
        return None
    try:
        return datetime(int(pezzi[2]), mese, int(pezzi[0])).date()
    except ValueError:
        return None


def leggi(html: str, etf_isin: str, fonte_url: str) -> RipartizionePubblicata | None:
    i = html.find(_SEZIONE_INIZIO)
    if i < 0:
        return None
    j = html.find(_SEZIONE_FINE, i)
    sez = html[i:j if j > 0 else len(html)]

    righe = _RIGA.findall(sez)
    if not righe:
        return None

    # L'intestazione dice quale colonna e' il fondo: si legge, non si conta.
    intest = [_testo(c[1]).lower() for c in _CELLA.findall(righe[0])]
    try:
        col_fondo = intest.index("fund")
    except ValueError:
        log.info("Vanguard %s: la tabella non dichiara una colonna 'Fund'.", etf_isin)
        return None

    voci: list[VocePubblicata] = []
    for r in righe[1:]:
        celle = [c[1] for c in _CELLA.findall(r)]
        if len(celle) <= col_fondo:
            continue
        nome = _testo(celle[0])
        val = _numero(celle[col_fondo])
        if nome and val is not None:
            voci.append(VocePubblicata(etichetta_fonte=nome, percentuale=val))

    if len(voci) < VOCI_MINIME:
        return None
    somma = sum(v.percentuale for v in voci)
    if not (SOMMA_MIN <= somma <= SOMMA_MAX):
        log.warning("Vanguard %s: 'Market allocation' scartata, somma %.2f %%.",
                    etf_isin, somma)
        return None

    completa = somma >= SOMMA_COMPLETA
    note = [N_("Vanguard non pubblica nell'HTML la ripartizione settoriale "
               "(la costruisce il JavaScript della pagina) e la dichiara su "
               "tassonomia ICB: per i settori il confronto non è disponibile.")]
    if not completa:
        # somma col punto decimale, come prima (testo identico in italiano)
        note.append(N_("Elenco parziale: {n} paesi, somma {somma} %.").format(
                        n=len(voci), somma=f"{somma:.2f}") + " "
                    + N_("Sono le voci che Vanguard scrive nella pagina; le altre "
                         "le aggiunge il JavaScript e non sono leggibili qui."))
    _r = RipartizionePubblicata(
        etf_isin=etf_isin, documento=N_("Pagina di prodotto - Market allocation"),
        fonte_url=fonte_url, data=_data(sez), riferimento=RIF_FONDO,
        paesi=voci, settori=[], note=note, completa=completa)
    _r.calcola_decimali()
    return _r
