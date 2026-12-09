"""Costo complessivo del portafoglio (dalla 1.5.0).

Il costo di un ETF è il TER (Total Expense Ratio, o "costi correnti", OCF)
che l'emittente dichiara: una percentuale annua che il fondo preleva dal
proprio patrimonio, giorno per giorno. NON è una spesa addebitata a parte:
è già compresa nel valore della quota (NAV). Il programma mostra quanto
pesa in euro l'anno sugli importi dell'utente:

    costo annuo dell'ETF        = importo x TER / 100
    TER medio del portafoglio   = somma(importo x TER) / somma(importi con TER noto)

Il TER si legge, nell'ordine, dal profilo dell'emittente (pagina o API del
prodotto, con la data della lettura) e dal catalogo dell'emittente usato
per riconoscere l'ETF. Un ETF di cui l'emittente non pubblica il TER in una
forma leggibile resta SENZA costo e la copertura lo dichiara: non si stima
nulla e il TER medio si calcola solo sulla parte coperta, dicendolo.

Non sono compresi: commissioni del broker, differenza denaro/lettera,
imposte (bollo, capital gain), costi di transazione interni del fondo che
il TER non include. La guida lo spiega.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from app.i18n import N_


@dataclass
class CostoETF:
    isin: str
    nome: str
    importo: float
    ter: float | None                 # % annua
    fonte: str = ""                   # "pagina dell'emittente", "catalogo dell'emittente"
    letto_il: datetime | date | None = None
    emittente: str | None = None

    @property
    def costo_annuo(self) -> float | None:
        return self.importo * self.ter / 100.0 if self.ter is not None else None


@dataclass
class CostiPortafoglio:
    voci: list[CostoETF] = field(default_factory=list)
    importo_totale: float = 0.0
    importo_coperto: float = 0.0

    @property
    def costo_annuo(self) -> float:
        """Euro l'anno sugli ETF con TER noto (gli altri non sono stimati)."""
        return sum(v.costo_annuo or 0.0 for v in self.voci)

    @property
    def ter_medio(self) -> float | None:
        """TER medio ponderato sugli importi, solo sugli ETF con TER noto."""
        if self.importo_coperto <= 0:
            return None
        return 100.0 * self.costo_annuo / self.importo_coperto

    @property
    def copertura(self) -> float:
        """% del portafoglio (in euro) di cui si conosce il TER."""
        return 100.0 * self.importo_coperto / self.importo_totale if self.importo_totale else 0.0

    @property
    def mancanti(self) -> list[CostoETF]:
        return [v for v in self.voci if v.ter is None]

    @property
    def completo(self) -> bool:
        return bool(self.voci) and not self.mancanti


def _ter_valido(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    # Un TER e' una percentuale annua piccola e non negativa: valori fuori da
    # 0-5% sono errori di lettura della fonte, non costi (si scartano).
    if x != x or x < 0 or x > 5:
        return None
    return x


def ter_di(isin: str, profilo=None, meta=None) -> tuple[float | None, str, object | None]:
    """(TER %, fonte, data della lettura) per un ETF."""
    if profilo is not None:
        ter = _ter_valido(getattr(profilo, "ter", None))
        if ter is not None:
            return (ter, getattr(profilo, "fonte_ter", None)
                    or N_("pagina del prodotto dell'emittente"),
                    getattr(profilo, "letto_il", None))
    if meta is not None:
        ter = _ter_valido(getattr(meta, "ter", None))
        if ter is not None:
            return ter, N_("catalogo dell'emittente"), getattr(meta, "aggiornato_il", None)
    return None, N_("non pubblicato in forma leggibile dall'emittente"), None


def calcola_costi(portfolio, profili: dict | None = None, metadati: dict | None = None,
                  nomi: dict | None = None) -> CostiPortafoglio:
    """Costi di ogni ETF e del portafoglio.

    profili: isin -> ProfiloETF; metadati: isin -> ETFMetadata; nomi: isin -> nome.
    """
    profili = profili or {}
    metadati = metadati or {}
    nomi = nomi or {}
    out = CostiPortafoglio()
    for pos in portfolio.positions:
        isin = pos.isin.upper()
        prof = profili.get(isin)
        meta = metadati.get(isin)
        ter, fonte, quando = ter_di(isin, prof, meta)
        nome = (nomi.get(isin) or getattr(meta, "name", None) or getattr(prof, "nome", None)
                or isin)
        emittente = getattr(meta, "provider", None) or getattr(prof, "emittente", None)
        voce = CostoETF(isin=isin, nome=nome, importo=float(pos.amount), ter=ter, fonte=fonte,
                        letto_il=quando, emittente=emittente)
        out.voci.append(voce)
        out.importo_totale += voce.importo
        if ter is not None:
            out.importo_coperto += voce.importo
    out.voci.sort(key=lambda v: -(v.costo_annuo or -1.0))
    return out


def frase_costi(c: CostiPortafoglio) -> str:
    """Una frase in italiano per dashboard e report."""
    from app.utils.formato import importo, percentuale
    if not c.voci:
        return N_("Nessun ETF nel portafoglio.")
    if c.ter_medio is None:
        return N_("Nessun emittente del portafoglio pubblica il TER in una forma leggibile: "
                  "il costo non è calcolabile.")
    if c.completo:
        return N_("TER medio ponderato {ter}: circa {costo} l'anno sull'intero portafoglio "
                  "(già compresi nel valore delle quote).").format(
                      ter=percentuale(c.ter_medio, 3), costo=importo(c.costo_annuo))
    return N_("TER medio ponderato {ter}: circa {costo} l'anno sul {copertura} del portafoglio "
              "di cui si conosce il TER; per {n} ETF l'emittente non lo pubblica in forma "
              "leggibile (non stimato).").format(
                  ter=percentuale(c.ter_medio, 3), costo=importo(c.costo_annuo),
                  copertura=percentuale(c.copertura, 1), n=len(c.mancanti))
