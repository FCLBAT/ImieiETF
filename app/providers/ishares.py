"""iShares / BlackRock.

FONTI VERIFICATE REALMENTE IL 2026-09-12:

1. Indice prodotti (ISIN -> portfolioId), GET, JSON:
   https://www.ishares.com/varnish-api/blk-product-screener-server/api/v1/
       product-screener/product-data?country=gb&language=en&siteName=ishares-uk&userType=individual
   -> 1413 prodotti UK con isin, portfolioId, productPageUrl, fundName,
      localExchangeTicker, domicile, seriesBaseCurrency, ter.
   Variante Italia (778 prodotti): country=it&language=it&siteName=ishares-it

2. Holdings complete (PRIMARY), GET, JSON colonnare:
   https://www.ishares.com/varnish-api/uk-retail01-product-data/product-data/api/v2/
       get-product-data?...&component=holdings.all&portfolioId={pid}&...
   -> dataPointsByNameMap con array paralleli: isin, issueName, ticker,
      sectorName, countryOfRisk, assetClass, holdingPercent, exchange,
      marketValue, marketCurrencyCode, unitsHeld + asOfDate.
   Test reale su IE00B4L5Y983: 1321 holdings, somma pesi 99,9999%, asOfDate 20260910.

3. Holdings CSV (SECONDARY), GET, text/csv:
   https://www.blackrock.com/varnish-api/uk-retail01-product-data/product-data/api/v1/
       get-fund-document?...&component=holdings&portfolioId={pid}
   -> intestazione 'Fund Holdings as of,"10/Sept/2026"' + colonne Ticker, Name,
      Sector, Asset Class, Market Value, Weight (%), ..., Location, Exchange.
   NOTA: il CSV non contiene l'ISIN del titolo, per questo è solo secondario.

4. Locale e sito - VERIFICATO IL 2026-09-13 (correzione del bug sui prodotti
   di diritto tedesco pubblicati solo sul sito italiano):
   il ramo dell'API è 'uk-retail01' per tutti; ciò che decide la
   disponibilità di un prodotto è la coppia locale + targetSite.
   Misure su portfolioId 251971 (DE0002635299):
     en_GB + ishares-uk -> 400 'No product data available'
     it_IT + ishares-it -> 200, 53 righe, somma pesi 99,99997%, asOfDate 20260910
     en_GB + ishares-it -> 400  (decide il locale, non il targetSite)
     rami it-retail01 / de-retail01 -> 503 (non esistono)
   Con locale it_IT i TESTI sono in italiano (settori, paesi, asset class) e il
   CSV usa la virgola decimale: entrambe le cose sono gestite esplicitamente.

NON VERIFICATO / NON USATO: il vecchio endpoint '<productPageUrl>/1506575576011.ajax'
restituisce oggi la pagina HTML (sito riscritto). Non è implementato.
"""
from __future__ import annotations

import csv
import io
import logging
from datetime import datetime

from app.data_quality.validation import classify_basket
from app.i18n import N_
from app.models.core import (
    AssetType, DataOrigin, ETFMetadata, Holding, HoldingsSnapshot, ReplicationMethod,
    SourceType,
)
from app.analytics.normalization import normalize_bond_sector, normalize_country, normalize_sector
from app.providers.base import (
    ETFProvider, NotSupported, ProviderError, SourceCandidate, imposta_dati_obbligazione,
    segna_catalogo_completo,
)
from app.utils.formato import numero
from app.utils.parsing import (
    classify_asset_type, is_valid_isin, parse_comma_decimal, parse_date, parse_number,
)

log = logging.getLogger(__name__)

SCREENER_URL = (
    "https://www.ishares.com/varnish-api/blk-product-screener-server/api/v1/"
    "product-screener/product-data?country={country}&language={lang}"
    "&siteName={site}&userType=individual"
)
#: Siti da cui si costruisce l'indice ISIN -> portfolioId.
#: Misura del 13/09/2026: UK 1413 prodotti, Italia 778 (unione 1422 ISIN
#: distinti), Paesi Bassi 1204 di cui **43 non presenti altrove** (16 azionari,
#: 26 obbligazionari, 1 altro). Il sito svizzero ne aggiungerebbe 180, ma il
#: campione controllato e' risultato fatto di *fondi indicizzati*, non ETF, e
#: senza blocco holdings: non viene interrogato.
SCREENER_SITES = [
    {"country": "gb", "lang": "en", "site": "ishares-uk"},
    {"country": "it", "lang": "it", "site": "ishares-it"},
    {"country": "nl", "lang": "nl", "site": "ishares-nl"},
]

