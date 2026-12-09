"""Invesco (ETF UCITS europei).

FONTI VERIFICATE REALMENTE IL 2026-11-27 (API JSON usata dalle pagine prodotto
di www.invesco.com; nessun token, nessun cookie, nessuna challenge):

1. Scheda della classe (test di appartenenza + metadati), GET, JSON:
   https://dng-api.invesco.com/cache/v1/accounts/en_GB/shareclasses/{ISIN}?idType=isin
   -> per un ISIN Invesco: shareClassFullName, replicationMethod
      ("Physical" / "Synthetic"), aliases.isin, aliases.ticker,
      account.domicileCountry, account.productType ("ETF" / "ETC"),
      investmentStrategy.assetType, shareclassCharges.fundManagementCharge.
   -> per un ISIN di un altro emittente: 200 con corpo "{}" (verificato su
      IE00B4L5Y983, iShares).

2. Composizione completa (PRIMARY), GET, JSON:
   https://dng-api.invesco.com/cache/v1/accounts/en_GB/shareclasses/{ISIN}/holdings/fund?idType=isin
   -> { "effectiveDate": "2026-11-24", "numberOfHoldings": 503,
        "holdings": [ {"name", "isin", "weight", "currency"}, ... ] }
   È la stessa chiamata con cui la pagina prodotto riempie la tabella
   "View basket constituents" / "Holdings" (la pagina ne mostra 10, la
   risposta le contiene tutte: 566 righe per IE00B3YCGJ38, 2088 per
   IE000716YHJ7).

   Per un ETF SINTETICO queste righe sono il paniere sostitutivo detenuto dal
   fondo, non i componenti dell'indice.

COSA NON SI USA, E PERCHÉ:
- .../holdings/index (componenti dell'indice): la pagina stessa dichiara che
  sono ritardati/limitati per licenza; il 27/11/2026 erano datati 13/10/2026,
  con pesi a un solo decimale che sommano 102,54%.
- ETC fisici (oro ecc.): l'endpoint risponde una sola riga
  "SPOT PHYSICAL GOLD" 100% datata 2019-12-11. Non è una composizione di
  titoli: il provider riconosce l'ISIN ma dichiara la fonte non disponibile.

LIMITI DELLA FONTE:
- nessun paese e nessun settore per riga (solo nome, ISIN, peso, valuta);
- pesi arrotondati a 2 decimali: sui fondi con migliaia di righe la somma
  resta sotto 100 (99,06% su 2088 righe) e molte righe valgono 0,00;
- la risposta non contiene l'ISIN del fondo: l'appartenenza è garantita solo
  dall'URL indirizzato per ISIN e dalla scheda della classe (aliases.isin).

robots.txt: dng-api.invesco.com non ne pubblica uno (GET /robots.txt -> 401,
corpo vuoto). Quello di www.invesco.com non riguarda questo host.
"""
from __future__ import annotations

import html
import json
import logging
from datetime import datetime

from app.data_quality.validation import classify_basket
from app.i18n import N_
from app.models.core import (
    AssetType, DataOrigin, ETFMetadata, Holding, HoldingsSnapshot, ReplicationMethod,
    SourceType,
)
from app.providers.base import (
    ETFProvider, NotSupported, ProviderError, SourceCandidate,
)
from app.utils.parsing import (
    WeightUnit, apply_weight_unit, classify_asset_type, is_valid_isin, parse_date,
    parse_number,
)

log = logging.getLogger(__name__)

API_BASE = "https://dng-api.invesco.com/cache/v1/accounts/en_GB/shareclasses"
SHARECLASS_URL = API_BASE + "/{isin}?idType=isin"
HOLDINGS_URL = API_BASE + "/{isin}/holdings/fund?idType=isin"

#: Unita' dei pesi DICHIARATA (requisito #40), non dedotta dai dati.
#: Verificata sulle risposte reali del 27/11/2026: "weight" e' in percentuale
#: (IE00B3YCGJ38: APPLE INC 8.23, 566 righe, somma 99,90; IE00BF2FN646:
#: 14 righe, somma 100,00; IE000716YHJ7: 2088 righe, somma 99,06).
WEIGHT_UNIT = WeightUnit.PERCENT

