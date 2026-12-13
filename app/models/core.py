"""Modelli dati del dominio.

Nessuna dipendenza da Qt o dal DB: sono strutture pure, testabili.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from math import isfinite
from typing import Any, TypeVar

from app.i18n import N_

_E = TypeVar("_E", bound=Enum)

#: Forma di un ISIN (senza la cifra di controllo): 2 lettere, 9 alfanumerici,
#: 1 cifra. Basta a escludere percorsi come "../.." o "C:\\..." (dalla 1.7.0).
FORMA_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


def parse_enum(cls: type[_E], value: Any, default: _E) -> _E:
    """Converte un valore salvato in un membro di `cls` senza mai sollevare.

    Il database locale è condiviso fra versioni diverse del programma: una
    versione più recente può scrivere valori che questa non conosce (è già
    successo con 'hybrid_basket', che mandava in errore l'intero
    aggiornamento della 1.0.0). Un valore sconosciuto diventa `default`, che
    per i campi critici è sempre la scelta prudente (UNKNOWN: l'ETF resta
    fuori dal look-through invece di entrarci con un significato inventato).
    """
    if isinstance(value, cls):
        return value
    if value is None or value == "":
        return default
    try:
        return cls(value)
    except (ValueError, TypeError):
        return default


class SourceType(str, Enum):
    """Gerarchia delle fonti (dalla più alla meno preferita)."""

    OFFICIAL_FILE = "official_file"        # 1. file holdings ufficiale (csv/xls/xlsx)
    OFFICIAL_JSON = "official_json"        # 2-3. JSON ufficiale
    OFFICIAL_ENDPOINT = "official_endpoint"  # 4. endpoint pubblico usato dal sito
    OFFICIAL_HTML = "official_html"        # 5. tabella nella pagina ufficiale
    OFFICIAL_OTHER = "official_other"      # 6. altra fonte ufficiale
    SECONDARY_FREE = "secondary_free"      # 7. fonte gratuita secondaria
    MANUAL_IMPORT = "manual_import"        # 8. import manuale


SOURCE_PRIORITY = {
    SourceType.OFFICIAL_FILE: 1,
    SourceType.OFFICIAL_JSON: 2,
    SourceType.OFFICIAL_ENDPOINT: 4,
    SourceType.OFFICIAL_HTML: 5,
    SourceType.OFFICIAL_OTHER: 6,
    SourceType.SECONDARY_FREE: 7,
    SourceType.MANUAL_IMPORT: 8,
}


class AssetType(str, Enum):
    EQUITY = "equity"
    BOND = "bond"
    CASH = "cash"
    FUTURE = "future"
    SWAP = "swap"
    DERIVATIVE = "derivative"
    COLLATERAL = "collateral"
    RECEIVABLE = "receivable"
    PAYABLE = "payable"
    FUND = "fund"
    OTHER = "other"
    UNKNOWN = "unknown"


#: Tipi che rappresentano esposizione azionaria "guardabile attraverso"
LOOKTHROUGH_EQUITY_TYPES = {AssetType.EQUITY, AssetType.FUND}

#: Tipi che NON sono titoli sottostanti (cassa, derivati, partite tecniche).
#: Tutto il resto - incluso UNKNOWN - viene incluso nel look-through, ma le
#: righe con tipo non dichiarato sono contate a parte nella qualita' dati.
NON_SECURITY_TYPES = {
    AssetType.CASH, AssetType.FUTURE, AssetType.SWAP, AssetType.DERIVATIVE,
    AssetType.COLLATERAL, AssetType.RECEIVABLE, AssetType.PAYABLE,
}


class ClasseETF(str, Enum):
    """Che cosa compra l'ETF (dalla 1.4.0).

    Si legge dalla classe di attivo DICHIARATA dall'emittente; solo se
    l'emittente non la dichiara si ricava dalla composizione, dicendolo.
    """

    AZIONARIO = "azionario"
    OBBLIGAZIONARIO = "obbligazionario"
    MONETARIO = "monetario"
    MISTO = "misto"
    MATERIE_PRIME = "materie_prime"
    ALTRO = "altro"
    NON_DETERMINATA = "non_determinata"

    @property
    def etichetta(self) -> str:
        return {
            "azionario": N_("Azionario"), "obbligazionario": N_("Obbligazionario"),
            "monetario": N_("Monetario"), "misto": N_("Misto (azioni e obbligazioni)"),
            "materie_prime": N_("Materie prime"), "altro": N_("Altro"),
            "non_determinata": N_("Non determinata"),
        }[self.value]

    @property
    def parte(self) -> str:
        """In quale parte dell'analisi entra: 'azioni', 'obbligazioni' o 'righe'.

        'righe' (ETF misti) vuol dire che ogni riga va nella parte del suo tipo.
        """
        if self in (ClasseETF.OBBLIGAZIONARIO, ClasseETF.MONETARIO):
            return "obbligazioni"
        if self is ClasseETF.MISTO:
            return "righe"
        return "azioni"


class ReplicationMethod(str, Enum):
    PHYSICAL = "physical"
    SYNTHETIC = "synthetic"
    #: Una parte fisica e una parte a swap: il singolo paniere pubblicato
    #: non descrive l'intera esposizione economica del fondo.
    HYBRID = "hybrid"
    UNKNOWN = "unknown"

    @property
    def is_physical_lookthrough(self) -> bool:
        """True solo se il paniere pubblicato È l'esposizione economica."""
        return self is ReplicationMethod.PHYSICAL


