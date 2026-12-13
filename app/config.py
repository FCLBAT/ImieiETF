"""Configurazione globale, percorsi e soglie.

Tutti i percorsi usano pathlib. Su Windows i dati utente finiscono in
%LOCALAPPDATA%\\ETFPortfolioAnalyzer; su Linux/macOS in ~/.local/share/...
Dalla 1.12.0 l'app del Microsoft Store (pacchetto MSIX) usa una cartella dei
dati propria, dentro quella del suo pacchetto: vedi in_pacchetto_msix().
"""
from __future__ import annotations

import functools
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

APP_NAME = "ETFPortfolioAnalyzer"
APP_VERSION = "1.14.0"
#: Il nome del programma come lo vede chi lo usa (dalla 1.12.0 in questa costante; dalla
#: 1.13.0 è «ImieiETF», una parola sola, uguale in tutte le lingue: è un nome proprio e
#: non si traduce). È l'UNICO punto del programma che lo scrive come nome visibile:
#: titoli delle finestre, «Informazioni sul programma», guida, scelta della lingua,
#: autodiagnosi, report ed esportazioni lo prendono da qui, e build.spec lo legge da qui
#: per le proprietà dell'eseguibile (ProductName). Il nome del FILE eseguibile
#: (ImieiETF.exe, NOME_ESEGUIBILE in build.spec) coincide, ma è un'altra cosa: l'aiuto
#: della riga di comando (app/cli.py) lo scrive a parte. Fuori dal programma il nome è
#: ripetuto in molti file del progetto (installatore, guide, documenti, istruzioni,
#: test): per cambiarlo NON basta cambiarlo qui, va cercato in tutto il progetto, perché
#: i test ne controllano solo una parte.
#: APP_NAME invece è il nome TECNICO, quello con cui il programma è nato, e non va mai
#: cambiato: decide la cartella dei dati (%LOCALAPPDATA%\ETFPortfolioAnalyzer), la
#: chiave delle impostazioni nel registro di Windows e il nome con cui il programma si
#: presenta ai siti (lo User-Agent resta APP_NAME/versione, vedi Settings.user_agent).
#: Così chi aggiorna da una versione precedente ritrova portafogli, dati e impostazioni.
NOME_PROGRAMMA = "ImieiETF"

#: Dalla 1.14.0: il repository pubblico del progetto su GitHub, «utente/nome». Chi fa una
#: copia derivata del progetto cambia questa riga: tutti gli indirizzi qui sotto (avviso di
#: versione nuova, «Segnala un problema») vengono da qui, e nessun altro file del programma
#: scrive l'indirizzo a mano.
REPOSITORY_GITHUB = "FCLBAT/ImieiETF"
#: pagina del progetto
PAGINA_PROGETTO = f"https://github.com/{REPOSITORY_GITHUB}"
#: pagina dell'ultima versione pubblicata (download)
PAGINA_ULTIMA_VERSIONE = f"{PAGINA_PROGETTO}/releases/latest"
#: API di GitHub che risponde con i dati dell'ultima versione pubblicata (app/aggiornamenti.py)
API_ULTIMA_VERSIONE = f"https://api.github.com/repos/{REPOSITORY_GITHUB}/releases/latest"
#: pagina di una segnalazione nuova (app/segnalazione.py)
NUOVA_SEGNALAZIONE = f"{PAGINA_PROGETTO}/issues/new"

# Data in cui le fonti dei provider sono state verificate manualmente.
SOURCES_VERIFIED_ON = "2026-09-12"


def build_timestamp() -> datetime:
    """Data di build del programma, ricavata dai file, non scritta a mano.

    Requisito dei deliverable: versione **e data di build** devono essere
    visibili. Una costante da aggiornare a mano invecchia in silenzio, quindi
    il valore si legge dai file:
      * eseguibile PyInstaller -> data del file .exe;
      * esecuzione da sorgente -> data del file .py più recente del pacchetto.
    """
    try:
        if getattr(sys, "frozen", False):
            return datetime.fromtimestamp(Path(sys.executable).stat().st_mtime)
        pkg = Path(__file__).resolve().parent
        ts = max((f.stat().st_mtime for f in pkg.rglob("*.py")), default=None)
        if ts:
            return datetime.fromtimestamp(ts)
    except OSError:
        pass
    return datetime.now()


