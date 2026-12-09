"""Versione 1.12.0: il programma dentro il pacchetto del Microsoft Store (MSIX).

Il pacchetto dichiara la sola capacità runFullTrust, e il programma riconosce da
solo, mentre gira, di essere impacchettato: lo chiede a Windows con
GetCurrentPackageFullName (nessun file segnale). Solo in quel caso:

* la cartella dei dati è un'altra, vera e separata da quella della versione
  classica: %LOCALAPPDATA%\\Packages\\<nome di famiglia>\\LocalCache\\ETFPortfolioAnalyzer;
* le impostazioni stanno in un file impostazioni.ini in quella cartella, non nel
  registro di Windows;
* le finestre «Salva» propongono la cartella Documenti vera dell'utente;
* i pulsanti che aprono file e cartelle danno agli altri programmi il percorso vero.

Fuori dal pacchetto tutto resta com'era. Qui Windows è finto: le funzioni dei
pacchetti e delle cartelle dell'utente sono sostituite, nessun pacchetto viene
registrato, la cartella dei dati vera e il registro non si toccano mai. La prova
sul pacchetto vero (registrato in Windows) resta da fare a mano prima dell'invio.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import contextlib
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from app import config

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QSettings
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

    from app.gui import impostazioni
    QT = True
except ImportError:                                    # pragma: no cover
    QT = False

RADICE = Path(__file__).resolve().parents[2]
#: nomi inventati, fatti come quelli che Windows dà a un pacchetto dello Store
#: (dalla 1.13.0 con il nome del programma, ImieiETF)
COMPLETO = "12345Editore.ImieiETF_1.13.0.0_x64__abcdefghjkmnp"
FAMIGLIA = "12345Editore.ImieiETF_abcdefghjkmnp"
SPAZIO_INSUFFICIENTE = 122          # ERROR_INSUFFICIENT_BUFFER
SENZA_PACCHETTO = 15700             # APPMODEL_ERROR_NO_PACKAGE
#: FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
FOLDERID_DOCUMENTI = (0xFDD39AD0, 0x238F, 0x46AF,
                      bytes([0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7]))


# ------------------------------------------------------------- Windows finto
class Kernel32Finto:
    """Risponde come Windows alle due funzioni dei pacchetti (appmodel.h).

    Prima chiamata (senza spazio per il nome): "spazio insufficiente" e quanti
    caratteri servono, oppure "nessun pacchetto". Seconda chiamata: il nome.
    `primo_esito` e `secondo_esito` forzano una risposta inattesa.
    """

    def __init__(self, completo=None, famiglia=None, *, primo_esito=None, secondo_esito=None):
        self._nomi = {"GetCurrentPackageFullName": completo,
                      "GetCurrentPackageFamilyName": famiglia}
        self._primo, self._secondo = primo_esito, secondo_esito
        self.chiamate: list[str] = []

    def __getattr__(self, nome):
        if nome.startswith("_") or nome not in self._nomi:
            raise AttributeError(nome)

        def funzione(p_lunghezza, testo):
            self.chiamate.append(nome)
            lunghezza = p_lunghezza._obj               # l'intero passato con byref()
            valore = self._nomi[nome]
            if testo is None:
                if self._primo is not None:
                    return self._primo
                if valore is None:
                    return SENZA_PACCHETTO
                lunghezza.value = len(valore) + 1
                return SPAZIO_INSUFFICIENTE
            if self._secondo is not None:
                return self._secondo
            assert lunghezza.value >= len(valore) + 1
            testo.value = valore
            return 0
        return funzione


class ShellFinta:
    """SHGetKnownFolderPath e CoTaskMemFree finti: annota che cosa viene chiesto."""

    def __init__(self, cartella, esito=0):
        self.cartella, self.esito = cartella, esito
        self.chieste: list[tuple] = []
        self.liberate = 0

    def SHGetKnownFolderPath(self, p_guid, _opzioni, _utente, p_percorso):   # noqa: N802
        guid = p_guid._obj
        self.chieste.append((guid.a, guid.b, guid.c, bytes(guid.d)))
        if self.esito == 0:
            p_percorso._obj.value = str(self.cartella)
        return self.esito

    def CoTaskMemFree(self, _memoria):                                       # noqa: N802
        self.liberate += 1


def _dimentica_pacchetto() -> None:
    """Il programma chiede a Windows una volta sola: fra una prova e l'altra si azzera."""
    config.in_pacchetto_msix.cache_clear()
    config.nome_famiglia_pacchetto.cache_clear()