class BasketKind(str, Enum):
    """Cosa rappresenta realmente il file holdings scaricato."""

    PORTFOLIO = "portfolio"                # replica fisica: esposizione economica reale
    SUBSTITUTE_BASKET = "substitute_basket"  # paniere sostitutivo di un ETF swap
    COLLATERAL = "collateral"              # collaterale
    INDEX_CONSTITUENTS = "index_constituents"  # costituenti dell'indice (non del fondo)
    #: L'emittente pubblica PIU' componenti (es. paniere fisico + paniere di
    #: garanzia dello swap), ciascuna con pesi che sommano a 100%, e il file
    #: scaricato ne contiene una sola. Sommare quella sola equivale a
    #: descrivere meta' fondo dicendo che e' tutto.
    PARTIAL_COMPONENT = "partial_component"
    HYBRID_BASKET = "hybrid_basket"       # componente di un fondo a replica ibrida
    UNKNOWN = "unknown"


class DataOrigin(str, Enum):
    """Massima trasparenza: da dove viene ogni singolo valore."""

    PROVIDER = "provider"        # dato ufficiale del provider, invariato
    DERIVED = "derived"          # calcolato da noi a partire da dati provider
    NORMALIZED = "normalized"    # valore provider mappato su tassonomia standard
    ESTIMATED = "estimated"      # stimato (mai usato per pesi o importi)
    MISSING = "missing"          # non disponibile


class FetchStatus(str, Enum):
    OK = "ok"
    CACHED_STALE = "cached_stale"      # fonte online non raggiunta, mostro cache
    FAILED = "failed"
    SUSPECT = "suspect"                # scaricato ma non supera i sanity check
    NOT_SUPPORTED = "not_supported"    # provider senza fonte automatica verificata
    MANUAL = "manual"


@dataclass
class ETFMetadata:
    isin: str
    name: str | None = None
    provider: str | None = None
    provider_key: str | None = None      # chiave interna del provider (portfolioId, ticker, ...)
    ticker: str | None = None
    share_class: str | None = None
    currency: str | None = None
    domicile: str | None = None
    asset_class: str | None = None
    replication: ReplicationMethod = ReplicationMethod.UNKNOWN
    product_page_url: str | None = None
    holdings_source_url: str | None = None
    ter: float | None = None
    #: Annotazioni dell'emittente utili all'utente (es. la strategia dichiarata).
    notes: str | None = None
    #: Quando i metadati sono stati letti dall'emittente l'ultima volta
    #: (dalla 1.4.0: oltre 24 ore si rileggono, vedi Resolver.resolve).
    aggiornato_il: datetime | None = None

    def display_name(self) -> str:
        return self.name or self.isin


