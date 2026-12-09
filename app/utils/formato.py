"""Formattazione dei numeri e delle date per tutto ciò che l'utente legge.

Una sola regola in tutto il programma, quella della lingua dell'interfaccia
(dalla 1.9.0; prima solo italiano):

    italiano   1.234,56   28,44%    06/12/2026
    inglese    1,234.56   28.44%    06/12/2026
    francese   1 234,56   28,44 %   06/12/2026   (spazi non separabili)
    tedesco    1.234,56   28,44 %   06.12.2026
    spagnolo   1.234,56   28,44 %   06/12/2026

Prima della 1.2.1 convivevano tre stili (140 000.00 EUR, 9.320 EUR e il
fuorviante 2.374.31 EUR). Le esportazioni CSV ed Excel restano numeriche:
questa formattazione riguarda solo la lettura.
"""
from __future__ import annotations

from math import isfinite

from app import i18n

#: (separatore delle migliaia, separatore decimale, spazio prima di %)
_STILI = {
    "it": (".", ",", ""),
    "en": (",", ".", ""),
    "fr": (" ", ",", " "),
    "de": (".", ",", " "),
    "es": (".", ",", " "),
}


def _stile() -> tuple[str, str, str]:
    return _STILI.get(i18n.lingua(), _STILI["it"])


def separatore_decimale() -> str:
    return _stile()[1]


def numero(v, decimali: int = 2, *, segno: bool = False) -> str:
    """1234.5 -> '1.234,50' (in italiano). Valori non numerici -> '-'."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return "-"
    if not isfinite(x):
        return "-"
    if round(x, decimali) == 0:
        x = 0.0                       # niente "-0,00" né "+0,00"
        segno = False
    testo = f"{x:{'+' if segno else ''},.{max(0, int(decimali))}f}"
    migliaia, decimale, _ = _stile()
    if (migliaia, decimale) == (",", "."):
        return testo
    return testo.replace(",", "\x00").replace(".", decimale).replace("\x00", migliaia)


def importo(v, valuta: str = "EUR", decimali: int = 2) -> str:
    """1234.5 -> '1.234,50 EUR'."""
    testo = numero(v, decimali)
    return testo if testo == "-" else f"{testo} {valuta}".rstrip()


def percentuale(v, decimali: int = 2, *, segno: bool = False) -> str:
    """28.441 -> '28,44%' (in francese, tedesco e spagnolo '28,44 %')."""
    testo = numero(v, decimali, segno=segno)
    return testo if testo == "-" else f"{testo}{_stile()[2]}%"


def _formato_data(breve: bool, ora: bool) -> str:
    sep = "." if i18n.lingua() == "de" else "/"
    giorno = f"%d{sep}%m" + ("." if sep == "." and breve else "")
    testo = giorno if breve else f"%d{sep}%m{sep}%Y"
    return testo + (" %H:%M" if ora else "")


def data(d, vuoto: str = "") -> str:
    """date/datetime -> '06/12/2026' (tedesco '06.12.2026'); None -> ``vuoto``."""
    return d.strftime(_formato_data(False, False)) if d else vuoto


def data_ora(d, vuoto: str = "") -> str:
    """datetime -> '06/12/2026 14:05'."""
    return d.strftime(_formato_data(False, True)) if d else vuoto


def data_breve(d, vuoto: str = "") -> str:
    """date -> '06/12' (tedesco '06.12.')."""
    return d.strftime(_formato_data(True, False)) if d else vuoto


def data_ora_breve(d, vuoto: str = "") -> str:
    """datetime -> '06/12 14:05' (tedesco '06.12. 14:05')."""
    return d.strftime(_formato_data(True, True)) if d else vuoto


_ACCENTATE = {"a": "à", "e": "è", "i": "ì", "o": "ò", "u": "ù"}
#: Parole che nei messaggi del programma sono scritte con l'apostrofo al posto
#: dell'accento. Si lavora su un elenco chiuso (più le terminazioni "-ta'" e
#: "-ra'", come societa', qualita', sara') per non toccare mai le virgolette
#: di chiusura: "premi 'Aggiorna dati'" deve restare tale.
_PAROLE = {"e": "è", "piu": "più", "puo": "può", "gia": "già", "cosi": "così",
           "pero": "però", "perche": "perché", "poiche": "poiché", "affinche": "affinché",
           "nonche": "nonché", "finche": "finché", "benche": "benché", "cioe": "cioè",
           "cio": "ciò", "giu": "giù", "lunedi": "lunedì", "eta": "età", "si": "sì",
           "martedi": "martedì", "mercoledi": "mercoledì", "giovedi": "giovedì",
           "venerdi": "venerdì"}
_RE_APOSTROFO = None


def accenti(testo: str) -> str:
    """Come accenti_italiani(), ma solo con l'interfaccia in italiano (dalla 1.9.0).

    Nelle altre lingue i testi mostrati sono già tradotti, e un apostrofo dopo una
    parola ("Press 'Update data' to...") non è un accento da correggere.
    """
    from app.i18n import lingua
    if lingua() != "it":
        return testo or ""
    return accenti_italiani(testo)


def accenti_italiani(testo: str) -> str:
    """Testi italiani: l'apostrofo usato al posto dell'accento diventa la lettera accentata.

    Nel programma i messaggi usavano l'apostrofo al posto dell'accento (scelta
    storica, robusta con qualunque codifica); i messaggi salvati da versioni
    precedenti possono ancora averlo. Nei documenti per l'utente si usano le
    lettere accentate. Elisioni ("dell'emittente", "l'ETF") e virgolette
    ("'Aggiorna dati'") non sono toccate.
    """
    global _RE_APOSTROFO
    if not testo or "'" not in testo:
        return testo or ""
    import re
    if _RE_APOSTROFO is None:
        _RE_APOSTROFO = re.compile(r"\b([A-Za-z]+)'(?![A-Za-z])")

    def sostituisci(m):
        parola = m.group(1)
        basso = parola.lower()
        if basso in _PAROLE:
            nuova = _PAROLE[basso]
        elif len(basso) > 3 and basso.endswith(("ta", "ra")):
            nuova = basso[:-1] + "à"
        else:
            return m.group(0)
        if parola.isupper() and len(parola) > 1:
            return nuova.upper()
        return nuova[0].upper() + nuova[1:] if parola[0].isupper() else nuova

    return _RE_APOSTROFO.sub(sostituisci, testo)