@contextlib.contextmanager
def windows_finto(*, completo=COMPLETO, famiglia=FAMIGLIA, compilato=True,
                  con_etfpa_data_dir=False, kernel32=None):
    """Finge il programma compilato dentro un pacchetto MSIX (o, con completo=None,
    il programma classico). Senza `con_etfpa_data_dir` toglie ETFPA_DATA_DIR, come
    sul PC di un utente: i percorsi finiscono comunque nella LOCALAPPDATA di prova."""
    if sys.platform != "win32":
        pytest.skip("l'app del Microsoft Store esiste solo su Windows")
    finto = kernel32 if kernel32 is not None else Kernel32Finto(completo, famiglia)
    try:
        with mock.patch.object(config, "_kernel32", lambda: finto), \
                mock.patch.object(sys, "frozen", compilato, create=True), \
                mock.patch.dict(os.environ):
            if not con_etfpa_data_dir:
                os.environ.pop("ETFPA_DATA_DIR", None)
            _dimentica_pacchetto()
            yield finto
    finally:
        _dimentica_pacchetto()


def documenti_finti(shell):
    return mock.patch.object(config, "_shell", lambda: (shell, shell))


class GuardiaRegistro:
    """Sta al posto di QSettings in app.gui.impostazioni: un file .ini si apre
    davvero, la forma "registro di Windows" viene solo annotata, mai eseguita."""

    def __init__(self):
        self.Format = QSettings.Format
        self.registro: list[tuple] = []

    def __call__(self, *argomenti):
        if len(argomenti) == 2 and argomenti[1] == QSettings.Format.IniFormat:
            return QSettings(*argomenti)
        self.registro.append(argomenti)
        return mock.Mock(name="impostazioni nel registro (finte)")


@pytest.fixture(autouse=True)
def ambiente(tmp_path_factory, monkeypatch):
    """Ogni prova lavora in una cartella temporanea: LOCALAPPDATA e ETFPA_DATA_DIR
    puntano lì, il registro non si apre mai, il pacchetto si dimentica."""
    # Nome corto apposta: la cartella dell'app dello Store è lunga e, sotto una
    # cartella temporanea dal nome lungo, supererebbe i 260 caratteri di Windows.
    base = tmp_path_factory.mktemp("s")
    locale = base / "Local"
    monkeypatch.setenv("LOCALAPPDATA", str(locale))
    monkeypatch.setenv("ETFPA_DATA_DIR", str(base / "dati_di_prova"))
    guardia = None
    if QT:
        guardia = GuardiaRegistro()
        monkeypatch.setattr(impostazioni, "QSettings", guardia)
    _dimentica_pacchetto()
    yield SimpleNamespace(base=base, locale=locale, classica=locale / config.APP_NAME,
                          guardia=guardia)
    _dimentica_pacchetto()


con_qt = pytest.mark.skipif(not QT, reason="Qt non disponibile")


# ------------------------------------------------- riconoscimento del pacchetto
def test_dentro_il_pacchetto_lo_dice_windows():
    with windows_finto() as kernel32:
        assert config.in_pacchetto_msix() is True
        assert config.nome_famiglia_pacchetto() == FAMIGLIA
        assert config.in_pacchetto_msix() is True
        assert config.nome_famiglia_pacchetto() == FAMIGLIA
    # Windows si interroga una volta sola: due chiamate per funzione (misura, poi nome)
    assert kernel32.chiamate == ["GetCurrentPackageFullName"] * 2 + \
        ["GetCurrentPackageFamilyName"] * 2


def test_il_programma_classico_non_e_un_pacchetto():
    with windows_finto(completo=None, famiglia=None) as kernel32:
        assert config.in_pacchetto_msix() is False
        assert config.nome_famiglia_pacchetto() is None
    assert kernel32.chiamate == ["GetCurrentPackageFullName"]