@dataclass
class Holding:
    """Una riga del file holdings di un ETF, già normalizzata nei campi chiave."""

    etf_isin: str
    name: str
    weight: float                       # percentuale 0..100 del fondo
    security_isin: str | None = None
    ticker: str | None = None
    exchange: str | None = None
    country_raw: str | None = None
    country_normalized: str | None = None
    sector_raw: str | None = None
    sector_normalized: str | None = None
    asset_type: AssetType = AssetType.UNKNOWN
    currency: str | None = None
    market_value: float | None = None
    shares: float | None = None
    sedol: str | None = None
    cusip: str | None = None
    figi: str | None = None
    country_origin: DataOrigin = DataOrigin.MISSING
    sector_origin: DataOrigin = DataOrigin.MISSING
    # ---- obbligazioni (dalla 1.4.0): solo cio' che la fonte pubblica ------
    maturity: date | None = None          # data di scadenza del titolo
    coupon: float | None = None           # cedola annua in percentuale (2.5 = 2,5%)
    rating: str | None = None             # rating come lo scrive la fonte ("Aa3", "BBB+")
    #: categoria dell'emittente (chiave di normalization.CATEGORIE_OBBLIGAZIONARIE)
    bond_sector: str | None = None
    duration: float | None = None         # duration del singolo titolo, se pubblicata
    maturity_origin: DataOrigin = DataOrigin.MISSING
    bond_sector_origin: DataOrigin = DataOrigin.MISSING
    rating_origin: DataOrigin = DataOrigin.MISSING

    def is_lookthrough_equity(self) -> bool:
        return self.asset_type in LOOKTHROUGH_EQUITY_TYPES

    def is_security(self) -> bool:
        """True se la riga rappresenta un titolo sottostante (non cassa/derivati).

        Le righe con tipo non dichiarato (UNKNOWN) sono considerate titoli, ma
        vengono segnalate separatamente nella sezione Qualità dati.
        """
        return self.asset_type not in NON_SECURITY_TYPES


@dataclass
class HoldingsSnapshot:
    """Il risultato di un download: holdings + tutta la tracciabilità."""

    etf_isin: str
    holdings: list[Holding] = field(default_factory=list)
    holdings_date: date | None = None
    download_timestamp: datetime | None = None
    source_url: str | None = None
    source_type: SourceType = SourceType.MANUAL_IMPORT
    provider: str | None = None
    method: str | None = None           # descrizione umana del metodo usato
    file_hash: str | None = None
    raw_path: str | None = None
    status: FetchStatus = FetchStatus.OK
    message: str | None = None
    basket_kind: BasketKind = BasketKind.UNKNOWN
    replication: ReplicationMethod = ReplicationMethod.UNKNOWN
    provider_country_breakdown: dict[str, float] = field(default_factory=dict)
    provider_sector_breakdown: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    #: Momento dell'ultimo controllo ONLINE riuscito della fonte (anche quando
    #: il contenuto era identico e si e' tenuta la cache). Distinto dalla data
    #: delle holdings e dalla data di download: un dato scaricato ieri e
    #: riverificato oggi e' "controllato oggi", ma resta "riferito a ieri".
    checked_at: datetime | None = None

    @property
    def n_holdings(self) -> int:
        return len(self.holdings)

    @property
    def sum_weights(self) -> float:
        return sum(h.weight for h in self.holdings)

    def age_days(self, today: date | None = None) -> int | None:
        if self.holdings_date is None:
            return None
        today = today or date.today()
        return (today - self.holdings_date).days

    def lookthrough_reliable(self) -> bool:
        """True se il look-through economico è affidabile.

        Per un ETF sintetico o IBRIDO il file rappresenta il paniere
        sostitutivo o il collaterale: NON è l'esposizione economica
        all'indice. Lo stesso vale se l'emittente pubblica più componenti e
        noi ne abbiamo scaricata una sola.

        La condizione sul metodo di replica è ridondante rispetto a
        `basket_kind` ed è voluta: se un giorno un provider dimenticasse di
        classificare il paniere, un ETF dichiarato non fisico resterebbe
        comunque fuori dalle aggregazioni. Su questo punto la ridondanza
        costa poco e l'errore costa molto.
        """
        return (self.basket_kind == BasketKind.PORTFOLIO
                and self.replication in {ReplicationMethod.PHYSICAL,
                                         ReplicationMethod.UNKNOWN}
                and self.status in {FetchStatus.OK, FetchStatus.MANUAL,
                                    FetchStatus.CACHED_STALE})


#: sigla di una valuta («EUR», «USD»; «GBX» sono i pence)
_SIGLA_VALUTA = re.compile(r"[A-Z]{3}")


