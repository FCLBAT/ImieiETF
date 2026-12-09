"""Lettura delle "Ripartizioni per esposizione" dalla pagina di prodotto iShares.

VERIFICATO REALMENTE IL 18/09/2026 su due prodotti del sito italiano retail:

  IE00B5BMR087 (Core S&P 500, portfolioId 253743)
  IE00B4L5Y983 (Core MSCI World, portfolioId 251882)

La sezione ha id="exposureBreakdowns" ed è resa dal server dentro l'HTML
della pagina. I dati NON vanno letti dalla tabella: sono già in forma JSON
dentro uno <script>, una variabile per scheda:

  var tabsSectorDataChart =[{"name": "fund","index": 0,"legendIndex": 0,
     "data": [{"name": "IT","y": 38.32,"rank" : 0}, ...]}];

Tre cose importanti, tutte LETTE e non dedotte:

  * il nome della serie dice a cosa si riferisce: "fund" il portafoglio del
    fondo, "index"/"benchmark" l'indice. La tabella lo ripete negli attributi
    data-has-fund / data-has-index.
  * la data è quella scritta nella sezione ("al 17/09/2026") e coincide con
    la data delle posizioni: è un confronto a parità di data.
  * il denominatore è "% del valore di mercato" e include la riga
    "Liquidità e/o derivati" (0,30 % sul Core S&P 500): iShares NON
    normalizza sui soli titoli. È quindi la percentuale sul FONDO INTERO a
    essere confrontabile, non quella sui soli titoli.

Su entrambi i prodotti provati esiste solo la scheda "Settore": iShares non
pubblica qui la ripartizione geografica. Per i paesi il programma dichiara
"non pubblicato" invece di inventare un confronto.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime

from app.emittente.modelli import (
    RIF_FONDO, RIF_INDICE, RIF_SCONOSCIUTO, RipartizionePubblicata, VocePubblicata,
)
from app.i18n import N_

log = logging.getLogger(__name__)

_SEZIONE = 'id="exposureBreakdowns"'
_VAR = re.compile(r"var\s+tabs(\w+?)DataChart\s*=\s*(\[.*?\]);", re.S)
_DATA = re.compile(r'component-date-list">\s*(?:al|as of|alla data del)?\s*'
                   r'(\d{2}/\d{2}/\d{4})', re.I)

#: scheda della pagina -> dimensione del programma. Le schede non elencate
#: (valuta, scadenza, rating) non hanno una controparte e vengono ignorate.
_DIMENSIONI = {
    "sector": "settori",
    "country": "paesi",
    "geography": "paesi",
    "geographic": "paesi",
}

VOCI_MINIME = 3
SOMMA_MIN, SOMMA_MAX = 95.0, 105.0


def _riferimento(nome_serie: str) -> str:
    n = (nome_serie or "").strip().lower()
    if n in ("fund", "fondo", "portfolio", "portafoglio"):
        return RIF_FONDO
    if n in ("index", "indice", "benchmark"):
        return RIF_INDICE
    return RIF_SCONOSCIUTO


def _sezione(html: str) -> str | None:
    i = html.find(_SEZIONE)
    if i < 0:
        return None
    # la sezione successiva comincia con un altro data-componentName
    j = html.find('data-componentName=', i + len(_SEZIONE))
    return html[i:j if j > 0 else len(html)]


def leggi(html: str, etf_isin: str, fonte_url: str) -> RipartizionePubblicata | None:
    """Estrae le ripartizioni pubblicate. None se la sezione non c'è."""
    sez = _sezione(html)
    if not sez:
        log.info("iShares %s: la pagina non contiene 'Ripartizioni per esposizione'.",
                 etf_isin)
        return None

    data = None
    m = _DATA.search(sez)
    if m:
        try:
            data = datetime.strptime(m.group(1), "%d/%m/%Y").date()
        except ValueError:
            data = None

    per_dimensione: dict[str, tuple[str, list[VocePubblicata]]] = {}
    note: list[str] = []
    for scheda, blob in _VAR.findall(sez):
        dim = _DIMENSIONI.get(scheda.strip().lower())
        if dim is None:
            continue
        try:
            serie = json.loads(blob)
        except ValueError as exc:
            note.append(N_("Scheda «{scheda}» non interpretabile: {errore}").format(
                scheda=scheda, errore=exc))
            continue
        for s in serie:
            if not isinstance(s, dict):
                continue
            rif = _riferimento(s.get("name", ""))
            voci = [VocePubblicata(etichetta_fonte=str(d.get("name") or "").strip(),
                                   percentuale=float(d.get("y")))
                    for d in (s.get("data") or [])
                    if d.get("name") is not None and d.get("y") is not None]
            if len(voci) < VOCI_MINIME:
                continue
            somma = sum(v.percentuale for v in voci)
            if not (SOMMA_MIN <= somma <= SOMMA_MAX):
                # somma col punto decimale, come prima (testo identico in italiano)
                note.append(N_("Scheda «{scheda}» scartata: somma {somma} %, "
                               "fuori dall'intervallo accettabile.").format(
                                   scheda=scheda, somma=f"{somma:.2f}"))
                continue
            # a parita' di dimensione si preferisce la serie del FONDO
            precedente = per_dimensione.get(dim)
            if precedente is None or (precedente[0] != RIF_FONDO and rif == RIF_FONDO):
                per_dimensione[dim] = (rif, voci)

    if not per_dimensione:
        return None

    riferimenti = {r for r, _ in per_dimensione.values()}
    rif = riferimenti.pop() if len(riferimenti) == 1 else RIF_SCONOSCIUTO
    if len(riferimenti) > 0:
        note.append(N_("Le schede dichiarano riferimenti diversi fra loro."))

    _r = RipartizionePubblicata(
        etf_isin=etf_isin, documento=N_("Pagina di prodotto - Ripartizioni per esposizione"),
        fonte_url=fonte_url, data=data, riferimento=rif,
        paesi=per_dimensione.get("paesi", (None, []))[1],
        settori=per_dimensione.get("settori", (None, []))[1],
        note=note)
    _r.calcola_decimali()
    return _r