def build_label() -> str:
    """Es. "1.0.0 - build del 14/09/2026 00:12"."""
    # import qui: config.py e' importato da quasi tutto (niente import circolari)
    from app.i18n import N_
    from app.utils import formato
    return N_("{versione} - build del {data}").format(
        versione=APP_VERSION, data=formato.data_ora(build_timestamp()))


# ------------------------------------------ app del Microsoft Store (dalla 1.12.0)
# Il pacchetto MSIX dello Store dichiara la sola capacità "runFullTrust". In un
# pacchetto così Windows devia le scritture sotto AppData e nel registro: i file
# NUOVI finiscono in una copia privata del pacchetto, che Esplora file ed Excel a
# quel percorso non vedono, mentre i file che esistono già (quelli della versione
# classica) vengono modificati al loro posto. Per non mescolare i dati delle due
# versioni, dentro il pacchetto il programma usa percorsi propri e veri: cartella
# dei dati (user_data_dir), impostazioni (app/gui/impostazioni.py), cartella
# proposta per i salvataggi (cartella_salvataggi). Fuori dal pacchetto non cambia
# nulla. Fonti, lette su learn.microsoft.com il 07/12/2026:
#   windows/msix/desktop/desktop-to-uwp-behind-the-scenes  (AppData e registro)
#   windows/msix/desktop/flexible-virtualization  ("Files in the virtualized
#       location are visible only to the app"; fuori da AppData si scrive ovunque
#       l'utente possa scrivere)
#   windows/win32/api/appmodel/nf-appmodel-getcurrentpackagefullname

#: Esiti delle funzioni GetCurrentPackage... di Windows (appmodel.h). Il terzo esito
#: documentato, 15700 (APPMODEL_ERROR_NO_PACKAGE), vuol dire "nessun pacchetto".
_ERROR_SUCCESS = 0
_ERROR_INSUFFICIENT_BUFFER = 122


def _kernel32():
    """Libreria di Windows con le funzioni dei pacchetti (i test la sostituiscono)."""
    import ctypes
    return ctypes.windll.kernel32


def _nome_del_pacchetto(funzione: str) -> str | None:
    """Chiama GetCurrentPackageFullName o GetCurrentPackageFamilyName di Windows.

    None se il processo non ha un'identità di pacchetto (programma classico), se
    la funzione manca o se risponde in modo inatteso: nel dubbio vale il
    comportamento di sempre.
    """
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        chiama = getattr(_kernel32(), funzione)
        lunghezza = ctypes.c_uint32(0)
        # Prima chiamata senza spazio per il nome: dentro un pacchetto Windows
        # risponde "spazio insufficiente" e dice quanti caratteri servono.
        if (chiama(ctypes.byref(lunghezza), None) != _ERROR_INSUFFICIENT_BUFFER
                or not lunghezza.value):
            return None
        testo = ctypes.create_unicode_buffer(lunghezza.value)
        if chiama(ctypes.byref(lunghezza), testo) != _ERROR_SUCCESS:
            return None
        return testo.value or None
    except Exception:                                  # noqa: BLE001
        return None


@functools.lru_cache(maxsize=1)
def in_pacchetto_msix() -> bool:
    """True se il programma gira come app impacchettata (Microsoft Store, MSIX).

    Lo dice Windows (GetCurrentPackageFullName): nessun file segnale. Vale solo
    per il programma compilato: avviato dai sorgenti con il Python del Microsoft
    Store, l'identità di pacchetto sarebbe quella di Python, non la nostra. Su
    altri sistemi è sempre False. L'identità non cambia mentre il programma gira,
    quindi Windows si interroga una volta sola.
    """
    if not getattr(sys, "frozen", False):
        return False
    return _nome_del_pacchetto("GetCurrentPackageFullName") is not None


@functools.lru_cache(maxsize=1)
def nome_famiglia_pacchetto() -> str | None:
    """Nome di famiglia del pacchetto ("Nome_identificativoEditore"): è il nome
    della cartella che Windows gli assegna. None fuori dal pacchetto."""
    if not in_pacchetto_msix():
        return None
    nome = _nome_del_pacchetto("GetCurrentPackageFamilyName")
    # è usato come nome di cartella: niente separatori o caratteri vietati
    if not nome or any(c in nome for c in '\\/:*?"<>|') or nome.strip(". ") != nome:
        return None
    return nome


