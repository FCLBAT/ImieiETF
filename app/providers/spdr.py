"""SPDR / State Street Global Advisors (SSGA).

FONTI VERIFICATE REALMENTE IL 2026-09-12:

1. Indice prodotti (ISIN -> chiave file), GET, JSON:
   https://www.ssga.com/bin/v1/ssmp/fund/fundfinder
       ?country=uk&language=en_gb&role=intermediary&product=&ui=fund-finder
   -> data.funds["uk-etfs"].datas[] con 176 ETF UCITS:
      fundName, fundTicker, fundUri, fundFilter (es. "SPYL-GY"), domicile,
      keywords (stringa che CONTIENE l'ISIN, es. "... , IE000XZSV718, Core").

2. Holdings complete (PRIMARY), GET, XLSX:
   https://www.ssga.com/library-content/products/fund-data/etfs/emea/
       holdings-daily-emea-en-{fundFilter minuscolo}.xlsx
   Test reale su spyl-gy: 58.173 byte, XLSX valido.
   Il file contiene in testa le coppie chiave/valore:
      Fund Name: / ISIN: / Ticker Symbol: / Holdings As Of: (es. 10-Sep-2026)
   e poi le colonne: ISIN, SEDOL, Security Name, Currency, Number of Shares,
   Percent of Fund, Trade Country Name, Local Price, Sector Classification,
   Industry Classification, Base Market Value.

   L'ISIN del fondo è scritto DENTRO il file: viene usato per verificare che
   il file scaricato corrisponda davvero all'ETF richiesto.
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
    AssetType, DataOrigin, ETFMetadata, Holding, HoldingsSnapshot, ReplicationMethod,
    SourceType,
)
from app.providers.base import (
    ETFProvider, NotSupported, ProviderError, SourceCandidate, imposta_dati_obbligazione,
    segna_catalogo_completo,
)
from app.utils.parsing import (
    WeightUnit, apply_weight_unit, classify_asset_type, is_valid_isin, parse_date,
    parse_number,
)
from app.utils.xlsxread import col, find_header_row, header_map, key_value_above, read_sheet_rows

log = logging.getLogger(__name__)

FUNDFINDER_BASE = "https://www.ssga.com/bin/v1/ssmp/fund/fundfinder"
#: Dalla 1.6.0. MISURATO IL 22/11/2026: con il profilo "intermediary" del sito
#: inglese (l'unico usato fino alla 1.5.0) il fund finder risponde "success"
#: con un elenco VUOTO: nessun nuovo ETF SPDR veniva piu' riconosciuto. Oggi
#: rispondono il profilo "institutional" del sito inglese (sezione "uk-etfs",
#: 179 ETF UCITS) e il profilo "intermediary" del sito italiano (sezione "etfs",
#: 179 ETF UCITS). Si provano in quest'ordine e si uniscono: la pagina inglese
#: resta la prima scelta perche' e' quella che i lettori delle pagine conoscono.
FUNDFINDER_VARIANTI = (
    "?country=uk&language=en_gb&role=institutional&product=&ui=fund-finder",
    "?country=it&language=it&role=intermediary&product=&ui=fund-finder",
    "?country=uk&language=en_gb&role=intermediary&product=&ui=fund-finder",
)
FUNDFINDER_URL = FUNDFINDER_BASE + FUNDFINDER_VARIANTI[0]
#: Sezioni del fund finder che contengono ETF UCITS. Le altre ("mf" fondi
#: comuni, "cash" fondi monetari, "us-etfs" ETF statunitensi non UCITS,
#: "strategies" mandati) NON sono ETF di questo perimetro e non vanno indicizzate.
SEZIONI_ETF_UCITS = {"etfs", "uk-etfs"}
HOLDINGS_URL = (
    "https://www.ssga.com/library-content/products/fund-data/etfs/emea/"
    "holdings-daily-emea-en-{key}.xlsx"
)
INDEX_MAX_AGE_HOURS = 24.0
_ISIN_RE = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b")
_HEADER_KEYS = ["isin", "security name", "percent of fund"]
#: Dalla 1.6.0. MISURATO IL 22/11/2026: sei ETF SPDR pubblicano il file con
#: un'ALTRA intestazione, "Name / Identifier / Weight", e fino alla 1.5.0
#: risultavano "intestazione non trovata":
#:   - ETF su materie prime a swap (IE0004HE5624, IE0006HIE7H2, IE000M8NCUC9):
#:     Name, Ticker, Identifier (codice CUSIP o interno, NON un ISIN), SEDOL,
#:     Weight, MARKET VALUE, Notional Value, Sector, Shares Held, Local Currency.
#:     Le righe sono i titoli DETENUTI (buoni del Tesoro USA, carta commerciale,
#:     fondo monetario, liquidita' a garanzia degli swap) e lo swap stesso
#:     ("TRS USD ..."): NON sono l'esposizione alle materie prime.
#:   - ETF su CLO (IE000NAFAKL6, IE000Q8ZHWI1, IE000VU9AUN9): Name, Identifier
#:     (ISIN), FIGI, Weight, Coupon, Maturity, Par Value, Market Value.
#: Nel secondo layout "Identifier" e' usato come ISIN solo se lo e' davvero
#: (cifra di controllo); un trattino "-" vale come cella vuota.
_HEADER_KEYS_ALT = ["name", "identifier", "weight"]
#: Righe di valuta nei file del secondo layout: codice interno "999" + valuta
#: (es. 999USDZ92 "US DOLLAR", 999EURZ94 "EURO CURRENCY").
_CODICE_VALUTA = re.compile(r"^999[A-Z]{3}")
#: Strumenti del mercato monetario nello stesso layout: il nome finisce con la
#: scadenza "MM/AA" seguita da "ZCP" (carta commerciale a sconto) o dalla
#: cedola (es. "SWEDBANK AB 12/26 ZCP", "KINGDOM OF BELGIUM 12/26 0").
_TITOLO_MONETARIO = re.compile(r"\b\d{2}/\d{2}\s+(ZCP|\d+(\.\d+)?)\s*$", re.I)

#: Unita' dei pesi DICHIARATA (requisito #40), non dedotta dai dati.
#: Verificata su file reali: la colonna "Weight" dell'XLSX holdings-daily e' in
#: percentuale (5 ETF provati il 13/09/2026, somma pesi 100,0000%; la prima
#: posizione di IE000XZSV718 vale 7,5).
WEIGHT_UNIT = WeightUnit.PERCENT


def righe_fund_finder(data: dict) -> list[dict]:
    """Voci del catalogo (una per ISIN) dalle sole sezioni con ETF UCITS.

    Ogni voce porta l'ISIN trovato nelle parole chiave ufficiali della scheda,
    la chiave del file delle posizioni ("fundFilter") e l'indirizzo della
    pagina. Un ISIN non valido (cifra di controllo) viene scartato.
    """
    funds = ((data or {}).get("data") or {}).get("funds") or {}
    rows: list[dict] = []
    if not isinstance(funds, dict):
        return rows
    for bucket, payload in funds.items():
        if bucket not in SEZIONI_ETF_UCITS or not isinstance(payload, dict):
            continue
        datas = payload.get("datas")
        if not isinstance(datas, list):
            continue
        for f in datas:
            if not isinstance(f, dict):
                continue
            kw = str(f.get("keywords") or "")
            file_key = str(f.get("fundFilter") or "").strip().lower()
            if not file_key:
                continue
            for isin in sorted(set(_ISIN_RE.findall(kw.upper()))):
                if not is_valid_isin(isin):
                    continue
                rows.append({
                    "isin": isin,
                    "provider_key": file_key,
                    "name": f.get("fundName"),
                    "ticker": (f.get("fundTicker") or "").replace("^", "").strip(),
                    "payload": {
                        "fundUri": f.get("fundUri"),
                        "domicile": f.get("domicile"),
                        "bucket": bucket,
                        "primaryExchange": f.get("primaryExchange"),
                        "ter": (f.get("ter") or [None, None])[1]
                        if isinstance(f.get("ter"), list) else f.get("ter"),
                    },
                })
    return rows


class SPDRProvider(ETFProvider):
    key = "spdr"
    display_name = "SPDR / State Street"
    verified = True
    verification_note = N_(
        "Fund finder JSON + XLSX holdings giornaliero verificati su dati live. "
        "Il file XLSX contiene l'ISIN del fondo e la data 'Holdings As Of'."
    )

    # ------------------------------------------------------------- indice
    def _ensure_index(self, force: bool = False) -> None:
        if self.store is None:
            return
        age = self.store.provider_index_age_hours(self.key)
        if not force and age is not None and age < INDEX_MAX_AGE_HOURS:
            return
        rows: list[dict] = []
        visti: set[str] = set()
        errori: list[str] = []
        for variante in FUNDFINDER_VARIANTI:
            try:
                resp = self.http.get(FUNDFINDER_BASE + variante, expect="json")
                data = json.loads(resp.text)
            except Exception as exc:                     # noqa: BLE001
                errori.append(f"{variante}: {exc}")
                continue
            rows.extend(r for r in righe_fund_finder(data) if r["isin"] not in visti)
            visti.update(r["isin"] for r in rows)
        if rows:
            self.store.save_provider_index(self.key, rows)
            log.info("Indice SPDR aggiornato: %d share class", len(rows))
            if not errori:
                # dalla 1.10.0: tutte le sezioni del fund finder lette, vedi analytics/chiusure.py
                segna_catalogo_completo(self.store, self.key, len(rows))
        else:
            # Prima un elenco vuoto passava in silenzio: l'ETF risultava poi
            # "non riconosciuto da nessun emittente" senza che si capisse perche'.
            log.warning("Indice SPDR vuoto: il fund finder non ha restituito ETF UCITS (%s).",
                        "; ".join(errori) or "risposte senza ETF")
            if age is None:
                raise ProviderError(
                    N_("Il catalogo SPDR (fund finder) non restituisce ETF UCITS."))

    # ------------------------------------------------------------ resolve
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        isin = isin.strip().upper()
        try:
            self._ensure_index()
        except Exception as exc:
            log.warning("Indice SPDR non aggiornato: %s", exc)
        rec = self.store.lookup_provider_index(isin, self.key) if self.store else None
        if rec is None and hint:
            rec = {"provider_key": hint.strip().lower(), "name": None,
                   "ticker": None, "payload": {}}
        if rec is None:
            return None
        pl = rec.get("payload") or {}
        uri = pl.get("fundUri")
        return ETFMetadata(
            isin=isin, name=rec.get("name"), provider=self.display_name,
            provider_key=rec.get("provider_key"), ticker=rec.get("ticker"),
            domicile=pl.get("domicile"),
            product_page_url=("https://www.ssga.com" + uri) if uri and uri.startswith("/") else uri,
            ter=parse_number(pl.get("ter")),
            replication=ReplicationMethod.UNKNOWN,
        )

    # ---------------------------------------------------------- discovery
    # ------------------------------------------- ripartizione pubblicata
    def ripartizione_pubblicata(self, meta: ETFMetadata):
        from app.emittente.pagina_spdr import leggi as leggi_pagina

        url = meta.product_page_url
        if not url:
            return None
        resp = self.pagina(url)
        if not resp.text:
            return None
        return leggi_pagina(resp.text, meta.isin, resp.url or url)

    def profilo(self, meta: ETFMetadata):
        """Obiettivo e caratteristiche dalla pagina di prodotto (stessa delle ripartizioni).

        La pagina è accettata solo se contiene l'ISIN del fondo.
        """
        from app.emittente.profilo import da_pagina_spdr

        url = meta.product_page_url
        if not url:
            return None
        resp = self.pagina(url)
        testo = resp.text or ""
        if meta.isin.upper() not in testo.upper():
            return None
        prof = da_pagina_spdr(testo, meta.isin, resp.url or url)
        prof.nome = meta.name
        return None if prof.vuoto else prof

    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        if not meta.provider_key:
            raise NotSupported(N_("Chiave file SPDR non risolta per questo ISIN."))
        return [SourceCandidate(HOLDINGS_URL.format(key=meta.provider_key),
                                SourceType.OFFICIAL_FILE,
                                N_("XLSX ufficiale holdings-daily-emea"), "primary")]

    # -------------------------------------------------------------- fetch
    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        resp = self.http.get(cand.url, expect="xlsx")
        raw_path = None
        if self.store is not None:
            raw_path = self.store.save_raw(meta.isin, self.key, None, resp.content, "xlsx")
        snap = self.parse_workbook(meta, resp.content)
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
                                                resp.content, "xlsx")
        return snap

    def parse_workbook(self, meta: ETFMetadata, content: bytes) -> HoldingsSnapshot:
        try:
            rows, _sheet = read_sheet_rows(content)
        except Exception as exc:
            raise ProviderError(N_("XLSX SPDR non leggibile: {errore}").format(
                errore=exc)) from exc
        hr = find_header_row(rows, _HEADER_KEYS)
        layout_alternativo = False
        if hr is None:
            hr = find_header_row(rows, _HEADER_KEYS_ALT)
            layout_alternativo = hr is not None
        if hr is None:
            raise ProviderError(N_("XLSX SPDR: riga di intestazione non trovata "
                                   "(ISIN / Security Name / Percent of Fund, oppure "
                                   "Name / Identifier / Weight)."))
        kv = key_value_above(rows, hr)
        hdate = parse_date(kv.get("holdings as of"))
        file_isin = str(kv.get("isin") or "").strip().upper() or None
        fund_name = kv.get("fund name")

        hmap = header_map(rows[hr])
        i_isin = col(hmap, "isin")
        if i_isin is None and layout_alternativo:
            i_isin = col(hmap, "identifier")
        i_sedol = col(hmap, "sedol")
        i_name = col(hmap, "security name", "name")
        i_ccy = col(hmap, "currency")
        i_sh = col(hmap, "number of shares", "shares")
        i_wt = col(hmap, "percent of fund", "weight")
        i_ctry = col(hmap, "trade country name", "country")
        i_sect = col(hmap, "sector classification", "sector")
        i_ind = col(hmap, "industry classification", "industry")
        i_mv = col(hmap, "base market value", "market value")
        # Dalla 1.4.0, ETF obbligazionari. MISURATO il 28/10/2026 su tre ETF
        # SPDR a reddito fisso (IE00B6YX5F63, IE00BC7GZW19, IE00BYSZ5V04): il
        # file ha un'altra forma, con "Maturity Date", "Interest Rate" (la
        # cedola), "Currency Local" e "Country of Issue", e NON ha le colonne
        # di settore. Fino alla 1.3.3 le obbligazioni societarie, che nel nome
        # non hanno parole come "GOVT", risultavano AZIONI (1.598 righe su
        # 1.624 di IE00BC7GZW19): ora la forma del file decide il tipo.
        i_mat = col(hmap, "maturity date", "maturity")
        i_cpn = col(hmap, "interest rate", "coupon")
        if i_ccy is None:
            i_ccy = col(hmap, "currency local")
        if i_ctry is None:
            i_ctry = col(hmap, "country of issue")
        file_obbligazionario = i_mat is not None
        if i_name is None or i_wt is None:
            raise ProviderError(
                N_("XLSX SPDR: colonne Security Name / Percent of Fund mancanti."))

        def g(row, idx):
            v = row[idx] if idx is not None and idx < len(row) else None
            # "-" e' il modo in cui SPDR scrive una cella vuota
            return None if isinstance(v, str) and v.strip() == "-" else v

        raw = []
        for row in rows[hr + 1:]:
            name = g(row, i_name)
            w = parse_number(g(row, i_wt))
            if not name or w is None:
                continue
            raw.append((row, str(name).strip(), w))
        if not raw:
            raise ProviderError(N_("XLSX SPDR senza righe utilizzabili."))

        weights, unit_notes = apply_weight_unit([w for _, _, w in raw], WEIGHT_UNIT)
        holdings: list[Holding] = []
        for (row, name, _), w in zip(raw, weights):
            sec_raw = g(row, i_sect)
            cty_raw = g(row, i_ctry)
            sec_n = normalize_sector(sec_raw)
            cty_n = normalize_country(cty_raw)
            sid = str(g(row, i_isin) or "").strip().upper() or None
            if layout_alternativo and not file_obbligazionario:
                # Nessuna deduzione "ha un ISIN, quindi e' un'azione": in questo
                # layout le righe sono buoni del Tesoro, carta commerciale,
                # liquidita' e swap. Azione solo se il file da' anche il settore.
                tipo = classify_asset_type(None, name=name)
                if tipo == AssetType.UNKNOWN and sid and _CODICE_VALUTA.match(sid):
                    tipo = AssetType.CASH
                elif tipo == AssetType.UNKNOWN and _TITOLO_MONETARIO.search(name):
                    tipo = AssetType.BOND
                elif tipo == AssetType.UNKNOWN and is_valid_isin(sid) and sec_n:
                    tipo = AssetType.EQUITY
            elif file_obbligazionario:
                scadenza = parse_date(g(row, i_mat))
                if scadenza is not None and is_valid_isin(sid):
                    tipo = AssetType.BOND
                else:
                    # righe senza scadenza: liquidita' ("Cash_EUR"), future, fondi
                    tipo = classify_asset_type(None, name=name)
                    if tipo == AssetType.UNKNOWN and is_valid_isin(sid):
                        tipo = AssetType.BOND
            else:
                tipo = classify_asset_type(g(row, i_ind), name=name)
                if tipo == AssetType.UNKNOWN:
                    tipo = classify_asset_type("Equity" if sid else None, name=name)
            holdings.append(Holding(
                etf_isin=meta.isin, name=name, weight=float(w or 0.0),
                security_isin=sid if is_valid_isin(sid) else None,
                sedol=(str(g(row, i_sedol)).strip() if g(row, i_sedol)
                       and str(g(row, i_sedol)).strip() not in ("-", "") else None),
                country_raw=str(cty_raw) if cty_raw else None, country_normalized=cty_n,
                sector_raw=str(sec_raw) if sec_raw else None, sector_normalized=sec_n,
                asset_type=tipo,
                currency=(str(g(row, i_ccy)).strip() if g(row, i_ccy) else None),
                shares=parse_number(g(row, i_sh)),
                market_value=parse_number(g(row, i_mv)),
                country_origin=DataOrigin.NORMALIZED if cty_n else (
                    DataOrigin.PROVIDER if cty_raw else DataOrigin.MISSING),
                sector_origin=DataOrigin.NORMALIZED if sec_n else (
                    DataOrigin.PROVIDER if sec_raw else DataOrigin.MISSING),
            ))
            if tipo == AssetType.BOND and file_obbligazionario:
                imposta_dati_obbligazione(holdings[-1], scadenza=parse_date(g(row, i_mat)),
                                          cedola=parse_number(g(row, i_cpn)))

        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        snap.warnings.extend(unit_notes)
        if file_isin and file_isin != meta.isin.upper():
            raise ProviderError(
                N_("Il file scaricato riguarda l'ETF {trovato}, non {isin}.").format(
                    trovato=file_isin, isin=meta.isin) + " "
                + N_("Mappatura ISIN -> file SPDR non affidabile: dataset scartato."))
        if fund_name and not meta.name:
            meta.name = str(fund_name)
        if hdate is None:
            snap.warnings.append(N_("Il file SPDR non espone la riga 'Holdings As Of'."))
        return snap
