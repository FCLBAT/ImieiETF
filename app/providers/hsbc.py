"""HSBC Asset Management - ETF UCITS (dalla 1.5.0).

FONTI VERIFICATE REALMENTE IL 28/10/2026 (sonde 5-8, file in tests/fixtures/hsbc_*)
sul sito www.assetmanagement.hsbc.co.uk (robots.txt: Crawl-delay 2, nessun
percorso usato qui è escluso):

1. ELENCO DEGLI ETF con NAV e data (catalogo): POST /api/v1/nav/funds, vista
   "Prices", filtro ETF = Yes, 20 fondi per pagina (56 fondi, 118 classi).
   Come per tutte le API del sito serve un "token" anonimo: POST
   /api/v1/token/issue con le intestazioni X-Country, X-Language e
   X-Component (l'identificativo del componente della pagina, scritto nella
   pagina pubblica dei fondi). Il token dura 30 minuti.

2. POSIZIONI COMPLETE (fonte primaria): GET
   /api/v1/download/document/{isin}/gb/en/holdings  (senza token)
   È il file del link "Holdings" della pagina del fondo. Due forme misurate:
     * .xls (OLE2), azionari: in testa Name / Date / Fund Size, poi le colonne
       ISIN, CUSIP, SecurityName, NumberOfShare, MarketValue, Country,
       LocalCurrencyCode, Weighting (peso in percentuale, somma 100,00007% su
       IE00B4X9L533 con 1.311 righe, comprese liquidità e future);
     * .xlsx, alcuni obbligazionari: PortfolioDate, FundName,
       SecurityNameTPAProvided, NumberOfShares, MarketValue, Coupon,
       MaturityDate, SENZA colonna dei pesi: il peso si calcola come valore di
       mercato / totale (operazione esatta sui dati dell'emittente, dichiarata
       nelle note) e SENZA ISIN né paese dei titoli.
   Il settore non c'è mai: si completa per ISIN dai file degli altri
   emittenti, dichiarandolo.

3. PROFILO (obiettivo, indice, OCF, P/E, classe, proventi, domicilio):
   POST /api/v1/detail/presentation per l'elenco delle sezioni della pagina
   del fondo, poi POST /api/v1/detail/list per ogni sezione "List" delle
   schede Overview, Prices and fees, Details e Portfolio.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date, datetime

from app.analytics.normalization import normalize_country
from app.i18n import N_
from app.models.core import (
    AssetType, BasketKind, DataOrigin, ETFMetadata, FetchStatus, Holding, HoldingsSnapshot,
    ReplicationMethod, SourceType,
)
from app.providers.base import (
    ETFProvider, NotSupported, ProviderError, SourceCandidate, imposta_dati_obbligazione,
    segna_catalogo_completo,
)
from app.utils.parsing import classify_asset_type, is_valid_isin, parse_date, parse_number

log = logging.getLogger(__name__)

HOST = "www.assetmanagement.hsbc.co.uk"
BASE = f"https://{HOST}"
#: robots.txt di HSBC: "Crawl-delay: 2"
INTERVALLO_HOST = 2.0
HOLDINGS_URL = BASE + "/api/v1/download/document/{isin}/gb/en/holdings"
PAGINA_FONDO = BASE + "/en/individual-investor/funds/{isin}"
INDEX_MAX_AGE_HOURS = 24.0
#: pagine del catalogo (20 fondi ciascuna): 10 il 29/10/2026, margine per i nuovi fondi
PAGINE_MASSIME = 20
#: 2 = catalogo completo senza filtri (29/10/2026). Un catalogo salvato con regole
#: diverse si ricostruisce subito, senza aspettare che abbia 24 ore.
VERSIONE_CATALOGO = 2

#: Identificativi dei componenti della pagina "Funds" (pubblici, scritti nella pagina).
COMPONENTE_ELENCO = "e0FFNDg5MTJELUFEMzEtNEQ5RC04MzA4LTdBQzZERTgyQTc4Rn0="
PAGINA_INFO_ELENCO = {
    "country": "GB", "language": "EN", "investorType": "INDV",
    "tokenIssue": {"url": "/api/v1/token/issue"},
    "dataUrl": {"url": "/api/v1/nav/funds", "id": COMPONENTE_ELENCO},
    "fundDetailPageUrl": "/en/individual-investor/funds", "forceHttps": True,
}
SCHEDE_PROFILO = ("Overview", "Prices and fees", "Details", "Portfolio")
#: Quante altre classi dello stesso fondo provare quando il file "Holdings"
#: della classe richiesta manca o e' di un altro fondo (discover_holdings_source).
#: Misurato il 22/11/2026: Global Aggregate Bond ha 20 classi, 7 senza file.
MAX_CLASSI_SOSTITUTIVE = 8


def _data_hsbc(v) -> date | None:
    """'27 Oct 2026', '27/10/2026', numero seriale di Excel o datetime."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and 20000 < float(v) < 80000:
        from datetime import timedelta
        return date(1899, 12, 30) + timedelta(days=int(float(v)))
    testo = str(v).strip()
    m = re.match(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4})", testo)
    if m:
        from app.emittente.profilo import _data_en
        return _data_en(testo)
    return parse_date(testo)


