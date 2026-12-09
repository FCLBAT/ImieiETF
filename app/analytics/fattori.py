"""Fattori della parte azionaria (dalla 1.5.0).

Tre informazioni, tutte da fonti dell'emittente e mai stimate:

  * DIMENSIONE delle aziende (grandi, medie, piccole): dal segmento di
    capitalizzazione dell'INDICE che l'ETF replica, come lo dichiara il
    nome dell'indice (MSCI "Small Cap", "IMI", S&P 500, FTSE All-World...)
    secondo il regolamento pubblico del fornitore dell'indice. Un indice
    il cui nome non dice il segmento resta "non classificato".
  * STILE (value, growth, qualità, dividendi, bassa volatilità, settoriale,
    ESG...): dalle stesse parole nel nome dell'indice.
  * VALUTAZIONE: rapporto prezzo/utili (P/E) e prezzo/valore contabile (P/B)
    che l'emittente pubblica per il fondo o per l'indice. Gli emittenti li
    calcolano in modi diversi (utili degli ultimi 12 mesi o attesi, tetti
    diversi ai valori estremi): il programma li tiene distinti per tipo e
    calcola il valore del portafoglio solo fra quelli dello stesso tipo, con
    la media armonica ponderata sugli euro (il metodo con cui si aggrega un
    rapporto prezzo/utili: equivale a sommare prezzi e utili).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.i18n import N_

# --------------------------------------------------------------- dimensione
GRANDI = N_("Grandi aziende")
GRANDI_MEDIE = N_("Grandi e medie aziende")
MEDIE = N_("Medie aziende")
PICCOLE = N_("Piccole aziende")
PICCOLE_MEDIE = N_("Piccole e medie aziende")
TUTTE = N_("Grandi, medie e piccole aziende")
DIM_NON_CLASSIFICATA = N_("Non classificato")
DIMENSIONI = [GRANDI, GRANDI_MEDIE, TUTTE, MEDIE, PICCOLE_MEDIE, PICCOLE, DIM_NON_CLASSIFICATA]

#: (regola, dimensione): la prima che corrisponde vale. L'ordine conta:
#: "Large & Mid Cap" prima di "Large Cap", "Small Cap" prima di "MSCI World".
_REGOLE_DIMENSIONE: list[tuple[re.Pattern, str]] = [
    (re.compile(r"small\s*(?:&|and)\s*mid|smid\b", re.I), PICCOLE_MEDIE),
    (re.compile(r"small[\s\-]?cap|smallcap|russell\s*2000|s&p\s*smallcap|\bsmall\s+companies"
                r"|ftse\s*small|stoxx\s*europe\s*small|msci\s+[a-z\s]*\bsmall\b", re.I), PICCOLE),
    (re.compile(r"micro[\s\-]?cap", re.I), PICCOLE),
    (re.compile(r"large\s*(?:&|and|/|-)\s*mid|large\s*mid", re.I), GRANDI_MEDIE),
    (re.compile(r"mid[\s\-]?cap|midcap|s&p\s*400|ftse\s*250\b|\bmdax\b", re.I), MEDIE),
    (re.compile(r"\bimi\b|investable\s+market|all[\s\-]?cap|total\s+(?:stock\s+)?market"
                r"|russell\s*3000|s&p\s*total\s+market|crsp\s+us\s+total|stoxx\s*europe\s*600"
                r"|s&p\s*composite\s*1500", re.I), TUTTE),
    (re.compile(r"large[\s\-]?cap|s&p\s*500\b|nasdaq[\s\-]*100|euro\s*stoxx\s*50\b"
                r"|stoxx\s*europe\s*50\b|dow\s*jones\s*industrial|ftse\s*100\b|\bdax\b"
                r"|cac\s*40|ftse\s*mib|\bsmi\b|nikkei\s*225|topix\s*(?:100|core)|ibex\s*35"
                r"|aex\b|s&p/asx\s*200|hang\s*seng\b", re.I), GRANDI),
    # indici "standard" MSCI e FTSE: per regolamento grandi e medie aziende
    (re.compile(r"\bmsci\b", re.I), GRANDI_MEDIE),
    (re.compile(r"ftse\s+(?:all[\s\-]?world|developed|emerging|world|north\s+america|"
                r"usa|europe|japan|asia|global\s+(?!all))", re.I), GRANDI_MEDIE),
    (re.compile(r"solactive\s+gbs\s+.*large", re.I), GRANDI_MEDIE),
]


def dimensione_da_indice(indice: str | None) -> str:
    if not indice:
        return DIM_NON_CLASSIFICATA
    for regola, dim in _REGOLE_DIMENSIONE:
        if regola.search(indice):
            return dim
    return DIM_NON_CLASSIFICATA


# -------------------------------------------------------------------- stile
STILE_MERCATO = N_("Mercato (pesi per capitalizzazione)")
STILE_NON_CLASSIFICATO = N_("Non classificato")
_REGOLE_STILE: list[tuple[re.Pattern, str]] = [
    (re.compile(r"min(?:imum)?\.?\s*vol", re.I), N_("Bassa volatilità")),
    (re.compile(r"multi[\s\-]?factor|diversified\s+multiple", re.I), N_("Multifattoriale")),
    (re.compile(r"\bquality\b(?!\s+income)", re.I), N_("Qualità")),
    (re.compile(r"momentum", re.I), N_("Momentum")),
    (re.compile(r"\bvalue\b|enhanced\s+value", re.I), N_("Value")),
    (re.compile(r"\bgrowth\b", re.I), N_("Growth")),
    (re.compile(r"dividend|aristocrat|high\s+yield(?!\s+(?:bond|corp))|quality\s+income|"
                r"equity\s+income|\bincome\b", re.I), N_("Dividendi")),
    (re.compile(r"equal[\s\-]?weight", re.I), N_("Pesi uguali")),
    (re.compile(r"information\s+technology|\btech(?:nology)?\b|health\s*care|healthcare|"
                r"financials|\benergy\b|utilities|semiconductor|consumer\s+(?:staples|"
                r"discretionary)|industrials|materials|real\s+estate|reit|communication|"
                r"telecom|banks|biotech|robotics|automation|clean\s+energy|water|cyber|"
                r"artificial\s+intelligence|\bai\b|defen[cs]e|infrastructure|gold\s+miners|"
                r"digital|blockchain|ecommerce|e-commerce|cloud", re.I), N_("Settoriale o tematico")),
]
_ESG = re.compile(r"\besg\b|\bsri\b|screened|paris[\s\-]?aligned|climate|sustainab|"
                  r"\bctb\b|\bpab\b|low\s+carbon|green|social|responsible|ethical|"
                  r"net\s+zero|transition", re.I)


def stile_da_indice(indice: str | None) -> str:
    """Stile dal nome dell'indice; senza nome nulla si può dire (non classificato)."""
    if not indice:
        return STILE_NON_CLASSIFICATO
    for regola, stile in _REGOLE_STILE:
        if regola.search(indice):
            return stile
    return STILE_MERCATO