@pytest.mark.parametrize("primo, secondo", [
    (0, None),                       # "riuscito" senza aver dato spazio: non ha senso
    (87, None),                      # parametro non valido
    (SPAZIO_INSUFFICIENTE, None),    # spazio insufficiente, ma lunghezza rimasta a zero
    (None, SPAZIO_INSUFFICIENTE),    # la seconda chiamata non riesce
    (None, 87),
])
def test_una_risposta_inattesa_vale_come_programma_classico(ambiente, primo, secondo):
    kernel32 = Kernel32Finto(COMPLETO, FAMIGLIA, primo_esito=primo, secondo_esito=secondo)
    with windows_finto(kernel32=kernel32):
        assert config.in_pacchetto_msix() is False
        assert config.nome_famiglia_pacchetto() is None
        assert config.user_data_dir() == ambiente.classica


def test_funzione_assente_o_libreria_non_caricata(ambiente):
    class WindowsSenzaPacchetti:                       # nessuna GetCurrentPackage...
        pass

    with windows_finto(kernel32=WindowsSenzaPacchetti()):
        assert config.in_pacchetto_msix() is False
        assert config.user_data_dir() == ambiente.classica

    def non_caricata():
        raise OSError("libreria non caricata")

    with windows_finto(), mock.patch.object(config, "_kernel32", non_caricata):
        assert config.in_pacchetto_msix() is False
        assert config.user_data_dir() == ambiente.classica


def test_avviato_dai_sorgenti_non_e_mai_il_pacchetto(ambiente):
    """Con il Python del Microsoft Store l'identità sarebbe quella di Python, non la
    nostra: solo il programma compilato si considera impacchettato."""
    with windows_finto(compilato=False) as kernel32:
        assert config.in_pacchetto_msix() is False
        assert config.nome_famiglia_pacchetto() is None
        assert config.user_data_dir() == ambiente.classica
    assert kernel32.chiamate == []


def test_su_altri_sistemi_e_sempre_falso():
    with windows_finto() as kernel32, mock.patch.object(sys, "platform", "linux"):
        assert config.in_pacchetto_msix() is False
        assert config.nome_famiglia_pacchetto() is None
        assert config.cartella_documenti() is None
    assert kernel32.chiamate == []


@pytest.mark.parametrize("nome", [None, "", "..", "a\\b", "a/b", "nome:flusso", "finale.",
                                  " spazio", "do*ve"])
def test_nome_di_famiglia_non_usabile_come_cartella(ambiente, nome):
    """Non dovrebbe succedere; se succede i dati vanno comunque in una cartella
    propria, mai in quella della versione classica."""
    with windows_finto(famiglia=nome):
        assert config.in_pacchetto_msix() is True
        assert config.nome_famiglia_pacchetto() is None
        assert config.user_data_dir() == ambiente.locale / "ETFPortfolioAnalyzerStore"
        assert config.user_data_dir() != ambiente.classica


def test_le_funzioni_vere_di_windows_rispondono():
    """Senza finzioni: su questo PC le chiamate vere a Windows non danno errori."""
    if sys.platform != "win32":
        pytest.skip("funzioni di Windows")
    nome = config._nome_del_pacchetto("GetCurrentPackageFullName")
    assert nome is None or isinstance(nome, str)
    assert config.in_pacchetto_msix() is False         # le prove girano dai sorgenti
    documenti = config.cartella_documenti()
    assert documenti is None or isinstance(documenti, Path)


# ------------------------------------------------------------ cartella dei dati
def test_cartella_dei_dati_dell_app_dello_store(ambiente):
    with windows_finto():
        dati = config.user_data_dir()
        assert dati == ambiente.locale / "Packages" / FAMIGLIA / "LocalCache" / config.APP_NAME
        cartelle = config.ensure_dirs()
        assert cartelle["base"] == dati
        assert set(cartelle) == {"base", "database", "cache", "raw", "logs", "exports",
                                 "portfolios"}
        assert all(p == dati or dati in p.parents for p in cartelle.values())
        assert all(p.is_dir() for p in cartelle.values())
        assert config.db_path() == dati / "database" / "etfpa.sqlite3"
    # separata dalla versione classica, che non viene né letta né creata
    assert ambiente.classica not in dati.parents and dati not in ambiente.classica.parents
    assert not ambiente.classica.exists()


def test_fuori_dal_pacchetto_la_cartella_dei_dati_e_quella_di_sempre(ambiente):
    with windows_finto(completo=None, famiglia=None):
        assert config.user_data_dir() == ambiente.classica
        cartelle = config.ensure_dirs()
        assert cartelle["exports"] == ambiente.classica / "exports"
        assert cartelle["portfolios"] == ambiente.classica / "portfolios"
        assert config.db_path() == ambiente.classica / "database" / "etfpa.sqlite3"
    assert not (ambiente.locale / "Packages").exists()


