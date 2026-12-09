"""Profilo dell'ETF: che cosa fa e i suoi numeri chiave, come li pubblica l'emittente.

Dalla 1.4.0. Serve alla scheda di dettaglio del singolo ETF ("che tipo di
investimento è") e alla parte obbligazionaria (duration e rendimento
dichiarati, ripartizione per rating del fondo).

Ogni campo viene letto da una fonte ufficiale dell'emittente e conserva la
propria data quando la fonte la scrive. Nulla viene stimato: un campo che la
fonte non pubblica resta vuoto, e la scheda dice "non pubblicato".

FONTI, VERIFICATE IL 28/10/2026 SUI FILE REALI (vedi tests/fixtures/profili):

  iShares   pagina di prodotto del sito ITALIANO (testi in italiano): blocco
            "Obiettivo di investimento", "Perché...", scheda "Key Fund Facts"
            con ogni voce marcata da una classe "col-<campo>" (indice
            benchmark, struttura del prodotto, utilizzo dei rendimenti,
            duration effettiva, rendimento alla scadenza, ...), ripartizioni
            per rating e per scadenza del fondo.
  Amundi    API getProductsData, caratteristiche INVESTMENT_OBJECTIVE (in
            più lingue, compreso l'italiano), BENCHMARK_NAME,
            DISTRIBUTION_POLICY, FUND_AUM, ...
  Vanguard  pagina di prodotto: "Fund objectives", "Fund facts" e la tabella
            "Fundamentals" (rendimento a scadenza, cedola, scadenza media,
            qualità media, duration media), in inglese.
  SPDR      pagina di prodotto: "Fund Objective", caratteristiche del fondo
            (duration effettiva, rendimento a scadenza), dati chiave in un
            JSON interno (indice, data di lancio, TER, trattamento proventi).
  Xtrackers scheda JSON già usata per replica e data (pdpMetaTagsTealium):
            "Fund key facts", "Portfolio characteristics", descrizione
            dell'indice.
  UBS       nessun testo leggibile senza JavaScript: si usano categoria e
            stile del catalogo e il metodo di replica dichiarato.
"""
from __future__ import annotations

import html as _html
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime

from app.analytics.normalization import normalize_rating
from app.i18n import N_
from app.utils.parsing import parse_comma_decimal, parse_date, parse_number

log = logging.getLogger(__name__)

#: Il profilo si ricontrolla al massimo una volta ogni tante ore: obiettivo e
#: indice cambiano di rado; duration e rendimento gli emittenti li aggiornano
#: al piu' una volta al giorno.
ORE_VALIDITA = 20.0
#: Dalla 1.5.0: per gli ETF inseriti in QUOTE il profilo (che porta il NAV)
#: si ricontrolla piu' spesso, perche' il NAV cambia ogni giorno lavorativo.
ORE_VALIDITA_NAV = 6.0

#: Tipi di P/E (gli emittenti lo calcolano in modi diversi: non si mescolano).
#: Valori salvati e confrontati: restano in italiano, si traducono quando si mostrano.
TIPO_PE_STORICO = N_("storico (utili degli ultimi 12 mesi)")
TIPO_PE_ATTESO = N_("atteso (utili stimati del prossimo esercizio)")
TIPO_PE_INDICE = N_("dell'indice (metodo non indicato dall'emittente)")


