"""Motore di look-through: esposizioni, aggregazioni, copertura.

Formula base per ogni holding:

    esposizione = importo investito nell'ETF x (peso holding / 100)

Le esposizioni della stessa società presenti in ETF diversi si sommano.
Nulla viene mai normalizzato a 100%: se il 2% non è classificato, resta 2%
non classificato e la copertura lo dichiara.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime

from app.config import cadence_for
from app.i18n import N_
from app.analytics.dedup import (
    base_company_name, company_key, company_key_parts, resolve_company_keys,
    security_key, share_class_label,
)
from app.models.core import (
    AssetType, BasketKind, DataOrigin, FetchStatus, Holding, HoldingsSnapshot,
    Portfolio, PortfolioPosition,
)

UNCLASSIFIED = N_("Non classificato")
#: Le obbligazioni non hanno settore GICS: non e' un dato mancante,
#: e' un dato che non esiste. Riga separata per non confondere le due cose.
BOND_NO_SECTOR = N_("Obbligazioni (settore non applicabile)")


@dataclass
class ETFContribution:
    etf_isin: str
    etf_name: str
    exposure: float
    weight_in_etf: float


@dataclass
class SecurityExposure:
    """Esposizione a livello di singolo titolo (share class distinte)."""

    key: tuple[str, str]
    name: str
    ticker: str | None = None
    security_isin: str | None = None
    country: str | None = None
    sector: str | None = None
    asset_type: AssetType = AssetType.UNKNOWN
    share_class: str | None = None
    exposure: float = 0.0
    contributions: list[ETFContribution] = field(default_factory=list)

    @property
    def etf_count(self) -> int:
        return len({c.etf_isin for c in self.contributions})


@dataclass
class CompanyExposure:
    """Esposizione consolidata per società (share class unite)."""

    key: tuple[str, str]
    name: str
    country: str | None = None
    sector: str | None = None
    exposure: float = 0.0
    securities: list[SecurityExposure] = field(default_factory=list)
    contributions: list[ETFContribution] = field(default_factory=list)

    @property
    def etf_count(self) -> int:
        return len({c.etf_isin for c in self.contributions})

    @property
    def tickers(self) -> list[str]:
        return sorted({s.ticker for s in self.securities if s.ticker})

    @property
    def isins(self) -> list[str]:
        return sorted({s.security_isin for s in self.securities if s.security_isin})


@dataclass
class BucketExposure:
    label: str
    exposure: float = 0.0

    def pct_of(self, total: float) -> float:
        return 100.0 * self.exposure / total if total else 0.0


@dataclass
class ETFReport:
    """Riga della sezione FONTI DATI / stato per un singolo ETF."""

    isin: str
    name: str
    provider: str | None
    amount: float
    method: str | None
    source_url: str | None
    source_type: str | None
    holdings_date: date | None
    download_timestamp: datetime | None = None
    n_holdings: int = 0
    sum_weights: float = 0.0
    status: FetchStatus = FetchStatus.FAILED
    message: str = ""
    basket_kind: BasketKind = BasketKind.UNKNOWN
    replication: str = "unknown"
    warnings: list[str] = field(default_factory=list)
    age_days: int | None = None
    coverage_company: float = 0.0
    coverage_country: float = 0.0
    coverage_sector: float = 0.0
    lookthrough_reliable: bool = False
    file_hash: str | None = None
    raw_path: str | None = None
    #: Ultimo controllo online riuscito della fonte (vedi HoldingsSnapshot).
    checked_at: datetime | None = None
    #: "daily" o "monthly": con che ritmo l'emittente pubblica la composizione.
    cadence: str = "daily"
    #: Dalla 1.4.0: classe di attivo dichiarata dall'emittente (testo originale)
    #: e classe usata dal programma, con il modo in cui e' stata stabilita.
    asset_class: str | None = None
    classe: str = "non_determinata"
    classe_fonte: str = ""


@dataclass
class AnalysisResult:
    portfolio_value: float = 0.0
    analysed_value: float = 0.0          # valore degli ETF con look-through utilizzabile
    excluded_value: float = 0.0          # ETF falliti / non affidabili
    companies: list[CompanyExposure] = field(default_factory=list)
    securities: list[SecurityExposure] = field(default_factory=list)
    countries: list[BucketExposure] = field(default_factory=list)
    sectors: list[BucketExposure] = field(default_factory=list)
    etfs: list[ETFReport] = field(default_factory=list)
    coverage_company: float = 0.0
    coverage_country: float = 0.0
    coverage_sector: float = 0.0
    unclassified_country: float = 0.0
    unclassified_sector: float = 0.0
    non_security_exposure: float = 0.0   # cassa, derivati, partite tecniche
    unknown_type_exposure: float = 0.0   # titoli con tipo non dichiarato
    #: Esposizione il cui paese/settore NON e' dichiarato dall'emittente del
    #: fondo ma ricostruito per ISIN dai file di altri emittenti. Va tenuta
    #: separata e mostrata: e' un dato pubblicato, ma non da chi gestisce
    #: questo ETF, e chi legge ha diritto di saperlo.
    derived_country_exposure: float = 0.0
    derived_sector_exposure: float = 0.0
    warnings: list[str] = field(default_factory=list)
    currency: str = "EUR"
    #: Dalla 1.4.0 il portafoglio si divide in parte azionaria e parte
    #: obbligazionaria. Aziende, paesi e settori sono quelli della parte
    #: azionaria; la parte obbligazionaria ha la sua analisi (bond).
    equity_value: float = 0.0
    bond_value: float = 0.0
    #: parte azionaria scomposta nei singoli titoli (esclusi gli ETF non analizzabili)
    equity_analysed_value: float = 0.0
    bond: object | None = None             # AnalisiObbligazionaria
    #: Dalla 1.6.0: per ogni paese / settore, quanto vi contribuisce ciascun ETF
    #: (etichetta -> isin -> esposizione nella valuta del portafoglio). Sono le
    #: STESSE somme che formano countries/sectors: un dettaglio per ETF si
    #: riconcilia sempre con il totale della categoria.
    countries_by_etf: dict[str, dict[str, float]] = field(default_factory=dict)
    sectors_by_etf: dict[str, dict[str, float]] = field(default_factory=dict)
    #: cassa, derivati e partite tecniche della parte azionaria, per ETF
    non_security_by_etf: dict[str, float] = field(default_factory=dict)
    #: parte azionaria NON scomposta (ETF senza dati o con paniere non
    #: economico), per ETF: e' la quota "non disponibile" delle tabelle
    excluded_equity_by_etf: dict[str, float] = field(default_factory=dict)
    #: parte azionaria analizzata ma NON elencata nel file dell'emittente
    #: (somma dei pesi diversa da 100%), per ETF, con segno: la differenza non
    #: viene ridistribuita sulle righe note, resta dichiarata
    unlisted_by_etf: dict[str, float] = field(default_factory=dict)
    #: parte obbligazionaria per ETF (ETF obbligazionari interi e quota
    #: obbligazionaria degli ETF misti): somma = bond_value
    bond_by_etf: dict[str, float] = field(default_factory=dict)

    @property
    def excluded_equity_value(self) -> float:
        return sum(self.excluded_equity_by_etf.values())

    @property
    def equity_base(self) -> float:
        """Denominatore delle coperture azionarie: la parte azionaria.

        Con un portafoglio tutto azionario coincide con il valore totale,
        come nelle versioni precedenti.
        """
        return self.equity_value if self.bond_value > 0 else self.portfolio_value

    def pct_azionaria(self, esposizione: float) -> float:
        base = self.equity_base
        return 100.0 * esposizione / base if base else 0.0

    @property
    def n_companies(self) -> int:
        return len(self.companies)

    @property
    def oldest_holdings_date(self) -> date | None:
        ds = [e.holdings_date for e in self.etfs if e.holdings_date]
        return min(ds) if ds else None

    @property
    def newest_holdings_date(self) -> date | None:
        ds = [e.holdings_date for e in self.etfs if e.holdings_date]
        return max(ds) if ds else None


def _reconcile_unknown_country(groups: dict[tuple[str, str], CompanyExposure]
                               ) -> dict[tuple[str, str], CompanyExposure]:
    """Unisce i gruppi con paese sconosciuto ('?') a un gruppo noto omonimo.

    L'unione avviene SOLO se il nome base corrisponde a esattamente un gruppo
    con paese noto: in caso di ambiguità i gruppi restano separati (meglio
    due righe corrette che una fusione sbagliata).
    """
    by_base: dict[str, list[tuple[str, str]]] = {}
    for k in groups:
        parts = company_key_parts(k)
        if not parts:
            continue
        cc, base = parts
        if cc != "?":
            by_base.setdefault(base, []).append(k)

    merged: dict[tuple[str, str], CompanyExposure] = {}
    for k, v in groups.items():
        parts = company_key_parts(k)
        target = k
        if parts and parts[0] == "?":
            candidates = by_base.get(parts[1], [])
            if len(candidates) == 1:
                target = candidates[0]
        if target in merged:
            dst = merged[target]
            dst.exposure += v.exposure
            dst.securities.extend(v.securities)
            dst.contributions.extend(v.contributions)
            dst.country = dst.country or v.country
            dst.sector = dst.sector or v.sector
        else:
            merged[target] = v
    return merged


def classi_etf(portfolio: Portfolio, snapshots: dict[str, HoldingsSnapshot],
               reports: dict[str, ETFReport] | None = None,
               dichiarate: dict[str, str | None] | None = None) -> dict:
    """isin -> EsitoClasse per ogni ETF del portafoglio (vedi analytics/classe.py)."""
    from app.analytics.classe import classifica
    reports = reports or {}
    dichiarate = dichiarate or {}
    out = {}
    for pos in portfolio.positions:
        isin = pos.isin.upper()
        rep = reports.get(isin)
        asset_class = dichiarate.get(isin) or (rep.asset_class if rep is not None else None)
        snap = snapshots.get(isin)
        # Dalla 1.7.0 la composizione decide la classe solo se rappresenta
        # davvero il fondo: il paniere di garanzia di un ETF sintetico (spesso
        # titoli di Stato) faceva passare per obbligazionario un ETF azionario.
        utile = (snap is not None and snap.n_holdings
                 and (not hasattr(snap, "lookthrough_reliable") or snap.lookthrough_reliable()))
        out[isin] = classifica(asset_class, snap if utile else None)
    return out


def analyse(portfolio: Portfolio,
            snapshots: dict[str, HoldingsSnapshot],
            reports: dict[str, ETFReport] | None = None,
            *, today: date | None = None,
            dichiarate: dict[str, str | None] | None = None,
            metriche_obbligazionarie: dict[str, dict] | None = None,
            rating_pubblicati: dict[str, list] | None = None) -> AnalysisResult:
    """Esegue il look-through completo del portafoglio.

    snapshots: isin ETF -> snapshot da usare (già scelto fra online e cache).
               Gli ETF assenti o con look-through non affidabile sono esclusi
               dai calcoli di esposizione ma restano visibili nel report.
    dichiarate: isin ETF -> classe di attivo dichiarata dall'emittente.
    Dalla 1.4.0 gli ETF obbligazionari non entrano in aziende/paesi/settori:
    hanno la loro analisi in res.bond (vedi analytics/obbligazioni.py).
    """
    from app.analytics.obbligazioni import analizza as analizza_obbligazioni
    from app.models.core import ClasseETF
    today = today or date.today()
    res = AnalysisResult(currency=portfolio.currency)
    res.portfolio_value = portfolio.total_amount
    reports = reports or {}
    classi = classi_etf(portfolio, snapshots, reports, dichiarate)
    voci_obbligazionarie: list[dict] = []

    sec_groups: dict[tuple[str, str], SecurityExposure] = {}
    comp_groups: dict[tuple[str, str], CompanyExposure] = {}
    country_exp: dict[str, float] = {}
    sector_exp: dict[str, float] = {}

    # Le chiavi societa' si decidono guardando TUTTE le righe insieme, non una
    # alla volta: e' l'unico modo per accorgersi che in un file convivono
    # "HEINEKEN NV" e "HEINEKEN HOLDING NV", cioe' due societa' quotate diverse
    # che il solo nome base confonderebbe. Vedi dedup.resolve_company_keys.
    def _parte_azionaria(riga, parte: str) -> bool:
        """La posizione entra nell'analisi azionaria?"""
        if parte == "obbligazioni":
            return False
        if parte == "righe":                 # ETF misto: ogni riga va nella sua parte
            return riga.asset_type != AssetType.BOND
        return True

    righe_analizzate = []
    for _pos in portfolio.positions:
        _snap = snapshots.get(_pos.isin.upper())
        if _snap is None or _snap.n_holdings == 0 or not _snap.lookthrough_reliable():
            continue
        _parte = classi[_pos.isin.upper()].classe.parte
        righe_analizzate.extend(h for h in _snap.holdings
                                if h.is_security() and _parte_azionaria(h, _parte))
    mappa_chiavi = resolve_company_keys(righe_analizzate)

    for pos in portfolio.positions:
        isin = pos.isin.upper()
        source_report = reports.get(isin)
        rep = (replace(source_report, warnings=list(source_report.warnings))
               if source_report is not None else None)
        snap = snapshots.get(isin)

        if rep is None:
            rep = ETFReport(
                isin=isin, name=(snap.etf_isin if snap else isin), provider=None,
                amount=pos.amount, method=None, source_url=None, source_type=None,
                holdings_date=None)
        rep.amount = pos.amount
        esito_classe = classi[isin]
        rep.classe = esito_classe.classe.value
        rep.classe_fonte = esito_classe.fonte
        if dichiarate and dichiarate.get(isin):
            rep.asset_class = dichiarate[isin]
        if esito_classe.avviso and esito_classe.avviso not in rep.warnings:
            rep.warnings.append(esito_classe.avviso)
        parte = esito_classe.classe.parte

        if snap is None or snap.n_holdings == 0:
            res.excluded_value += pos.amount
            rep.status = rep.status or FetchStatus.FAILED
            rep.cadence = cadence_for(rep.provider)
            res.etfs.append(rep)
            if parte == "obbligazioni":
                res.bond_value += pos.amount
                res.bond_by_etf[isin] = res.bond_by_etf.get(isin, 0.0) + pos.amount
                voci_obbligazionarie.append({"isin": isin, "nome": rep.name or isin,
                                             "importo": pos.amount, "snap": None,
                                             "incluso": False})
            else:
                res.equity_value += pos.amount
                res.excluded_equity_by_etf[isin] = (res.excluded_equity_by_etf.get(isin, 0.0)
                                                    + pos.amount)
            continue

        if snap.status is not None:
            rep.status = snap.status
        rep.message = snap.message or rep.message
        rep.provider = rep.provider or snap.provider
        rep.method = rep.method or snap.method
        rep.source_url = rep.source_url or snap.source_url
        rep.source_type = rep.source_type or snap.source_type.value
        rep.n_holdings = snap.n_holdings
        rep.sum_weights = snap.sum_weights
        rep.holdings_date = snap.holdings_date
        rep.download_timestamp = snap.download_timestamp
        rep.age_days = snap.age_days(today)
        rep.basket_kind = snap.basket_kind
        rep.replication = snap.replication.value
        rep.warnings = list(dict.fromkeys(rep.warnings + snap.warnings))
        rep.file_hash = snap.file_hash
        rep.raw_path = snap.raw_path
        rep.checked_at = snap.checked_at
        rep.cadence = cadence_for(rep.provider or snap.provider)
        rep.lookthrough_reliable = snap.lookthrough_reliable()

        if not snap.lookthrough_reliable():
            res.excluded_value += pos.amount
            rep.message = (rep.message + " " if rep.message else "") + N_(
                "Look-through economico non disponibile con sufficiente affidabilità: "
                "l'ETF è escluso dalle aggregazioni ma resta elencato.")
            res.warnings.append(
                N_("{isin}: escluso dalle aggregazioni ({paniere}).").format(
                    isin=isin, paniere=snap.basket_kind.value))
            res.etfs.append(rep)
            if parte == "obbligazioni":
                res.bond_value += pos.amount
                res.bond_by_etf[isin] = res.bond_by_etf.get(isin, 0.0) + pos.amount
                voci_obbligazionarie.append({"isin": isin, "nome": rep.name or isin,
                                             "importo": pos.amount, "snap": snap,
                                             "incluso": False})
            else:
                res.equity_value += pos.amount
                res.excluded_equity_by_etf[isin] = (res.excluded_equity_by_etf.get(isin, 0.0)
                                                    + pos.amount)
            continue

        res.analysed_value += pos.amount

        # ---- parte obbligazionaria (dalla 1.4.0) ------------------------
        if parte == "obbligazioni":
            res.bond_value += pos.amount
            res.bond_by_etf[isin] = res.bond_by_etf.get(isin, 0.0) + pos.amount
            voci_obbligazionarie.append({"isin": isin, "nome": rep.name or isin,
                                         "importo": pos.amount, "snap": snap,
                                         "incluso": True})
            rep.n_holdings = snap.n_holdings
            res.etfs.append(rep)
            continue
        if parte == "righe":
            # ETF misto: la quota obbligazionaria (in peso) va nell'altra parte.
            peso_tot = sum(h.weight for h in snap.holdings) or 100.0
            righe_bond = [h for h in snap.holdings if h.asset_type == AssetType.BOND]
            quota_bond = sum(h.weight for h in righe_bond) / peso_tot
            res.bond_value += pos.amount * quota_bond
            res.bond_by_etf[isin] = res.bond_by_etf.get(isin, 0.0) + pos.amount * quota_bond
            res.equity_value += pos.amount * (1.0 - quota_bond)
            res.equity_analysed_value += pos.amount * (1.0 - quota_bond)
            parte_azionaria_etf = pos.amount * (1.0 - quota_bond)
            if righe_bond:
                voci_obbligazionarie.append({"isin": isin, "nome": rep.name or isin,
                                             "importo": pos.amount, "snap": snap,
                                             "incluso": True, "righe": righe_bond,
                                             "quota": quota_bond})
        else:
            res.equity_value += pos.amount
            res.equity_analysed_value += pos.amount
            parte_azionaria_etf = pos.amount
        righe_parte_azionaria = sum(pos.amount * (h.weight / 100.0) for h in snap.holdings
                                    if not (parte == "righe" and h.asset_type == AssetType.BOND))
        non_elencata = parte_azionaria_etf - righe_parte_azionaria
        if abs(non_elencata) > 1e-9:
            res.unlisted_by_etf[isin] = non_elencata

        etf_name = rep.name or isin
        etf_company_exp = 0.0
        etf_country_known = 0.0
        etf_sector_known = 0.0

        for h in snap.holdings:
            exposure = pos.amount * (h.weight / 100.0)
            if parte == "righe" and h.asset_type == AssetType.BOND:
                continue                      # gia' nella parte obbligazionaria
            if not h.is_security():
                res.non_security_exposure += exposure
                res.non_security_by_etf[isin] = res.non_security_by_etf.get(isin, 0.0) + exposure
                continue
            if h.asset_type == AssetType.UNKNOWN:
                res.unknown_type_exposure += exposure

            etf_company_exp += exposure

            # ---- livello titolo
            skey = security_key(h)
            se = sec_groups.get(skey)
            if se is None:
                se = SecurityExposure(
                    key=skey, name=h.name, ticker=h.ticker,
                    security_isin=h.security_isin, country=h.country_normalized,
                    sector=h.sector_normalized, asset_type=h.asset_type,
                    share_class=share_class_label(h.name))
                sec_groups[skey] = se
            se.exposure += exposure
            se.country = se.country or h.country_normalized
            se.sector = se.sector or h.sector_normalized
            se.contributions.append(ETFContribution(isin, etf_name, exposure, h.weight))

            # ---- livello societa'
            ckey = mappa_chiavi.get(id(h)) or company_key(h)
            ce = comp_groups.get(ckey)
            if ce is None:
                # Se la chiave e' stata disambiguata (contiene '#'), l'etichetta
                # deve mostrare la differenza, altrimenti l'utente vedrebbe due
                # righe chiamate entrambe "Heineken".
                etichetta = base_company_name(h.name).title() or h.name
                parti_chiave = company_key_parts(ckey)
                if parti_chiave is not None and parti_chiave[1].split("#", 1)[0]:
                    # dalla 1.7.0 le grafie diverse dello stesso titolo (stesso
                    # ISIN) condividono una chiave: il nome viene dalla chiave,
                    # non dalla prima riga incontrata
                    etichetta = parti_chiave[1].split("#", 1)[0].title()
                if "#" in ckey[1]:
                    etichetta = ckey[1].split("#", 1)[1].title() or etichetta
                ce = CompanyExposure(key=ckey, name=etichetta,
                                     country=h.country_normalized,
                                     sector=h.sector_normalized)
                comp_groups[ckey] = ce
            ce.exposure += exposure
            ce.country = ce.country or h.country_normalized
            ce.sector = ce.sector or h.sector_normalized
            ce.contributions.append(ETFContribution(isin, etf_name, exposure, h.weight))
            if se not in ce.securities:
                ce.securities.append(se)

            if h.country_origin == DataOrigin.DERIVED:
                res.derived_country_exposure += exposure
            if h.sector_origin == DataOrigin.DERIVED:
                res.derived_sector_exposure += exposure

            # ---- geografia e settori (nessuna stima: solo dati presenti)
            c = h.country_normalized or UNCLASSIFIED
            country_exp[c] = country_exp.get(c, 0.0) + exposure
            per_etf = res.countries_by_etf.setdefault(c, {})
            per_etf[isin] = per_etf.get(isin, 0.0) + exposure
            if h.country_normalized:
                etf_country_known += exposure
            else:
                res.unclassified_country += exposure

            # Un'obbligazione non ha un settore GICS: la fonte scrive
            # "Government" o nulla. Metterla fra i "non classificati" fa
            # sembrare un buco quello che e' un dato inesistente per natura,
            # quindi ha una riga sua. Resta comunque fuori dal classificato.
            s = h.sector_normalized or (
                BOND_NO_SECTOR if h.asset_type == AssetType.BOND else UNCLASSIFIED)
            sector_exp[s] = sector_exp.get(s, 0.0) + exposure
            per_etf = res.sectors_by_etf.setdefault(s, {})
            per_etf[isin] = per_etf.get(isin, 0.0) + exposure
            if h.sector_normalized:
                etf_sector_known += exposure
            else:
                res.unclassified_sector += exposure

        # Dalla 1.7.0 sulla parte azionaria dell'ETF (per un ETF misto la sua
        # quota obbligazionaria non puo' avere aziende, paesi azionari o
        # settori): prima un misto 60/40 analizzato per intero risultava
        # coperto al 60%.
        base_etf = parte_azionaria_etf
        rep.coverage_company = 100.0 * etf_company_exp / base_etf if base_etf else 0.0
        rep.coverage_country = 100.0 * etf_country_known / base_etf if base_etf else 0.0
        rep.coverage_sector = 100.0 * etf_sector_known / base_etf if base_etf else 0.0
        res.etfs.append(rep)

    comp_groups = _reconcile_unknown_country(comp_groups)

    res.securities = sorted(sec_groups.values(), key=lambda x: -x.exposure)
    res.companies = sorted(comp_groups.values(), key=lambda x: -x.exposure)
    res.countries = sorted((BucketExposure(k, v) for k, v in country_exp.items()),
                           key=lambda x: -x.exposure)
    res.sectors = sorted((BucketExposure(k, v) for k, v in sector_exp.items()),
                         key=lambda x: -x.exposure)

    res.bond = analizza_obbligazioni(voci_obbligazionarie,
                                     metriche=metriche_obbligazionarie,
                                     rating_pubblicati=rating_pubblicati, oggi=today)

    # Coperture della parte azionaria. Con un portafoglio solo azionario il
    # denominatore e' il valore totale, come prima della 1.4.0.
    total = res.equity_base
    if total:
        classified_company = sum(c.exposure for c in res.companies)
        res.coverage_company = 100.0 * classified_company / total
        known_c = sum(b.exposure for b in res.countries if b.label != UNCLASSIFIED)
        known_s = sum(b.exposure for b in res.sectors
                      if b.label not in (UNCLASSIFIED, BOND_NO_SECTOR))
        res.coverage_country = 100.0 * known_c / total
        res.coverage_sector = 100.0 * known_s / total
    return res


def company_weight(res: AnalysisResult, exposure: float) -> float:
    """Peso di un'esposizione sul valore TOTALE del portafoglio (non sul solo
    valore analizzato): così la somma non viene gonfiata artificialmente."""
    return 100.0 * exposure / res.portfolio_value if res.portfolio_value else 0.0