def test_etfpa_data_dir_ha_sempre_la_precedenza(ambiente):
    scelta = ambiente.base / "dati_di_prova"
    shell = ShellFinta(ambiente.base)
    with documenti_finti(shell), windows_finto(con_etfpa_data_dir=True):
        assert config.in_pacchetto_msix() is True
        assert config.user_data_dir() == scelta
        assert config.cartella_salvataggi("exports") == scelta / "exports"
        assert config.cartella_salvataggi("portfolios") == scelta / "portfolios"
    assert shell.chieste == []                         # Documenti non viene nemmeno chiesta
    assert not (ambiente.locale / "Packages").exists()


# ----------------------------------------------------------------- impostazioni
@con_qt
def test_impostazioni_dell_app_dello_store_in_un_file(ambiente):
    with windows_finto():
        atteso = config.user_data_dir() / "impostazioni.ini"
        qs = impostazioni.qsettings()
        assert Path(qs.fileName()) == atteso
        assert qs.format() == QSettings.Format.IniFormat
        qs.setValue("interfaccia/lingua", "de")
        qs.sync()
        assert atteso.is_file()
        assert impostazioni.qsettings().value("interfaccia/lingua") == "de"
    assert atteso.parent == ambiente.locale / "Packages" / FAMIGLIA / "LocalCache" / config.APP_NAME
    assert ambiente.guardia.registro == []             # il registro non è stato aperto
    assert not ambiente.classica.exists()


@con_qt
def test_impostazioni_del_programma_classico_nel_registro(ambiente):
    with windows_finto(completo=None, famiglia=None):
        impostazioni.qsettings()
    assert ambiente.guardia.registro == [(config.APP_NAME, config.APP_NAME)]
    assert list(ambiente.base.rglob("impostazioni.ini")) == []


@con_qt
def test_impostazioni_con_etfpa_data_dir_come_prima(ambiente):
    atteso = ambiente.base / "dati_di_prova" / "impostazioni.ini"
    assert Path(impostazioni.qsettings().fileName()) == atteso
    with windows_finto(con_etfpa_data_dir=True):
        assert Path(impostazioni.qsettings().fileName()) == atteso
    assert ambiente.guardia.registro == []


def test_le_impostazioni_si_aprono_in_un_punto_solo():
    """Tutto il programma passa da app.gui.impostazioni.qsettings(): è lì che l'app
    dello Store sceglie il file al posto del registro."""
    altrove = [f.relative_to(RADICE).as_posix()
               for f in [*sorted((RADICE / "app").rglob("*.py")), RADICE / "main.py"]
               if f.name != "impostazioni.py"
               and re.search(r"\bQSettings\s*\(|\bwinreg\b", f.read_text(encoding="utf-8"))]
    assert altrove == []


# ------------------------------------------------- Documenti e percorsi «veri»
def test_cartella_documenti_e_quella_che_indica_windows(ambiente):
    if sys.platform != "win32":
        pytest.skip("funzioni di Windows")
    spostata = ambiente.base / "OneDrive" / "Documenti"          # Documenti spostata
    shell = ShellFinta(spostata)
    with documenti_finti(shell):
        assert config.cartella_documenti() == spostata
    assert shell.chieste == [FOLDERID_DOCUMENTI]
    assert shell.liberate == 1                         # la memoria torna a Windows


def test_cartella_documenti_se_windows_non_la_indica(ambiente):
    if sys.platform != "win32":
        pytest.skip("funzioni di Windows")
    errore = ShellFinta(ambiente.base, esito=-2147024894)        # 0x80070002: non trovata
    with documenti_finti(errore):
        assert config.cartella_documenti() is None
    assert errore.liberate == 1                        # va restituita anche dopo un errore
    with documenti_finti(ShellFinta("")):
        assert config.cartella_documenti() is None

    def non_caricata():
        raise OSError("libreria non caricata")

    with mock.patch.object(config, "_shell", non_caricata):
        assert config.cartella_documenti() is None


