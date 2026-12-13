"""Sentinella settimanale delle fonti automatiche (dalla 1.14.0).

Che cosa fa: per ognuno dei nove emittenti con fonte automatica (iShares, Amundi,
SPDR, HSBC, Vanguard, J.P. Morgan, Franklin Templeton, VanEck, Invesco) prova due
ETF, uno azionario e uno obbligazionario, con la catena vera del programma:
ISIN -> emittente -> download -> lettura -> controlli. La prova di ogni ETF è quella
di tools/live_check.py (check_one), con in più i controlli che il programma fa prima
di accettare un download (validate_snapshot) e il nome del passo in cui la catena si
è fermata. Le richieste partono dal client HTTP del programma: stesso User-Agent,
robots.txt rispettato, pause fra una richiesta e l'altra.

Limite noto: la sentinella chiama direttamente il provider dell'emittente atteso
(quello dell'elenco qui sotto) e non verifica l'instradamento ISIN -> provider del
programma, cioè quale emittente il programma sceglie per un ISIN: un guasto in quel
passo non lo trova.

Un emittente che fallisce viene riprovato UNA volta, nella stessa corsa, dopo
--attesa-minuti minuti (predefinito 15): è «guasto» solo se fallisce due volte di
fila. Così un sito irraggiungibile per pochi minuti non diventa una segnalazione. Il
nuovo tentativo è un nuovo inizio: client HTTP (cookie compresi), archivio dati
(cataloghi degli emittenti) e robots.txt letti si rifanno da capo a ogni giro.

Rapporto: JSON (--json, lo legge il flusso .github/workflows/sentinella.yml) e
Markdown (--md, e nel riepilogo della corsa quando c'è $GITHUB_STEP_SUMMARY).
Codice di uscita 0 anche con emittenti guasti: le segnalazioni su GitHub le gestisce
il flusso, con le decisioni prese dal sottocomando «segnalazioni».
Codice 1 se la prova NON è affidabile: un errore della sentinella stessa (non di un
emittente), oppure tutti gli emittenti provati guasti insieme (almeno 3: quasi
sempre è la rete della macchina, non i siti). Il rapporto si scrive lo stesso, con
una riga che lo dice; il passo del flusso diventa rosso (GitHub avvisa per posta) e
nessuna segnalazione viene aperta, commentata o chiusa. Codice 1 anche per gli altri
errori dello strumento; 2 per un'opzione sbagliata.

Nessun dato personale: prova solo gli ETF dell'elenco qui sotto, con una cartella
dati temporanea sua (ETFPA_DATA_DIR), cancellata alla fine; i messaggi d'errore
del rapporto sono ripuliti da percorsi, nomi dell'utente e del computer, indirizzi
IP e di posta.

Uso:
    python tools\\sentinella.py                          tutti e nove gli emittenti
    python tools\\sentinella.py --solo hsbc,vanguard     solo alcuni emittenti
    python tools\\sentinella.py --attesa-minuti 0        nuovo tentativo subito (prove)
    python tools\\sentinella.py --elenco                 gli ETF provati, senza rete
    python tools\\sentinella.py --json esito.json --md esito.md
    python tools\\sentinella.py segnalazioni --esito esito.json --aperte aperte.json
                                --corsa <indirizzo della corsa> --cartella <cartella>
"""
from __future__ import annotations

import argparse
import getpass
import importlib.util
import json
import logging
import os
import platform
import re
import shutil
import sys
import tempfile
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

if __name__ == "__main__":
    # lanciato come programma: niente cartelle __pycache__ nel progetto
    sys.dont_write_bytecode = True

RADICE = Path(__file__).resolve().parents[1]
if str(RADICE) not in sys.path:
    sys.path.insert(0, str(RADICE))

from app.config import APP_VERSION, NOME_PROGRAMMA          # noqa: E402

log = logging.getLogger("sentinella")

#: Etichetta delle segnalazioni aperte dal flusso, e inizio del loro titolo.
ETICHETTA = "sentinella"
PREFISSO_TITOLO = "Sentinella: "
ATTESA_PREDEFINITA = 15
#: Oltre non si va: nel flusso il passo della prova ha un tempo massimo di 105 minuti,
#: per due giri di prova (anche con un sito lento) e l'attesa fra i due.
ATTESA_MASSIMA = 30
LUNGHEZZA_ERRORE = 300
#: Con tutti gli emittenti provati guasti insieme, da questo numero in su, la prova non
#: è affidabile: quasi sempre è la rete della macchina, non i siti.
MINIMO_PER_TUTTI_GUASTI = 3
#: Riga d'errore della corsa quando la prova non è affidabile (annotazione di GitHub).
MESSAGGIO_NON_AFFIDABILE = (
    "Prova non affidabile: errore della sentinella o tutti gli emittenti guasti (probabile "
    "problema di rete della macchina). Nessuna segnalazione aperta, commentata o chiusa.")

#: I nove emittenti con fonte automatica (chiave del provider in
#: app/providers/registry.py -> nome nel rapporto e nel titolo della segnalazione).
#: HSBC e Vanguard ci sono per decisione dell'autore. Xtrackers no: dalla 1.11.0
#: le sue posizioni si aggiornano solo con l'import manuale, come UBS e WisdomTree.
EMITTENTI: dict[str, str] = {
    "ishares": "iShares",
    "amundi": "Amundi",
    "spdr": "SPDR",
    "hsbc": "HSBC",
    "vanguard": "Vanguard",
    "jpmorgan": "J.P. Morgan",
    "franklin": "Franklin Templeton",
    "vaneck": "VanEck",
    "invesco": "Invesco",
}

TIPI = ("azionario", "obbligazionario")

#: I passi della catena, come si leggono nel rapporto e nelle segnalazioni. In più
#: «sentinella»: l'errore è dello strumento, non dell'emittente (la prova non vale).
PASSI: dict[str, str] = {
    "riconoscimento": "riconoscimento dell'ISIN",
    "download": "download",
    "lettura": "lettura dei dati",
    "controlli": "controlli",
    "sentinella": "sentinella",
}


class EtfSentinella(NamedTuple):
    # (NamedTuple e non dataclass: lo strumento si carica anche come file, nei test,
    # senza registrarlo fra i moduli)
    emittente: str      # chiave del provider (EMITTENTI)
    isin: str
    tipo: str           # "azionario" o "obbligazionario"
    nome: str
    origine: str        # file del progetto in cui l'ISIN c'era già (versione 1.13.0)


