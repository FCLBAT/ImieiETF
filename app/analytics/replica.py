"""Metodo di replica di un ETF e FONTE della classificazione (dalla 1.6.0).

Fino alla 1.5.0 la replica arrivava solo dai cataloghi che la dichiarano
(Amundi, UBS, Xtrackers). Per iShares, SPDR, Vanguard, HSBC e J.P. Morgan
restava "non dichiarata" anche quando la pagina di prodotto dell'emittente la
scrive in chiaro ("Struttura del prodotto: Fisico", "Investment method:
Physical"): il paniere veniva allora classificato solo guardando il file.

Qui si mettono insieme le dichiarazioni, in quest'ordine:

1. il catalogo o l'API dell'emittente (campo strutturato);
2. la pagina di prodotto dell'emittente (testo letto nel profilo);
3. nient'altro: se nessuna fonte la dichiara, la replica è NON DETERMINATA e
   lo si spiega. Non si deduce mai dal file delle posizioni, né dal nome.

REGOLA SULL'IBRIDA. "Ibrida" si assegna solo se l'emittente lo scrive
("Hybrid", "physical and synthetic"). Campionamento, copertura valutaria o uso
occasionale di derivati NON bastano: sono tecniche di una replica fisica.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.i18n import N_
from app.models.core import ReplicationMethod

#: Etichette in italiano (le stesse in tutta l'interfaccia e negli export).
ETICHETTE = {
    ReplicationMethod.PHYSICAL: N_("Fisica"),
    ReplicationMethod.SYNTHETIC: N_("Sintetica (swap)"),
    ReplicationMethod.HYBRID: N_("Ibrida (fisica e swap)"),
    ReplicationMethod.UNKNOWN: N_("Non determinata"),
}
#: Le stesse in minuscolo, come compaiono dentro le frasi (``.lower()``).
_ETICHETTE_MINUSCOLE = {
    ReplicationMethod.PHYSICAL: N_("fisica"),
    ReplicationMethod.SYNTHETIC: N_("sintetica (swap)"),
    ReplicationMethod.HYBRID: N_("ibrida (fisica e swap)"),
    ReplicationMethod.UNKNOWN: N_("non determinata"),
}

# L'ordine conta: un testo "physical and synthetic" contiene anche "physical".
_IBRIDA = re.compile(r"\bhybrid|\bibrid|physical\s+and\s+synthetic|fisica\s+e\s+sintetica", re.I)
#: Niente "derivati": l'uso occasionale di derivati (copertura valutaria,
#: future per la liquidita') non rende sintetico un fondo fisico.
_SINTETICA = re.compile(
    r"synthet|sintetic|synthetisch|\bswap|indirect|indirett|indirekt", re.I)
#: Testi che dichiarano una replica fisica. "Optimised", "sampling", "full
#: replication" sono TECNICHE di replica fisica (il fondo detiene i titoli,
#: tutti o un campione): SPDR le scrive senza la parola "fisica".
_FISICA = re.compile(
    r"physic|\bfisic|fysiek|physisch|\bdirect\b|\bdiretta|\bdirekt|full\s+replication|"
    r"replica\s+completa|optimi[sz]ed|ottimizzat|sampl|campionat|replicated|"
    r"physical\s+replication", re.I)


def replica_da_testo(testo: str | None) -> ReplicationMethod:
    """Metodo di replica da un testo dell'emittente; UNKNOWN se non riconosciuto."""
    if not testo:
        return ReplicationMethod.UNKNOWN
    t = str(testo).strip()
    if not t or t in ("-", "n/a", "N/A"):
        return ReplicationMethod.UNKNOWN
    if _IBRIDA.search(t):
        return ReplicationMethod.HYBRID
    if _SINTETICA.search(t):
        return ReplicationMethod.SYNTHETIC
    if _FISICA.search(t):
        return ReplicationMethod.PHYSICAL
    return ReplicationMethod.UNKNOWN


