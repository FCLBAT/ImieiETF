"""ETF a leva o inversi (dalla 1.6.0).

Gli emittenti supportati che li offrono (Amundi, Xtrackers) li costruiscono
tutti con uno swap: per il programma sono ETF sintetici, esclusi dalle
aggregazioni come gli altri. Vanno però riconosciuti e segnalati, perché
la loro esposizione ha un SEGNO (un inverso guadagna quando l'indice scende)
e un MOLTIPLICATORE (un 2x espone per il 200% del valore investito ogni
giorno): sommarli come se fossero un normale ETF darebbe numeri falsi.

Il fattore si legge SOLO dal nome ufficiale del prodotto ("Daily (2x)
Leveraged", "(-1x) Inverse", "ShortDAX x2"). Un nome che dice "short" o
"inverse" senza un numero dà un ETF inverso con fattore non indicato: il
programma non lo indovina.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.i18n import N_

_FATTORE = re.compile(r"\(?\s*(?P<segno>[-–])?\s*(?P<n>\d+(?:[.,]\d+)?)\s*x\s*\)?", re.I)
_FATTORE_DOPO_X = re.compile(r"\bx\s*(?P<n>\d+(?:[.,]\d+)?)\b", re.I)
# "Short" vale "inverso" solo se non descrive la DURATA dei titoli: "Short
# Term", "Short Duration", "Short Maturity", "Short-Dated" e "Ultra Short"
# sono ETF obbligazionari a breve scadenza, non prodotti inversi (fino alla
# 1.6.3 venivano esclusi dalle aggregazioni come se lo fossero).
_INVERSO = re.compile(
    r"(?<!ultra)(?<!ultra )(?<!ultra-)\bshort(?![\s\-]*(?:term|duration|maturity|dated|dur\b))"
    r"|inverse|invers[oi]\b|\bbear\b", re.I)
_LEVA = re.compile(r"leverag|\blev\b|leva\b|\bbull\b|\d\s*x\b|\bx\s*\d", re.I)


@dataclass
class Leva:
    fattore: float | None        # con segno: -2.0 = inverso a leva 2; None = non indicato
    inverso: bool
    testo: str                   # spiegazione in italiano

    @property
    def descrizione(self) -> str:
        if self.fattore is not None:
            from app.utils.formato import separatore_decimale
            n = f"{abs(self.fattore):g}".replace(".", separatore_decimale())
            return (N_("inverso -{n}x") if self.inverso else N_("a leva {n}x")).format(n=n)
        return N_("inverso (fattore non indicato nel nome)") if self.inverso else N_("a leva")


def leggi_leva(nome: str | None) -> Leva | None:
    """Leva o inversione dal nome ufficiale; None per un ETF normale."""
    if not nome:
        return None
    t = str(nome)
    inverso = bool(_INVERSO.search(t))
    leva = bool(_LEVA.search(t))
    if not inverso and not leva:
        return None
    fattore = None
    m = _FATTORE.search(t)
    if m and float(m.group("n").replace(",", ".")) not in (0.0,):
        fattore = float(m.group("n").replace(",", "."))
        if m.group("segno"):
            inverso = True
    else:
        m2 = _FATTORE_DOPO_X.search(t)
        if m2:
            fattore = float(m2.group("n").replace(",", "."))
    if fattore is not None and fattore <= 1.0 and not inverso:
        # "1x" senza "short/inverse" non e' una leva
        return None
    if fattore is not None and inverso:
        fattore = -abs(fattore)
    testo = N_("Prodotto a leva o inverso secondo il nome ufficiale: l'esposizione ha un segno e "
               "un moltiplicatore giornaliero, può superare il 100% del valore investito o essere "
               "negativa. Escluso dalle aggregazioni (replica tramite swap).")
    return Leva(fattore, inverso, testo)