def esg_da_indice(indice: str | None) -> bool:
    return bool(indice and _ESG.search(indice))


# --------------------------------------------------------------- risultato
@dataclass
class FattoreETF:
    isin: str
    nome: str
    valore_azionario: float             # euro della parte azionaria in questo ETF
    indice: str | None
    fonte_indice: str                   # "indice dichiarato dall'emittente" / "nome dell'ETF"
    dimensione: str
    stile: str
    esg: bool
    pe: float | None = None
    pb: float | None = None
    tipo_pe: str | None = None          # "storico (ultimi 12 mesi)", "atteso (anno successivo)"
    base_pe: str | None = None          # "fondo" / "indice"
    data_pe: object | None = None
    emittente: str | None = None


@dataclass
class VoceFattore:
    etichetta: str
    valore: float = 0.0
    etf: list[str] = field(default_factory=list)

    def pct_di(self, totale: float) -> float:
        return 100.0 * self.valore / totale if totale else 0.0


@dataclass
class Valutazione:
    tipo: str                           # tipo di P/E aggregato
    pe: float | None
    pb: float | None
    valore_coperto_pe: float
    valore_coperto_pb: float
    n_etf: int


@dataclass
class AnalisiFattori:
    etf: list[FattoreETF] = field(default_factory=list)
    totale_azionario: float = 0.0
    dimensioni: list[VoceFattore] = field(default_factory=list)
    stili: list[VoceFattore] = field(default_factory=list)
    valore_esg: float = 0.0
    valutazioni: list[Valutazione] = field(default_factory=list)

    def copertura(self, valore: float) -> float:
        return 100.0 * valore / self.totale_azionario if self.totale_azionario else 0.0