def sigla_valuta(v: Any) -> str | None:
    """"eur" -> "EUR"; None se non è una sigla di tre lettere (dato di un file)."""
    testo = v.strip().upper() if isinstance(v, str) else ""
    return testo if _SIGLA_VALUTA.fullmatch(testo) else None


def _testo_breve(v: Any, massimo: int = 300) -> str | None:
    """Testo letto da un file di portafoglio: una riga, di lunghezza limitata."""
    if v is None or isinstance(v, (dict, list)):
        return None
    return " ".join(str(v).split())[:massimo] or None


@dataclass
class ValutazioneQuote:
    """Come è stato calcolato l'importo di una posizione espressa in quote (dalla 1.5.0).

    importo = quote x NAV ufficiale dell'emittente, convertito in euro con il
    cambio di riferimento della BCE. Ogni elemento conserva la propria data e
    la propria fonte: nulla viene stimato.
    """

    nav: float                              # valore della quota, nella valuta del NAV
    valuta: str                             # valuta del NAV ("EUR", "USD", ...)
    data_nav: date | None = None            # data del NAV (None: l'emittente non la indica)
    cambio: float | None = None             # unita' di valuta per 1 euro (BCE); None se EUR
    data_cambio: date | None = None
    fonte_nav: str | None = None            # pagina / API dell'emittente
    calcolato_il: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"nav": self.nav, "valuta": self.valuta,
                "data_nav": self.data_nav.isoformat() if self.data_nav else None,
                "cambio": self.cambio,
                "data_cambio": self.data_cambio.isoformat() if self.data_cambio else None,
                "fonte_nav": self.fonte_nav,
                "calcolato_il": self.calcolato_il.isoformat() if self.calcolato_il else None}

    @staticmethod
    def from_dict(d: Any) -> "ValutazioneQuote | None":
        if not isinstance(d, dict):
            return None
        try:
            nav = float(d.get("nav"))
        except (TypeError, ValueError):
            return None
        valuta = sigla_valuta(d.get("valuta"))
        if not isfinite(nav) or nav <= 0 or valuta is None:
            return None

        def _d(v):
            try:
                return date.fromisoformat(str(v)[:10]) if v else None
            except ValueError:
                return None

        def _dt(v):
            try:
                return datetime.fromisoformat(str(v)) if v else None
            except ValueError:
                return None

        cambio = d.get("cambio")
        try:
            cambio = float(cambio) if cambio is not None else None
        except (TypeError, ValueError):
            cambio = None
        return ValutazioneQuote(nav=nav, valuta=valuta, data_nav=_d(d.get("data_nav")),
                                cambio=cambio, data_cambio=_d(d.get("data_cambio")),
                                fonte_nav=_testo_breve(d.get("fonte_nav")),
                                calcolato_il=_dt(d.get("calcolato_il")))


@dataclass
class PortfolioPosition:
    isin: str
    amount: float                      # importo investito, valuta di portafoglio
    label: str | None = None
    provider_hint: str | None = None   # es. ticker VanEck o classID WisdomTree
    manual_file: str | None = None     # percorso file holdings importato manualmente
    #: Dalla 1.5.0, FACOLTATIVO: numero di quote possedute. Se indicato,
    #: l'importo si calcola da quote x NAV ufficiale (vedi ValutazioneQuote);
    #: finche' il NAV non e' disponibile resta l'ultimo importo noto.
    quote: float | None = None
    valutazione: ValutazioneQuote | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.amount, (int, float)) or not isfinite(self.amount) or self.amount < 0:
            raise ValueError(N_("L'importo deve essere un numero finito non negativo."))
        if self.quote is not None:
            if (not isinstance(self.quote, (int, float)) or isinstance(self.quote, bool)
                    or not isfinite(self.quote) or self.quote <= 0):
                raise ValueError(N_("Il numero di quote deve essere un numero positivo."))

    @property
    def in_quote(self) -> bool:
        return self.quote is not None


