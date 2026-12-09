"""UBS ETF (UBS Asset Management, gamma UCITS).

FONTE VERIFICATA REALMENTE IL 2026-09-13 (richieste eseguite, non ipotizzate).

Il sito UBS non nasconde le holdings: le serve dietro il "fund gate" che
chiede domicilio e profilo investitore. Entrando dal sito retail italiano il
segmento è pubblicato in chiaro nella configurazione AEM della pagina:

  GET /it/it/assetmanagement/funds/etf/_jcr_content/.../productpage_*.model.json
  -> rppConfiguration = {"fundgateCountry":"IT","fundgateLanguage":"it",
        "fundgateInvestorType":"etf.emwh","fundgateVariant":"RETL", ...}
  => sgmtKey = "etf.emwh", locale = "<lingua>_IT_RETL"  (RETL = retail)

CATENA COMPLETA (tutti i passi misurati su IE00BD4TXV59):

  1) Token anonimo - nessun login, nessuna API key personale:
     GET https://www.ubs.com/app/HA4/api/api/token-service/get-token
         header OBBLIGATORIO: locale: en_IT_RETL
         (senza header -> 401 "UnAuthorized to access resources")
     -> {"token": "<JWT>"}

  2) ISIN -> instId:
     POST .../app/HA4/api/api/etf-funddetail-services/etfinstidfromisin?locale=...
          headers: Authorization: Bearer <token>, locale: ...
          body: {"isin": "...", "locale": "...", "sgmtKey": "etf.emwh"}
     -> {"instId":"1694907"}
     ATTENZIONE: servono tutti e tre i campi nel body. Con il solo "isin",
     o senza "locale", la risposta è HTTP 500 "Service Error" (testato).

  3) Metodo di replica:
     GET .../etf-funddetail-services/{instId}/replication-type?locale=...
     -> {"replicationType":"Fisica"}

  4) Holdings complete via GraphQL:
     POST https://www.ubs.com/app/HA4/api/graphql/
          headers: Authorization: Bearer <token>, locale: ...
          query GetConstituentsExcelv2(instId, sgmtKey, locale)
     -> getConstituentsExcel.etfFundHoldingsLargestConstituents
        { date, label, row[] } con row[].cell[] identificate da id:
        Security, P_ISIN, P_UKSEDOL, Currency, Price, Weight

     L'etichetta dice "10 principali posizioni del paniere" ma il blocco
     contiene TUTTE le posizioni: misurate 1180 righe dati su IE00BD4TXV59.
     Non ci si ferma all'etichetta: si contano le righe.

*** FORMATO DECIMALE - caso critico (requisito #41) ***
Lo stesso endpoint cambia formato numerico a seconda del locale richiesto:
    locale it_IT_RETL -> Weight = "5,67481"   (virgola decimale)
    locale en_IT_RETL -> Weight = "5.67481"   (punto decimale)
Misurato: applicando il parser italiano ai dati inglesi la somma dei pesi
diventa 9.874.280 invece di 98,7428 (errore di 100.000x).
Per questo il provider richiede SEMPRE il locale inglese e usa un parser a
punto decimale esplicito. Non c'è alcuna euristica di riconoscimento.

LIMITE REALE DICHIARATO: le holdings UBS contengono ISIN, SEDOL, valuta,
prezzo e peso, ma NON settore e NON paese. Geografia e settore non vengono
inventati: restano non disponibili, salvo il completamento incrociato
(esplicito e tracciato) descritto in analytics/enrichment.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime

from app.data_quality.validation import classify_basket
from app.analytics.normalization import normalize_country
from app.i18n import N_
from app.models.core import (
    AssetType, BasketKind, DataOrigin, ETFMetadata, Holding, HoldingsSnapshot,
    ReplicationMethod, SourceType,
)
from app.providers.base import (
    ETFProvider, NotSupported, ProviderError, SourceCandidate, imposta_dati_obbligazione,
)
from app.utils.parsing import classify_asset_type, is_valid_isin, parse_date

log = logging.getLogger(__name__)

API_ROOT = "https://www.ubs.com/app/HA4/api"
TOKEN_URL = f"{API_ROOT}/api/token-service/get-token"
INSTID_URL = f"{API_ROOT}/api/etf-funddetail-services/etfinstidfromisin"
REPLICATION_URL = f"{API_ROOT}/api/etf-funddetail-services/{{inst_id}}/replication-type"
GRAPHQL_URL = f"{API_ROOT}/graphql/"

#: Locale INGLESE obbligatorio: garantisce il punto decimale (vedi docstring).
LOCALE = "en_IT_RETL"
#: Segmento retail letto dalla configurazione pubblica della pagina prodotto.
SGMT_KEY = "etf.emwh"

TOKEN_TTL_SECONDS = 900.0

#: DALLA 1.11.0 QUESTO PROVIDER NON È PIÙ REGISTRATO (app/providers/registry.py):
#: gli ETF UBS si aggiornano solo con l'import manuale.
#:
#: Il firewall di UBS rifiuta con 403 "Access Denied" ogni richiesta che porta
#: il nome del programma nello User-Agent: MISURATO il 06/12/2026 sulle API
#: (token, GraphQL) e anche sulle pagine pubbliche dei fondi, con lo
#: User-Agent completo, con il solo "ETFPortfolioAnalyzer/1.10.0" e con
#: "ETFPortfolioAnalyzer/1.10.0 python-requests/2.x". Risponde 200 solo
#: all'identificativo generico della libreria HTTP, che fino alla 1.10.0 il
#: programma usava apposta per UBS. Presentarsi in un altro modo per superare
#: un rifiuto non è corretto verso il sito: dalla 1.11.0 il programma usa
#: ovunque lo stesso User-Agent e non interroga più UBS.
#:
#: Il codice qui sotto resta (parser verificati, test sui file salvati): se
#: UBS concederà l'accesso al programma, basta registrare di nuovo la classe.
UBS_USER_AGENT = None

#: Catalogo completo degli ETF UBS del segmento: verificato il 2026-09-13,
#: restituisce 232 prodotti con ISIN, categoria ("equity", "fix",
#: "commodities", ...) e stile. Serve sia a risolvere gli ISIN senza una
#: richiesta per ETF, sia a scegliere ETF diversificati nei test live.
FUNDLIST_QUERY = """
query allEtfFundsList($segmentKey: String!, $locale: String!) {
  allEtfFundsList(sgmtKey: $segmentKey, locale: $locale) {
    etfFundList { isin cat sty shareClassName flatFee }
  }
}
"""

INDEX_MAX_AGE_HOURS = 24.0

CONSTITUENTS_QUERY = """
query GetConstituentsExcelv2($instId: String!, $sgmtKey: String!, $locale: String!) {
  getConstituentsExcel(instId: $instId, sgmtKey: $sgmtKey, locale: $locale) {
    disclaimer
    isin { label value }
    shareClassName { label value }
    etfFundHoldingsLargestConstituents {
      key date replicationType structinfo holdingsType label footnote
      row { type position cell { id data position footnote } }
    }
  }
}
"""

#: Per gli ETF SINTETICI (UBS li chiama "SF", swap-based) getConstituentsExcel
#: restituisce un blocco VUOTO: le posizioni non esistono, esiste il paniere di
#: COLLATERALE. Verificato il 2026-09-13 su:
#:   IE00B50XJX92 "UBS CMCI Composite SF UCITS ETF hGBP acc"  -> constituents vuoti
#:   IE0006BDZN36 "UBS EUR Overnight Rate SF UCITS ETF EUR acc" -> constituents vuoti
#: getCollateralExcel su IE00B50XJX92 restituisce invece il collaterale:
#:   US DOLLAR, AssetType=Cash, Weight=100.00
#: Cioe' il collaterale e' il 100% liquidita': NON e' l'esposizione economica
#: all'indice sulle materie prime. Per questo il risultato viene marcato come
#: COLLATERAL ed escluso dal look-through, dichiarandolo (requisito #14).
COLLATERAL_QUERY = """
query GetCollateralExcelv2($instId: String!, $sgmtKey: String!, $locale: String!) {
  getCollateralExcel(instId: $instId, sgmtKey: $sgmtKey, locale: $locale) {
    disclaimer
    isin { label value }
    shareClassName { label value }
    etfFundDetailTop10CollateralHoldings {
      key date replicationType structinfo holdingsType label footnote
      row { type position cell { id data position footnote } }
    }
  }
}
"""

#: colonne aggiuntive presenti SOLO nel blocco collaterale
CELL_COUNTRY = "Country"
CELL_ASSET_TYPE = "AssetType"

#: id delle celle osservati nella risposta reale
CELL_NAME = "Security"
CELL_ISIN = "P_ISIN"
CELL_SEDOL = "P_UKSEDOL"
CELL_CCY = "Currency"
CELL_PRICE = "Price"
CELL_WEIGHT = "Weight"
#: Solo negli ETF obbligazionari (MISURATO il 28/10/2026 su LU1324516050 e
#: LU1484799769): cedola in formato "4.88" e scadenza "18.10.2031" (GG.MM.AAAA).
CELL_COUPON = "CouponDividend"
CELL_MATURITY = "MaturityDate"

def _percentuale_ubs(v) -> float | None:
    """"0.20%" -> 0.2 (commissione del catalogo UBS); None se assente o illeggibile."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", str(v or ""))
    if not m:
        return None
    x = float(m.group(1).replace(",", "."))
    return x if 0 <= x <= 5 else None