@dataclass
class ProfiloETF:
    isin: str
    emittente: str | None = None
    nome: str | None = None
    obiettivo: str | None = None              # testo dell'emittente, invariato
    lingua_obiettivo: str | None = None       # "it", "en"
    punti_chiave: list[str] = field(default_factory=list)
    descrizione_indice: str | None = None     # testo dell'emittente sull'indice
    indice: str | None = None                 # nome dell'indice replicato
    classe: str | None = None                 # classe di attivo dichiarata (testo)
    sotto_classe: str | None = None
    area: str | None = None
    replica: str | None = None                # come la scrive l'emittente
    metodo_replica: str | None = None         # completa, campionamento, ottimizzazione
    proventi: str | None = None               # accumulazione / distribuzione
    frequenza_distribuzione: str | None = None
    ter: float | None = None                  # %
    #: dalla 1.6.0: che cosa e' esattamente il valore in "ter" quando l'emittente
    #: non pubblica un TER con questo nome (es. UBS: commissione forfettaria)
    fonte_ter: str | None = None
    patrimonio: float | None = None           # milioni nella valuta indicata
    valuta_patrimonio: str | None = None
    data_patrimonio: date | None = None
    data_lancio: date | None = None
    domicilio: str | None = None
    valuta: str | None = None
    n_posizioni: int | None = None
    # ---- obbligazioni (fondo)
    duration: float | None = None
    tipo_duration: str | None = None          # "effettiva", "modificata", "media"
    rendimento: float | None = None           # %
    tipo_rendimento: str | None = None        # "a scadenza", "al rimborso peggiore (YTW)"
    cedola_media: float | None = None         # %
    scadenza_media: float | None = None       # anni
    qualita_media: str | None = None          # rating medio dichiarato (es. "A+")
    data_metriche: date | None = None
    rating_fondo: list[tuple[str, float]] = field(default_factory=list)   # (classe, %)
    scadenze_fondo: list[tuple[str, float]] = field(default_factory=list)  # (fascia, %)
    data_ripartizioni: date | None = None
    # ---- azioni (fondo)
    pe: float | None = None
    pb: float | None = None
    #: dalla 1.5.0: come l'emittente calcola il P/E (vedi TIPO_PE_*), se e'
    #: del fondo o dell'indice, e la data dei due rapporti
    tipo_pe: str | None = None
    base_pe: str | None = None
    data_valutazioni: date | None = None
    # ---- valore della quota (dalla 1.5.0, serve agli importi da quote)
    nav: float | None = None
    valuta_nav: str | None = None
    data_nav: date | None = None
    fonte_nav: str | None = None
    # ---- tracciabilita'
    fonte_url: str | None = None
    fonti: list[str] = field(default_factory=list)
    letto_il: datetime | None = None
    note: list[str] = field(default_factory=list)

    # ------------------------------------------------------------ persistenza
    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False,
                          default=lambda v: v.isoformat() if hasattr(v, "isoformat") else str(v))

    @staticmethod
    def from_json(testo: str | None) -> "ProfiloETF | None":
        if not testo:
            return None
        try:
            d = json.loads(testo)
        except (ValueError, TypeError):
            return None
        if not isinstance(d, dict) or not d.get("isin"):
            return None
        noti = {f for f in ProfiloETF.__dataclass_fields__}
        d = {k: v for k, v in d.items() if k in noti}
        for k in ("data_patrimonio", "data_lancio", "data_metriche", "data_ripartizioni",
                  "data_valutazioni", "data_nav"):
            d[k] = _data_iso(d.get(k))
        if d.get("letto_il"):
            try:
                d["letto_il"] = datetime.fromisoformat(d["letto_il"])
            except (ValueError, TypeError):
                d["letto_il"] = None
        for k in ("rating_fondo", "scadenze_fondo"):
            d[k] = [(str(a), float(b)) for a, b in (d.get(k) or []) if b is not None]
        try:
            return ProfiloETF(**d)
        except TypeError:
            return None

    @property
    def vuoto(self) -> bool:
        campi = ("obiettivo", "indice", "classe", "replica", "proventi", "ter", "patrimonio",
                 "data_lancio", "duration", "rendimento", "descrizione_indice")
        return not any(getattr(self, c) not in (None, "", []) for c in campi)


def _data_iso(v):
    if not v:
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


# ----------------------------------------------------------------- utilita'
_TAG = re.compile(r"<[^>]+>")


def testo_pulito(frammento: str | None) -> str:
    """HTML -> testo su una riga, entità decodificate, spazi compattati."""
    if not frammento:
        return ""
    t = _TAG.sub(" ", frammento)
    t = _html.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


def nome_pulito(valore) -> str | None:
    """Nome (per esempio dell'indice) senza marcature HTML: SPDR scrive
    "S&P 500<sup>®</sup> Index" e il programma mostrava i tag."""
    if valore is None:
        return None
    t = str(valore)
    if "<" in t or "&" in t:
        t = re.sub(r"</?(sup|sub|span|b|i|em|strong)\b[^>]*>", "", t, flags=re.I)
        t = testo_pulito(t)
    return t.strip() or None


def _tabellare(html: str) -> str:
    """HTML -> testo a celle separate da '|': rende cercabili le coppie etichetta/valore."""
    t = _TAG.sub(" | ", html)
    t = _html.unescape(t)
    t = re.sub(r"\s+", " ", t)
    return re.sub(r"(\|\s*)+", "| ", t)


def _dopo(testo: str, etichetta: str, n: int = 1) -> list[str]:
    """Le n celle che seguono la prima occorrenza ESATTA della cella `etichetta`."""
    m = re.search(r"\|\s*" + re.escape(etichetta) + r"\s*\|", testo)
    if not m:
        return []
    resto = testo[m.end():]
    celle = [c.strip() for c in resto.split("|")]
    return [c for c in celle if c][:n]