def _armonica(coppie: list[tuple[float, float]]) -> float | None:
    """Media armonica ponderata: sum(w) / sum(w / x), solo x > 0."""
    coppie = [(w, x) for w, x in coppie if x is not None and x > 0 and w > 0]
    if not coppie:
        return None
    den = sum(w / x for w, x in coppie)
    return sum(w for w, _ in coppie) / den if den else None


def analizza_fattori(valori_azionari: dict[str, float], profili: dict | None = None,
                     metadati: dict | None = None, nomi: dict | None = None) -> AnalisiFattori:
    """valori_azionari: isin -> euro della parte azionaria (ETF solo azionari o misti)."""
    profili = profili or {}
    metadati = metadati or {}
    nomi = nomi or {}
    out = AnalisiFattori()
    dims: dict[str, VoceFattore] = {}
    stili: dict[str, VoceFattore] = {}
    for isin, valore in valori_azionari.items():
        if valore <= 0:
            continue
        prof = profili.get(isin)
        meta = metadati.get(isin)
        nome = nomi.get(isin) or getattr(meta, "name", None) or getattr(prof, "nome", None) or isin
        from app.emittente.profilo import nome_pulito
        indice = nome_pulito(getattr(prof, "indice", None))
        fonte = N_("indice dichiarato dall'emittente")
        if not indice:
            indice = nome if nome != isin else None
            fonte = N_("nome dell'ETF (l'emittente non indica l'indice in forma leggibile)")
        dim = dimensione_da_indice(indice)
        stile = stile_da_indice(indice)
        f = FattoreETF(isin=isin, nome=nome, valore_azionario=valore, indice=indice,
                       fonte_indice=fonte, dimensione=dim, stile=stile,
                       esg=esg_da_indice(indice),
                       pe=getattr(prof, "pe", None), pb=getattr(prof, "pb", None),
                       tipo_pe=getattr(prof, "tipo_pe", None),
                       base_pe=getattr(prof, "base_pe", None),
                       data_pe=getattr(prof, "data_valutazioni", None),
                       emittente=getattr(meta, "provider", None) or getattr(prof, "emittente", None))
        if f.pe is not None and f.tipo_pe is None:
            f.tipo_pe = N_("non indicato dall'emittente")
        out.etf.append(f)
        out.totale_azionario += valore
        dims.setdefault(dim, VoceFattore(dim)).valore += valore
        dims[dim].etf.append(isin)
        stili.setdefault(stile, VoceFattore(stile)).valore += valore
        stili[stile].etf.append(isin)
        if f.esg:
            out.valore_esg += valore
    ordine = {d: i for i, d in enumerate(DIMENSIONI)}
    out.dimensioni = sorted(dims.values(), key=lambda v: (v.etichetta == DIM_NON_CLASSIFICATA,
                                                          -v.valore, ordine.get(v.etichetta, 99)))
    out.stili = sorted(stili.values(), key=lambda v: (v.etichetta == STILE_NON_CLASSIFICATO,
                                                      -v.valore))
    out.etf.sort(key=lambda f: -f.valore_azionario)
    # valutazione per tipo di P/E (mai mescolare tipi diversi)
    tipi: dict[str, list[FattoreETF]] = {}
    for f in out.etf:
        if f.pe is not None or f.pb is not None:
            tipi.setdefault(f.tipo_pe or N_("non indicato dall'emittente"), []).append(f)
    for tipo, voci in sorted(tipi.items(), key=lambda kv: -sum(f.valore_azionario
                                                               for f in kv[1])):
        out.valutazioni.append(Valutazione(
            tipo=tipo,
            pe=_armonica([(f.valore_azionario, f.pe) for f in voci]),
            pb=_armonica([(f.valore_azionario, f.pb) for f in voci]),
            valore_coperto_pe=sum(f.valore_azionario for f in voci if f.pe and f.pe > 0),
            valore_coperto_pb=sum(f.valore_azionario for f in voci if f.pb and f.pb > 0),
            n_etf=len(voci)))
    return out
