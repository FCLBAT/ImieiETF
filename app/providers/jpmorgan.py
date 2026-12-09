"""J.P. Morgan Asset Management - ETF UCITS (dalla 1.5.0).

FONTE VERIFICATA REALMENTE IL 28/10/2026 (sonde 5 e 6, file in
tests/fixtures/jpm_*):

  GET https://am.jpmorgan.com/FundsMarketingHandler/product-data
        ?cusip={ISIN}&country=gb&role=adv&language=en&userLoggedIn=false

  È il JSON che alimenta la pagina di prodotto del sito J.P. Morgan. Per un
  ETF J.P. Morgan risponde 200 con "fundData"; per un ISIN di altri emittenti
  risponde 500 (verificato su IE00B4L5Y983): è la risposta "non è nostro".
  Contiene, con le loro date:

    * dailyHoldingsAll: TUTTE le posizioni del fondo (255 su IE00BF4G7076,
      540 su IE00BJRCLL96), con nome, ISIN, ticker, paese, valuta, peso in
      percentuale (marketValuePercent), data (effectiveDate); per le
      obbligazioni scadenza (finalLegalMaturityDate), cedola (couponRate) e
      rating S&P/Moody's/Fitch. Il SETTORE non c'è (sector = null): viene
      completato per ISIN dai file degli altri emittenti, dichiarandolo;
    * shareClass.nav: NAV con data e valuta; shareClass.fees: TER e OCF;
    * investmentObjective, assetClass, benchmarkNames, domicile, aum.

  robots.txt di am.jpmorgan.com: il percorso /FundsMarketingHandler/ non è
  escluso.

  Gli ETF J.P. Morgan sono in parte attivi ("Research Enhanced Index Equity
  Active"): il file è comunque il portafoglio reale del fondo (replica
  fisica), quindi il look-through è valido.
"""
from __future__ import annotations

import html as _html
import json
import logging
import re
from datetime import datetime

from app.analytics.normalization import normalize_country
from app.i18n import N_
from app.models.core import (
    AssetType, BasketKind, DataOrigin, ETFMetadata, FetchStatus, Holding, HoldingsSnapshot,
    ReplicationMethod, SourceType,
)
from app.networking.http import HttpError
from app.providers.base import (
    ETFProvider, NotSupported, ProviderError, SourceCandidate, imposta_dati_obbligazione,
)
from app.utils.parsing import classify_asset_type, is_valid_isin, parse_date, parse_number

log = logging.getLogger(__name__)

PRODUCT_DATA_URL = ("https://am.jpmorgan.com/FundsMarketingHandler/product-data"
                    "?cusip={isin}&country=gb&role=adv&language=en&userLoggedIn=false")
PRODUCT_PAGE_URL = ("https://am.jpmorgan.com/gb/en/asset-management/adv/products/{slug}-{isin}")

#: Sonda "questo ISIN e' J.P. Morgan?": attesa massima fra due blocchi della
#: risposta. MISURATO il 29/10/2026: su un ISIN di WisdomTree il sito non ha
#: risposto per 45 secondi (invece del solito 500 immediato); con la sonda breve
#: un portafoglio con ETF di altri emittenti non aspetta piu' del necessario.
#: Non e' un limite alla durata totale: un ETF J.P. Morgan grande che arriva a
#: blocchi continua a scaricarsi.
TIMEOUT_SONDA = 15.0
#: Una risposta certa "non e' un ETF J.P. Morgan" (400/404/500 o fondo non ETF)
#: si ricorda per GIORNI_NON_JPM giorni in un file accanto al database, cosi'
#: gli ISIN degli altri emittenti non interrogano il sito a ogni aggiornamento.
#: Un timeout NON e' una risposta: la prima volta si salta l'ISIN solo fino alla
#: chiusura del programma; se il sito non risponde di nuovo in un'altra sessione
#: (MISURATO il 29/10/2026: IE00BZ56SW52, WisdomTree, senza risposta due volte)
#: l'ISIN si salta per ORE_TIMEOUT_RIPETUTO ore, poi si riprova.
GIORNI_NON_JPM = 30
ORE_SALTO_DOPO_TIMEOUT = 6.0
ORE_TIMEOUT_RIPETUTO = 24.0

