"""WisdomTree (Europa / UCITS).

FONTE VERIFICATA PARZIALMENTE IL 2026-09-12.

VERIFICATO (endpoint e formato):
  GET https://www.wisdomtree.com/api/fund-holdings/{wtClassID}
  Test reale su wtClassID 1123138 (WisdomTree Artificial Intelligence UCITS ETF,
  ISIN IE00BDVPNG13):
    -> 200 application/json, array di 71 oggetti con:
       dt (data holdings ISO), wtClassID, fundTicker, sectorName, assetGroup,
       securityTicker, securityName, shares, marketValueBase, wgt (frazione),
       figi, descriptorA
    Il JSON NON contiene l'ISIN del titolo né il paese.

VERIFICATO ANCHE: la pagina prodotto HTML contiene sia l'ISIN del fondo sia il
  wtClassID, quindi se l'utente fornisce l'URL della pagina prodotto come hint
  la mappatura viene ricavata e memorizzata in cache.

RISOLTO IL 2026-09-13: la risoluzione automatica ISIN -> wtClassID è ora
  implementata (vedi il commento esteso su _resolve_from_isin) e verificata
  dal browser. L'hint resta accettato e ha la precedenza.

*** LIMITE SOPRAVVENUTO, VERIFICATO IL 2026-09-13 ***
Dal 2026-09-13 sia www.wisdomtree.com sia dataspanapi.wisdomtree.com
rispondono **HTTP 403 con la pagina di verifica Cloudflare "Just a moment..."**
a qualunque client HTTP. Misurato quel giorno su tre User-Agent diversi -
quello dell'applicazione, uno da browser e quello predefinito di requests - e
su tre endpoint: /api/fund-holdings/{id}, la pagina prodotto e dataspanapi
(lo strumento di diagnostica usato allora è stato tolto dal sorgente nella
1.11.0: il programma si presenta solo con il proprio nome). Il 2026-09-12 gli
stessi endpoint rispondevano 200.

Si tratta di una verifica anti-bot che richiede l'esecuzione di JavaScript.
**Non viene aggirata**: il provider la RICONOSCE e la DICHIARA, poi ricade
sull'import manuale. Se WisdomTree dovesse rimuoverla o allentarla, il codice
qui sotto torna a funzionare senza modifiche.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime

from app.analytics.normalization import normalize_country, normalize_sector
from app.data_quality.validation import classify_basket
from app.i18n import N_
from app.models.core import (
    DataOrigin, ETFMetadata, Holding, HoldingsSnapshot, ReplicationMethod, SourceType,
)
from app.providers.base import ETFProvider, NotSupported, ProviderError, SourceCandidate
from app.utils.parsing import (
    WeightUnit, apply_weight_unit, classify_asset_type, parse_date, parse_number,
)

#: VERIFICATO il 2026-09-12 su classID 1123138: il campo `wgt` e' una
#: FRAZIONE 0..1 (0.0506966 = 5,07%). Dichiarato, non dedotto (requisito #40).
WEIGHT_UNIT = WeightUnit.FRACTION

log = logging.getLogger(__name__)

HOLDINGS_URL = "https://www.wisdomtree.com/api/fund-holdings/{class_id}"
_CLASSID_RE = re.compile(r"wtClassID\\?\"?\s*:\s*(\d+)")
_ISIN_RE = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b")
#: il wtClassID compare nell'HTML come "/api/product-documents/1123138.product/..."
_CLASSID_RE_PAGE = re.compile(r"(\d{7})\.product")

#: Marcatori della pagina di verifica Cloudflare (HTTP 403 + HTML).
_ANTIBOT_MARKERS = ("just a moment", "cf-browser-verification", "cf_chl_",
                    "challenge-platform", "enable javascript and cookies")


class AntiBotChallenge(ProviderError):
    """La fonte ha risposto con una verifica anti-bot invece che con i dati."""


def looks_like_antibot(status: int | None, body: str) -> bool:
    head = (body or "")[:4000].lower()
    return bool(head) and any(m in head for m in _ANTIBOT_MARKERS)


def _raise_if_antibot(exc: Exception, where: str) -> None:
    """Trasforma un errore HTTP in un messaggio comprensibile se è un challenge."""
    status = getattr(exc, "status", None)
    if status in (403, 503):
        raise AntiBotChallenge(
            N_("{dove}: la fonte WisdomTree ha risposto {stato} con una verifica "
               "anti-bot (Cloudflare).").format(dove=where, stato=status) + " "
            + N_("I dati non sono recuperabili automaticamente "
                 "e non viene tentato alcun aggiramento.") + " "
            + N_("Usare l'import manuale."))


_ASSET_GROUP = {
    "EQ": "Equity", "FI": "Fixed Income", "CASH": "Cash", "FX": "Derivative",
    "CO": "Commodity", "DER": "Derivative",
}


class WisdomTreeProvider(ETFProvider):
    key = "wisdomtree"
    display_name = "WisdomTree"
    verified = True
    verification_note = N_(
        "Endpoint /api/fund-holdings/{classID} verificato su dati live il "
        "2026-09-12 (71 righe, data e settori presenti); risoluzione automatica "
        "ISIN->classID verificata dal browser il 2026-09-13. Dal 2026-09-13 il "
        "dominio risponde 403 con verifica anti-bot Cloudflare a ogni client "
        "HTTP: il provider la riconosce e lo dichiara, senza aggirarla. Il JSON "
        "non espone ISIN dei titoli né il paese."
    )

    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        isin = isin.strip().upper()
        cached = self.store.lookup_provider_index(isin, self.key) if self.store else None
        class_id = cached.get("provider_key") if cached else None
        name = cached.get("name") if cached else None

        if class_id is None and hint:
            h = hint.strip()
            if h.isdigit():
                class_id = h
            elif h.startswith("http"):
                class_id, name = self._from_product_page(h, isin)
        if class_id is None:
            # Risoluzione AUTOMATICA verificata il 2026-09-13 (vedi _resolve_from_isin).
            class_id, name = self._resolve_from_isin(isin)
        if not class_id:
            return None

        if self.store is not None:
            self.store.save_provider_index(
                self.key, [{"isin": isin, "provider_key": str(class_id),
                            "name": name, "ticker": None, "payload": {}}])
        return ETFMetadata(isin=isin, name=name, provider=self.display_name,
                           provider_key=str(class_id),
                           holdings_source_url=HOLDINGS_URL.format(class_id=class_id),
                           replication=ReplicationMethod.UNKNOWN)

    # ------------------------------------------------------------------
    # Risoluzione automatica ISIN -> wtClassID
    #
    # VERIFICATA REALMENTE IL 2026-09-13 su IE00BDVPNG13:
    #   1) GET https://dataspanapi.wisdomtree.com/funddetails/
    #          calendar_year_performance?isin={ISIN}
    #      -> JSON con isin, fundTicker ("WTAI LN"), productName
    #         ("WisdomTree Artificial Intelligence UCITS ETF - USD Acc"),
    #         idxBmkName (benchmark dichiarato dall'emittente)
    #      Questo e' l'unico endpoint WisdomTree indicizzato per ISIN trovato.
    #   2) slug = productName minuscolo con OGNI SPAZIO sostituito da "-".
    #      " - " diventa quindi "---". Una regex che collassa i separatori
    #      produce un URL 404: testato e scartato.
    #   3) si prova la pagina prodotto sotto i segmenti di categoria noti;
    #      si accetta SOLO se HTTP 200 **e** l'HTML contiene l'ISIN richiesto
    #      (verifica di appartenenza, fail closed).
    #   4) wtClassID = PRIMA occorrenza di /(\d{7})\.product/ nell'HTML; le
    #      successive appartengono al mega-menu con ~340 altri prodotti.
    #
    # Vie testate e scartate perche' inesistenti: /api/fund-list, /api/funds,
    # /api/fund-search, /api/screener, /api/product-search (tutte 404) e la
    # pagina /gb/products, che non contiene alcun ISIN.
    # ------------------------------------------------------------------
    PERF_BY_ISIN_URL = ("https://dataspanapi.wisdomtree.com/funddetails/"
                        "calendar_year_performance")
    PRODUCT_URL = "https://www.wisdomtree.com/gb/products/{cat}/{slug}"
    CATEGORIES = ("equities", "fixed-income", "commodities", "currencies",
                  "thematic", "alternatives", "crypto")

    @staticmethod
    def product_slug(product_name: str) -> str:
        """Slug della pagina prodotto: ogni spazio -> '-', trattini conservati."""
        return re.sub(r"\s", "-", product_name.strip().lower())

    #: Dopo un blocco anti-bot la fonte non viene piu' interrogata per questo
    #: intervallo: ogni ETF di un altro emittente generava una richiesta
    #: inutile (e respinta) verso WisdomTree. Un nuovo avvio riprova.
    ANTIBOT_PAUSE_SECONDS = 1800.0

    def _resolve_from_isin(self, isin: str) -> tuple[str | None, str | None]:
        import time as _time
        bloccato_fino = getattr(self, "_antibot_until", 0.0)
        if _time.monotonic() < bloccato_fino:
            raise AntiBotChallenge(
                N_("risoluzione ISIN: la fonte WisdomTree ha appena risposto con una "
                   "verifica anti-bot (Cloudflare); non viene interrogata di nuovo "
                   "per qualche minuto.") + " " + N_("Usare l'import manuale."))
        try:
            r = self.http.get(self.PERF_BY_ISIN_URL, params={"isin": isin}, expect="json",
                              retries=0)
            rows = json.loads(r.text)
        except Exception as exc:
            if getattr(exc, "status", None) in (403, 503):
                self._antibot_until = _time.monotonic() + self.ANTIBOT_PAUSE_SECONDS
            _raise_if_antibot(exc, N_("risoluzione ISIN"))
            log.debug("WisdomTree non riconosce %s: %s", isin, exc)
            return None, None
        if not isinstance(rows, list) or not rows:
            return None, None
        rec = rows[0]
        if str(rec.get("isin", "")).upper() != isin.upper():
            return None, None          # fail closed
        product_name = str(rec.get("productName") or "").strip()
        if not product_name:
            return None, None

        slug = self.product_slug(product_name)
        for cat in self.CATEGORIES:
            url = self.PRODUCT_URL.format(cat=cat, slug=slug)
            try:
                page = self.http.get(url)
            except Exception as exc:
                _raise_if_antibot(exc, N_("pagina prodotto"))
                continue
            text = page.text
            if isin.upper() not in text.upper():
                continue               # 404 o pagina di un altro prodotto
            m = _CLASSID_RE_PAGE.search(text)
            if m:
                log.info("WisdomTree: %s -> classID %s (%s)", isin, m.group(1), cat)
                return m.group(1), product_name
        log.warning("WisdomTree: pagina prodotto non trovata per %s (%s)",
                    isin, product_name)
        return None, product_name

    def _from_product_page(self, url: str, isin: str) -> tuple[str | None, str | None]:
        """Estrae wtClassID (e verifica l'ISIN) dall'HTML della pagina prodotto."""
        try:
            r = self.http.get(url)
        except Exception as exc:
            log.warning("WisdomTree: pagina prodotto non raggiungibile (%s)", exc)
            return None, None
        text = r.text
        if isin.upper() not in text.upper():
            log.warning("WisdomTree: la pagina %s non contiene l'ISIN %s", url, isin)
            return None, None
        m = _CLASSID_RE.search(text)
        if not m:
            return None, None
        title = re.search(r"<title>(.*?)</title>", text, re.I | re.S)
        name = (re.sub(r"\s+", " ", title.group(1)).split("|")[0].strip()
                if title else None)
        return m.group(1), name

    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        if not meta.provider_key:
            raise NotSupported(N_(
                "WisdomTree richiede il classID del fondo o l'URL della pagina "
                "prodotto nel campo 'hint'."))
        return [SourceCandidate(HOLDINGS_URL.format(class_id=meta.provider_key),
                                SourceType.OFFICIAL_ENDPOINT,
                                N_("Endpoint ufficiale /api/fund-holdings"), "primary")]

    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        try:
            resp = self.http.get(cand.url, expect="json")
        except Exception as exc:
            _raise_if_antibot(exc, N_("download holdings"))
            raise
        if looks_like_antibot(resp.status, resp.text):
            raise AntiBotChallenge(
                N_("La risposta WisdomTree è una pagina di verifica anti-bot "
                   "(Cloudflare), non i dati richiesti.") + " "
                + N_("Nessun aggiramento tentato: usare l'import manuale."))
        raw_path = None
        if self.store is not None:
            raw_path = self.store.save_raw(meta.isin, self.key, None, resp.content, "json")
        snap = self.parse_payload(meta, resp.text)
        snap.file_hash = resp.sha256
        snap.raw_path = raw_path
        snap.source_url = cand.url
        snap.source_type = cand.source_type
        snap.method = cand.method
        snap.download_timestamp = datetime.now()
        kind, notes = classify_basket(snap, meta.replication, benchmark_hint=meta.name)
        snap.basket_kind = kind
        snap.replication = meta.replication
        snap.warnings.extend(notes)
        if raw_path and snap.holdings_date and self.store is not None:
            snap.raw_path = self.store.save_raw(meta.isin, self.key, snap.holdings_date,
                                                resp.content, "json")
        return snap

    def parse_payload(self, meta: ETFMetadata, text: str) -> HoldingsSnapshot:
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ProviderError(N_("JSON WisdomTree non interpretabile: {errore}").format(
                errore=exc)) from exc
        rows = data if isinstance(data, list) else (data.get("holdings") or [])
        if not rows:
            raise ProviderError(N_("Risposta WisdomTree senza holdings."))

        raw = []
        for r in rows:
            w = parse_number(r.get("wgt"))
            name = (r.get("securityName") or "").strip()
            if w is None or not name:
                continue
            raw.append((r, name, w))
        if not raw:
            raise ProviderError(N_("Holdings WisdomTree senza pesi utilizzabili."))

        weights, unit_notes = apply_weight_unit([w for _, _, w in raw], WEIGHT_UNIT)
        hdate = None
        holdings: list[Holding] = []
        for (r, name, _), w in zip(raw, weights):
            if hdate is None:
                hdate = parse_date(r.get("dt"))
            sec_raw = r.get("sectorName") or r.get("descriptorA")
            sec_n = normalize_sector(sec_raw)
            tick = (r.get("securityTicker") or "").strip()
            holdings.append(Holding(
                etf_isin=meta.isin, name=name, weight=float(w or 0.0),
                security_isin=None,
                ticker=tick.split()[0] if tick else None,
                exchange=(tick.split()[1] if len(tick.split()) > 1 else None),
                country_raw=None, country_normalized=None,
                sector_raw=str(sec_raw) if sec_raw else None, sector_normalized=sec_n,
                asset_type=classify_asset_type(
                    _ASSET_GROUP.get(str(r.get("assetGroup") or "").upper()), name=name),
                shares=parse_number(r.get("shares")),
                market_value=parse_number(r.get("marketValueBase")),
                figi=(r.get("figi") or "").strip() or None,
                country_origin=DataOrigin.MISSING,
                sector_origin=DataOrigin.NORMALIZED if sec_n else (
                    DataOrigin.PROVIDER if sec_raw else DataOrigin.MISSING),
            ))
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        snap.warnings.extend(unit_notes)
        snap.warnings.append(N_(
            "L'endpoint WisdomTree non espone il paese né l'ISIN dei titoli: la "
            "copertura geografica di questo ETF sarà 0% e la deduplicazione usa "
            "ticker/FIGI e nome normalizzato."))
        return snap