# Il ramo dell'API e' lo stesso per tutti i siti (uk-retail01): cio' che decide
# se un prodotto e' disponibile sono locale + targetSite, che devono essere
# quelli del sito su cui il prodotto e' pubblicato.
# VERIFICATO IL 2026-09-13 su portfolioId 251971 (DE0002635299, domicilio DE):
#   locale=en_GB & targetSite=ishares-uk -> HTTP 400 "No product data available"
#   locale=it_IT & targetSite=ishares-it -> HTTP 200, 53 righe, somma 99,99997%
#   locale=en_GB & targetSite=ishares-it -> HTTP 400  (decide il locale)
#   ramo it-retail01 / de-retail01       -> HTTP 503  (non esistono)
# Stessa prova su DE000A0F5UG3 (pubblicato solo sul sito olandese):
#   locale=nl_NL -> 200, 97 posizioni, somma 100%; locale=it_IT o en_GB -> 400.
SITE_LOCALES = {
    "ishares-uk": "en_GB",
    "ishares-it": "it_IT",
    "ishares-nl": "nl_NL",
}
DEFAULT_SITE = "ishares-uk"

HOLDINGS_JSON_URL = (
    "https://www.ishares.com/varnish-api/uk-retail01-product-data/product-data/api/v2/"
    "get-product-data?appSubType=ISHARES&appType=PRODUCT_PAGE&component=holdings.all"
    "&locale={locale}&portfolioId={pid}&targetSite={site}&userType=individual"
    "&excludeContent=true&includeConfig=true"
)
HOLDINGS_CSV_URL = (
    "https://www.blackrock.com/varnish-api/uk-retail01-product-data/product-data/api/v1/"
    "get-fund-document?appType=PRODUCT_PAGE&appSubType=ISHARES&targetSite={site}"
    "&locale={locale}&portfolioId={pid}&userType=individual&component=holdings"
)


def _valore(v):
    """Valore grezzo di un campo del catalogo: {"d": testo, "r": numero} o testo."""
    if isinstance(v, dict):
        v = v.get("r", v.get("d"))
    if v in (None, "", "-", " ", "- "):
        return None
    return v


def dati_chiave_catalogo(p: dict) -> dict:
    """Campi del catalogo iShares utili alla scheda dell'ETF.

    Sono i numeri che iShares mostra nella propria pagina, con la loro data
    quando la pubblica. Le etichette (classe, regione...) sono nella lingua
    del sito da cui viene la riga del catalogo.
    """
    return {
        "subAssetClass": _valore(p.get("aladdinSubAssetClass")),
        "region": _valore(p.get("aladdinRegion")),
        "marketType": _valore(p.get("aladdinMarketType")),
        "useOfProfits": _valore(p.get("useOfProfits")),
        "inceptionDate": _valore(p.get("inceptionDate")),
        "fundSizeMillions": _valore(p.get("totalFundSizeInMillions")),
        "fundSizeAsOf": _valore(p.get("totalFundSizeInMillionsAsOf")),
        "effectiveDuration": _valore(p.get("effectiveDuration")),
        "yieldToWorst": _valore(p.get("yieldToWorst")),
        "distYield": _valore(p.get("distYield")),
        "navAmount": _valore(p.get("navAmount")),
        "navAsOf": _valore(p.get("navAmountAsOf")),
        "investmentStyle": _valore(p.get("investmentStyle")),
    }


def holdings_urls(pid: str, site: str) -> tuple[str, str]:
    """(url JSON, url CSV) per un prodotto pubblicato sul sito indicato."""
    site = site if site in SITE_LOCALES else DEFAULT_SITE
    locale = SITE_LOCALES[site]
    return (HOLDINGS_JSON_URL.format(pid=pid, site=site, locale=locale),
            HOLDINGS_CSV_URL.format(pid=pid, site=site, locale=locale))

INDEX_MAX_AGE_HOURS = 24.0

#: Numero massimo di righe che l'API holdings.all restituisce (misurato).
RIGHE_MASSIME_JSON = 20_000