class HSBCProvider(ETFProvider):
    key = "hsbc"
    display_name = "HSBC Asset Management"
    verified = True
    verification_note = N_("Catalogo ETF (API nav/funds), file delle posizioni del link "
                           "'Holdings' e profilo (API detail) verificati il 28/10/2026 su "
                           "IE00B4X9L533 e IE0000LWQBF2; catalogo completo (219 classi di "
                           "71 ETF) il 29/10/2026.")

    def __init__(self, http, store=None):
        super().__init__(http, store)
        self._token: dict[str, tuple[float, str]] = {}
        #: memoria della sessione per il file "Holdings": classi che rispondono 404
        #: e, per ogni fondo, la classe il cui file ha funzionato
        self._classi_senza_file: set[str] = set()
        self._classe_con_file: dict[str, str] = {}
        #: indirizzi che restituiscono il file di un ALTRO fondo (letto dal resolver:
        #: i dati salvati in passato da questi indirizzi non valgono piu')
        self.url_incoerenti: set[str] = set()
        limiter = getattr(http, "limiter", None)
        if limiter is not None and hasattr(limiter, "set_host_interval"):
            limiter.set_host_interval(HOST, INTERVALLO_HOST)

    # ------------------------------------------------------------ API
    def _token_per(self, componente: str) -> str | None:
        voce = self._token.get(componente)
        if voce is not None and time.monotonic() - voce[0] < 25 * 60:
            return voce[1]
        resp = self.http.post(BASE + "/api/v1/token/issue",
                              headers={"X-Country": "GB", "X-Language": "EN",
                                       "X-Component": componente}, retries=1)
        token = resp.text.strip()
        if not token or token.startswith("<") or token.count(".") != 2:
            raise ProviderError(N_("HSBC: token anonimo non rilasciato."))
        self._token[componente] = (time.monotonic(), token)
        return token

    def _api(self, percorso: str, componente: str, corpo: dict) -> dict:
        token = self._token_per(componente)
        resp = self.http.post(BASE + percorso, data=json.dumps(corpo),
                              headers={"Content-Type": "application/json",
                                       "Authorization": f"Bearer {token}"}, expect="json")
        try:
            dati = json.loads(resp.text)
        except ValueError as exc:
            raise ProviderError(N_("HSBC: risposta non JSON da {percorso}").format(
                percorso=percorso)) from exc
        return dati if isinstance(dati, dict) else {}

    # ------------------------------------------------------------ indice
    @staticmethod
    def righe_elenco(dati: dict) -> list[dict]:
        """Risposta di nav/funds (vista Prices) -> righe del catalogo."""
        righe = []
        for fondo in dati.get("funds") or []:
            for classe in fondo.get("shareClasses") or []:
                isin = str(classe.get("isin") or "").strip().upper()
                if not is_valid_isin(isin):
                    continue
                valori = {c.get("columnId"): c for c in classe.get("data") or []
                          if isinstance(c, dict)}
                nav = parse_number(str((valori.get("Nav") or {}).get("value") or "").strip())
                data_nav = _data_hsbc((valori.get("PriceDate") or {}).get("value"))
                valuta = None
                tendina = valori.get("DropDown_PriceCurrency") or {}
                for gruppo in tendina.get("groups") or []:
                    if str(gruppo.get("name") or "").lower().startswith("base"):
                        opzioni = gruppo.get("options") or []
                        if opzioni:
                            valuta = opzioni[0].get("value")
                nome_classe = str(classe.get("name") or "")
                if not valuta:
                    m = re.match(r"([A-Z]{3})\b", nome_classe)
                    valuta = m.group(1) if m else None
                nome = f"{fondo.get('name') or ''} - {nome_classe}".strip(" -")
                righe.append({"isin": isin, "provider_key": isin, "name": nome,
                              "ticker": None,
                              "payload": {"nav": nav, "valuta_nav": valuta,
                                          "data_nav": data_nav.isoformat() if data_nav else None,
                                          "fondo": fondo.get("name"), "classe": nome_classe}})
        return righe

    def _catalogo_attuale(self) -> bool:
        """Il catalogo salvato è stato costruito con le regole di questa versione?"""
        try:
            righe = self.store.provider_index_isins(self.key)
        except Exception:                             # noqa: BLE001
            return False
        return any((r.get("payload") or {}).get("versione_catalogo") == VERSIONE_CATALOGO
                   for r in righe)

    @staticmethod
    def e_un_etf(riga: dict) -> bool:
        """Riga del catalogo di un ETF (gli altri fondi HSBC sono OEIC e SICAV)."""
        nome = f"{(riga.get('payload') or {}).get('fondo') or ''} {riga.get('name') or ''}"
        return bool(re.search(r"\bETF\b", nome, re.I))

    def _ensure_index(self, force: bool = False) -> None:
        if self.store is None:
            return
        eta = self.store.provider_index_age_hours(self.key)
        if not force and eta is not None and eta < INDEX_MAX_AGE_HOURS \
                and self._catalogo_attuale():
            return
        # Elenco COMPLETO dei fondi, poi solo gli ETF. MISURATO il 29/10/2026: con il
        # filtro della pagina ("Yes") l'elenco ha 116 classi di ETF e manca, per
        # esempio, il Global Sukuk UCITS ETF (IE0000LWQBF2); senza filtri ci sono 186
        # fondi in 10 pagine, 219 classi di 71 ETF (tutti con "ETF" nel nome).
        righe: list[dict] = []
        completo = False
        for pagina in range(1, PAGINE_MASSIME + 1):
            corpo = {"appliedFilters": [], "paging": {"currentPage": pagina, "fundsPerPage": 20},
                     "view": "Prices", "searchTerm": [], "pageInformation": PAGINA_INFO_ELENCO}
            dati = self._api("/api/v1/nav/funds", COMPONENTE_ELENCO, corpo)
            righe.extend(self.righe_elenco(dati))
            try:
                if pagina >= int((dati.get("paging") or {}).get("totalPages") or 1):
                    completo = True           # arrivati all'ultima pagina dichiarata
                    break
            except (TypeError, ValueError):
                break
        righe = [r for r in righe if self.e_un_etf(r)]
        for r in righe:
            r["payload"]["versione_catalogo"] = VERSIONE_CATALOGO
        if righe:
            self.store.save_provider_index(self.key, righe)
            log.info("Catalogo HSBC aggiornato: %d classi di ETF", len(righe))
            if completo:
                # dalla 1.10.0: tutte le pagine lette, vedi analytics/chiusure.py
                segna_catalogo_completo(self.store, self.key, len(righe))

    # ------------------------------------------------------------ resolve
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        isin = isin.strip().upper()
        if not is_valid_isin(isin) or isin[:2] not in ("IE", "LU", "GB"):
            return None
        try:
            self._ensure_index()
        except Exception as exc:                      # noqa: BLE001
            log.warning("Catalogo HSBC non aggiornato: %s", exc)
        rec = self.store.lookup_provider_index(isin, self.key) if self.store else None
        if rec is None:
            return None
        pl = rec.get("payload") or {}
        return ETFMetadata(isin=isin, name=rec.get("name"), provider=self.display_name,
                           provider_key=isin, currency=pl.get("valuta_nav"),
                           replication=ReplicationMethod.UNKNOWN,
                           product_page_url=PAGINA_FONDO.format(isin=isin.lower()),
                           holdings_source_url=HOLDINGS_URL.format(isin=isin.lower()),
                           aggiornato_il=datetime.now())

    # ----------------------------------------------------------- holdings
    def classi_stesso_fondo(self, isin: str) -> tuple[str | None, list[dict]]:
        """(nome del fondo, altre classi dello stesso fondo nel catalogo ufficiale).

        Prima le classi quotate (senza "UNLISTED" nel nome), poi le altre.
        """
        if self.store is None:
            return None, []
        try:
            righe = self.store.provider_index_isins(self.key)
        except Exception:                             # noqa: BLE001
            return None, []
        rec = next((r for r in righe if r.get("isin") == isin), None)
        fondo = ((rec or {}).get("payload") or {}).get("fondo")
        if not fondo:
            return None, []
        altre = [r for r in righe if r.get("isin") != isin
                 and (r.get("payload") or {}).get("fondo") == fondo]
        altre.sort(key=lambda r: ("unlisted" in str(r.get("name") or "").lower(), r["isin"]))
        return fondo, altre

    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        if not meta.isin:
            raise NotSupported(N_("ISIN mancante."))
        fondo, altre = self.classi_stesso_fondo(meta.isin.upper())
        out = [SourceCandidate(HOLDINGS_URL.format(isin=meta.isin.lower()),
                               SourceType.OFFICIAL_FILE,
                               N_("File ufficiale delle posizioni (link 'Holdings')"), "primary",
                               fondo=fondo)]
        # Dalla 1.6.0. MISURATO IL 22/11/2026 sull'intero catalogo HSBC: il file
        # "Holdings" e' quello del FONDO (di norma identico, byte per byte, per
        # tutte le classi che lo hanno), ma per 49 classi di 18 fondi - classi
        # "UNLISTED", alcune classi coperte dal cambio - il link risponde HTTP 404
        # mentre altre classi dello stesso fondo lo pubblicano. Si prova allora il
        # file di un'altra classe dello STESSO fondo del catalogo ufficiale; il
        # file deve riportare lo stesso nome del fondo, e la scheda lo dichiara.
        # Prima la classe che ha gia' funzionato in questa sessione; mai quelle
        # che hanno gia' risposto 404.
        buona = self._classe_con_file.get(fondo or "")
        altre = [r for r in altre if r["isin"] not in self._classi_senza_file]
        altre.sort(key=lambda r: r["isin"] != buona)
        for r in altre[:MAX_CLASSI_SOSTITUTIVE]:
            out.append(SourceCandidate(
                HOLDINGS_URL.format(isin=r["isin"].lower()), SourceType.OFFICIAL_FILE,
                N_("File ufficiale delle posizioni del fondo (link 'Holdings' della classe "
                   "{classe})").format(classe=r['isin']),
                "secondary", classe=r["isin"], fondo=fondo))
        return out

    @staticmethod
    def nome_fondo_nel_file(righe: list[list]) -> str | None:
        """Nome del fondo scritto nel file: riga "Name" (.xls) o colonna FundName (.xlsx)."""
        for r in righe[:40]:
            if r and str(r[0] or "").strip().lower() == "name" and len(r) > 1 and r[1]:
                return str(r[1]).strip()
            celle = [re.sub(r"[^a-z]", "", str(c or "").lower()) for c in r]
            if "fundname" in celle:
                j = celle.index("fundname")
                for r2 in righe[righe.index(r) + 1:]:
                    if j < len(r2) and str(r2[j] or "").strip():
                        return str(r2[j]).strip()
                return None
        return None

    #: Parole che il catalogo e il file scrivono a volte si' e a volte no per lo
    #: STESSO fondo. MISURATO IL 22/11/2026 sull'intero catalogo HSBC: il file di
    #: "HSBC FTSE EPRA NAREIT DEVELOPED CLIMATE PARIS ALIGNED UCITS ETF" si chiama
    #: "HSBC FTSE EPRA NAREIT Developed Paris Aligned UCITS ETF". Ogni altra
    #: differenza, anche di una sola lettera ("MSCI China" / "MSCI China A"), vuol
    #: dire un altro fondo.
    PAROLE_FACOLTATIVE = frozenset({"climate"})
    #: Il nome della societa' ombrello davanti a quello del fondo, a volte si' e a
    #: volte no ("HSBC ETFs PLC - HSBC MSCI World Climate Paris Aligned UCITS ETF"
    #: nel file, "HSBC MSCI WORLD CLIMATE PARIS ALIGNED UCITS ETF" nel catalogo).
    _OMBRELLO = re.compile(r"^\s*([^-]*\b(?:plc|icav|sicav)\b[^-]*?)\s+-\s+", re.I)

    @classmethod
    def stesso_fondo(cls, atteso: str, nel_file: str | None) -> bool:
        def parole(s):
            s = cls._OMBRELLO.sub("", str(s or ""), count=1)
            return set(re.findall(r"[a-z0-9]+", s.lower()))
        if not nel_file:
            return True                     # il file non lo scrive: nessuna smentita
        a, b = parole(atteso), parole(nel_file)
        if not a or not b:
            return False
        return (a ^ b) <= cls.PAROLE_FACOLTATIVE

    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        from app.networking.http import HttpError
        classe = cand.fetch_kwargs.get("classe")
        try:
            resp = self.http.get(cand.url)
        except HttpError as exc:
            if getattr(exc, "status", None) == 404:
                self._classi_senza_file.add(classe or meta.isin.upper())
            raise
        contenuto = resp.content
        if resp.looks_like_html() or len(contenuto) < 200:
            raise ProviderError(
                N_("HSBC: il link 'Holdings' non ha restituito un foglio di calcolo."))
        # Identita' del file, per OGNI file (dalla 1.6.0). MISURATO IL 22/11/2026: il
        # link della classe IE000Z4OYPZ6 (MSCI China A, USD Acc) restituisce il file
        # di "HSBC MSCI China UCITS ETF" e quello di IE0007P4PBU1 (MSCI China, USD
        # Acc) il file di "HSBC MSCI CHINA A UCITS ETF". Il catalogo e' coerente con
        # i NAV (11,03 come le altre classi China A; 7,31 come China): e' il link a
        # puntare al fondo sbagliato. Il nome del fondo scritto nel file deve quindi
        # coincidere con quello del catalogo, altrimenti il file e' scartato.
        fondo = cand.fetch_kwargs.get("fondo") or ""
        if fondo:
            try:
                nel_file = self.nome_fondo_nel_file(self.leggi_righe(contenuto))
            except ProviderError:
                nel_file = None                        # lo segnalera' parse()
            if not self.stesso_fondo(fondo, nel_file):
                self.url_incoerenti.add(cand.url)
                raise ProviderError(
                    N_("HSBC: il file pubblicato per la classe {classe} riguarda il "
                       "fondo «{nel_file}», ma nel catalogo HSBC la classe appartiene al fondo "
                       "«{fondo}»: file scartato (incoerenza della fonte).").format(
                        classe=classe or meta.isin, nel_file=nel_file, fondo=fondo))
        estensione = "xlsx" if contenuto[:2] == b"PK" else "xls"
        raw_path = None
        if self.store is not None:
            raw_path = self.store.save_raw(meta.isin, self.key, None, contenuto, estensione)
        snap = self.parse(meta, contenuto)
        if fondo:
            self._classe_con_file[fondo] = classe or meta.isin.upper()
        if classe:
            snap.warnings.append(
                N_("Per la classe {isin} HSBC non pubblica un file delle posizioni "
                   "utilizzabile (il motivo è nella nota sulla fonte primaria): sono usate le "
                   "posizioni del fondo «{fondo}» dal file della classe {classe}.").format(
                    isin=meta.isin, fondo=fondo, classe=classe) + " "
                + N_("Le posizioni sono quelle del fondo, comuni a tutte le classi; "
                     "l'eventuale copertura del cambio della classe non compare nel file."))
        snap.file_hash = resp.sha256
        snap.raw_path = raw_path
        snap.source_url = cand.url
        snap.source_type = cand.source_type
        snap.method = cand.method
        snap.download_timestamp = datetime.now()
        if raw_path and snap.holdings_date and self.store is not None:
            snap.raw_path = self.store.save_raw(meta.isin, self.key, snap.holdings_date,
                                                contenuto, estensione)
        return snap

    @staticmethod
    def leggi_righe(contenuto: bytes) -> list[list]:
        if contenuto[:2] == b"PK":
            from app.utils.xlsxread import read_sheet_rows
            righe, _ = read_sheet_rows(contenuto)
            return righe
        try:
            import xlrd
        except ImportError as exc:                    # pragma: no cover
            raise ProviderError(
                N_("Lettura dei file .xls non disponibile (manca xlrd).")) from exc
        try:
            wb = xlrd.open_workbook(file_contents=contenuto)
        except Exception as exc:                      # noqa: BLE001
            raise ProviderError(N_("File HSBC .xls non leggibile: {errore}").format(
                errore=exc)) from exc
        sh = wb.sheet_by_index(0)
        return [sh.row_values(r) for r in range(sh.nrows)]

    def parse(self, meta: ETFMetadata, contenuto: bytes) -> HoldingsSnapshot:
        righe = self.leggi_righe(contenuto)

        def norma(v):
            return re.sub(r"[^a-z]", "", str(v or "").lower())

        intestazione = None
        for i, r in enumerate(righe[:40]):
            celle = {norma(c) for c in r}
            if ("securityname" in celle or "securitynametpaprovided" in celle) and \
                    ("weighting" in celle or "marketvalue" in celle):
                intestazione = i
                break
        if intestazione is None:
            for i, r in enumerate(righe[:40]):
                celle = {norma(c) for c in r}
                if {"assettype", "issuername", "amortizedvalue"} <= celle:
                    return self.parse_fondo_monetario(meta, righe, i)
            raise ProviderError(N_("HSBC: intestazione delle posizioni non trovata."))
        colonne = {norma(c): j for j, c in enumerate(righe[intestazione]) if norma(c)}

        def g(r, *nomi):
            for n in nomi:
                j = colonne.get(n)
                if j is not None and j < len(r):
                    return r[j]
            return None

        # data delle posizioni: riga "Date" sopra l'intestazione o colonna PortfolioDate
        data_pos = None
        for r in righe[:intestazione]:
            if r and norma(r[0]) == "date" and len(r) > 1:
                data_pos = _data_hsbc(r[1])
        corpo = righe[intestazione + 1:]
        if data_pos is None:
            for r in corpo:
                data_pos = _data_hsbc(g(r, "portfoliodate"))
                if data_pos:
                    break
        con_peso = "weighting" in colonne or "weight" in colonne
        totale_mv = 0.0
        if not con_peso:
            totale_mv = sum(parse_number(g(r, "marketvalue")) or 0.0 for r in corpo
                            if str(g(r, "securityname", "securitynametpaprovided") or "").strip())
            if not totale_mv:
                raise ProviderError(N_("HSBC: file senza pesi e senza valori di mercato."))
        classe_fondo = str(meta.asset_class or "").lower()
        holdings: list[Holding] = []
        for r in corpo:
            nome = str(g(r, "securityname", "securitynametpaprovided") or "").strip()
            if not nome:
                continue
            if con_peso:
                peso = parse_number(g(r, "weighting", "weight"))
            else:
                mv = parse_number(g(r, "marketvalue"))
                peso = 100.0 * mv / totale_mv if mv is not None else None
            if peso is None:
                continue
            isin = str(g(r, "isin") or "").strip().upper() or None
            if isin and not is_valid_isin(isin):
                isin = None
            cusip = str(g(r, "cusip") or "").strip() or None
            scadenza = _data_hsbc(g(r, "maturitydate"))
            cedola = parse_number(g(r, "coupon"))
            tipo = classify_asset_type(None, name=nome)
            if tipo == AssetType.UNKNOWN:
                if scadenza is not None and scadenza.year < 2190:
                    tipo = AssetType.BOND
                elif scadenza is not None:          # perpetue (31/12/2199)
                    tipo = AssetType.BOND
                elif isin or cusip:
                    tipo = AssetType.BOND if "bond" in classe_fondo or "fixed" in classe_fondo \
                        else AssetType.EQUITY
                elif re.search(r"\bcash\b|ctrl|control|receivable|payable|accrued|fx |"
                               r"spot fx|liability|margin|settlement|outstanding|"
                               r"subscriptions|redemptions|\bfees?\b|purification", nome, re.I):
                    tipo = AssetType.CASH
                elif re.search(r"\brights?\b|\bcvr\b|warrant", nome, re.I):
                    tipo = AssetType.DERIVATIVE
            paese_raw = g(r, "country")
            paese = normalize_country(paese_raw) if paese_raw else None
            h = Holding(etf_isin=meta.isin, name=nome, weight=float(peso), security_isin=isin,
                        cusip=cusip, country_raw=str(paese_raw) if paese_raw else None,
                        country_normalized=paese,
                        country_origin=(DataOrigin.NORMALIZED if paese else
                                        DataOrigin.PROVIDER if paese_raw else DataOrigin.MISSING),
                        asset_type=tipo,
                        currency=(str(g(r, "localcurrencycode", "portfoliobasecurrency") or "")
                                  .strip() or None),
                        market_value=parse_number(g(r, "marketvalue")),
                        shares=parse_number(g(r, "numberofshare", "numberofshares")))
            if tipo == AssetType.BOND:
                imposta_dati_obbligazione(h, scadenza=scadenza if scadenza and scadenza.year < 2190
                                          else None, cedola=cedola)
            holdings.append(h)
        if not holdings:
            raise ProviderError(N_("HSBC: nessuna posizione leggibile."))
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=data_pos,
                                provider=self.display_name, status=FetchStatus.OK)
        snap.basket_kind = BasketKind.PORTFOLIO
        snap.replication = ReplicationMethod.UNKNOWN
        if not con_peso:
            snap.warnings.append(N_("HSBC non pubblica il peso dei titoli in questo file: i pesi "
                                    "sono calcolati come valore di mercato del titolo / valore "
                                    "di mercato totale del file."))
        if data_pos is None:
            snap.warnings.append(N_("Il file HSBC non indica la data delle posizioni."))
        return snap

    #: Tipi di strumento del file dei fondi monetari che sono liquidita' (depositi,
    #: conti, pronti contro termine); tutti gli altri sono titoli di debito a breve.
    _TIPI_LIQUIDITA_MONETARIO = {"cash", "deposit", "repo", "reverserepo", "timedeposit"}

    def parse_fondo_monetario(self, meta: ETFMetadata, righe: list[list],
                              intestazione: int) -> HoldingsSnapshot:
        """File mensile dei fondi monetari HSBC (dalla 1.6.0).

        MISURATO IL 22/11/2026 su HSBC Euro Liquidity Fund - UCITS ETF
        (IE0004L7EQG2) e HSBC Sterling Liquidity Fund - UCITS ETF (IE000J4HXHK1):
        il link "Holdings" restituisce il prospetto MENSILE dell'intero fondo
        monetario (la classe ETF è una classe del fondo). In testa: nome del
        fondo, "Portfolio holdings listing", la data; poi le colonne Asset Type,
        ISIN, Issuer Name, Issuer type, Ultimate Parent Company, Country Risk,
        Nominal, Amortized Value, %, Effective Maturity. La colonna "%" è una
        FRAZIONE (somma 1,0000 su entrambi i file); le righe finiscono alla
        prima riga senza tipo, seguita dal totale e dalle note legali.
        """
        def norma(v):
            return re.sub(r"[^a-z]", "", str(v or "").lower())

        colonne = {norma(c): j for j, c in enumerate(righe[intestazione]) if norma(c)}
        j_peso = next((j for j, c in enumerate(righe[intestazione])
                       if str(c or "").strip() == "%"), None)
        if j_peso is None:
            raise ProviderError(N_("HSBC (fondo monetario): colonna '%' non trovata."))

        def g(r, nome):
            j = colonne.get(nome)
            return r[j] if j is not None and j < len(r) else None

        # La data delle posizioni e' nella colonna A sotto il titolo; in altre
        # colonne della testata ci sono altre date (tabella del NAV del giorno prima).
        data_pos = None
        for r in righe[:intestazione]:
            if r and isinstance(r[0], (datetime, date)):
                data_pos = _data_hsbc(r[0])
                break
        nome_fondo = str(righe[0][0]).strip() if righe and righe[0] and righe[0][0] else None
        corpo = []
        for r in righe[intestazione + 1:]:
            tipo_raw = str(g(r, "assettype") or "").strip()
            if not tipo_raw:
                break                                  # fine della tabella delle posizioni
            peso = parse_number(r[j_peso] if j_peso < len(r) else None)
            if peso is None:
                continue
            corpo.append((r, tipo_raw, peso))
        if not corpo:
            raise ProviderError(N_("HSBC (fondo monetario): nessuna posizione leggibile."))
        somma = sum(p for _, _, p in corpo)
        # unita' DICHIARATA (frazione) e controllata: se la somma non e' vicina a 1
        # il file non e' quello misurato e i pesi non si interpretano a caso
        if not 0.97 <= somma <= 1.03:
            raise ProviderError(N_("HSBC (fondo monetario): la colonna '%' somma {somma}, "
                                   "non 1: unità dei pesi non riconosciuta.").format(
                                       somma=f"{somma:.4f}"))
        holdings: list[Holding] = []
        for r, tipo_raw, peso in corpo:
            emittente = str(g(r, "issuername") or "").strip() or tipo_raw
            isin = str(g(r, "isin") or "").strip().upper() or None
            if isin and not is_valid_isin(isin):
                isin = None                            # "NONE" per depositi e repo
            tipo = (AssetType.CASH if norma(tipo_raw) in self._TIPI_LIQUIDITA_MONETARIO
                    else AssetType.BOND)
            paese_raw = g(r, "countryrisk")
            paese = normalize_country(str(paese_raw)) if paese_raw else None
            h = Holding(etf_isin=meta.isin, name=f"{emittente} - {tipo_raw}",
                        weight=100.0 * peso, security_isin=isin,
                        country_raw=str(paese_raw) if paese_raw else None,
                        country_normalized=paese,
                        country_origin=(DataOrigin.NORMALIZED if paese else
                                        DataOrigin.PROVIDER if paese_raw else DataOrigin.MISSING),
                        asset_type=tipo,
                        currency=(str(g(r, "currency") or "").strip() or None),
                        market_value=parse_number(g(r, "amortizedvalue")))
            if tipo == AssetType.BOND:
                # scadenza LEGALE ("Final Maturity"); "Effective Maturity" e' la data
                # del prossimo ricalcolo della cedola per i titoli a tasso variabile
                imposta_dati_obbligazione(
                    h, scadenza=(_data_hsbc(g(r, "finalmaturity"))
                                 or _data_hsbc(g(r, "effectivematurity"))),
                    cedola=parse_number(g(r, "coupon")))
            holdings.append(h)
        snap = HoldingsSnapshot(etf_isin=meta.isin, holdings=holdings, holdings_date=data_pos,
                                provider=self.display_name, status=FetchStatus.OK)
        snap.basket_kind = BasketKind.PORTFOLIO
        snap.replication = ReplicationMethod.UNKNOWN
        snap.warnings.append(
            (N_("Prospetto MENSILE delle posizioni dell'intero fondo monetario «{fondo}»: "
                "la classe ETF è una classe del fondo.").format(fondo=nome_fondo)
             if nome_fondo else
             N_("Prospetto MENSILE delle posizioni dell'intero fondo monetario: "
                "la classe ETF è una classe del fondo."))
            + " "
            + N_("Pesi pubblicati come frazione del totale, qui in percentuale; "
                 "depositi e pronti contro termine come liquidità, gli altri strumenti come "
                 "titoli di debito a breve."))
        if data_pos is None:
            snap.warnings.append(N_("Il file HSBC non indica la data delle posizioni."))
        return snap

    # ------------------------------------------------------------ profilo
    def profilo(self, meta: ETFMetadata):
        from app.emittente.profilo import ORE_VALIDITA_NAV, ProfiloETF, testo_pulito
        isin = meta.isin.upper()
        url = PAGINA_FONDO.format(isin=isin.lower())
        pagina = self.pagina(url).text or ""
        ids = dict(re.findall(r"(\w+Url):\s*\{\s*'url'\s*:\s*'[^']+',\s*'id'\s*:\s*'([^']+)'",
                              pagina))
        if not ids.get("presentationUrl") or isin not in pagina.upper():
            return None
        info = {"country": "GB", "language": "EN", "investorType": "INDV", "shareId": isin,
                "tokenIssue": {"url": "/api/v1/token/issue"},
                "presentationUrl": {"url": "/api/v1/detail/presentation",
                                    "id": ids["presentationUrl"]},
                "fundNavUrl": "/en/individual-investor/funds",
                "fundDetailPageUrl": "/en/individual-investor/funds", "forceHttps": True}
        pres = self._api("/api/v1/detail/presentation", ids["presentationUrl"],
                         {"pageInformation": info})
        voci: dict[str, tuple[str, str]] = {}           # titolo -> (valore, titolo sezione)
        for scheda in pres.get("tabs") or []:
            if scheda.get("title") not in SCHEDE_PROFILO:
                continue
            for sez in scheda.get("sections") or []:
                if sez.get("type") != "List":
                    continue
                req = sez.get("requestUrl") or {}
                percorso = "/api/" + str(req.get("url", "")).split("/api/", 1)[-1]
                corpo = dict(sez.get("payload") or {})
                corpo["pageInformation"] = info
                try:
                    lista = self._api(percorso, req.get("id", ""), corpo)
                except Exception as exc:              # noqa: BLE001
                    log.info("HSBC: sezione del profilo non letta (%s)", exc)
                    continue
                for it in lista.get("items") or []:
                    titolo = str(it.get("title") or "").strip()
                    if titolo and titolo not in voci:
                        voci[titolo] = (str(it.get("value") or "").strip(),
                                        str(lista.get("title") or ""))

        def v(*nomi):
            for n in nomi:
                if voci.get(n) and voci[n][0]:
                    return testo_pulito(voci[n][0])
            return None

        p = ProfiloETF(isin=isin, emittente=self.display_name, fonte_url=url, fonti=[url])
        p.nome = meta.name or (pres.get("fundInformation") or {}).get("title")
        p.obiettivo = v("Investment objective")
        p.lingua_obiettivo = "en" if p.obiettivo else None
        politica = v("Investment policy")
        if politica:
            p.punti_chiave = [politica]
        p.indice = (v("Reference Benchmark", "Benchmark") or "").replace("100% ", "").strip() or None
        p.classe = v("Asset class")
        p.area = v("Investment region")
        p.proventi = v("Dividend treatment")
        p.domicilio = v("Fund domicile")
        p.valuta = v("Fund base currency")
        p.data_lancio = _data_hsbc(v("Share class launch date", "Fund launch date"))
        ocf = v("Ongoing charge figure (OCF)", "Ongoing charges figure", "OCF")
        p.ter = parse_number(ocf) if ocf else None
        n = parse_number(v("No. of holdings ex cash", "Number of holdings"))
        p.n_posizioni = int(n) if n is not None else None
        pe = parse_number(v("P/E", "Price/earnings ratio"))
        if pe is not None:
            p.pe, p.base_pe = pe, N_("fondo")
            # HSBC non dice se gli utili sono storici o attesi
            p.tipo_pe = N_("del fondo (metodo non indicato dall'emittente)")
            sezione = voci.get("P/E", ("", ""))[1]
            md = re.search(r"\(\s*(\d{1,2}\s+[A-Za-z]{3}\s+\d{4})\s*\)", sezione)
            p.data_valutazioni = _data_hsbc(md.group(1)) if md else None
        # NAV dal catalogo (vista Prices), con la sua data: il catalogo si
        # riscarica se ha piu' di ORE_VALIDITA_NAV ore (il NAV cambia ogni giorno)
        try:
            eta = self.store.provider_index_age_hours(self.key) if self.store else None
            if eta is None or eta > ORE_VALIDITA_NAV:
                self._ensure_index(force=True)
        except Exception as exc:                      # noqa: BLE001
            log.info("Catalogo HSBC non aggiornato per il NAV: %s", exc)
        rec = self.store.lookup_provider_index(isin, self.key) if self.store else None
        pl = (rec or {}).get("payload") or {}
        if pl.get("nav"):
            p.nav = parse_number(pl.get("nav"))
            p.valuta_nav = pl.get("valuta_nav")
            p.data_nav = _data_hsbc(pl.get("data_nav"))
            p.fonte_nav = N_("{url} (vista Prices)").format(url=BASE + "/api/v1/nav/funds")
        return None if p.vuoto else p

    def aggiorna_nav(self, isin: str) -> None:
        """Il NAV arriva dal catalogo: per averlo del giorno si riscarica il catalogo."""
        try:
            self._ensure_index(force=True)
        except Exception as exc:                      # noqa: BLE001
            log.info("Catalogo HSBC non aggiornato per il NAV di %s: %s", isin, exc)
