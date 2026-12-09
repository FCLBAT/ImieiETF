"""ETF del portafoglio forse chiusi o fusi (dalla 1.10.0).

Due segnali, calcolati sul PC con i dati già salvati (nessuna richiesta in rete):

1. CATALOGO DELL'EMITTENTE. Durante «Aggiorna dati» il programma rilegge, al
   più una volta al giorno, il catalogo degli ETF di ogni emittente. Per gli
   emittenti che pubblicano il catalogo completo (iShares, Amundi, Vanguard,
   SPDR, HSBC, Franklin Templeton) ogni lettura COMPLETA viene registrata
   (providers/base.segna_catalogo_completo). Se un ETF del portafoglio c'era
   in una lettura precedente e manca nell'ultima lettura completa, di solito il
   fondo è stato chiuso (liquidato), fuso in un altro o ritirato dalla vendita.
   Non si segnala nulla se il catalogo letto è molto più piccolo della volta
   prima (meno dell'80% dei prodotti): sarebbe un catalogo arrivato a metà.
   Gli altri emittenti (UBS, Xtrackers, J.P. Morgan...) non pubblicano un
   catalogo completo leggibile: per loro vale solo il segnale delle notizie.

2. NOTIZIE. Una notizia dell'archivio cita l'ETF e parla della sua chiusura o
   fusione (app/notizie/chiusure.py).

Il programma non può sapere se il fondo è davvero chiuso: dice che cosa ha
visto e dove controllare.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

#: emittenti di cui il programma legge il catalogo COMPLETO (chiavi dei provider)
EMITTENTI_CATALOGO_COMPLETO = frozenset({"ishares", "amundi", "vanguard", "spdr", "hsbc",
                                         "franklin"})
#: una riga del catalogo scritta da questa lettura ha la sua stessa ora (salvo i
#: secondi di scrittura): più vecchia di così, l'ETF in quella lettura non c'era
MARGINE = timedelta(hours=1)
#: lettura con meno prodotti di così rispetto alla precedente: sospetta, nessun segnale
QUOTA_MINIMA = 0.8

CATALOGO = "catalogo"
NOTIZIE = "notizie"


@dataclass
class SegnaleChiusura:
    isin: str
    fonte: str                                # CATALOGO o NOTIZIE
    emittente: str = ""                       # nome dell'emittente (catalogo)
    letto_il: datetime | None = None          # ultima lettura completa del catalogo
    visto_il: datetime | None = None          # ultima lettura in cui l'ETF c'era
    notizie: list = field(default_factory=list)   # Notizia, dalla più recente


def _data(valore) -> datetime | None:
    if isinstance(valore, datetime):
        return valore
    try:
        return datetime.fromisoformat(str(valore))
    except (TypeError, ValueError):
        return None


def assenza_dal_catalogo(store, isin: str, chiave_emittente: str | None,
                         nome_emittente: str = "") -> SegnaleChiusura | None:
    """Segnale se l'ETF manca dall'ultima lettura completa del catalogo del suo emittente."""
    if store is None or chiave_emittente not in EMITTENTI_CATALOGO_COMPLETO:
        return None
    try:
        info = store.index_complete_info(chiave_emittente)
        riga = store.lookup_provider_index(isin.upper(), chiave_emittente)
    except Exception:                                 # noqa: BLE001 - archivio vecchio o finto
        return None
    if not info or not riga:
        return None
    n, n_prima = info.get("n") or 0, info.get("n_prima")
    if n <= 0 or (n_prima and n < QUOTA_MINIMA * n_prima):
        return None
    letto, visto = _data(info.get("quando")), _data(riga.get("updated_at"))
    if letto is None or visto is None or visto >= letto - MARGINE:
        return None
    return SegnaleChiusura(isin=isin.upper(), fonte=CATALOGO, emittente=nome_emittente,
                           letto_il=letto, visto_il=visto)