def test_salva_propone_documenti_solo_nell_app_dello_store(ambiente):
    documenti = ambiente.base / "OneDrive" / "Documenti"
    documenti.mkdir(parents=True)
    shell = ShellFinta(documenti)
    with documenti_finti(shell):
        with windows_finto():
            assert config.cartella_salvataggi("portfolios") == documenti
            assert config.cartella_salvataggi("exports") == documenti
            assert list(documenti.iterdir()) == []     # in Documenti non si crea nulla
        chieste = len(shell.chieste)
        with windows_finto(completo=None, famiglia=None):
            assert config.cartella_salvataggi("portfolios") == ambiente.classica / "portfolios"
            assert config.cartella_salvataggi("exports") == ambiente.classica / "exports"
            assert (ambiente.classica / "exports").is_dir()
        assert len(shell.chieste) == chieste           # il programma classico non la chiede


def test_senza_documenti_resta_la_cartella_dei_dati(ambiente):
    inaccessibile = mock.Mock()
    inaccessibile.is_dir.side_effect = PermissionError("accesso negato")
    casi = [documenti_finti(ShellFinta(ambiente.base / "non_esiste")),
            documenti_finti(ShellFinta(ambiente.base, esito=1)),
            mock.patch.object(config, "cartella_documenti", lambda: inaccessibile)]
    for caso in casi:
        with caso, windows_finto():
            dati = config.user_data_dir()
            assert config.cartella_salvataggi("exports") == dati / "exports"
            assert config.cartella_salvataggi("portfolios") == dati / "portfolios"
            assert (dati / "exports").is_dir()


def test_percorso_reale_solo_nell_app_dello_store(ambiente):
    visto = ambiente.locale / "cartella" / "report.pdf"
    vero = ambiente.base / "copia_del_pacchetto" / "cartella" / "report.pdf"
    originale = os.path.realpath

    def reale_finto(percorso, *args, **kwargs):
        if os.path.normcase(str(percorso)) == os.path.normcase(str(visto)):
            return str(vero)
        return originale(percorso, *args, **kwargs)

    with mock.patch.object(config.os.path, "realpath", reale_finto):
        with windows_finto(completo=None, famiglia=None):
            assert config.percorso_reale(visto) == str(visto)
            # nel programma classico il percorso non viene nemmeno riordinato
            assert config.percorso_reale("cartella/../file.pdf") == "cartella/../file.pdf"
        with windows_finto():
            assert config.percorso_reale(visto) == str(vero)
            assert config.percorso_reale(str(visto)) == str(vero)

    def non_riesce(percorso, *args, **kwargs):
        raise OSError("percorso non leggibile")

    with windows_finto(), mock.patch.object(config.os.path, "realpath", non_riesce):
        assert config.percorso_reale(visto) == str(visto)


# ---------------------------------------------------------------------- finestre
@pytest.fixture
def finestra(ambiente, monkeypatch):
    """Finestra principale con un servizio finto: non servono dati di prova né rete."""
    if not QT:
        pytest.skip("Qt non disponibile")
    from app.gui.main_window import MainWindow
    from app.models.core import Portfolio
    monkeypatch.setenv("ETFPA_NO_AUTOLOAD", "1")
    app = QApplication.instance() or QApplication([])
    servizio = mock.Mock(portfolio=Portfolio([]), reports={}, snapshots={}, ripartizioni={})
    # La finestra prenota il proprio avvio (_startup) un quarto di secondo dopo la
    # nascita. Lasciato a sé, scatterebbe più tardi, dentro le prove di un altro file,
    # e con questo servizio finto aprirebbe il messaggio «Portafoglio vuoto», che senza
    # schermo nessuno può chiudere. Per tutta la vita della fixture al suo posto c'è
    # una funzione che annota soltanto di essere stata chiamata.
    avvii = []

    def avvio_finto(self):
        avvii.append(self)

    monkeypatch.setattr(MainWindow, "_startup", avvio_finto)
    win = MainWindow(servizio)
    win.published_timer.stop()
    win._qapp = app
    yield win
    win._busy = False
    win.close()
    # Prima di lasciare la prova si aspetta che quel timer sia scattato DAVVERO (non
    # un tempo fisso) e che Qt lo abbia eliminato: qWait fa le due cose. Un timer
    # rimasto in sospeso su una funzione che dopo la prova non esiste più fa cadere
    # il processo all'uscita (0xC0000005), a prove tutte superate.
    from PySide6.QtTest import QTest
    for _ in range(250):                               # al massimo 5 secondi
        QTest.qWait(20)
        if any(w is win for w in avvii):
            break
    else:
        pytest.fail("il timer d'avvio della finestra di prova non è scattato")