#: Due ETF per emittente: un azionario e un obbligazionario, fra gli ISIN che il
#: progetto conosceva già nella 1.13.0 (nessun ISIN nuovo). Ordine di scelta: il
#: portafoglio dimostrativo, poi gli ISIN ancoraggio di tools/live_check.py (SEEDS),
#: poi l'inventario del catalogo verificato (docs/INVENTARIO_ETF.csv, esito «OK»),
#: preferendo gli ETF più diffusi dell'emittente. Per J.P. Morgan, Franklin
#: Templeton, VanEck e Invesco, che non sono in quei tre elenchi, gli ISIN già
#: provati dagli strumenti e dai test del programma.
ETF_DA_PROVARE: tuple[EtfSentinella, ...] = (
    EtfSentinella("ishares", "IE00B4L5Y983", "azionario",
                  "iShares Core MSCI World UCITS ETF", "tools/portafoglio_dimostrativo.json"),
    EtfSentinella("ishares", "IE00B4WXJJ64", "obbligazionario",
                  "iShares Core € Govt Bond UCITS ETF", "tools/portafoglio_dimostrativo.json"),
    EtfSentinella("amundi", "IE000BI8OT95", "azionario",
                  "Amundi Core MSCI World UCITS ETF Acc", "tools/portafoglio_dimostrativo.json"),
    EtfSentinella("amundi", "LU1437018598", "obbligazionario",
                  "Amundi Core Euro Government Bond UCITS ETF Acc", "docs/INVENTARIO_ETF.csv"),
    EtfSentinella("spdr", "IE00B6YX5C33", "azionario",
                  "SPDR S&P 500 UCITS ETF (Dist)", "tools/portafoglio_dimostrativo.json"),
    EtfSentinella("spdr", "IE00B6YX5F63", "obbligazionario",
                  "SPDR Bloomberg 1-3 Year Euro Government Bond UCITS ETF (Dist)",
                  "docs/INVENTARIO_ETF.csv"),
    EtfSentinella("hsbc", "IE00B4X9L533", "azionario",
                  "HSBC MSCI World UCITS ETF", "docs/INVENTARIO_ETF.csv"),
    EtfSentinella("hsbc", "IE00066KZ5B5", "obbligazionario",
                  "HSBC Euro Government Bond UCITS ETF (classe ETFC)", "docs/INVENTARIO_ETF.csv"),
    EtfSentinella("vanguard", "IE00BK5BQT80", "azionario",
                  "Vanguard FTSE All-World UCITS ETF (USD) Accumulating",
                  "tools/portafoglio_dimostrativo.json"),
    EtfSentinella("vanguard", "IE00BG47KH54", "obbligazionario",
                  "Vanguard Global Aggregate Bond UCITS ETF EUR Hedged Accumulating",
                  "docs/INVENTARIO_ETF.csv"),
    EtfSentinella("jpmorgan", "IE00BF4G7076", "azionario",
                  "J.P. Morgan US Research Enhanced Index Equity UCITS ETF",
                  "tools/verifica_end_to_end.py"),
    EtfSentinella("jpmorgan", "IE00BDFC6G93", "obbligazionario",
                  "J.P. Morgan USD Emerging Markets Sovereign Bond UCITS ETF",
                  "tools/verifica_end_to_end.py"),
    EtfSentinella("franklin", "IE00BHZRQZ17", "azionario",
                  "Franklin FTSE India UCITS ETF", "tests/unit/test_franklin.py"),
    EtfSentinella("franklin", "IE00BFWXDY69", "obbligazionario",
                  "Franklin Euro Short Maturity UCITS ETF", "tests/unit/test_franklin.py"),
    EtfSentinella("vaneck", "IE00BMC38736", "azionario",
                  "VanEck Semiconductor UCITS ETF", "tests/unit/test_vaneck_catalogo.py"),
    EtfSentinella("vaneck", "IE00BDS67326", "obbligazionario",
                  "VanEck J.P. Morgan EM Local Currency Bond UCITS ETF",
                  "tests/unit/test_vaneck_catalogo.py"),
    EtfSentinella("invesco", "IE00B3YCGJ38", "azionario",
                  "Invesco S&P 500 UCITS ETF", "tests/unit/test_invesco.py"),
    EtfSentinella("invesco", "IE00BF2FN646", "obbligazionario",
                  "Invesco US Treasury Bond 7-10 Year UCITS ETF", "tests/unit/test_invesco.py"),
)


class ErroreStrumento(Exception):
    """Errore della sentinella stessa (non di un emittente): codice di uscita 1."""


# ---------------------------------------------------------------------------
# Elenco e scelta degli emittenti
# ---------------------------------------------------------------------------

def titolo_segnalazione(chiave: str) -> str:
    """Titolo della segnalazione di un emittente: «Sentinella: <emittente>»."""
    return PREFISSO_TITOLO + EMITTENTI[chiave]


def _normalizza(testo: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(testo).lower())


def scegli_emittenti(testo: str | None) -> list[str]:
    """Le chiavi degli emittenti da provare, nell'ordine di EMITTENTI.

    `testo`: chiavi o nomi separati da virgole («hsbc,vanguard», «J.P. Morgan»);
    vuoto = tutti. Un nome che non è fra i nove solleva ValueError."""
    if not testo or not str(testo).strip():
        return list(EMITTENTI)
    noti = {}
    for chiave, nome in EMITTENTI.items():
        noti[_normalizza(chiave)] = chiave
        noti[_normalizza(nome)] = chiave
    scelti: set[str] = set()
    for pezzo in re.split(r"[,;]", str(testo)):
        if not pezzo.strip():
            continue
        chiave = noti.get(_normalizza(pezzo))
        if chiave is None:
            raise ValueError(
                f"emittente sconosciuto: «{pezzo.strip()}». Quelli provati dalla sentinella "
                f"sono: {', '.join(EMITTENTI)}")
        scelti.add(chiave)
    if not scelti:
        return list(EMITTENTI)
    return [c for c in EMITTENTI if c in scelti]


def etf_degli_emittenti(chiavi) -> list[EtfSentinella]:
    voluti = set(chiavi)
    return [e for e in ETF_DA_PROVARE if e.emittente in voluti]


# ---------------------------------------------------------------------------
# Niente dati personali nei messaggi
# ---------------------------------------------------------------------------

#: Cartelle da non mostrare mai (la cartella temporanea della corsa, aggiunta qui).
_CARTELLE_DA_NASCONDERE: list[str] = []
_PROFILO_WINDOWS = re.compile(
    r"(?i)\b[a-z]:[\\/]+(?:users|utenti|documents and settings)[\\/]+[^\\/\s'\"<>|]+")
