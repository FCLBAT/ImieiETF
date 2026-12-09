"""Analisi della parte obbligazionaria del portafoglio (dalla 1.4.0).

Gli ETF obbligazionari si guardano dentro come quelli azionari, ma le domande
sono diverse: non "quanto ho in Nestlé" ma "quanto ho prestato all'Italia",
"a chi" (Stati, enti pubblici, banche, imprese), "fino a quando" (le
scadenze), "in che valuta" e "con che merito di credito" (il rating).

Regole, le stesse del resto del programma:

  * ogni numero viene dalle posizioni pubblicate dall'emittente, moltiplicate
    per l'importo investito nell'ETF: esposizione = importo x peso / 100;
  * un dato che la fonte non pubblica resta "non disponibile", con la quota
    che rappresenta: nessuna stima;
  * le medie (vita residua, cedola) si calcolano SOLO sulle posizioni che
    hanno il dato, e la copertura viene sempre mostrata accanto;
  * duration e rendimento a scadenza NON si calcolano: richiedono prezzi e
    flussi di cassa che le fonti non pubblicano per ogni titolo. Si usano
    quelli DICHIARATI dall'emittente per l'ETF, pesati per l'importo, e si
    dice da dove vengono.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from app.analytics.dedup import security_key
from app.analytics.normalization import (
    FASCE_SCADENZA, RATING_CLASSI, SCADENZA_NON_PUBBLICATA, SOVRANAZIONALE,
    anni_alla_scadenza, fascia_scadenza, is_sovranazionale, normalize_rating,
)
from app.i18n import N_
from app.models.core import AssetType, DataOrigin
from app.utils.formato import percentuale

NON_CLASSIFICATO = N_("Non classificato")
SENZA_RATING = N_("Rating non pubblicato")
VALUTA_NON_DICHIARATA = N_("Valuta non dichiarata")


@dataclass
class Voce:
    """Una riga di ripartizione: etichetta (chiave interna) ed esposizione in euro."""

    etichetta: str
    esposizione: float = 0.0

    def pct_di(self, totale: float) -> float:
        return 100.0 * self.esposizione / totale if totale else 0.0


@dataclass
class ContributoETF:
    etf_isin: str
    etf_nome: str
    esposizione: float
    peso_nell_etf: float


@dataclass
class TitoloObbligazionario:
    chiave: tuple[str, str]
    nome: str
    isin: str | None = None
    paese: str | None = None             # canonico, SOVRANAZIONALE o None
    categoria: str | None = None
    scadenza: date | None = None
    cedola: float | None = None
    rating: str | None = None            # come scritto dalla fonte
    classe_rating: str | None = None
    valuta: str | None = None
    esposizione: float = 0.0
    contributi: list[ContributoETF] = field(default_factory=list)
    dati_completati: bool = False        # qualche campo viene da un altro emittente

    @property
    def n_etf(self) -> int:
        return len({c.etf_isin for c in self.contributi})


@dataclass
class ETFObbligazionario:
    """Riepilogo di un ETF della parte obbligazionaria."""

    isin: str
    nome: str
    importo: float
    incluso: bool                        # scomposto nei singoli titoli
    data_posizioni: date | None = None
    n_titoli: int = 0
    quota_titoli: float = 0.0            # % dell'ETF in obbligazioni (non cassa/derivati)
    vita_residua: float | None = None    # anni, media ponderata calcolata
    copertura_vita: float = 0.0
    cedola_media: float | None = None
    copertura_cedola: float = 0.0
    duration: float | None = None        # dichiarata dall'emittente
    rendimento: float | None = None      # dichiarato dall'emittente (a scadenza / YTW)
    fonte_metriche: str | None = None
    data_metriche: date | None = None


@dataclass
class AnalisiObbligazionaria:
    valore: float = 0.0                  # importo degli ETF della parte obbligazionaria
    valore_analizzato: float = 0.0       # di cui scomposto nei singoli titoli
    valore_escluso: float = 0.0
    esposizione_titoli: float = 0.0      # obbligazioni vere e proprie
    esposizione_non_titoli: float = 0.0  # liquidita', derivati di copertura
    esposizione_altro: float = 0.0       # azioni o fondi dentro ETF obbligazionari
    paesi: list[Voce] = field(default_factory=list)
    categorie: list[Voce] = field(default_factory=list)
    scadenze: list[Voce] = field(default_factory=list)
    valute: list[Voce] = field(default_factory=list)
    rating: list[Voce] = field(default_factory=list)
    titoli: list[TitoloObbligazionario] = field(default_factory=list)
    etf: list[ETFObbligazionario] = field(default_factory=list)
    vita_residua_media: float | None = None
    copertura_vita: float = 0.0
    cedola_media: float | None = None
    copertura_cedola: float = 0.0
    duration_media: float | None = None
    copertura_duration: float = 0.0
    rendimento_medio: float | None = None
    copertura_rendimento: float = 0.0
    copertura_paese: float = 0.0
    copertura_categoria: float = 0.0
    copertura_rating: float = 0.0
    #: esposizione con un campo ricostruito da altri emittenti (per ISIN)
    esposizione_completata: float = 0.0
    note: list[str] = field(default_factory=list)

    @property
    def presente(self) -> bool:
        return self.valore > 0

    def quota(self, esposizione: float) -> float:
        """% sulla parte obbligazionaria (importo degli ETF obbligazionari)."""
        return 100.0 * esposizione / self.valore if self.valore else 0.0

    def quota_titoli(self, esposizione: float) -> float:
        """% sulle sole obbligazioni (esclusi liquidità e derivati)."""
        return 100.0 * esposizione / self.esposizione_titoli if self.esposizione_titoli else 0.0

    @property
    def investment_grade(self) -> float | None:
        """% delle obbligazioni con rating dichiarato che sono investment grade."""
        con = sum(v.esposizione for v in self.rating if v.etichetta != SENZA_RATING)
        if con <= 0:
            return None
        ig = sum(v.esposizione for v in self.rating
                 if v.etichetta in ("AAA", "AA", "A", "BBB"))
        return 100.0 * ig / con


def paese_obbligazione(h) -> str | None:
    if h.country_normalized:
        return h.country_normalized
    if is_sovranazionale(h.country_raw):
        return SOVRANAZIONALE
    return None


def _media_pesata(coppie: list[tuple[float, float]]) -> tuple[float | None, float]:
    """(media, somma dei pesi) di [(peso, valore)]; None se non c'è nulla."""
    den = sum(p for p, _ in coppie if p > 0)
    if den <= 0:
        return None, 0.0
    return sum(p * v for p, v in coppie if p > 0) / den, den


