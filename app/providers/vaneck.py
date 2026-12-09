"""VanEck (UCITS).

FONTI VERIFICATE SU DATI LIVE IL 2026-11-27 (tutte su www.vaneck.com).

1. Catalogo ISIN -> sigla del fondo, POST, form-urlencoded, risposta JSON:
     https://www.vaneck.com/Main/FundListingUcits/GetFundData/
     campo "filterJson" = {"InvType":"all","AssetClass":[],"Funds":[],
       "ShareClass":[],"TableType":"search","CurrentPageId":"166588",
       "CountryIso":"ch","LanguageIso":"en","InvestorType":""}
   -> Result.FundSet[]: FundID (es. "UCTSMH", "TDIV", "VBTCETN"), ISIN,
      FundName, TickerGroup (ETF / ETN / MF), IncomeTreatment.
      58 prodotti (35 ETF, 15 ETN, 8 fondi comuni). È la stessa chiamata che
      fa la pagina /ch/en/fundlisting/overview/etfs/ (fund explorer).
   CurrentPageId è obbligatorio (senza: HTTP 500) ed è l'id della pagina
   elenco (uguale per ch, nl, it). Con CountryIso "ch" l'elenco arriva senza
   dichiarare il tipo di investitore; con "it"/"nl" arriva un solo prodotto.
   Controllo cookie del sito: la prima POST senza cookie riceve
   302 -> ?cken=true (il server imposta EPiStateMarker=true) e, seguita come
   GET, 405. Basta ripetere la POST: la sessione ha ormai il cookie dato dal
   server. Non è una protezione anti-bot (nessun JavaScript, nessun token).

2. Holdings complete (PRIMARY), GET, JSON:
     https://www.vaneck.com/Main/HoldingsBlock/GetContent/
         ?blockid=194732&pageid=233164&ticker={FundID}
   -> data.Ticker, data.AsOfDate (MM/DD/YYYY), data.Holdings[]: HoldingName,
      Label, Weight, ISIN, CUSIP, Country, Sector, AssetClass, CurrencyCode,
      Shares, MV, MaturityDate. Contiene il SETTORE (il PCF no).
   blockid/pageid sono quelli della pagina prodotto Semiconductor: il blocco
   è condiviso e risponde per qualunque sigla (provati TDIV, UCTEMLC, UCTGFA,
   VBTCETN). ATTENZIONE: la sigla deve essere il FundID del catalogo così
   com'è: "SMH"/"EMLC" senza "UCT" sono gli ETF AMERICANI omonimi.
   La risposta non contiene l'ISIN del fondo: l'appartenenza è garantita dal
   catalogo (ISIN -> FundID, dato dell'emittente) e dal controllo che
   data.Ticker sia il FundID richiesto.

3. Dati anagrafici (replica, domicilio, TER), GET, JSON:
     https://www.vaneck.com/Main/FundDetailsBlock/GetContent/
         ?blockid=397131&pageid=233164&ticker={FundID}
   -> data.Values[]: "Product Structure" = "Physical (Full Replication)",
      "Domicile", "Total Expense Ratio", "Base Currency".

4. PCF CSV (solo per l'hint manuale; verificato 2026-09-12 e 2026-11-27):
     GET https://www.vaneck.com/{country}/{lang}/{asset}-etf/{ticker}-pcf-xls/
   Contiene l'ISIN del fondo sulla riga 1, l'ISIN dei titoli e il paese, non
   il settore. Dal novembre 2026 il sito lo consegna solo dopo la scelta
   "tipo di investitore": senza, reindirizza alla home (per questo l'hint
   "smh" non funzionava più). La scelta si dichiara con il parametro che il
   sito stesso indica (AcceptUrl di /common/header/processrequest):
     GET /{country}/{lang}/?disclaimer=true&audience=retail&al={lang}
   cioè "investitore privato" + accettazione dei termini d'uso. Inoltre il
   27/11/2026 il PCF di SMH era fermo al 12/10/2026: per questo non è più
   la fonte primaria.

robots.txt (letto il 2026-11-27): "User-agent: *" con "Crawl-delay: 25";
nessun Disallow riguarda /Main/, /common/ o i percorsi *-pcf-xls.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
from datetime import date, datetime

from app.analytics.normalization import normalize_country, normalize_sector
from app.data_quality.validation import classify_basket
from app.i18n import N_
from app.models.core import (
    DataOrigin, ETFMetadata, Holding, HoldingsSnapshot, ReplicationMethod, SourceType,
)
from app.networking.http import HttpError
from app.providers.base import ETFProvider, NotSupported, ProviderError, SourceCandidate
from app.utils.parsing import (
    WeightUnit, apply_weight_unit, classify_asset_type, is_valid_isin, parse_date,
    parse_number,
)

log = logging.getLogger(__name__)

HOST = "www.vaneck.com"
#: robots.txt di www.vaneck.com chiede ai crawler "Crawl-delay: 25". Questo
#: programma non e' un crawler (2-3 richieste per ETF, su richiesta
#: dell'utente), ma le richieste a VanEck vengono comunque distanziate piu'
#: del minimo generale.
HOST_MIN_INTERVAL = 3.0

CATALOG_URL = "https://www.vaneck.com/Main/FundListingUcits/GetFundData/"
#: id della pagina elenco (/xx/en/fundlisting/overview/etfs/): obbligatorio
CATALOG_PAGE_ID = "166588"
#: Corretto il 27/11/2026 (verifica finale): SENZA la scelta "tipo di
#: investitore" il catalogo restituisce UN solo prodotto (un ETF peruviano),
#: con qualunque paese. Dopo la scelta "investitore privato, Italia" (la stessa
#: del riquadro che il sito mostra a ogni visitatore) ne restituisce 64:
#: 41 ETF, 15 ETN, 8 fondi comuni. Con "ch" erano 58.
CATALOG_COUNTRY, CATALOG_LANG = "it", "it"
#: sotto questa soglia il catalogo e' quello "senza scelta": va dichiarata
CATALOG_MIN_ROWS = 5
#: blocchi (condivisi fra tutti i fondi) della pagina prodotto UCITS
HOLDINGS_URL = ("https://www.vaneck.com/Main/HoldingsBlock/GetContent/"
                "?blockid=194732&pageid=233164&ticker={fund_id}")
DETAILS_URL = ("https://www.vaneck.com/Main/FundDetailsBlock/GetContent/"
               "?blockid=397131&pageid=233164&ticker={fund_id}")
INDEX_MAX_AGE_HOURS = 24.0
#: prefisso della chiave dei fondi risolti dal catalogo: "fund:UCTSMH"
FUND_PREFIX = "fund:"

PCF_URL = "https://www.vaneck.com/{country}/{lang}/{asset}-etf/{ticker}-pcf-xls/"
#: Scelta "tipo di investitore" che il sito chiede prima di consegnare il PCF:
#: e' l'AcceptUrl che il sito stesso propone per "Individual Investor".
#: Equivale a dichiararsi investitore privato e accettare i termini d'uso.
DECLARE_URL = "https://www.vaneck.com/{country}/{lang}/?disclaimer=true&audience=retail&al={lang}"
DEFAULT_COUNTRY, DEFAULT_LANG = "it", "en"
ASSET_SEGMENTS = ["equity", "fixed-income", "commodity", "digital-assets"]

_FILENAME_DATE = re.compile(r"\.(\d{8})\.", re.I)
_ISIN_RE = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b")


def _parse_hint(hint: str) -> tuple[str, str]:
    """'smh' -> ('equity','smh'); 'fixed-income:emlc' -> ('fixed-income','emlc')."""
    h = hint.strip().lower()
    if ":" in h:
        asset, ticker = h.split(":", 1)
        return asset.strip() or "equity", ticker.strip()
    return "equity", h


#: Unita' dei pesi del PCF: NON dichiarabile. Il PCF e' stato letto su un solo
#: fondo (SMH, due date) e la scala della colonna "WEIGHT" non e' confermata su
#: almeno tre file. Si usa l'euristica, ma la deduzione viene scritta fra gli
#: avvisi invece di restare implicita (requisito #40: mai far finta di sapere).
WEIGHT_UNIT = WeightUnit.UNKNOWN

#: Unita' dei pesi del JSON holdings (fonte primaria): DICHIARATA.
#: Verificata il 27/11/2026 su 4 fondi UCITS: TDIV (101 righe, somma 99,99;
#: prima riga 4,93), UCTEMLC (454 righe, 100,09), UCTGFA (251 righe, 99,94),
#: VBTCETN (1 riga, 100,00). Il campo "Weight" e' in percentuale.
HOLDINGS_WEIGHT_UNIT = WeightUnit.PERCENT

_ASSET_CLASS_ALIASES = {"stock": "Equity", "cash bal": "Cash"}
_COUNTRY_ALIASES = {"taiwan region": "Taiwan"}


def _parse_us_date(value) -> date | None:
    """Le date del sito sono all'americana: '11/26/2026', '11/24/26', '24 Nov 2026'."""
    s = str(value or "").strip()
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _replication_from(text: str | None) -> ReplicationMethod:
    t = (text or "").lower()
    if "synthetic" in t or "swap" in t:
        return ReplicationMethod.SYNTHETIC
    if "physical" in t:
        return ReplicationMethod.PHYSICAL
    return ReplicationMethod.UNKNOWN