_TIPI = {
    "common stock": AssetType.EQUITY, "preferred stock": AssetType.EQUITY,
    "depositary receipt": AssetType.EQUITY, "adr": AssetType.EQUITY, "gdr": AssetType.EQUITY,
    "reit": AssetType.EQUITY, "real estate investment trust": AssetType.EQUITY,
    "cash": AssetType.CASH, "currency": AssetType.CASH, "fx": AssetType.DERIVATIVE,
    "forward": AssetType.DERIVATIVE, "future": AssetType.FUTURE, "futures": AssetType.FUTURE,
    "swap": AssetType.SWAP, "option": AssetType.DERIVATIVE, "fund": AssetType.FUND,
    "mutual fund": AssetType.FUND, "etf": AssetType.FUND,
}


#: Nome dei titoli obbligazionari J.P. Morgan: "ARAB REPUBLIC  5.875% 02/16/31"
#: (cedola, poi scadenza mese/giorno/anno all'americana). MISURATO il 28/10/2026
#: su IE00BDFC6G93 (295 obbligazioni): la scadenza come campo separato e' vuota.
_NOME_OBBLIGAZIONE = re.compile(r"(?P<cedola>\d{1,2}(?:\.\d{1,4})?)%\s+(?P<m>\d{2})/(?P<g>\d{2})/"
                                r"(?P<a>\d{2,4})\b")


def scadenza_cedola_dal_nome(nome: str | None):
    from datetime import date
    m = _NOME_OBBLIGAZIONE.search(nome or "")
    if not m:
        return None, None
    anno = int(m.group("a"))
    anno = anno + 2000 if anno < 100 else anno
    try:
        return date(anno, int(m.group("m")), int(m.group("g"))), float(m.group("cedola"))
    except ValueError:
        return None, None


def _categoria(security_type: str | None, paese_raw: str | None) -> str | None:
    """'Govt - Global Bond' -> titoli di Stato; 'Corp - Euro-Dollar' -> societaria."""
    from app.analytics.normalization import normalize_bond_sector
    t = str(security_type or "").strip().lower()
    if t.startswith("govt") or "sovereign" in t or "treasury" in t:
        return normalize_bond_sector(None, tipo="GOVERNMENT", paese_raw=paese_raw)
    if t.startswith("agency") or t.startswith("muni"):
        return "government_related"
    if t.startswith("corp"):
        return normalize_bond_sector(None, tipo="CORPORATE", paese_raw=paese_raw)
    return None


def _tipo(security_type: str | None, nome: str, ha_scadenza: bool) -> AssetType:
    t = str(security_type or "").strip().lower()
    if t in _TIPI:
        return _TIPI[t]
    if "real estate investment trust" in t or t.startswith("fund - reit"):
        return AssetType.EQUITY
    if t in ("right", "rights", "warrant", "warrants"):
        return AssetType.DERIVATIVE
    if t.startswith(("govt", "corp", "agency", "muni")):
        return AssetType.BOND
    if any(k in t for k in ("bond", "note", "bill", "debenture", "commercial paper",
                             "certificate of deposit", "treasury", "govt", "corporate")):
        return AssetType.BOND
    if "stock" in t or "equity" in t or "share" in t:
        return AssetType.EQUITY
    if "cash" in t:
        return AssetType.CASH
    if ha_scadenza:
        return AssetType.BOND
    return classify_asset_type(security_type, name=nome)


def _testo(frammento) -> str | None:
    if not frammento:
        return None
    t = re.sub(r"<li[^>]*>", " - ", str(frammento))
    t = re.sub(r"<[^>]+>", " ", t)
    t = _html.unescape(t)
    t = re.sub(r"\s+", " ", t).strip(" -")
    return t or None