def _ordina(diz: dict[str, float], ordine: list[str] | None = None,
            in_fondo: tuple[str, ...] = ()) -> list[Voce]:
    voci = [Voce(k, v) for k, v in diz.items() if abs(v) > 1e-12]
    if ordine:
        pos = {k: i for i, k in enumerate(ordine)}
        voci.sort(key=lambda x: (x.etichetta in in_fondo, pos.get(x.etichetta, len(pos)),
                                 -x.esposizione))
    else:
        voci.sort(key=lambda x: (x.etichetta in in_fondo, -x.esposizione))
    return voci


def analizza(voci_etf: list[dict], *, metriche: dict[str, dict] | None = None,
             rating_pubblicati: dict[str, list[tuple[str, float]]] | None = None,
             oggi: date | None = None) -> AnalisiObbligazionaria:
    """Analisi della parte obbligazionaria.

    voci_etf: per ogni ETF della parte obbligazionaria un dizionario con
        isin, nome, importo (quota dell'importo che appartiene a questa parte),
        snap (o None), incluso (bool), righe (posizioni da usare: per un ETF
        misto solo quelle obbligazionarie).
    metriche: isin -> {"duration", "rendimento", "fonte", "data"} DICHIARATI
        dall'emittente per l'ETF.
    rating_pubblicati: isin -> [(classe, %)] ripartizione per rating del FONDO
        pubblicata dall'emittente; si usa solo per gli ETF le cui posizioni non
        hanno il rating.
    """
    oggi = oggi or date.today()
    metriche = metriche or {}
    rating_pubblicati = rating_pubblicati or {}
    a = AnalisiObbligazionaria()
    paesi: dict[str, float] = {}
    categorie: dict[str, float] = {}
    scadenze: dict[str, float] = {}
    valute: dict[str, float] = {}
    rating: dict[str, float] = {}
    titoli: dict[tuple[str, str], TitoloObbligazionario] = {}
    vite: list[tuple[float, float]] = []
    cedole: list[tuple[float, float]] = []
    durate: list[tuple[float, float]] = []
    rendimenti: list[tuple[float, float]] = []
    rating_da_pagina: set[str] = set()

    for v in voci_etf:
        isin, nome, importo = v["isin"], v.get("nome") or v["isin"], float(v["importo"] or 0.0)
        snap, incluso = v.get("snap"), bool(v.get("incluso"))
        # Per un ETF misto solo una quota dell'importo appartiene a questa parte:
        # le esposizioni restano importo x peso della riga, ma il valore della
        # parte obbligazionaria (e i pesi delle medie dichiarate) usano la quota.
        valore = importo * float(v.get("quota", 1.0))
        a.valore += valore
        info = ETFObbligazionario(isin=isin, nome=nome, importo=valore, incluso=incluso,
                                  data_posizioni=getattr(snap, "holdings_date", None))
        m = metriche.get(isin) or {}
        info.duration = m.get("duration")
        info.rendimento = m.get("rendimento")
        info.fonte_metriche = m.get("fonte")
        info.data_metriche = m.get("data")
        if valore > 0 and info.duration is not None:
            durate.append((valore, float(info.duration)))
        if valore > 0 and info.rendimento is not None:
            rendimenti.append((valore, float(info.rendimento)))
        if not incluso or snap is None:
            a.valore_escluso += valore
            a.etf.append(info)
            continue
        a.valore_analizzato += valore
        riferimento = snap.holdings_date or oggi
        etf_vite: list[tuple[float, float]] = []
        etf_cedole: list[tuple[float, float]] = []
        etf_titoli = 0.0
        etf_rating_noti = 0.0
        righe_bond = []
        righe = v.get("righe")
        for h in (righe if righe is not None else snap.holdings):
            esp = importo * h.weight / 100.0
            if not h.is_security():
                a.esposizione_non_titoli += esp
                continue
            if h.asset_type not in (AssetType.BOND, AssetType.UNKNOWN):
                a.esposizione_altro += esp
                continue
            righe_bond.append((h, esp))
            etf_titoli += esp
            if h.rating and normalize_rating(h.rating):
                etf_rating_noti += esp
        # rating: dalle posizioni se l'emittente lo scrive per (quasi) tutte,
        # altrimenti dalla ripartizione del FONDO che l'emittente pubblica.
        usa_pagina = (etf_titoli > 0 and etf_rating_noti < 0.9 * etf_titoli
                      and bool(rating_pubblicati.get(isin)))
        if usa_pagina:
            rating_da_pagina.add(isin)
            totale_pag = sum(p for c, p in rating_pubblicati[isin] if c) or 0.0
            for classe, pct in rating_pubblicati[isin]:
                if classe and totale_pag > 0:
                    # la ripartizione dell'emittente e' sull'intero fondo; qui
                    # si distribuiscono le sole obbligazioni, in proporzione.
                    # La quota senza rating ("NR") resta senza rating.
                    voce = classe if classe in RATING_CLASSI else SENZA_RATING
                    rating[voce] = rating.get(voce, 0.0) + etf_titoli * pct / totale_pag
        for h, esp in righe_bond:
            a.esposizione_titoli += esp
            paese = paese_obbligazione(h)
            paesi[paese or NON_CLASSIFICATO] = paesi.get(paese or NON_CLASSIFICATO, 0.0) + esp
            categorie[h.bond_sector or NON_CLASSIFICATO] = (
                categorie.get(h.bond_sector or NON_CLASSIFICATO, 0.0) + esp)
            anni = anni_alla_scadenza(h.maturity, riferimento)
            fascia = fascia_scadenza(anni)
            scadenze[fascia] = scadenze.get(fascia, 0.0) + esp
            if anni is not None:
                vite.append((esp, max(anni, 0.0)))
                etf_vite.append((esp, max(anni, 0.0)))
            if h.coupon is not None:
                cedole.append((esp, h.coupon))
                etf_cedole.append((esp, h.coupon))
            valuta = (h.currency or "").strip().upper() or VALUTA_NON_DICHIARATA
            valute[valuta] = valute.get(valuta, 0.0) + esp
            classe = normalize_rating(h.rating) if h.rating else None
            if not usa_pagina:
                rating[classe or SENZA_RATING] = rating.get(classe or SENZA_RATING, 0.0) + esp
            completato = (h.country_origin == DataOrigin.DERIVED
                          or h.bond_sector_origin == DataOrigin.DERIVED
                          or h.maturity_origin == DataOrigin.DERIVED
                          or h.rating_origin == DataOrigin.DERIVED)
            if completato:
                a.esposizione_completata += esp
            chiave = security_key(h)
            t = titoli.get(chiave)
            if t is None:
                t = TitoloObbligazionario(chiave=chiave, nome=h.name, isin=h.security_isin,
                                          paese=paese, categoria=h.bond_sector,
                                          scadenza=h.maturity, cedola=h.coupon,
                                          rating=h.rating, classe_rating=classe,
                                          valuta=(h.currency or None))
                titoli[chiave] = t
            t.esposizione += esp
            t.paese = t.paese or paese
            t.categoria = t.categoria or h.bond_sector
            t.scadenza = t.scadenza or h.maturity
            t.cedola = t.cedola if t.cedola is not None else h.coupon
            t.rating = t.rating or h.rating
            t.classe_rating = t.classe_rating or classe
            t.dati_completati = t.dati_completati or completato
            t.contributi.append(ContributoETF(isin, nome, esp, h.weight))
        info.n_titoli = len(righe_bond)
        info.quota_titoli = 100.0 * etf_titoli / valore if valore else 0.0
        info.vita_residua, pv = _media_pesata(etf_vite)
        info.copertura_vita = 100.0 * pv / etf_titoli if etf_titoli else 0.0
        info.cedola_media, pc = _media_pesata(etf_cedole)
        info.copertura_cedola = 100.0 * pc / etf_titoli if etf_titoli else 0.0
        a.etf.append(info)

    tot = a.esposizione_titoli
    a.paesi = _ordina(paesi, in_fondo=(NON_CLASSIFICATO,))
    from app.analytics.normalization import CATEGORIE_OBBLIGAZIONARIE
    a.categorie = _ordina(categorie, list(CATEGORIE_OBBLIGAZIONARIE), in_fondo=(NON_CLASSIFICATO,))
    a.scadenze = _ordina(scadenze, [f[2] for f in FASCE_SCADENZA],
                         in_fondo=(SCADENZA_NON_PUBBLICATA,))
    a.valute = _ordina(valute, in_fondo=(VALUTA_NON_DICHIARATA,))
    a.rating = _ordina(rating, RATING_CLASSI, in_fondo=(SENZA_RATING,))
    a.titoli = sorted(titoli.values(), key=lambda t: -t.esposizione)
    a.vita_residua_media, pv = _media_pesata(vite)
    a.copertura_vita = 100.0 * pv / tot if tot else 0.0
    a.cedola_media, pc = _media_pesata(cedole)
    a.copertura_cedola = 100.0 * pc / tot if tot else 0.0
    a.duration_media, pd = _media_pesata(durate)
    a.copertura_duration = 100.0 * pd / a.valore if a.valore else 0.0
    a.rendimento_medio, pr = _media_pesata(rendimenti)
    a.copertura_rendimento = 100.0 * pr / a.valore if a.valore else 0.0
    if tot:
        a.copertura_paese = 100.0 * sum(x.esposizione for x in a.paesi
                                        if x.etichetta != NON_CLASSIFICATO) / tot
        a.copertura_categoria = 100.0 * sum(x.esposizione for x in a.categorie
                                            if x.etichetta != NON_CLASSIFICATO) / tot
        a.copertura_rating = 100.0 * sum(x.esposizione for x in a.rating
                                         if x.etichetta != SENZA_RATING) / tot
    if rating_da_pagina:
        a.note.append(N_(
            "Rating: per {isin} l'emittente non lo "
            "pubblica titolo per titolo; si usa la ripartizione per rating del fondo che "
            "pubblica nella pagina di prodotto, applicata alle sole obbligazioni.").format(
                isin=", ".join(sorted(rating_da_pagina))))
    if a.copertura_duration and a.copertura_duration < 99.5:
        a.note.append(N_(
            "Duration: dichiarata dagli emittenti per il "
            "{quota} della parte obbligazionaria; la media "
            "è calcolata solo su quella quota.").format(
                quota=percentuale(a.copertura_duration, 1)))
    return a