def _numero_it(testo: str | None) -> float | None:
    """'6,68' / '3,87%' / '8,42 yrs' -> float (formato italiano)."""
    if not testo:
        return None
    m = re.search(r"-?\d{1,3}(?:\.\d{3})*(?:,\d+)?|-?\d+(?:,\d+)?", testo)
    return parse_comma_decimal(m.group(0)) if m else None


def _numero_en(testo: str | None) -> float | None:
    if not testo:
        return None
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", testo)
    return parse_number(m.group(0)) if m else None


_MESI_EN = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7,
            "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12}


def _data_en(testo: str | None) -> date | None:
    """'30 Sept 2026' / '14 Nov 2011' / '27/10/2026' -> date."""
    if not testo:
        return None
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3,9})\.?\s+(\d{4})", testo)
    if m:
        mese = _MESI_EN.get(m.group(2)[:4].lower()) or _MESI_EN.get(m.group(2)[:3].lower())
        if mese:
            try:
                return date(int(m.group(3)), mese, int(m.group(1)))
            except ValueError:
                return None
    m = re.search(r"\d{1,2}/\d{1,2}/\d{4}", testo)
    return parse_date(m.group(0)) if m else None


# =============================================================== iShares
_ISHARES_ITEM = re.compile(
    r'<div class="product-data-item (col-[\w.\-]+)[^"]*">\s*'
    r'<div class="caption"[^>]*>(.*?)</div>\s*(?:</div>\s*)?<div class="data">(.*?)</div>',
    re.S)
_ISHARES_OBIETTIVO = re.compile(r'<div class="fund_objective fund-narratives">(.*?)</div>', re.S)
_ISHARES_PUNTI = re.compile(r'fund-talking-points fund-narratives">(.*?)</div>', re.S)
_AL = re.compile(r"\b(?:al|as of)\s+(\d{2}/\d{2}/\d{4})", re.I)
_ISHARES_NAV = re.compile(
    r'data-col="fundHeader\.fundNav\.navAmount".*?header-nav-label navAmount">\s*'
    r'(?:NAV al|NAV as of|NAV per)\s+([0-9/A-Za-z]+)\s*</span>\s*'
    r'<span class="header-nav-data">\s*([A-Z]{3})\s+([\d.,]+)', re.S)


def _voci_ishares(html: str) -> dict[str, tuple[str, str]]:
    """col-<campo> -> (didascalia, valore) della scheda "Key Fund Facts"."""
    out: dict[str, tuple[str, str]] = {}
    for m in _ISHARES_ITEM.finditer(html):
        col = m.group(1)[4:]
        if col not in out:
            out[col] = (testo_pulito(m.group(2)), testo_pulito(m.group(3)))
    return out