#: Categoria del catalogo UBS (campo "cat") -> classe di attivo dichiarata.
CATEGORIE_UBS = {"fix": "Fixed Income", "equities": "Equity", "equity": "Equity",
                 "commodities": "Commodities", "mm": "Money Market",
                 "moneymarket": "Money Market"}

_DOT_NUMBER = re.compile(r"^-?\d{1,3}(?:,\d{3})*(?:\.\d+)?$|^-?\d+(?:\.\d+)?$")


def parse_dot_decimal(value) -> float | None:
    """Interpreta un numero in formato ANGLOSASSONE: punto decimale.

    Volutamente RIGIDO: accetta "5.67481", "1,234.56", "12"; rifiuta "5,67481".
    Serve a rendere impossibile l'errore da 100x/100.000x: se UBS un giorno
    cambiasse formato, qui si ottiene None (dato mancante e warning) invece di
    un numero sbagliato accettato in silenzio.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace(" ", "").replace(" ", "")
    if not s or s in {"-", "--", "n/a", "N/A"}:
        return None
    if s.endswith("%"):
        s = s[:-1]
    if not _DOT_NUMBER.match(s):
        return None
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def _data_ubs(value):
    """Scadenza UBS "18.10.2031" (giorno.mese.anno). None se assente o diversa."""
    testo = str(value or "").strip()
    if not re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", testo):
        return None
    return parse_date(testo)


def _replication(value: str | None) -> ReplicationMethod:
    if not value:
        return ReplicationMethod.UNKNOWN
    v = value.strip().lower()
    if any(k in v for k in ("sintet", "synthet", "swap", "indirect")):
        return ReplicationMethod.SYNTHETIC
    if any(k in v for k in ("fisic", "physic", "direct", "sampling", "replica completa")):
        return ReplicationMethod.PHYSICAL
    return ReplicationMethod.UNKNOWN


class UBSProvider(ETFProvider):
    key = "ubs"
    display_name = "UBS ETF"
    verified = True
    verification_note = N_(
        "Catena token -> instId -> GraphQL getConstituentsExcel verificata su dati "
        "live: 1180 holdings con ISIN e SEDOL su IE00BD4TXV59, somma pesi 98,74%. "
        "Settore e paese non sono pubblicati da questa fonte."
    )

    def __init__(self, http, store=None):
        super().__init__(http, store)
        self._token: str | None = None
        self._token_at: float = 0.0
        self._token_lock = threading.Lock()

    # -------------------------------------------------------------- token
    def _get_token(self, force: bool = False) -> str:
        with self._token_lock:
            fresh = (self._token and not force
                     and (time.monotonic() - self._token_at) < TOKEN_TTL_SECONDS)
            if fresh:
                return self._token
            resp = self.http.get(TOKEN_URL, headers={"locale": LOCALE}, expect="json")
            try:
                token = json.loads(resp.text).get("token")
            except ValueError as exc:
                raise ProviderError(N_("Risposta token UBS non JSON: {errore}").format(
                    errore=exc)) from exc
            if not token:
                raise ProviderError(N_("UBS non ha restituito un token."))
            self._token, self._token_at = token, time.monotonic()
            return token

    def _auth_headers(self, extra: dict | None = None) -> dict:
        h = {
            "Authorization": f"Bearer {self._get_token()}",
            "locale": LOCALE,
        }
        if extra:
            h.update(extra)
        return h

    # ------------------------------------------------------------- indice
    def _gql(self, query: str, variables: dict) -> dict:
        resp = self.http.post(
            GRAPHQL_URL, json_body={"query": query, "variables": variables},
            headers=self._auth_headers({"Content-Type": "application/json"}),
            expect="json")
        try:
            data = json.loads(resp.text)
        except ValueError as exc:
            raise ProviderError(N_("Risposta UBS non JSON: {errore}").format(
                errore=exc)) from exc
        if data.get("errors"):
            raise ProviderError(f"GraphQL UBS: {str(data['errors'])[:250]}")
        return data.get("data") or {}

    @staticmethod
    def righe_catalogo(data: dict) -> list[dict]:
        """Risposta di allEtfFundsList -> righe (ISIN, categoria, stile, nome).

        Dalla 1.6.0 anche il nome della classe ("shareClassName", MISURATO il
        22/11/2026: presente per tutti i 226 ETF): prima l'inventario UBS era
        senza nomi e il nome arrivava solo scaricando le posizioni.
        """
        lst = ((data.get("allEtfFundsList") or {}).get("etfFundList")) or []
        out = []
        for row in lst:
            isin = str(row.get("isin") or "").strip().upper()
            if isin:
                cat = row.get("cat") or []
                out.append({"isin": isin,
                            "category": cat[0] if isinstance(cat, list) and cat else None,
                            "style": (row.get("sty") or [None])[0],
                            "name": str(row.get("shareClassName") or "").strip() or None,
                            "flat_fee": _percentuale_ubs(row.get("flatFee"))})
        return out

    def _indice_attuale(self) -> bool:
        """Il catalogo salvato ha già la commissione (dalla 1.6.0)? Se no, si rilegge
        subito invece di aspettare che abbia 24 ore."""
        try:
            righe = self.store.provider_index_isins(self.key)
        except Exception:                             # noqa: BLE001
            return False
        return any("flat_fee" in (r.get("payload") or {}) for r in righe)

    def catalog(self) -> list[dict]:
        """Elenco ufficiale degli ETF UBS del segmento retail (ISIN, categoria, nome)."""
        data = self._gql(FUNDLIST_QUERY, {"segmentKey": SGMT_KEY, "locale": LOCALE})
        return self.righe_catalogo(data)

    def _ensure_index(self, force: bool = False) -> None:
        if self.store is None:
            return
        age = self.store.index_built_age_hours(self.key)
        if not force and age is not None and age < INDEX_MAX_AGE_HOURS and self._indice_attuale():
            return
        try:
            rows = self.catalog()
        except Exception as exc:
            log.warning("Catalogo UBS non aggiornato: %s", exc)
            return
        if rows:
            self.store.save_provider_index(self.key, [
                {"isin": r["isin"], "provider_key": "", "name": r.get("name"),
                 "ticker": None, "payload": {"category": r["category"],
                                             "style": r["style"],
                                             "flat_fee": r.get("flat_fee")}}
                for r in rows])
            self.store.mark_index_built(self.key)
            log.info("Indice UBS aggiornato: %d prodotti", len(rows))

    # ------------------------------------------------------------ resolve
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        isin = isin.strip().upper()

        try:
            self._ensure_index()
        except Exception as exc:          # pragma: no cover - difensivo
            log.warning("Indice UBS non disponibile: %s", exc)

        cached = None
        if self.store is not None:
            cached = self.store.lookup_provider_index(isin, self.key)
            # L'indice esiste ed e' aggiornato ma non contiene l'ISIN: non e' UBS.
            # Evita una POST inutile a UBS per ogni ETF di altri emittenti.
            if cached is None and self.store.index_built_age_hours(self.key) is not None:
                return None
        inst_id = (cached or {}).get("provider_key") or None

        if not inst_id:
            inst_id = self._lookup_inst_id(isin)
        if not inst_id:
            return None

        replication = ReplicationMethod.UNKNOWN
        try:
            r = self.http.get(REPLICATION_URL.format(inst_id=inst_id),
                              params={"locale": LOCALE},
                              headers=self._auth_headers(), expect="json")
            replication = _replication(json.loads(r.text).get("replicationType"))
        except Exception as exc:          # non bloccante: resta UNKNOWN
            log.warning("Metodo di replica UBS non determinato per %s: %s", isin, exc)

        categoria = str(((cached or {}).get("payload") or {}).get("category") or "").lower()
        meta = ETFMetadata(
            isin=isin,
            name=(cached or {}).get("name"),
            provider=self.display_name,
            provider_key=str(inst_id),
            replication=replication,
            asset_class=CATEGORIE_UBS.get(categoria),
        )
        if self.store is not None:
            # conserva categoria e stile gia' presenti nel catalogo: sovrascriverli
            # con {} farebbe perdere l'informazione usata per i test e i filtri
            payload = dict((cached or {}).get("payload") or {})
            self.store.save_provider_index(self.key, [{
                "isin": isin, "provider_key": str(inst_id),
                "name": meta.name, "ticker": None, "payload": payload,
            }])
        return meta

    def _lookup_inst_id(self, isin: str) -> str | None:
        body = {"isin": isin, "locale": LOCALE, "sgmtKey": SGMT_KEY}
        try:
            resp = self.http.post(
                INSTID_URL, params={"locale": LOCALE}, json_body=body,
                headers=self._auth_headers({"Content-Type": "application/json"}),
                expect="json")
        except Exception as exc:
            # 500 = ISIN non presente nella gamma UBS del segmento richiesto.
            log.debug("UBS non riconosce %s: %s", isin, exc)
            return None
        try:
            inst_id = json.loads(resp.text).get("instId")
        except ValueError:
            return None
        return str(inst_id) if inst_id else None

    # ---------------------------------------------------------- discovery
    # ------------------------------------------- ripartizione pubblicata
    def ripartizione_pubblicata(self, meta: ETFMetadata):
        """UBS non pubblica ripartizioni leggibili senza eseguire JavaScript.

        VERIFICATO IL 19/09/2026, due strade percorse fino in fondo:

        * la GraphQL che serve le posizioni è stata sondata con diciotto
          nomi di query plausibili (getSectorBreakdownExcel,
          getCountryBreakdownExcel, getAllocationExcel, getFundBreakdown,
          getGeographicalBreakdownExcel, ...): nessuno esiste nello schema, e
          l'introspezione è disattivata;
        * le pagine di prodotto (ubs.com/it/it/assetmanagement/funds/etf...)
          arrivano come guscio senza dati: nel loro HTML le parole "Settore",
          "Ripartizione" e "allocazione" compaiono zero volte.

        Resta quindi None, cioè "non pubblicato". È anche l'emittente che
        non pubblica paese e settore riga per riga: quelli vengono completati
        per ISIN con i file di altri emittenti (app/analytics/anagrafica.py),
        e quel completamento è stato validato alla cieca su 2.324
        ricostruzioni con zero errori.
        """
        return None

    def profilo(self, meta: ETFMetadata):
        """UBS: categoria e stile del catalogo, replica dichiarata. Niente testi."""
        from app.emittente.profilo import da_catalogo_ubs, in_italiano

        payload = {}
        if self.store is not None:
            rec = self.store.lookup_provider_index(meta.isin, self.key)
            payload = dict((rec or {}).get("payload") or {})
        replica = {"physical": N_("fisica"),
                   "synthetic": N_("sintetica")}.get(meta.replication.value)
        prof = da_catalogo_ubs(payload, meta.isin, replica)
        prof.nome = meta.name
        prof.domicilio = in_italiano(meta.domicile) if meta.domicile else None
        return None if prof.vuoto else prof

    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        if not meta.provider_key:
            raise NotSupported(N_("instId UBS non risolto per questo ISIN."))
        return [
            SourceCandidate(GRAPHQL_URL, SourceType.OFFICIAL_ENDPOINT,
                            N_("GraphQL ufficiale getConstituentsExcel"), "primary"),
            # Per gli ETF sintetici le posizioni non esistono: esiste il
            # collaterale. Non e' un ripiego "equivalente": e' un dato diverso,
            # e viene marcato come tale.
            SourceCandidate(GRAPHQL_URL, SourceType.OFFICIAL_ENDPOINT,
                            N_("GraphQL ufficiale getCollateralExcel (paniere di "
                               "collaterale di un ETF sintetico)"), "secondary",
                            collaterale=True),
        ]

    # -------------------------------------------------------------- fetch
    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        variables = {"instId": str(meta.provider_key), "sgmtKey": SGMT_KEY, "locale": LOCALE}
        # dalla 1.9.0 lo dice la fonte candidata, non il testo del metodo
        # (il controllo sul testo resta per le fonti costruite altrove)
        collaterale = bool(cand.fetch_kwargs.get("collaterale")) or \
            "Collateral" in (cand.method or "")
        resp = self.http.post(
            GRAPHQL_URL,
            json_body={"query": COLLATERAL_QUERY if collaterale else CONSTITUENTS_QUERY,
                       "variables": variables},
            headers=self._auth_headers({"Content-Type": "application/json"}),
            expect="json")
        snap = (self.parse_collateral(meta, resp.text) if collaterale
                else self.parse_payload(meta, resp.text))
        # Il catalogo UBS non contiene il nome del fondo: lo si prende dal
        # documento stesso (shareClassName), cosi' a video non resta il solo ISIN.
        if not meta.name:
            try:
                root = (json.loads(resp.text).get("data") or {})
                root = root.get("getCollateralExcel" if collaterale else "getConstituentsExcel") or {}
                nome = str(((root.get("shareClassName") or {}).get("value")) or "").strip()
            except (ValueError, AttributeError):
                nome = ""
            if nome:
                meta.name = nome
                if self.store is not None:
                    try:
                        self.store.save_metadata(meta)
                    except Exception:            # noqa: BLE001
                        pass
        snap.file_hash = resp.sha256
        snap.source_url = cand.url
        snap.source_type = cand.source_type
        snap.method = cand.method
        snap.download_timestamp = datetime.now()
        if self.store is not None:
            snap.raw_path = self.store.save_raw(meta.isin, self.key,
                                                snap.holdings_date, resp.content, "json")
        if collaterale:
            # Il collaterale non e' l'esposizione economica: non si presta al
            # look-through, qualunque cosa dica il metodo di replica.
            snap.basket_kind = BasketKind.COLLATERAL
            snap.replication = ReplicationMethod.SYNTHETIC
        else:
            kind, notes = classify_basket(snap, meta.replication, benchmark_hint=meta.name)
            snap.basket_kind = kind
            snap.replication = meta.replication
            snap.warnings.extend(notes)
        return snap

    # ---------------------------------------------------- parse collaterale
    def parse_collateral(self, meta: ETFMetadata, text: str) -> HoldingsSnapshot:
        """Interpreta il paniere di COLLATERALE di un ETF sintetico.

        Il risultato NON viene usato come esposizione economica: serve a dire
        all'utente che cosa garantisce lo swap, e a rendere esplicito che il
        look-through di quell'ETF non è disponibile.
        """
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ProviderError(N_("JSON UBS non interpretabile: {errore}").format(
                errore=exc)) from exc
        if data.get("errors"):
            raise ProviderError(f"GraphQL UBS: {str(data['errors'])[:250]}")
        root = (data.get("data") or {}).get("getCollateralExcel")
        if not root:
            raise ProviderError(N_("Risposta UBS senza getCollateralExcel."))

        declared = str(((root.get("isin") or {}).get("value")) or "").strip().upper()
        if declared and declared != meta.isin.upper():
            raise ProviderError(
                N_("Mismatch ISIN sul collaterale: richiesto {richiesto}, "
                   "dichiarato {dichiarato}.").format(richiesto=meta.isin, dichiarato=declared)
                + " " + N_("Dati rifiutati."))

        blocchi = root.get("etfFundDetailTop10CollateralHoldings")
        if isinstance(blocchi, dict):
            blocchi = [blocchi]
        blocchi = [b for b in (blocchi or []) if b]
        if not blocchi:
            raise ProviderError(N_(
                "UBS non pubblica né le posizioni né il collaterale per questo "
                "prodotto: il look-through non è possibile."))

        block = blocchi[0]
        rows = block.get("row") or []
        hdate = parse_date(block.get("date"))
        holdings: list[Holding] = []
        for r in rows:
            if (r.get("type") or "").lower() != "data":
                continue
            cells = {c.get("id"): c.get("data") for c in (r.get("cell") or [])}
            w = parse_dot_decimal(cells.get(CELL_WEIGHT))
            if w is None:
                continue
            name = str(cells.get(CELL_NAME) or "").strip()
            sid = str(cells.get(CELL_ISIN) or "").strip().upper() or None
            cty = str(cells.get(CELL_COUNTRY) or "").strip() or None
            holdings.append(Holding(
                etf_isin=meta.isin, name=name, weight=float(w),
                security_isin=sid if is_valid_isin(sid) else None,
                sedol=str(cells.get(CELL_SEDOL) or "").strip() or None,
                country_raw=cty,
                country_normalized=normalize_country(cty) if cty else None,
                asset_type=classify_asset_type(cells.get(CELL_ASSET_TYPE), name=name),
                country_origin=DataOrigin.PROVIDER if cty else DataOrigin.MISSING,
                sector_origin=DataOrigin.MISSING,
            ))
        if not holdings:
            raise ProviderError(N_("Blocco collaterale UBS senza righe utilizzabili."))

        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        snap.warnings.append(N_(
            "ETF SINTETICO: UBS non pubblica posizioni, questo è il PANIERE DI "
            "COLLATERALE che garantisce lo swap. NON è l'esposizione economica "
            "all'indice e non viene usato per il look-through."))
        return snap

    # -------------------------------------------------------------- parse
    def parse_payload(self, meta: ETFMetadata, text: str) -> HoldingsSnapshot:
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ProviderError(N_("JSON UBS non interpretabile: {errore}").format(
                errore=exc)) from exc
        if data.get("errors"):
            raise ProviderError(f"GraphQL UBS: {str(data['errors'])[:250]}")
        root = (data.get("data") or {}).get("getConstituentsExcel")
        if not root:
            raise ProviderError(N_("Risposta UBS senza getConstituentsExcel."))

        # FAIL CLOSED: il fondo dichiara il proprio ISIN, deve coincidere.
        declared = str(((root.get("isin") or {}).get("value")) or "").strip().upper()
        if declared and declared != meta.isin.upper():
            raise ProviderError(
                N_("Mismatch ISIN: richiesto {richiesto}, il file UBS dichiara "
                   "{dichiarato}.").format(richiesto=meta.isin, dichiarato=declared)
                + " " + N_("Dati rifiutati."))

        block = root.get("etfFundHoldingsLargestConstituents") or {}
        rows = block.get("row") or []
        if not rows:
            raise ProviderError(N_(
                "UBS non pubblica le posizioni per questo prodotto (tipico degli "
                "ETF sintetici 'SF' e di alcuni ETF su materie prime): si prova "
                "il paniere di collaterale."))

        hdate = parse_date(block.get("date"))
        holdings: list[Holding] = []
        unparsable = 0
        for r in rows:
            if (r.get("type") or "").lower() != "data":
                continue
            cells = {c.get("id"): c.get("data") for c in (r.get("cell") or [])}
            w = parse_dot_decimal(cells.get(CELL_WEIGHT))
            if w is None:
                unparsable += 1
                continue
            name = str(cells.get(CELL_NAME) or "").strip()
            sid = str(cells.get(CELL_ISIN) or "").strip().upper() or None
            scadenza = _data_ubs(cells.get(CELL_MATURITY))
            # Una riga con la data di scadenza e' un'obbligazione: lo dice la
            # forma del file, non il nome del titolo ("SANTAN 4 7/8 10/18/31").
            tipo = (AssetType.BOND if scadenza is not None and is_valid_isin(sid)
                    else classify_asset_type(None, name=name))
            holdings.append(Holding(
                etf_isin=meta.isin,
                name=name,
                # VERIFICATO: Weight e' gia' una PERCENTUALE (NVDA = 5.67481).
                weight=float(w),
                security_isin=sid if is_valid_isin(sid) else None,
                sedol=str(cells.get(CELL_SEDOL) or "").strip() or None,
                currency=str(cells.get(CELL_CCY) or "").strip() or None,
                asset_type=tipo,
                # UBS non pubblica settore e paese in questa fonte.
                country_origin=DataOrigin.MISSING,
                sector_origin=DataOrigin.MISSING,
            ))
            if tipo == AssetType.BOND:
                imposta_dati_obbligazione(holdings[-1], scadenza=scadenza,
                                          cedola=parse_dot_decimal(cells.get(CELL_COUPON)))

        if not holdings:
            raise ProviderError(N_("Nessuna riga UBS con peso interpretabile."))

        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=hdate)
        if unparsable:
            snap.warnings.append(
                (N_("{n} riga UBS scartata: peso non in formato a punto "
                    "decimale (possibile cambio di formato della fonte).") if unparsable == 1 else
                 N_("{n} righe UBS scartate: peso non in formato a punto "
                    "decimale (possibile cambio di formato della fonte).")).format(n=unparsable))
        snap.warnings.append(N_(
            "UBS non pubblica settore e paese delle singole posizioni: per questo "
            "ETF le due ripartizioni restano non disponibili salvo completamento "
            "incrociato dichiarato."))
        label = str(block.get("label") or "")
        if label and "10" in label and len(holdings) > 10:
            log.info("UBS: etichetta '%s' ma %d posizioni presenti (etichetta fuorviante).",
                     label, len(holdings))
        return snap
