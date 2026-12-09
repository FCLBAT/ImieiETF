"""Cache locale SQLite: metadati ETF, ultimo snapshot holdings per ETF, file raw.

Schema versionato con migrazioni idempotenti.
Ogni snapshot conserva: data holdings, timestamp download, url, tipo fonte,
hash del file, percorso del raw, e le singole holdings.

Dalla 1.3.2 per ogni ETF si conserva SOLO l'ultimo snapshot valido e il file
originale da cui viene: quando l'emittente pubblica dati più recenti, quelli
superati vengono cancellati (database e cartella cache). I dati degli ETF che
non sono più nel portafoglio da GIORNI_CONSERVAZIONE giorni vengono cancellati
del tutto (vedi manutenzione()).
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import sqlite3
import threading
import weakref
from datetime import date, datetime, timedelta
from pathlib import Path

import hashlib

from app.config import APP_VERSION, SETTINGS, db_path, ensure_dirs
from app.i18n import N_
from app.models.core import (
    FORMA_ISIN, AssetType, BasketKind, DataOrigin, ETFMetadata, FetchStatus, Holding,
    HoldingsSnapshot, ReplicationMethod, SourceType, parse_enum,
)

log = logging.getLogger(__name__)

SCHEMA_VERSION = 9

#: Giorni dopo i quali si cancellano i dati di un ETF che non e' piu' nel
#: portafoglio (ne' usato come riferimento). Bastano per annullare un
#: "Rimuovi tutti" o ricaricare un portafoglio salvato senza riscaricare nulla.
GIORNI_CONSERVAZIONE = 30

#: ETF scaricati dal programma stesso (non dall'utente) per completare paese e
#: settore dei fondi che non li pubblicano: non vanno mai cancellati, se no
#: verrebbero riscaricati (fino a 3.100 righe) a ogni aggiornamento.
#: Devono coincidere con AppService.UNIVERSI_RIFERIMENTO.
ETF_DI_RIFERIMENTO = frozenset({"IE000KCKFHE8", "IE00BFY0GT14", "IE00B4L5Y983",
                                # dalla 1.4.0: universi obbligazionari
                                "IE00BDBRDM35", "IE00B2NPKV68", "IE00B66F4759"})

_STATI_VALIDI = ("ok", "manual")



def _scegli_ultimo(righe) -> int | None:
    """Id dello snapshot da usare fra quelli di un ETF (righe con id e holdings_date).

    Fra snapshot CON data vince la data delle posizioni più recente (poi il
    salvataggio più recente). Fra il migliore con data e il migliore senza
    data vince quello salvato per ultimo: dalla 1.7.0. Prima uno snapshot
    senza data valeva "0001-01-01", quindi un download o un import manuale
    senza data era dichiarato "Aggiornato" e poi cancellato subito dalla
    pulizia, a favore dei dati vecchi (che dopo un riavvio ricomparivano come
    verificati oggi).
    """
    datati = [r for r in righe if r["holdings_date"]]
    senza = [r for r in righe if not r["holdings_date"]]
    migliore_datato = max(datati, key=lambda r: (r["holdings_date"], r["id"])) if datati else None
    migliore_senza = max(senza, key=lambda r: r["id"]) if senza else None
    if migliore_datato is None:
        return migliore_senza["id"] if migliore_senza is not None else None
    if migliore_senza is None:
        return migliore_datato["id"]
    return max(migliore_datato["id"], migliore_senza["id"])

#: colonne della tabella holding aggiunte nella 1.4.0
_COLONNE_OBBLIGAZIONI = [
    ("maturity", "TEXT"), ("coupon", "REAL"), ("rating", "TEXT"), ("bond_sector", "TEXT"),
    ("duration", "REAL"), ("maturity_origin", "TEXT"), ("bond_sector_origin", "TEXT"),
    ("rating_origin", "TEXT"),
]
_NOME_PROVVISORIO = re.compile(r"^\d{8}T\d{6}$")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS etf_check (
    -- Esito dell'ultimo controllo online di ciascun ETF. Serve a distinguere
    -- "dato riferito al giorno X" da "fonte verificata l'ultima volta il
    -- giorno Y": sono due informazioni diverse e la seconda si perdeva ogni
    -- volta che la cache veniva mantenuta perché identica.
    isin          TEXT PRIMARY KEY,
    last_ok       TEXT,
    last_attempt  TEXT,
    last_status   TEXT,
    last_error    TEXT
);
CREATE TABLE IF NOT EXISTS published_report (
    isin TEXT PRIMARY KEY,
    payload TEXT,
    next_check TEXT NOT NULL,
    error TEXT
);
CREATE TABLE IF NOT EXISTS schema_info (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS etf_metadata (
    isin TEXT PRIMARY KEY,
    name TEXT,
    provider TEXT,
    provider_key TEXT,
    ticker TEXT,
    share_class TEXT,
    currency TEXT,
    domicile TEXT,
    asset_class TEXT,
    replication TEXT,
    product_page_url TEXT,
    holdings_source_url TEXT,
    ter REAL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS holdings_snapshot (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    etf_isin TEXT NOT NULL,
    holdings_date TEXT,
    download_timestamp TEXT NOT NULL,
    source_url TEXT,
    source_type TEXT,
    provider TEXT,
    method TEXT,
    file_hash TEXT,
    raw_path TEXT,
    n_holdings INTEGER,
    sum_weights REAL,
    basket_kind TEXT,
    replication TEXT,
    status TEXT,
    message TEXT,
    warnings TEXT,
    provider_country_breakdown TEXT,
    provider_sector_breakdown TEXT
);
CREATE INDEX IF NOT EXISTS ix_snapshot_isin_date
    ON holdings_snapshot(etf_isin, holdings_date DESC, id DESC);
CREATE UNIQUE INDEX IF NOT EXISTS ux_snapshot_isin_date_hash
    ON holdings_snapshot(etf_isin, holdings_date, file_hash);

CREATE TABLE IF NOT EXISTS holding (
    snapshot_id INTEGER NOT NULL REFERENCES holdings_snapshot(id) ON DELETE CASCADE,
    row_index INTEGER NOT NULL,
    name TEXT,
    weight REAL,
    security_isin TEXT,
    ticker TEXT,
    exchange TEXT,
    country_raw TEXT,
    country_normalized TEXT,
    sector_raw TEXT,
    sector_normalized TEXT,
    asset_type TEXT,
    currency TEXT,
    market_value REAL,
    shares REAL,
    sedol TEXT,
    cusip TEXT,
    figi TEXT,
    country_origin TEXT,
    sector_origin TEXT,
    maturity TEXT,
    coupon REAL,
    rating TEXT,
    bond_sector TEXT,
    duration REAL,
    maturity_origin TEXT,
    bond_sector_origin TEXT,
    rating_origin TEXT,
    PRIMARY KEY (snapshot_id, row_index)
);
CREATE INDEX IF NOT EXISTS ix_holding_isin ON holding(security_isin);

CREATE TABLE IF NOT EXISTS anagrafica_titolo (
    -- Anagrafica dei singoli titoli, costruita SOLO con quello che gli
    -- emittenti pubblicano nei loro file di composizione. Una riga per
    -- (titolo, emittente che lo dichiara): serve a vedere se più fonti
    -- indipendenti dicono la stessa cosa prima di usare il dato.
    security_isin TEXT NOT NULL,
    provider      TEXT NOT NULL,
    etf_isin      TEXT NOT NULL,
    sedol         TEXT NOT NULL DEFAULT '',
    holdings_date TEXT,
    name          TEXT,
    country_raw   TEXT,
    country       TEXT,
    sector_raw    TEXT,
    sector        TEXT,
    asset_type    TEXT,
    updated_at    TEXT,
    -- dalla 1.4.0: dati delle obbligazioni (fissi per ISIN, salvo il rating)
    bond_sector   TEXT,
    maturity      TEXT,
    coupon        REAL,
    rating        TEXT,
    PRIMARY KEY (security_isin, sedol, provider, etf_isin)
);
CREATE INDEX IF NOT EXISTS idx_anagrafica_isin ON anagrafica_titolo(security_isin);
CREATE INDEX IF NOT EXISTS idx_anagrafica_sedol ON anagrafica_titolo(sedol);

CREATE TABLE IF NOT EXISTS etf_uso (
    -- Ultima volta in cui l'ETF era nel portafoglio. Serve SOLO a cancellare
    -- i dati degli ETF tolti da più di GIORNI_CONSERVAZIONE giorni: nessun
    -- importo, nessun nome di portafoglio.
    isin        TEXT PRIMARY KEY,
    ultimo_uso  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS etf_profilo (
    -- Dalla 1.4.0: descrizione e dati chiave dell'ETF come li pubblica
    -- l'emittente (obiettivo, indice, costi, duration...). Nessun importo.
    isin          TEXT PRIMARY KEY,
    payload       TEXT,
    aggiornato_il TEXT
);

CREATE TABLE IF NOT EXISTS variazione_etf (
    -- Dalla 1.5.0: confronto fra la composizione superata di un ETF e quella
    -- nuova, calcolato prima di cancellare la superata. Solo pesi del fondo
    -- (percentuali pubblicate dall'emittente), nessun importo.
    isin          TEXT NOT NULL,
    data_prima    TEXT,
    data_dopo     TEXT,
    payload       TEXT,
    calcolato_il  TEXT,
    PRIMARY KEY (isin, data_prima, data_dopo)
);

CREATE TABLE IF NOT EXISTS storico_portafoglio (
    -- Dalla 1.5.0: una "fotografia" al giorno dell'ultima analisi, fatta solo
    -- di percentuali (pesi degli ETF, parti, aziende, paesi, settori).
    -- Nessun importo in euro, nessun nome di portafoglio.
    giorno     TEXT PRIMARY KEY,
    payload    TEXT,
    salvato_il TEXT
);

CREATE TABLE IF NOT EXISTS cambio_bce (
    -- Dalla 1.5.0: cambi di riferimento della BCE (unità di valuta per 1 euro).
    giorno  TEXT NOT NULL,
    valuta  TEXT NOT NULL,
    tasso   REAL NOT NULL,
    PRIMARY KEY (giorno, valuta)
);

CREATE TABLE IF NOT EXISTS provider_index (
    provider TEXT NOT NULL,
    isin TEXT NOT NULL,
    provider_key TEXT,
    name TEXT,
    ticker TEXT,
    payload TEXT,
    updated_at TEXT,
    PRIMARY KEY (provider, isin)
);
"""