def da_pagina_ishares(html: str, isin: str, url: str,
                      catalogo: dict | None = None) -> ProfiloETF:
    """Profilo dalla pagina di prodotto iShares (sito italiano o olandese)."""
    from app.emittente.pagina_ishares import ripartizioni_obbligazionarie

    p = ProfiloETF(isin=isin, emittente="iShares / BlackRock", fonte_url=url, fonti=[url])
    m = _ISHARES_OBIETTIVO.search(html)
    if m:
        p.obiettivo = testo_pulito(m.group(1)) or None
        p.lingua_obiettivo = "it" if "/it/" in url else ("nl" if "/nl/" in url else "en")
    m = _ISHARES_PUNTI.search(html)
    if m:
        punti = re.findall(r"<li[^>]*>(.*?)</li>", m.group(1), re.S)
        p.punti_chiave = [testo_pulito(x) for x in punti if testo_pulito(x)]
    v = _voci_ishares(html)

    def val(col):
        return (v.get(col) or ("", ""))[1] or None

    def quando(col):
        m2 = _AL.search((v.get(col) or ("", ""))[0])
        return parse_date(m2.group(1)) if m2 else None

    p.indice = val("indexSeriesName")
    p.classe = val("assetClass")
    p.replica = val("productStructure")
    p.metodo_replica = val("fundMethodologyTypeCode")
    p.proventi = val("useOfProfitsCode")
    p.frequenza_distribuzione = val("distributionFrequency")
    p.ter = _numero_it(val("emeaMgt"))
    p.data_lancio = parse_date(val("inceptionDate") or val("launchDate"))
    p.domicilio = val("domicile")
    p.valuta = val("seriesBaseCurrencyCode") or val("baseCurrencyCode")
    netti = val("totalNetAssetsFundLevel") or val("totalNetAssets")
    if netti:
        mv = re.match(r"([A-Z]{3})\s+(.*)", netti)
        if mv:
            valore = _numero_it(mv.group(2))
            if valore is not None:
                p.patrimonio = valore / 1e6
                p.valuta_patrimonio = mv.group(1)
        p.data_patrimonio = quando("totalNetAssetsFundLevel") or quando("totalNetAssets")
    n = _numero_it(val("numHoldings"))
    p.n_posizioni = int(n) if n is not None else None
    p.duration = _numero_it(val("modelOad"))
    if p.duration is not None:
        p.tipo_duration = N_("effettiva")
    p.rendimento = _numero_it(val("yieldToWorst"))
    if p.rendimento is not None:
        p.tipo_rendimento = N_("alla scadenza, medio ponderato")
    p.cedola_media = _numero_it(val("weightedAvgCoupon"))
    p.scadenza_media = _numero_it(val("weightedAvgLife"))
    p.data_metriche = quando("modelOad") or quando("yieldToWorst") or quando("weightedAvgLife")
    p.pe = _numero_it(val("priceEarnings"))
    p.pb = _numero_it(val("priceBook"))
    if p.pe is not None or p.pb is not None:
        # iShares: "ultimo prezzo di chiusura diviso per gli utili per azione degli
        # ultimi 12 mesi" (testo della pagina)
        p.tipo_pe, p.base_pe = TIPO_PE_STORICO, N_("fondo")
        p.data_valutazioni = quando("priceEarnings") or quando("priceBook")
    nav = _ISHARES_NAV.search(html)
    if nav:
        p.data_nav = parse_date(nav.group(1)) or _data_en(nav.group(1))
        p.valuta_nav = nav.group(2)
        p.nav = _numero_it(nav.group(3)) if "/it/" in url or "," in nav.group(3)[-3:] \
            else _numero_en(nav.group(3))
        p.fonte_nav = url
    rating, scadenze, data_rip = ripartizioni_obbligazionarie(html)
    p.rating_fondo = rating
    p.scadenze_fondo = scadenze
    p.data_ripartizioni = data_rip
    if catalogo:
        p.sotto_classe = catalogo.get("subAssetClass")
        p.area = catalogo.get("region")
        if p.classe is None:
            p.classe = catalogo.get("assetClass")
        if p.ter is None:
            p.ter = parse_number(catalogo.get("ter"))
        if p.duration is None and catalogo.get("effectiveDuration") is not None:
            p.duration = parse_number(catalogo.get("effectiveDuration"))
            p.tipo_duration = N_("effettiva")
        if p.rendimento is None and catalogo.get("yieldToWorst") is not None:
            p.rendimento = parse_number(catalogo.get("yieldToWorst"))
            p.tipo_rendimento = N_("al rimborso peggiore (YTW)")
        if p.patrimonio is None and catalogo.get("fundSizeMillions") is not None:
            p.patrimonio = parse_number(catalogo.get("fundSizeMillions"))
            p.data_patrimonio = parse_date(catalogo.get("fundSizeAsOf"))
        if p.data_lancio is None:
            p.data_lancio = parse_date(catalogo.get("inceptionDate"))
        if p.proventi is None:
            p.proventi = catalogo.get("useOfProfits")
    return p


# ================================================================= Amundi
def da_amundi(caratteristiche: dict, isin: str, url: str) -> ProfiloETF:
    """Profilo dalle caratteristiche dell'API Amundi (getProductsData)."""
    c = caratteristiche or {}
    p = ProfiloETF(isin=isin, emittente="Amundi ETF", fonte_url=url, fonti=[url])
    p.nome = c.get("SHARE_MARKETING_NAME")
    testi = c.get("INVESTMENT_OBJECTIVE")
    if isinstance(testi, list):
        per_lingua = {str(t.get("language") or "").upper(): t.get("content")
                      for t in testi if isinstance(t, dict) and t.get("content")}
        # Dalla 1.9.0 si preferisce la lingua dell'interfaccia, poi l'inglese, poi l'italiano
        from app.i18n import lingua as lingua_interfaccia
        scelta = lingua_interfaccia().upper()
        ordine = ("IT", "EN", "EN-UK") if scelta == "IT" else (scelta, "EN", "EN-UK", "IT")
        for lingua in ordine:
            if per_lingua.get(lingua):
                p.obiettivo = testo_pulito(per_lingua[lingua])
                p.lingua_obiettivo = "en" if lingua.startswith("EN") else lingua.lower()
                break
    elif isinstance(testi, str) and testi.strip():
        p.obiettivo, p.lingua_obiettivo = testo_pulito(testi), None
    p.indice = c.get("BENCHMARK_NAME") or None
    p.classe = c.get("ASSET_CLASS") or None
    p.replica = c.get("FUND_REPLICATION_METHODOLOGY") or None
    p.proventi = c.get("DISTRIBUTION_POLICY") or None
    p.ter = parse_number(c.get("TER"))
    aum = parse_number(c.get("FUND_AUM"))
    if aum is not None:
        p.patrimonio = aum / 1e6
        p.valuta_patrimonio = c.get("CURRENCY")
    p.domicilio = c.get("FUND_DOMICILIATION_COUNTRY") or None
    p.valuta = c.get("CURRENCY") or None
    nav = parse_number(c.get("NAV"))
    if nav is not None and nav > 0 and p.valuta:
        # L'API Amundi pubblica l'ultimo NAV SENZA la sua data (verificato con
        # tutte le chiavi documentate): la data resta vuota e il programma lo dice.
        p.nav, p.valuta_nav, p.fonte_nav = nav, p.valuta, url
    return p