def ripartizioni_obbligazionarie(html: str):
    """Ripartizioni per RATING e per SCADENZA del fondo (ETF obbligazionari).

    Dalla 1.4.0. MISURATO il 28/10/2026 sulle pagine italiane di IE00B4WXJJ64,
    IE00B3F81R35 e IE00076HZIP3: nella stessa sezione "Ripartizioni per
    esposizione" ci sono le schede "Maturity" (fasce "0 - 1 anni" ... "20+
    anni") e "Rating" ("AAA Rated" ... "BBB Rated", più "Liquidità e/o
    derivati" e "Non classificato"), con la serie "fund".

    Restituisce (rating, scadenze, data): rating come [(classe, %)] con la
    classe normalizzata (AAA, AA, ...; le righe che non sono un rating sono
    tenute fuori), scadenze come [(fascia come la scrive iShares, %)].
    """
    from app.analytics.normalization import normalize_rating

    sez = _sezione(html)
    if not sez:
        return [], [], None
    data = None
    m = _DATA.search(sez)
    if m:
        try:
            data = datetime.strptime(m.group(1), "%d/%m/%Y").date()
        except ValueError:
            data = None
    rating: list[tuple[str, float]] = []
    scadenze: list[tuple[str, float]] = []
    for scheda, blob in _VAR.findall(sez):
        nome = scheda.strip().lower()
        if nome not in ("rating", "maturity", "creditrating", "credit"):
            continue
        try:
            serie = json.loads(blob)
        except ValueError:
            continue
        fondo = next((s for s in serie if isinstance(s, dict)
                      and _riferimento(s.get("name", "")) == RIF_FONDO), None)
        if fondo is None:
            continue
        for d in fondo.get("data") or []:
            etichetta = str(d.get("name") or "").strip()
            valore = d.get("y")
            if not etichetta or valore is None:
                continue
            if nome == "maturity":
                if "cash" in etichetta.lower() or "liquid" in etichetta.lower():
                    continue
                scadenze.append((etichetta, float(valore)))
            else:
                classe = normalize_rating(etichetta)
                if classe:
                    rating.append((classe, float(valore)))
                elif not re.search(r"(?i)cash|liquid|deriv|contant", etichetta):
                    # Dalla 1.7.0 la quota "senza rating" del fondo resta tale
                    # ("NR"): prima veniva scartata e ridistribuita fra le
                    # classi con rating, gonfiando l'investment grade.
                    rating.append(("NR", float(valore)))
    return rating, scadenze, data