def _cartella_dati_pacchetto(locale: Path) -> Path:
    """Cartella dei dati dell'app del Microsoft Store:
    %LOCALAPPDATA%\\Packages\\<nome di famiglia>\\LocalCache\\ETFPortfolioAnalyzer.

    * È separata da quella della versione classica, che l'app dello Store non
      legge e non modifica.
    * È un percorso vero, dentro l'archivio dei dati che Windows assegna a ogni
      pacchetto: Esplora file ed Excel lo aprono.
    * LocalCache e non LocalState: LocalState può entrare nei backup automatici
      di Windows su OneDrive, LocalCache è la cartella "where you can save files
      that are not included in backup and restore". I dati restano sul PC, come
      dice PRIVACY.md.
    * Windows la cancella quando l'app viene disinstallata ("The system removes
      the contents of these data stores completely and cleanly when your app is
      uninstalled"): per questo le finestre «Salva» propongono Documenti.

    Fonti (learn.microsoft.com, 07/12/2026):
    windows/apps/develop/data/store-and-retrieve-app-data;
    uwp/api/windows.storage.applicationdata.localcachefolder e .localfolder;
    windows/msix/msix-troubleshooting-guide ("%LocalAppData%\\Packages\\<PFN>\\...").
    """
    famiglia = nome_famiglia_pacchetto()
    if famiglia:
        return locale / "Packages" / famiglia / "LocalCache" / APP_NAME
    # Pacchetto senza un nome di famiglia leggibile (non dovrebbe succedere): una
    # cartella con un nome proprio, mai quella della versione classica.
    return locale / (APP_NAME + "Store")