# =============================================================== Vanguard
_VG_OBIETTIVO = re.compile(r'data-content-type="fund-objective"[^>]*>(.*?)</div>', re.S)


def da_pagina_vanguard(html: str, isin: str, url: str) -> ProfiloETF:
    p = ProfiloETF(isin=isin, emittente="Vanguard", fonte_url=url, fonti=[url])
    m = _VG_OBIETTIVO.search(html)
    if m:
        punti = [testo_pulito(x) for x in re.findall(r"<li[^>]*>(.*?)</li>", m.group(1), re.S)]
        punti = [x for x in punti if x]
        p.obiettivo = " ".join(punti) if punti else (testo_pulito(m.group(1)) or None)
        p.lingua_obiettivo = "en"
    t = _tabellare(html)
    i = t.find("| Fund facts |")
    fatti = t[i:i + 4000] if i >= 0 else ""
    if fatti:
        p.data_lancio = _data_en(" ".join(_dopo(fatti, "Share class inception")))
        p.classe = (_dopo(fatti, "Asset Class") or [None])[0]
        p.domicilio = (_dopo(fatti, "Domicile") or [None])[0]
        p.replica = (_dopo(fatti, "Investment method") or [None])[0]
        p.indice = (_dopo(fatti, "Benchmark") or [None])[0]
        totale = " ".join(_dopo(fatti, "Total Assets", 2))
        mt = re.match(r"([€$£]|[A-Z]{3})\s*([\d.,]+)\s*\|?\s*([BMK])?", totale.replace("|", " ").strip())
        if mt:
            valore = parse_number(mt.group(2))
            mult = {"B": 1000.0, "M": 1.0, "K": 0.001}.get(mt.group(3) or "M", 1.0)
            if valore is not None:
                p.patrimonio = valore * mult
                p.valuta_patrimonio = {"€": "EUR", "$": "USD", "£": "GBP"}.get(mt.group(1),
                                                                            mt.group(1))
    ocf = _dopo(t, "OCF/TER", 1)
    if ocf:
        p.ter = _numero_en(ocf[0]) if "%" in ocf[0] else None
    pe = _dopo(t, "Price earning / ratio (P/E)", 3)
    if pe:
        p.pe = _numero_en(pe[0])
    pb = _dopo(t, "Price / accounting ratio (P/B)", 3)
    if pb:
        p.pb = _numero_en(pb[0])
    if p.pe is not None or p.pb is not None:
        # Vanguard: "share price divided by its per-share earnings over the past year"
        p.tipo_pe, p.base_pe = TIPO_PE_STORICO, N_("fondo")
        k = t.find("| Price earning / ratio (P/E) |")
        md = re.search(r"\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}", t[max(0, k - 300):k + 300]) if k >= 0 else None
        p.data_valutazioni = _data_en(md.group(0)) if md else None
    nv = re.search(r"\|\s*NAV Price \(([A-Z]{3})\)\s*\|\s*([^|]+)\|(.{0,300}?)At closure\s+"
                   r"(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})", t)
    if nv:
        p.valuta_nav = nv.group(1)
        p.nav = _numero_en(nv.group(2).replace("US$", "").replace("$", ""))
        p.data_nav = _data_en(nv.group(4))
        p.fonte_nav = url
    i = t.find("| Fundamentals |")
    fond = t[i:i + 3000] if i >= 0 else ""
    if fond:
        ytm = _dopo(fond, "YTM (Yield to Maturity) effective", 1)
        p.rendimento = _numero_en(ytm[0]) if ytm else None
        if p.rendimento is not None:
            p.tipo_rendimento = N_("a scadenza (YTM)")
        cpn = _dopo(fond, "Medium coupon", 1)
        p.cedola_media = _numero_en(cpn[0]) if cpn else None
        mat = _dopo(fond, "Average maturity", 1)
        p.scadenza_media = _numero_en(mat[0]) if mat else None
        dur = _dopo(fond, "Average Duration", 1)
        p.duration = _numero_en(dur[0]) if dur else None
        if p.duration is not None:
            p.tipo_duration = N_("media")
        q = _dopo(fond, "Average quality", 1)
        p.qualita_media = q[0] if q and normalize_rating(q[0]) else None
        nb = _dopo(fond, "Number of bonds", 1) or _dopo(fond, "Number of stocks", 1)
        n = _numero_en(nb[0]) if nb else None
        p.n_posizioni = int(n) if n is not None else None
        md = re.search(r"\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}", fond)
        p.data_metriche = _data_en(md.group(0)) if md else None
    return p