_PROFILO_UNIX = re.compile(r"(?<![\w.:/-])/(?:home|Users)/[^/\s'\"<>|]+")
_INDIRIZZO_IP = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_INDIRIZZO_POSTA = re.compile(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+")
#: nomi che non sono di una persona (come in tools/prepara_repository.py): non si
#: sostituiscono, altrimenti «User-Agent» diventerebbe «<nome>-Agent»
_NOMI_GENERICI = frozenset({"user", "users", "utente", "username", "admin", "administrator",
                            "public", "default", "name", "nome", "runner", "runneradmin"})


def _nomi_del_pc() -> list[str]:
    """Nome dell'utente e del computer su cui gira la prova (mai nel rapporto)."""
    nomi = {os.environ.get("USERNAME"), os.environ.get("USER"),
            os.environ.get("COMPUTERNAME"), platform.node()}
    try:
        nomi.add(getpass.getuser())
    except Exception:                                    # noqa: BLE001
        pass
    return sorted((n for n in nomi if n and len(n) >= 4 and n.lower() not in _NOMI_GENERICI),
                  key=len, reverse=True)


def pulisci_testo(testo, limite: int = LUNGHEZZA_ERRORE) -> str:
    """Un messaggio d'errore su una riga, corto e senza dati del computer: percorsi,
    nomi dell'utente e del computer, indirizzi IP e di posta."""
    t = " ".join(str(testo or "").split())
    cartelle = list(_CARTELLE_DA_NASCONDERE)
    for variabile in ("USERPROFILE", "HOME", "TEMP", "TMP", "LOCALAPPDATA", "APPDATA"):
        if os.environ.get(variabile):
            cartelle.append(os.environ[variabile])
    try:
        cartelle.append(str(Path.home()))
    except Exception:                                    # noqa: BLE001
        pass
    for cartella in sorted({c for c in cartelle if c and len(c) > 3}, key=len, reverse=True):
        for forma in {cartella, cartella.replace("\\", "/"), cartella.replace("\\", "\\\\")}:
            t = re.sub(re.escape(forma), "<cartella>", t, flags=re.IGNORECASE)
    t = _PROFILO_WINDOWS.sub("<cartella>", t)
    t = _PROFILO_UNIX.sub("<cartella>", t)
    t = _INDIRIZZO_POSTA.sub("<indirizzo di posta>", t)
    t = _INDIRIZZO_IP.sub("<indirizzo IP>", t)
    for nome in _nomi_del_pc():
        t = re.sub(r"(?<![A-Za-z0-9])" + re.escape(nome) + r"(?![A-Za-z0-9])", "<nome>", t,
                   flags=re.IGNORECASE)
    if len(t) > limite:
        t = t[:limite - 1].rstrip() + "…"
    return t


# ---------------------------------------------------------------------------
# La prova di un ETF: la catena del programma (tools/live_check.py)
# ---------------------------------------------------------------------------

_LIVE_CHECK = None


def _live_check():
    """tools/live_check.py, caricato una volta senza scrivere file compilati."""
    global _LIVE_CHECK
    if _LIVE_CHECK is None:
        spec = importlib.util.spec_from_file_location(
            "_live_check_della_sentinella", RADICE / "tools" / "live_check.py")
        modulo = importlib.util.module_from_spec(spec)
        scrive_pyc = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(modulo)
        finally:
            sys.dont_write_bytecode = scrive_pyc
        _LIVE_CHECK = modulo
    return _LIVE_CHECK


class _Spia:
    """Il provider vero, con in più il passo in corso e i dati letti.

    live_check.check_one dice COME è andata la prova; la spia dice anche DOVE si è
    fermata (riconoscimento o dati) e conserva lo snapshot per i controlli."""

    def __init__(self, provider, registro_errori: list):
        self._provider = provider
        self._registro = registro_errori
        self.key = getattr(provider, "key", "")
        self.solo_import_manuale = getattr(provider, "solo_import_manuale", False)
        self.passo = "riconoscimento"
        self.errori_prima_dei_dati = len(registro_errori)
        self.snapshot = None

    def resolve_etf(self, isin, hint=None):
        self.passo = "riconoscimento"
        return self._provider.resolve_etf(isin)

    def get_holdings(self, meta):
        self.passo = "dati"
        self.errori_prima_dei_dati = len(self._registro)
        self.snapshot = self._provider.get_holdings(meta)
        return self.snapshot


def client_http():
    """Il client HTTP del programma (robots.txt, User-Agent, pause), che in più annota
    gli errori di rete: servono a dire se un passo è fallito al download."""
    from urllib.parse import urlsplit

    from app.networking.http import HttpClient, HttpError

    class ClientConRegistro(HttpClient):
        def __init__(self):
            super().__init__()
            self.errori: list[str] = []

        def request(self, method, url, **kw):
            try:
                return super().request(method, url, **kw)
            except HttpError as exc:
                parti = urlsplit(url)
                # un robots.txt che non c'è (404) non è un errore: nessun divieto. Se invece
                # non si raggiunge, l'errore arriva con la richiesta vera, e si annota lì
                if parti.path != "/robots.txt":
                    self.errori.append(f"{parti.netloc}: {exc}")
                raise

    return ClientConRegistro()


def controlli_del_programma(snapshot, isin: str) -> list[str]:
    """Gli errori che il programma troverebbe prima di accettare il download
    (app/data_quality/validation.py): con uno solo, l'ETF risulterebbe «sospetto»."""
    if snapshot is None:
        return ["Nessun dato da controllare."]
    from app.data_quality.validation import validate_snapshot
    return list(validate_snapshot(snapshot, expected_isin=isin).errors)


def prova_con_la_catena(provider, etf: EtfSentinella, http=None) -> dict:
    """Prova un ETF con la catena del programma; non solleva mai.

    Restituisce ok, passo fallito (chiave di PASSI) ed errore breve, più posizioni,
    somma dei pesi e data dei dati quando ci sono."""
    registro = getattr(http, "errori", None)
    if not isinstance(registro, list):
        registro = []
    # il registro del client è di tutto il giro: di questa prova contano solo gli
    # errori arrivati da qui in poi (non quelli di un altro emittente o tentativo)
    inizio = len(registro)
    spia = _Spia(provider, registro)
    t0 = time.monotonic()
    rec = _live_check().check_one(spia, etf.isin)
    esito = str(rec.get("esito") or "")
    errori_dati = [str(e) for e in registro[spia.errori_prima_dei_dati:]]
    errori_tutti = [str(e) for e in registro[inizio:]]
    passo_dati = "download" if errori_dati else "lettura"
    passo = errore = None
    if esito == "OK":
        problemi = controlli_del_programma(spia.snapshot, etf.isin)
        if problemi:
            passo, errore = "controlli", " ".join(problemi)
    elif esito == "NON_RICONOSCIUTO":
        passo = "riconoscimento"
        errore = ("L'emittente non riconosce l'ISIN: non è più nel suo catalogo, oppure il "
                  "catalogo non si è potuto leggere.")
        if errori_tutti:
            errore += " Ultimo errore di rete: " + errori_tutti[-1]
    elif esito == "SOLO_IMPORT_MANUALE":
        passo = "download"
        errore = ("Per il programma questo emittente ora è «solo import manuale»: le posizioni "
                  "non si scaricano più in automatico. L'elenco della sentinella va aggiornato.")
    elif esito == "ANOMALIA":
        n = rec.get("n_holdings") or 0
        passo = "controlli" if rec.get("stato") == "ok" and n > 0 else passo_dati
        errore = rec.get("note") or _descrivi_anomalia(rec, spia.snapshot)
    else:
        # FALLITO, BLOCCATO_ANTIBOT, ECCEZIONE (e ogni esito nuovo di live_check)
        passo = "riconoscimento" if spia.passo == "riconoscimento" else passo_dati
        errore = (rec.get("note") or (errori_tutti[-1] if errori_tutti else "")
                  or f"esito {esito or 'sconosciuto'}")
        if esito == "BLOCCATO_ANTIBOT":
            errore = "Il sito blocca i programmi con una verifica anti-bot. " + errore
    return {
        "ok": passo is None,
        "passo": passo,
        "errore": pulisci_testo(errore) if errore else None,
        "posizioni": rec.get("n_holdings"),
        "somma_pesi": rec.get("somma_pesi"),
        "data_posizioni": rec.get("data_holdings"),
        "secondi": round(time.monotonic() - t0, 1),
    }


def _descrivi_anomalia(rec: dict, snapshot) -> str:
    testo = f"Stato «{rec.get('stato') or '?'}», {rec.get('n_holdings') or 0} posizioni lette."
    messaggio = getattr(snapshot, "message", None)
    if messaggio:
        testo += " " + str(messaggio)
    return testo


# ---------------------------------------------------------------------------
# La corsa: primo giro, attesa, nuovo tentativo per chi ha fallito
# ---------------------------------------------------------------------------

def _adesso() -> datetime:
    return datetime.now(timezone.utc)


def _iso(momento: datetime) -> str:
    return momento.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tentativo(prova, etf: EtfSentinella, numero: int) -> dict:
    t0 = time.monotonic()
    try:
        r = dict(prova(etf, numero) or {})
    except Exception as exc:                             # noqa: BLE001
        # prova_con_la_catena non solleva per i guasti dell'emittente (li raccoglie
        # live_check.check_one): un'eccezione qui è della sentinella stessa (strumento,
        # controlli, client, archivio). Non è un guasto dell'emittente: la prova non vale
        r = {"ok": False, "passo": "sentinella", "errore_della_sentinella": True,
             "errore": f"Errore inatteso della sentinella, non dell'emittente: "
                       f"{type(exc).__name__}: {exc}"}
    della_sentinella = bool(r.get("errore_della_sentinella")) or r.get("passo") == "sentinella"
    if della_sentinella:
        passo = "sentinella"
    else:
        passo = r.get("passo") if r.get("passo") in PASSI else (
            None if r.get("ok") else "lettura")
    esito = {
        "tentativo": numero,
        "ok": passo is None,
        "passo": passo,
        "errore_della_sentinella": della_sentinella,
        "errore": None if passo is None else pulisci_testo(
            r.get("errore") or "errore senza descrizione"),
        "posizioni": r.get("posizioni"),
        "somma_pesi": r.get("somma_pesi"),
        "data_posizioni": r.get("data_posizioni"),
        "secondi": r.get("secondi", round(time.monotonic() - t0, 1)),
    }
    riga = "OK" if esito["ok"] else f"FALLITO ({PASSI[esito['passo']]}): {esito['errore']}"
    print(f"  {EMITTENTI.get(etf.emittente, etf.emittente):<18} {etf.isin}  {etf.tipo:<15} "
          f"tentativo {numero}: {riga}", flush=True)
    return esito


def _minuti(n: int) -> str:
    return "1 minuto" if n == 1 else f"{n} minuti"


def esegui_sentinella(elenco, prova, *, attesa_minuti: int = ATTESA_PREDEFINITA,
                      dormi=time.sleep, adesso=_adesso) -> dict:
    """Prova ogni ETF dell'elenco con `prova(etf, tentativo)`; gli ETF falliti si
    riprovano una volta dopo `attesa_minuti`. Un emittente è «guasto» se almeno uno
    dei suoi ETF fallisce due volte di fila. Restituisce l'esito (JSON del rapporto).

    L'esito dice anche se la prova è «affidabile»: non lo è se la sentinella stessa ha
    avuto un errore (in un tentativo qualsiasi), o se tutti gli emittenti provati, da
    MINIMO_PER_TUTTI_GUASTI in su, risultano guasti insieme (quasi sempre la rete della
    macchina). Una prova non affidabile non apre, non commenta e non chiude segnalazioni."""
    inizio = adesso()
    voci: list[tuple[EtfSentinella, list[dict]]] = []
    for etf in elenco:
        voci.append((etf, [_tentativo(prova, etf, 1)]))
    da_riprovare = [(etf, tentativi) for etf, tentativi in voci if not tentativi[-1]["ok"]]
    if da_riprovare:
        nomi = ", ".join(dict.fromkeys(EMITTENTI.get(e.emittente, e.emittente)
                                       for e, _ in da_riprovare))
        if attesa_minuti > 0:
            print(f"\nNuovo tentativo fra {_minuti(attesa_minuti)} per: {nomi}", flush=True)
            dormi(attesa_minuti * 60)
        else:
            print(f"\nNuovo tentativo subito per: {nomi}", flush=True)
        for etf, tentativi in da_riprovare:
            tentativi.append(_tentativo(prova, etf, 2))
    fine = adesso()

    emittenti = []
    ordine = [c for c in EMITTENTI if any(e.emittente == c for e, _ in voci)]
    ordine += sorted({e.emittente for e, _ in voci} - set(ordine))
    for chiave in ordine:
        sue = [(e, t) for e, t in voci if e.emittente == chiave]
        guasti = [(e, t) for e, t in sue if not t[-1]["ok"]]
        emittenti.append({
            "chiave": chiave,
            "nome": EMITTENTI.get(chiave, chiave),
            "titolo": PREFISSO_TITOLO + EMITTENTI.get(chiave, chiave),
            "stato": "guasto" if guasti else "funziona",
            "riprovato": any(len(t) > 1 for _, t in sue),
            "etf": [{"isin": e.isin, "tipo": e.tipo, "nome": e.nome, "ok": t[-1]["ok"],
                     "tentativi": t} for e, t in sue],
            "guasti": [{"isin": e.isin, "tipo": e.tipo, "nome": e.nome,
                        "passo": t[-1]["passo"], "errore": t[-1]["errore"]}
                       for e, t in guasti],
        })
    errori_della_sentinella = [
        {"emittente": e.emittente, "isin": e.isin, "tentativo": t.get("tentativo"),
         "errore": t.get("errore")}
        for e, tentativi in voci for t in tentativi if t.get("errore_della_sentinella")]
    tutti_guasti = (len(emittenti) >= MINIMO_PER_TUTTI_GUASTI
                    and all(e["stato"] == "guasto" for e in emittenti))
    return {
        "strumento": "tools/sentinella.py",
        "programma": NOME_PROGRAMMA,
        "versione": APP_VERSION,
        "inizio": _iso(inizio),
        "fine": _iso(fine),
        "attesa_minuti": int(attesa_minuti),
        "affidabile": not errori_della_sentinella and not tutti_guasti,
        "errori_della_sentinella": errori_della_sentinella,
        "tutti_guasti": tutti_guasti,
        "emittenti": emittenti,
        "guasti": [e["chiave"] for e in emittenti if e["stato"] == "guasto"],
        "funzionanti": [e["chiave"] for e in emittenti if e["stato"] == "funziona"],
    }


def prova_affidabile(esito: dict) -> bool:
    """False se la prova non vale (vedi esegui_sentinella): niente segnalazioni.
    Un esito senza la voce «affidabile» (fatto a mano, nei test) vale come affidabile."""
    return bool(esito.get("affidabile", True))


def _perche_non_affidabile(esito: dict) -> str:
    """La spiegazione per il rapporto, in parole semplici."""
    motivi = []
    errori = esito.get("errori_della_sentinella") or []
    if errori:
        quanti = "un tentativo" if len(errori) == 1 else f"{len(errori)} tentativi"
        motivi.append(f"la sentinella stessa ha avuto un errore in {quanti} (passo "
                      "«sentinella»): va corretto lo strumento, non è un guasto degli "
                      "emittenti")
    if esito.get("tutti_guasti"):
        n = len(esito.get("emittenti") or [])
        motivi.append(f"tutti gli emittenti provati ({n} su {n}) risultano guasti insieme: "
                      "quasi sempre è un problema di rete della macchina di GitHub, non dei "
                      "siti")
    if not motivi:
        motivi.append("l'esito della prova non è completo")
    testo = "; ".join(motivi)
    return testo[0].upper() + testo[1:] + "."


# ---------------------------------------------------------------------------
# Rapporto in Markdown
# ---------------------------------------------------------------------------

def _data_ora(iso: str) -> str:
    try:
        momento = datetime.strptime(str(iso), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return str(iso)
    return momento.strftime("%d/%m/%Y %H:%M")


def _cella(testo) -> str:
    """Testo dentro una cella di tabella: niente | e niente menzioni (@nome); < e >
    come entità, altrimenti GitHub prende «<cartella>» o «<nome>» per HTML e li toglie."""
    t = " ".join(str(testo if testo is not None else "-").split())
    return (t.replace("|", "\\|").replace("@", "@​")
            .replace("<", "&lt;").replace(">", "&gt;"))


def _codice(testo) -> str:
    return "`" + str(testo).replace("`", "'").replace("|", "\\|") + "`"


def _dopo(esito: dict) -> str:
    attesa = int(esito.get("attesa_minuti") or 0)
    return f"dopo {_minuti(attesa)}" if attesa > 0 else "subito"


def _descrivi_etf(voce: dict) -> str:
    ultimo = voce["tentativi"][-1]
    if voce["ok"]:
        dettagli = []
        if ultimo.get("posizioni") is not None:
            dettagli.append(f"{ultimo['posizioni']} posizioni")
        if ultimo.get("data_posizioni"):
            dettagli.append(f"dati al {ultimo['data_posizioni']}")
        if len(voce["tentativi"]) > 1:
            dettagli.append("riuscito al nuovo tentativo")
        return f"{voce['isin']} ({voce['tipo']}): funziona" + (
            f", {', '.join(dettagli)}" if dettagli else "")
    return (f"{voce['isin']} ({voce['tipo']}): fallito due volte, "
            f"passo «{PASSI.get(ultimo.get('passo'), ultimo.get('passo'))}»")


def rapporto_markdown(esito: dict) -> str:
    emittenti = esito.get("emittenti") or []
    guasti = [e for e in emittenti if e.get("stato") == "guasto"]
    righe = [
        "## Sentinella delle fonti automatiche",
        "",
        f"Prova del {_data_ora(esito.get('inizio'))} (ora UTC) con "
        f"{esito.get('programma', NOME_PROGRAMMA)} {esito.get('versione', APP_VERSION)}: "
        "due ETF per emittente, provati con la catena del programma (riconoscimento "
        "dell'ISIN, download, lettura dei dati, controlli). Un emittente che fallisce viene "
        f"riprovato una volta, {_dopo(esito)}: è «guasto» solo se fallisce due volte di fila.",
        "",
    ]
    if not prova_affidabile(esito):
        righe.append("**Prova non affidabile: nessuna segnalazione aperta, commentata o "
                     f"chiusa.** {_perche_non_affidabile(esito)} Il dettaglio è qui sotto. Su "
                     "GitHub la corsa finisce con una croce rossa e il lunedì dopo la "
                     "sentinella riprova da sola.")
    elif not emittenti:
        righe.append("**Nessun emittente provato.**")
    elif not guasti:
        righe.append(f"**Tutti gli emittenti provati funzionano ({len(emittenti)} su "
                     f"{len(emittenti)}).**")
    else:
        righe.append(f"**Emittenti guasti: {', '.join(e['nome'] for e in guasti)}** "
                     f"({len(guasti)} su {len(emittenti)}). Le segnalazioni su GitHub le "
                     "gestisce il flusso «Sentinella».")
    righe += ["", "| Emittente | Esito | ETF provati |", "|---|---|---|"]
    for e in emittenti:
        stato = "**guasto**" if e.get("stato") == "guasto" else "funziona"
        if any(g.get("passo") == "sentinella" for g in e.get("guasti") or []):
            stato = "**errore della sentinella**"
        righe.append(f"| {_cella(e['nome'])} | {stato} | "
                     f"{_cella('; '.join(_descrivi_etf(v) for v in e.get('etf') or []))} |")
    righe += ["", "### Dettaglio dei tentativi", "",
              "| Emittente | ISIN | Tipo | Tentativo | Esito | Passo fallito | Errore | "
              "Posizioni | Somma dei pesi % | Dati al | Secondi |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for e in emittenti:
        for v in e.get("etf") or []:
            for t in v.get("tentativi") or []:
                righe.append(
                    f"| {_cella(e['nome'])} | {v['isin']} | {v['tipo']} | {t.get('tentativo')} | "
                    f"{'OK' if t.get('ok') else 'fallito'} | "
                    f"{_cella(PASSI.get(t.get('passo'), '-') if t.get('passo') else '-')} | "
                    f"{_cella(t.get('errore') or '-')} | {_cella(t.get('posizioni'))} | "
                    f"{_cella(t.get('somma_pesi'))} | {_cella(t.get('data_posizioni'))} | "
                    f"{_cella(t.get('secondi'))} |")
    return "\n".join(righe) + "\n"


# ---------------------------------------------------------------------------
# Segnalazioni su GitHub: che cosa aprire, commentare, chiudere
# ---------------------------------------------------------------------------

def _tabella_guasti(em: dict) -> list[str]:
    righe = ["| ISIN provato | Tipo | Passo fallito | Errore |", "|---|---|---|---|"]
    for g in em.get("guasti") or []:
        righe.append(f"| {_codice(g['isin'])} | {g['tipo']} | "
                     f"{_cella(PASSI.get(g.get('passo'), g.get('passo') or '-'))} | "
                     f"{_codice(g.get('errore') or '-')} |")
    return righe


def _quanti_falliti(em: dict) -> str:
    n, k = len(em.get("etf") or []), len(em.get("guasti") or [])
    if k >= n:
        return "nessuno degli ETF provati ha superato la prova"
    if k == 1:
        return f"un ETF su {n} non ha superato la prova"
    return f"{k} ETF su {n} non hanno superato la prova"


def _piede(esito: dict, corsa: str) -> list[str]:
    return [f"- Corsa della sentinella: {corsa}",
            f"- Data della prova: {_data_ora(esito.get('inizio'))} (ora UTC)",
            f"- Versione del programma: {esito.get('programma', NOME_PROGRAMMA)} "
            f"{esito.get('versione', APP_VERSION)}"]


#: Nell'apertura e in ogni commento di un emittente guasto: la sentinella gira sulle
#: macchine di GitHub, non sul PC di chi usa il programma.
FRASE_FALSO_ALLARME = (
    "Se nel programma, sul tuo PC, lo stesso ETF si aggiorna senza problemi, può essere un "
    "falso allarme: i siti a volte bloccano i server di GitHub (negli Stati Uniti). Dillo "
    "all'assistente prima di chiudere la segnalazione a mano.")


def testo_apertura(esito: dict, em: dict, corsa: str) -> str:
    nome = em["nome"]
    funzionanti = [v for v in em.get("etf") or [] if v.get("ok")]
    righe = [
        f"La sentinella settimanale ha trovato **{nome}** guasto: {_quanti_falliti(em)} né "
        f"al primo tentativo né al nuovo tentativo, fatto {_dopo(esito)}.",
        "",
        "La prova usa la stessa catena del programma: riconoscimento dell'ISIN, download, "
        "lettura dei dati, controlli.",
        "",
        *_tabella_guasti(em),
        "",
    ]
    if funzionanti:
        righe += ["Nella stessa corsa funzionano: " + ", ".join(
            f"{_codice(v['isin'])} ({v['tipo']})" for v in funzionanti) + ".", ""]
    righe += [
        *_piede(esito, corsa),
        "",
        "Che cosa fare: apri la corsa e leggi il rapporto «Sentinella delle fonti "
        "automatiche» nel riepilogo; prova lo stesso ETF nel programma (Aggiorna dati). Se il "
        "sito dell'emittente è cambiato, il programma va corretto in una versione nuova.",
        "",
        FRASE_FALSO_ALLARME,
        "",
        f"La sentinella aggiunge un commento qui a ogni corsa in cui {nome} resta guasto, e "
        "chiude da sola questa segnalazione quando lo trova di nuovo funzionante.",
    ]
    return "\n".join(righe) + "\n"


def testo_ancora_guasto(esito: dict, em: dict, corsa: str) -> str:
    righe = [
        f"La sentinella del {_data_ora(esito.get('inizio'))} (ora UTC) trova **{em['nome']}** "
        f"ancora guasto: {_quanti_falliti(em)} né al primo tentativo né al nuovo tentativo, "
        f"fatto {_dopo(esito)}.",
        "",
        *_tabella_guasti(em),
        "",
        *_piede(esito, corsa),
        "",
        FRASE_FALSO_ALLARME,
    ]
    return "\n".join(righe) + "\n"


def testo_chiusura(esito: dict, em: dict, corsa: str) -> str:
    provati = ", ".join(f"{_codice(v['isin'])} ({v['tipo']})" for v in em.get("etf") or [])
    al_nuovo = " (al nuovo tentativo)" if em.get("riprovato") else ""
    righe = [
        f"La sentinella del {_data_ora(esito.get('inizio'))} (ora UTC) trova **{em['nome']}** "
        f"di nuovo funzionante{al_nuovo}: {provati} scaricati, letti e controllati senza "
        "errori.",
        "",
        *_piede(esito, corsa),
        "",
        "La segnalazione si chiude da sola. Se il problema torna, la sentinella ne apre una "
        "nuova.",
    ]
    return "\n".join(righe) + "\n"


def testo_doppia(em: dict, tenuta: int) -> str:
    return (f"C'è già un'altra segnalazione aperta per **{em['nome']}**: la sentinella "
            f"continua nella #{tenuta}. Questa si chiude da sola, perché ce ne sia una sola "
            "per emittente.\n")


def decidi_segnalazioni(esito: dict, aperte, corsa: str) -> list[dict]:
    """Che cosa fare sulle segnalazioni di GitHub, dato l'esito della prova.

    `aperte`: le segnalazioni APERTE con l'etichetta «sentinella», come le dà
    «gh issue list --json number,title». Per ogni emittente provato:
      * guasto, nessuna segnalazione aperta  -> «apri» «Sentinella: <emittente>»;
      * guasto, segnalazione aperta          -> «commenta» quella (la più vecchia);
      * funziona, segnalazione aperta        -> «chiudi» con un commento;
      * più segnalazioni aperte per lo stesso emittente: resta la più vecchia, le
        altre si chiudono come doppie. Così non ce n'è mai più di una aperta.
    Gli emittenti non provati in questa corsa (opzione --solo) non si toccano.
    Una prova non affidabile (errore della sentinella, o tutti gli emittenti guasti:
    vedi esegui_sentinella) non tocca nessuna segnalazione: nessuna azione.
    Ogni azione: {"azione", "emittente", "titolo", "numero", "motivo", "testo"}."""
    if not prova_affidabile(esito):
        return []
    per_titolo: dict[str, list[int]] = {}
    for voce in aperte or []:
        if not isinstance(voce, dict):
            continue
        try:
            numero = int(voce.get("number"))
        except (TypeError, ValueError):
            continue
        per_titolo.setdefault(str(voce.get("title") or "").strip(), []).append(numero)
    azioni: list[dict] = []
    for em in esito.get("emittenti") or []:
        chiave = em.get("chiave")
        if chiave not in EMITTENTI or em.get("stato") not in ("guasto", "funziona"):
            continue
        em = dict(em, nome=EMITTENTI[chiave])
        titolo = titolo_segnalazione(chiave)
        numeri = sorted(set(per_titolo.get(titolo, [])))

        def azione(tipo, numero=None, motivo=None, testo=""):
            azioni.append({"azione": tipo, "emittente": chiave, "titolo": titolo,
                           "numero": numero, "motivo": motivo, "testo": testo})

        if em["stato"] == "guasto":
            if not numeri:
                azione("apri", testo=testo_apertura(esito, em, corsa))
                continue
            azione("commenta", numeri[0], testo=testo_ancora_guasto(esito, em, corsa))
            for doppia in numeri[1:]:
                azione("chiudi", doppia, "not planned", testo_doppia(em, numeri[0]))
        else:
            for numero in numeri:
                azione("chiudi", numero, "completed", testo_chiusura(esito, em, corsa))
    return azioni


# ---------------------------------------------------------------------------
# La prova dal vero (rete) e la riga di comando
# ---------------------------------------------------------------------------

def _prova_dal_vero(elenco, attesa_minuti: int) -> dict:
    """La prova con la rete, in una cartella dati temporanea creata qui e cancellata
    alla fine: nessun dato e nessuna impostazione di chi lancia lo strumento.

    Ogni giro (primo tentativo, nuovo tentativo) ha il suo client HTTP e il suo
    archivio (giro_<n>.sqlite3 nella cartella temporanea), e i robots.txt letti si
    dimenticano: il nuovo tentativo non riusa cookie, errori di robots.txt né il
    catalogo parziale salvato al primo giro (iShares e Vanguard lo terrebbero valido
    24 ore). Le risorse di un giro si chiudono quando comincia il successivo, e alla fine."""
    cartella = Path(tempfile.mkdtemp(prefix="etfpa_sentinella_"))
    _CARTELLE_DA_NASCONDERE.append(str(cartella))
    dati_prima = os.environ.get("ETFPA_DATA_DIR")
    temporanei_prima = tempfile.tempdir
    giri: dict[int, tuple] = {}         # numero del giro -> (client HTTP, archivio)

    def chiudi_giri() -> None:
        while giri:
            http, store = giri.pop(next(iter(giri)))
            try:
                store.close()
            finally:
                http.close()

    try:
        os.environ["ETFPA_DATA_DIR"] = str(cartella / "dati")
        (cartella / "temporanei").mkdir()
        tempfile.tempdir = str(cartella / "temporanei")
        from app.database.store import Store
        from app.networking.robots import CACHE as ROBOTS
        from app.providers.registry import PROVIDER_CLASSES
        classi = {c.key: c for c in PROVIDER_CLASSES}
        mancanti = sorted({e.emittente for e in elenco} - set(classi))
        if mancanti:
            raise ErroreStrumento(
                "Emittenti dell'elenco che il programma non ha più fra quelli automatici: "
                + ", ".join(mancanti) + ". Aggiornare ETF_DA_PROVARE in tools/sentinella.py.")

        def risorse_del_giro(numero: int) -> tuple:
            if numero not in giri:
                chiudi_giri()
                ROBOTS.azzera()
                http = client_http()
                try:
                    store = Store(cartella / f"giro_{numero}.sqlite3")
                except BaseException:
                    http.close()
                    raise
                giri[numero] = (http, store)
            return giri[numero]

        def prova(etf: EtfSentinella, tentativo: int) -> dict:
            # un provider nuovo a ogni tentativo, e client e archivio nuovi a ogni giro:
            # niente memoria del tentativo prima
            http, store = risorse_del_giro(tentativo)
            return prova_con_la_catena(classi[etf.emittente](http, store), etf, http)

        try:
            with warnings.catch_warnings():
                # openpyxl avvisa per ogni file Excel senza stile predefinito (alcuni
                # emittenti li pubblicano così): non è un guasto e sporca il registro
                warnings.filterwarnings("ignore", message="Workbook contains no default style",
                                        category=UserWarning, module=r"openpyxl(\.|$)")
                return esegui_sentinella(elenco, prova, attesa_minuti=attesa_minuti)
        finally:
            chiudi_giri()
    finally:
        tempfile.tempdir = temporanei_prima
        if dati_prima is None:
            os.environ.pop("ETFPA_DATA_DIR", None)
        else:
            os.environ["ETFPA_DATA_DIR"] = dati_prima
        shutil.rmtree(cartella, ignore_errors=True)


def _minuti_di_attesa(testo: str) -> int:
    try:
        n = int(str(testo).strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"«{testo}» non è un numero intero di minuti") from None
    if not 0 <= n <= ATTESA_MASSIMA:
        raise argparse.ArgumentTypeError(f"servono da 0 a {ATTESA_MASSIMA} minuti")
    return n


def parser_prova() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sentinella.py",
        description="Sentinella delle fonti automatiche: due ETF per ognuno dei nove "
                    "emittenti con fonte automatica, provati con la catena del programma.",
        epilog="Sottocomando «segnalazioni»: decide quali segnalazioni aprire, commentare o "
               "chiudere su GitHub (le esegue il flusso con gh). Aiuto: "
               "python tools/sentinella.py segnalazioni --help")
    p.add_argument("--solo", metavar="EMITTENTI",
                   help="solo questi emittenti, separati da virgole: "
                        + ", ".join(EMITTENTI) + " (vanno bene anche i nomi)")
    p.add_argument("--attesa-minuti", type=_minuti_di_attesa, default=ATTESA_PREDEFINITA,
                   metavar="N",
                   help=f"minuti di attesa prima del nuovo tentativo per gli emittenti falliti "
                        f"(predefinito {ATTESA_PREDEFINITA}; 0 = subito, per le prove)")
    p.add_argument("--json", type=Path, metavar="FILE", help="dove scrivere il rapporto JSON")
    p.add_argument("--md", type=Path, metavar="FILE", help="dove scrivere il rapporto Markdown")
    p.add_argument("--elenco", action="store_true",
                   help="mostra gli ETF provati e finisce (nessuna richiesta di rete)")
    p.add_argument("--dettagli", action="store_true",
                   help="mostra anche i messaggi del programma durante la prova")
    return p


def parser_segnalazioni() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sentinella.py segnalazioni",
        description="Dall'esito della prova e dalle segnalazioni aperte decide che cosa "
                    "aprire, commentare o chiudere su GitHub. Scrive azioni.json e i testi "
                    "nella cartella indicata; non usa la rete.")
    p.add_argument("--esito", type=Path, required=True, metavar="FILE",
                   help="rapporto JSON della prova (opzione --json)")
    p.add_argument("--aperte", type=Path, required=True, metavar="FILE",
                   help="segnalazioni aperte con l'etichetta «sentinella», come le scrive "
                        "«gh issue list --json number,title»")
    p.add_argument("--corsa", required=True, metavar="INDIRIZZO",
                   help="indirizzo della corsa su GitHub (va nei testi)")
    p.add_argument("--cartella", type=Path, required=True, metavar="CARTELLA",
                   help="dove scrivere azioni.json e i testi delle segnalazioni")
    return p


def _scrivi(percorso: Path, testo: str) -> None:
    percorso.parent.mkdir(parents=True, exist_ok=True)
    percorso.write_text(testo, encoding="utf-8")


def _avviso_github(testo: str, tipo: str = "warning") -> str:
    """Riga di annotazione di GitHub Actions (caratteri speciali codificati)."""
    t = str(testo).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::{tipo}::{t}"


def _main_prova(argv) -> int:
    p = parser_prova()
    a = p.parse_args(argv)
    try:
        chiavi = scegli_emittenti(a.solo)
    except ValueError as exc:
        p.error(str(exc))
    elenco = etf_degli_emittenti(chiavi)
    if a.elenco:
        for etf in elenco:
            print(f"{EMITTENTI[etf.emittente]:<18} {etf.isin}  {etf.tipo:<15} {etf.nome}")
        return 0
    logging.basicConfig(level=logging.INFO if a.dettagli else logging.ERROR,
                        format="%(levelname)s %(name)s: %(message)s")
    print(f"Sentinella: {len(elenco)} ETF di {len(chiavi)} emittenti, "
          f"{NOME_PROGRAMMA} {APP_VERSION}", flush=True)
    esito = _prova_dal_vero(elenco, a.attesa_minuti)
    markdown = rapporto_markdown(esito)
    if a.json:
        _scrivi(a.json, json.dumps(esito, ensure_ascii=False, indent=1) + "\n")
    if a.md:
        _scrivi(a.md, markdown)
    riepilogo = os.environ.get("GITHUB_STEP_SUMMARY")
    if riepilogo:
        with open(riepilogo, "a", encoding="utf-8") as f:
            f.write(markdown + "\n")
    elif not a.md:
        print("\n" + markdown, flush=True)          # lanciata a mano: il rapporto qui
    guasti = [e for e in esito["emittenti"] if e["stato"] == "guasto"]
    su_github = os.environ.get("GITHUB_ACTIONS") == "true"
    if not prova_affidabile(esito):
        # il passo diventa rosso (GitHub avvisa per posta) e quello delle segnalazioni
        # non parte; il rapporto qui sopra dice perché
        print(_avviso_github(MESSAGGIO_NON_AFFIDABILE, "error") if su_github
              else "\n" + MESSAGGIO_NON_AFFIDABILE, flush=True)
        for errore in esito.get("errori_della_sentinella") or []:
            print(f"  Errore della sentinella ({EMITTENTI.get(errore.get('emittente'), '?')} "
                  f"{errore.get('isin')}, tentativo {errore.get('tentativo')}): "
                  f"{errore.get('errore')}", flush=True)
        return 1
    if su_github:
        for e in guasti:
            for g in e["guasti"]:
                print(_avviso_github(f"Sentinella: {e['nome']} guasto - {g['isin']} "
                                     f"({PASSI.get(g['passo'], g['passo'])}): {g['errore']}"))
    print("\nEmittenti guasti: " + (", ".join(e["nome"] for e in guasti) if guasti else
                                    "nessuno"), flush=True)
    return 0


def _main_segnalazioni(argv) -> int:
    p = parser_segnalazioni()
    a = p.parse_args(argv)
    if not re.match(r"^https?://\S+$", a.corsa):
        p.error("--corsa deve essere l'indirizzo della corsa (https://...)")
    try:
        esito = json.loads(a.esito.read_text(encoding="utf-8-sig"))
        testo = a.aperte.read_text(encoding="utf-8-sig").strip()
        aperte = json.loads(testo) if testo else []
    except (OSError, ValueError) as exc:
        raise ErroreStrumento(f"File non leggibile: {exc}") from exc
    if not isinstance(esito, dict) or not isinstance(aperte, list):
        raise ErroreStrumento("Esito o elenco delle segnalazioni aperte in un formato inatteso.")
    azioni = decidi_segnalazioni(esito, aperte, a.corsa)
    a.cartella.mkdir(parents=True, exist_ok=True)
    elenco = []
    for i, azione in enumerate(azioni, 1):
        nome = f"testo_{i:02d}.md"
        _scrivi(a.cartella / nome, azione["testo"])
        elenco.append(dict(azione, testo=nome))
    _scrivi(a.cartella / "azioni.json", json.dumps(elenco, ensure_ascii=False, indent=1) + "\n")
    if not prova_affidabile(esito):
        print("Segnalazioni: " + MESSAGGIO_NON_AFFIDABILE)
    elif not azioni:
        print("Segnalazioni: nulla da aprire, commentare o chiudere.")
    for azione in azioni:
        dove = f" #{azione['numero']}" if azione["numero"] else ""
        print(f"Segnalazioni: {azione['azione']}{dove} «{azione['titolo']}»")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv[:1] == ["segnalazioni"]:
            return _main_segnalazioni(argv[1:])
        return _main_prova(argv)
    except ErroreStrumento as exc:
        print(f"Errore della sentinella: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