@dataclass
class ReplicaDeterminata:
    metodo: ReplicationMethod
    #: da dove viene: "catalogo/API dell'emittente", "pagina di prodotto
    #: dell'emittente", "non dichiarata"
    fonte: str
    #: il testo come lo scrive l'emittente (se c'e')
    testo_fonte: str | None = None
    spiegazione: str = ""
    #: vero se due fonti dell'emittente dicono cose diverse
    in_conflitto: bool = False

    @property
    def etichetta(self) -> str:
        return ETICHETTE[self.metodo]

    @property
    def descrizione(self) -> str:
        """Riga per l'interfaccia: metodo, fonte e testo originale."""
        if self.testo_fonte:
            return f"{self.etichetta} - " + N_("{fonte} («{testo}»)").format(
                fonte=self.fonte, testo=self.testo_fonte)
        return f"{self.etichetta} - {self.fonte}"


def determina_replica(meta=None, profilo=None) -> ReplicaDeterminata:
    """Replica dichiarata dall'emittente, con la sua fonte. Mai dedotta."""
    dal_catalogo = getattr(meta, "replication", ReplicationMethod.UNKNOWN) if meta else None
    if not isinstance(dal_catalogo, ReplicationMethod):
        dal_catalogo = ReplicationMethod.UNKNOWN
    emittente = (getattr(meta, "provider", None) or getattr(profilo, "emittente", None)
                 or N_("l'emittente"))
    testi = []
    if profilo is not None:
        for campo in ("replica", "metodo_replica"):
            v = getattr(profilo, campo, None)
            if v and str(v).strip() not in ("-", ""):
                testi.append(str(v).strip())
    dalla_pagina = ReplicationMethod.UNKNOWN
    testo_pagina = None
    # "Struttura del prodotto" prevale su "Metodologia": e' il campo che dice
    # fisico/sintetico; la metodologia dice come (completa, campionamento).
    for t in testi:
        m = replica_da_testo(t)
        if m != ReplicationMethod.UNKNOWN:
            dalla_pagina, testo_pagina = m, t
            break

    if dal_catalogo != ReplicationMethod.UNKNOWN:
        conflitto = (dalla_pagina != ReplicationMethod.UNKNOWN and dalla_pagina != dal_catalogo)
        if conflitto:
            # una sola frase-modello: le due parti si leggono insieme
            spiegazione = N_(
                "Dichiarata da {emittente} nel catalogo/API ufficiale. La pagina di prodotto "
                "scrive «{testo}» ({metodo}): le due fonti dell'emittente non coincidono, vale "
                "il campo strutturato del catalogo.").format(
                    emittente=emittente, testo=testo_pagina,
                    metodo=_ETICHETTE_MINUSCOLE.get(dalla_pagina)
                    or ETICHETTE[dalla_pagina].lower())
        else:
            spiegazione = N_("Dichiarata da {emittente} nel catalogo/API ufficiale.").format(
                emittente=emittente)
        return ReplicaDeterminata(dal_catalogo, N_("catalogo/API dell'emittente"),
                                  testo_pagina if conflitto else None, spiegazione, conflitto)
    if dalla_pagina != ReplicationMethod.UNKNOWN:
        return ReplicaDeterminata(
            dalla_pagina, N_("pagina di prodotto dell'emittente"), testo_pagina,
            N_("Dichiarata da {emittente} nella scheda del fondo.").format(emittente=emittente))
    if testi:
        return ReplicaDeterminata(
            ReplicationMethod.UNKNOWN, N_("non riconosciuta"), "; ".join(testi),
            N_("L'emittente scrive un testo che il programma non sa ricondurre con certezza a "
               "fisica, sintetica o ibrida: la replica resta non determinata."))
    return ReplicaDeterminata(
        ReplicationMethod.UNKNOWN, N_("non dichiarata"),
        None,
        N_("Nessuna fonte letta dal programma dichiara il metodo di replica (catalogo e scheda "
           "del fondo). Non viene dedotto dal file delle posizioni né dal nome del fondo."))