def _proposte_delle_finestre_salva(win):
    """Apre le finestre «Salva» (annullandole) e restituisce i percorsi proposti."""
    from app.gui.catalogo_dialog import CatalogoDialog
    win.result = mock.Mock()                           # c'è un'analisi da esportare
    catalogo = CatalogoDialog(win.service, win.pool, win)
    try:
        with mock.patch.object(QFileDialog, "getSaveFileName",
                               return_value=("", "")) as salva, \
                mock.patch.object(QFileDialog, "getExistingDirectory",
                                  return_value="") as cartella, \
                mock.patch.object(QFileDialog, "getOpenFileName",
                                  return_value=("", "")) as apri:
            win.on_save()
            portafoglio = Path(salva.call_args[0][2])
            win.on_report_pdf()
            report = Path(salva.call_args[0][2])
            catalogo.esporta()
            inventario = Path(salva.call_args[0][2])
            win.on_export()
            esportazione = Path(cartella.call_args[0][2])
            win.on_load()
            carica = Path(apri.call_args[0][2])
            assert salva.call_count == 3
    finally:
        catalogo.close()
        win.result = None
    return SimpleNamespace(portafoglio=portafoglio, report=report, inventario=inventario,
                           esportazione=esportazione, carica=carica)


def test_finestre_salva_nell_app_dello_store_propongono_documenti(ambiente, finestra):
    from app.i18n import tr
    documenti = ambiente.base / "OneDrive" / "Documenti"
    documenti.mkdir(parents=True)
    with documenti_finti(ShellFinta(documenti)), windows_finto():
        p = _proposte_delle_finestre_salva(finestra)
        dati = config.user_data_dir()
    assert p.portafoglio == documenti / tr("portafoglio.json")
    assert p.report.parent == documenti and p.report.suffix == ".pdf"
    assert p.inventario == documenti / "inventario_etf.csv"
    assert p.esportazione == documenti
    # «Carica portafoglio» resta sulla cartella dei dati: lì ci sono le copie automatiche
    assert p.carica == dati / "portfolios"
    assert dati == ambiente.locale / "Packages" / FAMIGLIA / "LocalCache" / config.APP_NAME
    assert list(documenti.iterdir()) == []


def test_finestre_salva_nel_programma_classico_come_prima(ambiente, finestra):
    from app.i18n import tr
    documenti = ambiente.base / "Documenti"
    documenti.mkdir()
    shell = ShellFinta(documenti)
    with documenti_finti(shell), windows_finto(completo=None, famiglia=None):
        p = _proposte_delle_finestre_salva(finestra)
    assert p.portafoglio == ambiente.classica / "portfolios" / tr("portafoglio.json")
    assert p.report.parent == ambiente.classica / "exports" and p.report.suffix == ".pdf"
    assert p.inventario == ambiente.classica / "exports" / "inventario_etf.csv"
    assert p.esportazione == ambiente.classica / "exports"
    assert p.carica == ambiente.classica / "portfolios"
    assert shell.chieste == []


def test_finestre_salva_con_etfpa_data_dir_come_prima(ambiente, finestra):
    from app.i18n import tr
    scelta = ambiente.base / "dati_di_prova"
    p = _proposte_delle_finestre_salva(finestra)
    assert p.portafoglio == scelta / "portfolios" / tr("portafoglio.json")
    assert p.report.parent == scelta / "exports"
    assert p.inventario == scelta / "exports" / "inventario_etf.csv"
    assert p.esportazione == scelta / "exports"
    assert p.carica == scelta / "portfolios"


def _premi(etichetta):
    """Al posto di QMessageBox.exec: preme il pulsante con quel testo."""
    def esegui(box):
        pulsante = next(b for b in box.buttons() if b.text() == etichetta)
        pulsante.click()
        return 0
    return esegui


def _aperto(apri) -> Path:
    return Path(apri.call_args[0][0].toLocalFile())