def _version_tuple(v: str | None) -> tuple[int, ...]:
    out = []
    for part in str(v or "0").split("."):
        num = "".join(ch for ch in part if ch.isdigit())
        out.append(int(num) if num else 0)
    return tuple(out)


def content_hash(snap: HoldingsSnapshot) -> str:
    """Impronta del CONTENUTO delle holdings, indipendente dal file.

    Serve alle fonti che non hanno un file unico da cui calcolare l'hash
    (Vanguard: pagine GraphQL ricomposte; import manuale). Senza impronta
    ogni aggiornamento salvava una copia identica e il confronto con la cache
    concludeva sempre "contenuto cambiato".
    """
    h = hashlib.sha256()
    h.update(str(snap.holdings_date or "").encode())
    for x in snap.holdings:
        h.update("|".join(str(v) for v in (
            x.name, round(float(x.weight or 0.0), 8), x.security_isin, x.sedol,
            x.ticker, x.country_raw, x.sector_raw, x.asset_type.value,
        )).encode("utf-8", "replace"))
        h.update(b"\n")
    return "content:" + h.hexdigest()


def _iso(d) -> str | None:
    if d is None:
        return None
    if isinstance(d, (date, datetime)):
        return d.isoformat()
    return str(d)


def _data_ora_o_none(text) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(str(text))
    except ValueError:
        return None


def _data_o_none(text) -> date | None:
    if not text:
        return None
    try:
        return date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def _json_list(text) -> list:
    try:
        v = json.loads(text or "[]")
    except (ValueError, TypeError):
        return []
    return v if isinstance(v, list) else []


def _json_dict(text) -> dict:
    try:
        v = json.loads(text or "{}")
    except (ValueError, TypeError):
        return {}
    return v if isinstance(v, dict) else {}


class _Connessione(sqlite3.Connection):
    """Connessione registrabile in un WeakSet (sqlite3.Connection non lo è)."""