# =================================================================== SPDR
def _spdr_json(html: str) -> dict[str, dict]:
    """Oggetti "chiave":{"label":..,"value":..,...} del JSON interno alla pagina SPDR."""
    out: dict[str, dict] = {}
    testo = _html.unescape(html)
    for m in re.finditer(r'"([a-z0-9\-]+)":(\{"label":"[^{}]*\})', testo):
        try:
            obj = json.loads(m.group(2))
        except ValueError:
            continue
        if isinstance(obj, dict):
            out.setdefault(m.group(1), {"label": obj.get("label"), "value": obj.get("value"),
                                        "original": obj.get("originalValue"),
                                        "asof": obj.get("asOfDateSimple") or obj.get("asOfDate")})
    return out


def da_pagina_spdr(html: str, isin: str, url: str) -> ProfiloETF:
    p = ProfiloETF(isin=isin, emittente="SPDR / State Street", fonte_url=url, fonti=[url])
    t = _tabellare(html)
    obiettivo = _dopo(t, "Fund Objective", 1)
    if obiettivo:
        p.obiettivo, p.lingua_obiettivo = obiettivo[0], "en"
    else:
        m = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]+)"', html)
        if m and "objective" in m.group(1).lower():
            p.obiettivo, p.lingua_obiettivo = testo_pulito(m.group(1)), "en"
    j = _spdr_json(html)

    def jv(chiave):
        return (j.get(chiave) or {}).get("value") or None

    p.indice = jv("index-name") or jv("benchmark-name") or jv("fund-benchmark")
    if p.indice is None:
        for k, v in j.items():
            if v.get("label", "").strip().lower() == "benchmark":
                p.indice = v.get("value")
                break
    p.indice = nome_pulito(p.indice)
    p.proventi = jv("fund-income-treatment")
    p.data_lancio = _data_en(jv("fund-inception-date") or jv("inception-date"))
    ter = j.get("total-expense-ratio") or {}
    p.ter = parse_number(ter.get("original") or ter.get("value"))
    aum = j.get("aum") or {}
    if aum.get("original"):
        valore = parse_number(aum.get("original"))
        if valore is not None:
            p.patrimonio = valore / 1e6
            simbolo = str(aum.get("value") or "")[:1]
            p.valuta_patrimonio = {"€": "EUR", "$": "USD", "£": "GBP"}.get(simbolo)
            p.data_patrimonio = _data_en(aum.get("asof"))
    # SPDR scrive il METODO ("Stratified Sampling", "Optimised"): e' una
    # replica fisica per campionamento, ma la parola "fisica" la scrive il
    # programma solo se la scrive l'emittente.
    p.metodo_replica = (_dopo(t, "Replication Method", 1) or [None])[0]
    i = t.find("| Fund Characteristics |")
    car = t[i:i + 1500] if i >= 0 else ""
    if car:
        dur = _dopo(car, "Effective Duration", 1) or _dopo(car, "Modified Duration", 1)
        p.duration = _numero_en(dur[0]) if dur else None
        if p.duration is not None:
            p.tipo_duration = N_("effettiva") if _dopo(car, "Effective Duration") else N_("modificata")
        nh = _dopo(car, "Number of Holdings", 1)
        n = _numero_en(nh[0]) if nh else None
        p.n_posizioni = int(n) if n is not None else None
        md = re.search(r"as of\s+(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})", car)
        p.data_metriche = _data_en(md.group(1)) if md else None
    nav = j.get("nav") or {}
    if nav.get("value"):
        mv = re.search(r"NAV\s+([A-Z]{3})", str(nav.get("label") or ""))
        valore = _numero_en(str(nav.get("value")).replace("$", "").replace("€", "").replace("£", ""))
        if mv and valore:
            p.nav, p.valuta_nav = valore, mv.group(1)
            p.data_nav = _data_en(nav.get("asof"))
            p.fonte_nav = url
    pe = _dopo(t, "Price/Earnings Ratio FY1", 1)
    pb = _dopo(t, "Average Price/Book", 1) or _dopo(t, "Price/Book Ratio", 1)
    p.pe = _numero_en(pe[0]) if pe else None
    p.pb = _numero_en(pb[0]) if pb else None
    if p.pe is not None or p.pb is not None:
        # SPDR: "Price/Earnings Ratio FY1" = utili stimati del prossimo esercizio
        p.tipo_pe = TIPO_PE_ATTESO if p.pe is not None else TIPO_PE_STORICO
        p.base_pe = N_("fondo")
        k = t.find("| Fund Characteristics |")
        md = re.search(r"as of\s+(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})", t[k:k + 2500]) if k >= 0 else None
        p.data_valutazioni = _data_en(md.group(1)) if md else None
    ytm = _dopo(t, "Yield to Maturity", 1)
    if ytm:
        p.rendimento = _numero_en(ytm[0])
        if p.rendimento is not None:
            p.tipo_rendimento = N_("a scadenza (YTM)")
    mat = _dopo(t, "Average Maturity in Years", 1)
    p.scadenza_media = _numero_en(mat[0]) if mat else None
    return p