_REPLICATION = {
    "physical": ReplicationMethod.PHYSICAL,
    "synthetic": ReplicationMethod.SYNTHETIC,
}

#: Prefisso di investmentStrategy.assetType per gli ETC a sottostante fisico.
_PHYSICAL_COMMODITY = "physically backed"

ETC_MESSAGE = N_(
    "Prodotto Invesco a sottostante fisico (ETC): l'emittente non pubblica un "
    "elenco di titoli, solo la dichiarazione del metallo detenuto. "
    "Nessuna composizione scaricabile.")


def _text(value) -> str | None:
    """Stringa ripulita dalle entità HTML che l'API lascia nei nomi (S&amp;P)."""
    if value is None:
        return None
    s = html.unescape(str(value)).strip()
    return s or None


class InvescoProvider(ETFProvider):
    key = "invesco"
    display_name = "Invesco"
    verified = True
    verification_note = N_(
        "API JSON delle pagine prodotto (dng-api.invesco.com): scheda della classe "
        "per ISIN e composizione completa 'holdings/fund', verificate su dati live "
        "il 27/11/2026. Niente paese/settore per riga; pesi a 2 decimali; "
        "ETC fisici senza composizione."
    )
    # ------------------------------------------------------------ resolve
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        """Una sola richiesta: la scheda della classe. Per un ISIN non Invesco
        l'API risponde "{}". Il hint non viene mai usato per rivendicare."""
        isin = isin.strip().upper()
        if not is_valid_isin(isin):
            return None
        try:
            resp = self.http.get(SHARECLASS_URL.format(isin=isin), expect="json", retries=0)
        except Exception as exc:
            log.debug("Invesco: scheda non ottenuta per %s (%s)", isin, exc)
            return None
        return self.parse_shareclass(isin, resp.text)

    def parse_shareclass(self, isin: str, text: str) -> ETFMetadata | None:
        try:
            data = json.loads(text)
        except ValueError:
            return None
        if not isinstance(data, dict) or not data:
            return None
        aliases = data.get("aliases") or {}
        if str(aliases.get("isin") or "").strip().upper() != isin.upper():
            return None
        account = data.get("account") or {}
        strategy = data.get("investmentStrategy") or {}
        charges = data.get("shareclassCharges") or {}
        repl = _REPLICATION.get(str(data.get("replicationMethod") or "").strip().lower(),
                                ReplicationMethod.UNKNOWN)
        return ETFMetadata(
            isin=isin,
            name=_text(data.get("shareClassFullName")) or _text(account.get("accountName")),
            provider=self.display_name, provider_key=isin,
            ticker=_text(aliases.get("ticker")),
            share_class=_text(data.get("shareClassSuffix")),
            currency=_text(data.get("shareClassCurrency")),
            domicile=_text(account.get("domicileCountry")),
            asset_class=_text(strategy.get("assetType")),
            replication=repl,
            holdings_source_url=HOLDINGS_URL.format(isin=isin),
            ter=parse_number(charges.get("fundManagementCharge")
                             or charges.get("fixedCharge")),
        )

    def get_holdings(self, meta: ETFMetadata) -> HoldingsSnapshot:
        """Prodotti a sottostante fisico (ETC sull'oro, ETP su bitcoin): non
        sono fondi e non hanno un elenco di titoli. Come nel resto del
        programma (dalla 1.6.0) restano "non scomponibili": si risponde subito,
        senza alcuna richiesta alla fonte."""
        ac = str(meta.asset_class or "").lower()
        crypto = (ac.startswith("digital asset")
                  and meta.replication == ReplicationMethod.PHYSICAL)
        if ac.startswith(_PHYSICAL_COMMODITY) or crypto:
            return self._failed(meta, ETC_MESSAGE)
        return super().get_holdings(meta)

    # ---------------------------------------------------------- discovery
    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        if not meta.isin:
            raise NotSupported(N_("ISIN mancante."))
        if str(meta.asset_class or "").lower().startswith(_PHYSICAL_COMMODITY):
            raise NotSupported(ETC_MESSAGE)
        return [SourceCandidate(HOLDINGS_URL.format(isin=meta.isin.upper()),
                                SourceType.OFFICIAL_JSON,
                                N_("JSON ufficiale 'holdings/fund' per ISIN"), "primary")]

    # -------------------------------------------------------------- fetch
    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        resp = self.http.get(cand.url, expect="json")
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
        kind, notes = classify_basket(snap, meta.replication)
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
            raise ProviderError(N_("Risposta Invesco non JSON: {errore}").format(
                errore=exc)) from exc
        if not isinstance(data, dict):
            raise ProviderError(N_("Risposta Invesco in formato inatteso."))
        if data.get("status") == "error":
            raise ProviderError(N_("Errore dell'API Invesco: {errore}").format(
                errore=data.get('message')))
        rows = data.get("holdings")
        if not isinstance(rows, list) or not rows:
            raise ProviderError(N_(
                "L'API Invesco non restituisce alcuna composizione per questo ISIN "
                "(risposta vuota)."))

        raw = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = _text(row.get("name"))
            w = row.get("weight")
            # l'API manda numeri JSON: una stringa sarebbe un cambio di formato
            if not name or isinstance(w, bool) or not isinstance(w, (int, float)):
                continue
            raw.append((row, name, float(w)))
        if not raw:
            raise ProviderError(N_("Composizione Invesco senza righe utilizzabili."))
        if not any(is_valid_isin(str(r.get("isin") or "")) for r, _, _ in raw):
            # ETC fisici: una riga "SPOT PHYSICAL GOLD" 100%, senza ISIN,
            # con una data ferma al 2019. Non e' un elenco di titoli.
            raise NotSupported(ETC_MESSAGE)

        fund_type = self._fund_asset_type(meta)
        weights, unit_notes = apply_weight_unit([w for _, _, w in raw], WEIGHT_UNIT)
        holdings: list[Holding] = []
        for (row, name, _), w in zip(raw, weights):
            sid = str(row.get("isin") or "").strip().upper() or None
            sid = sid if is_valid_isin(sid) else None
            if sid:
                # Un titolo con ISIN non si classifica dal nome: "FORWARD AIR"
                # o "OPTION CARE" verrebbero letti come derivati.
                atype = fund_type or AssetType.UNKNOWN
            else:
                atype = classify_asset_type(None, name=name)
            holdings.append(Holding(
                etf_isin=meta.isin, name=name, weight=float(w or 0.0),
                security_isin=sid,
                cusip=_text(row.get("cusip")),
                asset_type=atype,
                currency=_text(row.get("currency")),
                country_origin=DataOrigin.MISSING,
                sector_origin=DataOrigin.MISSING,
            ))

        hdate = parse_date(data.get("effectiveDate"))
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        snap.warnings.extend(unit_notes)
        snap.warnings.append(N_(
            "Invesco non pubblica settore e paese delle singole posizioni; "
            "i pesi sono arrotondati a 2 decimali, quindi la somma può "
            "restare leggermente sotto 100%."))
        if hdate is None:
            snap.warnings.append(N_("La risposta Invesco non espone 'effectiveDate': "
                                    "data delle holdings non dichiarata dalla fonte."))
        return snap

    @staticmethod
    def _fund_asset_type(meta: ETFMetadata) -> AssetType | None:
        """Tipo dei titoli con ISIN, dal tipo di fondo dichiarato dall'emittente.

        Solo per i fondi a replica fisica: il paniere di un sintetico può
        contenere titoli di natura diversa dall'indice (es. T-bill in un ETF
        su materie prime), quindi lì il tipo resta non dichiarato.
        """
        if meta.replication != ReplicationMethod.PHYSICAL:
            return None
        ac = str(meta.asset_class or "").strip().lower()
        if ac == "equity":
            return AssetType.EQUITY
        if ac == "fixed income":
            return AssetType.BOND
        return None
