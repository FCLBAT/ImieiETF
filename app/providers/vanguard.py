"""Vanguard (gamma UCITS europea).

FONTE VERIFICATA REALMENTE IL 2026-09-13 (richieste eseguite, non ipotizzate).

La pagina prodotto mostra solo 10 righe: NON è quella la fonte. Il sito usa un
endpoint GraphQL interno che espone le holdings COMPLETE con paginazione.

  POST https://www.vanguard.co.uk/gpx/graphql
  Header OBBLIGATORIO: X-Consumer-ID: uk2
     (senza -> HTTP 400 "x-consumer-id must be provided";
      il valore è quello dichiarato nel bundle del sito:
      environment = {..., projectId:"uk-ui", consumerId:"uk2", ...})
  L'introspection è disabilitata lato Apollo: le query sono state ricostruite
  dal bundle JS del sito, non inventate.

  --- Holdings -----------------------------------------------------------
  query FundsHoldingsQuery($portIds:[String!], $securityTypes:[String!],
                           $lastItemKey:String) {
    funds(portIds:$portIds){ profile{ fundFullName fundCurrency
                                      primarySectorEquityClassification } }
    borHoldings(portIds:$portIds){
      holdings(limit:1500, securityTypes:$securityTypes, lastItemKey:$lastItemKey){
        items{ issuerName securityLongDescription gicsSectorDescription
               icbSectorDescription icbIndustryDescription marketValuePercentage
               sedol1 quantity ticker securityType finalMaturity effectiveDate
               marketValueBaseCurrency bloombergIsoCountry couponRate }
        totalHoldings lastItemKey } } }

  Misurato su portId 9679 (Vanguard FTSE All-World UCITS ETF USD Acc,
  ISIN IE00BK5BQT80): totalHoldings = 4285, 1500 righe per pagina,
  lastItemKey restituito per la pagina successiva.

  --- Indice ISIN -> portId ---------------------------------------------
  query($portIds:[String!]){ funds(portIds:$portIds){ portId profile{
        fundFullName polarisPdtTypeIndicator assetClassificationLevel1
        fundCurrency marketOfDomicile identifiers(altIds:["ISIN"]){altIdValue} } } }
  `funds(portIds:null)` restituisce HTTP 500: serve una lista esplicita.
  I portId sono interi sequenziali; sweep misurato: 101 id in 371 ms.
  L'indice viene costruito UNA VOLTA e messo in cache (nessun bombardamento).

ATTENZIONE - due limiti reali, dichiarati e mai mascherati:
  1. I dati Vanguard sono MENSILI: effectiveDate misurata = 2026-07-31 a fronte
     di una verifica del 2026-09-13. Il programma mostra la data reale.
  2. Le holdings NON contengono l'ISIN del titolo. L'identificatore forte
     disponibile è il SEDOL (sedol1), che viene usato per la deduplicazione.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime

from app.analytics.normalization import normalize_bond_sector, normalize_country, normalize_sector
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
from app.utils.parsing import classify_asset_type, parse_date, parse_number

log = logging.getLogger(__name__)

GRAPHQL_URL = "https://www.vanguard.co.uk/gpx/graphql"
CONSUMER_ID = "uk2"

#: Intervallo di portId da scandire per costruire l'indice ISIN -> portId.
#: Misurato sul sito: i prodotti osservati stanno fra 8617 e 9700 circa.
#: Il margine serve a coprire i prodotti futuri senza dover rincorrere il sito.
PORTID_MIN = 8000
PORTID_MAX = 10999
PORTID_CHUNK = 250

INDEX_MAX_AGE_HOURS = 24.0
PAGE_LIMIT = 1500
MAX_PAGES = 40          # 60.000 righe: limite di sicurezza contro loop infiniti

HOLDINGS_QUERY = """
query FundsHoldingsQuery($portIds: [String!], $securityTypes: [String!], $lastItemKey: String) {
  funds(portIds: $portIds) {
    profile { fundFullName fundCurrency primarySectorEquityClassification }
  }
  borHoldings(portIds: $portIds) {
    holdings(limit: %d, securityTypes: $securityTypes, lastItemKey: $lastItemKey) {
      items {
        issuerName securityLongDescription gicsSectorDescription
        icbSectorDescription icbIndustryDescription marketValuePercentage
        sedol1 quantity ticker securityType finalMaturity effectiveDate
        marketValueBaseCurrency bloombergIsoCountry couponRate
      }
      totalHoldings
      lastItemKey
    }
  }
}
""" % PAGE_LIMIT

CATALOG_QUERY = """
query($portIds: [String!]) {
  funds(portIds: $portIds) {
    portId
    profile {
      fundFullName shareClassName polarisPdtTypeIndicator
      assetClassificationLevel1 fundCurrency marketOfDomicile
      identifiers(altIds: ["ISIN", "Ticker", "Bloomberg"]) { altId altIdValue }
    }
  }
}
"""


#: securityType di Vanguard -> tipo di strumento.
#: Valori misurati su IE00BK5BQY34 il 16/09/2026 (446 righe):
#:   EQ.STOCK 98,49%  EQ.REIT 0,36%  EQ.PREF 0,32%  EQ.DRCPT 0,25%
#:   DE.IND 0,36% (future su indice: STOXX EUROPE 600, EURO STOXX 50)
#:   CRNY 0,21% (valuta: Euro, Norwegian Krone)   CT.FOREX 0,0001% (forward)
#: Prima di questa tabella tutto cio' che non conteneva la parola "stock"
#: restava "tipo ignoto": i future su indice finivano fra le AZIENDE e nel
#: paese dell'exchange (Germania, per Eurex). Bug segnalato dall'utente e
#: verificato riga per riga.
SECURITY_TYPES = {
    "EQ.STOCK": AssetType.EQUITY,
    "EQ.REIT": AssetType.EQUITY,
    "EQ.PREF": AssetType.EQUITY,
    "EQ.DRCPT": AssetType.EQUITY,
    "EQ.UNIT": AssetType.EQUITY,
    "DE.IND": AssetType.FUTURE,
    "DE.EQ": AssetType.FUTURE,
    "CT.FOREX": AssetType.FUTURE,
    "CRNY": AssetType.CASH,
    "CASH": AssetType.CASH,
    # Dalla 1.4.0, ETF obbligazionari. MISURATO il 28/10/2026 su tre ETF
    # Vanguard a reddito fisso (17.952 righe): FI.CORP 12.553, FI.NONUS_GOV
    # 2.923, FI.MBS 1.704, FI.US_GOV 321, FI.MUNI 136, FI.ABS 3 sono
    # obbligazioni; CT.FOREX 224 e CT.SPOT 50 sono contratti su valute
    # (copertura del cambio), DE.COMM 7 future su titoli di Stato. Prima tutti
    # i codici FI.* restavano "tipo ignoto" (11.525 righe su 13.803 del
    # Global Aggregate).
    "FI.CORP": AssetType.BOND,
    "FI.NONUS_GOV": AssetType.BOND,
    "FI.US_GOV": AssetType.BOND,
    "FI.MBS": AssetType.BOND,
    "FI.ABS": AssetType.BOND,
    "FI.CMBS": AssetType.BOND,
    "FI.MUNI": AssetType.BOND,
    "FI.AGENCY": AssetType.BOND,
    "CT.SPOT": AssetType.FUTURE,
    "DE.COMM": AssetType.FUTURE,
    "DE.FI": AssetType.FUTURE,
}


class VanguardProvider(ETFProvider):
    key = "vanguard"
    display_name = "Vanguard"
    verified = True
    verification_note = N_(
        "GraphQL ufficiale borHoldings verificato su dati live: holdings complete "
        "con paginazione (4285 righe su IE00BK5BQT80). Dati mensili; le holdings "
        "non contengono l'ISIN del titolo, si usa il SEDOL."
    )

    # --------------------------------------------------------------- http
    def _gql(self, query: str, variables: dict) -> dict:
        resp = self.http.post(
            GRAPHQL_URL,
            json_body={"query": query, "variables": variables},
            headers={"Content-Type": "application/json",
                     "Accept": "application/json",
                     "X-Consumer-ID": CONSUMER_ID},
            expect="json",
        )
        try:
            data = json.loads(resp.text)
        except ValueError as exc:
            raise ProviderError(N_("Risposta Vanguard non JSON: {errore}").format(
                errore=exc)) from exc
        if data.get("errors"):
            msg = str(data["errors"])[:300]
            raise ProviderError(N_("GraphQL Vanguard ha restituito errori: {errori}").format(
                errori=msg))
        if "data" not in data:
            raise ProviderError(N_("Risposta GraphQL Vanguard senza campo 'data'."))
        return data["data"]

    # ------------------------------------------------------------- indice
    def _ensure_index(self, force: bool = False) -> None:
        if self.store is None:
            return
        age = self.store.index_built_age_hours(self.key)
        if not force and age is not None and age < INDEX_MAX_AGE_HOURS:
            return
        rows: list[dict] = []
        blocchi_mancanti = 0
        for start in range(PORTID_MIN, PORTID_MAX + 1, PORTID_CHUNK):
            ids = [str(i) for i in range(start, min(start + PORTID_CHUNK, PORTID_MAX + 1))]
            try:
                data = self._gql(CATALOG_QUERY, {"portIds": ids})
            except (ProviderError, Exception) as exc:
                log.warning("Blocco indice Vanguard %s-%s non recuperato: %s",
                            ids[0], ids[-1], exc)
                blocchi_mancanti += 1
                continue
            for f in data.get("funds") or []:
                prof = f.get("profile") or {}
                isin = None
                ticker = None
                for ident in prof.get("identifiers") or []:
                    if (ident.get("altId") or "").upper() == "ISIN" and ident.get("altIdValue"):
                        isin = str(ident["altIdValue"]).strip().upper()
                    elif (ident.get("altId") or "").upper() == "TICKER":
                        ticker = ident.get("altIdValue")
                if not isin:
                    continue
                rows.append({
                    "isin": isin,
                    "provider_key": str(f.get("portId")),
                    "name": prof.get("fundFullName"),
                    "ticker": ticker,
                    "payload": {
                        "currency": prof.get("fundCurrency"),
                        "domicile": prof.get("marketOfDomicile"),
                        "asset_class": prof.get("assetClassificationLevel1"),
                        "share_class": prof.get("shareClassName"),
                        "product_type": prof.get("polarisPdtTypeIndicator"),
                    },
                })
        if rows:
            self.store.save_provider_index(self.key, rows)
            self.store.mark_index_built(self.key)
            if not blocchi_mancanti:
                # dalla 1.10.0: tutti i blocchi letti, vedi analytics/chiusure.py
                segna_catalogo_completo(self.store, self.key, len(rows))
            log.info("Indice Vanguard aggiornato: %d prodotti", len(rows))

    # ------------------------------------------------------------ resolve
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        isin = isin.strip().upper()
        try:
            self._ensure_index()
        except Exception as exc:          # pragma: no cover - difensivo
            log.warning("Indice Vanguard non aggiornato: %s", exc)

        entry = None
        if self.store is not None:
            entry = self.store.lookup_provider_index(isin, self.key)
        if entry is None and hint and hint.isdigit():
            entry = {"provider_key": hint, "name": None, "ticker": None, "payload": {}}
        if entry is None:
            return None

        payload = entry.get("payload") or {}
        return ETFMetadata(
            isin=isin,
            name=entry.get("name"),
            provider=self.display_name,
            provider_key=str(entry.get("provider_key")),
            ticker=entry.get("ticker"),
            share_class=payload.get("share_class"),
            currency=payload.get("currency"),
            domicile=payload.get("domicile"),
            asset_class=payload.get("asset_class"),
            # Vanguard non dichiara il metodo di replica in questo endpoint:
            # la gamma UCITS e' fisica, ma non lo diamo per scontato.
            replication=ReplicationMethod.UNKNOWN,
            product_page_url=None,
        )

    # ---------------------------------------------------------- discovery
    # ------------------------------------------- ripartizione pubblicata
    #: La pagina di prodotto e' resa dal server e contiene gia' la tabella
    #: "Market allocation" con le colonne Country | Region | Fund | Benchmark.
    #: VERIFICATO il 18/09/2026 sul portId 9679 (493.925 byte).
    #: Lo slug finale dell'URL non e' noto partendo dall'ISIN, quindi si
    #: provano le sezioni possibili e si ACCETTA SOLO se la pagina scaricata
    #: dimostra di essere quella giusta: deve contenere il portId. Meglio
    #: nessun confronto che il confronto con un altro fondo (requisito #26).
    #: L'ultimo pezzo dell'indirizzo e' il nome del fondo: il server lo ignora
    #: (MISURATO: .../equity/9679/x restituisce la pagina del FTSE All-World,
    #: 493.376 byte, con la tabella "Market allocation"), ma troncando
    #: l'indirizzo al portId risponde 404. Si usa quindi un segnaposto fisso.
    PAGINE_PRODOTTO = [
        "https://www.vanguard.co.uk/professional/product/etf/equity/{pid}/x",
        "https://www.vanguard.co.uk/professional/product/etf/bond/{pid}/x",
        "https://www.vanguard.co.uk/professional/product/etf/mixed-asset/{pid}/x",
    ]

    def ripartizione_pubblicata(self, meta: ETFMetadata):
        from app.emittente.pagina_vanguard import leggi as leggi_pagina

        pid = str(meta.provider_key or "").strip()
        if not pid:
            return None
        for modello in self.PAGINE_PRODOTTO:
            url = modello.format(pid=pid)
            try:
                resp = self.pagina(url)
            except Exception:                        # noqa: BLE001
                continue
            testo = resp.text or ""
            # prova che la pagina e' proprio quella del fondo cercato
            if not testo or pid not in testo:
                continue
            rip = leggi_pagina(testo, meta.isin, resp.url or url)
            if rip is not None:
                return rip
        return None

    def profilo(self, meta: ETFMetadata):
        """Obiettivo, dati del fondo e "Fundamentals" dalla pagina di prodotto.

        Stessa pagina delle ripartizioni (scaricata una volta), stessa prova
        d'identità: deve contenere il portId. Testi in inglese.
        """
        from app.emittente.profilo import da_pagina_vanguard

        pid = str(meta.provider_key or "").strip()
        if not pid:
            return None
        for modello in self.PAGINE_PRODOTTO:
            url = modello.format(pid=pid)
            try:
                resp = self.pagina(url)
            except Exception:                        # noqa: BLE001
                continue
            testo = resp.text or ""
            if not testo or pid not in testo:
                continue
            prof = da_pagina_vanguard(testo, meta.isin, resp.url or url)
            if not prof.vuoto:
                prof.nome = meta.name
                return prof
        return None

    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        if not meta.provider_key:
            raise NotSupported(N_("portId Vanguard non risolto per questo ISIN."))
        return [SourceCandidate(
            GRAPHQL_URL, SourceType.OFFICIAL_ENDPOINT,
            N_("GraphQL ufficiale borHoldings (paginato)"), "primary")]

    # -------------------------------------------------------------- fetch
    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        port_id = str(meta.provider_key)
        pages: list[dict] = []
        last_key = None
        declared_total = None
        profile = {}
        seen_keys: set[str] = set()

        for page_no in range(MAX_PAGES):
            data = self._gql(HOLDINGS_QUERY, {
                "portIds": [port_id], "securityTypes": None, "lastItemKey": last_key})
            funds = data.get("funds") or []
            if funds and not profile:
                profile = funds[0].get("profile") or {}
            bh = data.get("borHoldings") or []
            if not bh:
                raise ProviderError(
                    N_("Vanguard non restituisce holdings per portId {port_id}.").format(
                        port_id=port_id))
            block = bh[0].get("holdings") or {}
            items = block.get("items") or []
            if declared_total is None:
                declared_total = block.get("totalHoldings")
            pages.extend(items)
            last_key = block.get("lastItemKey")
            if not last_key or not items:
                break
            # protezione contro cursori che non avanzano (loop infinito)
            if last_key in seen_keys:
                log.warning("Cursore Vanguard ripetuto, interrompo la paginazione.")
                break
            seen_keys.add(last_key)
        else:
            log.warning("Raggiunto il limite di %d pagine per %s", MAX_PAGES, meta.isin)

        snap = self._build_snapshot(meta, pages, profile, declared_total)
        snap.source_url = cand.url
        snap.source_type = cand.source_type
        snap.method = cand.method
        snap.download_timestamp = datetime.now()
        payload = json.dumps({"portId": port_id, "items": pages}).encode("utf-8")
        # Impronta del contenuto, indipendente dall'ordine delle pagine: senza
        # di essa ogni aggiornamento risultava "contenuto cambiato" e salvava
        # una copia identica nel database (verificato il 25/10/2026).
        import hashlib
        canonico = json.dumps(sorted((json.dumps(it, sort_keys=True) for it in pages)),
                              ensure_ascii=False).encode("utf-8")
        snap.file_hash = "vanguard:" + hashlib.sha256(canonico).hexdigest()
        if self.store is not None:
            snap.raw_path = self.store.save_raw(meta.isin, self.key,
                                                snap.holdings_date, payload, "json")
        kind, notes = classify_basket(snap, meta.replication, benchmark_hint=meta.name)
        snap.basket_kind = kind
        snap.replication = meta.replication
        snap.warnings.extend(notes)
        return snap

    # -------------------------------------------------------------- parse
    def parse_payload(self, meta: ETFMetadata, text: str) -> HoldingsSnapshot:
        """Interpreta una risposta GraphQL già scaricata (usata dai test)."""
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ProviderError(N_("JSON Vanguard non interpretabile: {errore}").format(
                errore=exc)) from exc
        if data.get("errors"):
            raise ProviderError(f"GraphQL Vanguard: {str(data['errors'])[:250]}")
        payload = data.get("data") or data
        bh = payload.get("borHoldings") or []
        if not bh:
            raise ProviderError(N_("Risposta Vanguard senza borHoldings."))
        block = bh[0].get("holdings") or {}
        funds = payload.get("funds") or []
        profile = (funds[0].get("profile") if funds else {}) or {}
        return self._build_snapshot(meta, block.get("items") or [], profile,
                                    block.get("totalHoldings"))

    def _build_snapshot(self, meta: ETFMetadata, items: list[dict],
                        profile: dict, declared_total) -> HoldingsSnapshot:
        if not items:
            raise ProviderError(N_("Vanguard ha restituito zero holdings."))

        # Quale tassonomia settoriale usare.
        # Il programma aggrega sui settori GICS, e Vanguard pubblica per ogni
        # riga SIA gicsSectorDescription SIA icbSectorDescription. Si usa GICS:
        # e' gia' la tassonomia di destinazione, quindi non serve alcuna
        # interpretazione. L'ICB resta come ripiego se il GICS manca.
        # Misura del 16/09/2026 su IE00BK5BQY34: seguendo la dichiarazione del
        # fondo ("ICB Sectors") si usavano etichette ICB di sottosettore
        # ("Personal Goods", "Oil, Gas & Coal", ...) e il 40% del fondo restava
        # NON CLASSIFICATO; con GICS la copertura e' completa.
        # Conseguenza dichiarata: la ripartizione settoriale del programma non
        # coincide con quella della pagina Vanguard, che mostra ICB. Sono due
        # tassonomie diverse (ASML: GICS Information Technology, ICB Technology).

        holdings: list[Holding] = []
        hdate = None
        for it in items:
            w = parse_number(it.get("marketValuePercentage"))
            if w is None:
                continue
            if hdate is None:
                hdate = parse_date(it.get("effectiveDate"))
            sec_raw = (it.get("gicsSectorDescription")
                       or it.get("icbSectorDescription"))
            cty_raw = it.get("bloombergIsoCountry")
            sec_n = normalize_sector(sec_raw)
            cty_n = normalize_country(cty_raw)
            name = (it.get("securityLongDescription") or it.get("issuerName") or "").strip()
            sedol = (it.get("sedol1") or "").strip() or None
            tipo_fonte = str(it.get("securityType") or "").strip().upper()
            tipo = SECURITY_TYPES.get(tipo_fonte)
            if tipo is None and tipo_fonte.startswith("FI."):
                tipo = AssetType.BOND        # famiglia "Fixed Income" di Vanguard
            if tipo is None:
                tipo = classify_asset_type(it.get("securityType"), name=name)
            holdings.append(Holding(
                etf_isin=meta.isin,
                name=name,
                # VERIFICATO: marketValuePercentage e' gia' una PERCENTUALE
                # (NVDA = 4.443 su IE00BK5BQT80). Nessuna conversione.
                weight=float(w),
                security_isin=None,          # Vanguard non pubblica l'ISIN del titolo
                ticker=(it.get("ticker") or "").strip() or None,
                country_raw=cty_raw, country_normalized=cty_n,
                sector_raw=sec_raw, sector_normalized=sec_n,
                asset_type=tipo,
                currency=None,
                market_value=parse_number(it.get("marketValueBaseCurrency")),
                shares=parse_number(it.get("quantity")),
                sedol=sedol,
                country_origin=DataOrigin.NORMALIZED if cty_n else (
                    DataOrigin.PROVIDER if cty_raw else DataOrigin.MISSING),
                sector_origin=DataOrigin.NORMALIZED if sec_n else (
                    DataOrigin.PROVIDER if sec_raw else DataOrigin.MISSING),
            ))
            if tipo == AssetType.BOND:
                imposta_dati_obbligazione(
                    holdings[-1], scadenza=parse_date(it.get("finalMaturity")),
                    cedola=parse_number(it.get("couponRate")),
                    categoria=normalize_bond_sector(sec_raw, tipo=tipo_fonte,
                                                    paese_raw=cty_raw))

        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        if not meta.name and profile.get("fundFullName"):
            meta.name = profile["fundFullName"]
        if isinstance(declared_total, int) and declared_total != len(holdings):
            snap.warnings.append(
                N_("Il provider dichiara {dichiarate} holdings, ne sono state "
                   "interpretate {lette}.").format(dichiarate=declared_total,
                                                   lette=len(holdings)))
        snap.warnings.append(N_(
            "Vanguard non pubblica l'ISIN dei titoli in questo endpoint: la "
            "deduplicazione usa SEDOL e ticker."))
        return snap