def test_pulsanti_apri_file_e_apri_cartella(ambiente, finestra):
    from app.i18n import tr
    cartella = ambiente.locale / "exports" / "esportazione"
    file = cartella / "portafoglio.xlsx"
    veri = {os.path.normcase(str(file)): ambiente.base / "vero" / "portafoglio.xlsx",
            os.path.normcase(str(cartella)): ambiente.base / "vero"}
    originale = os.path.realpath

    def reale_finto(percorso, *args, **kwargs):
        vero = veri.get(os.path.normcase(str(percorso)))
        return str(vero) if vero is not None else originale(percorso, *args, **kwargs)

    def apri_da_finestra(etichetta):
        with mock.patch.object(QMessageBox, "exec", _premi(etichetta)), \
                mock.patch.object(QDesktopServices, "openUrl") as apri:
            finestra._esito_file("Titolo", "Testo", file, "Apri il file di prova", cartella)
        return apri

    with mock.patch.object(config.os.path, "realpath", reale_finto):
        # programma classico: il percorso di sempre
        with windows_finto(completo=None, famiglia=None):
            assert _aperto(apri_da_finestra("Apri il file di prova")) == file
            assert _aperto(apri_da_finestra(tr("Apri la cartella"))) == cartella
            apri_da_finestra(tr("Chiudi")).assert_not_called()
        # app dello Store: la posizione vera, quella che Excel ed Esplora file trovano
        with windows_finto():
            assert _aperto(apri_da_finestra("Apri il file di prova")) == veri[
                os.path.normcase(str(file))]
            assert _aperto(apri_da_finestra(tr("Apri la cartella"))) == ambiente.base / "vero"
            apri_da_finestra(tr("Chiudi")).assert_not_called()


def test_pulsante_della_cartella_dei_file_scaricati(ambiente, finestra):
    with windows_finto(completo=None, famiglia=None), \
            mock.patch.object(QDesktopServices, "openUrl") as apri:
        finestra._open_raw_dir()
    assert _aperto(apri) == ambiente.classica / "cache" / "raw"

    with windows_finto(), mock.patch.object(QDesktopServices, "openUrl") as apri:
        finestra._open_raw_dir()
        scaricati = config.ensure_dirs()["raw"]
    # una cartella vera del pacchetto: esiste, ed è quella che riceve Esplora file
    assert scaricati == (ambiente.locale / "Packages" / FAMIGLIA / "LocalCache"
                         / config.APP_NAME / "cache" / "raw")
    assert scaricati.is_dir()
    assert _aperto(apri) == Path(os.path.realpath(scaricati))


# -------------------------------------------------- documenti che accompagnano
def test_privacy_dice_dove_sono_i_dati_dell_app_dello_store():
    testo = (RADICE / "PRIVACY.md").read_text(encoding="utf-8")
    # le due versioni, in inglese e in italiano
    assert testo.count(r"%LOCALAPPDATA%\Packages") >= 2
    assert testo.count(r"LocalCache\ETFPortfolioAnalyzer") >= 2
    assert testo.count("impostazioni.ini") >= 2
    # che cosa succede disinstallando l'app dello Store
    assert "Windows deletes" in testo and "Windows cancella" in testo
    # resta valida per la versione classica (e per SignPath)
    assert r"%LOCALAPPDATA%\ETFPortfolioAnalyzer" in testo
    assert r"HKCU\Software\ETFPortfolioAnalyzer" in testo
    assert not re.search(r"[A-Za-z]:\\Users\\", testo)


#: Limiti di Partner Center (learn.microsoft.com, letti il 07/12/2026). La
#: descrizione breve ha un limite di 1.000 caratteri, ma lo Store ne mostra meno:
#: Microsoft consiglia di restare sotto 270.
LIMITI = {"Short description": 270, "Description": 10000,
          "What's new in this version": 1500, "Copyright and trademark info": 200,
          "Additional license terms": 10000}
STORE = RADICE / "distribuzione" / "store"
LINGUE = ("it", "en", "fr", "de", "es")


def _campi(testo: str) -> dict[str, str]:
    """I campi di una scheda: titolo «## ... (Nome del campo in Partner Center)» e,
    sotto, il testo da incollare in un riquadro ```text."""
    campi = {}
    for m in re.finditer(
            r"^## [^\n]*\(([^()\n]+)\)[^\n]*\n(?:(?!## )[^\n]*\n)*?```text\n([\s\S]*?)\n```",
            testo, flags=re.M):
        campi[m.group(1)] = m.group(2)
    return campi