class Store:
    """Accesso al database. Una connessione per thread (SQLite non è condivisibile).

    Dalla 1.7.0 lo Store tiene il registro di TUTTE le connessioni aperte (una
    per thread): close() le chiude tutte e da quel momento lo Store resta
    chiuso. Prima close() chiudeva solo quella del thread chiamante e il primo
    accesso successivo ne riapriva una nuova: il file del database restava
    aperto e su Windows non si poteva più cancellare o spostare.
    """

    def __init__(self, path: Path | None = None):
        ensure_dirs()
        self.path = Path(path) if path else db_path()
        self._local = threading.local()
        self._tutte: weakref.WeakSet = weakref.WeakSet()
        self._lock_conn = threading.Lock()
        self._chiuso = False
        self.newer_version_seen: str | None = None
        self._migrate()

    # ---------------------------------------------------------------- conn
    @property
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            if self._chiuso:
                raise sqlite3.ProgrammingError(N_("Archivio dati già chiuso."))
            # check_same_thread=False solo perche' close() possa chiudere anche
            # le connessioni degli altri thread: ognuna resta usata dal SUO thread.
            c = sqlite3.connect(str(self.path), timeout=30, factory=_Connessione,
                                check_same_thread=False)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA foreign_keys=ON")
            self._local.conn = c
            with self._lock_conn:
                self._tutte.add(c)
        return c

    def rilascia_thread(self) -> None:
        """Chiude la connessione del thread chiamante (fine di un lavoro in background)."""
        c = getattr(self._local, "conn", None)
        self._local.conn = None
        if c is not None:
            with self._lock_conn:
                self._tutte.discard(c)
            try:
                c.close()
            except sqlite3.Error:
                pass

    def close(self) -> None:
        self._chiuso = True
        self._local.conn = None
        with self._lock_conn:
            connessioni = list(self._tutte)
            self._tutte.clear()
        for c in connessioni:
            try:
                c.close()
            except sqlite3.Error:
                pass

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _migrate(self) -> None:
        """Porta il database allo schema corrente.

        `CREATE TABLE IF NOT EXISTS` non aggiunge colonne a una tabella che
        esiste già: una cache creata da una versione precedente resterebbe
        senza le colonne nuove e le query fallirebbero. Le tabelle di
        appoggio, che si possono sempre ricostruire dagli snapshot salvati,
        vengono perciò rifatte da zero quando cambia la loro forma.
        """
        c = self.conn
        c.execute("CREATE TABLE IF NOT EXISTS schema_info ("
                  "key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        riga = c.execute("SELECT value FROM schema_info WHERE key='version'").fetchone()
        try:
            versione = int(riga[0]) if riga else 0
        except (TypeError, ValueError):
            versione = 0

        # anagrafica_titolo: con la versione 3 sono cambiate colonna SEDOL e
        # chiave primaria. Si guarda la FORMA reale della tabella e non il
        # numero di versione: la 1.0.0, aperta sullo stesso database, riscrive
        # 'version'=1 e farebbe rifare la migrazione a ogni avvio.
        colonne = {r[1] for r in c.execute("PRAGMA table_info(anagrafica_titolo)")}
        if colonne and ("sedol" not in colonne or "bond_sector" not in colonne):
            # E' una cache: si rigenera dagli snapshot.
            c.executescript("DROP INDEX IF EXISTS idx_anagrafica_isin;"
                            "DROP INDEX IF EXISTS idx_anagrafica_sedol;"
                            "DROP TABLE IF EXISTS anagrafica_titolo;")
            c.commit()

        c.executescript(_SCHEMA)
        # Dalla 1.4.0 le posizioni hanno i campi delle obbligazioni. Su un
        # database esistente si AGGIUNGONO le colonne (i dati gia' salvati
        # restano, con quei campi vuoti fino al prossimo download). Una
        # versione precedente aperta sullo stesso database le ignora.
        presenti = {r[1] for r in c.execute("PRAGMA table_info(holding)")}
        for nome, tipo in _COLONNE_OBBLIGAZIONI:
            if nome not in presenti:
                c.execute(f"ALTER TABLE holding ADD COLUMN {nome} {tipo}")
        # Le versioni precedenti alla 1.1.0 attribuivano all'export DWS la data
        # del foglio (= giorno del download) e assumevano replica fisica.
        # Si conservano righe e file originali, ma non devono prevalere sui
        # dati verificati ne' entrare nel look-through. Il controllo gira a
        # ogni avvio ed e' idempotente: protegge anche dalle righe che una
        # vecchia versione aperta sullo stesso database scrivesse in futuro.
        avviso_dws = N_("Cache DWS precedente alla verifica della replica e della data: "
                        "premere Aggiorna dati. Esclusa dal look-through.")
        rows = c.execute(
            "SELECT id,warnings,holdings_date,basket_kind FROM holdings_snapshot "
            "WHERE provider='Xtrackers / DWS' AND COALESCE(method,'') NOT LIKE 'DWS v2:%'")
        for row in rows.fetchall():
            if row["holdings_date"] is None and row["basket_kind"] == "unknown":
                continue
            try:
                warnings = json.loads(row["warnings"] or "[]")
            except ValueError:
                warnings = []
            if avviso_dws not in warnings:
                warnings.append(avviso_dws)
            c.execute("UPDATE holdings_snapshot SET holdings_date=NULL, "
                      "basket_kind='unknown', warnings=? WHERE id=?",
                      (json.dumps(warnings), row["id"]))

        self._correzioni_1_3_3(c)

        # Versione del programma che ha scritto il database. Se e' piu' recente
        # di questa, lo si dice all'utente: i dati restano leggibili (i valori
        # sconosciuti diventano UNKNOWN), ma conviene usare la versione nuova.
        prec = c.execute("SELECT value FROM schema_info WHERE key='app_version_max'").fetchone()
        massima = prec[0] if prec else None
        self.newer_version_seen = (
            massima if massima and _version_tuple(massima) > _version_tuple(APP_VERSION) else None)
        if massima is None or _version_tuple(APP_VERSION) > _version_tuple(massima):
            c.execute("INSERT OR REPLACE INTO schema_info(key,value) VALUES('app_version_max',?)",
                      (APP_VERSION,))
        c.execute("INSERT OR REPLACE INTO schema_info(key,value) VALUES('app_version_last',?)",
                  (APP_VERSION,))
        c.execute("INSERT OR REPLACE INTO schema_info(key,value) VALUES('version',?)",
                  (str(max(SCHEMA_VERSION, versione)),))
        c.commit()

    @staticmethod
    def _correzioni_1_3_3(c: sqlite3.Connection) -> None:
        """Correzioni una tantum dei dati salvati dalle versioni fino alla 1.3.2.

        1. Report mensili Amundi: dal 30/09/2026 sono in un formato che le
           versioni precedenti non leggevano, e al loro posto restava salvato
           il report del mese prima con la prossima verifica fra 24 ore. Si
           anticipa la verifica, così il primo "Aggiorna dati" legge subito
           quello nuovo.
        2. Ricevute di deposito (ADR/GDR) salvate come liquidità: tornano
           azioni, come sono. Solo righe con ISIN e con ADR/GDR nel nome: la
           liquidità vera non ha ISIN.
        """
        if c.execute("SELECT 1 FROM schema_info WHERE key='correzioni_1_3_3'").fetchone():
            return
        c.execute("UPDATE published_report SET next_check='2000-01-01T00:00:00' "
                  "WHERE payload LIKE '%\"documento\": \"Report mensile\"%'")
        ricevuta = re.compile(r"\b(ADR|GDR)\b|DEPOSIT[AO]RY", re.I)   # non "MADRID"
        righe = c.execute("SELECT rowid, name FROM holding WHERE asset_type='cash' "
                          "AND COALESCE(security_isin,'') <> ''").fetchall()
        c.executemany("UPDATE holding SET asset_type='equity' WHERE rowid=?",
                      [(r[0],) for r in righe if r[1] and ricevuta.search(r[1])])
        c.execute("INSERT OR REPLACE INTO schema_info(key,value) VALUES('correzioni_1_3_3',?)",
                  (datetime.now().isoformat(timespec="seconds"),))

    # ------------------------------------------------------------ metadata
    def save_metadata(self, m: ETFMetadata) -> None:
        self.conn.execute(
            """INSERT INTO etf_metadata(isin,name,provider,provider_key,ticker,share_class,
                currency,domicile,asset_class,replication,product_page_url,
                holdings_source_url,ter,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(isin) DO UPDATE SET
                 name=COALESCE(excluded.name,name),
                 provider=COALESCE(excluded.provider,provider),
                 provider_key=COALESCE(excluded.provider_key,provider_key),
                 ticker=COALESCE(excluded.ticker,ticker),
                 share_class=COALESCE(excluded.share_class,share_class),
                 currency=COALESCE(excluded.currency,currency),
                 domicile=COALESCE(excluded.domicile,domicile),
                 asset_class=COALESCE(excluded.asset_class,asset_class),
                 replication=excluded.replication,
                 product_page_url=COALESCE(excluded.product_page_url,product_page_url),
                 holdings_source_url=COALESCE(excluded.holdings_source_url,holdings_source_url),
                 ter=COALESCE(excluded.ter,ter),
                 updated_at=excluded.updated_at""",
            (m.isin, _testo(m.name), _testo(m.provider), _testo(m.provider_key),
             _testo(m.ticker), _testo(m.share_class), _testo(m.currency), _testo(m.domicile),
             _testo(m.asset_class), m.replication.value,
             _testo(m.product_page_url), _testo(m.holdings_source_url), _numero(m.ter),
             datetime.now().isoformat(timespec="seconds")),
        )
        self.conn.commit()

    def get_metadata(self, isin: str) -> ETFMetadata | None:
        r = self.conn.execute("SELECT * FROM etf_metadata WHERE isin=?", (isin,)).fetchone()
        if not r:
            return None
        return ETFMetadata(
            isin=r["isin"], name=r["name"], provider=r["provider"],
            provider_key=r["provider_key"], ticker=r["ticker"],
            share_class=r["share_class"], currency=r["currency"],
            domicile=r["domicile"], asset_class=r["asset_class"],
            replication=parse_enum(ReplicationMethod, r["replication"],
                                   ReplicationMethod.UNKNOWN),
            product_page_url=r["product_page_url"],
            holdings_source_url=r["holdings_source_url"], ter=r["ter"],
            aggiornato_il=_data_ora_o_none(r["updated_at"]),
        )

    # ------------------------------------------------------ profilo dell'ETF
    def save_profilo(self, profilo) -> None:
        """Salva il profilo pubblicato dall'emittente (vedi emittente/profilo.py)."""
        self.conn.execute(
            "INSERT OR REPLACE INTO etf_profilo(isin,payload,aggiornato_il) VALUES(?,?,?)",
            (profilo.isin.upper(), profilo.to_json(),
             datetime.now().isoformat(timespec="seconds")))
        self.conn.commit()

    def get_profilo(self, isin: str):
        from app.emittente.profilo import ProfiloETF
        try:
            r = self.conn.execute("SELECT payload FROM etf_profilo WHERE isin=?",
                                  (isin.upper(),)).fetchone()
        except sqlite3.Error:
            return None
        return ProfiloETF.from_json(r[0]) if r else None

    def profilo_eta_ore(self, isin: str) -> float | None:
        try:
            r = self.conn.execute("SELECT aggiornato_il FROM etf_profilo WHERE isin=?",
                                  (isin.upper(),)).fetchone()
            if not r or not r[0]:
                return None
            return (datetime.now() - datetime.fromisoformat(r[0])).total_seconds() / 3600.0
        except (sqlite3.Error, ValueError):
            return None

    # ------------------------------------------------------- provider index
    def save_provider_index(self, provider: str, rows: list[dict]) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        data = [(provider, r["isin"], r.get("provider_key"), r.get("name"),
                 r.get("ticker"), json.dumps(r.get("payload") or {}), now) for r in rows]
        self.conn.executemany(
            """INSERT INTO provider_index(provider,isin,provider_key,name,ticker,payload,updated_at)
               VALUES(?,?,?,?,?,?,?)
               ON CONFLICT(provider,isin) DO UPDATE SET
                 provider_key=excluded.provider_key, name=excluded.name,
                 ticker=excluded.ticker, payload=excluded.payload,
                 updated_at=excluded.updated_at""", data)
        self.conn.commit()
        return len(data)

    def lookup_provider_index(self, isin: str, provider: str | None = None) -> dict | None:
        if provider:
            r = self.conn.execute(
                "SELECT * FROM provider_index WHERE isin=? AND provider=?",
                (isin, provider)).fetchone()
        else:
            r = self.conn.execute(
                "SELECT * FROM provider_index WHERE isin=? ORDER BY updated_at DESC LIMIT 1",
                (isin,)).fetchone()
        if not r:
            return None
        return {"provider": r["provider"], "isin": r["isin"],
                "provider_key": r["provider_key"], "name": r["name"],
                "ticker": r["ticker"], "payload": json.loads(r["payload"] or "{}"),
                "updated_at": r["updated_at"]}

    def provider_index_isins(self, provider: str, limit: int | None = None) -> list[dict]:
        """Tutte le voci dell'indice di un provider (ISIN + payload).

        Serve ai test live per scegliere ETF reali PRESI DAL CATALOGO DEL
        PROVIDER STESSO, senza che nessun ISIN venga inventato.
        """
        sql = ("SELECT isin, provider_key, name, ticker, payload "
               "FROM provider_index WHERE provider = ? ORDER BY isin")
        if limit:
            sql += f" LIMIT {int(limit)}"
        rows = self.conn.execute(sql, (provider,)).fetchall()
        out = []
        for r in rows:
            try:
                payload = json.loads(r["payload"]) if r["payload"] else {}
            except (ValueError, TypeError):
                payload = {}
            out.append({"isin": r["isin"], "provider_key": r["provider_key"],
                        "name": r["name"], "ticker": r["ticker"], "payload": payload})
        return out

    # -- Eta' del CATALOGO ------------------------------------------------
    # provider_index_age_hours() usa MAX(updated_at) sulle righe dell'indice.
    # Va bene per i provider che riscrivono l'indice intero, ma NON per quelli
    # che aggiungono una riga alla volta man mano che risolvono un ISIN (UBS,
    # WisdomTree): ogni singola riga rinfrescherebbe il massimo e il catalogo
    # non verrebbe piu' ricostruito, cosi' un ETF aggiunto dall'emittente dopo
    # la prima costruzione non verrebbe mai trovato.
    # Per questo la data di costruzione del catalogo e' registrata a parte.
    def mark_index_built(self, provider: str) -> None:
        self.conn.execute(
            "INSERT INTO schema_info(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (f"index_built:{provider}", datetime.now().isoformat(timespec="seconds")))
        self.conn.commit()

    def index_built_age_hours(self, provider: str) -> float | None:
        r = self.conn.execute("SELECT value FROM schema_info WHERE key=?",
                              (f"index_built:{provider}",)).fetchone()
        if not r or not r["value"]:
            return None
        try:
            return (datetime.now()
                    - datetime.fromisoformat(r["value"])).total_seconds() / 3600.0
        except ValueError:
            return None

    # -- Letture COMPLETE del catalogo (dalla 1.10.0) ------------------------
    # Servono a riconoscere un ETF che non e' piu' nel catalogo dell'emittente
    # (app/analytics/chiusure.py). Si registrano solo le letture in cui e' arrivato
    # tutto il catalogo (per esempio tutti e tre i siti iShares): un ETF che manca
    # da una lettura parziale non vuol dire nulla.
    def mark_index_complete(self, provider: str, n: int) -> None:
        prima = self.index_complete_info(provider)
        valore = json.dumps({"quando": datetime.now().isoformat(timespec="seconds"),
                             "n": int(n), "n_prima": prima["n"] if prima else None})
        self.conn.execute(
            "INSERT INTO schema_info(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (f"index_full:{provider}", valore))
        self.conn.commit()

    def index_complete_info(self, provider: str) -> dict | None:
        """{"quando": datetime, "n": prodotti, "n_prima": prodotti della lettura completa
        precedente o None} dell'ultima lettura completa, o None."""
        try:
            r = self.conn.execute("SELECT value FROM schema_info WHERE key=?",
                                  (f"index_full:{provider}",)).fetchone()
            if not r or not r["value"]:
                return None
            d = json.loads(r["value"])
            return {"quando": datetime.fromisoformat(d["quando"]), "n": int(d.get("n") or 0),
                    "n_prima": (int(d["n_prima"]) if d.get("n_prima") is not None else None)}
        except (sqlite3.Error, ValueError, TypeError, KeyError):
            return None

    def provider_index_age_hours(self, provider: str) -> float | None:
        r = self.conn.execute(
            "SELECT MAX(updated_at) AS u FROM provider_index WHERE provider=?",
            (provider,)).fetchone()
        if not r or not r["u"]:
            return None
        try:
            return (datetime.now() - datetime.fromisoformat(r["u"])).total_seconds() / 3600.0
        except ValueError:
            return None

    # ------------------------------------------------------------ snapshots
    def save_snapshot(self, snap: HoldingsSnapshot) -> int:
        if not snap.file_hash:
            snap.file_hash = content_hash(snap)
        self._registra_variazione(snap)
        cur = self.conn.execute(
            """INSERT OR REPLACE INTO holdings_snapshot(
                 etf_isin,holdings_date,download_timestamp,source_url,source_type,provider,
                 method,file_hash,raw_path,n_holdings,sum_weights,basket_kind,replication,
                 status,message,warnings,provider_country_breakdown,provider_sector_breakdown)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (snap.etf_isin, _iso(snap.holdings_date),
             _iso(snap.download_timestamp or datetime.now()),
             snap.source_url, snap.source_type.value, snap.provider, snap.method,
             snap.file_hash, snap.raw_path, snap.n_holdings, snap.sum_weights,
             snap.basket_kind.value, snap.replication.value, snap.status.value,
             snap.message, json.dumps(snap.warnings),
             json.dumps(snap.provider_country_breakdown),
             json.dumps(snap.provider_sector_breakdown)),
        )
        sid = int(cur.lastrowid)
        self.conn.execute("DELETE FROM holding WHERE snapshot_id=?", (sid,))
        self.conn.executemany(
            """INSERT INTO holding(snapshot_id,row_index,name,weight,security_isin,ticker,
                 exchange,country_raw,country_normalized,sector_raw,sector_normalized,
                 asset_type,currency,market_value,shares,sedol,cusip,figi,
                 country_origin,sector_origin,maturity,coupon,rating,bond_sector,duration,
                 maturity_origin,bond_sector_origin,rating_origin)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [(sid, i, h.name, h.weight, h.security_isin, h.ticker, h.exchange,
              h.country_raw, h.country_normalized, h.sector_raw, h.sector_normalized,
              h.asset_type.value, h.currency, h.market_value, h.shares, h.sedol,
              h.cusip, h.figi, h.country_origin.value, h.sector_origin.value,
              _iso(h.maturity), h.coupon, h.rating, h.bond_sector, h.duration,
              h.maturity_origin.value, h.bond_sector_origin.value, h.rating_origin.value)
             for i, h in enumerate(snap.holdings)],
        )
        self.conn.commit()
        self._prune(snap.etf_isin)
        self.pulisci_file_originali([snap.etf_isin])
        return sid

    # ------------------------------------------- variazioni (dalla 1.5.0)
    #: Confronti conservati per ogni ETF (i piu' recenti).
    VARIAZIONI_PER_ETF = 12
    #: Fotografie giornaliere del portafoglio conservate.
    GIORNI_STORICO = 120

    def _registra_variazione(self, nuovo: HoldingsSnapshot) -> None:
        """Confronta la composizione nuova con quella che sta per essere superata.

        Solo se la nuova ha una data posteriore: un ripubblicazione con la
        stessa data, o dati più vecchi, non sono "cambiamenti". Un errore qui
        non deve mai impedire il salvataggio delle posizioni.
        """
        try:
            if nuovo.holdings_date is None or nuovo.status.value not in _STATI_VALIDI:
                return
            prima = self.latest_snapshot(nuovo.etf_isin)
            if (prima is None or prima.holdings_date is None
                    or prima.holdings_date >= nuovo.holdings_date):
                return
            from app.analytics.variazioni import confronta_composizioni
            v = confronta_composizioni(prima, nuovo)
            if v is None:
                return
            self.conn.execute(
                "INSERT OR REPLACE INTO variazione_etf(isin,data_prima,data_dopo,payload,"
                "calcolato_il) VALUES(?,?,?,?,?)",
                (nuovo.etf_isin.upper(), _iso(v.data_prima), _iso(v.data_dopo),
                 json.dumps(v.to_dict(), ensure_ascii=False),
                 datetime.now().isoformat(timespec="seconds")))
            vecchie = self.conn.execute(
                "SELECT rowid FROM variazione_etf WHERE isin=? ORDER BY data_dopo DESC, "
                "calcolato_il DESC LIMIT -1 OFFSET ?",
                (nuovo.etf_isin.upper(), self.VARIAZIONI_PER_ETF)).fetchall()
            if vecchie:
                self.conn.executemany("DELETE FROM variazione_etf WHERE rowid=?",
                                      [(r[0],) for r in vecchie])
            self.conn.commit()
        except Exception as exc:                      # noqa: BLE001
            log.info("Confronto delle composizioni di %s non registrato: %s",
                     nuovo.etf_isin, exc)

    def variazioni_etf(self, isin: str, limite: int = 12) -> list:
        from app.analytics.variazioni import VariazioneETF
        try:
            righe = self.conn.execute(
                "SELECT payload FROM variazione_etf WHERE isin=? ORDER BY data_dopo DESC, "
                "calcolato_il DESC LIMIT ?", (isin.upper(), limite)).fetchall()
        except sqlite3.Error:
            return []
        out = []
        for r in righe:
            try:
                v = VariazioneETF.from_dict(json.loads(r[0]))
            except (TypeError, ValueError):
                v = None
            if v is not None:
                out.append(v)
        return out

    def salva_fotografia(self, foto: dict) -> None:
        giorno = str(foto.get("giorno") or date.today().isoformat())[:10]
        self.conn.execute(
            "INSERT OR REPLACE INTO storico_portafoglio(giorno,payload,salvato_il) VALUES(?,?,?)",
            (giorno, json.dumps(foto, ensure_ascii=False),
             datetime.now().isoformat(timespec="seconds")))
        limite = (date.fromisoformat(giorno) - timedelta(days=self.GIORNI_STORICO)).isoformat()
        self.conn.execute("DELETE FROM storico_portafoglio WHERE giorno < ?", (limite,))
        self.conn.commit()

    def fotografie(self, limite: int = 60) -> list[dict]:
        """Fotografie del portafoglio, dalla più recente."""
        try:
            righe = self.conn.execute(
                "SELECT payload FROM storico_portafoglio ORDER BY giorno DESC LIMIT ?",
                (limite,)).fetchall()
        except sqlite3.Error:
            return []
        out = []
        for r in righe:
            try:
                d = json.loads(r[0])
            except (TypeError, ValueError):
                continue
            if isinstance(d, dict):
                out.append(d)
        return out

    # ------------------------------------------------- cambi BCE (dalla 1.5.0)
    def salva_cambi(self, cambi: dict) -> int:
        """cambi: {date: {valuta: tasso}} -> righe salvate."""
        righe = [(g.isoformat() if hasattr(g, "isoformat") else str(g)[:10], v.upper(), float(t))
                 for g, valute in cambi.items() for v, t in valute.items() if t and t > 0]
        if righe:
            self.conn.executemany(
                "INSERT OR REPLACE INTO cambio_bce(giorno,valuta,tasso) VALUES(?,?,?)", righe)
            self.conn.commit()
        return len(righe)

    def cambio(self, valuta: str, giorno: date | None = None) -> tuple[float, date] | None:
        """Cambio BCE (unità di valuta per 1 euro) del giorno o del precedente più vicino."""
        q = ("SELECT giorno, tasso FROM cambio_bce WHERE valuta=? "
             + ("AND giorno <= ? " if giorno else "") + "ORDER BY giorno DESC LIMIT 1")
        par = (valuta.upper(), giorno.isoformat()) if giorno else (valuta.upper(),)
        try:
            r = self.conn.execute(q, par).fetchone()
        except sqlite3.Error:
            return None
        if not r:
            return None
        return float(r[1]), date.fromisoformat(r[0])

    def ultimo_giorno_cambi(self) -> date | None:
        try:
            r = self.conn.execute("SELECT MAX(giorno) FROM cambio_bce").fetchone()
        except sqlite3.Error:
            return None
        return date.fromisoformat(r[0]) if r and r[0] else None

    def _prune(self, isin: str) -> int:
        """Tiene solo lo snapshot che il programma usa: l'ultimo valido.

        Stesso ordinamento di latest_snapshot(): data delle posizioni, poi
        l'inserimento più recente. Le versioni superate per lo stesso ISIN
        erano doppioni (fino a 8 copie per ETF) che nessuna funzione leggeva.
        Restituisce quanti snapshot sono stati cancellati.
        """
        rows = self.conn.execute(
            "SELECT id, status, holdings_date FROM holdings_snapshot WHERE etf_isin=?",
            (isin,)).fetchall()
        if len(rows) <= 1:
            return 0
        validi = [r for r in rows if r["status"] in _STATI_VALIDI]
        tieni = _scegli_ultimo(validi or rows)
        old = [r["id"] for r in rows if r["id"] != tieni]
        self._elimina_snapshot(old)
        return len(old)

    def _elimina_snapshot(self, ids: list[int]) -> None:
        if not ids:
            return
        for blocco in (ids[i:i + 400] for i in range(0, len(ids), 400)):
            q = ",".join("?" * len(blocco))
            self.conn.execute(f"DELETE FROM holding WHERE snapshot_id IN ({q})", blocco)
            self.conn.execute(f"DELETE FROM holdings_snapshot WHERE id IN ({q})", blocco)
        self.conn.commit()

    def scarta_snapshot_da_fonte(self, isin: str, source_url: str) -> int:
        """Cancella le posizioni salvate di un ETF che vengono da un indirizzo che la
        fonte ha dimostrato essere di UN ALTRO fondo (dalla 1.6.0). Mai le
        importazioni manuali. Restituisce quante fotografie sono state cancellate."""
        ids = [r[0] for r in self.conn.execute(
            "SELECT id FROM holdings_snapshot WHERE etf_isin=? AND source_url=? "
            "AND status != 'manual'", (isin.upper(), source_url))]
        self._elimina_snapshot(ids)
        return len(ids)

    def latest_snapshot(self, isin: str, *, with_holdings: bool = True) -> HoldingsSnapshot | None:
        c = self.conn
        # Intestazione e posizioni nella STESSA transazione di lettura: una
        # pulizia su un altro thread fra le due letture darebbe 0 posizioni.
        in_transazione = c.in_transaction
        if not in_transazione:
            c.execute("BEGIN")
        try:
            righe = c.execute(
                "SELECT * FROM holdings_snapshot WHERE etf_isin=? AND status IN ('ok','manual')",
                (isin,)).fetchall()
            scelto = _scegli_ultimo(righe)
            r = next((x for x in righe if x["id"] == scelto), None)
            if not r:
                return None
            snap = self._row_to_snapshot(r)
            if with_holdings:
                snap.holdings = self._load_holdings(r["id"], isin)
            return snap
        finally:
            if not in_transazione and c.in_transaction:
                c.commit()

    def snapshot_dates(self, isin: str) -> list[str]:
        rows = self.conn.execute(
            """SELECT DISTINCT holdings_date FROM holdings_snapshot
               WHERE etf_isin=? AND holdings_date IS NOT NULL
               ORDER BY holdings_date DESC""", (isin,)).fetchall()
        return [r["holdings_date"] for r in rows]

    def has_snapshot(self, isin: str, holdings_date: date | None, file_hash: str | None) -> bool:
        r = self.conn.execute(
            """SELECT 1 FROM holdings_snapshot
               WHERE etf_isin=? AND IFNULL(holdings_date,'')=IFNULL(?,'')
                 AND IFNULL(file_hash,'')=IFNULL(?,'') LIMIT 1""",
            (isin, _iso(holdings_date), file_hash)).fetchone()
        return r is not None

    def _row_to_snapshot(self, r: sqlite3.Row) -> HoldingsSnapshot:
        hd = r["holdings_date"]
        return HoldingsSnapshot(
            etf_isin=r["etf_isin"],
            holdings_date=date.fromisoformat(hd) if hd else None,
            download_timestamp=datetime.fromisoformat(r["download_timestamp"])
            if r["download_timestamp"] else None,
            source_url=r["source_url"],
            source_type=parse_enum(SourceType, r["source_type"], SourceType.MANUAL_IMPORT),
            provider=r["provider"], method=r["method"], file_hash=r["file_hash"],
            raw_path=r["raw_path"],
            status=parse_enum(FetchStatus, r["status"], FetchStatus.OK),
            message=r["message"],
            # Valori scritti da una versione piu' recente e sconosciuti a
            # questa diventano UNKNOWN: l'ETF resta fuori dal look-through
            # invece di far fallire l'aggiornamento di tutto il portafoglio.
            basket_kind=parse_enum(BasketKind, r["basket_kind"], BasketKind.UNKNOWN),
            replication=parse_enum(ReplicationMethod, r["replication"],
                                   ReplicationMethod.UNKNOWN),
            warnings=_json_list(r["warnings"]),
            provider_country_breakdown=_json_dict(r["provider_country_breakdown"]),
            provider_sector_breakdown=_json_dict(r["provider_sector_breakdown"]),
            checked_at=self.last_check_ok(r["etf_isin"]),
        )

    def _load_holdings(self, snapshot_id: int, isin: str) -> list[Holding]:
        rows = self.conn.execute(
            "SELECT * FROM holding WHERE snapshot_id=? ORDER BY row_index", (snapshot_id,)
        ).fetchall()
        out = []
        for r in rows:
            out.append(Holding(
                etf_isin=isin, name=r["name"], weight=r["weight"] or 0.0,
                security_isin=r["security_isin"], ticker=r["ticker"], exchange=r["exchange"],
                country_raw=r["country_raw"], country_normalized=r["country_normalized"],
                sector_raw=r["sector_raw"], sector_normalized=r["sector_normalized"],
                asset_type=parse_enum(AssetType, r["asset_type"], AssetType.UNKNOWN),
                currency=r["currency"],
                market_value=r["market_value"], shares=r["shares"], sedol=r["sedol"],
                cusip=r["cusip"], figi=r["figi"],
                country_origin=parse_enum(DataOrigin, r["country_origin"], DataOrigin.MISSING),
                sector_origin=parse_enum(DataOrigin, r["sector_origin"], DataOrigin.MISSING),
                maturity=_data_o_none(r["maturity"]), coupon=r["coupon"], rating=r["rating"],
                bond_sector=r["bond_sector"], duration=r["duration"],
                maturity_origin=parse_enum(DataOrigin, r["maturity_origin"], DataOrigin.MISSING),
                bond_sector_origin=parse_enum(DataOrigin, r["bond_sector_origin"],
                                              DataOrigin.MISSING),
                rating_origin=parse_enum(DataOrigin, r["rating_origin"], DataOrigin.MISSING),
            ))
        return out

    # ------------------------------------------------------ controlli online
    def record_check(self, isin: str, *, ok: bool, status: str,
                     error: str | None = None, when: datetime | None = None) -> None:
        """Registra l'esito del controllo online di un ETF."""
        when = when or datetime.now()
        ts = when.isoformat(timespec="seconds")
        c = self.conn
        if ok:
            c.execute("INSERT INTO etf_check(isin,last_ok,last_attempt,last_status,last_error) "
                      "VALUES(?,?,?,?,NULL) ON CONFLICT(isin) DO UPDATE SET "
                      "last_ok=excluded.last_ok, last_attempt=excluded.last_attempt, "
                      "last_status=excluded.last_status, last_error=NULL",
                      (isin.upper(), ts, ts, status))
        else:
            c.execute("INSERT INTO etf_check(isin,last_ok,last_attempt,last_status,last_error) "
                      "VALUES(?,NULL,?,?,?) ON CONFLICT(isin) DO UPDATE SET "
                      "last_attempt=excluded.last_attempt, last_status=excluded.last_status, "
                      "last_error=excluded.last_error",
                      (isin.upper(), ts, status, (error or "")[:1000]))
        c.commit()

    def last_check_ok(self, isin: str) -> datetime | None:
        try:
            r = self.conn.execute("SELECT last_ok FROM etf_check WHERE isin=?",
                                  (isin.upper(),)).fetchone()
        except sqlite3.Error:
            return None
        if not r or not r[0]:
            return None
        try:
            return datetime.fromisoformat(r[0])
        except ValueError:
            return None

    def check_info(self, isin: str) -> dict | None:
        r = self.conn.execute("SELECT * FROM etf_check WHERE isin=?", (isin.upper(),)).fetchone()
        return dict(r) if r else None

    # ------------------------------------------------------------- raw file
    # --------------------------------------------------- anagrafica titoli
    def registra_anagrafica(self, snap) -> int:
        """Annota cosa questo emittente dichiara su ogni titolo con ISIN.

        Solo dati pubblicati: paese, settore e tipo come li scrive la fonte.
        Niente deduzioni. Chi ha dichiarato cosa resta tracciato, perché
        l'uso incrociato di questi dati richiede di poter dire da dove vengono
        e se più fonti sono d'accordo.
        """
        righe = []
        derivato = DataOrigin.DERIVED
        for h in getattr(snap, "holdings", []) or []:
            if not (h.security_isin or h.sedol):
                continue
            if not (h.country_normalized or h.sector_normalized
                    or (h.asset_type and h.asset_type.value != "unknown")
                    or h.bond_sector or h.maturity or h.rating):
                continue
            # Nell'anagrafica entra solo cio' che QUESTO emittente dichiara:
            # un valore che lui stesso ha ricevuto per completamento da altri
            # non deve tornare indietro come se fosse una seconda voce.
            righe.append((
                (h.security_isin or "").upper(), snap.provider or "?",
                snap.etf_isin.upper(), (h.sedol or "").upper(),
                _iso(snap.holdings_date), h.name,
                h.country_raw,
                h.country_normalized if h.country_origin != derivato else None,
                h.sector_raw,
                h.sector_normalized if h.sector_origin != derivato else None,
                h.asset_type.value if h.asset_type else None,
                datetime.now().isoformat(timespec="seconds"),
                h.bond_sector if h.bond_sector_origin != derivato else None,
                _iso(h.maturity) if h.maturity_origin == DataOrigin.PROVIDER else None,
                h.coupon if h.maturity_origin == DataOrigin.PROVIDER else None,
                h.rating if h.rating_origin == DataOrigin.PROVIDER else None,
            ))
        if not righe:
            return 0
        c = self.conn
        c.executemany(
            "INSERT OR REPLACE INTO anagrafica_titolo(security_isin,provider,etf_isin,"
            "sedol,holdings_date,name,country_raw,country,sector_raw,sector,"
            "asset_type,updated_at,bond_sector,maturity,coupon,rating) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", righe)
        c.commit()
        return len(righe)

    def anagrafica_per_isin(self, isins) -> dict[str, list[dict]]:
        """Per ogni ISIN titolo, cosa ne dice ciascun emittente."""
        isins = [i.upper() for i in isins if i]
        if not isins:
            return {}
        out: dict[str, list[dict]] = {}
        c = self.conn
        for blocco in (isins[i:i + 400] for i in range(0, len(isins), 400)):
            segna = ",".join("?" * len(blocco))
            cur = c.execute(
                f"SELECT security_isin,provider,etf_isin,sedol,holdings_date,name,"
                f"country,sector,asset_type,bond_sector,maturity,coupon,rating "
                f"FROM anagrafica_titolo "
                f"WHERE security_isin IN ({segna})", blocco)
            for r in cur.fetchall():
                out.setdefault(r["security_isin"], []).append(dict(r))
        return out

    def anagrafica_per_sedol(self, sedols) -> dict[str, list[dict]]:
        """Come sopra, ma sul SEDOL.

        Serve per Vanguard, che nelle sue posizioni pubblica il SEDOL e non
        l'ISIN del titolo: senza questa chiave i suoi titoli resterebbero
        fuori dal completamento incrociato in entrambe le direzioni.
        """
        sedols = [str(x).upper() for x in sedols if x]
        if not sedols:
            return {}
        out: dict[str, list[dict]] = {}
        c = self.conn
        for blocco in (sedols[i:i + 400] for i in range(0, len(sedols), 400)):
            segna = ",".join("?" * len(blocco))
            cur = c.execute(
                f"SELECT security_isin,provider,etf_isin,sedol,holdings_date,name,"
                f"country,sector,asset_type,bond_sector,maturity,coupon,rating "
                f"FROM anagrafica_titolo "
                f"WHERE sedol IN ({segna})", blocco)
            for r in cur.fetchall():
                out.setdefault(r["sedol"], []).append(dict(r))
        return out

    def conta_anagrafica(self) -> tuple[int, int]:
        """(titoli distinti, righe totali) nell'anagrafica."""
        c = self.conn
        t = c.execute("SELECT COUNT(DISTINCT security_isin), COUNT(*) "
                      "FROM anagrafica_titolo").fetchone()
        return (t[0] or 0, t[1] or 0)

    def save_raw(self, isin: str, provider: str, holdings_date: date | None,
                 content: bytes, ext: str) -> str | None:
        if not SETTINGS.keep_raw_files:
            return None
        d = ensure_dirs()["raw"] / (provider or "unknown").lower() / isin
        d.mkdir(parents=True, exist_ok=True)
        stamp = _iso(holdings_date) or datetime.now().strftime("%Y%m%dT%H%M%S")
        p = d / f"{stamp}.{ext.lstrip('.')}"
        if p.exists() and not _stesso_contenuto(p, content):
            # Dalla 1.7.0 un file con la stessa data ma contenuto diverso non
            # sovrascrive quello gia' salvato: i provider salvano PRIMA della
            # validazione, e un download poi scartato cancellava cosi' il file
            # dei dati in uso (che non corrispondeva piu' all'impronta salvata).
            impronta = hashlib.sha256(content).hexdigest()[:8]
            p = d / f"{stamp}_{impronta}.{ext.lstrip('.')}"
        try:
            p.write_bytes(content)
        except OSError as exc:  # pragma: no cover
            log.warning("Impossibile salvare il raw %s: %s", p, exc)
            return None
        if holdings_date is not None:
            # I provider salvano il file appena scaricato con un nome
            # provvisorio (data e ora) e poi, letta la data delle posizioni,
            # di nuovo con il nome definitivo: la copia provvisoria identica
            # restava li' per sempre (fino a 8 doppioni per ETF).
            for altro in d.glob(f"*.{ext.lstrip('.')}"):
                if (altro != p and _NOME_PROVVISORIO.match(altro.stem)
                        and _stesso_contenuto(altro, content)):
                    _cancella(altro)
        return str(p)

    # ------------------------------------------------- pulizia automatica
    def pulisci_file_originali(self, isins=None) -> tuple[int, int]:
        """Nella cache dei file scaricati tiene solo ciò che serve.

        Per ogni cartella emittente/ISIN: il file a cui punta lo snapshot in
        uso; per gli altri tipi di file (schede, documenti mensili) solo il
        più recente. Cancella le versioni superate e i doppioni.
        Restituisce (file cancellati, byte liberati).
        """
        raw = ensure_dirs()["raw"]
        filtro = {i.upper() for i in isins} if isins else None
        n = liberati = 0
        try:
            cartelle_emittente = [c for c in raw.iterdir() if c.is_dir()]
        except OSError:
            return 0, 0
        for cart_emittente in cartelle_emittente:
            for cart in [c for c in cart_emittente.iterdir() if c.is_dir()]:
                isin = cart.name.upper()
                if filtro is not None and isin not in filtro:
                    continue
                usati = self._file_in_uso(isin)
                per_tipo: dict[str, list[Path]] = {}
                for f in cart.iterdir():
                    if f.is_file():
                        per_tipo.setdefault(f.suffix.lower(), []).append(f)
                for files in per_tipo.values():
                    in_uso = [f for f in files
                              if (cart_emittente.name.lower(), isin, f.name) in usati]
                    if in_uso:
                        tieni = set(in_uso)
                    else:
                        tieni = {max(files, key=_ordine_file)}
                    for f in files:
                        if f not in tieni:
                            liberati += _dimensione(f)
                            if _cancella(f):
                                n += 1
                _rimuovi_se_vuota(cart)
            _rimuovi_se_vuota(cart_emittente)
        return n, liberati

    def _file_in_uso(self, isin: str) -> set[tuple[str, str, str]]:
        out = set()
        for r in self.conn.execute(
                "SELECT raw_path FROM holdings_snapshot WHERE etf_isin=? AND raw_path IS NOT NULL",
                (isin,)):
            parti = Path(str(r[0]).replace("\\", "/")).parts
            if len(parti) >= 3:
                out.add((parti[-3].lower(), parti[-2].upper(), parti[-1]))
        return out

    def segna_in_uso(self, isins, quando: datetime | None = None) -> None:
        """Registra che questi ETF sono nel portafoglio adesso."""
        ts = (quando or datetime.now()).isoformat(timespec="seconds")
        righe = [(i.strip().upper(), ts) for i in isins
                 if i and FORMA_ISIN.match(i.strip().upper())]
        if not righe:
            return
        self.conn.executemany(
            "INSERT INTO etf_uso(isin, ultimo_uso) VALUES(?,?) "
            "ON CONFLICT(isin) DO UPDATE SET ultimo_uso=excluded.ultimo_uso", righe)
        self.conn.commit()

    def etf_con_dati(self) -> set[str]:
        """Tutti gli ETF di cui il programma conserva qualcosa."""
        c = self.conn
        out: set[str] = set()
        for sql in ("SELECT DISTINCT etf_isin FROM holdings_snapshot",
                    "SELECT isin FROM etf_metadata", "SELECT isin FROM etf_check",
                    "SELECT isin FROM published_report", "SELECT isin FROM etf_uso"):
            out.update(str(r[0]).upper() for r in c.execute(sql) if r[0])
        raw = ensure_dirs()["raw"]
        try:
            for cart_emittente in raw.iterdir():
                if cart_emittente.is_dir():
                    out.update(c2.name.upper() for c2 in cart_emittente.iterdir() if c2.is_dir())
        except OSError:
            pass
        # Solo codici con la forma di un ISIN: questi nomi diventano percorsi
        # di cartelle da cancellare (dalla 1.7.0).
        return {i for i in out if FORMA_ISIN.match(i)}

    def ultimo_uso(self, isin: str) -> datetime | None:
        """Ultima volta in cui l'ETF era nel portafoglio.

        Per i dati scritti prima della 1.3.2 (senza registro) vale l'ultimo
        controllo online o l'ultimo download: il programma controlla e
        scarica solo gli ETF del portafoglio.
        """
        c = self.conn
        r = c.execute("SELECT ultimo_uso FROM etf_uso WHERE isin=?", (isin,)).fetchone()
        date_note = [r[0]] if r else []
        if not r:
            r2 = c.execute("SELECT last_attempt, last_ok FROM etf_check WHERE isin=?",
                           (isin,)).fetchone()
            if r2:
                date_note += [r2[0], r2[1]]
            r3 = c.execute("SELECT MAX(download_timestamp) FROM holdings_snapshot "
                           "WHERE etf_isin=?", (isin,)).fetchone()
            if r3:
                date_note.append(r3[0])
            r4 = c.execute("SELECT updated_at FROM etf_metadata WHERE isin=?", (isin,)).fetchone()
            if r4:
                date_note.append(r4[0])
        valori = []
        for v in date_note:
            try:
                valori.append(datetime.fromisoformat(str(v)))
            except (TypeError, ValueError):
                continue
        return max(valori) if valori else None

    def elimina_etf(self, isin: str) -> tuple[int, int]:
        """Cancella tutto ciò che riguarda un ETF: posizioni, controlli, file.

        Restano l'indice dei cataloghi degli emittenti (serve a riconoscere gli
        ISIN) e l'anagrafica dei singoli titoli (paese e settore dichiarati
        dagli emittenti), che completa i dati degli ALTRI ETF.
        Restituisce (righe di posizioni cancellate, byte di file liberati).
        """
        isin = isin.strip().upper()
        if not FORMA_ISIN.match(isin):
            # mai un percorso: "../.." o un percorso assoluto cancellerebbero
            # cartelle fuori dai dati del programma
            return 0, 0
        c = self.conn
        ids = [r[0] for r in c.execute("SELECT id FROM holdings_snapshot WHERE etf_isin=?",
                                       (isin,))]
        righe = 0
        if ids:
            for blocco in (ids[i:i + 400] for i in range(0, len(ids), 400)):
                q = ",".join("?" * len(blocco))
                righe += c.execute(f"SELECT COUNT(*) FROM holding WHERE snapshot_id IN ({q})",
                                   blocco).fetchone()[0]
            self._elimina_snapshot(ids)
        for tabella in ("etf_check", "published_report", "etf_metadata", "etf_uso",
                        "etf_profilo", "variazione_etf"):
            c.execute(f"DELETE FROM {tabella} WHERE isin=?", (isin,))
        c.commit()
        liberati = 0
        raw = ensure_dirs()["raw"]
        try:
            for cart_emittente in raw.iterdir():
                cart = cart_emittente / isin
                if cart.is_dir() and cart.resolve().parent == cart_emittente.resolve():
                    liberati += sum(_dimensione(f) for f in cart.rglob("*") if f.is_file())
                    shutil.rmtree(cart, ignore_errors=True)
                    _rimuovi_se_vuota(cart_emittente)
        except OSError:
            pass
        return righe, liberati

    def manutenzione(self, in_uso, *, oggi: datetime | None = None,
                     giorni: int = GIORNI_CONSERVAZIONE) -> dict:
        """Pulizia automatica, all'avvio del programma.

        1. segna come usati gli ETF del portafoglio;
        2. cancella i dati degli ETF fuori dal portafoglio da più di `giorni`
           giorni (mai quelli di riferimento);
        3. per ogni ETF tiene solo l'ultimo snapshot valido e il suo file;
        4. compatta il database se si è liberato spazio.
        """
        oggi = oggi or datetime.now()
        in_uso = {i.strip().upper() for i in in_uso if i and i.strip()}
        esito = {"etf_eliminati": [], "snapshot_eliminati": 0, "file_eliminati": 0,
                 "byte_liberati": 0, "compattato": False}
        prima = _dimensione(self.path)
        self.segna_in_uso(in_uso, oggi)
        limite = oggi - timedelta(days=giorni)
        for isin in sorted(self.etf_con_dati() - in_uso - ETF_DI_RIFERIMENTO):
            quando = self.ultimo_uso(isin)
            if quando is None:
                # Nessuna data: si parte da oggi, nulla si cancella subito.
                self.segna_in_uso([isin], oggi)
                continue
            if quando < limite:
                _righe, byte = self.elimina_etf(isin)
                esito["etf_eliminati"].append(isin)
                esito["byte_liberati"] += byte
        for (isin,) in self.conn.execute(
                "SELECT etf_isin FROM holdings_snapshot GROUP BY etf_isin HAVING COUNT(*) > 1"
        ).fetchall():
            esito["snapshot_eliminati"] += self._prune(isin)
        n, byte = self.pulisci_file_originali()
        esito["file_eliminati"] += n
        esito["byte_liberati"] += byte
        if esito["etf_eliminati"] or esito["snapshot_eliminati"] or self._spazio_libero() > 0.2:
            esito["compattato"] = self.compatta()
        esito["byte_liberati"] += max(0, prima - _dimensione(self.path))
        return esito

    def _spazio_libero(self) -> float:
        """Frazione del database occupata da pagine vuote."""
        try:
            tot = self.conn.execute("PRAGMA page_count").fetchone()[0] or 0
            liberi = self.conn.execute("PRAGMA freelist_count").fetchone()[0] or 0
        except sqlite3.Error:
            return 0.0
        return (liberi / tot) if tot else 0.0

    def compatta(self) -> bool:
        """VACUUM: restituisce al disco lo spazio delle righe cancellate."""
        try:
            self.conn.commit()
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.conn.execute("VACUUM")
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            return True
        except sqlite3.Error as exc:
            log.info("Compattazione del database rimandata: %s", exc)
            return False


def _testo(v) -> str | None:
    """Un campo di testo dei metadati: una fonte che manda un oggetto al posto
    di una stringa non deve far fallire il salvataggio (dalla 1.7.0)."""
    if v is None or isinstance(v, str):
        return v
    if isinstance(v, (int, float)):
        return str(v)
    return None


def _numero(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def _stesso_contenuto(f: Path, content: bytes) -> bool:
    try:
        return f.stat().st_size == len(content) and f.read_bytes() == content
    except OSError:
        return False


def _ordine_file(f: Path):
    """Il più recente: prima i nomi con la data (AAAA-MM-GG), poi l'ora di modifica."""
    try:
        mtime = f.stat().st_mtime
    except OSError:
        mtime = 0.0
    return (0 if _NOME_PROVVISORIO.match(f.stem) else 1, f.stem, mtime)


def _dimensione(f: Path) -> int:
    try:
        return f.stat().st_size
    except OSError:
        return 0


def _cancella(f: Path) -> bool:
    try:
        f.unlink()
        return True
    except OSError:
        return False


def _rimuovi_se_vuota(d: Path) -> None:
    try:
        next(d.iterdir())
    except StopIteration:
        try:
            d.rmdir()
        except OSError:
            pass
    except OSError:
        pass