# ============================================================== Xtrackers
def da_scheda_xtrackers(data: dict, isin: str, url: str) -> ProfiloETF:
    from app.emittente.pagina_xtrackers import _items

    p = ProfiloETF(isin=isin, emittente="Xtrackers / DWS", fonte_url=url, fonti=[url])
    risultato = (data or {}).get("pdpResult") or {}
    sezioni = risultato.get("pageSections") or {}
    testata = (risultato.get("pageFrame") or {}).get("productHeader") or {}
    area = ((testata.get("texts") or {}).get("descriptionArea") or {})
    if area.get("text"):
        p.descrizione_indice = testo_pulito(area.get("text"))
    fatti = {re.sub(r"<.*", "", str(x["key"])).strip(): x["value"]
             for x in _items(sezioni.get("keyFacts", {}))}
    indice = {re.sub(r"<.*", "", str(x["key"])).strip(): x["value"]
              for x in _items(sezioni.get("indexKeyFacts", {}))}
    p.nome = (testata.get("texts") or {}).get("title")
    p.indice = indice.get("Index name")
    p.replica = fatti.get("Investment methodology")
    p.metodo_replica = fatti.get("Portfolio structure")
    p.proventi = fatti.get("Income treatment")
    p.data_lancio = parse_date(fatti.get("Share class launch date")
                               or fatti.get("Sub-fund launch date"))
    p.ter = parse_number(str(fatti.get("Fund all-in fee (TER)") or "").replace("=", ""))
    p.domicilio = fatti.get("Fund domicile")
    p.valuta = fatti.get("Share class currency")
    n = parse_number(fatti.get("Number of holdings"))
    p.n_posizioni = int(n) if n is not None else None
    dur = fatti.get("Effective duration") or fatti.get("Modified duration")
    p.duration = parse_number(dur)
    if p.duration is not None:
        p.tipo_duration = N_("effettiva") if fatti.get("Effective duration") else N_("modificata")
    p.rendimento = parse_number(fatti.get("Yield to worst"))
    if p.rendimento is not None:
        p.tipo_rendimento = N_("al rimborso peggiore (YTW)")
    p.cedola_media = parse_number(fatti.get("Coupon"))
    aum = str(fatti.get("Total AUM of fund") or "")
    ma = re.match(r"([\d.,]+)\s*([BMK])\s+([A-Z]{3})", aum)
    if ma:
        valore = parse_number(ma.group(1))
        if valore is not None:
            p.patrimonio = valore * {"B": 1000.0, "M": 1.0, "K": 0.001}[ma.group(2)]
            p.valuta_patrimonio = ma.group(3)
    pe_indice = parse_number(indice.get("P/E ratio"))
    if pe_indice is not None:
        p.pe, p.tipo_pe, p.base_pe = pe_indice, TIPO_PE_INDICE, N_("indice")
        for voce in (sezioni.get("indexKeyFacts") or {}).get("accordionItems") or []:
            if isinstance(voce, dict) and voce.get("id") == "indexinformation-keyfacts":
                testo = json.dumps(voce.get("disclaimers") or [])
                md = re.search(r"(\d{2}/\d{2}/\d{4})", testo)
                p.data_valutazioni = parse_date(md.group(1)) if md else None
    navs = [v for v in testata.get("tableValues") or []
            if isinstance(v, dict) and v.get("key") == "NAV" and isinstance(v.get("value"), dict)]
    # Il NAV nella valuta della classe; quelli "Conversion in ..." sono conversioni
    proprio = [v for v in navs if "conversion" not in str(v.get("tooltip") or "").lower()]
    for v in proprio or navs:
        mv = re.match(r"\s*([\d.,]+)\s+([A-Z]{3})", str(v["value"].get("price") or ""))
        if mv:
            p.nav, p.valuta_nav = parse_number(mv.group(1)), mv.group(2)
            md = re.search(r"(\d{2}/\d{2}/\d{4})", str(v.get("date") or ""))
            p.data_nav = parse_date(md.group(1)) if md else None
            p.fonte_nav = url
            break
    from app.emittente.pagina_xtrackers import classe_di_attivo
    p.classe = classe_di_attivo(testata)
    for voce in testata.get("tableValues") or []:
        if isinstance(voce, dict) and voce.get("key") == "Distribution policy" and not p.proventi:
            p.proventi = voce.get("value")
    return p


