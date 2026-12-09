"""Concentrazione del portafoglio o di un singolo ETF (dalla 1.6.0).

Per aziende, paesi e settori si misura quanto pesano le prime voci. Due basi,
sempre dichiarate:

  * "sul portafoglio": esposizione / valore TOTALE del portafoglio (la stessa
    percentuale delle tabelle). La parte non classificata o non scomponibile
    resta fuori dalle prime voci e la copertura lo dice;
  * "sul classificato": esposizione / somma delle sole voci classificate.
    Serve all'indice di Herfindahl-Hirschman (HHI = somma dei quadrati delle
    quote, da 0 a 1) e al "numero equivalente" di voci (1 / HHI): due misure
    che hanno senso solo su quote che sommano a 1.

Le voci "Non classificato" e simili non sono una voce: non entrano mai nelle
prime N e non entrano nell'HHI.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.analytics.aggregation import BOND_NO_SECTOR, UNCLASSIFIED
from app.i18n import N_

NON_VOCI = {UNCLASSIFIED, BOND_NO_SECTOR, "Non classificato",
            "Obbligazioni (settore non applicabile)"}
SOGLIE = (1, 5, 10, 20)


@dataclass
class Concentrazione:
    dimensione: str                       # "aziende" | "paesi" | "settori"
    base: str                             # testo della base usata
    totale: float                         # denominatore "sul portafoglio"
    classificato: float                   # somma delle voci classificate
    voci: list[tuple[str, float]] = field(default_factory=list)   # (etichetta, esposizione)
    quote_prime: dict[int, float] = field(default_factory=dict)   # N -> % sul portafoglio
    quote_prime_classificato: dict[int, float] = field(default_factory=dict)
    hhi: float | None = None
    numero_equivalente: float | None = None

    @property
    def copertura(self) -> float:
        """% del denominatore attribuita a voci classificate."""
        return 100.0 * self.classificato / self.totale if self.totale else 0.0

    @property
    def n_voci(self) -> int:
        return len(self.voci)


def calcola(voci: list[tuple[str, float]], totale: float, dimensione: str,
            base: str = N_("valore totale del portafoglio")) -> Concentrazione:
    """voci: (etichetta, esposizione) anche non ordinate; totale: denominatore."""
    valide = sorted(((e, v) for e, v in voci if e not in NON_VOCI), key=lambda x: -x[1])
    classificato = sum(v for _e, v in valide)
    c = Concentrazione(dimensione=dimensione, base=base, totale=totale,
                       classificato=classificato, voci=valide)
    for n in SOGLIE:
        somma = sum(v for _e, v in valide[:n])
        c.quote_prime[n] = 100.0 * somma / totale if totale else 0.0
        c.quote_prime_classificato[n] = 100.0 * somma / classificato if classificato else 0.0
    positivi = [v for _e, v in valide if v > 0]
    base_hhi = sum(positivi)
    if base_hhi > 0 and len(positivi) == len(valide):
        c.hhi = sum((v / base_hhi) ** 2 for v in positivi)
        c.numero_equivalente = 1.0 / c.hhi if c.hhi else None
    return c


def del_portafoglio(res) -> dict[str, Concentrazione]:
    """Concentrazione per aziende, paesi e settori dell'analisi del portafoglio."""
    tot = res.portfolio_value or 0.0
    return {
        "aziende": calcola([(c.name, c.exposure) for c in res.companies], tot, "aziende"),
        "paesi": calcola([(b.label, b.exposure) for b in res.countries], tot, "paesi"),
        "settori": calcola([(b.label, b.exposure) for b in res.sectors], tot, "settori"),
    }


def del_fondo(scheda) -> dict[str, Concentrazione]:
    """Concentrazione di un singolo ETF dalla sua scheda (pesi % del fondo)."""
    titoli = [(p.nome, p.peso) for p in scheda.posizioni
              if p.tipo not in ("Liquidità", "Future/derivato", "Swap", "Derivato",
                                "Credito", "Debito", "Collaterale")]
    base = N_("patrimonio del fondo (100%)")
    return {
        "aziende": calcola(titoli, 100.0, "aziende", base),
        "paesi": calcola([(v.etichetta, v.peso) for v in scheda.paesi], 100.0, "paesi", base),
        "settori": calcola([(v.etichetta, v.peso) for v in scheda.settori], 100.0, "settori",
                           base),
    }