class JPMorganProvider(ETFProvider):
    key = "jpmorgan"
    display_name = "J.P. Morgan Asset Management"
    verified = True
    verification_note = N_("JSON product-data della pagina di prodotto: posizioni complete "
                           "giornaliere (dailyHoldingsAll), NAV, TER, obiettivo. Verificato il "
                           "28/10/2026 su IE00BF4G7076 e IE00BJRCLL96.")

    def __init__(self, http, store=None):
        super().__init__(http, store)
        self._dati: dict[str, tuple[float, dict]] = {}
        self._timeout_sonda: dict[str, float] = {}          # isin -> monotonic

    # ------------------------------------------- "non e' J.P. Morgan"
    def _file_esclusi(self):
        from pathlib import Path
        base = getattr(self.store, "path", None)
        if base is None:
            return None
        return Path(base).parent / "jpmorgan_non_etf.json"

    def _esclusi(self) -> dict[str, dict]:
        """isin -> {"esito": "non_jpm" | "timeout", "quando": iso, "volte": n}."""
        f = self._file_esclusi()
        if f is None or not f.exists():
            return {}
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(d, dict):
            return {}
        out = {}
        for k, v in d.items():
            if isinstance(v, str):                      # formato semplice: risposta certa
                v = {"esito": "non_jpm", "quando": v, "volte": 1}
            if isinstance(v, dict) and isinstance(v.get("quando"), str):
                out[k] = v
        return out

    @staticmethod
    def _ore_da(voce: dict) -> float | None:
        try:
            return (datetime.now() - datetime.fromisoformat(voce["quando"])).total_seconds() / 3600
        except (KeyError, TypeError, ValueError):
            return None

    def _escluso(self, isin: str) -> bool:
        voce = self._esclusi().get(isin)
        if not voce:
            return False
        ore = self._ore_da(voce)
        if ore is None:
            return False
        if voce.get("esito") == "timeout":
            return int(voce.get("volte") or 0) >= 2 and ore < ORE_TIMEOUT_RIPETUTO
        return ore < GIORNI_NON_JPM * 24

    def _scrivi_esclusi(self, d: dict) -> None:
        f = self._file_esclusi()
        if f is None:
            return
        validi = {}
        for k, v in d.items():
            ore = self._ore_da(v)
            limite = ORE_TIMEOUT_RIPETUTO * 3 if v.get("esito") == "timeout" else GIORNI_NON_JPM * 24
            if ore is not None and ore < limite:
                validi[k] = v
        try:
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(validi, indent=0, sort_keys=True), encoding="utf-8")
            tmp.replace(f)
        except OSError as exc:
            log.debug("Elenco ISIN non J.P. Morgan non salvato: %s", exc)

    def _ricorda_escluso(self, isin: str) -> None:
        d = self._esclusi()
        d[isin] = {"esito": "non_jpm", "quando": datetime.now().isoformat(timespec="seconds"),
                   "volte": 1}
        self._scrivi_esclusi(d)

    def _ricorda_timeout(self, isin: str) -> None:
        d = self._esclusi()
        prima = d.get(isin) or {}
        volte = int(prima.get("volte") or 0) + 1 if prima.get("esito") == "timeout" else 1
        d[isin] = {"esito": "timeout", "quando": datetime.now().isoformat(timespec="seconds"),
                   "volte": volte}
        self._scrivi_esclusi(d)

    # ------------------------------------------------------------ dati
    def dati_prodotto(self, isin: str, *, sonda: bool = False) -> dict | None:
        """fundData del JSON product-data (memoria di 30 minuti). None se non è J.P. Morgan."""
        import time as _time
        isin = isin.strip().upper()
        voce = self._dati.get(isin)
        if voce is not None and _time.monotonic() - voce[0] < 1800:
            return voce[1]
        if sonda:
            if self._escluso(isin):
                return None
            t = self._timeout_sonda.get(isin)
            if t is not None and _time.monotonic() - t < ORE_SALTO_DOPO_TIMEOUT * 3600:
                return None
        try:
            resp = self.http.get(PRODUCT_DATA_URL.format(isin=isin), expect="json",
                                 retries=0 if sonda else None,
                                 timeout=TIMEOUT_SONDA if sonda else None)
        except HttpError as exc:
            if exc.status in (400, 404, 500):
                if sonda:
                    self._ricorda_escluso(isin)
                return None                     # ISIN di un altro emittente
            if sonda and exc.status is None:
                # nessuna risposta: non si sa. In questa sessione non si riprova; nel
                # file si conta, e dalla seconda volta si salta per un giorno
                self._timeout_sonda[isin] = _time.monotonic()
                self._ricorda_timeout(isin)
            raise
        try:
            data = json.loads(resp.text)
        except ValueError as exc:
            raise ProviderError(N_("Risposta J.P. Morgan non JSON: {errore}").format(
                errore=exc)) from exc
        fd = data.get("fundData") if isinstance(data, dict) else None
        if not isinstance(fd, dict) or not fd.get("name"):
            return None
        sc = fd.get("shareClass") or {}
        if str(sc.get("cusip") or "").upper() not in ("", isin) and isin not in json.dumps(
                fd.get("shareclassOptionList") or [])[:200000]:
            # la risposta riguarda un'altra classe: non e' quella chiesta
            return None
        self._dati[isin] = (_time.monotonic(), fd)
        if sonda and isin in self._esclusi():
            d = self._esclusi()
            d.pop(isin, None)                   # ha risposto: un timeout passato non conta piu'
            self._scrivi_esclusi(d)
        return fd

    # --------------------------------------------------------- resolve
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        isin = isin.strip().upper()
        if not is_valid_isin(isin) or isin[:2] not in ("IE", "LU"):
            return None
        fd = self.dati_prodotto(isin, sonda=True)
        if fd is None:
            return None
        sc = fd.get("shareClass") or {}
        if str(sc.get("categoryCode") or "").upper() != "ETF" and \
                "ETF" not in str(fd.get("name") or "").upper():
            self._ricorda_escluso(isin)
            return None                         # fondo comune, non ETF
        fees = sc.get("fees") or {}
        return ETFMetadata(
            isin=isin, name=sc.get("name") or fd.get("name"), provider=self.display_name,
            provider_key=isin, ticker=sc.get("ticker") or sc.get("headerTicker"),
            share_class=sc.get("displayName"), currency=sc.get("currencyCode"),
            domicile=fd.get("domicile"), asset_class=fd.get("assetClass"),
            replication=ReplicationMethod.UNKNOWN,
            product_page_url=None, holdings_source_url=PRODUCT_DATA_URL.format(isin=isin),
            ter=parse_number(fees.get("totalExpenseRatio") or fees.get("ongoingCharge")),
            aggiornato_il=datetime.now())

    # ------------------------------------------------------- holdings
    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        if not meta.isin:
            raise NotSupported(N_("ISIN mancante."))
        return [SourceCandidate(PRODUCT_DATA_URL.format(isin=meta.isin), SourceType.OFFICIAL_JSON,
                                N_("JSON ufficiale product-data (dailyHoldingsAll)"), "primary")]

    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        self._dati.pop(meta.isin.upper(), None)          # sempre la versione corrente
        fd = self.dati_prodotto(meta.isin)
        if fd is None:
            raise ProviderError(N_("J.P. Morgan non pubblica dati per questo ISIN."))
        raw_path = None
        if self.store is not None:
            raw_path = self.store.save_raw(meta.isin, self.key, None,
                                           json.dumps(fd).encode("utf-8"), "json")
        snap = self.parse(meta, fd)
        snap.raw_path = raw_path
        snap.source_url = cand.url
        snap.source_type = cand.source_type
        snap.method = cand.method
        snap.download_timestamp = datetime.now()
        return snap

    def parse(self, meta: ETFMetadata, fd: dict) -> HoldingsSnapshot:
        tutte = fd.get("dailyHoldingsAll") or {}
        righe = tutte.get("data") or []
        data = parse_date(tutte.get("effectiveDate"))
        if not righe:
            raise ProviderError(N_("J.P. Morgan: elenco completo delle posizioni vuoto."))
        holdings: list[Holding] = []
        for r in righe:
            if not isinstance(r, dict):
                continue
            nome = str(r.get("securityDescription") or "").strip()
            peso = parse_number(r.get("marketValuePercent"))
            if not nome or peso is None:
                continue
            isin = str(r.get("securityIsin") or "").strip().upper() or None
            if isin and not is_valid_isin(isin):
                isin = None
            scadenza = parse_date(r.get("finalLegalMaturityDate") or r.get("wamMaturityDate"))
            tipo = _tipo(r.get("securityType") or r.get("assetType"), nome, scadenza is not None)
            cedola = parse_number(r.get("couponRate"))
            origine_scadenza = DataOrigin.PROVIDER
            if tipo == AssetType.BOND and (scadenza is None or cedola is None):
                sc_nome, cd_nome = scadenza_cedola_dal_nome(nome)
                if scadenza is None and sc_nome is not None:
                    scadenza, origine_scadenza = sc_nome, DataOrigin.NORMALIZED
                if cedola is None:
                    cedola = cd_nome
            paese_raw = r.get("country")
            paese = normalize_country(paese_raw)
            h = Holding(
                etf_isin=meta.isin, name=nome, weight=float(peso), security_isin=isin,
                ticker=(str(r.get("securityTicker")).strip() if r.get("securityTicker") else None),
                sedol=(str(r.get("securitySedol")).strip() if r.get("securitySedol") else None),
                cusip=(str(r.get("securityCusip")).strip() if r.get("securityCusip") else None),
                country_raw=str(paese_raw) if paese_raw else None, country_normalized=paese,
                country_origin=(DataOrigin.NORMALIZED if paese else
                                DataOrigin.PROVIDER if paese_raw else DataOrigin.MISSING),
                sector_raw=(str(r.get("sector")) if r.get("sector") else None),
                asset_type=tipo, currency=r.get("currencyCode"),
                market_value=parse_number(r.get("marketValue")),
                shares=parse_number(r.get("shares")),
            )
            if r.get("sector"):
                from app.analytics.normalization import normalize_sector
                h.sector_normalized = normalize_sector(r.get("sector"))
                h.sector_origin = DataOrigin.NORMALIZED if h.sector_normalized else DataOrigin.PROVIDER
            if tipo == AssetType.BOND:
                rating = r.get("snpRating") or r.get("moodysRating") or r.get("fitchRating")
                imposta_dati_obbligazione(h, scadenza=scadenza, cedola=cedola, rating=rating,
                                          categoria=_categoria(r.get("securityType"), paese_raw),
                                          origine_scadenza=origine_scadenza)
            holdings.append(h)
        if not holdings:
            raise ProviderError(N_("J.P. Morgan: nessuna posizione leggibile."))
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=data,
                                provider=self.display_name, status=FetchStatus.OK)
        # Il JSON e' il portafoglio del fondo (posizioni reali con valore di
        # mercato): replica fisica, anche se J.P. Morgan non la dichiara qui.
        snap.basket_kind = BasketKind.PORTFOLIO
        snap.replication = ReplicationMethod.UNKNOWN
        if data is None:
            snap.warnings.append(N_("J.P. Morgan non indica la data delle posizioni."))
        return snap

    # --------------------------------------------------------- profilo
    def profilo(self, meta: ETFMetadata):
        from app.emittente.profilo import ProfiloETF
        fd = self.dati_prodotto(meta.isin)
        if fd is None:
            return None
        sc = fd.get("shareClass") or {}
        url = PRODUCT_DATA_URL.format(isin=meta.isin)
        p = ProfiloETF(isin=meta.isin, emittente=self.display_name, fonte_url=url, fonti=[url])
        p.nome = sc.get("name") or fd.get("name")
        p.obiettivo = _testo(fd.get("investmentObjective") or fd.get("objective"))
        p.lingua_obiettivo = "en" if p.obiettivo else None
        approccio = _testo(fd.get("investmentApproach"))
        if approccio:
            p.punti_chiave = [x.strip() for x in approccio.split(" - ") if x.strip()]
        nomi_indice = fd.get("benchmarkNames") or []
        p.indice = nomi_indice[0] if nomi_indice else None
        p.classe = fd.get("assetClass")
        p.domicilio = fd.get("domicile")
        p.valuta = sc.get("currencyCode")
        p.proventi = {"ACC": N_("accumulazione"), "DIST": N_("distribuzione"),
                      "INC": N_("distribuzione")}.get(str(sc.get("distributingCode") or "").upper())
        fees = sc.get("fees") or {}
        p.ter = parse_number(fees.get("totalExpenseRatio"))
        if p.ter is None:
            p.ter = parse_number(fees.get("ongoingCharge"))
        aum = fd.get("aum") or {}
        if parse_number(aum.get("value")) is not None:
            p.patrimonio = parse_number(aum.get("value")) / 1e6
            p.valuta_patrimonio = aum.get("currencyCode") or fd.get("currencyCode")
            p.data_patrimonio = parse_date(aum.get("date"))
        p.data_lancio = parse_date(sc.get("shareClassInceptionDate") or fd.get("fundInceptionDate"))
        n = parse_number(fd.get("numberOfHoldings"))
        p.n_posizioni = int(n) if n is not None else None
        nav = sc.get("nav") or {}
        if parse_number(nav.get("price")):
            p.nav = parse_number(nav.get("price"))
            p.valuta_nav = nav.get("currencyCode") or sc.get("currencyCode")
            p.data_nav = parse_date(nav.get("date") or nav.get("navEffectiveDate"))
            p.fonte_nav = url
        return None if p.vuoto else p