@dataclass
class Portfolio:
    positions: list[PortfolioPosition] = field(default_factory=list)
    currency: str = "EUR"
    name: str = N_("Portafoglio")
    #: Dalla 1.5.0: allocazione obiettivo scelta dall'utente (vedi
    #: app.analytics.obiettivi). Solo descrittiva: non muove nulla.
    obiettivi: dict[str, Any] = field(default_factory=dict)

    @property
    def total_amount(self) -> float:
        return sum(p.amount for p in self.positions)

    def to_dict(self, *, per_questo_pc: bool = False) -> dict[str, Any]:
        """Il portafoglio come si scrive in un file JSON.

        Dalla 1.14.0 i file salvati dall'utente, che si possono mandare ad altri, non
        contengono i percorsi dei file importati a mano (dentro c'è il nome dell'utente
        di Windows): resta scritto solo che l'ETF era importato a mano. I percorsi
        stanno soltanto nel salvataggio automatico (per_questo_pc=True).
        """
        out: dict[str, Any] = {
            "name": self.name,
            "currency": self.currency,
            "positions": [],
        }
        for p in self.positions:
            voce: dict[str, Any] = {
                "isin": p.isin,
                "amount": p.amount,
                "label": p.label,
                "provider_hint": p.provider_hint,
                "manual_file": p.manual_file if per_questo_pc else None,
            }
            if p.manual_file and not per_questo_pc:
                voce["import_manuale"] = True
            if p.quote is not None:
                voce["quote"] = p.quote
                if p.valutazione is not None:
                    voce["valutazione"] = p.valutazione.to_dict()
            out["positions"].append(voce)
        if self.obiettivi:
            out["obiettivi"] = self.obiettivi
        return out

    @staticmethod
    def from_dict(d: dict[str, Any], *, di_questo_pc: bool = False) -> "Portfolio":
        """Portafoglio da un file JSON (dato NON fidato: può venire da chiunque).

        Dalla 1.7.0:
        - un "ISIN" che non ha la forma di un ISIN (12 caratteri, 2 lettere,
          9 alfanumerici, 1 cifra) rende il file non valido: il codice finisce
          anche nei nomi delle cartelle dei dati e "../.." non deve arrivarci;
        - lo stesso ISIN ripetuto diventa UNA posizione (importi sommati):
          prima ogni riga era contata come un ETF a sé, con sovrapposizioni
          e contributi sbagliati.

        Dalla 1.14.0:
        - il percorso di un file ("manual_file") si legge solo dal salvataggio
          automatico (di_questo_pc=True): quello scritto in un file ricevuto da altri
          poteva portare Windows a collegarsi a un server scelto da chi l'ha scritto;
        - la valuta è una sigla di tre lettere, altrimenti EUR; nomi ed etichette sono
          testi di lunghezza limitata.
        """
        posizioni: list[PortfolioPosition] = []
        per_isin: dict[str, PortfolioPosition] = {}
        for p in d.get("positions", []):
            isin = str(p["isin"]).strip().upper()
            if not FORMA_ISIN.match(isin):
                raise ValueError(N_("Codice ISIN non valido nel file: {isin}").format(
                    isin=repr(isin[:40])))
            quote = p.get("quote")
            try:
                quote = float(quote) if quote not in (None, "") else None
            except (TypeError, ValueError):
                quote = None
            if quote is not None and (not isfinite(quote) or quote <= 0):
                quote = None
            pos = PortfolioPosition(
                isin=isin,
                amount=float(p["amount"]),
                label=_testo_breve(p.get("label")),
                provider_hint=_testo_breve(p.get("provider_hint")),
                manual_file=(str(p["manual_file"]) if di_questo_pc and p.get("manual_file")
                             else None),
                quote=quote,
                valutazione=ValutazioneQuote.from_dict(p.get("valutazione")) if quote else None,
            )
            prima = per_isin.get(isin)
            if prima is None:
                per_isin[isin] = pos
                posizioni.append(pos)
                continue
            prima.amount += pos.amount
            if prima.quote is not None and pos.quote is not None:
                prima.quote += pos.quote
            else:
                prima.quote = None
            prima.valutazione = None
            prima.label = prima.label or pos.label
            prima.provider_hint = prima.provider_hint or pos.provider_hint
            prima.manual_file = prima.manual_file or pos.manual_file
        obiettivi = d.get("obiettivi")
        return Portfolio(
            name=_testo_breve(d.get("name")) or N_("Portafoglio"),
            currency=sigla_valuta(d.get("currency")) or "EUR",
            positions=posizioni,
            obiettivi=obiettivi if isinstance(obiettivi, dict) else {},
        )