class VanEckProvider(ETFProvider):
    key = "vaneck"
    display_name = "VanEck"
    verified = True
    has_catalog = True
    verification_note = N_(
        "Catalogo ISIN->fondo (fund explorer JSON), holdings JSON con ISIN dei "
        "titoli, paese e settore, e scheda fondo (replica) verificati su dati "
        "live il 27/11/2026. Il PCF CSV resta solo per l'hint manuale."
    )

    def __init__(self, http, store=None):
        super().__init__(http, store)
        limiter = getattr(self.http, "limiter", None)
        if limiter is not None and hasattr(limiter, "set_host_interval"):
            limiter.set_host_interval(HOST, HOST_MIN_INTERVAL)
        #: catalogo in memoria quando non c'e' un archivio (test, usi isolati)
        self._mem_index: dict[str, dict] = {}
        self._declared = False
        self._catalog_declared = False

    # ------------------------------------------------------------- catalogo
    def _post_catalog(self) -> str:
        body = {"filterJson": json.dumps({
            "InvType": "all", "AssetClass": [], "Funds": [], "ShareClass": [],
            "TableType": "search", "CurrentPageId": CATALOG_PAGE_ID,
            "CountryIso": CATALOG_COUNTRY, "LanguageIso": CATALOG_LANG,
            "InvestorType": ""})}
        try:
            return self.http.post(CATALOG_URL, data=body, expect="json").text
        except HttpError as exc:
            # Controllo cookie del sito: la prima POST viene reindirizzata a
            # ?cken=true (il server imposta il suo cookie) e, seguita come GET,
            # da' 405. La sessione ora ha il cookie: si ripete una volta sola.
            if exc.status != 405:
                raise
        return self.http.post(CATALOG_URL, data=body, expect="json").text

    def _catalog_rows(self) -> list[dict]:
        """Catalogo; se arriva quello "senza scelta" (un solo prodotto), si
        dichiara una volta "investitore privato" con l'indirizzo che il sito
        stesso propone nel suo riquadro, e si richiede di nuovo."""
        rows = self.parse_catalog(self._post_catalog())
        if len(rows) < CATALOG_MIN_ROWS and not self._catalog_declared:
            self._catalog_declared = True
            self.http.get(DECLARE_URL.format(country=CATALOG_COUNTRY, lang=CATALOG_LANG))
            rows = self.parse_catalog(self._post_catalog())
        if len(rows) < CATALOG_MIN_ROWS:
            raise ProviderError(
                N_("Catalogo VanEck incompleto ({n} prodotti): il sito non ha "
                   "accettato la scelta del tipo di investitore.").format(n=len(rows)))
        return rows

    @staticmethod
    def parse_catalog(text: str) -> list[dict]:
        """Righe di catalogo dal JSON del fund explorer."""
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ProviderError(N_("Catalogo VanEck non JSON: {errore}").format(
                errore=exc)) from exc
        funds = ((data.get("Result") or {}).get("FundSet")) or []
        rows: list[dict] = []
        for f in funds:
            isin = str(f.get("ISIN") or "").strip().upper()
            fund_id = str(f.get("FundID") or "").strip().upper()
            if not fund_id or not is_valid_isin(isin):
                continue
            rows.append({
                "isin": isin,
                "provider_key": FUND_PREFIX + fund_id,
                "name": (f.get("FundName") or "").strip() or None,
                "ticker": fund_id[3:] if fund_id.startswith("UCT") else fund_id,
                "payload": {"fund_id": fund_id,
                            "group": (f.get("TickerGroup") or "").strip().upper(),
                            "income": f.get("IncomeTreatment")},
            })
        return rows

    def _ensure_index(self, force: bool = False) -> None:
        if self.store is not None:
            age = self.store.index_built_age_hours(self.key)
            if not force and age is not None and age < INDEX_MAX_AGE_HOURS:
                return
        elif self._mem_index and not force:
            return
        rows = self._catalog_rows()
        if self.store is None:
            self._mem_index = {r["isin"]: r for r in rows}
            return
        for r in rows:      # non perdere la scheda fondo gia' letta
            old = self.store.lookup_provider_index(r["isin"], self.key)
            det = ((old or {}).get("payload") or {}).get("details")
            if det and (old or {}).get("provider_key") == r["provider_key"]:
                r["payload"]["details"] = det
        self.store.save_provider_index(self.key, rows)
        self.store.mark_index_built(self.key)
        log.info("Catalogo VanEck aggiornato: %d prodotti", len(rows))

    def _lookup(self, isin: str) -> dict | None:
        if self.store is not None:
            return self.store.lookup_provider_index(isin, self.key)
        return self._mem_index.get(isin)

    # --------------------------------------------------------- scheda fondo
    @staticmethod
    def parse_details(text: str, fund_id: str | None = None) -> dict:
        """Replica, domicilio, TER e valuta dalla scheda fondo (JSON)."""
        try:
            data = (json.loads(text) or {}).get("data") or {}
        except ValueError as exc:
            raise ProviderError(N_("Scheda fondo VanEck non JSON: {errore}").format(
                errore=exc)) from exc
        got = str(data.get("Ticker") or "").strip().upper()
        if fund_id and got and got != fund_id.upper():
            raise ProviderError(N_("Scheda fondo VanEck di {trovato}, non di {atteso}.").format(
                trovato=got, atteso=fund_id))
        vals = {}
        for v in data.get("Values") or []:
            title = re.sub(r"<[^>]+>.*?</[^>]+>|<[^>]+>", "", str(v.get("Title") or ""))
            vals[title.strip().lower()] = str(v.get("Value") or "").strip()
        out = {}
        if vals.get("product structure"):
            out["structure"] = vals["product structure"]
        if vals.get("domicile"):
            out["domicile"] = vals["domicile"]
        if vals.get("base currency"):
            out["currency"] = vals["base currency"]
        ter = parse_number((vals.get("total expense ratio") or "").replace("%", ""))
        if ter is not None:
            out["ter"] = ter
        return out

    def _details(self, isin: str, rec: dict) -> dict:
        """Scheda fondo: letta una volta e conservata nel catalogo locale."""
        pl = rec.get("payload") or {}
        if isinstance(pl.get("details"), dict):
            return pl["details"]
        fund_id = pl.get("fund_id")
        if not fund_id or pl.get("group") != "ETF":
            return {}
        try:
            resp = self.http.get(DETAILS_URL.format(fund_id=fund_id), expect="json")
            det = self.parse_details(resp.text, fund_id)
        except (HttpError, ProviderError) as exc:
            log.warning("VanEck: scheda fondo %s non letta: %s", fund_id, exc)
            return {}
        pl = dict(pl, details=det)
        row = {"isin": isin, "provider_key": rec.get("provider_key"),
               "name": rec.get("name"), "ticker": rec.get("ticker"), "payload": pl}
        if self.store is not None:
            self.store.save_provider_index(self.key, [row])
        else:
            self._mem_index[isin] = row
        return det

    # ------------------------------------------------------------ resolve
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        isin = isin.strip().upper()
        rec = self._lookup(isin)
        if rec is None or not (rec.get("payload") or {}).get("fund_id"):
            try:
                self._ensure_index()
            except Exception as exc:
                log.warning("Catalogo VanEck non aggiornato: %s", exc)
            rec = self._lookup(isin) or rec
        pl = (rec or {}).get("payload") or {}
        if rec is not None and pl.get("fund_id"):
            fund_id = pl["fund_id"]
            det = self._details(isin, rec)
            return ETFMetadata(
                isin=isin, name=rec.get("name"), provider=self.display_name,
                provider_key=FUND_PREFIX + fund_id, ticker=rec.get("ticker"),
                domicile=det.get("domicile"), currency=det.get("currency"),
                ter=det.get("ter"),
                asset_class={"ETN": "ETN", "MF": "Mutual fund"}.get(pl.get("group")),
                holdings_source_url=HOLDINGS_URL.format(fund_id=fund_id),
                replication=_replication_from(det.get("structure")))
        # Non e' nel catalogo: resta la scorciatoia manuale (ticker del PCF),
        # sempre confermata dall'ISIN scritto dentro il file.
        if rec is not None and rec.get("provider_key"):
            hint = hint or rec["provider_key"]
        if not hint or hint.strip().lower().startswith(FUND_PREFIX):
            return None
        return self._resolve_by_pcf(isin, hint)

    def _get_pcf(self, url: str):
        """GET del PCF; se il sito risponde con la pagina di scelta del tipo di
        investitore, la scelta "investitore privato" viene dichiarata una volta
        con l'indirizzo che il sito stesso propone, poi si riprova."""
        try:
            return self.http.get(url, expect="csv")
        except HttpError as exc:
            if exc.status is not None or getattr(exc, "transport", False) or self._declared:
                raise
        self._declared = True
        self.http.get(DECLARE_URL.format(country=DEFAULT_COUNTRY, lang=DEFAULT_LANG))
        return self.http.get(url, expect="csv")

    def _resolve_by_pcf(self, isin: str, hint: str) -> ETFMetadata | None:
        asset, ticker = _parse_hint(hint)
        if not re.fullmatch(r"[a-z0-9]{1,12}", ticker):
            return None
        segments = [asset] + [a for a in ASSET_SEGMENTS if a != asset]
        for seg in segments:
            url = PCF_URL.format(country=DEFAULT_COUNTRY, lang=DEFAULT_LANG,
                                 asset=seg, ticker=ticker)
            try:
                resp = self._get_pcf(url)
            except Exception:
                continue
            head = resp.text[:400]
            if "TRADE_DATE" not in head.upper():
                continue
            found = _ISIN_RE.search(head)
            file_isin = found.group(0) if found else None
            if file_isin != isin:
                log.warning("VanEck: il PCF %s appartiene a %s, non a %s",
                            ticker, file_isin, isin)
                return None
            name = None
            parts = next(csv.reader([head.splitlines()[0]]), [])
            if len(parts) > 4:
                name = (parts[4] or "").strip() or None
            if self.store is not None:
                self.store.save_provider_index(
                    self.key, [{"isin": isin, "provider_key": f"{seg}:{ticker}",
                                "name": name, "ticker": ticker.upper(), "payload": {}}])
            return ETFMetadata(isin=isin, name=name, provider=self.display_name,
                               provider_key=f"{seg}:{ticker}", ticker=ticker.upper(),
                               holdings_source_url=url,
                               replication=ReplicationMethod.UNKNOWN)
        return None

    # ---------------------------------------------------------- discovery
    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        if not meta.provider_key:
            raise NotSupported(N_(
                "Fondo VanEck non risolto: ISIN assente dal catalogo e nessun "
                "ticker indicato (campo 'hint', es. 'smh')."))
        if meta.provider_key.startswith(FUND_PREFIX):
            fund_id = meta.provider_key[len(FUND_PREFIX):].upper()
            return [SourceCandidate(
                HOLDINGS_URL.format(fund_id=fund_id), SourceType.OFFICIAL_ENDPOINT,
                N_("JSON ufficiale holdings (pagina prodotto vaneck.com)"), "primary",
                fmt="json", fund_id=fund_id)]
        asset, ticker = _parse_hint(meta.provider_key)
        return [SourceCandidate(
            PCF_URL.format(country=DEFAULT_COUNTRY, lang=DEFAULT_LANG,
                           asset=asset, ticker=ticker),
            SourceType.OFFICIAL_FILE, N_("PCF CSV ufficiale (Portfolio Composition File)"),
            "primary", fmt="pcf")]

    # -------------------------------------------------------------- fetch
    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        is_json = cand.fetch_kwargs.get("fmt") == "json"
        ext = "json" if is_json else "csv"
        if is_json:
            resp = self.http.get(cand.url, expect="json")
        else:
            resp = self._get_pcf(cand.url)
        raw_path = None
        if self.store is not None:
            raw_path = self.store.save_raw(meta.isin, self.key, None, resp.content, ext)
        if is_json:
            snap = self.parse_holdings(meta, resp.text,
                                       fund_id=cand.fetch_kwargs.get("fund_id"))
        else:
            fname = resp.headers.get("Content-Disposition") or ""
            snap = self.parse_pcf(meta, resp.text, content_disposition=fname)
        snap.file_hash = resp.sha256
        snap.raw_path = raw_path
        snap.source_url = cand.url
        snap.source_type = cand.source_type
        snap.method = cand.method
        snap.download_timestamp = datetime.now()
        kind, notes = classify_basket(snap, meta.replication)
        snap.basket_kind = kind
        snap.replication = meta.replication
        snap.warnings.extend(notes)
        if raw_path and snap.holdings_date and self.store is not None:
            snap.raw_path = self.store.save_raw(meta.isin, self.key, snap.holdings_date,
                                                resp.content, ext)
        return snap

    def parse_holdings(self, meta: ETFMetadata, text: str,
                       fund_id: str | None = None) -> HoldingsSnapshot:
        """JSON /Main/HoldingsBlock/GetContent/ -> snapshot (con paese e settore)."""
        try:
            data = (json.loads(text) or {}).get("data") or {}
        except ValueError as exc:
            raise ProviderError(N_("Holdings VanEck non JSON: {errore}").format(
                errore=exc)) from exc
        got = str(data.get("Ticker") or "").strip().upper()
        if fund_id and got != fund_id.upper():
            raise ProviderError(
                N_("Le holdings scaricate riguardano il fondo {trovato}, non "
                   "{atteso}: dataset scartato.").format(trovato=got or '?', atteso=fund_id))
        raw = []
        for row in data.get("Holdings") or []:
            if (row.get("LabelType") or "Holdings") != "Holdings":
                continue
            w = parse_number(row.get("Weight"))
            name = (str(row.get("HoldingName") or "").strip()
                    or str(row.get("Label") or "").strip())
            if w is None or not name:
                continue
            raw.append((row, name, w))
        if not raw:
            raise ProviderError(N_("VanEck non pubblica holdings per questo prodotto "
                                   "(risposta senza righe utilizzabili)."))

        def txt(row, k):
            v = str(row.get(k) or "").strip()
            return v if v and v != "--" else None

        weights, unit_notes = apply_weight_unit([w for _, _, w in raw], HOLDINGS_WEIGHT_UNIT)
        holdings: list[Holding] = []
        for (row, name, _), w in zip(raw, weights):
            cty_raw = txt(row, "Country")
            cty_n = normalize_country(_COUNTRY_ALIASES.get((cty_raw or "").lower(), cty_raw))
            sec_raw = txt(row, "Sector")
            sec_n = normalize_sector(sec_raw)
            sid = (txt(row, "ISIN") or "").upper() or None
            ac = txt(row, "AssetClass")
            holdings.append(Holding(
                etf_isin=meta.isin, name=name, weight=float(w or 0.0),
                security_isin=sid if is_valid_isin(sid) else None,
                ticker=txt(row, "Label"),
                cusip=txt(row, "CUSIP"), figi=txt(row, "FIGI"),
                country_raw=cty_raw, country_normalized=cty_n,
                sector_raw=sec_raw, sector_normalized=sec_n,
                asset_type=classify_asset_type(
                    _ASSET_CLASS_ALIASES.get((ac or "").lower(), ac), name=name),
                currency=txt(row, "CurrencyCode"),
                shares=parse_number(row.get("Shares")),
                market_value=parse_number(row.get("MV")),
                country_origin=DataOrigin.NORMALIZED if cty_n else (
                    DataOrigin.PROVIDER if cty_raw else DataOrigin.MISSING),
                sector_origin=DataOrigin.NORMALIZED if sec_n else (
                    DataOrigin.PROVIDER if sec_raw else DataOrigin.MISSING),
            ))
        hdate = _parse_us_date(data.get("AsOfDate"))
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        snap.warnings.extend(unit_notes)
        if hdate is None:
            snap.warnings.append(N_("Le holdings VanEck non riportano la data (AsOfDate)."))
        return snap

    def parse_pcf(self, meta: ETFMetadata, text: str,
                  content_disposition: str = "") -> HoldingsSnapshot:
        lines = text.splitlines()
        if not lines:
            raise ProviderError(N_("PCF VanEck vuoto."))
        header_idx = None
        for i, line in enumerate(lines[:30]):
            if line.upper().startswith("CUSIP,") and "ISIN" in line.upper():
                header_idx = i
                break
        if header_idx is None:
            raise ProviderError(N_("PCF VanEck: riga colonne (CUSIP,...) non trovata."))

        # data holdings: preferibile quella nel nome file (PCF_XXX.YYYYMMDD.CSV)
        hdate = None
        m = _FILENAME_DATE.search(content_disposition)
        if m:
            hdate = parse_date(m.group(1))
        if hdate is None:
            first = next(csv.reader([lines[0]]), [])
            if len(first) > 1 and first[0].strip().upper() == "TRADE_DATE":
                hdate = parse_date(first[1])

        # ISIN del fondo (riga 1) per validare la corrispondenza
        found = re.search(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b", lines[0])
        file_isin = found.group(0) if found else None

        reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))
        raw = []
        for row in reader:
            row = {(k or "").strip().upper(): v for k, v in row.items()}
            w = parse_number(row.get("WEIGHT"))
            name = (row.get("DESCRIPTION") or "").strip()
            if w is None or not name:
                continue
            raw.append((row, name, w))
        if not raw:
            raise ProviderError(N_("PCF VanEck senza righe utilizzabili."))

        weights, unit_notes = apply_weight_unit([w for _, _, w in raw], WEIGHT_UNIT)
        holdings: list[Holding] = []
        for (row, name, _), w in zip(raw, weights):
            cty_raw = (row.get("ISO") or "").strip() or None
            cty_n = normalize_country(cty_raw)
            sid = (row.get("ISIN") or "").strip().upper() or None
            holdings.append(Holding(
                etf_isin=meta.isin, name=name, weight=float(w or 0.0),
                security_isin=sid if is_valid_isin(sid) else None,
                ticker=(row.get("TICKER") or "").strip() or None,
                sedol=(row.get("SEDOL") or "").strip() or None,
                cusip=(row.get("CUSIP") or "").strip() or None,
                country_raw=cty_raw, country_normalized=cty_n,
                sector_raw=None, sector_normalized=None,
                asset_type=classify_asset_type(None, name=name)
                if classify_asset_type(None, name=name).value != "unknown"
                else classify_asset_type("Equity" if sid else None, name=name),
                currency=(row.get("CUR") or "").strip() or None,
                shares=parse_number(row.get("SHARES")),
                market_value=parse_number(row.get("BASE_MV")),
                country_origin=DataOrigin.NORMALIZED if cty_n else (
                    DataOrigin.PROVIDER if cty_raw else DataOrigin.MISSING),
                sector_origin=DataOrigin.MISSING,
            ))
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        snap.warnings.extend(unit_notes)
        if file_isin and file_isin.upper() != meta.isin.upper():
            raise ProviderError(
                N_("Il PCF scaricato riguarda l'ETF {trovato}, non {isin}.").format(
                    trovato=file_isin, isin=meta.isin))
        snap.warnings.append(N_(
            "Il PCF VanEck non contiene la classificazione settoriale: la copertura "
            "settoriale di questo ETF sarà 0% (dato mancante, non stimato)."))
        return snap
