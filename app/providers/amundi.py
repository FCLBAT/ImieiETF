"""Amundi ETF (incluso l'ex gamma Lyxor).

FONTE VERIFICATA REALMENTE IL 2026-09-12:

  POST https://www.amundietf.nl/mapi/ProductAPI/getProductsData
  Content-Type: application/json

  Metadati:
    {"productIds":["<ISIN>"],
     "characteristics":["ISIN","SHARE_MARKETING_NAME","CURRENCY",
                        "FUND_REPLICATION_METHODOLOGY","FUND_DOMICILIATION_COUNTRY",
                        "MNEMO","ASSET_CLASS","FUND_ISSUER","SHARE_TYPE","TER"]}

  Holdings complete:
    {"productIds":["<ISIN>"],
     "composition":{"compositionFields":["date","type","bbg","isin","name","weight",
                                         "quantity","currency","sector","country",
                                         "countryOfRisk"]}}
    -> products[0].composition.compositionData[] con compositionCharacteristics
       {date, quantity, bbg, name, weight (frazione 0..1), currency, type,
        sector, isin, countryOfRisk}

  Un body vuoto {} restituisce l'intero universo prodotti (usato per l'indice ISIN).

  Test reali:
    IE000BI8OT95 (Amundi Core MSCI World, Direct(Physical)): 1254 holdings, somma 1.00000
    LU1681043599 (Amundi MSCI World Swap, Indirect(Swap Based)): 88 holdings
      -> paniere sostitutivo, NON esposizione economica all'indice.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta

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
from app.utils.parsing import (
    WeightUnit, apply_weight_unit, classify_asset_type, is_valid_isin, parse_date,
    parse_number,
)

#: VERIFICATO su dati reali: i pesi Amundi sono FRAZIONI 0..1
#: (ASML = 0.0434119 = 4,34% su LU0908500753). Dichiarato, non dedotto.
WEIGHT_UNIT = WeightUnit.FRACTION

log = logging.getLogger(__name__)

API_URL = "https://www.amundietf.nl/mapi/ProductAPI/getProductsData"

CHARACTERISTICS = [
    "ISIN", "SHARE_MARKETING_NAME", "CURRENCY", "FUND_REPLICATION_METHODOLOGY",
    "FUND_DOMICILIATION_COUNTRY", "MNEMO", "ASSET_CLASS", "FUND_ISSUER",
    "SHARE_TYPE", "TER",
]
COMPOSITION_FIELDS = [
    "date", "type", "bbg", "isin", "name", "weight", "quantity", "currency",
    "sector", "country", "countryOfRisk",
]

INDEX_MAX_AGE_HOURS = 24.0

#: Campo "type" della composizione Amundi -> tipo di strumento.
#: MISURATO il 28/10/2026 su quattro ETF obbligazionari Amundi (3.601 righe):
#: CORPORATE 3.096, GOVERNMENT 498, CASH 5, FUTURE 2. Fino alla 1.3.3
#: "CORPORATE" non era riconosciuto e 3.088 obbligazioni societarie di
#: LU1437018168 restavano di tipo ignoto.
TIPI_AMUNDI = {
    "GOVERNMENT": AssetType.BOND, "CORPORATE": AssetType.BOND,
    "SUPRANATIONAL": AssetType.BOND, "AGENCY": AssetType.BOND, "COVERED": AssetType.BOND,
    "BOND": AssetType.BOND, "CASH": AssetType.CASH, "FUTURE": AssetType.FUTURE,
}

#: Amundi non pubblica scadenza e cedola come campi separati: le scrive nel
#: nome del titolo, in un formato fisso misurato su 3.594 obbligazioni:
#:   "FRANCE OAT 2.5% 25May30"   -> cedola 2,5%, scadenza 25/05/2030
#:   "REPUBLIC OF I 6.68% 07Jul40"
#:   "AMAZON.COM IN 3.35% Mar32" -> solo mese e anno: la scadenza NON si legge
#:   "JPMORGAN CHAS VAR Mar30"   -> cedola variabile: non si legge
#: Si legge SOLO la forma completa giorno-mese-anno; il resto resta vuoto e
#: puo' essere completato per ISIN dai file di altri emittenti.
_NOME_OBBLIGAZIONE = re.compile(
    r"\s(?P<cedola>\d{1,2}(?:\.\d{1,4})?)%\s+(?P<g>\d{2})(?P<m>[A-Z][a-z]{2})(?P<a>\d{2})\b")
_MESI = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6, "Jul": 7, "Aug": 8,
         "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}


def scadenza_cedola_dal_nome(nome: str | None):
    """(scadenza, cedola) lette dal nome del titolo Amundi, oppure (None, None)."""
    from datetime import date
    m = _NOME_OBBLIGAZIONE.search(" " + (nome or ""))
    if not m:
        return None, None
    mese = _MESI.get(m.group("m"))
    if mese is None:
        return None, None
    try:
        scadenza = date(2000 + int(m.group("a")), mese, int(m.group("g")))
    except ValueError:
        return None, None
    return scadenza, float(m.group("cedola"))


def _replication(value: str | None) -> ReplicationMethod:
    if not value:
        return ReplicationMethod.UNKNOWN
    v = value.lower()
    # L'ordine conta: "ibrido" contiene spesso anche la parola "fisico"
    # ("physical and synthetic"), e chi arriva primo vince. La replica mista
    # va riconosciuta PRIMA di quella fisica, altrimenti un fondo per meta'
    # a swap verrebbe trattato come se fosse tutto in titoli reali.
    if "hybrid" in v or "ibrid" in v or ("physical" in v and "synthet" in v):
        return ReplicationMethod.HYBRID
    if "swap" in v or "indirect" in v or "synthet" in v:
        return ReplicationMethod.SYNTHETIC
    if "direct" in v or "physical" in v or "sampling" in v:
        return ReplicationMethod.PHYSICAL
    return ReplicationMethod.UNKNOWN


class AmundiProvider(ETFProvider):
    key = "amundi"
    display_name = "Amundi ETF"
    verified = True
    verification_note = N_(
        "API POST getProductsData verificata su dati live: metadati + composizione "
        "completa indirizzabili direttamente per ISIN, con metodo di replica."
    )

    def _post(self, body: dict) -> dict:
        resp = self.http.post(API_URL, json_body=body,
                              headers={"Content-Type": "application/json",
                                       "Accept": "application/json"},
                              expect="json")
        try:
            return json.loads(resp.text)
        except ValueError as exc:
            raise ProviderError(N_("Risposta Amundi non JSON: {errore}").format(
                errore=exc)) from exc

    # ------------------------------------------------------------- indice
    def _ensure_index(self, force: bool = False) -> None:
        if self.store is None:
            return
        age = self.store.index_built_age_hours(self.key)
        if not force and age is not None and age < INDEX_MAX_AGE_HOURS:
            return
        data = self._post({})
        rows = []
        for p in data.get("products", []):
            isin = str(p.get("productId") or "").strip().upper()
            if isin:
                rows.append({"isin": isin, "provider_key": isin, "name": None,
                             "ticker": None, "payload": {}})
        if rows:
            self.store.save_provider_index(self.key, rows)
            self.store.mark_index_built(self.key)
            # dalla 1.10.0: l'API restituisce l'universo completo, vedi analytics/chiusure.py
            segna_catalogo_completo(self.store, self.key, len(rows))
            log.info("Indice Amundi aggiornato: %d prodotti", len(rows))

    # ------------------------------------------------------------ resolve
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        isin = isin.strip().upper()
        try:
            self._ensure_index()
        except (ProviderError, Exception) as exc:
            log.warning("Indice Amundi non aggiornato: %s", exc)
        if self.store is not None and self.store.lookup_provider_index(isin, self.key) is None:
            # l'indice esiste ed e' aggiornato ma non contiene l'ISIN -> non e' Amundi
            if self.store.index_built_age_hours(self.key) is not None:
                return None
        data = self._post({"productIds": [isin], "characteristics": CHARACTERISTICS})
        products = data.get("products") or []
        if not products:
            return None
        ch = products[0].get("characteristics") or {}
        if not ch:
            return None
        return ETFMetadata(
            isin=isin,
            name=ch.get("SHARE_MARKETING_NAME"),
            provider=self.display_name,
            provider_key=isin,
            ticker=ch.get("MNEMO"),
            share_class=ch.get("SHARE_TYPE"),
            currency=ch.get("CURRENCY"),
            domicile=ch.get("FUND_DOMICILIATION_COUNTRY"),
            asset_class=ch.get("ASSET_CLASS"),
            replication=_replication(ch.get("FUND_REPLICATION_METHODOLOGY")),
            ter=parse_number(ch.get("TER")),
        )

    # ------------------------------------------------------------ profilo
    CARATTERISTICHE_PROFILO = CHARACTERISTICS + [
        "INVESTMENT_OBJECTIVE", "BENCHMARK_NAME", "DISTRIBUTION_POLICY", "FUND_AUM", "SRI",
        "NAV",
    ]

    def profilo(self, meta: ETFMetadata):
        """Obiettivo (in italiano), indice, proventi e patrimonio dall'API Amundi.

        VERIFICATO il 28/10/2026: INVESTMENT_OBJECTIVE è un elenco di testi con
        la lingua (DE, EN, ES, FR, IT, ...); BENCHMARK_NAME, DISTRIBUTION_POLICY
        e FUND_AUM sono testi e numeri semplici. Una sola richiesta per ETF.
        """
        from app.emittente.profilo import da_amundi
        data = self._post({"productIds": [meta.isin],
                           "characteristics": self.CARATTERISTICHE_PROFILO})
        for prod in data.get("products") or []:
            if str(prod.get("productId", "")).upper() == meta.isin.upper():
                prof = da_amundi(prod.get("characteristics") or {}, meta.isin, API_URL)
                return None if prof.vuoto else prof
        return None

    # ------------------------------------------- ripartizione pubblicata
    #: Il report mensile e' pubblicato con un percorso che contiene lingua,
    #: paese, tipo di investitore e la data di fine mese. VERIFICATO il
    #: 18/09/2026: per LU0908500753 il percorso ITA/ITA/RETAIL/ETF esiste per
    #: 20260831 e 20260731; per IE000BI8OT95 non esiste alcun report mensile
    #: in questo contesto (404 su tutte le varianti provate). Non si indovina:
    #: si prova, e se non c'e' si dichiara "non pubblicato".
    FACTSHEET_URL = ("https://www.amundietf.it/pdfDocuments/monthly-factsheet/"
                     "{isin}/ITA/ITA/RETAIL/ETF/{data}")
    FACTSHEET_MESI_INDIETRO = 3

    def ripartizione_pubblicata(self, meta: ETFMetadata):
        from datetime import date

        from app.emittente.factsheet_amundi import leggi as leggi_factsheet

        oggi = date.today()
        anno, mese = oggi.year, oggi.month
        for _ in range(self.FACTSHEET_MESI_INDIETRO):
            mese -= 1
            if mese == 0:
                mese, anno = 12, anno - 1
            # ultimo giorno del mese
            if mese == 12:
                fine = date(anno, 12, 31)
            else:
                fine = date(anno, mese + 1, 1) - timedelta(days=1)
            url = self.FACTSHEET_URL.format(isin=meta.isin, data=fine.strftime("%Y%m%d"))
            try:
                resp = self.http.get(url)
            except Exception:                        # noqa: BLE001
                continue
            if not resp.content or not resp.content.startswith(b"%PDF"):
                continue
            tmp = None
            if self.store is not None:
                tmp = self.store.save_raw(meta.isin, self.key + "-factsheet", fine,
                                          resp.content, "pdf")
            if tmp is not None:
                rip = leggi_factsheet(tmp, meta.isin, url)
            else:
                # "Conserva il file originale" disattivato nelle Impostazioni:
                # prima il report mensile non veniva letto affatto. Si legge da
                # un file temporaneo, cancellato subito dopo.
                rip = self._leggi_da_temporaneo(leggi_factsheet, resp.content, meta.isin, url)
            if rip is not None:
                return rip
        return None

    @staticmethod
    def _leggi_da_temporaneo(leggi_factsheet, contenuto: bytes, isin: str, url: str):
        import os
        import tempfile
        fd, percorso = tempfile.mkstemp(prefix="etfpa_", suffix=".pdf")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(contenuto)
            return leggi_factsheet(percorso, isin, url)
        finally:
            try:
                os.unlink(percorso)
            except OSError:
                pass

    # ---------------------------------------------------------- discovery
    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        if not meta.isin:
            raise NotSupported(N_("ISIN mancante."))
        return [SourceCandidate(API_URL, SourceType.OFFICIAL_ENDPOINT,
                                N_("API ufficiale getProductsData (composition)"), "primary")]

    # -------------------------------------------------------------- fetch
    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        body = {"productIds": [meta.isin],
                "composition": {"compositionFields": COMPOSITION_FIELDS}}
        resp = self.http.post(API_URL, json_body=body,
                              headers={"Content-Type": "application/json"}, expect="json")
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
            raise ProviderError(N_("JSON Amundi non interpretabile: {errore}").format(
                errore=exc)) from exc
        products = data.get("products") or []
        target = None
        for p in products:
            if str(p.get("productId", "")).upper() == meta.isin.upper():
                target = p
                break
        if target is None:
            raise ProviderError(N_("La risposta Amundi non contiene l'ISIN {isin}.").format(
                isin=meta.isin))
        comp = target.get("composition")
        if not comp or not comp.get("compositionData"):
            raise ProviderError(N_("Composizione non disponibile nella risposta Amundi."))

        rows = comp["compositionData"]
        raw_weights = []
        parsed = []
        for r in rows:
            c = r.get("compositionCharacteristics") or {}
            w = parse_number(r.get("weight", c.get("weight")))
            if w is None:
                continue
            raw_weights.append(w)
            parsed.append((c, w))
        if not parsed:
            raise ProviderError(N_("Composizione Amundi senza pesi utilizzabili."))

        # Conversione DETERMINISTICA in base all'unita' dichiarata dalla
        # fonte, non dedotta dai dati (requisito #40): un file parziale o
        # troncato non deve poter cambiare la scala dei pesi.
        scaled, unit_notes = apply_weight_unit(raw_weights, WEIGHT_UNIT)

        hdate = None
        holdings: list[Holding] = []
        letti_dal_nome = 0
        for (c, _w_raw), w in zip(parsed, scaled):
            if hdate is None:
                hdate = parse_date(c.get("date"))
            sec_raw = c.get("sector")
            cty_raw = c.get("countryOfRisk") or c.get("country")
            sec_n = normalize_sector(sec_raw)
            cty_n = normalize_country(cty_raw)
            sid = str(c.get("isin") or "").strip().upper() or None
            bbg = c.get("bbg") or ""
            ticker = bbg.split()[0] if bbg else None
            tipo_fonte = str(c.get("type") or "").strip().upper()
            tipo = TIPI_AMUNDI.get(tipo_fonte) or classify_asset_type(
                c.get("type"), name=c.get("name"))
            h = Holding(
                etf_isin=meta.isin,
                name=str(c.get("name") or "").strip(),
                weight=float(w),
                security_isin=sid if is_valid_isin(sid) else None,
                ticker=ticker,
                exchange=(bbg.split()[1] if bbg and len(bbg.split()) > 1 else None),
                country_raw=cty_raw, country_normalized=cty_n,
                sector_raw=sec_raw, sector_normalized=sec_n,
                asset_type=tipo,
                currency=c.get("currency"),
                shares=parse_number(c.get("quantity")),
                country_origin=DataOrigin.NORMALIZED if cty_n else (
                    DataOrigin.PROVIDER if cty_raw else DataOrigin.MISSING),
                sector_origin=DataOrigin.NORMALIZED if sec_n else (
                    DataOrigin.PROVIDER if sec_raw else DataOrigin.MISSING),
            )
            if tipo == AssetType.BOND:
                scadenza, cedola = scadenza_cedola_dal_nome(h.name)
                if scadenza is not None:
                    letti_dal_nome += 1
                imposta_dati_obbligazione(
                    h, scadenza=scadenza, cedola=cedola,
                    origine_scadenza=DataOrigin.NORMALIZED,
                    categoria=normalize_bond_sector(sec_raw, tipo=tipo_fonte,
                                                    paese_raw=cty_raw))
            holdings.append(h)
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        snap.warnings.extend(unit_notes)
        if letti_dal_nome:
            snap.warnings.append(
                N_("Scadenza e cedola di 1 obbligazione lette dal nome del titolo "
                   "(es. 'FRANCE OAT 2.5% 25May30'): Amundi non le pubblica come campi a parte.")
                if letti_dal_nome == 1 else
                N_("Scadenza e cedola di {n} obbligazioni lette dal nome del titolo "
                   "(es. 'FRANCE OAT 2.5% 25May30'): Amundi non le pubblica come campi a "
                   "parte.").format(n=letti_dal_nome))
        total = comp.get("totalNumberOfInstruments")
        if isinstance(total, int) and total != len(holdings):
            snap.warnings.append(
                N_("Il provider dichiara {dichiarati} strumenti, ne sono stati interpretati "
                   "{letti}.").format(dichiarati=total, letti=len(holdings)))
        return snap