# ==================================================================== UBS
_UBS_CATEGORIA = {"fix": N_("Obbligazionario"), "equities": N_("Azionario"),
                  "commodities": N_("Materie prime")}
_UBS_STILE = {"government": N_("governativo"), "corporate": N_("societario"),
              "inflationlinked": N_("legato all'inflazione"), "core": "core",
              "agg": N_("aggregato (governativi e societari)"), "sustainable": N_("sostenibile")}


UBS_FONTE_TER = N_("catalogo ETF di UBS: commissione forfettaria annua (flat fee), "
                   "pubblicata da UBS al posto del TER")


def da_catalogo_ubs(payload: dict, isin: str, replica: str | None) -> ProfiloETF:
    p = ProfiloETF(isin=isin, emittente="UBS ETF")
    cat = str((payload or {}).get("category") or "").lower()
    stile = str((payload or {}).get("style") or "").lower()
    p.classe = _UBS_CATEGORIA.get(cat, cat or None)
    p.sotto_classe = _UBS_STILE.get(stile, stile or None)
    p.replica = replica
    # Dalla 1.6.0. MISURATO il 22/11/2026: il catalogo ETF di UBS non ha un campo
    # TER ma pubblica la commissione forfettaria annua ("flatFee", es. "0.20%"),
    # che UBS usa come costo corrente dei suoi ETF. La si usa come costo, dicendolo.
    ff = (payload or {}).get("flat_fee")
    if ff is not None:
        p.ter = ff
        p.fonte_ter = UBS_FONTE_TER
    p.note.append(N_("UBS non pubblica obiettivo e dati chiave in una forma leggibile senza "
                     "eseguire JavaScript: si usano categoria e stile del suo catalogo."))
    return p


# ============================================================== Italiano
_TRADUZIONI = {
    "physical": "fisica", "direct(physical)": "fisica (diretta)", "fisico": "fisica",
    "indirect(swap based)": "sintetica (swap)", "synthetic": "sintetica",
    "direct replication (physically)": "fisica (diretta)", "fisica": "fisica",
    "capitalisation": "accumulazione", "capitalizing": "accumulazione",
    "accumulating": "accumulazione", "accumulating income": "accumulazione",
    "ad accumulazione": "accumulazione", "distribution": "distribuzione",
    "distributing": "distribuzione", "distribuzione": "distribuzione",
    "optimised sampling": "campionamento ottimizzato", "campionamento": "campionamento",
    "stratified sampling": "campionamento stratificato", "ottimizzazione": "ottimizzazione",
    "full replication": "replica completa", "replica completa": "replica completa",
    "fixed income": "obbligazionario", "reddito fisso": "obbligazionario",
    "bond": "obbligazionario", "equity": "azionario", "equities": "azionario",
    "azionario": "azionario", "multi asset": "multi-asset", "semi-annually": "semestrale",
    "semestrale": "semestrale", "quarterly": "trimestrale", "annually": "annuale",
    "ireland": "Irlanda", "luxembourg": "Lussemburgo", "germany": "Germania",
    "france": "Francia", "irlanda": "Irlanda", "lussemburgo": "Lussemburgo",
}


def in_italiano(valore: str | None) -> str | None:
    """Traduzione delle etichette ricorrenti; il resto resta come lo scrive la fonte."""
    if not valore:
        return valore
    return _TRADUZIONI.get(str(valore).strip().lower(), str(valore).strip())
