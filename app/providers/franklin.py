"""Franklin Templeton (Franklin UCITS ETF, Franklin Templeton ICAV - Irlanda).

FONTI VERIFICATE REALMENTE IL 2026-11-27 (host www.franklintempleton.lu,
robots.txt = una sola riga "Sitemap: https://www.franklintempleton.lu/sitemap.xml":
nessun Disallow):

1. Catalogo ISIN (una richiesta), GET, XML - la sitemap prodotti dichiarata
   nel robots.txt:
   https://www.franklintempleton.lu/binaries/content/assets/global/sitemaps/
       google/en-lu_product.xml
   Ogni ETF ha un <loc> del tipo
     .../our-funds/price-and-performance-etfs/products/{fundid}/{shclcode}/
         {slug}/{ISIN}
   es. .../products/27853/SINGLCLASS/franklin-ftse-india-ucits-etf/IE00BHZRQZ17
   (49 classi ETF il 27/11/2026). I percorsi ".../price-and-performance/..."
   senza "-etfs" sono fondi comuni e NON vengono catalogati.

2. Composizione completa + anagrafica (PRIMARY), POST, JSON (GraphQL), la
   stessa API che usa la pagina prodotto del sito:
   https://www.franklintempleton.lu/api/pds/price-and-performance
   corpo: {"operationName":"Holdings","variables":{fundid, shareclasscode,
           countrycode:"LU", languagecode:"en_GB"},"query": HOLDINGS_QUERY}
   Nessuna chiave, nessun cookie, nessun token. In un'unica risposta:
     Overview.shareclass[].identifiers.isin  -> ISIN della classe (usato per
                                               verificare che i dati siano
                                               dell'ETF richiesto)
     Summary[]                               -> "etf_product_structure"
                                               (Physical / Synthetic), TER,
                                               domicilio
     Portfolio.portfolio.dailyholdings[]     -> tutte le posizioni del giorno:
        asofdate "26/11/2026", asofdatestd "2026-11-26", secticker,
        isinsecnbr, cusipnbr (SEDOL o CUSIP), secname, quantityshrpar,
        origcouponrate, sctrname, pctofnetassets, mktvalue, notionalmktvalue,
        secexpdate, assetclasscatg ("COMMON STOCK", "CORPORATE BOND",
        "GOVERNMENT BOND", "CASH", "CURRENCY", "FUTURE - NEW", ...), mktcurr
   I campi senza valore contengono il segnaposto "—" (U+2014).

LIMITI REALI DELLA FONTE: nessun paese del titolo; il settore (sctrname) è
sempre "—" sugli ETF provati. Mai inventati: restano mancanti.

countrycode=LU / languagecode=en_GB è la scelta di sito (Lussemburgo,
inglese): un parametro di preferenza, non una difesa.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from datetime import datetime

from app.analytics.normalization import normalize_sector
from app.data_quality.validation import classify_basket
from app.i18n import N_
from app.models.core import (
    AssetType, DataOrigin, ETFMetadata, Holding, HoldingsSnapshot, ReplicationMethod,
    SourceType,
)
from app.providers.base import (
    ETFProvider, NotSupported, ProviderError, SourceCandidate, segna_catalogo_completo,
)
from app.utils.parsing import (
    WeightUnit, apply_weight_unit, classify_asset_type, is_valid_isin, parse_date,
    parse_number,
)

log = logging.getLogger(__name__)

SITE = "https://www.franklintempleton.lu"
SITEMAP_URL = f"{SITE}/binaries/content/assets/global/sitemaps/google/en-lu_product.xml"
API_URL = f"{SITE}/api/pds/price-and-performance"
COUNTRY_CODE = "LU"
LANGUAGE_CODE = "en_GB"
INDEX_MAX_AGE_HOURS = 24.0

#: Unita' dei pesi DICHIARATA (requisito #40), non dedotta dai dati.
#: Verificata su dati reali il 27/11/2026: "pctofnetassets" e' in percentuale
#: (HDFC Bank in IE00BHZRQZ17 vale "5.90" = 5,90%; somma delle 280 righe
#: 99,95; 5 ETF provati, somme fra 99,91 e 100,05).
WEIGHT_UNIT = WeightUnit.PERCENT

#: <loc> di una classe ETF nella sitemap prodotti.
_LOC_RE = re.compile(
    r"<loc>\s*(https://[^<\s]+/price-and-performance-etfs/products/"
    r"(\d+)/([A-Za-z0-9]+)/([^/<\s]+)/([A-Z]{2}[A-Z0-9]{9}\d))\s*</loc>")

_PLACEHOLDERS = {"", "—", "–", "-", "�", "n/a", "null", "none"}

_UPPER_TOKENS = {"ucits", "etf", "ftse", "msci", "us", "usd", "ig", "em", "ai", "stoxx"}

HOLDINGS_QUERY = """query Holdings($fundid: String!, $shareclasscode: String!, $countrycode: String!, $languagecode: String!) {
  Overview(fundid: $fundid, shareclasscode: $shareclasscode, countrycode: $countrycode, languagecode: $languagecode) {
    producttype fundname assetclass
    shareclass { identifiers { fundid shclcode ticker isin } shclname shclcurr charges { annchrg } }
  }
  Summary(fundid: $fundid, shareclasscode: $shareclasscode, countrycode: $countrycode, languagecode: $languagecode) {
    elemname elemnamestd elemvalue
  }
  Portfolio(fundid: $fundid, countrycode: $countrycode, languagecode: $languagecode) {
    fundname producttype assetclass
    portfolio {
      dailyholdings { asofdate asofdatestd frequency secticker isinsecnbr cusipnbr secname quantityshrpar origcouponrate sctrname pctofnetassets mktvalue notionalmktvalue secexpdate assetclasscatg mktcurr }
      fullholdings { asofdate asofdatestd frequency secticker isinsecnbr cusipnbr secname quantityshrpar origcouponrate sctrname pctofnetassets mktvalue notionalmktvalue secexpdate assetclasscatg mktcurr }
    }
  }
}"""

#: Categorie "assetclasscatg" viste sui file reali. Quelle non elencate
#: passano da classify_asset_type (regole generiche).
_ASSET_TYPES = {
    "COMMON STOCK": AssetType.EQUITY,
    "PREFERRED STOCK": AssetType.EQUITY,
    "CORPORATE BOND": AssetType.BOND,
    "GOVERNMENT BOND": AssetType.BOND,
    "TREASURY BILL": AssetType.BOND,
    "COMMERCIAL PAPER": AssetType.BOND,
    "CASH": AssetType.CASH,
    "CURRENCY": AssetType.CASH,
    "FUTURE - NEW": AssetType.FUTURE,
    "FUTURE": AssetType.FUTURE,
    "MUTUAL FUND": AssetType.FUND,
    "OTHER SECURITY": AssetType.OTHER,
}


def _clean(value) -> str | None:
    """Stringa ripulita, None per i segnaposto della fonte ("—")."""
    if value is None:
        return None
    s = str(value).strip()
    return None if s.lower() in _PLACEHOLDERS else s


def _replication(value: str | None) -> ReplicationMethod:
    v = (value or "").strip().lower()
    if not v:
        return ReplicationMethod.UNKNOWN
    if "synth" in v or "swap" in v:
        return ReplicationMethod.SYNTHETIC
    if "physical" in v:
        return ReplicationMethod.PHYSICAL
    return ReplicationMethod.UNKNOWN


def _name_from_slug(slug: str) -> str:
    """Nome provvisorio dallo slug della sitemap; quello ufficiale arriva con
    la composizione (Overview.fundname)."""
    words = [w for w in slug.replace("s-p-", "s&p-").replace("u-s-", "us-").split("-") if w]
    return " ".join(w.upper() if w in _UPPER_TOKENS or "&" in w else w.capitalize()
                    for w in words)


def _asset_type(catg: str | None, name: str) -> AssetType:
    key = (catg or "").strip().upper()
    if key in _ASSET_TYPES:
        return _ASSET_TYPES[key]
    if "FUTURE" in key:
        return AssetType.FUTURE
    if "BOND" in key or "NOTE" in key or "BILL" in key:
        return AssetType.BOND
    if "STOCK" in key or "EQUITY" in key:
        return AssetType.EQUITY
    return classify_asset_type(catg, name=name)


def parse_sitemap(text: str) -> list[dict]:
    """Righe del catalogo (una per classe ETF) dalla sitemap prodotti."""
    rows: dict[str, dict] = {}
    for url, fundid, shcl, slug, isin in _LOC_RE.findall(text or ""):
        if not is_valid_isin(isin):
            continue
        rows[isin] = {
            "isin": isin,
            "provider_key": f"{fundid}/{shcl}",
            "name": _name_from_slug(slug),
            "ticker": None,
            "payload": {"url": url},
        }
    return list(rows.values())


class FranklinProvider(ETFProvider):
    key = "franklin"
    display_name = "Franklin Templeton"
    verified = True
    has_catalog = True
    verification_note = (
        N_("Sitemap prodotti (catalogo ISIN) + API GraphQL /api/pds/price-and-performance "
           "del sito ufficiale verificati su dati live il 27/11/2026.") + " "
        + N_("La risposta contiene l'ISIN della classe e la data delle posizioni.") + " "
        + N_("La fonte non pubblica paese né settore dei titoli.")
    )

    # ------------------------------------------------------------- indice
    def _ensure_index(self, force: bool = False) -> None:
        if self.store is None:
            return
        age = self.store.provider_index_age_hours(self.key)
        if not force and age is not None and age < INDEX_MAX_AGE_HOURS:
            return
        resp = self.http.get(SITEMAP_URL)
        rows = parse_sitemap(resp.text)
        if rows:
            self.store.save_provider_index(self.key, rows)
            log.info("Indice Franklin Templeton aggiornato: %d classi ETF", len(rows))
            # dalla 1.10.0: la sitemap è l'elenco completo, vedi analytics/chiusure.py
            segna_catalogo_completo(self.store, self.key, len(rows))

    # ------------------------------------------------------------ resolve
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        """L'appartenenza è provata solo dal catalogo (sitemap ufficiale):
        un hint dell'utente non basta mai a rivendicare l'ISIN."""
        isin = isin.strip().upper()
        if self.store is None:
            return None
        if self.store.lookup_provider_index(isin, self.key) is None:
            try:
                self._ensure_index()
            except Exception as exc:
                log.warning("Indice Franklin Templeton non aggiornato: %s", exc)
        rec = self.store.lookup_provider_index(isin, self.key)
        if rec is None:
            return None
        pl = rec.get("payload") or {}
        return ETFMetadata(
            isin=isin, name=rec.get("name"), provider=self.display_name,
            provider_key=rec.get("provider_key"), domicile="Ireland" if isin.startswith("IE") else None,
            product_page_url=pl.get("url"),
            replication=ReplicationMethod.UNKNOWN,   # dichiarata nella risposta holdings
        )

    # ---------------------------------------------------------- discovery
    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        if not meta.provider_key or "/" not in meta.provider_key:
            raise NotSupported(N_("Identificativo Franklin Templeton (fundid/classe) non "
                                  "risolto per questo ISIN."))
        return [SourceCandidate(API_URL, SourceType.OFFICIAL_ENDPOINT,
                                N_("API GraphQL ufficiale (dailyholdings)"), "primary")]

    # -------------------------------------------------------------- fetch
    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        fundid, shcl = meta.provider_key.split("/", 1)
        body = {
            "operationName": "Holdings",
            "variables": {"fundid": fundid, "shareclasscode": shcl,
                          "countrycode": COUNTRY_CODE, "languagecode": LANGUAGE_CODE},
            "query": HOLDINGS_QUERY,
        }
        resp = self.http.post(
            cand.url, json_body=body, expect="json",
            headers={"Accept": "application/json", "Content-Type": "application/json"})
        snap = self.parse_payload(meta, resp.text)
        snap.file_hash = resp.sha256
        snap.source_url = cand.url
        snap.source_type = cand.source_type
        snap.method = cand.method
        snap.download_timestamp = datetime.now()
        if self.store is not None:
            snap.raw_path = self.store.save_raw(meta.isin, self.key, snap.holdings_date,
                                                resp.content, "json")
        return snap

    def parse_payload(self, meta: ETFMetadata, text: str) -> HoldingsSnapshot:
        try:
            doc = json.loads(text)
        except ValueError as exc:
            raise ProviderError(N_("Risposta Franklin Templeton non JSON: {errore}").format(
                errore=exc)) from exc
        data = (doc or {}).get("data") or {}
        if not data:
            errs = "; ".join(str(e.get("message")) for e in (doc or {}).get("errors") or []
                             if isinstance(e, dict))
            raise ProviderError(
                N_("Risposta Franklin Templeton senza dati: {errori}").format(errori=errs)
                if errs else N_("Risposta Franklin Templeton senza dati."))

        # --- verifica di appartenenza: l'ISIN della classe e' nella risposta
        overview = data.get("Overview") or {}
        classes = overview.get("shareclass") or []
        isins = {str((c.get("identifiers") or {}).get("isin") or "").strip().upper()
                 for c in classes if isinstance(c, dict)}
        isins.discard("")
        if not isins:
            # Misurato il 27/11/2026 su IE000CVOSY02 (FTSE Developed World): la
            # risposta ha "shareclass": [] ma riporta il nome del fondo. In quel
            # caso l'appartenenza si verifica sul nome: deve coincidere con
            # quello che il catalogo dell'emittente associa all'ISIN.
            def key(v):
                return re.sub(r"[^a-z0-9]", "", str(v or "").lower())
            if not key(overview.get("fundname")) or key(overview.get("fundname")) != key(meta.name):
                raise ProviderError(
                    N_("La risposta Franklin Templeton non riporta l'ISIN della classe e il nome "
                       "del fondo ('{nome}') non coincide con quello atteso "
                       "('{atteso}'): impossibile verificare che riguardi l'ETF richiesto.").format(
                        nome=overview.get('fundname'), atteso=meta.name))
            cls = {}
        elif meta.isin.upper() not in isins:
            raise ProviderError(
                N_("I dati scaricati riguardano {trovati}, non {isin}.").format(
                    trovati=', '.join(sorted(isins)), isin=meta.isin) + " "
                + N_("Mappatura ISIN -> prodotto Franklin Templeton non affidabile: "
                     "dataset scartato."))
        else:
            cls = next(c for c in classes
                       if str((c.get("identifiers") or {}).get("isin") or "").upper()
                       == meta.isin.upper())

        # --- anagrafica dichiarata dalla fonte
        summary = {str(e.get("elemnamestd") or ""): _clean(e.get("elemvalue"))
                   for e in (data.get("Summary") or []) if isinstance(e, dict)}
        if overview.get("fundname"):
            meta.name = str(overview["fundname"]).strip()
        meta.ticker = _clean((cls.get("identifiers") or {}).get("ticker")) or meta.ticker
        meta.currency = _clean(cls.get("shclcurr")) or meta.currency
        meta.share_class = _clean(cls.get("shclname")) or meta.share_class
        meta.asset_class = _clean(overview.get("assetclass")) or meta.asset_class
        meta.domicile = summary.get("DOMICILE") or meta.domicile
        ter = parse_number(summary.get("EXPRATIOWITHWVR"))
        if ter is not None:
            meta.ter = ter
        declared = _replication(summary.get("etf_product_structure"))
        if declared != ReplicationMethod.UNKNOWN:
            meta.replication = declared

        # --- posizioni
        portfolio = ((data.get("Portfolio") or {}).get("portfolio") or {})
        rows = portfolio.get("dailyholdings") or []
        monthly = False
        if not rows:
            rows = portfolio.get("fullholdings") or []
            monthly = bool(rows)
        if not rows:
            raise ProviderError(N_("Franklin Templeton non pubblica la composizione completa "
                                   "per questo prodotto (dailyholdings vuoto)."))

        raw = []
        dates: Counter = Counter()
        for r in rows:
            if not isinstance(r, dict):
                continue
            name = _clean(r.get("secname"))
            w = parse_number(_clean(r.get("pctofnetassets")))
            if not name or w is None:
                continue
            d = parse_date(_clean(r.get("asofdatestd"))) or parse_date(_clean(r.get("asofdate")))
            if d:
                dates[d] += 1
            raw.append((r, name, w))
        if not raw:
            raise ProviderError(N_("Risposta Franklin Templeton senza righe utilizzabili."))

        weights, unit_notes = apply_weight_unit([w for _, _, w in raw], WEIGHT_UNIT)
        holdings: list[Holding] = []
        for (r, name, _), w in zip(raw, weights):
            sid = (_clean(r.get("isinsecnbr")) or "").upper() or None
            code = (_clean(r.get("cusipnbr")) or "").upper()
            # "cusipnbr" contiene un SEDOL (7 caratteri) o un CUSIP (9); per
            # cassa/future contiene sigle interne ("DUZ6 COM"), scartate.
            sedol = code if re.fullmatch(r"[A-Z0-9]{7}", code) else None
            cusip = code if re.fullmatch(r"[A-Z0-9]{9}", code) else None
            sec_raw = _clean(r.get("sctrname"))
            sec_n = normalize_sector(sec_raw) if sec_raw else None
            holdings.append(Holding(
                etf_isin=meta.isin, name=name, weight=float(w or 0.0),
                security_isin=sid if is_valid_isin(sid) else None,
                ticker=_clean(r.get("secticker")),
                sector_raw=sec_raw, sector_normalized=sec_n,
                asset_type=_asset_type(_clean(r.get("assetclasscatg")), name),
                currency=_clean(r.get("mktcurr")),
                market_value=parse_number(_clean(r.get("mktvalue"))),
                shares=parse_number(_clean(r.get("quantityshrpar"))),
                sedol=sedol, cusip=cusip,
                country_origin=DataOrigin.MISSING,
                sector_origin=DataOrigin.NORMALIZED if sec_n else (
                    DataOrigin.PROVIDER if sec_raw else DataOrigin.MISSING),
            ))

        hdate = max(dates) if dates else None
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        snap.warnings.extend(unit_notes)
        if hdate is None:
            snap.warnings.append(
                N_("La fonte Franklin Templeton non riporta la data delle posizioni."))
        elif len(dates) > 1:
            snap.warnings.append(N_("Le posizioni riportano date diverse: usata la più recente."))
        if monthly:
            snap.warnings.append(N_("Composizione giornaliera non pubblicata: usata quella "
                                    "periodica (fullholdings)."))
        snap.warnings.append(N_("Franklin Templeton non pubblica il paese dei titoli.")
                             if any(h.sector_raw for h in holdings)
                             else N_("Franklin Templeton non pubblica il paese dei titoli "
                                     "né il settore."))
        kind, notes = classify_basket(snap, meta.replication)
        snap.basket_kind = kind
        snap.replication = meta.replication
        snap.warnings.extend(notes)
        return snap
