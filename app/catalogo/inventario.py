"""Inventario degli ETF degli emittenti supportati (dalla 1.6.0).

PERIMETRO. ETF UCITS degli emittenti che il programma sa leggere, come li
elencano i loro cataloghi ufficiali pubblici per l'investitore europeo:

  Amundi       API prodotti (universo completo), replica dichiarata nel campo
               FUND_REPLICATION_METHODOLOGY;
  Xtrackers    dalla 1.11.0 solo le sitemap it-it, de-de ed en-gb (indicate nel
               robots.txt di DWS proprio per i programmi): ISIN, nome dall'indirizzo
               della pagina, replica sintetica se il nome contiene "Swap". La scheda
               JSON (/api/) e i file dei costituenti (/etfdata/) sono esclusi dal
               robots.txt e NON vengono letti;
  iShares      catalogo dei siti UK, IT e NL; la replica non è nel catalogo:
               si legge nella pagina di prodotto per i prodotti il cui nome
               ufficiale contiene "Swap" (gli unici candidati a una replica non
               fisica), gli altri restano "non dichiarata nel catalogo";
  SPDR         fund finder (sezioni ETF UCITS) + "Replication Method" della pagina;
  Vanguard     catalogo (solo ETF domiciliati in Irlanda, cioè UCITS) +
               "Investment method" della pagina;
  HSBC         catalogo delle classi; la replica non è pubblicata in forma leggibile.

Non sono nel perimetro automatico: J.P. Morgan (nessun catalogo pubblico usato
dal programma: gli ETF si riconoscono quando li si aggiunge), UBS e WisdomTree
(i loro siti rifiutano i programmi: dalla 1.11.0 non sono interrogati), VanEck (risoluzione ISIN non
verificata), Fidelity (robots.txt), Invesco e altri (non supportati).

UNITÀ. Una voce per CLASSE, identificata dall'ISIN. Il fondo e la quotazione
(ticker, borsa) sono attributi della classe: due ticker della stessa classe non
producono due voci, e due classi dello stesso fondo restano due voci.

STATO. "nel catalogo" (presente nell'ultima lettura), "nuovo" (comparso
nell'ultima lettura), "non più nel catalogo" (c'era e ora manca: prodotto
cessato, fuso o ritirato - l'inventario non indovina quale dei tre). Un cambio
di nome viene registrato con il nome precedente.

"Presente nel catalogo" NON vuol dire "composizione completa disponibile": la
colonna della composizione dice cosa ci si aspetta dalla fonte, e la verifica
(tools/verifica_catalogo.py) scrive cosa è stato davvero scaricato e quando.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime

from app.analytics.leva import leggi_leva
from app.analytics.replica import ETICHETTE, replica_da_testo
from app.i18n import N_
from app.models.core import ReplicationMethod
from app.utils.parsing import is_valid_isin

log = logging.getLogger(__name__)

STATO_PRESENTE = N_("nel catalogo")
STATO_NUOVO = N_("nuovo nel catalogo")
STATO_ASSENTE = N_("non più nel catalogo (cessato, fuso o ritirato)")

#: fonte della replica (testi mostrati all'utente)
FONTE_CATALOGO = N_("catalogo/API dell'emittente")
FONTE_PAGINA = N_("pagina di prodotto dell'emittente")
FONTE_NESSUNA = N_("non dichiarata nel catalogo")
#: dalla 1.11.0 (Xtrackers): "Swap" nel nome del prodotto
FONTE_NOME = N_("nome del prodotto")

#: Domicili dei fondi UCITS (Spazio economico europeo), come li scrivono i cataloghi
#: (inglese, italiano, codici). Un prodotto domiciliato altrove (es. Hong Kong
#: nell'universo Amundi) resta nell'inventario ma e' marcato fuori perimetro.
DOMICILI_UCITS = {
    "ireland", "irlanda", "ie", "luxembourg", "lussemburgo", "lu", "france", "francia", "fr",
    "germany", "germania", "de", "netherlands", "paesi bassi", "nl", "austria", "at", "spain",
    "spagna", "es", "italy", "italia", "it", "sweden", "svezia", "se", "belgium", "belgio", "be",
    "finland", "finlandia", "fi", "denmark", "danimarca", "dk", "norway", "norvegia", "no",
    "liechtenstein", "li", "portugal", "portogallo", "pt",
    # come li scrivono i siti olandese, tedesco e francese degli emittenti
    "ierland", "duitsland", "luxemburg", "frankrijk", "nederland", "oostenrijk", "spanje",
    "italië", "zweden", "irland", "deutschland", "frankreich", "niederlande", "österreich",
    "spanien", "italien", "schweden", "irlande", "allemagne", "pays-bas", "autriche", "espagne",
    "italie", "suède", "republic of ireland", "grand duchy of luxembourg",
}
_ISIN_URL = re.compile(r"/([A-Z]{2}[A-Z0-9]{9}\d)(?:[-/]|$)")
_ETC_ETN = re.compile(r"\bET[CNP]\b", re.I)


def e_titolo_non_fondo(nome: str | None) -> bool:
    """ETC, ETN o ETP secondo il nome ufficiale (es. "iShares Bitcoin ETP",
    "Amundi Physical Gold ETC"): titoli di debito, non fondi, senza un elenco di
    posizioni da scomporre. Un nome con "UCITS ETF" è sempre un fondo."""
    testo = nome or ""
    return bool(_ETC_ETN.search(testo)) and not re.search(r"\bUCITS\s+ETF\b", testo, re.I)
#: Codici ISO dei paesi dello Spazio economico europeo (prefisso ISIN)
_PAESI_SEE = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU",
              "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES",
              "SE", "IS", "LI", "NO"}


@dataclass
class VoceCatalogo:
    emittente: str
    isin: str
    nome: str | None = None
    fondo: str | None = None              # fondo, se l'emittente lo indica separatamente
    classe: str | None = None             # classe (Acc, Dist, 1C, ...)
    ticker: str | None = None
    borsa: str | None = None
    asset_class: str | None = None
    domicilio: str | None = None          # come lo scrive l'emittente
    replica: str = ReplicationMethod.UNKNOWN.value
    fonte_replica: str = FONTE_NESSUNA
    testo_replica: str | None = None
    leva: str | None = None
    stato: str = STATO_PRESENTE
    composizione_attesa: str = ""
    note: list[str] = field(default_factory=list)
    nome_precedente: str | None = None
    prima_vista: str | None = None        # ISO
    aggiornato_il: str | None = None      # ISO: ultima lettura del catalogo
    #: esito dell'ultima verifica delle posizioni (tools/verifica_catalogo.py)
    verifica: dict = field(default_factory=dict)

    @property
    def perimetro(self) -> str:
        """Dentro il perimetro (fondi UCITS domiciliati nello Spazio economico europeo)?"""
        # Gli ETC/ETN/ETP (oro, argento, carbonio, bitcoin...) sono titoli di debito
        # emessi da una societa' veicolo, NON fondi UCITS, anche se domiciliati in
        # Irlanda: non hanno un elenco di posizioni (verificato il 22/11/2026: iShares
        # Physical Gold/Silver/Platinum ETC -> HTTP 500 sul file delle posizioni;
        # Amundi Physical Gold ETC e Amundi Bitcoin ETP -> nessuna composizione).
        if e_titolo_non_fondo(self.nome):
            return N_("fuori perimetro (ETC/ETN/ETP: titolo di debito, non un fondo UCITS)")
        if not self.domicilio:
            # Alcuni cataloghi (Xtrackers, HSBC, SPDR) non scrivono il domicilio. Per
            # un fondo il prefisso dell'ISIN e' il paese del fondo: si usa, DICHIARANDO
            # che e' dedotto (gli ETC, che possono avere un ISIN di un altro paese,
            # sono gia' esclusi sopra).
            if (self.isin or "")[:2].upper() in _PAESI_SEE:
                return N_("UCITS (SEE, domicilio dedotto dal prefisso ISIN)")
            return N_("domicilio non indicato")
        d = str(self.domicilio).strip().lower()
        if d in DOMICILI_UCITS:
            return N_("UCITS (SEE)")
        return N_("fuori perimetro (domicilio {domicilio})").format(domicilio=self.domicilio)

    @property
    def replica_etichetta(self) -> str:
        try:
            return ETICHETTE[ReplicationMethod(self.replica)]
        except ValueError:
            return ETICHETTE[ReplicationMethod.UNKNOWN]


#: Che cosa ci si aspetta dalla fonte, per emittente e replica. NON e' un
#: risultato: il risultato e' nella colonna della verifica.
def composizione_attesa(emittente_key: str, replica: str) -> str:
    # Dalla 1.9.0 ogni combinazione e' un testo intero (da tradurre): le frasi
    # con i due punti non si possono tradurre una per una.
    if replica == ReplicationMethod.SYNTHETIC.value:
        return {
            "amundi": N_("Solo patrimonio detenuto (paniere sostitutivo o collaterale): esposizione "
                         "economica non pubblicata riga per riga. L'indice: ripartizione per "
                         "paesi e settori nel report mensile."),
        }.get(emittente_key, N_("Solo patrimonio detenuto (paniere sostitutivo o collaterale): "
                                "esposizione economica non pubblicata riga per riga."))
    if replica == ReplicationMethod.HYBRID.value:
        return N_("Componenti del patrimonio pubblicate senza le rispettive quote: esposizione "
                  "totale non ricostruibile.")
    if replica == ReplicationMethod.UNKNOWN.value:
        return {
            "xtrackers": N_("Posizioni complete nel file dell'emittente, da scaricare con il "
                            "browser e importare (robots.txt di DWS). Replica non dichiarata: "
                            "la natura del file si verifica all'import."),
            "hsbc": N_("Posizioni complete dall'emittente (file XLS/XLSX). Replica non "
                       "dichiarata: la natura del file si verifica al download."),
        }.get(emittente_key, N_("Posizioni complete pubblicate dall'emittente. Replica non "
                                "dichiarata: la natura del file si verifica al download."))
    return {
        "xtrackers": N_("Posizioni complete nel file dell'emittente, da scaricare con il "
                        "browser e importare (robots.txt di DWS)."),
        "hsbc": N_("Posizioni complete dall'emittente (file XLS/XLSX)."),
    }.get(emittente_key, N_("Posizioni complete pubblicate dall'emittente."))


# ------------------------------------------------------------------ raccolta
def _amundi(prov, progress, annulla) -> list[VoceCatalogo]:
    from app.providers.amundi import CHARACTERISTICS
    data = prov._post({})
    ids = [str(p.get("productId") or "").strip().upper() for p in data.get("products", [])]
    ids = [i for i in ids if is_valid_isin(i)]
    out: list[VoceCatalogo] = []
    lotto = 50
    for k in range(0, len(ids), lotto):
        if annulla():
            break
        progress(k, len(ids), "Amundi", N_("caratteristiche {da}-{a}").format(
            da=k + 1, a=min(k + lotto, len(ids))))
        risp = prov._post({"productIds": ids[k:k + lotto],
                           "characteristics": CHARACTERISTICS + ["FUND_NAME"]})
        for p in risp.get("products") or []:
            ch = p.get("characteristics") or {}
            isin = str(ch.get("ISIN") or p.get("productId") or "").upper()
            if not is_valid_isin(isin):
                continue
            testo = ch.get("FUND_REPLICATION_METHODOLOGY")
            rep = replica_da_testo(testo)
            out.append(VoceCatalogo(
                emittente=prov.display_name, isin=isin, nome=ch.get("SHARE_MARKETING_NAME"),
                fondo=ch.get("FUND_NAME") or None, classe=ch.get("SHARE_TYPE"),
                ticker=ch.get("MNEMO"), asset_class=ch.get("ASSET_CLASS"),
                domicilio=ch.get("FUND_DOMICILIATION_COUNTRY") or None,
                replica=rep.value,
                fonte_replica=FONTE_CATALOGO if testo else FONTE_NESSUNA,
                testo_replica=testo))
    return out


def isin_da_sitemap(testo: str) -> dict[str, str]:
    """ISIN validi -> indirizzo della pagina, dalle voci <loc> di una sitemap."""
    out: dict[str, str] = {}
    for loc in re.findall(r"<loc>([^<]+)</loc>", testo or ""):
        m = _ISIN_URL.search(loc)
        if m and is_valid_isin(m.group(1)):
            out.setdefault(m.group(1), loc.strip())
    return out


def _xtrackers(prov, progress, annulla, gia_noti: dict[str, dict] | None = None,
               max_eta_giorni: float = 7.0) -> list[VoceCatalogo]:
    """Dalla 1.11.0 solo le sitemap del catalogo, che il robots.txt di DWS consente.

    Fino alla 1.10.0 si leggeva anche la scheda JSON di ogni prodotto (/api/pdp/...),
    oggi sotto "Disallow: /api/": centinaia di richieste che il sito chiede di non
    fare. Restano ISIN, nome (dall'indirizzo della pagina) e la replica sintetica
    quando il nome contiene "Swap".
    """
    from app.providers.xtrackers import nome_da_indirizzo, replica_dal_nome
    pagine = prov.catalog()
    out: list[VoceCatalogo] = []
    for isin, url in sorted(pagine.items()):
        if annulla():
            break
        nome = nome_da_indirizzo(url, isin)
        rep = replica_dal_nome(nome)
        v = VoceCatalogo(emittente=prov.display_name, isin=isin, nome=nome, replica=rep.value,
                         fonte_replica=(FONTE_NOME if rep != ReplicationMethod.UNKNOWN
                                        else FONTE_NESSUNA),
                         testo_replica="Swap" if rep != ReplicationMethod.UNKNOWN else None)
        v.note.append(N_("Nome ricavato dall'indirizzo della pagina (sitemap DWS)."))
        out.append(v)
    return out

def _ishares(prov, store, progress, annulla) -> list[VoceCatalogo]:
    prov._ensure_index(force=True)
    righe = store.provider_index_isins(prov.key)
    out: list[VoceCatalogo] = []
    candidati = []
    for r in righe:
        pl = r.get("payload") or {}
        if isinstance(pl, str):
            try:
                pl = json.loads(pl)
            except ValueError:
                pl = {}
        # Il catalogo iShares elenca anche fondi comuni indicizzati (BLK_MUTUAL_FUND_DATA)
        # e ETP: nell'inventario degli ETF entrano solo gli ETF (ISHARES_FUND_DATA).
        if pl.get("productType") and pl.get("productType") != "ISHARES_FUND_DATA":
            continue
        v = VoceCatalogo(emittente=prov.display_name, isin=r["isin"], nome=r.get("name"),
                         classe=(pl.get("shareClass") or "").strip(" -") or None,
                         ticker=r.get("ticker"), asset_class=pl.get("assetClass"),
                         domicilio=pl.get("domicile"))
        if re.search(r"\bswap\b", v.nome or "", re.I):
            candidati.append(v)
        out.append(v)
    for i, v in enumerate(candidati, start=1):
        if annulla():
            break
        progress(i, len(candidati), "iShares",
                 N_("pagina di {isin} (nome con «Swap»)").format(isin=v.isin))
        try:
            meta = prov.resolve_etf(v.isin)
            prof = prov.profilo(meta) if meta is not None else None
        except Exception as exc:                       # noqa: BLE001
            prof = None
            v.note.append(N_("Pagina di prodotto non leggibile ({errore}).").format(
                errore=type(exc).__name__))
        testo = (prof.replica or prof.metodo_replica) if prof is not None else None
        rep = replica_da_testo(testo)
        if rep != ReplicationMethod.UNKNOWN:
            v.replica, v.fonte_replica, v.testo_replica = rep.value, FONTE_PAGINA, testo
        else:
            v.note.append(N_("Il nome ufficiale contiene «Swap», ma la pagina non è stata letta: "
                             "replica non dichiarata."))
    return out


def _da_pagine(prov, store, progress, annulla, chi: str, filtro=None) -> list[VoceCatalogo]:
    """Emittenti con la replica scritta nella pagina di prodotto (SPDR, Vanguard)."""
    prov._ensure_index(force=True)
    righe = store.provider_index_isins(prov.key)
    if filtro is not None:
        righe = [r for r in righe if filtro(r)]
    out: list[VoceCatalogo] = []
    for i, r in enumerate(righe, start=1):
        if annulla():
            break
        progress(i, len(righe), chi, N_("pagina di {isin}").format(isin=r["isin"]))
        pl = r.get("payload") or {}
        if isinstance(pl, str):
            try:
                pl = json.loads(pl)
            except ValueError:
                pl = {}
        v = VoceCatalogo(emittente=prov.display_name, isin=r["isin"], nome=r.get("name"),
                         ticker=r.get("ticker"), borsa=pl.get("primaryExchange"),
                         classe=pl.get("share_class") if pl.get("share_class") != "ETF" else None,
                         asset_class=pl.get("asset_class") or pl.get("assetClass"),
                         domicilio=pl.get("domicile"))
        try:
            meta = prov.resolve_etf(r["isin"])
            prof = prov.profilo(meta) if meta is not None else None
        except Exception as exc:                       # noqa: BLE001
            prof = None
            v.note.append(N_("Pagina di prodotto non leggibile ({errore}).").format(
                errore=type(exc).__name__))
        if prof is not None:
            v.nome = v.nome or prof.nome
            testo = prof.replica or prof.metodo_replica
            rep = replica_da_testo(testo)
            if rep != ReplicationMethod.UNKNOWN:
                v.replica, v.fonte_replica, v.testo_replica = rep.value, FONTE_PAGINA, testo
        out.append(v)
    return out


def _hsbc(prov, store, progress, annulla) -> list[VoceCatalogo]:
    prov._ensure_index(force=True)
    out = []
    for r in store.provider_index_isins(prov.key):
        pl = r.get("payload") or {}
        if isinstance(pl, str):
            try:
                pl = json.loads(pl)
            except ValueError:
                pl = {}
        out.append(VoceCatalogo(emittente=prov.display_name, isin=r["isin"],
                                nome=r.get("name") or pl.get("fondo"), fondo=pl.get("fondo"),
                                classe=pl.get("classe"), ticker=r.get("ticker")))
    return out


def _vanguard_etf_ucits(r: dict) -> bool:
    """Voce del catalogo Vanguard che è un ETF domiciliato in Irlanda (UCITS)."""
    pl = r.get("payload") if isinstance(r.get("payload"), dict) else {}
    return (str(pl.get("domicile") or "").upper() in ("IRELAND", "IE")
            and str(pl.get("product_type") or "").upper() == "ETF")


#: Dalla 1.11.0 senza UBS: il sito rifiuta il programma (vedi app/providers/ubs.py).
EMITTENTI = ("amundi", "xtrackers", "ishares", "spdr", "vanguard", "hsbc")


def raccogli(providers: dict, store, *, emittenti=None, progress=None, annulla=None,
             gia_noti: dict | None = None) -> tuple[list[VoceCatalogo], dict[str, str]]:
    """Legge i cataloghi ufficiali. Restituisce (voci, errori per emittente).

    providers: chiave -> istanza del provider (quelle del programma, con le
    stesse regole di rete: intervalli per sito, robots.txt, tentativi).
    """
    progress = progress or (lambda *a: None)
    annulla = annulla or (lambda: False)
    voci: list[VoceCatalogo] = []
    errori: dict[str, str] = {}
    for chiave in emittenti or EMITTENTI:
        prov = providers.get(chiave)
        if prov is None or annulla():
            continue
        progress(0, 0, prov.display_name, N_("lettura del catalogo"))
        try:
            if chiave == "amundi":
                nuove = _amundi(prov, progress, annulla)
            elif chiave == "xtrackers":
                nuove = _xtrackers(prov, progress, annulla, gia_noti)
            elif chiave == "ishares":
                nuove = _ishares(prov, store, progress, annulla)
            elif chiave == "spdr":
                nuove = _da_pagine(prov, store, progress, annulla, "SPDR")
            elif chiave == "vanguard":
                # Il catalogo Vanguard elenca fondi di tutto il mondo: nel perimetro
                # entrano solo quelli domiciliati in Irlanda (UCITS).
                # Anche i fondi comuni (product_type diverso da "ETF") sono fuori.
                nuove = _da_pagine(prov, store, progress, annulla, "Vanguard",
                                   filtro=_vanguard_etf_ucits)
            elif chiave == "hsbc":
                nuove = _hsbc(prov, store, progress, annulla)
            else:
                continue
        except Exception as exc:                       # noqa: BLE001
            log.warning("Catalogo %s non letto: %s", chiave, exc)
            errori[prov.display_name] = f"{type(exc).__name__}: {exc}"
            continue
        for v in nuove:
            lv = leggi_leva(v.nome)
            v.leva = lv.descrizione if lv is not None else None
            v.composizione_attesa = composizione_attesa(chiave, v.replica)
        voci.extend(nuove)
    return voci, errori


# ---------------------------------------------------------------- archivio
SCHEMA = """
CREATE TABLE IF NOT EXISTS catalogo_etf (
    -- Dalla 1.6.0: inventario dei cataloghi ufficiali. Una riga per classe
    -- (ISIN). Nessun importo, nessun dato dell'utente.
    isin          TEXT PRIMARY KEY,
    emittente     TEXT NOT NULL,
    payload       TEXT NOT NULL,
    aggiornato_il TEXT
);
"""


def _crea(store) -> None:
    store.conn.executescript(SCHEMA)


def carica(store) -> list[VoceCatalogo]:
    _crea(store)
    out = []
    for r in store.conn.execute("SELECT payload FROM catalogo_etf ORDER BY emittente, isin"):
        try:
            d = json.loads(r[0])
            # Fino alla 1.7.0 lo stato era scritto "non piu' nel catalogo...":
            # le voci salvate allora valgono come quelle di oggi.
            if str(d.get("stato", "")).startswith("non piu\x27"):
                d["stato"] = STATO_ASSENTE
            out.append(VoceCatalogo(**{k: d[k] for k in VoceCatalogo.__dataclass_fields__
                                       if k in d}))
        except (ValueError, TypeError):
            continue
    return out


def salva(store, voci: list[VoceCatalogo], emittenti_letti: set[str],
          ora: datetime | None = None) -> dict[str, int]:
    """Unisce la nuova lettura all'archivio. Restituisce i conteggi per stato.

    Gli emittenti NON riletti (errore o non richiesti) restano come erano:
    un catalogo irraggiungibile non fa sparire i suoi prodotti.
    """
    _crea(store)
    ora = ora or datetime.now()
    ts = ora.isoformat(timespec="seconds")
    precedenti = {v.isin: v for v in carica(store)}
    nuovi_isin = {v.isin for v in voci}
    conteggi = {"nuovi": 0, "presenti": 0, "spariti": 0, "rinominati": 0}
    c = store.conn
    for v in voci:
        prima = precedenti.get(v.isin)
        v.aggiornato_il = v.aggiornato_il or ts
        if prima is None:
            v.prima_vista = ts
            v.stato = STATO_NUOVO if precedenti else STATO_PRESENTE
            conteggi["nuovi"] += 1
        else:
            v.prima_vista = prima.prima_vista or ts
            v.stato = STATO_PRESENTE
            v.verifica = prima.verifica or {}
            if prima.nome and v.nome and prima.nome.strip() != v.nome.strip():
                v.nome_precedente = prima.nome
                conteggi["rinominati"] += 1
            else:
                v.nome_precedente = prima.nome_precedente
            conteggi["presenti"] += 1
        c.execute("INSERT OR REPLACE INTO catalogo_etf(isin, emittente, payload, aggiornato_il) "
                  "VALUES(?,?,?,?)", (v.isin, v.emittente,
                                      json.dumps(asdict(v), ensure_ascii=False), v.aggiornato_il))
    for isin, prima in precedenti.items():
        if isin in nuovi_isin or prima.emittente not in emittenti_letti:
            continue
        if prima.stato != STATO_ASSENTE:
            prima.stato = STATO_ASSENTE
            prima.note = list(prima.note) + [
                N_("Assente dal catalogo ufficiale dal {data}.").format(data=f"{ora:%d/%m/%Y}")]
            c.execute("UPDATE catalogo_etf SET payload=? WHERE isin=?",
                      (json.dumps(asdict(prima), ensure_ascii=False), isin))
        conteggi["spariti"] += 1
    c.commit()
    return conteggi


def registra_verifica(store, isin: str, esito: dict) -> None:
    """Annota l'esito della verifica delle posizioni di una voce dell'inventario."""
    _crea(store)
    r = store.conn.execute("SELECT payload FROM catalogo_etf WHERE isin=?", (isin,)).fetchone()
    if not r:
        return
    d = json.loads(r[0])
    d["verifica"] = esito
    store.conn.execute("UPDATE catalogo_etf SET payload=? WHERE isin=?",
                       (json.dumps(d, ensure_ascii=False), isin))
    store.conn.commit()


COLONNE_CSV = ("emittente", "isin", "nome", "fondo", "classe", "ticker", "borsa", "asset_class",
               "domicilio", "perimetro",
               "replica", "fonte_replica", "testo_replica", "leva", "stato",
               "composizione_attesa", "verifica_esito", "verifica_data", "verifica_dettaglio",
               "nome_precedente", "prima_vista", "aggiornato_il", "note")


def scrivi_csv(percorso, voci) -> None:
    """CSV con separatore ';' e BOM (si apre con Excel italiano; dalla 1.7.0 con
    le celle sicure degli altri CSV: virgola decimale, niente formule)."""
    from app.exporters.celle import scrivi_csv as _scrivi
    _scrivi(percorso, list(COLONNE_CSV), (riga_csv(v) for v in voci))


def riga_csv(v: VoceCatalogo) -> list[str]:
    ver = v.verifica or {}
    valori = {
        **{k: getattr(v, k, "") for k in COLONNE_CSV if hasattr(v, k)},
        "perimetro": v.perimetro,
        "replica": v.replica_etichetta,
        "verifica_esito": ver.get("esito", N_("non eseguita")),
        "verifica_data": ver.get("quando", ""),
        "verifica_dettaglio": ver.get("dettaglio", ""),
        "note": " ".join(v.note),
    }
    return ["" if valori.get(k) is None else str(valori.get(k)) for k in COLONNE_CSV]