def _store_o_salta() -> Path:
    if not STORE.is_dir():
        pytest.skip("distribuzione/store non c'è: le istruzioni per l'autore non fanno "
                    "parte della copia pubblica del progetto")
    return STORE


@pytest.mark.parametrize("lingua", LINGUE)
def test_schede_dello_store_entro_i_limiti_di_partner_center(lingua):
    testo = (_store_o_salta() / f"scheda_{lingua}.md").read_text(encoding="utf-8")
    campi = _campi(testo)
    for nome, limite in LIMITI.items():
        assert nome in campi, nome
        assert 0 < len(campi[nome]) <= limite, (nome, len(campi[nome]))
    # niente indirizzi web né HTML nei testi descrittivi
    for nome in ("Short description", "Description", "What's new in this version",
                 "Product features"):
        assert not re.search(r"https?://|www\.|<[a-z/]", campi[nome]), nome
    # la dipendenza da Internet e dai siti degli emittenti apre la descrizione (10.2.4)
    assert "Internet" in campi["Description"].split("\n", 1)[0]
    # al massimo 20 caratteristiche da 200 caratteri, senza puntini propri
    caratteristiche = campi["Product features"].split("\n")
    assert 1 <= len(caratteristiche) <= 20
    assert all(0 < len(c) <= 200 and not c.startswith(("-", "*", "•")) for c in caratteristiche)
    assert all(0 < len(d) <= 200 for d in campi["Screenshot captions"].split("\n"))
    # al massimo 7 parole chiave da 40 caratteri, 21 parole in tutto, senza marchi altrui
    chiavi = campi["Keywords"].split("\n")
    assert 1 <= len(chiavi) <= 7 and len(set(chiavi)) == len(chiavi)
    assert all(0 < len(c) <= 40 for c in chiavi)
    assert sum(len(c.split()) for c in chiavi) <= 21
    marchi = ("ishares", "vanguard", "amundi", "xtrackers", "spdr", "msci", "ftse", "s&p",
              "invesco", "lyxor", "hsbc", "vaneck", "wisdomtree", "ubs", "fidelity")
    assert not [c for c in chiavi if any(m in c.lower() for m in marchi)]
    # la licenza: un solo indirizzo, che lo Store mostra come collegamento
    assert campi["Additional license terms"] == \
        "https://github.com/<utente>/ImieiETF/blob/main/LICENSE"
    assert campi["Product name"] == "ImieiETF"      # dalla 1.13.0


def test_scheda_francese_con_gli_spazi_non_separabili():
    """In francese lo spazio prima di : ; ? ! e dentro « » non deve poter andare a capo."""
    campi = _campi((_store_o_salta() / "scheda_fr.md").read_text(encoding="utf-8"))
    for nome in ("Description", "What's new in this version", "Product features",
                 "Screenshot captions", "Short description", "Keywords"):
        assert not re.search(r" [:;?!»]|« ", campi[nome]), nome
    assert " :" in campi["Description"]


def test_note_per_la_certificazione():
    testo = (_store_o_salta() / "note_per_la_certificazione.md").read_text(encoding="utf-8")
    note = _campi(testo)["Notes for certification"]
    assert len(note) <= 2000 - 60          # margine per il nome utente di GitHub e la data
    # tre ETF a replica fisica, gli stessi dell'esempio nella finestra «Aggiungi ETF»
    for isin in ("IE00B4L5Y983", "IE00B5BMR087", "IE00B6YX5C33"):
        assert isin in note
    assert "LU1681043599" not in note      # sintetico: il programma lo esclude dall'analisi
    for parola in ("runFullTrust", "robots.txt", "Add ETF", "Update data"):
        assert parola in note
    assert "unvirtualizedResources" not in note


def test_nei_materiali_per_lo_store_nessun_dato_personale():
    cartella = _store_o_salta()
    file = sorted(cartella.glob("*.md"))
    assert {f.name for f in file} == {f"scheda_{c}.md" for c in LINGUE} | {
        "note_per_la_certificazione.md", "dati_dell_invio.md"}
    for f in file:
        testo = f.read_text(encoding="utf-8")
        assert not re.search(r"[A-Za-z]:\\Users\\", testo), f.name
        assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", testo), f.name
        # l'indirizzo del repository è sempre il segnaposto
        for indirizzo in re.findall(r"github\.com/[^\s/`)]+", testo):
            assert indirizzo == "github.com/<utente>", (f.name, indirizzo)