def user_data_dir() -> Path:
    """Directory dati utente, dipendente dalla piattaforma."""
    override = os.environ.get("ETFPA_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        if in_pacchetto_msix():
            return _cartella_dati_pacchetto(Path(base))
        return Path(base) / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / APP_NAME


def ensure_dirs() -> dict[str, Path]:
    base = user_data_dir()
    paths = {
        "base": base,
        "database": base / "database",
        "cache": base / "cache",
        "raw": base / "cache" / "raw",
        "logs": base / "logs",
        "exports": base / "exports",
        "portfolios": base / "portfolios",
    }
    for p in paths.values():
        p.mkdir(parents=True, exist_ok=True)
    return paths


def _shell():
    """Librerie di Windows per le cartelle dell'utente (i test le sostituiscono)."""
    import ctypes
    return ctypes.windll.shell32, ctypes.windll.ole32


def cartella_documenti() -> Path | None:
    """La cartella Documenti vera dell'utente, anche se è stata spostata (per
    esempio in OneDrive). None se Windows non la indica, o su altri sistemi."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _Guid(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD),
                        ("d", ctypes.c_ubyte * 8)]

        # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
        documenti = _Guid(0xFDD39AD0, 0x238F, 0x46AF,
                          (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
        shell32, ole32 = _shell()
        percorso = ctypes.c_wchar_p()
        try:
            if shell32.SHGetKnownFolderPath(ctypes.byref(documenti), 0, None,
                                            ctypes.byref(percorso)) != 0:
                return None
            return Path(percorso.value) if percorso.value else None
        finally:
            ole32.CoTaskMemFree(percorso)      # la memoria è di Windows: va restituita
    except Exception:                                  # noqa: BLE001
        return None


def cartella_salvataggi(chiave: str) -> Path:
    """Cartella proposta dalle finestre «Salva» (portafoglio, esportazione, report
    PDF, inventario del catalogo). `chiave` è "portfolios" o "exports".

    Programma classico: la cartella dei dati, come sempre. App del Microsoft
    Store: la cartella Documenti dell'utente, perché quella dei dati sta dentro
    la cartella del pacchetto e Windows la cancella con la disinstallazione. Se
    Documenti non si trova resta la cartella dei dati; ETFPA_DATA_DIR ha sempre
    la precedenza.
    """
    if in_pacchetto_msix() and not os.environ.get("ETFPA_DATA_DIR"):
        documenti = cartella_documenti()
        try:
            if documenti is not None and documenti.is_dir():
                return documenti
        except OSError:
            pass
    return ensure_dirs()[chiave]


def percorso_reale(percorso) -> str:
    """Percorso da passare a Esplora file, a Excel o al lettore PDF.

    Programma classico: il percorso così com'è, come sempre. App del Microsoft
    Store: un file che l'utente ha salvato sotto AppData può stare nella copia
    privata del pacchetto, e a quel percorso gli altri programmi non lo trovano;
    si passa allora la posizione vera, che os.path.realpath sa ricavare
    (documentazione di Python, "Using Python on Windows", paragrafo "Redirection
    of local data, registry, and temporary paths").
    """
    testo = str(percorso)
    if not in_pacchetto_msix():
        return testo
    try:
        return os.path.realpath(testo)
    except OSError:
        return testo


def db_path() -> Path:
    return ensure_dirs()["database"] / "etfpa.sqlite3"


def resource_path(relative: str) -> Path:
    """Percorso risorsa compatibile con PyInstaller (sys._MEIPASS)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relative
    return Path(__file__).resolve().parent.parent / relative


@dataclass
class FreshnessThresholds:
    """Soglie (in giorni) per l'indicatore di freschezza dei dati.

    green: eta <= green_max_days
    yellow: green_max_days < eta <= yellow_max_days
    red: eta > yellow_max_days
    """

    green_max_days: int = 5
    yellow_max_days: int = 20
    #: Soglie per le fonti che pubblicano UNA VOLTA AL MESE (Vanguard): il
    #: dato di fine mese esce di norma entro la meta' del mese successivo
    #: (misurato: 31/07 ancora l'ultimo disponibile il 13/09, 30/09 gia'
    #: disponibile il 25/10). Con le soglie giornaliere un dato mensile
    #: perfettamente aggiornato appariva "DATI VECCHI" in rosso.
    monthly_green_max_days: int = 50
    monthly_yellow_max_days: int = 75

    def level(self, age_days: int | None, cadence: str = "daily") -> str:
        if age_days is None:
            return "unknown"
        if cadence == "monthly":
            green, yellow = self.monthly_green_max_days, self.monthly_yellow_max_days
        else:
            green, yellow = self.green_max_days, self.yellow_max_days
        if age_days <= green:
            return "green"
        if age_days <= yellow:
            return "yellow"
        return "red"


#: Cadenza con cui ciascun emittente pubblica la composizione dei fondi.
#: Verificata sulle fonti, non supposta: tutti giornalieri tranne Vanguard.
PUBLICATION_CADENCE = {
    "Vanguard": "monthly",
}


def cadence_for(provider: str | None) -> str:
    """'daily' oppure 'monthly' per il nome visualizzato del provider."""
    return PUBLICATION_CADENCE.get(provider or "", "daily")


@dataclass
class Settings:
    freshness: FreshnessThresholds = field(default_factory=FreshnessThresholds)
    http_timeout: float = 45.0
    http_retries: int = 3
    rate_limit_per_host: float = 1.0  # secondi minimi fra due richieste allo stesso host
    user_agent: str = (
        f"{APP_NAME}/{APP_VERSION} (portfolio look-through tool; contact: local user)"
    )
    keep_raw_files: bool = True
    #: Dalla 1.8.0: formato dei file CSV esportati. "it" = punto e virgola fra
    #: le colonne e virgola decimale (Excel in italiano, doppio clic);
    #: "int" = virgola fra le colonne e punto decimale (Excel in inglese,
    #: Python, R, database). Vedi app/exporters/celle.py.
    csv_format: str = "it"
    #: Dalla 1.8.0: dopo "Aggiorna dati" si leggono anche le notizie ETF (in
    #: sottofondo, con le stesse regole della finestra Notizie), per segnalare
    #: sul pulsante «Notizie ETF» quelle che riguardano il portafoglio.
    notizie_con_aggiornamento: bool = True
    #: Dalla 1.14.0: una volta al giorno, dopo l'apertura, il programma chiede a GitHub il
    #: numero dell'ultima versione e avvisa se ce n'è una nuova (app/aggiornamenti.py).
    #: Impostazione «aggiornamenti/controlla»; nell'edizione del Microsoft Store non vale:
    #: lì gli aggiornamenti arrivano dallo Store.
    controlla_aggiornamenti: bool = True
    #: Gli ETF di riferimento (usati solo per completare paese/settore dei
    #: fondi che non li pubblicano, es. UBS) non vengono riscaricati se l'ultimo
    #: controllo riuscito e' piu' recente di cosi'.
    reference_max_age_hours: float = 24.0
    # Dalla 1.3.2 non c'e' piu' "max_raw_versions_per_etf": per ogni ETF si tiene
    # solo l'ultima versione (database e file), vedi Store._prune().
    # Soglia oltre la quale il confronto holdings-vs-breakdown del provider genera warning
    reconciliation_warn_pct: float = 2.0


SETTINGS = Settings()
