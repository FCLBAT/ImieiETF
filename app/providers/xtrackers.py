"""Xtrackers / DWS.

DALLA 1.11.0: SOLO IMPORT MANUALE DELLE POSIZIONI.

Il robots.txt di etf.dws.com e di etf.deutsche-am.com (letto il 06/12/2026)
contiene, per "User-agent: *":

    Disallow: /etfdata/*     <- il file XLSX dei costituenti
    Disallow: /export/*
    Disallow: /api/          <- la scheda JSON del prodotto e le sue posizioni

Fino alla 1.10.0 il programma scaricava comunque il file dei costituenti (solo
per gli ETF in portafoglio, su richiesta, con un intervallo lungo) e leggeva la
scheda JSON. Dalla 1.11.0 il programma rispetta il robots.txt di ogni sito
(app/networking/robots.py) e da DWS legge SOLO ciò che il robots.txt consente
e indica proprio ai programmi automatici: le sitemap del catalogo.

Che cosa resta automatico:
  * riconoscere un ETF Xtrackers e il suo nome, dalle sitemap it-it, de-de ed
    en-gb (MISURATO il 06/12/2026: insieme coprono 498 dei 500 ISIN delle nove
    sitemap nazionali; tre richieste al giorno al massimo);
  * la replica "sintetica" quando il nome ufficiale contiene "Swap".

Che cosa diventa manuale:
  * le posizioni: l'utente scarica il file con il browser (il pulsante
    «Scarica dal sito dell'emittente» della finestra di import apre l'indirizzo
    del file, lo stesso del link «Download full securities list» della pagina
    dell'ETF) e il programma lo riconosce e lo legge con il parser qui sotto,
    verificato sul file vero (pesi in FRAZIONI, rating degli obbligazionari).

Se DWS concederà l'accesso ai programmi (o pubblicherà dati per loro), basta
tornare a scaricare il file in fetch_and_parse: il parser è lo stesso.

FORMATO DEL FILE (verificato il 12-13/09/2026 su IE00BJ0KDQ92, 93.650 byte):
  foglio unico nominato con la data di ESPORTAZIONE ("2026-09-12"),
  intestazioni alla riga 2: Name, ISIN, Country, Currency, Exchange,
  Type of Security, Rating, Primary Listing, Industry Classification, Weighting.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date

from app.analytics.normalization import (
    normalize_bond_sector, normalize_country, normalize_rating, normalize_sector,
)
from app.i18n import N_
from app.models.core import (
    AssetType, DataOrigin, ETFMetadata, Holding, HoldingsSnapshot, ReplicationMethod,
)
from app.providers.base import (
    COME_AGGIORNARE_CON_IL_BROWSER, ETFProvider, ProviderError, SourceCandidate, SoloImportManuale,
    imposta_dati_obbligazione,
)
from app.utils.parsing import (
    WeightUnit, apply_weight_unit, classify_asset_type, is_valid_isin, parse_date,
    parse_number,
)
from app.utils.xlsxread import col, find_header_row, header_map, read_sheet_rows

log = logging.getLogger(__name__)

HOST = "etf.dws.com"
HOST_CATALOGO = "etf.deutsche-am.com"
#: intervallo minimo fra due richieste ai siti DWS (solo sitemap, dalla 1.11.0)
HOST_MIN_INTERVAL = 5.0

#: Sitemap del catalogo: il robots.txt di DWS le indica ai programmi automatici.
SITEMAP_URL = "https://etf.deutsche-am.com/{locale}/sitemap.xml"
SITEMAP_LOCALI = ("it-it", "de-de", "en-gb")
#: il catalogo si rilegge al più una volta ogni tante ore
INDEX_MAX_AGE_HOURS = 24.0
#: dopo una lettura fallita delle sitemap si riprova solo dopo tanti secondi
RIPROVA_DOPO_ERRORE = 3600.0

#: Indirizzo del file delle posizioni: dalla 1.11.0 lo apre SOLO il browser
#: dell'utente (pulsante della finestra di import), mai il programma.
CONSTITUENT_URL = "https://etf.dws.com/etfdata/export/GBR/ENG/excel/product/constituent/{isin}/"
#: pagina dell'ETF (reindirizza alla pagina del prodotto nella lingua scelta)
PRODUCT_PAGE = "https://etf.dws.com/{locale}/{isin}/"
#: lingua dell'interfaccia -> sito DWS
LOCALE_PAGINA = {"it": "it-it", "en": "en-gb", "fr": "fr-fr", "de": "de-de", "es": "es-es"}
#: nome del file scaricato (Content-Disposition del server)
NOME_FILE = "Constituent_{isin}"

#: Indirizzi usati fino alla 1.10.0, oggi sotto "Disallow: /api/": NON si
#: richiedono più. Restano scritti per la documentazione e per i test.
META_API = "https://etf.dws.com/api/pdp/en-gb/etf/{isin}/pdpMetaTagsTealium"
HOLDINGS_API = "https://etf.dws.com/api/pdp/en-gb/etf/{isin}/holdings"

_HEADER_KEYS = ["name", "isin", "weighting"]

#: Unita' dei pesi DICHIARATA (requisito #40), non dedotta dai dati.
#: VERIFICATA SUL FILE VERO il 13/09/2026 (IE00BJ0KDQ92, 93.650 byte, foglio
#: "2026-09-13"): la colonna "Weighting" contiene FRAZIONI - NVIDIA vale
#: 0,0552723895 e le 1268 righe sommano esattamente 1,000000.
WEIGHT_UNIT = WeightUnit.FRACTION

#: Intestazioni che, tutte insieme, identificano il file DWS (riga 2 del foglio).
INTESTAZIONI_FILE = ("name", "isin", "country", "type of security",
                     "industry classification", "weighting")

MOTIVO = N_("Il sito di Xtrackers (DWS) chiede ai programmi di non scaricare i file delle "
            "posizioni (robots.txt): il programma lo rispetta.")

_MAIUSCOLE = {"msci", "ucits", "etf", "esg", "usd", "eur", "gbp", "chf", "jpy", "ftse",
              "stoxx", "dax", "mdax", "sdax", "tecdax", "ii", "iii", "iboxx", "sri", "ai",
              "us", "uk", "em", "emu", "eu", "csi", "nasdaq", "cac", "atx", "smi", "pab",
              "ctb", "dj", "acwi", "esg+", "it", "reit", "hy", "ig", "frn", "sgd", "hkd",
              "cny", "inr", "brl", "zar", "mxn", "aud", "cad", "nok", "sek", "dkk", "pln"}


def nome_da_indirizzo(url: str, isin: str) -> str | None:
    """Nome leggibile dall'indirizzo della pagina nella sitemap.

    ".../it-it/IE00BJ0KDQ92-msci-world-ucits-etf-1c/" -> "Xtrackers MSCI World UCITS ETF 1C".
    È ricavato dall'indirizzo, non dalla scheda del prodotto: lo si dice dove serve.
    """
    coda = (url or "").rstrip("/").rsplit("/", 1)[-1]
    if not coda.upper().startswith(isin.upper()):
        return None
    slug = coda[len(isin):].strip("-")
    if not slug:
        return None
    slug = re.sub(r"(?<![a-z])s-p(?![a-z])", "s&p", slug)
    parole = []
    for p in slug.split("-"):
        if not p:
            continue
        if p in _MAIUSCOLE or (len(p) <= 4 and any(c.isdigit() for c in p)):
            parole.append(p.upper())
        elif p == "s&p":
            parole.append("S&P")
        else:
            parole.append(p[:1].upper() + p[1:])
    return "Xtrackers " + " ".join(parole)


def replica_dal_nome(nome: str | None) -> ReplicationMethod:
    """"Swap" nel nome ufficiale = replica sintetica; altrimenti non dichiarata."""
    if nome and re.search(r"\bswap\b", nome, re.I):
        return ReplicationMethod.SYNTHETIC
    return ReplicationMethod.UNKNOWN


def e_file_dws(righe: list[list]) -> bool:
    """True se le righe sono quelle del file delle posizioni Xtrackers/DWS."""
    hr = find_header_row(righe, _HEADER_KEYS)
    if hr is None:
        return False
    hmap = header_map(righe[hr])
    return all(k in hmap for k in INTESTAZIONI_FILE)


class XtrackersProvider(ETFProvider):
    key = "xtrackers"
    display_name = "Xtrackers / DWS"
    verified = True
    verification_note = N_(
        "Dalla 1.11.0 solo import manuale delle posizioni: il robots.txt di DWS esclude "
        "/etfdata/ e /api/. Il programma riconosce gli ETF Xtrackers dalle sitemap del "
        "catalogo (consentite) e legge il file XLSX scaricato dall'utente.")
    solo_import_manuale = True
    motivo_import_manuale = MOTIVO

    def __init__(self, http, store=None):
        super().__init__(http, store)
        #: indice in memoria quando non c'e' un archivio (test, strumenti)
        self._indice: dict[str, dict] | None = None
        #: istante (monotonic) dell'ultima lettura fallita delle sitemap
        self._fallito_il: float | None = None
        self._apply_rate_policy()

    def _apply_rate_policy(self) -> None:
        """Intervallo minimo dedicato verso i siti DWS."""
        limiter = getattr(self.http, "limiter", None)
        if limiter is not None and hasattr(limiter, "set_host_interval"):
            limiter.set_host_interval(HOST, HOST_MIN_INTERVAL)
            limiter.set_host_interval(HOST_CATALOGO, HOST_MIN_INTERVAL)

    # ------------------------------------------------------------ catalogo
    def catalog(self) -> dict[str, str]:
        """ISIN -> indirizzo della pagina, dall'unione delle sitemap (consentite)."""
        from app.catalogo.inventario import isin_da_sitemap
        pagine: dict[str, str] = {}
        errori = []
        for locale in SITEMAP_LOCALI:
            try:
                r = self.http.get(SITEMAP_URL.format(locale=locale))
            except Exception as exc:                  # noqa: BLE001
                errori.append(f"{locale}: {exc}")
                continue
            for isin, url in isin_da_sitemap(r.text).items():
                pagine.setdefault(isin, url)
        if not pagine and errori:
            raise ProviderError(N_("Catalogo Xtrackers non letto: {errore}").format(
                errore="; ".join(errori)))
        return pagine

    def _ensure_index(self, force: bool = False) -> None:
        if self.store is not None:
            age = self.store.index_built_age_hours(self.key)
            if not force and age is not None and age < INDEX_MAX_AGE_HOURS:
                return
        elif self._indice is not None and not force:
            return
        # dopo un errore (sito irraggiungibile, rete assente) non si riprova a
        # ogni ISIN: si attende un'ora, e intanto vale l'indice già salvato
        if not force and self._fallito_il is not None and \
                time.monotonic() - self._fallito_il < RIPROVA_DOPO_ERRORE:
            return
        try:
            pagine = self.catalog()
        except Exception as exc:                      # noqa: BLE001
            log.warning("Catalogo Xtrackers non aggiornato: %s", exc)
            self._fallito_il = time.monotonic()
            if self._indice is None:
                self._indice = {}
            return
        self._fallito_il = None
        righe = [{"isin": isin, "provider_key": isin, "name": nome_da_indirizzo(url, isin),
                  "ticker": None, "payload": {"url": url}}
                 for isin, url in sorted(pagine.items())]
        self._indice = {r["isin"]: r for r in righe}
        if self.store is not None and righe:
            self.store.save_provider_index(self.key, righe)
            self.store.mark_index_built(self.key)
            log.info("Indice Xtrackers aggiornato dalle sitemap: %d prodotti", len(righe))

    def _voce(self, isin: str) -> dict | None:
        if self.store is not None:
            voce = self.store.lookup_provider_index(isin, self.key)
            if voce is not None:
                return voce
        return (self._indice or {}).get(isin)

    # ------------------------------------------------------------ resolve
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        """ETF Xtrackers se l'ISIN è nel catalogo (sitemap). Nessuna altra richiesta."""
        isin = isin.strip().upper()
        try:
            self._ensure_index()
        except Exception as exc:                      # pragma: no cover - difensivo
            log.warning("Indice Xtrackers non disponibile: %s", exc)
        voce = self._voce(isin)
        if voce is None:
            return None
        nome = voce.get("name")
        payload = voce.get("payload") or {}
        return ETFMetadata(isin=isin, name=nome, provider=self.display_name,
                           provider_key=isin, product_page_url=payload.get("url"),
                           replication=replica_dal_nome(nome))

    def scarica_dal_sito(self, meta: ETFMetadata, lingua: str = "it") -> dict | None:
        isin = meta.isin.upper()
        return {
            "url": CONSTITUENT_URL.format(isin=isin),
            "pagina": PRODUCT_PAGE.format(locale=LOCALE_PAGINA.get(lingua, "en-gb"), isin=isin),
            "file": NOME_FILE.format(isin=isin),
            "istruzioni": N_("Il pulsante apre nel browser il file delle posizioni di Xtrackers "
                             "(lo stesso del link «Download full securities list» della "
                             "pagina dell'ETF): il browser lo salva nella cartella Download e "
                             "il programma lo trova da solo."),
        }

    # ---------------------------------------------------- niente download
    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        raise SoloImportManuale(MOTIVO + " " + COME_AGGIORNARE_CON_IL_BROWSER)

    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        raise SoloImportManuale(MOTIVO + " " + COME_AGGIORNARE_CON_IL_BROWSER)

    def profilo(self, meta: ETFMetadata):
        """La scheda del prodotto è sotto /api/ (vietato): nessun profilo automatico."""
        return None

    def ripartizione_pubblicata(self, meta: ETFMetadata, *, refresh=False):
        """La ripartizione era nella scheda JSON (/api/, vietato): non disponibile."""
        return None

    # --------------------------------------------------- file dell'utente
    def parse_workbook(self, meta: ETFMetadata, content: bytes) -> HoldingsSnapshot:
        """Legge il file XLSX delle posizioni scaricato dal sito DWS."""
        try:
            rows, sheet = read_sheet_rows(content)
        except Exception as exc:
            raise ProviderError(N_("XLSX Xtrackers non leggibile: {errore}").format(
                errore=exc)) from exc
        return self.parse_rows(meta, rows, sheet)

    def parse_rows(self, meta: ETFMetadata, rows: list[list],
                   sheet: str | None = None) -> HoldingsSnapshot:
        hr = find_header_row(rows, _HEADER_KEYS)
        if hr is None:
            raise ProviderError(N_("XLSX Xtrackers: riga di intestazione non trovata "
                                   "(Name / ISIN / Weighting)."))
        hmap = header_map(rows[hr])
        i_name = col(hmap, "name")
        i_isin = col(hmap, "isin")
        i_ctry = col(hmap, "country")
        i_ccy = col(hmap, "currency")
        i_exch = col(hmap, "exchange")
        i_type = col(hmap, "type of security", "type")
        i_sect = col(hmap, "industry classification", "sector")
        i_wt = col(hmap, "weighting", "weight")
        # Dalla 1.4.0: negli ETF obbligazionari il file ha anche la colonna
        # "Rating" (scala Moody's: "Aa3", "Baa2", "-" se assente). MISURATO il
        # 28/10/2026 su LU0290355717: 397 righe con rating su 561. Non ci sono
        # scadenza ne' cedola.
        i_rating = col(hmap, "rating")
        if i_name is None or i_wt is None:
            raise ProviderError(N_("XLSX Xtrackers: colonne Name/Weighting mancanti."))

        def g(row, idx):
            return row[idx] if idx is not None and idx < len(row) else None

        raw = []
        missing_weights = []
        for row in rows[hr + 1:]:
            if not any(c not in (None, "") for c in row):
                continue
            name = g(row, i_name)
            w = parse_number(g(row, i_wt))
            if name and w is None:
                missing_weights.append(str(name))
            if not name or w is None:
                continue
            raw.append((row, str(name).strip(), w))
        if not raw:
            raise ProviderError(N_("XLSX Xtrackers senza righe utilizzabili."))

        weights, unit_notes = apply_weight_unit([w for _, _, w in raw], WEIGHT_UNIT)
        holdings: list[Holding] = []
        for (row, name, _), w in zip(raw, weights):
            sec_raw = g(row, i_sect)
            cty_raw = g(row, i_ctry)
            sec_n = normalize_sector(sec_raw)
            cty_n = normalize_country(cty_raw)
            sid = str(g(row, i_isin) or "").strip().upper() or None
            tipo_fonte = g(row, i_type)
            tipo = classify_asset_type(tipo_fonte, name=name)
            holdings.append(Holding(
                etf_isin=meta.isin, name=name, weight=float(w or 0.0),
                security_isin=sid if is_valid_isin(sid) else None,
                exchange=(str(g(row, i_exch)).strip() if g(row, i_exch) else None),
                country_raw=str(cty_raw) if cty_raw else None, country_normalized=cty_n,
                sector_raw=str(sec_raw) if sec_raw else None, sector_normalized=sec_n,
                asset_type=tipo,
                currency=(str(g(row, i_ccy)).strip() if g(row, i_ccy) else None),
                country_origin=DataOrigin.NORMALIZED if cty_n else (
                    DataOrigin.PROVIDER if cty_raw else DataOrigin.MISSING),
                sector_origin=DataOrigin.NORMALIZED if sec_n else (
                    DataOrigin.PROVIDER if sec_raw else DataOrigin.MISSING),
            ))
            if tipo == AssetType.BOND:
                # "Government Bond" dice gia' la categoria; "Bond" no: in quel
                # caso decide il settore, se la fonte lo scrive ("unknown" no).
                categoria = normalize_bond_sector(tipo_fonte, paese_raw=cty_raw)
                if categoria is None and sec_raw and str(sec_raw).lower() != "unknown":
                    categoria = normalize_bond_sector(sec_raw, paese_raw=cty_raw)
                rating = g(row, i_rating)
                imposta_dati_obbligazione(
                    holdings[-1], categoria=categoria,
                    rating=(str(rating).strip() if rating and normalize_rating(str(rating))
                            else None))
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=None)
        snap.warnings.extend(unit_notes)
        if missing_weights:
            snap.warnings.append(N_("Righe senza peso utilizzabile escluse: {righe}").format(
                righe="; ".join(missing_weights)))
        snap.foglio = sheet
        return snap


def data_esportazione(foglio: str | None) -> date | None:
    """Data di esportazione scritta nel nome del foglio ("2026-09-12"), se c'è."""
    if not foglio or not re.fullmatch(r"\s*\d{4}-\d{2}-\d{2}\s*", str(foglio)):
        return None
    return parse_date(str(foglio).strip())