class ISharesProvider(ETFProvider):
    key = "ishares"
    display_name = "iShares / BlackRock"
    verified = True
    verification_note = N_(
        "JSON holdings.all verificato su dati live (1321 holdings, ISIN presente). "
        "CSV ufficiale come fonte secondaria."
    )

    # ------------------------------------------------------------- indice
    def _ensure_index(self, force: bool = False) -> None:
        if self.store is None:
            return
        age = self.store.provider_index_age_hours(self.key)
        if not force and age is not None and age < INDEX_MAX_AGE_HOURS:
            return
        rows: list[dict] = []
        seen: set[str] = set()
        last_err = None
        siti_letti = 0
        for site in SCREENER_SITES:
            url = SCREENER_URL.format(**site)
            try:
                resp = self.http.get(url, expect="json")
                data = resp.content and __import__("json").loads(resp.text)
            except Exception as exc:  # rete o JSON
                last_err = exc
                log.warning("Indice iShares %s non disponibile: %s", site["site"], exc)
                continue
            if not isinstance(data, dict):
                continue
            siti_letti += 1
            for pid, p in data.items():
                isin = str(p.get("isin") or "").strip().upper()
                if not isin or isin in seen:
                    continue
                seen.add(isin)
                rows.append({
                    "isin": isin,
                    "provider_key": str(p.get("portfolioId") or pid),
                    "name": p.get("fundName"),
                    "ticker": p.get("localExchangeTicker"),
                    "payload": {
                        "productPageUrl": p.get("productPageUrl"),
                        "domicile": p.get("domicile"),
                        "currency": p.get("seriesBaseCurrency"),
                        "assetClass": p.get("aladdinAssetClass"),
                        "shareClass": p.get("investorClassName"),
                        "ter": (p.get("ter") or {}).get("r") if isinstance(p.get("ter"), dict) else p.get("ter"),
                        "site": site["site"],
                        # Dalla 1.6.0: tipo di prodotto dichiarato dal catalogo
                        # (ISHARES_FUND_DATA = ETF, BLK_MUTUAL_FUND_DATA = fondo
                        # comune indicizzato, ETP). Serve al Catalogo ETF.
                        "productType": p.get("productType"),
                        # Dalla 1.4.0: dati chiave per la scheda dell'ETF.
                        # Il catalogo li pubblica gia' (verificato il
                        # 28/10/2026): nessuna richiesta in piu'.
                        **dati_chiave_catalogo(p),
                    },
                })
        if rows:
            self.store.save_provider_index(self.key, rows)
            log.info("Indice iShares aggiornato: %d prodotti", len(rows))
            if siti_letti == len(SCREENER_SITES):
                # dalla 1.10.0: lettura completa (tutti i siti), vedi analytics/chiusure.py
                segna_catalogo_completo(self.store, self.key, len(rows))
        elif age is None:
            raise ProviderError(N_("Impossibile costruire l'indice iShares: {errore}").format(
                errore=last_err))

    # ------------------------------------------------------------ resolve
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        isin = isin.strip().upper()
        try:
            self._ensure_index()
        except ProviderError as exc:
            log.warning("%s", exc)
        rec = self.store.lookup_provider_index(isin, self.key) if self.store else None
        if rec is None and hint and hint.isdigit():
            rec = {"provider_key": hint, "name": None, "ticker": None, "payload": {}}
        if rec is None:
            return None
        pl = rec.get("payload") or {}
        ppu = pl.get("productPageUrl")
        return ETFMetadata(
            isin=isin, name=rec.get("name"), provider=self.display_name,
            provider_key=rec.get("provider_key"), ticker=rec.get("ticker"),
            share_class=pl.get("shareClass"), currency=pl.get("currency"),
            domicile=pl.get("domicile"), asset_class=pl.get("assetClass"),
            replication=ReplicationMethod.UNKNOWN,
            product_page_url=("https://www.ishares.com" + ppu) if ppu and ppu.startswith("/") else ppu,
            ter=pl.get("ter"),
        )

    # ------------------------------------------- ripartizione pubblicata
    #: Senza questo parametro la pagina risponde con il cancello
    #: paese/tipo-investitore e la sezione delle ripartizioni non c'e':
    #: MISURATO il 18/09/2026, 211.797 byte senza, 1.007.277 byte con.
    #: E' un parametro del sito stesso, non un aggiramento di protezioni.
    PASSTHROUGH = "siteEntryPassthrough=true"

    #: MISURATO IL 19/09/2026 sul portfolioId 253743: la sezione delle
    #: ripartizioni e' resa dal server sui siti ITALIANO e OLANDESE
    #: (1.006.868 byte, tre blocchi "DataChart"), mentre sul sito INGLESE la
    #: stessa sezione arriva vuota e viene costruita dal JavaScript
    #: (3.157.343 byte, zero "DataChart"). I metadati contengono l'indirizzo
    #: del sito inglese, che e' quello di riferimento del catalogo: per
    #: leggere le ripartizioni si ricostruisce l'indirizzo sugli altri siti,
    #: a partire dal portfolioId.
    PERCORSI_PRODOTTO = [
        "https://www.ishares.com/it/investitore-privato/it/prodotti/{pid}/x",
        "https://www.ishares.com/nl/particuliere-belegger/nl/producten/{pid}/x",
        "https://www.ishares.com/uk/individual/en/products/{pid}/x",
    ]

    def ripartizione_pubblicata(self, meta: ETFMetadata):
        """Ripartizioni per esposizione dalla pagina di prodotto.

        L'ultimo pezzo dell'indirizzo è il nome del fondo e il server lo
        ignora, ma senza *un* segnaposto risponde 404 (provato: l'indirizzo
        troncato al portfolioId dà HTTP 404). Si usa quindi un segnaposto
        fisso e si ACCETTA la pagina solo se contiene il portfolioId: meglio
        nessun confronto che il confronto con un altro fondo.
        """
        from app.emittente.pagina_ishares import leggi as leggi_pagina

        pid = str(meta.provider_key or "").strip()
        if not pid:
            return None
        for modello in self.PERCORSI_PRODOTTO:
            url = modello.format(pid=pid) + "?" + self.PASSTHROUGH
            try:
                resp = self.pagina(url)
            except Exception:                        # noqa: BLE001
                continue
            testo = resp.text or ""
            if pid not in testo:
                continue
            rip = leggi_pagina(testo, meta.isin, resp.url or url)
            if rip is not None:
                return rip
        return None

    # ------------------------------------------------------------ profilo
    def profilo(self, meta: ETFMetadata):
        """Profilo dalla pagina di prodotto italiana (o olandese) + catalogo.

        Il sito inglese costruisce la scheda con il JavaScript (MISURATO il
        28/10/2026: nessuna voce "product-data-item" nell'HTML servito), per
        questo si leggono il sito italiano e, in mancanza, quello olandese.
        La pagina è la stessa delle ripartizioni pubblicate: si scarica una
        volta sola per aggiornamento.
        """
        from app.emittente.profilo import da_pagina_ishares

        pid = str(meta.provider_key or "").strip()
        catalogo = {}
        if self.store is not None:
            rec = self.store.lookup_provider_index(meta.isin, self.key)
            catalogo = dict((rec or {}).get("payload") or {})
        if pid:
            for modello in self.PERCORSI_PRODOTTO[:2]:
                url = modello.format(pid=pid) + "?" + self.PASSTHROUGH
                try:
                    resp = self.pagina(url)
                except Exception:                    # noqa: BLE001
                    continue
                testo = resp.text or ""
                if pid not in testo:
                    continue
                prof = da_pagina_ishares(testo, meta.isin, resp.url or url, catalogo)
                if not prof.vuoto:
                    prof.nome = meta.name
                    return prof
        if catalogo:
            prof = da_pagina_ishares("", meta.isin, meta.product_page_url or "", catalogo)
            prof.nome = meta.name
            prof.fonti = [N_("catalogo prodotti iShares")]
            prof.note.append(N_("Pagina di prodotto non leggibile: dati dal catalogo iShares."))
            return None if prof.vuoto else prof
        return None

    # ---------------------------------------------------------- discovery
    def sites_for(self, isin: str) -> list[str]:
        """Siti da provare, quello di pubblicazione per primo.

        L'indice memorizza su quale sito (ishares-uk / ishares-it) il prodotto
        è stato trovato: è quello il locale con cui l'API risponde. Gli altri
        restano come ripiego, perché un prodotto può essere pubblicato su
        più siti.
        """
        site = None
        if self.store is not None:
            rec = self.store.lookup_provider_index(isin, self.key)
            if rec:
                site = (rec.get("payload") or {}).get("site")
        ordered = [site] if site in SITE_LOCALES else []
        ordered += [s for s in SITE_LOCALES if s not in ordered]
        return ordered

    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        pid = meta.provider_key
        if not pid:
            raise NotSupported(N_("portfolioId iShares non risolto per questo ISIN."))
        sites = self.sites_for(meta.isin)
        out: list[SourceCandidate] = []
        for n, site in enumerate(sites):
            json_url, _ = holdings_urls(str(pid), site)
            loc = SITE_LOCALES[site]
            out.append(SourceCandidate(
                json_url, SourceType.OFFICIAL_JSON,
                N_("JSON ufficiale holdings.all (varnish-api, {locale})").format(locale=loc),
                "primary" if n == 0 else "secondary", fmt="json"))
        for site in sites:
            _, csv_url = holdings_urls(str(pid), site)
            loc = SITE_LOCALES[site]
            out.append(SourceCandidate(
                csv_url, SourceType.OFFICIAL_FILE,
                N_("CSV ufficiale get-fund-document ({locale})").format(locale=loc),
                "secondary", fmt="csv"))
        return out

    # -------------------------------------------------------------- fetch
    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        fmt = cand.fetch_kwargs.get("fmt")
        resp = self.http.get(cand.url, expect="json" if fmt == "json" else "csv")
        raw_path = None
        if self.store is not None:
            raw_path = self.store.save_raw(meta.isin, self.key, None, resp.content,
                                           "json" if fmt == "json" else "csv")
        snap = (self._parse_json(meta, resp.text) if fmt == "json"
                else self._parse_csv(meta, resp.text))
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
        # rinomina il raw con la data holdings effettiva
        if raw_path and snap.holdings_date and self.store is not None:
            snap.raw_path = self.store.save_raw(meta.isin, self.key, snap.holdings_date,
                                                resp.content, "json" if fmt == "json" else "csv")
        return snap

    # --------------------------------------------------------------- JSON
    def _parse_json(self, meta: ETFMetadata, text: str) -> HoldingsSnapshot:
        import json
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ProviderError(N_("JSON iShares non interpretabile: {errore}").format(
                errore=exc)) from exc
        # FAIL CLOSED: il file deve appartenere al prodotto richiesto. Il payload
        # non contiene l'ISIN del fondo, ma rieccheggia il portfolioId in
        # pageScopeData: se non coincide con quello risolto, si rifiuta il dato.
        psd = data.get("pageScopeData") if isinstance(data, dict) else None
        got = str((psd or {}).get("portfolioId") or data.get("productId") or "").strip()
        want = str(meta.provider_key or "").strip()
        if want and got and got != want:
            raise ProviderError(
                N_("Il file scaricato appartiene al prodotto {trovato}, non a {atteso} "
                   "({isin}).").format(trovato=got, atteso=want, isin=meta.isin)
                + " " + N_("Dato rifiutato."))
        try:
            container = (data["componentsByNameMap"]["holdings"]
                             ["containersByNameMap"]["all"]["dataPointsByNameMap"])
        except (KeyError, TypeError) as exc:
            raise ProviderError(
                N_("Struttura JSON iShares inattesa (holdings.all non trovato).") + " "
                + N_("Il sito potrebbe essere cambiato.")) from exc

        def arr(name: str, formatted: bool = False) -> list:
            dp = container.get(name)
            if not dp:
                return []
            v = dp.get("formattedValue" if formatted else "value")
            return v if isinstance(v, list) else []

        isins = arr("isin", True)
        names = arr("issueName", True)
        if not names:
            raise ProviderError(N_("JSON iShares senza colonna issueName."))
        tickers = arr("ticker", True)
        sectors = arr("sectorName", True)
        countries = arr("countryOfRisk", True)
        assets = arr("assetClass", True)
        # I pesi si leggono SOLO dal campo numerico 'value': il 'formattedValue'
        # e' localizzato ("5,68%" in it_IT) e interpretarlo sarebbe un invito a
        # sbagliare la scala. Se 'value' manca, si fallisce.
        weights = arr("holdingPercent")          # numerici, gia' in percentuale
        if not weights:
            raise ProviderError(N_(
                "JSON iShares senza i pesi numerici (holdingPercent.value): "
                "il valore formattato non viene interpretato."))
        exchanges = arr("exchange", True)
        mvs = arr("marketValue")
        ccys = arr("marketCurrencyCode", True)
        units = arr("unitsHeld")
        # Dalla 1.4.0, ETF obbligazionari. MISURATO il 28/10/2026 su quattro
        # ETF iShares a reddito fisso (IE00B4WXJJ64, IE00B3F81R35, IE00BDBRDM35,
        # IE00076HZIP3): il blocco holdings.all ha in piu' maturityDate
        # (intero AAAAMMGG), couponRate (percentuale), duration (anni) e
        # sectorName con la classificazione Bloomberg dell'emittente
        # ("Treasury", "Banking", "Owned No Guarantee", ...). Si leggono i
        # valori numerici ('value'), mai quelli formattati.
        scadenze = arr("maturityDate")
        cedole = arr("couponRate")
        durate = arr("duration")

        asof = container.get("asOfDate") or {}
        hdate = parse_date(asof.get("value")) or parse_date(asof.get("formattedValue"))

        n = len(names)

        def at(lst, i):
            return lst[i] if i < len(lst) else None

        holdings: list[Holding] = []
        for i in range(n):
            w = parse_number(at(weights, i), default=None)
            if w is None:
                continue
            sec_raw = at(sectors, i)
            cty_raw = at(countries, i)
            sec_n = normalize_sector(sec_raw)
            cty_n = normalize_country(cty_raw)
            sid = str(at(isins, i) or "").strip().upper() or None
            tipo = classify_asset_type(at(assets, i), name=at(names, i))
            h = Holding(
                etf_isin=meta.isin,
                name=str(at(names, i) or "").strip(),
                weight=float(w),
                security_isin=sid if is_valid_isin(sid) else None,
                ticker=(str(at(tickers, i)).strip() or None) if at(tickers, i) else None,
                exchange=(str(at(exchanges, i)).strip() or None) if at(exchanges, i) else None,
                country_raw=cty_raw, country_normalized=cty_n,
                sector_raw=sec_raw, sector_normalized=sec_n,
                asset_type=tipo,
                currency=at(ccys, i),
                market_value=parse_number(at(mvs, i)),
                shares=parse_number(at(units, i)),
                country_origin=DataOrigin.NORMALIZED if cty_n else (
                    DataOrigin.PROVIDER if cty_raw else DataOrigin.MISSING),
                sector_origin=DataOrigin.NORMALIZED if sec_n else (
                    DataOrigin.PROVIDER if sec_raw else DataOrigin.MISSING),
            )
            if tipo == AssetType.BOND:
                imposta_dati_obbligazione(
                    h, scadenza=parse_date(at(scadenze, i)),
                    cedola=parse_number(at(cedole, i)),
                    duration=parse_number(at(durate, i)),
                    categoria=normalize_bond_sector(sec_raw, paese_raw=cty_raw))
            holdings.append(h)
        if not holdings:
            raise ProviderError(N_("JSON iShares senza righe utilizzabili."))
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        if n >= RIGHE_MASSIME_JSON:
            # MISURATO il 28/10/2026 su IE00BDBRDM35 (Core Global Aggregate Bond):
            # esattamente 20.000 righe, somma dei pesi 99,94%. L'API restituisce
            # le posizioni dalla piu' grande: quelle oltre il limite sono le piu'
            # piccole e la loro quota si vede come differenza da 100.
            snap.warnings.append(
                N_("La fonte iShares ha restituito {righe} righe, che è il suo limite: il fondo "
                   "ne contiene probabilmente di più.").format(righe=numero(n, 0)) + " "
                # peso col punto decimale, come prima (testo identico in italiano)
                + N_("Mancano le posizioni più piccole, che insieme pesano circa {peso} "
                     "del fondo (differenza da 100 della somma dei pesi).").format(
                         peso=f"{max(0.0, 100.0 - snap.sum_weights):.2f}%"))
        return snap

    # ---------------------------------------------------------------- CSV
    # Il CSV ufficiale esiste in due lingue e i DUE FORMATI NUMERICI SONO
    # DIVERSI. Verificato il 2026-09-13 su portfolioId 251971:
    #   en_GB: 'Fund Holdings as of,"10/Sept/2026"' ... "5.68"  (punto decimale)
    #   it_IT: 'Al,"10/09/2026"'                    ... "5,68"  (virgola decimale)
    # Per questo il formato non si indovina: si riconosce l'intestazione, e da
    # quella discendono sia i nomi delle colonne sia il parser dei numeri.
    CSV_LAYOUTS = {
        "en": {
            "header": "weight (%)",
            "date_label": "fund holdings as of",
            "cols": {"ticker": "Ticker", "name": "Name", "sector": "Sector",
                     "asset": "Asset Class", "weight": "Weight (%)",
                     "market_value": "Market Value", "shares": "Shares",
                     "country": "Location", "exchange": "Exchange",
                     "currency": "Market Currency"},
        },
        "it": {
            "header": "ponderazione (%)",
            "date_label": "al,",
            "cols": {"ticker": "Ticker dell&#39;emittente", "name": "Nome",
                     "sector": "Settore", "asset": "Asset Class",
                     "weight": "Ponderazione (%)",
                     "market_value": "Valore di mercato", "shares": "Nominale",
                     "country": "Area Geografica", "exchange": "Cambio",
                     "currency": "Valuta di mercato"},
        },
    }

    def _parse_csv(self, meta: ETFMetadata, text: str) -> HoldingsSnapshot:
        lines = text.splitlines()
        hdate = None
        header_idx = None
        lang = None
        for i, line in enumerate(lines[:25]):
            low = line.lower()
            for code, layout in self.CSV_LAYOUTS.items():
                if low.startswith(layout["date_label"]):
                    parts = next(csv.reader([line]))
                    if len(parts) > 1 and hdate is None:
                        hdate = parse_date(parts[1])
                if layout["header"] in low:
                    header_idx, lang = i, code
            if header_idx is not None:
                break
        if header_idx is None or lang is None:
            raise ProviderError(N_(
                "CSV iShares: riga di intestazione non riconosciuta "
                "(attese le colonne 'Weight (%)' o 'Ponderazione (%)')."))

        cols = self.CSV_LAYOUTS[lang]["cols"]
        num = parse_comma_decimal if lang == "it" else parse_number
        reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))
        holdings: list[Holding] = []
        scartate = 0
        for row in reader:
            row = { (k or "").strip(): v for k, v in row.items() }
            raw_w = row.get(cols["weight"])
            w = num(raw_w)
            name = (row.get(cols["name"]) or "").strip()
            if not name:
                continue
            if w is None:
                # riga con un peso presente ma non interpretabile nel formato
                # dichiarato: si scarta e si conta, non si indovina.
                if raw_w not in (None, "", "-", "--"):
                    scartate += 1
                continue
            sec_raw = (row.get(cols["sector"]) or "").strip() or None
            cty_raw = (row.get(cols["country"]) or "").strip() or None
            sec_n = normalize_sector(sec_raw)
            cty_n = normalize_country(cty_raw)
            holdings.append(Holding(
                etf_isin=meta.isin, name=name, weight=float(w),
                security_isin=None,     # il CSV iShares non espone l'ISIN del titolo
                ticker=(row.get(cols["ticker"]) or "").strip() or None,
                exchange=(row.get(cols["exchange"]) or "").strip() or None,
                country_raw=cty_raw, country_normalized=cty_n,
                sector_raw=sec_raw, sector_normalized=sec_n,
                asset_type=classify_asset_type(row.get(cols["asset"]), name=name),
                currency=(row.get(cols["currency"]) or "").strip() or None,
                market_value=num(row.get(cols["market_value"])),
                shares=num(row.get(cols["shares"])),
                country_origin=DataOrigin.NORMALIZED if cty_n else (
                    DataOrigin.PROVIDER if cty_raw else DataOrigin.MISSING),
                sector_origin=DataOrigin.NORMALIZED if sec_n else (
                    DataOrigin.PROVIDER if sec_raw else DataOrigin.MISSING),
            ))
        if not holdings:
            raise ProviderError(N_("CSV iShares senza righe utilizzabili."))
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        snap.warnings.append(N_(
            "Fonte CSV: gli ISIN dei singoli titoli non sono presenti; "
            "la deduplicazione usa ticker e nome normalizzato."))
        if scartate:
            snap.warnings.append(
                (N_("{n} riga scartata: peso non interpretabile nel formato "
                    "numerico dichiarato per questo file ({lingua}).") if scartate == 1 else
                 N_("{n} righe scartate: peso non interpretabile nel formato "
                    "numerico dichiarato per questo file ({lingua}).")).format(
                       n=scartate, lingua=lang))
        return snap
