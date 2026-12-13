"""Finestra principale dell'applicazione."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QSize, Qt, QThreadPool, QTimer, QSettings, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QAbstractItemDelegate, QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog,
    QFrame, QGridLayout,
    QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QScrollArea, QSplitter, QSplitterHandle, QStatusBar, QTableView,
    QTabWidget, QToolBar, QVBoxLayout, QWidget,
)

from app.analytics.aggregation import BOND_NO_SECTOR, UNCLASSIFIED, AnalysisResult, company_weight
from app.analytics.normalization import paese_it, settore_it
from app.config import (
    APP_NAME, APP_VERSION, NOME_PROGRAMMA, SETTINGS, build_timestamp, ensure_dirs,
)
from app.gui.charts import HBarChart, top_n_with_other
from app.gui.dialogs import (
    AddETFDialog, AvvisiDialog, CompanyDetailDialog, GuidaDialog, ManualImportDialog,
    ModificaETFDialog, ProviderMatrixDialog, SettingsDialog,
)
from app.gui.impostazioni import qsettings
from app.gui.models import Column, ObjectTableModel, ROLE_OBJECT, SortFilterProxy
from app.gui.schede_150 import Schede150
from app.gui.schede_160 import Schede160
from app.gui.testo_sicuro import PaginaSicura, semplice
from app.gui.workers import (
    AggiornaETFWorker, AnalyseWorker, ExportWorker, PublishedWorker, RefreshWorker,
    ReportWorker, SchedaWorker,
)
from app.i18n import N_, tr, tr_testo, trc, trn
from app.models.core import FetchStatus
from app.service import AppService, setup_logging
from app.utils.formato import (
    data, data_ora, data_ora_breve, importo, numero, percentuale, separatore_decimale,
)

log = logging.getLogger(__name__)


def _maiuscola(frase: str) -> str:
    """Prima lettera maiuscola anche se la frase comincia con un tag (<b>...)."""
    import re
    m = re.match(r"((?:<[^>]+>)*)(\S)", frase)
    if not m:
        return frase
    return frase[:m.start(2)] + m.group(2).upper() + frase[m.end(2):]


_GREEN = QColor("#dcfce7")
_YELLOW = QColor("#fef9c3")
_RED = QColor("#fee2e2")
_GREY = QColor("#f1f5f9")

#: Etichette usate solo prima della prima analisi (poi vale lo stato del centro
#: di controllo). Dalla 1.3.3 sono le stesse parole degli stati della Dashboard:
#: prima comparivano anche "ATTENZIONE", "DATI VECCHI" e "Data ignota".
_FRESH_TEXT = {"green": N_("Aggiornato"), "yellow": N_("In ritardo"),
               "red": N_("Dati vecchi"), "unknown": N_("Data non dichiarata")}

#: Colori del semaforo del centro di controllo (sfondo tenue / testo deciso).
_LIV_BG = {"ok": _GREEN, "attenzione": _YELLOW, "problema": _RED}
_LIV_FG = {"ok": "#166534", "attenzione": "#854d0e", "problema": "#b91c1c"}
_LIV_BAR = {"ok": "#15803d", "attenzione": "#a16207", "problema": "#b91c1c"}
_PRIO_COL = {0: "#b91c1c", 1: "#9a3412", 2: "#854d0e", 3: "#334155"}

_STATUS_TEXT = {
    FetchStatus.OK: "OK",
    FetchStatus.MANUAL: N_("Import manuale"),
    FetchStatus.CACHED_STALE: N_("Cache (non aggiornato)"),
    FetchStatus.SUSPECT: N_("Dataset sospetto"),
    FetchStatus.FAILED: N_("Aggiornamento fallito"),
    FetchStatus.NOT_SUPPORTED: N_("Nessuna fonte automatica"),
}


class BarraStato(QStatusBar):
    """Barra di stato con le lettere accentate (dalla 1.7.0): i messaggi del
    programma usano l'apostrofo ("è vuoto"), qui diventano "è vuoto"."""

    def showMessage(self, testo: str, timeout: int = 0) -> None:  # noqa: N802
        from app.utils.formato import accenti
        super().showMessage(accenti(testo or ""), timeout)


def _viva(finestra) -> bool:
    """La finestra esiste ancora (non è stata chiusa e distrutta da Qt)?"""
    if finestra is None:
        return False
    try:
        import shiboken6
        return shiboken6.isValid(finestra)
    except Exception:                                # noqa: BLE001
        return False


def _money(v, cur="EUR") -> str:
    return importo(v, cur)


def _pct(v) -> str:
    return percentuale(v, 2)


def build_label() -> str:
    """Come app.config.build_label (es. "1.9.0 - build del 06/12/2026 14:05"), nella lingua in uso."""
    return tr("{versione} - build del {data}", versione=APP_VERSION,
              data=data_ora(build_timestamp()))


def frase_assistente_ia() -> str:
    """Dalla 1.13.0: la frase della finestra «Informazioni sul programma» che dice come è
    sviluppato il programma, la stessa del README e delle guide, nella lingua in uso."""
    return tr("Questo programma è sviluppato con l'aiuto di un assistente di intelligenza "
              "artificiale (IA). Ogni versione è provata dall'autore e dai test automatici "
              "prima di essere pubblicata.")


def testo_informazioni() -> tuple[str, str]:
    """Titolo e testo (HTML) della finestra Aiuto > Informazioni sul programma, nella
    lingua in uso. Dalla 1.13.0 sta in una funzione a sé: la finestra la usa
    (MainWindow.on_informazioni) e l'autodiagnosi e i test leggono lo stesso testo senza
    aprire la finestra."""
    from app.gui.licenze_dialog import avviso_licenze
    return (tr("Informazioni su {app}", app=NOME_PROGRAMMA),
            f"<h3>{NOME_PROGRAMMA} {APP_VERSION}</h3>"
            f"<p>{build_label()}</p>"
            + "<p>" + tr("Analisi look-through di portafogli di ETF UCITS: i dati vengono "
                         "solo dai documenti ufficiali degli emittenti, con la loro data. "
                         "Nessun importo e nessuna composizione del portafoglio viene inviata "
                         "a terzi: ai siti degli emittenti arrivano solo gli ISIN.") + "</p>"
            + "<p>" + tr("Non è una consulenza finanziaria.") + "</p>"
            # 1.12.0: le licenze, con il pulsante «Licenze» (app/gui/licenze_dialog.py)
            + "<p>" + avviso_licenze() + "</p>"
            # 1.13.0: l'aiuto dell'intelligenza artificiale, come nel README e nelle guide
            + "<p>" + frase_assistente_ia() + "</p>"
            + "<p>" + tr("Guida completa: tasto F1.") + "</p>")


def _quote_testo(v) -> str:
    """Numero di quote senza zeri decimali inutili (12,5 e non 12,5000)."""
    return numero(v, 4).rstrip("0").rstrip(separatore_decimale())


def _limita_colonne(view, massimo: int = 320) -> None:
    """Adatta le colonne al contenuto, ma senza che una sola occupi tutto lo spazio.

    Es. "Treasury Note" ha decine di ISIN in un'unica cella: senza limite la
    colonna ISIN spingeva fuori vista paese, settore ed esposizione. Il testo
    completo resta nel suggerimento (tooltip) della cella.
    """
    view.resizeColumnsToContents()
    header = view.horizontalHeader()
    for col in range(header.count()):
        if (header.sectionResizeMode(col) != QHeaderView.ResizeMode.Stretch
                and header.sectionSize(col) > massimo):
            header.resizeSection(col, massimo)


class StatCard(QFrame):
    """Riquadro del cruscotto. Può essere reso cliccabile (vedi set_clickable)."""

    clicked = Signal()

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self._clickable = False
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setObjectName("statCard")
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        self.title = QLabel(title)
        self.title.setStyleSheet("color:#334155; font-size:11px; font-weight:600;")
        self.value = QLabel("-")
        self.value.setStyleSheet("font-size:21px; font-weight:700;")
        self.sub = QLabel("")
        self.sub.setStyleSheet("color:#334155; font-size:11px;")
        self.sub.setWordWrap(True)
        v.addWidget(self.title)
        v.addWidget(self.value)
        v.addWidget(self.sub)

    def set(self, value: str, sub: str = "", color: QColor | None = None) -> None:
        self.value.setText(semplice(value))
        self.sub.setText(semplice(sub))
        if color is not None:
            from app.gui import tema
            # bordo sinistro nel colore dello stato; i riquadri cliccabili hanno
            # anche il contorno blu, che si ispessisce sotto il mouse
            filo = tema.filo(color)
            contorno = (f"border:1px solid {tema.ACCENTO};" if self._clickable
                        else f"border:1px solid {tema.BORDO_TENUE};")
            sopra = (f"#statCard:hover {{ border:2px solid {tema.ACCENTO}; "
                     f"border-left:5px solid {filo}; }}" if self._clickable else "")
            self.setStyleSheet(f"#statCard {{ background: {color.name()}; border-radius:10px; "
                               f"{contorno} border-left:5px solid {filo}; }} {sopra}")

    def set_clickable(self, tooltip: str) -> None:
        """Mano sul passaggio del mouse, clic e tasti Invio/Spazio emettono `clicked`."""
        self._clickable = True
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip(tooltip)
        self.setAccessibleName(f"{self.title.text()} - {tooltip}")

    def mouseReleaseEvent(self, event):  # noqa: N802 (API Qt)
        if (self._clickable and event.button() == Qt.MouseButton.LeftButton
                and self.rect().contains(event.position().toPoint())):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):  # noqa: N802 (API Qt)
        if self._clickable and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter,
                                                Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ManigliaPortafoglio(QSplitterHandle):
    """Barra sotto la tabella Portafoglio: si trascina per ingrandirla o ridurla.

    Prima era una riga di 5 pixel quasi invisibile: la tabella restava alta due
    righe e non si capiva che si potesse allargare.
    """

    SUGGERIMENTO = N_("Trascina su o giù per ingrandire o ridurre il riquadro Portafoglio.\n"
                      "Doppio clic: lo ingrandisce o lo riporta alla misura iniziale.")

    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setToolTip(tr(self.SUGGERIMENTO))

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        sopra = self.underMouse()
        r = self.rect()
        p.fillRect(r.adjusted(0, 2, 0, -2), QColor("#cbd5e1" if sopra else "#e2e8f0"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#334155" if sopra else "#334155"))
        c = r.center()
        for i in range(-5, 6):
            p.drawEllipse(QPointF(c.x() + i * 9, c.y() + 0.5), 1.8, 1.8)
        p.end()

    def enterEvent(self, event):  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        divisore = self.splitter()
        if isinstance(divisore, DivisorePortafoglio):
            divisore.alterna()
        event.accept()


class DivisorePortafoglio(QSplitter):
    """Divide la tabella Portafoglio (sopra) dalle schede dei risultati (sotto)."""

    #: Righe visibili della tabella alla misura iniziale.
    RIGHE_INIZIALI = 8
    CHIAVE = "layout/altezza_portafoglio"
    MINIMO_TABELLA = 110
    MINIMO_SCHEDE = 160

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Vertical, parent)
        self.setHandleWidth(14)
        self.setChildrenCollapsible(False)
        self.setOpaqueResize(True)
        #: Funzione che restituisce l'altezza iniziale (impostata da MainWindow).
        self.misura_iniziale = lambda: 260

    def createHandle(self):  # noqa: N802
        return ManigliaPortafoglio(self.orientation(), self)

    def _totale(self) -> int:
        return max(0, sum(self.sizes()))

    def imposta_altezza(self, altezza: int) -> int:
        """Porta il riquadro Portafoglio a `altezza` pixel (entro i limiti)."""
        tot = self._totale()
        if tot <= 0:
            return 0
        massimo = max(self.MINIMO_TABELLA, tot - self.MINIMO_SCHEDE)
        h = int(max(self.MINIMO_TABELLA, min(altezza, massimo)))
        self.setSizes([h, tot - h])
        return h

    def alterna(self) -> None:
        """Doppio clic sulla barra: ingrandito (circa 2/3) <-> misura iniziale."""
        tot = self._totale()
        if tot <= 0:
            return
        if self.sizes()[0] < tot * 0.55:
            self.imposta_altezza(int(tot * 0.68))
        else:
            self.imposta_altezza(self.misura_iniziale())


class MainWindow(Schede150, Schede160, QMainWindow):
    def __init__(self, service: AppService):
        super().__init__()
        self.service = service
        self.pool = QThreadPool.globalInstance()
        self.result: AnalysisResult | None = None
        self._busy = False
        self._offline_mode = False
        self._closing = False
        #: dalla 1.6.0: ETF tolti mentre un lavoro era in corso; i loro dati in
        #: memoria si ripuliscono quando il lavoro finisce (_set_busy(False))
        self._rimossi_in_attesa: list[str] = []
        self._rimozioni_applicate = False
        #: dalla 1.6.0: una finestra di dettaglio per ETF (isin -> finestra)
        self._dettagli: dict = {}
        #: ultimo clic sul nome di un ETF (isin, istante): evita che il doppio
        #: clic che segue apra il dettaglio una seconda volta
        self._ultimo_link: tuple[str, float] | None = None
        #: dettagli da caricare quando finisce l'operazione in corso
        self._dettagli_in_attesa: set[str] = set()
        self.contributi_dialog = None
        self._catalogo = None
        self._notizie = None
        #: dalla 1.7.0: una sola copia di queste finestre
        self._dlg_confronto = None
        self._dlg_guida = None
        self._dlg_azienda = None
        #: dalla 1.7.0: True da quando closeEvent ha chiuso il servizio
        self._chiuso = False
        #: Dopo il caricamento dalla cache all'avvio, avvia un controllo online.
        self._online_check_after_analysis = False
        #: Scheda degli avvisi (si apre dal riquadro "Avvisi" della Dashboard).
        self.avvisi_dialog: AvvisiDialog | None = None
        self._ultimo_controllo = None
        self._ultima_analisi = None

        # il nome visibile (con gli spazi) viene da app/config.py, l'unico punto che lo scrive
        self.setWindowTitle(tr("{app} {versione} - analisi look-through ETF UCITS",
                               app=NOME_PROGRAMMA, versione=APP_VERSION))
        self._dimensiona_finestra()
        self._build_ui()
        self._refresh_portfolio_table()
        self._show_published()
        self.published_timer = QTimer(self)
        self.published_timer.setInterval(60_000)
        self.published_timer.timeout.connect(self._check_published_updates)
        self.published_timer.start()
        QTimer.singleShot(1500, self._check_published_updates)
        QTimer.singleShot(250, self._startup)

    # ------------------------------------------------ dimensioni della finestra
    LARGHEZZA_PREFERITA = 1440
    ALTEZZA_PREFERITA = 900

    def _dimensiona_finestra(self) -> None:
        """Dalla 1.7.0: la finestra non è mai più grande dello schermo.

        Riapre posizione e dimensioni dell'ultima volta; al primo avvio usa
        1440x900, ridotti allo spazio disponibile su schermi piccoli (1366x768,
        portatili con ingrandimento al 125-150%), dove si apre a tutto schermo.
        """
        self._apri_ingrandita = False
        if QApplication.platformName() not in ("offscreen", "minimal"):
            try:
                geometria = qsettings().value("finestra/geometria")
                if geometria and self.restoreGeometry(geometria):
                    return
            except Exception:                        # noqa: BLE001
                pass
        larghezza, altezza = self.LARGHEZZA_PREFERITA, self.ALTEZZA_PREFERITA
        schermo = QApplication.primaryScreen()
        if schermo is not None:
            disp = schermo.availableGeometry()
            if disp.width() < larghezza or disp.height() < altezza:
                larghezza = min(larghezza, int(disp.width() * 0.95))
                altezza = min(altezza, int(disp.height() * 0.95))
                self._apri_ingrandita = True
        self.resize(larghezza, altezza)
        if self._apri_ingrandita:
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

    def _salva_geometria(self) -> None:
        if QApplication.platformName() in ("offscreen", "minimal"):
            return
        try:
            qsettings().setValue("finestra/geometria", self.saveGeometry())
        except Exception:                            # noqa: BLE001
            pass

    # ------------------------------------------------ riquadro Portafoglio
    def _altezza_iniziale_portafoglio(self) -> int:
        """Altezza che mostra RIGHE_INIZIALI righe della tabella Portafoglio."""
        v = self.pf_view
        riga = v.verticalHeader().defaultSectionSize()
        intestazione = v.horizontalHeader().sizeHint().height()
        cornice = max(0, self.pf_box.height() - v.height()) if self.pf_box.isVisible() else 40
        barra = v.horizontalScrollBar().sizeHint().height()
        return (intestazione + DivisorePortafoglio.RIGHE_INIZIALI * riga
                + 2 * v.frameWidth() + cornice + barra)

    def _applica_misure_portafoglio(self) -> None:
        if self._misure_applicate:
            return
        self._misure_applicate = True
        salvata = None
        try:
            v = qsettings().value(DivisorePortafoglio.CHIAVE)
            salvata = int(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            salvata = None
        altezza = salvata or self._altezza_iniziale_portafoglio()
        # Dalla 1.7.0 al massimo meta' dello spazio al primo avvio: su uno
        # schermo 1366x768 le schede dei risultati restavano alte 160 pixel.
        tot = self.divisore._totale()
        if salvata is None and tot > 0:
            altezza = min(altezza, max(DivisorePortafoglio.MINIMO_TABELLA, int(tot * 0.5)))
        self.divisore.imposta_altezza(altezza)

    def _salva_misure_portafoglio(self) -> None:
        # Solo con una finestra vera: le prove automatiche (offscreen) non
        # devono cambiare l'altezza che l'utente ha scelto.
        if not self._misure_applicate or QApplication.platformName() in ("offscreen", "minimal"):
            return
        if getattr(self, "_schede_espanse", False):
            return          # con le schede espanse il riquadro Portafoglio e' nascosto
        try:
            qsettings().setValue(DivisorePortafoglio.CHIAVE,
                                                   int(self.divisore.sizes()[0]))
        except Exception:                            # noqa: BLE001
            pass

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._misure_applicate:
            QTimer.singleShot(0, self._applica_misure_portafoglio)

    # ---------------------------------------------------------- avvio
    def _has_store(self) -> bool:
        return getattr(self.service, "store", None) is not None

    def _startup(self) -> None:
        """Riapre l'ultimo portafoglio e mostra subito la situazione.

        1. carica il portafoglio salvato automaticamente all'ultima chiusura;
        2. mostra i dati dalla cache, ciascuno con la propria data (nessuna rete);
        3. se l'ultimo controllo online di un ETF è di un altro giorno o ha più
           di 6 ore (e l'opzione
           è attiva) avvia da solo "Aggiorna dati".
        """
        import os
        if not self._has_store() or os.environ.get("ETFPA_NO_AUTOLOAD"):
            return
        # Pulizia automatica (dalla 1.3.2): versioni superate, doppioni, dati
        # degli ETF tolti da piu' di 30 giorni, copie di troppo.
        self.status.showMessage(tr("Pulizia dei dati superati..."))
        QApplication.processEvents()
        self.service.manutenzione_dati()
        self.status.showMessage(tr("Pronto. Aggiungi gli ETF e premi Aggiorna dati. "
                                   "Guida: tasto F1."))
        if self.service.portfolio.positions:
            return
        try:
            if not self.service.load_autosave():
                self._guida_primo_avvio()
                return
        except Exception as exc:                     # noqa: BLE001
            log.warning("Ripristino del portafoglio non riuscito: %s", exc)
            return
        self._refresh_portfolio_table()
        self._show_published()
        da_controllare = True
        try:
            # Dalla 1.4.0: si ricontrolla se l'ultimo controllo e' di un altro
            # giorno o ha piu' di 6 ore (prima: 24 ore). Vedi
            # AppService.serve_controllo_online.
            da_controllare = self.service.serve_controllo_online()
        except Exception:                            # noqa: BLE001
            pass
        self._online_check_after_analysis = (da_controllare
                                             and self.chk_auto_check.isChecked())
        n_etf = len(self.service.portfolio.positions)
        self.status.showMessage(
            tr("Ripristinato l'ultimo portafoglio ({n} ETF): dati dalla cache, controllo delle "
               "fonti a seguire...", n=n_etf) if self._online_check_after_analysis
            else tr("Ripristinato l'ultimo portafoglio ({n} ETF): dati dalla cache.", n=n_etf))
        self.on_refresh(offline=True)
        # Questo caricamento dalla cache non e' la "Modalita' offline" scelta
        # dall'utente: prima lasciava il programma "offline" per tutta la sessione
        # e il controllo automatico delle pubblicazioni DWS/MSCI non partiva piu'
        # finche' non si premeva Aggiorna dati (trovato nella revisione 1.3.3).
        self._offline_mode = False
        self._mostra_guida_una_volta()

    def _mostra_guida_una_volta(self) -> bool:
        """Apre la guida la prima volta che si usa una versione che la contiene.

        Vale sia per chi installa da zero sia per chi aggiorna da una versione
        precedente (che la guida non l'aveva). Poi resta a portata di F1.
        """
        # Dalla 1.5.0 la chiave contiene l'edizione della guida: dopo un
        # aggiornamento che la rinnova, la guida nuova si apre una volta.
        from app.gui.dialogs import EDIZIONE_GUIDA
        chiave = f"guida_vista_{EDIZIONE_GUIDA}"
        qs = qsettings()
        if qs.value(chiave, False, type=bool):
            return False
        qs.setValue(chiave, True)
        self.on_guida()
        return True

    def _guida_primo_avvio(self) -> None:
        """Al primissimo avvio (nessun portafoglio salvato) apre la guida, una volta."""
        if not self._mostra_guida_una_volta():
            self.status.showMessage(tr("Pronto. Aggiungi gli ETF e premi Aggiorna dati. "
                                       "Guida: tasto F1."))

    def _autosave(self) -> None:
        if self._has_store():
            self.service.autosave()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        # Dalla 1.6.0 i pulsanti sono su due righe: in una sola, a 1440 pixel (la
        # larghezza con cui si apre la finestra) una parte finiva nascosta nel
        # menu ">>" di Qt. Prima riga: portafoglio, dati e analisi; seconda riga:
        # import, salvataggio, esportazione, riferimento e guida.
        tb = QToolBar(trc("barra", "Azioni"))          # comandi, non titoli azionari
        tb.setObjectName("barra_azioni")
        tb.setIconSize(QSize(18, 18))
        tb.setMovable(False)
        self.addToolBar(tb)
        self.barre_azioni = [tb]

        def act(text, slot, tip="", shortcut=None):
            a = QAction(text, self)
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
                # Dalla 1.7.0 il suggerimento dice sempre anche il tasto
                tasto = (shortcut.replace("Ctrl", tr("Ctrl")).replace("Shift", tr("Maiusc"))
                         .replace("Del", tr("Canc")))
                if tasto not in (tip or ""):
                    tip = f"{tip} ({tasto})" if tip else tasto
            if tip:
                a.setToolTip(tip)
            self.barre_azioni[-1].addAction(a)
            return a

        def nuova_riga():
            self.addToolBarBreak()
            seconda = QToolBar(tr("Altre azioni"))
            seconda.setObjectName("barra_azioni_2")
            seconda.setIconSize(QSize(18, 18))
            seconda.setMovable(False)
            self.addToolBar(seconda)
            self.barre_azioni.append(seconda)
            return seconda

        self.act_add = act(tr("Aggiungi ETF"), self.on_add, tr("Inserisci ISIN e importo"),
                           "Ctrl+N")
        self.act_modifica = act(tr("Modifica"), self.on_modifica,
                                tr("Modifica l'ETF selezionato: ISIN, importo o numero di "
                                   "quote, identificativo del fondo"), "Ctrl+M")
        self.act_del = act(tr("Rimuovi"), self.on_remove,
                           tr("Rimuove l'ETF selezionato (con Ctrl o Maiusc + clic se ne "
                              "selezionano più di uno); Ctrl+Z annulla"), "Del")
        # Dalla 1.7.0 il tasto Canc vale solo nella tabella Portafoglio: prima,
        # premuto in qualsiasi tabella dei risultati, toglieva senza chiedere
        # l'ETF selezionato nel portafoglio.
        self.act_del.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.act_annulla = QAction(tr("Annulla rimozione"), self)
        self.act_annulla.setShortcut(QKeySequence("Ctrl+Z"))
        self.act_annulla.setToolTip(tr("Rimette nel portafoglio gli ETF tolti per ultimi"))
        self.act_annulla.triggered.connect(self.on_annulla_rimozione)
        self.act_annulla.setEnabled(False)
        self.addAction(self.act_annulla)
        self.act_del_all = act(tr("Rimuovi tutti"), self.on_remove_all,
                               tr("Toglie tutti gli ETF dal portafoglio (prima ne salva una "
                                  "copia)"),
                               "Ctrl+Shift+Del")
        self.act_dettaglio = act(tr("Dettagli"), lambda: self.on_dettaglio_etf(),
                                 tr("Descrizione, composizione, fonti e qualità dell'ETF "
                                    "selezionato (anche: clic sul nome, doppio clic sulla riga, "
                                    "Invio)"), "Ctrl+D")
        self.act_confronta = act(tr("Confronta ETF..."), lambda: self.on_confronta(),
                                 tr("Confronta da 2 a 4 ETF affiancati: replica, date, fonti, "
                                    "paesi, settori, concentrazione e sovrapposizione"),
                                 "Ctrl+Shift+C")
        self.act_catalogo = act(tr("Catalogo ETF..."), self.on_catalogo,
                                tr("Tutti gli ETF degli emittenti supportati, con metodo di "
                                   "replica dichiarato e disponibilità della composizione"),
                                "Ctrl+K")
        tb.addSeparator()
        self.act_refresh = act(tr("Aggiorna dati"), self.on_refresh,
                               tr("Verifica le fonti online e scarica se ci sono dati più "
                                  "recenti"),
                               "F5")
        self.act_force = act(tr("Forza download"), lambda: self.on_refresh(force=True),
                             tr("Riscarica ignorando la cache"), "Ctrl+F5")
        self.act_offline = act(tr("Modalità offline"), lambda: self.on_refresh(offline=True),
                               tr("Usa solo i dati già presenti nella cache locale"))
        tb.addSeparator()
        self.act_analyse = act(tr("Analizza"), self.on_analyse, tr("Esegue il look-through"),
                               "F9")
        self.act_simula = act(tr("Simulatore..."), self.on_simulatore,
                              tr("Prova ad aggiungere, togliere o cambiare ETF e confronta il "
                                 "risultato con il portafoglio attuale, senza modificarlo"),
                              "Ctrl+Shift+S")
        tb = nuova_riga()
        self.act_manual = act(tr("Import manuale..."), self.on_manual_import,
                              tr("Carica un file holdings scaricato a mano"), "Ctrl+Shift+I")
        self.act_broker = act(tr("Importa dal broker..."), self.on_importa_broker,
                              tr("Legge il file del portafoglio esportato dal broker (Fineco, "
                                 "Directa, Degiro...): ISIN, quantità e controvalore"), "Ctrl+I")
        tb.addSeparator()
        self.act_save = act(tr("Salva portafoglio"), self.on_save, "", "Ctrl+S")
        self.act_load = act(tr("Carica portafoglio"), self.on_load, "", "Ctrl+O")
        self.act_export = act(tr("Esporta in CSV e XLSX"), self.on_export,
                              tr("Crea una cartella con il file Excel (tabelle e grafici) e i "
                                 "CSV"),
                              "Ctrl+E")
        self.act_pdf = act(tr("Produci report PDF"), self.on_report_pdf,
                           tr("Crea un report PDF con le informazioni principali, tabelle e "
                              "grafici"),
                           "Ctrl+P")
        tb.addSeparator()
        # Dalla 1.7.0: notizie dal mondo degli ETF da fonti verificate.
        self.act_notizie = act(tr("Notizie ETF"), self.on_notizie,
                               tr("Notizie dal mondo degli ETF da fonti verificate: stampa "
                                  "specializzata, riviste per professionisti, ricerca sui "
                                  "flussi, ESMA"), "Ctrl+Shift+N")
        self.act_fonti = act(tr("Fonti verificate"), self.on_matrix,
                             tr("Matrice di verifica dei provider"))
        self.act_impostazioni = act(tr("Impostazioni"), self.on_settings,
                                    tr("Rete, freschezza dei dati, cartelle"), "Ctrl+,")
        tb.addSeparator()
        self.act_guida = act(tr("Guida"), self.on_guida, tr("Guida all'uso del programma"), "F1")
        self._costruisci_menu()
        # Le tre azioni principali hanno il pulsante pieno (vedi tema.py).
        for a in (self.act_add, self.act_refresh, self.act_analyse):
            for barra in self.barre_azioni:
                w = barra.widgetForAction(a)
                if w is not None:
                    w.setObjectName("azione_principale")

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 8, 10, 8)

        # Dalla 1.3.2 il riquadro Portafoglio si apre alto RIGHE_INIZIALI righe e
        # la barra sotto la tabella (ben visibile) si trascina per ingrandirlo;
        # l'altezza scelta resta per le aperture successive.
        splitter = DivisorePortafoglio()
        self.divisore = splitter
        root.addWidget(splitter, 1)

        # ------------------------------------------------ portafoglio
        pf_box = QGroupBox(tr("PORTAFOGLIO"))
        self.pf_box = pf_box
        pfv = QVBoxLayout(pf_box)
        # Dalla 1.5.0: ricerca nella tabella, importo e quote modificabili
        # direttamente nella cella, colonna dei costi (TER).
        barra_pf = QHBoxLayout()
        self.pf_search = QLineEdit()
        self.pf_search.setPlaceholderText(tr("Cerca nel portafoglio: ISIN, nome, ticker, "
                                             "emittente, tipo, stato..."))
        self.pf_search.setClearButtonEnabled(True)
        barra_pf.addWidget(self.pf_search, 1)
        # Dalla 1.6.0: filtri per emittente, replica, disponibilita' e qualita'.
        self.pf_filtri: dict[str, QComboBox] = {}
        for chiave, etichetta, indice in (("emittente", tr("Emittente"), 3),
                                          ("replica", tr("Replica"), 15),
                                          ("disponibilita", tr("Composizione"), 16),
                                          ("qualita", tr("Qualità"), 17)):
            combo = QComboBox()
            combo.setToolTip(tr("Mostra solo gli ETF con questo valore di «{colonna}»",
                                colonna=etichetta))
            combo.setAccessibleName(tr("Filtro {colonna}", colonna=etichetta))
            combo.addItem(tr("{colonna}: tutti", colonna=etichetta), None)
            combo.currentIndexChanged.connect(
                lambda _i, c=chiave, k=indice: self._applica_filtro_pf(c, k))
            self.pf_filtri[chiave] = combo
            barra_pf.addWidget(combo)
        self.pf_totale = QLabel("")
        self.pf_totale.setStyleSheet("color:#334155;")
        barra_pf.addWidget(self.pf_totale)
        pfv.addLayout(barra_pf)
        cur_pf = lambda: self.service.portfolio.currency  # noqa: E731
        self.pf_model = ObjectTableModel([
            Column("ISIN", lambda r: r[0]),
            Column(tr("Nome ETF"), lambda r: r[1]),
            # Dalla 1.4.0: azionario / obbligazionario (dichiarato dall'emittente)
            Column(tr("Tipo"), lambda r: tr_testo(r[10]) if len(r) > 10 else ""),
            Column(tr("Importo"), lambda r: r[2], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: _money(v, cur_pf()),
                   editor=self._modifica_importo,
                   edit_value=lambda r: numero(r[2], 2),
                   tooltip=lambda r: tr_testo(r[13]) if len(r) > 13 and r[13] else
                   tr("Importo in euro: doppio clic (o F2) per modificarlo")),
            Column(tr("Quote"), lambda r: r[11] if len(r) > 11 else None,
                   Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else _quote_testo(v),
                   sort_getter=lambda r: (r[11] if len(r) > 11 and r[11] is not None else -1),
                   editor=self._modifica_quote,
                   edit_value=lambda r: "" if len(r) < 12 or r[11] is None
                   else _quote_testo(r[11]),
                   tooltip=lambda r: tr("Numero di quote: l'importo si calcola da quote x NAV "
                                        "ufficiale. Doppio clic per modificare; vuoto = torna "
                                        "all'importo in euro.")
                   if len(r) > 11 and r[11] is not None
                   else tr("Facoltativo: doppio clic per indicare il numero di quote e calcolare "
                           "l'importo dal NAV ufficiale dell'emittente")),
            Column("TER", lambda r: r[12] if len(r) > 12 else None, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else percentuale(v, 2),
                   sort_getter=lambda r: (r[12] if len(r) > 12 and r[12] is not None else -1),
                   tooltip=lambda r: tr("Costo annuo dichiarato dall'emittente (TER/OCF)")
                   if len(r) > 12 and r[12] is not None
                   else tr("TER non pubblicato dall'emittente in forma leggibile")),
            Column(tr("Provider"), lambda r: r[3]),
            Column(tr("Holdings al"), lambda r: r[4],
                   fmt=lambda v: data(v, tr("n.d.")),
                   sort_getter=lambda r: r[4].toordinal() if r[4] else 0),
            Column(tr("Età dati"), lambda r: r[5], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: tr("{giorni} gg", giorni=v) if v is not None else tr("n.d."),
                   sort_getter=lambda r: r[5] if r[5] is not None else -1),
            Column(tr("Freschezza"), lambda r: tr_testo(r[6])),
            Column(tr("Holdings"), lambda r: r[7], Qt.AlignmentFlag.AlignRight),
            Column(tr("Stato"), lambda r: tr_testo(r[8])),
            # Dalla 1.6.0 (in coda, per non spostare le colonne note)
            Column("Ticker", lambda r: r[14] if len(r) > 14 else ""),
            Column(tr("Replica"), lambda r: tr_testo(r[15]) if len(r) > 15 else "",
                   tooltip=lambda r: tr_testo(r[18]) if len(r) > 18 and r[18] else
                   tr("Metodo di replica dichiarato dall'emittente")),
            Column(tr("Composizione"), lambda r: tr_testo(r[16]) if len(r) > 16 else ""),
            Column(tr("Qualità dati"), lambda r: tr_testo(r[17]) if len(r) > 17 else ""),
        ])
        self.pf_model.set_row_color(lambda r: r[9])
        self.pf_proxy = SortFilterProxy()
        self.pf_proxy.setSourceModel(self.pf_model)
        self.pf_search.textChanged.connect(self.pf_proxy.set_search)
        self.pf_search.textChanged.connect(lambda _t: self._aggiorna_totale_pf())
        self.pf_view = QTableView()
        self.pf_view.addAction(self.act_del)        # Canc solo qui (vedi act_del)
        self.pf_view.setModel(self.pf_proxy)
        self._setup_table(self.pf_view, stretch_col=1)
        # Ordinabile con un clic sull'intestazione, ma all'apertura resta
        # l'ordine di inserimento degli ETF.
        self.pf_proxy.sort(-1)
        self.pf_view.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        # Selezione multipla (Ctrl/Maiusc + clic) per rimuovere piu' ETF insieme.
        self.pf_view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        # Importo e quote si modificano nella cella (clic su una cella gia'
        # selezionata, F2, o iniziando a scrivere); il doppio clic sulle altre
        # colonne apre il dettaglio dell'ETF.
        self.pf_view.setEditTriggers(QAbstractItemView.EditTrigger.SelectedClicked
                                     | QAbstractItemView.EditTrigger.EditKeyPressed
                                     | QAbstractItemView.EditTrigger.AnyKeyPressed)
        # Dalla 1.4.0: doppio clic su un ETF = descrizione e composizione.
        self.pf_view.doubleClicked.connect(self._dettaglio_da_portafoglio)
        self.pf_view.setToolTip(tr("Clic sul pulsantino «?», sul nome o doppio clic su un ETF "
                                   "(oppure Invio) per vederne il dettaglio; doppio clic su "
                                   "Importo o Quote per modificarli; pulsante «Modifica» per "
                                   "cambiare anche l'ISIN"))
        # Dalla 1.6.0: il nome e' un collegamento (clic = dettaglio), Invio apre
        # il dettaglio della riga corrente, menu con il tasto destro.
        from app.gui.collegamenti import CollegamentoNome
        self._collegamento_nome = CollegamentoNome(self.pf_view, colonna=1,
                                                   on_apri=self._dettaglio_da_link)
        self.pf_view.installEventFilter(self)
        self.pf_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.pf_view.customContextMenuRequested.connect(self._menu_portafoglio)
        pfv.addWidget(self.pf_view)
        pf_box.setMinimumHeight(DivisorePortafoglio.MINIMO_TABELLA)
        splitter.addWidget(pf_box)

        # ------------------------------------------------------ schede
        self.tabs = QTabWidget()
        self.tabs.setMinimumHeight(DivisorePortafoglio.MINIMO_SCHEDE)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.misura_iniziale = self._altezza_iniziale_portafoglio
        self._misure_applicate = False

        self._build_dashboard_tab()
        self._build_companies_tab()
        self._build_countries_tab()
        self._build_sectors_tab()
        self._build_bonds_tab()
        # dalla 1.6.0
        self._build_analisi_tab()
        # dalla 1.5.0
        self._build_costi_tab()
        self._build_obiettivi_tab()
        self._build_variazioni_tab()
        self._build_sources_tab()
        self._build_quality_tab()
        self.published_text = PaginaSicura()
        self.published_text.setOpenExternalLinks(True)
        published_page = QWidget()
        published_layout = QVBoxLayout(published_page)
        controls = QHBoxLayout()
        self.auto_published = QCheckBox(tr("Aggiornamento automatico ogni 24 ore (programma "
                                           "aperto)"))
        self.auto_published.setChecked(qsettings().value(
            'auto_published', True, type=bool))
        self.auto_published.toggled.connect(lambda enabled: qsettings().setValue(
            'auto_published', enabled))
        self.refresh_published_button = QPushButton(tr("Aggiorna indici ora"))
        self.refresh_published_button.clicked.connect(lambda: self._start_published_update(force=True))
        controls.addWidget(self.auto_published)
        controls.addStretch()
        controls.addWidget(self.refresh_published_button)
        # Dalla 1.11.0 nessuna tabella si ricontrolla da sola: erano quelle
        # Xtrackers (DWS/MSCI), da percorsi che il robots.txt di DWS esclude. I due
        # comandi restano (impostazione salvata) ma si mostrano solo se un
        # emittente lo consentirà di nuovo.
        from app.providers.registry import build_providers
        automatiche = any(getattr(p, "ripartizioni_automatiche", False) is True
                          for p in build_providers(None, None))
        self.auto_published.setVisible(automatiche)
        self.refresh_published_button.setVisible(automatiche)
        published_layout.addLayout(controls)
        published_layout.addWidget(self.published_text)
        self.tabs.addTab(published_page, tr("Dati ufficiali"))
        self._rendi_schede_scorrevoli()
        self._prepara_espansione_schede()

        # -------------------------------------------------- stato/progress
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(280)
        self.progress.setVisible(False)
        self.status = BarraStato()
        self.setStatusBar(self.status)
        self.status.addPermanentWidget(self.progress)
        # Dalla 1.7.0 un aggiornamento lungo si puo' fermare (prima solo
        # togliendo gli ETF): il programma finisce l'ETF in corso e si ferma.
        self.btn_interrompi = QPushButton(tr("Interrompi"))
        self.btn_interrompi.setToolTip(tr("Ferma l'aggiornamento dopo l'ETF in corso (Esc). "
                                          "I dati già scaricati restano."))
        self.btn_interrompi.setVisible(False)
        self.btn_interrompi.clicked.connect(self.on_interrompi)
        self.status.addPermanentWidget(self.btn_interrompi)
        self.act_interrompi = QAction(tr("Interrompi l'aggiornamento"), self)
        self.act_interrompi.setShortcut(QKeySequence("Esc"))
        self.act_interrompi.setEnabled(False)       # attivo solo durante l'aggiornamento
        self.act_interrompi.triggered.connect(self.on_interrompi)
        self.addAction(self.act_interrompi)
        self._aggiornamento_in_corso = False
        self._interruzione_chiesta = False
        # Versione e data di build sempre visibili (requisito sui deliverable):
        # la data non e' scritta a mano, viene dal file dell'eseguibile.
        self.build_label = QLabel(build_label())
        self.build_label.setStyleSheet("color:#334155;")
        self.build_label.setToolTip(
            tr("Versione del programma e data di build, lette dal file eseguibile."))
        self.status.addPermanentWidget(self.build_label)
        self.status.showMessage(tr("Pronto. Aggiungi gli ETF e premi Aggiorna dati. "
                                   "Guida: tasto F1."))

    # ------------------------------------------------ menu (dalla 1.7.0)
    def _costruisci_menu(self) -> None:
        """Barra dei menu con le STESSE azioni dei pulsanti.

        Serve a chi usa la tastiera (Alt apre i menu) e a chi cerca una funzione
        per nome: prima l'unico accesso erano i pulsanti, non raggiungibili con
        il tasto Tab.
        """
        mb = self.menuBar()
        self.act_cerca = QAction(tr("Cerca nel portafoglio"), self)
        self.act_cerca.setShortcut(QKeySequence("Ctrl+F"))
        self.act_cerca.triggered.connect(self._vai_alla_ricerca_pf)
        self.addAction(self.act_cerca)
        self.act_esci = QAction(tr("Esci"), self)
        self.act_esci.setShortcut(QKeySequence("Ctrl+Q"))
        self.act_esci.triggered.connect(self.close)
        self.act_info = QAction(tr("Informazioni sul programma"), self)
        self.act_info.triggered.connect(self.on_informazioni)
        # Dalla 1.14.0: avviso di versione nuova e segnalazioni (app/gui/aiuto_online.py)
        self.act_aggiornamenti = QAction(tr("Controlla aggiornamenti…"), self)
        self.act_aggiornamenti.triggered.connect(self.on_controlla_aggiornamenti)
        self.act_segnala = QAction(tr("Segnala un problema…"), self)
        self.act_segnala.triggered.connect(self.on_segnala_problema)
        voci = (
            (tr("&File"), (self.act_load, self.act_save, None, self.act_broker, self.act_manual,
                           None, self.act_export, self.act_pdf, None, self.act_esci)),
            (tr("&Portafoglio"), (self.act_add, self.act_modifica, self.act_del,
                                  self.act_annulla, self.act_del_all, None, self.act_dettaglio,
                                  self.act_cerca)),
            (tr("&Dati"), (self.act_refresh, self.act_force, self.act_offline, None,
                           self.act_analyse)),
            (tr("&Strumenti"), (self.act_simula, self.act_confronta, self.act_catalogo,
                                self.act_notizie, None, self.act_fonti, self.act_impostazioni)),
            (tr("&Aiuto"), (self.act_guida, None, self.act_aggiornamenti, self.act_segnala,
                            None, self.act_info)),
        )
        for titolo, azioni in voci:
            menu = mb.addMenu(titolo)
            menu.setToolTipsVisible(True)
            for a in azioni:
                if a is None:
                    menu.addSeparator()
                else:
                    menu.addAction(a)

    def _vai_alla_ricerca_pf(self) -> None:
        if getattr(self, "_schede_espanse", False):
            self.alterna_schede_espanse()
        self.pf_search.setFocus()
        self.pf_search.selectAll()

    def on_informazioni(self) -> None:
        # 1.12.0: la finestra dice anche con quali licenze si distribuisce il
        # programma e ha il pulsante «Licenze» (app/gui/licenze_dialog.py).
        # Dalla 1.13.0 il testo lo prepara testo_informazioni(), in cima a questo file.
        from app.gui.licenze_dialog import mostra_informazioni
        mostra_informazioni(self, *testo_informazioni())

    # ------------------------------- versione nuova e segnalazioni (dalla 1.14.0)
    def _aggiornamenti(self):
        """Il controllo della versione nuova (app/gui/aiuto_online.py), uno per finestra."""
        if getattr(self, "_controllo_aggiornamenti", None) is None:
            from app.gui.aiuto_online import ControlloAggiornamenti
            self._controllo_aggiornamenti = ControlloAggiornamenti(
                self, self.pool, offline=lambda: bool(self._offline_mode))
        return self._controllo_aggiornamenti

    def avvia_controllo_aggiornamenti(self) -> None:
        """Dopo l'apertura della finestra (run_gui): il controllo automatico della versione
        nuova parte poco dopo, in sottofondo, una volta al giorno al massimo. Non nelle
        prove automatiche, che costruiscono la finestra senza passare da run_gui."""
        from app.gui.aiuto_online import RITARDO_ALL_AVVIO
        QTimer.singleShot(RITARDO_ALL_AVVIO, self._controlla_aggiornamenti_all_avvio)

    def _controlla_aggiornamenti_all_avvio(self) -> None:
        if self._closing or self._chiuso:
            return
        try:
            self._aggiornamenti().all_avvio()
        except Exception as exc:                     # noqa: BLE001
            log.info("Controllo della versione nuova non avviato: %s", exc)

    def on_controlla_aggiornamenti(self) -> None:
        """Aiuto > «Controlla aggiornamenti…»: subito, con la risposta sempre visibile."""
        self._aggiornamenti().dal_menu()

    def on_segnala_problema(self) -> None:
        """Aiuto > «Segnala un problema…»: la pagina della segnalazione nel browser."""
        from app.gui.aiuto_online import segnala_problema
        segnala_problema()

    def _segnala_da_dashboard(self, url) -> None:
        """Clic su «Segnala un problema» accanto a un avviso della Dashboard."""
        from app.gui.aiuto_online import numero_da_collegamento, segnala_guasto
        numero = numero_da_collegamento(url)
        avvisi = getattr(self, "_avvisi_dashboard", [])
        if numero is None or not 0 <= numero < len(avvisi):
            return
        quando = self._ultima_analisi.date() if self._ultima_analisi is not None else None
        segnala_guasto(avvisi[numero], quando)

    # ------------------------------------------- schede: scorrimento ed espansione
    #: altezza minima delle tabelle dentro le schede che scorrono: prima una
    #: tabella sotto un grafico poteva essere schiacciata a zero (scheda Settori)
    ALTEZZA_MINIMA_TABELLE = 220

    def _rendi_schede_scorrevoli(self) -> None:
        """Dalla 1.6.0: ogni scheda scorre con la rotella del mouse.

        Prima, con il riquadro delle schede basso, i contenuti si stringevano e
        venivano tagliati (nella scheda Settori 6 barre su 11 e nessuna tabella).
        Ora ogni scheda sta in un'area che scorre: grafici alla loro altezza
        piena, tabelle mai schiacciate sotto ALTEZZA_MINIMA_TABELLE, divisori
        interni che non chiudono del tutto un riquadro. La Dashboard aveva già
        la sua area che scorre.
        """
        self._contenitore_scheda: dict = {}
        for i in range(self.tabs.count()):
            pagina = self.tabs.widget(i)
            for grafico in pagina.findChildren(HBarChart):
                grafico.usa_altezza_naturale()
            gia_scorre = pagina.findChildren(
                QScrollArea, "", Qt.FindChildOption.FindDirectChildrenOnly)
            if gia_scorre:
                continue
            for tabella in pagina.findChildren(QTableView):
                minima = min(self.ALTEZZA_MINIMA_TABELLE, tabella.maximumHeight())
                if tabella.minimumHeight() < minima:
                    tabella.setMinimumHeight(minima)
            for divisore in pagina.findChildren(QSplitter):
                divisore.setChildrenCollapsible(False)
            titolo, suggerimento = self.tabs.tabText(i), self.tabs.tabToolTip(i)
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QFrame.Shape.NoFrame)
            area.setObjectName(f"scorrimento_{i}")
            self.tabs.removeTab(i)
            area.setWidget(pagina)
            self.tabs.insertTab(i, area, titolo)
            if suggerimento:
                self.tabs.setTabToolTip(i, suggerimento)
            self._contenitore_scheda[pagina] = area
        self.tabs.setCurrentIndex(0)

    def _vai_alla_scheda(self, pagina) -> None:
        """Apre la scheda che contiene `pagina` (anche dentro l'area che scorre)."""
        self.tabs.setCurrentWidget(getattr(self, "_contenitore_scheda", {}).get(pagina, pagina))

    def _prepara_espansione_schede(self) -> None:
        """Pulsante "Espandi schede": le schede prendono tutta l'altezza della finestra."""
        from PySide6.QtGui import QKeySequence, QShortcut
        from PySide6.QtWidgets import QToolButton
        self._schede_espanse = False
        self.btn_espandi = QToolButton()
        self.btn_espandi.setAutoRaise(True)
        self.btn_espandi.clicked.connect(self.alterna_schede_espanse)
        self.tabs.setCornerWidget(self.btn_espandi, Qt.Corner.TopRightCorner)
        self.tabs.tabBarDoubleClicked.connect(lambda _i: self.alterna_schede_espanse())
        self._scorciatoia_espandi = QShortcut(QKeySequence("Ctrl+Shift+E"), self)
        self._scorciatoia_espandi.activated.connect(self.alterna_schede_espanse)
        self._aggiorna_pulsante_espandi()

    def _aggiorna_pulsante_espandi(self) -> None:
        if self._schede_espanse:
            self.btn_espandi.setText(tr("Riduci schede"))
            self.btn_espandi.setToolTip(tr("Rimostra la tabella Portafoglio sopra le schede "
                                           "(Ctrl+Maiusc+E, o doppio clic su una linguetta)."))
        else:
            self.btn_espandi.setText(tr("Espandi schede"))
            self.btn_espandi.setToolTip(tr("Le schede usano tutta l'altezza della finestra: la "
                                           "tabella Portafoglio si nasconde finché non premi "
                                           "di nuovo (Ctrl+Maiusc+E, o doppio clic su una "
                                           "linguetta)."))

    def alterna_schede_espanse(self) -> None:
        """Nasconde o rimostra il riquadro Portafoglio; l'altezza scelta resta."""
        if not self._schede_espanse:
            self._altezza_prima_di_espandere = self.divisore.sizes()[0]
            self._schede_espanse = True
            self.pf_box.setVisible(False)
            self.status.showMessage(tr("Schede espanse: la tabella Portafoglio è nascosta. "
                                       "Premi «Riduci schede» per rivederla."))
        else:
            self._schede_espanse = False
            self.pf_box.setVisible(True)
            altezza = getattr(self, "_altezza_prima_di_espandere", 0)
            if altezza:
                QTimer.singleShot(0, lambda: self.divisore.imposta_altezza(altezza))
            self.status.showMessage(tr("Tabella Portafoglio di nuovo visibile."))
        self._aggiorna_pulsante_espandi()

    @staticmethod
    def _setup_table(view: QTableView, stretch_col: int | None = None) -> None:
        # Ordinabile con un clic sull'intestazione solo dove c'e' il modello di
        # ordinamento (scheda Aziende). Prima tutte le tabelle mostravano la
        # freccia di ordinamento anche dove il clic non faceva nulla.
        from PySide6.QtCore import QSortFilterProxyModel
        ordinabile = isinstance(view.model(), QSortFilterProxyModel)
        view.setSortingEnabled(ordinabile)
        if ordinabile:
            # Qt parte in ordine decrescente: la tabella Aziende si apriva
            # dalle posizioni piu' piccole (#4527) invece che dalle prime.
            view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        view.setAlternatingRowColors(True)
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        view.verticalHeader().setVisible(False)
        view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        view.horizontalHeader().setStretchLastSection(False)
        if stretch_col is not None:
            view.horizontalHeader().setSectionResizeMode(
                stretch_col, QHeaderView.ResizeMode.Stretch)
        view.resizeColumnsToContents()

    # ------------------------------------------------------------ schede
    def _build_dashboard_tab(self) -> None:
        """Centro di controllo: tutto ciò che serve capire aprendo il programma.

        Dall'alto in basso: (1) un semaforo generale, (2) i numeri chiave,
        (3) lo stato dei dati ETF per ETF accanto agli avvisi ordinati per
        gravità, (4) i grafici, costruiti solo sui dati analizzati.
        """
        outer = QWidget()
        outer_l = QVBoxLayout(outer)
        outer_l.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer_l.addWidget(scroll)
        w = QWidget()
        scroll.setWidget(w)
        v = QVBoxLayout(w)

        # (1) semaforo generale + opzioni
        top = QHBoxLayout()
        self.dash_banner = QLabel(tr("Aggiungi gli ETF del portafoglio e premi "
                                     "<b>Aggiorna dati</b>."))
        self.dash_banner.setWordWrap(True)
        self.dash_banner.setTextFormat(Qt.TextFormat.RichText)
        self.dash_banner.setStyleSheet("padding:8px 12px; border-radius:6px;"
                                       "background:#f1f5f9; color:#0f172a; font-size:13px;")
        top.addWidget(self.dash_banner, 1)
        opts = QVBoxLayout()
        settings = qsettings()
        self.chk_auto_check = QCheckBox(tr("All'avvio controlla le fonti se l'ultimo controllo "
                                           "è di un altro giorno o ha più di 6 ore"))
        self.chk_auto_check.setChecked(settings.value("auto_check_on_start", True, type=bool))
        self.chk_auto_check.toggled.connect(
            lambda on: qsettings().setValue("auto_check_on_start", on))
        self.chk_charts = QCheckBox(tr("Mostra i grafici"))
        self.chk_charts.setChecked(settings.value("dashboard_charts", True, type=bool))
        opts.addWidget(self.chk_auto_check)
        opts.addWidget(self.chk_charts)
        top.addLayout(opts)
        v.addLayout(top)

        # (2) numeri chiave
        grid = QGridLayout()
        self.cards: dict[str, StatCard] = {}
        titles = [
            ("value", tr("Valore portafoglio")), ("excluded", tr("Valore escluso")),
            ("etfs", tr("Numero ETF")), ("stato_dati", tr("ETF con dati in ordine")),
            ("controllo", tr("Ultimo controllo fonti")), ("avvisi", tr("Avvisi")),
            ("oldest", tr("Holdings più vecchie")),
            ("companies", tr("Numero società")), ("securities", tr("Titoli distinti")),
            ("cov_comp", tr("Copertura aziende")), ("cov_country", tr("Copertura paesi")),
            ("cov_sector", tr("Copertura settori")), ("first_country", tr("Primo paese")),
            ("newest", tr("Holdings più recenti")),
            ("parte_az", tr("Parte azionaria")), ("parte_obb", tr("Parte obbligazionaria")),
            # dalla 1.5.0
            ("costo", tr("Costo annuo (TER)")), ("obiettivi", tr("Obiettivi")),
        ]
        for i, (k, t) in enumerate(titles):
            c = StatCard(t)
            self.cards[k] = c
            grid.addWidget(c, i // 9, i % 9)
        self.cards["costo"].set_clickable(tr("Clicca per aprire la scheda Costi e fattori"))
        self.cards["costo"].clicked.connect(lambda: self._vai_alla_scheda(self.costi_page))
        self.cards["obiettivi"].set_clickable(tr("Clicca per aprire la scheda Obiettivi"))
        self.cards["obiettivi"].clicked.connect(
            lambda: self._vai_alla_scheda(self.obiettivi_page))
        self.cards["parte_obb"].set_clickable(tr("Clicca per aprire la scheda Obbligazioni"))
        self.cards["parte_obb"].clicked.connect(
            lambda: self._vai_alla_scheda(self.bond_page))
        v.addLayout(grid)
        self.cards["avvisi"].set_clickable(tr("Clicca per vedere l'elenco degli avvisi e cosa "
                                              "fare"))
        self.cards["avvisi"].clicked.connect(self.on_avvisi)

        # (3) stato dei dati per ETF + avvisi
        mid = QSplitter(Qt.Orientation.Horizontal)
        box_stato = QGroupBox(tr("Stato dei dati, ETF per ETF"))
        bl = QVBoxLayout(box_stato)
        cur = lambda: self.service.portfolio.currency  # noqa: E731
        self.ctl_model = ObjectTableModel([
            Column(tr("Stato"), lambda s: tr_testo(s.etichetta)),
            Column("ISIN", lambda s: s.isin),
            Column("ETF", lambda s: s.nome),
            Column(tr("Emittente"), lambda s: s.emittente),
            Column(tr("Importo"), lambda s: s.importo, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: _money(v, cur())),
            Column(tr("Dati al"), lambda s: s.data_dati,
                   fmt=lambda v: data(v, tr("n.d.")),
                   sort_getter=lambda s: s.data_dati.toordinal() if s.data_dati else 0),
            Column(tr("Età"), lambda s: s.eta_giorni, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: tr("{giorni} gg", giorni=v) if v is not None else tr("n.d."),
                   sort_getter=lambda s: s.eta_giorni if s.eta_giorni is not None else -1),
            Column(tr("Pubblicazione"), lambda s: tr("mensile") if s.cadenza == "monthly"
                   else tr("giornaliera")),
            Column(tr("Ultimo controllo"), lambda s: s.ultimo_controllo,
                   fmt=lambda v: data_ora_breve(v, tr("mai")),
                   sort_getter=lambda s: s.ultimo_controllo.timestamp() if s.ultimo_controllo else 0),
            Column(tr("Look-through"), lambda s: tr("escluso") if s.escluso else tr("sì")),
            Column(tr("Dettaglio"), lambda s: tr_testo(s.dettaglio) + (
                " " + tr("Escluso dalle aggregazioni: {motivo}.",
                         motivo=tr_testo(s.motivo_esclusione)) if s.escluso else "")),
        ])
        self.ctl_model.set_row_color(lambda s: _LIV_BG.get(s.livello.value))
        self.ctl_view = QTableView()
        self.ctl_view.setModel(self.ctl_model)
        self._setup_table(self.ctl_view, stretch_col=10)
        self.ctl_view.setMinimumHeight(170)
        self.ctl_view.doubleClicked.connect(
            lambda i: self.on_dettaglio_etf(getattr(self.ctl_model.object_at(i.row()), "isin", None)))
        bl.addWidget(self.ctl_view)
        mid.addWidget(box_stato)

        box_avvisi = QGroupBox(tr("Avvisi, dal più grave"))
        al = QVBoxLayout(box_avvisi)
        self.dash_alerts = PaginaSicura()
        self.dash_alerts.setOpenExternalLinks(False)
        # dalla 1.14.0: «Segnala un problema» accanto ai guasti di una fonte automatica
        self.dash_alerts.setOpenLinks(False)
        self.dash_alerts.anchorClicked.connect(self._segnala_da_dashboard)
        self._avvisi_dashboard = []
        al.addWidget(self.dash_alerts)
        mid.addWidget(box_avvisi)
        mid.setStretchFactor(0, 3)
        mid.setStretchFactor(1, 2)
        mid.setMinimumHeight(230)
        v.addWidget(mid)

        # (4) grafici
        self.dash_charts_box = QWidget()
        cg = QGridLayout(self.dash_charts_box)
        cg.setContentsMargins(0, 0, 0, 0)
        self.dash_chart = HBarChart()            # prime societa'
        self.dash_ctry_chart = HBarChart()
        self.dash_sect_chart = HBarChart()
        self.dash_age_chart = HBarChart()
        for ch in (self.dash_chart, self.dash_ctry_chart, self.dash_sect_chart,
                   self.dash_age_chart):
            ch.setMinimumHeight(300)
        cg.addWidget(self.dash_chart, 0, 0)
        cg.addWidget(self.dash_ctry_chart, 0, 1)
        cg.addWidget(self.dash_sect_chart, 1, 0)
        cg.addWidget(self.dash_age_chart, 1, 1)
        v.addWidget(self.dash_charts_box)
        self.dash_charts_box.setVisible(self.chk_charts.isChecked())

        def _toggle_charts(on: bool) -> None:
            qsettings().setValue("dashboard_charts", on)
            self.dash_charts_box.setVisible(on)
        self.chk_charts.toggled.connect(_toggle_charts)

        self.dash_notes = PaginaSicura()
        self.dash_notes.setMaximumHeight(130)
        self.dash_notes.setOpenExternalLinks(True)
        v.addWidget(self.dash_notes)
        self.tabs.addTab(outer, tr("Dashboard"))

    def _build_companies_tab(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)

        bar = QHBoxLayout()
        self.cmp_search = QLineEdit()
        self.cmp_search.setPlaceholderText(tr("Cerca società, ticker, ISIN, paese, settore..."))
        self.cmp_search.setClearButtonEnabled(True)
        self.cmp_mode = QComboBox()
        self.cmp_mode.addItems([tr("Consolidato per società"),
                                tr("Per singolo titolo (share class)")])
        self.cmp_mode.currentIndexChanged.connect(self._fill_companies)
        bar.addWidget(QLabel(tr("Vista:")))
        bar.addWidget(self.cmp_mode)
        bar.addWidget(self.cmp_search, 1)
        v.addLayout(bar)

        cur = lambda: self.service.portfolio.currency  # noqa: E731
        self.cmp_model = ObjectTableModel([
            Column("#", lambda r: r[0], Qt.AlignmentFlag.AlignRight),
            Column(tr("Azienda"), lambda r: r[1]),
            Column("Ticker", lambda r: r[2]),
            Column("ISIN", lambda r: r[3]),
            Column(tr("Paese"), lambda r: tr_testo(r[4])),
            Column(tr("Settore"), lambda r: tr_testo(r[5])),
            Column(tr("Esposizione"), lambda r: r[6], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: _money(v, cur())),
            Column(tr("Peso %"), lambda r: r[7], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 4)),
            Column("ETF", lambda r: r[8], Qt.AlignmentFlag.AlignRight),
            Column(tr("ETF coinvolti"), lambda r: r[9]),
        ])
        self.cmp_proxy = SortFilterProxy()
        self.cmp_proxy.setSourceModel(self.cmp_model)
        self.cmp_search.textChanged.connect(self.cmp_proxy.set_search)
        self.cmp_view = QTableView()
        self.cmp_view.setModel(self.cmp_proxy)
        self._setup_table(self.cmp_view, stretch_col=1)
        self.cmp_view.doubleClicked.connect(self._open_company_detail)

        self.cmp_chart = HBarChart()
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.cmp_chart)
        split.addWidget(self.cmp_view)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 3)
        v.addWidget(split, 1)
        self.cmp_parte = QLabel("")
        self.cmp_parte.setWordWrap(True)
        v.addWidget(self.cmp_parte)
        v.addWidget(QLabel("<i>" + tr("Doppio clic su una riga per vedere il dettaglio "
                                      "(share class e contributo di ogni ETF).") + "</i>"))
        self.tabs.addTab(w, tr("Aziende"))

    def _build_countries_tab(self) -> None:
        w = QWidget()
        self.paesi_page = w
        pagina = QWidget()
        v = QVBoxLayout(pagina)
        cur = lambda: self.service.portfolio.currency  # noqa: E731
        self.ctry_chart = HBarChart()
        self.ctry_model = ObjectTableModel([
            Column(tr("Paese"), lambda r: tr_testo(r[0])),
            Column(tr("% del capitale"), lambda r: r[1], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 3)),
            # Seconda percentuale, calcolata sui soli titoli classificati: e'
            # quella confrontabile con la tabella pubblicata dall'emittente,
            # che normalizza escludendo cassa, derivati e non classificato.
            Column(tr("% sui soli titoli"), lambda r: r[3], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 3)),
            Column(tr("Esposizione"), lambda r: r[2], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: _money(v, cur())),
            # Le tre colonne del confronto con l'emittente. Sono allineate fra
            # loro (stessi ETF, stesso denominatore) e quindi confrontabili fra
            # loro, NON con le due percentuali qui sopra, che sono sull'intero
            # portafoglio. Vuote quando l'emittente non pubblica nulla.
            Column(tr("Emittente"), lambda r: r[4], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else percentuale(v, 3)),
            Column(tr("Programma (stessi ETF)"), lambda r: r[5], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else percentuale(v, 3)),
            Column(tr("Differenza"), lambda r: r[6], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else numero(v, 3, segno=True)),
            # Dalla 1.4.0: con ETF obbligazionari in portafoglio, la quota sulla
            # sola parte azionaria (uguale a "% del capitale" se non ce ne sono).
            Column(tr("% parte azionaria"), lambda r: r[7] if len(r) > 7 else None,
                   Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else percentuale(v, 3)),
        ])
        self.ctry_view = QTableView()
        self.ctry_view.setModel(self.ctry_model)
        self._setup_table(self.ctry_view, stretch_col=0)
        # Dalla 1.6.0: doppio clic o Invio su un paese = ETF che lo formano.
        self.ctry_model.set_row_color(lambda r: _GREY if len(r) > 9 and r[9] == "speciale"
                                      else None)
        self.ctry_view.doubleClicked.connect(
            lambda i: self._contributi_da_tabella("paesi", self.ctry_model, i))
        self.ctry_view.activated.connect(
            lambda i: self._contributi_da_tabella("paesi", self.ctry_model, i))
        self.ctry_view.setToolTip(tr("Doppio clic o Invio su un paese: quali ETF lo formano e "
                                     "con quanto"))
        sp = QSplitter(Qt.Orientation.Vertical)
        sp.addWidget(self.ctry_chart)
        sp.addWidget(self.ctry_view)
        sp.setStretchFactor(0, 3)
        sp.setStretchFactor(1, 2)
        v.addWidget(sp, 1)
        self.ctry_nota = QLabel("")
        self.ctry_nota.setWordWrap(True)
        v.addWidget(self.ctry_nota)
        # Dalla 1.5.0: sotto-schede "Aree e mercati" e "Mappa"
        self._build_aree_e_mappa(w, pagina)
        self.tabs.addTab(w, tr("Paesi"))

    def _build_sectors_tab(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        cur = lambda: self.service.portfolio.currency  # noqa: E731
        self.sect_chart = HBarChart()
        self.sect_model = ObjectTableModel([
            Column(tr("Settore"), lambda r: tr_testo(r[0])),
            Column(tr("% del capitale"), lambda r: r[1], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 3)),
            Column(tr("% sui soli titoli"), lambda r: r[3], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 3)),
            Column(tr("Esposizione"), lambda r: r[2], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: _money(v, cur())),
            # Le tre colonne del confronto con l'emittente. Sono allineate fra
            # loro (stessi ETF, stesso denominatore) e quindi confrontabili fra
            # loro, NON con le due percentuali qui sopra, che sono sull'intero
            # portafoglio. Vuote quando l'emittente non pubblica nulla.
            Column(tr("Emittente"), lambda r: r[4], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else percentuale(v, 3)),
            Column(tr("Programma (stessi ETF)"), lambda r: r[5], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else percentuale(v, 3)),
            Column(tr("Differenza"), lambda r: r[6], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else numero(v, 3, segno=True)),
            Column(tr("% parte azionaria"), lambda r: r[7] if len(r) > 7 else None,
                   Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else percentuale(v, 3)),
        ])
        self.sect_view = QTableView()
        self.sect_view.setModel(self.sect_model)
        self._setup_table(self.sect_view, stretch_col=0)
        self.sect_model.set_row_color(lambda r: _GREY if len(r) > 9 and r[9] == "speciale"
                                      else None)
        self.sect_view.doubleClicked.connect(
            lambda i: self._contributi_da_tabella("settori", self.sect_model, i))
        self.sect_view.activated.connect(
            lambda i: self._contributi_da_tabella("settori", self.sect_model, i))
        self.sect_view.setToolTip(tr("Doppio clic o Invio su un settore: quali ETF lo formano "
                                     "e con quanto"))
        sp = QSplitter(Qt.Orientation.Vertical)
        sp.addWidget(self.sect_chart)
        sp.addWidget(self.sect_view)
        sp.setStretchFactor(0, 3)
        sp.setStretchFactor(1, 2)
        v.addWidget(sp, 1)
        self.sect_nota = QLabel("")
        self.sect_nota.setWordWrap(True)
        v.addWidget(self.sect_nota)
        self.tabs.addTab(w, tr("Settori"))

    def _build_bonds_tab(self) -> None:
        """Dalla 1.4.0: la parte obbligazionaria, separata da quella azionaria."""
        w = QWidget()
        self.bond_page = w
        v = QVBoxLayout(w)
        self.bond_head = QLabel("")
        self.bond_head.setWordWrap(True)
        self.bond_head.setTextFormat(Qt.TextFormat.RichText)
        self.bond_head.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.bond_head)
        self.bond_tabs = QTabWidget()
        v.addWidget(self.bond_tabs, 1)
        cur = lambda: self.service.portfolio.currency  # noqa: E731
        self.bond_views: dict[str, tuple] = {}
        for chiave, titolo, colonna in (("paesi", tr("Paesi"), tr("Paese")),
                                        ("categorie", tr("Tipo di emittente"),
                                         tr("Tipo di emittente")),
                                        ("scadenze", tr("Scadenze"), tr("Vita residua")),
                                        ("rating", tr("Rating"), tr("Classe di rating")),
                                        ("valute", tr("Valute"), tr("Valuta"))):
            pagina = QWidget()
            pl = QVBoxLayout(pagina)
            grafico = HBarChart()
            modello = ObjectTableModel([
                Column(colonna, lambda r: tr_testo(r[0])),
                Column(tr("% delle obbligazioni"), lambda r: r[1], Qt.AlignmentFlag.AlignRight,
                       fmt=lambda x: percentuale(x, 3)),
                Column(tr("% del portafoglio"), lambda r: r[2], Qt.AlignmentFlag.AlignRight,
                       fmt=lambda x: percentuale(x, 3)),
                Column(tr("Esposizione"), lambda r: r[3], Qt.AlignmentFlag.AlignRight,
                       fmt=lambda x: _money(x, cur())),
            ])
            vista = QTableView()
            vista.setModel(modello)
            self._setup_table(vista, stretch_col=0)
            sp = QSplitter(Qt.Orientation.Vertical)
            sp.addWidget(grafico)
            sp.addWidget(vista)
            sp.setStretchFactor(0, 3)
            sp.setStretchFactor(1, 2)
            pl.addWidget(sp, 1)
            nota = QLabel("")
            nota.setWordWrap(True)
            pl.addWidget(nota)
            self.bond_tabs.addTab(pagina, titolo)
            self.bond_views[chiave] = (grafico, modello, vista, nota)

        # titoli, uniti per ISIN fra gli ETF
        pagina = QWidget()
        pl = QVBoxLayout(pagina)
        self.bond_search = QLineEdit()
        self.bond_search.setPlaceholderText(tr("Cerca titolo, ISIN, paese, emittente..."))
        self.bond_search.setClearButtonEnabled(True)
        pl.addWidget(self.bond_search)
        self.bond_sec_model = ObjectTableModel([
            Column("#", lambda r: r[0], Qt.AlignmentFlag.AlignRight),
            Column(tr("Titolo"), lambda r: r[1]),
            Column("ISIN", lambda r: r[2]),
            Column(tr("Paese"), lambda r: tr_testo(r[3])),
            Column(tr("Tipo di emittente"), lambda r: tr_testo(r[4])),
            Column(tr("Cedola %"), lambda r: r[5], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: "" if x is None else numero(x, 3)),
            Column(tr("Scadenza"), lambda r: r[6],
                   fmt=lambda d: data(d),
                   sort_getter=lambda r: r[6].toordinal() if r[6] else 0),
            Column(tr("Rating"), lambda r: tr_testo(r[7])),
            Column(tr("Valuta"), lambda r: r[8]),
            Column(tr("Esposizione"), lambda r: r[9], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: _money(x, cur())),
            Column(tr("Peso %"), lambda r: r[10], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: percentuale(x, 4)),
            Column("ETF", lambda r: r[11]),
        ])
        self.bond_sec_proxy = SortFilterProxy()
        self.bond_sec_proxy.setSourceModel(self.bond_sec_model)
        self.bond_search.textChanged.connect(self.bond_sec_proxy.set_search)
        self.bond_sec_view = QTableView()
        self.bond_sec_view.setModel(self.bond_sec_proxy)
        self._setup_table(self.bond_sec_view, stretch_col=1)
        pl.addWidget(self.bond_sec_view, 1)
        self.bond_tabs.addTab(pagina, tr("Titoli"))

        # riepilogo per ETF
        self.bond_etf_model = ObjectTableModel([
            Column("ETF", lambda e: e.nome),
            Column("ISIN", lambda e: e.isin),
            Column(tr("Importo"), lambda e: e.importo, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: _money(x, cur())),
            Column(tr("Scomposto"), lambda e: tr("sì") if e.incluso else tr("no")),
            Column(tr("Posizioni al"), lambda e: e.data_posizioni,
                   fmt=lambda d: data(d, tr("n.d."))),
            Column(tr("Titoli"), lambda e: e.n_titoli, Qt.AlignmentFlag.AlignRight),
            Column(tr("Duration (emittente)"), lambda e: e.duration, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: "" if x is None else numero(x, 2)),
            Column(tr("Rendimento % (emittente)"), lambda e: e.rendimento,
                   Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: "" if x is None else numero(x, 2)),
            Column(tr("Vita residua (calcolata)"), lambda e: e.vita_residua,
                   Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: "" if x is None else numero(x, 2)),
            Column(tr("Cedola media % (calcolata)"), lambda e: e.cedola_media,
                   Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: "" if x is None else numero(x, 2)),
            Column(tr("Fonte di duration e rendimento"),
                   lambda e: tr_testo(e.fonte_metriche or "")),
        ])
        self.bond_etf_view = QTableView()
        self.bond_etf_view.setModel(self.bond_etf_model)
        self._setup_table(self.bond_etf_view, stretch_col=0)
        self.bond_etf_view.doubleClicked.connect(self._dettaglio_da_obbligazioni)
        self.bond_tabs.addTab(self.bond_etf_view, tr("ETF obbligazionari"))
        self.bond_note = QLabel("")
        self.bond_note.setWordWrap(True)
        v.addWidget(self.bond_note)
        self.tabs.addTab(w, tr("Obbligazioni"))

    def _build_sources_tab(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        testa_fonti = QLabel(tr(
            "<b>FONTI DATI.</b> Per ogni ETF: metodo di acquisizione, URL della fonte, "
            "data effettiva delle holdings, data di download, copertura e stato. "
            "Seleziona una riga e premi <i>Copia URL della fonte</i>."))
        # 1.6.0: a capo, altrimenti la riga imponeva alla finestra ~2000 pixel di larghezza
        testa_fonti.setWordWrap(True)
        v.addWidget(testa_fonti)
        self.src_model = ObjectTableModel([
            Column("ETF", lambda r: r[0]),
            Column("ISIN", lambda r: r[1]),
            Column(tr("Provider"), lambda r: r[2]),
            Column(tr("Metodo acquisizione"), lambda r: tr_testo(r[3])),
            Column(tr("Data holdings"), lambda r: r[4],
                   fmt=lambda v: data(v, tr("n.d.")),
                   sort_getter=lambda r: r[4].toordinal() if r[4] else 0),
            Column(tr("Data download"), lambda r: r[5],
                   fmt=lambda v: data_ora(v, tr("n.d.")),
                   sort_getter=lambda r: r[5].timestamp() if r[5] else 0),
            Column(tr("Ultimo controllo online"), lambda r: r[11],
                   fmt=lambda v: data_ora(v, tr("mai")),
                   sort_getter=lambda r: r[11].timestamp() if r[11] else 0),
            Column(tr("N holdings"), lambda r: r[6], Qt.AlignmentFlag.AlignRight),
            Column(tr("Peso totale"), lambda r: r[7], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 2)),
            Column(tr("Copertura az."), lambda r: r[8], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 2)),
            Column(tr("Stato"), lambda r: r[9]),
            Column(tr("Fonte (URL)"), lambda r: r[10]),
            # dalla 1.6.0
            Column(tr("Tipo di composizione"), lambda r: r[12] if len(r) > 12 else ""),
            Column(tr("Qualità dati"), lambda r: r[13] if len(r) > 13 else ""),
        ])
        self.src_view = QTableView()
        self.src_view.setModel(self.src_model)
        self._setup_table(self.src_view, stretch_col=11)
        self.src_view.doubleClicked.connect(
            lambda i: self.on_dettaglio_etf((self.src_model.object_at(i.row()) or [None, None])[1]))
        v.addWidget(self.src_view, 1)
        h = QHBoxLayout()
        b1 = QPushButton(tr("Copia URL della fonte"))
        b1.clicked.connect(self._copy_source_url)
        b2 = QPushButton(tr("Apri cartella file scaricati"))
        b2.clicked.connect(self._open_raw_dir)
        h.addWidget(b1)
        h.addWidget(b2)
        h.addStretch(1)
        v.addLayout(h)
        self.tabs.addTab(w, tr("Fonti dati"))

    def _build_quality_tab(self) -> None:
        w = QWidget()
        v = QVBoxLayout(w)
        self.quality = PaginaSicura()
        self.quality.setOpenExternalLinks(True)
        v.addWidget(self.quality)
        self.tabs.addTab(w, tr("Qualità dati"))

    # ------------------------------------------ tabella Portafoglio (1.5.0)
    def _riga_pf(self, indice_vista):
        """Riga del modello dietro a un indice della vista (che passa dal filtro)."""
        if indice_vista is None or not indice_vista.isValid():
            return None
        if indice_vista.model() is self.pf_proxy:
            indice_vista = self.pf_proxy.mapToSource(indice_vista)
        return self.pf_model.object_at(indice_vista.row())

    def _indice_vista_pf(self, riga_modello: int, colonna: int = 0):
        return self.pf_proxy.mapFromSource(self.pf_model.index(riga_modello, colonna))

    def _aggiorna_totale_pf(self) -> None:
        pos = self.service.portfolio.positions
        if not pos:
            self.pf_totale.setText("")
            return
        cur = self.service.portfolio.currency
        testo = tr("{n} ETF, totale {importo}", n=len(pos),
                   importo=_money(sum(p.amount for p in pos), cur))
        visibili = self.pf_proxy.rowCount()
        if visibili != len(pos):
            testo = tr("{visibili} di {n} ETF mostrati; {totale}", visibili=visibili,
                       n=len(pos), totale=testo)
        self.pf_totale.setText(testo)

    def _dopo_modifica_importi(self, messaggio: str) -> None:
        if self._chiuso:
            return          # finestra gia' chiusa: l'importo e' stato salvato in closeEvent
        self._autosave()
        self._refresh_portfolio_table()
        self.status.showMessage(messaggio)
        if self.result is not None and not self._busy:
            self.on_analyse()

    def _modifica_importo(self, riga, testo: str) -> bool:
        from app.utils.parsing import parse_importo
        if self._busy:
            self.status.showMessage(tr("Attendi la fine dell'operazione in corso."))
            return False
        valore, errore = parse_importo(testo)
        if errore:
            errore = tr_testo(errore)
            self.status.showMessage(tr("Importo non modificato: {errore}.", errore=errore))
            QMessageBox.warning(self, tr("Importo non valido"),
                                f"{errore[:1].upper()}{errore[1:]}.")
            return False
        isin = riga[0]
        pos = next((p for p in self.service.portfolio.positions if p.isin.upper() == isin), None)
        if pos is None:
            return False
        if pos.quote is not None and not self._conferma(
                tr("Importo in euro"),
                tr("{isin} è inserito in quote ({quote}): scrivendo l'importo in euro le quote "
                   "vengono tolte e l'importo resta quello scritto. Continuare?",
                   isin=isin, quote=_quote_testo(pos.quote))):
            return False
        self.service.imposta_importo(isin, valore)
        QTimer.singleShot(0, lambda: self._dopo_modifica_importi(
            tr("{isin}: importo impostato a {importo}.", isin=isin,
               importo=_money(valore, self.service.portfolio.currency))))
        return True

    @staticmethod
    def _leggi_quote(testo: str) -> float | None:
        import re as _re
        t = (testo or "").strip().replace(" ", "").replace("\u00a0", "")
        t = t.replace(chr(0x202F), "")              # spazio stretto (francese)
        if not t:
            return None
        if separatore_decimale() == ".":
            t = t.replace(",", "")                   # inglese: 1,234.5
        elif "," in t:
            t = t.replace(".", "").replace(",", ".")
        elif _re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
            t = t.replace(".", "")
        try:
            v = float(t)
        except ValueError as exc:
            raise ValueError(tr("'{testo}' non è un numero di quote valido",
                                testo=testo)) from exc
        if not v > 0 or v != v or v == float("inf"):
            raise ValueError(tr("il numero di quote deve essere positivo"))
        return v

    def _modifica_quote(self, riga, testo: str) -> bool:
        if self._busy:
            self.status.showMessage(tr("Attendi la fine dell'operazione in corso."))
            return False
        try:
            quote = self._leggi_quote(testo)
        except ValueError as exc:
            QMessageBox.warning(self, tr("Quote non valide"),
                                str(exc)[:1].upper() + str(exc)[1:] + ".")
            return False
        isin = riga[0]
        self.service.imposta_quote(isin, quote)
        if quote is None:
            QTimer.singleShot(0, lambda: self._dopo_modifica_importi(
                tr("{isin}: tolte le quote, l'importo resta quello in euro.", isin=isin)))
            return True
        esiti = self.service.aggiorna_valutazioni(offline=True)
        esito = next((e for e in esiti if e.isin == isin), None)
        if esito is not None and esito.importo is not None:
            msg = f"{isin}: {tr_testo(esito.messaggio)}"
        else:
            msg = tr("{isin}: quote salvate. {messaggio} L'importo si calcola con "
                     "'Aggiorna dati'.", isin=isin,
                     messaggio=tr_testo(esito.messaggio) if esito else "").strip()
        QTimer.singleShot(0, lambda: self._dopo_modifica_importi(msg))
        return True

    # ---------------------------------------------------------- azioni
    def on_add(self) -> None:
        d = AddETFDialog(self)
        if d.exec() != AddETFDialog.DialogCode.Accepted:
            return
        for voce in d.positions:
            isin, amount, hint = voce[:3]
            quote = voce[3] if len(voce) > 3 else None
            self.service.add_position(isin, amount, hint, quote=quote)
        in_quote = sum(1 for voce in d.positions if len(voce) > 3 and voce[3])
        if in_quote:
            # se il NAV e' gia' noto (ETF gia' aggiornato), l'importo compare subito
            try:
                self.service.aggiorna_valutazioni(offline=True)
            except Exception as exc:                 # noqa: BLE001
                log.debug("Importi dalle quote non ricalcolati: %s", exc)
        self._autosave()
        self._refresh_portfolio_table()
        if in_quote:
            self.status.showMessage(
                trn(len(d.positions),
                    "{n} ETF aggiunto ({quote} in quote: l'importo si calcola dal NAV). "
                    "Premi Aggiorna dati.",
                    "{n} ETF aggiunti ({quote} in quote: l'importo si calcola dal NAV). "
                    "Premi Aggiorna dati.", quote=in_quote))
        else:
            self.status.showMessage(trn(len(d.positions), "{n} ETF aggiunto. Premi Aggiorna dati.",
                                        "{n} ETF aggiunti. Premi Aggiorna dati."))

    def on_modifica(self, isin: str | None = None) -> None:
        """Modifica l'ETF selezionato (dalla 1.6.2): ISIN, importo o quote, hint."""
        if self._busy:
            QMessageBox.information(self, tr("Modifica ETF"),
                                    tr("Attendi la fine dell'operazione in corso, poi riprova."))
            return
        if not isin or not isinstance(isin, str):
            row = self._riga_pf(self.pf_view.currentIndex())
            isin = row[0] if row else None
        if not isin:
            QMessageBox.information(self, tr("Modifica ETF"),
                                    tr("Seleziona nella tabella Portafoglio l'ETF da modificare, "
                                       "poi premi 'Modifica'."))
            return
        isin = isin.strip().upper()
        pos = next((p for p in self.service.portfolio.positions if p.isin.upper() == isin), None)
        if pos is None:
            return
        nome = next((self.pf_model.object_at(r)[1] for r in range(self.pf_model.rowCount())
                     if self.pf_model.object_at(r)[0] == isin), "") or isin
        d = ModificaETFDialog(isin, f"{nome} ({isin})" if nome != isin else isin,
                              pos.amount, pos.quote, pos.provider_hint, self)
        while True:
            if d.exec() != ModificaETFDialog.DialogCode.Accepted or d.esito is None:
                return
            nuovo, importo, quote, hint = d.esito
            if nuovo != isin and self.service.in_portafoglio(nuovo):
                QMessageBox.warning(self, tr("ISIN già presente"),
                                    tr("{isin} è già nel portafoglio: modifica quella riga "
                                       "oppure scrivi un altro ISIN.", isin=nuovo))
                continue
            break
        cambiato = (nuovo != isin or quote != pos.quote or (hint or None) != (pos.provider_hint or None)
                    or (quote is None and abs((importo or 0.0) - pos.amount) > 0.004))
        if not cambiato:
            self.status.showMessage(tr("{isin}: nessuna modifica.", isin=isin))
            return
        try:
            self.service.modifica_posizione(isin, nuovo_isin=nuovo, importo=importo,
                                            quote=quote, hint=hint)
        except (ValueError, KeyError) as exc:
            QMessageBox.warning(self, tr("Modifica ETF"), semplice(tr_testo(str(exc))))
            return
        if quote is not None:
            try:
                self.service.aggiorna_valutazioni(offline=True)
            except Exception as exc:                 # noqa: BLE001
                log.debug("Importi dalle quote non ricalcolati: %s", exc)
        if nuovo != isin:
            self._dopo_rimozione(tr("{isin} sostituito con {nuovo}. Premi Aggiorna dati per "
                                    "scaricarne la composizione", isin=isin, nuovo=nuovo))
        else:
            self._dopo_modifica_importi(tr("{isin}: modifica salvata.", isin=isin))

    def on_remove(self) -> None:
        """Rimuove l'ETF selezionato, o tutti quelli selezionati con Ctrl/Maiusc + clic.

        Dalla 1.6.0 funziona anche durante un aggiornamento o un'analisi: prima il
        pulsante non faceva nulla, e un ETF che non si riusciva a scaricare (per
        esempio un ETP su bitcoin) teneva il programma occupato a ogni avvio senza
        che lo si potesse togliere.
        """
        indici = list(self.pf_view.selectionModel().selectedRows())
        if not indici and self.pf_view.currentIndex().isValid():
            indici = [self.pf_view.currentIndex()]
        isin = []
        for i in indici:
            r = self._riga_pf(i)
            if r and r[0] not in isin:
                isin.append(r[0])
        if not isin:
            QMessageBox.information(self, tr("Nessuna selezione"),
                                    tr("Seleziona nella tabella Portafoglio l'ETF da rimuovere "
                                       "(con Ctrl o Maiusc + clic puoi selezionarne più di uno). "
                                       "Per svuotare tutto usa 'Rimuovi tutti'."))
            return
        if len(isin) > 1 and not self._conferma(
                tr("Rimuovi ETF"), tr("Togliere dal portafoglio i {n} ETF selezionati?",
                                      n=len(isin))):
            return
        testo = (tr("{isin} rimosso", isin=isin[0]) if len(isin) == 1
                 else tr("{n} ETF rimossi", n=len(isin)))
        if self._busy:
            self._rimuovi_durante_il_lavoro(isin, testo)
            return
        self._ricorda_rimozione(isin)
        for x in isin:
            self.service.remove_position(x)
        self._dopo_rimozione(tr("{testo} (Ctrl+Z per annullare)", testo=testo))

    def _ricorda_rimozione(self, isin: list[str]) -> None:
        """Dalla 1.7.0: le posizioni tolte restano in memoria per Ctrl+Z."""
        import copy
        voluti = {x.upper() for x in isin}
        self._ultima_rimozione = [(i, copy.deepcopy(p))
                                  for i, p in enumerate(self.service.portfolio.positions)
                                  if p.isin.upper() in voluti]
        self.act_annulla.setEnabled(bool(self._ultima_rimozione))

    def _dimentica_rimozione(self) -> None:
        """Il portafoglio è cambiato per intero (caricato, importato, svuotato,
        simulazione applicata): Ctrl+Z non deve rimettere un ETF di prima."""
        self._ultima_rimozione = []
        self.act_annulla.setEnabled(False)

    def on_annulla_rimozione(self) -> None:
        rimossi = getattr(self, "_ultima_rimozione", None) or []
        if not rimossi:
            self.status.showMessage(tr("Nessuna rimozione da annullare."))
            return
        if self._busy:
            self.status.showMessage(tr("Attendi la fine dell'operazione in corso, poi premi "
                                       "Ctrl+Z."))
            return
        self._ultima_rimozione = []
        self.act_annulla.setEnabled(False)
        rimessi = []
        for indice, pos in rimossi:
            if self.service.in_portafoglio(pos.isin):
                continue
            posizioni = self.service.portfolio.positions
            posizioni.insert(min(indice, len(posizioni)), pos)
            try:
                self.service.ripartizioni[pos.isin.upper()] = \
                    self.service.published_updater.cached(pos.isin.upper())
                self.service._carica_profilo(pos.isin.upper())
            except Exception:                        # noqa: BLE001
                pass
            rimessi.append(pos.isin)
        if not rimessi:
            return
        self.service.last_result = None
        self._autosave()
        self._refresh_portfolio_table()
        self.status.showMessage(tr("Rimozione annullata: {isin} di nuovo nel portafoglio. "
                                   "Ricarico i dati salvati...", isin=", ".join(rimessi)))
        # i dati salvati sul PC tornano senza scaricare nulla (come all'avvio)
        self.on_refresh(offline=True)
        self._offline_mode = False

    def _rimuovi_durante_il_lavoro(self, isin: list[str], testo: str) -> None:
        """Toglie gli ETF subito dall'elenco; il lavoro in corso da quel momento li
        ignora e i loro dati in memoria si ripuliscono quando finisce."""
        for x in isin:
            self.service.remove_position(x, solo_elenco=True)
            if x.upper() not in self._rimossi_in_attesa:
                self._rimossi_in_attesa.append(x.upper())
        if not self.service.portfolio.positions and hasattr(self.service, "request_cancel"):
            self.service.request_cancel()            # non resta nulla da aggiornare
        self._autosave()
        self._chiudi_dettagli_rimossi()
        self._refresh_portfolio_table()
        self.status.showMessage(
            tr("{testo}. L'operazione in corso non lo considera più: il risultato si "
               "aggiorna appena finisce.", testo=testo))

    def _applica_rimozioni_in_attesa(self) -> None:
        """A lavoro finito: ripulisce i dati in memoria degli ETF tolti nel frattempo."""
        if not self._rimossi_in_attesa:
            return
        for x in self._rimossi_in_attesa:
            if not self.service.in_portafoglio(x):
                self.service.remove_position(x)
        self._rimossi_in_attesa.clear()
        self._rimozioni_applicate = True

    def _aggiorna_dopo_rimozioni(self) -> None:
        if not self._rimozioni_applicate or self._busy:
            return
        self._rimozioni_applicate = False
        if not self.service.portfolio.positions:
            self._svuota_viste()
            self.status.showMessage(tr("ETF rimossi: il portafoglio è vuoto."))
        elif self.result is not None:
            self.on_analyse()

    def on_remove_all(self) -> None:
        """Svuota il portafoglio, dopo conferma e con una copia di sicurezza."""
        n = len(self.service.portfolio.positions)
        if not n:
            QMessageBox.information(self, tr("Rimuovi tutti"), tr("Il portafoglio è già vuoto."))
            return
        if not self._conferma(
                tr("Rimuovi tutti gli ETF"),
                tr("Togliere tutti i {n} ETF dal portafoglio?", n=n) + "\n\n"
                + tr("Prima ne salvo una copia: se cambi idea la riapri con 'Carica portafoglio'. "
                     "I dati già scaricati restano salvati.")):
            return
        tutti = [p.isin.upper() for p in self.service.portfolio.positions]
        self._dimentica_rimozione()
        copia = self.service.remove_all(solo_elenco=self._busy)
        testo = trn(n, "Rimosso l'unico ETF", "Rimossi tutti i {n} ETF")
        if copia is not None:
            testo = trn(n, "Rimosso l'unico ETF. Copia salvata: '{file}' (si riapre con Carica "
                           "portafoglio)",
                        "Rimossi tutti i {n} ETF. Copia salvata: '{file}' (si riapre con Carica "
                        "portafoglio)", file=copia.name)
        if self._busy:
            self._rimossi_in_attesa.extend(x for x in tutti if x not in self._rimossi_in_attesa)
            if hasattr(self.service, "request_cancel"):
                self.service.request_cancel()
            self._autosave()
            self._chiudi_dettagli_rimossi()
            self._refresh_portfolio_table()
            self.status.showMessage(tr("{testo}. Interrompo l'operazione in corso...",
                                       testo=testo))
            return
        self._dopo_rimozione(testo)

    def _dopo_rimozione(self, testo: str) -> None:
        self._autosave()
        self._chiudi_dettagli_rimossi()
        self._refresh_portfolio_table()
        self._show_published()
        # Dalla 1.2.1 la Dashboard si aggiorna subito: ricalcolo dalla cache (nessun
        # download) oppure viste svuotate se il portafoglio e' rimasto vuoto.
        if self.service.portfolio.positions:
            if self.result is not None:
                self.status.showMessage(tr("{testo}: ricalcolo dell'analisi...", testo=testo))
                self.on_analyse()
            else:
                self.status.showMessage(f"{testo}.")
        else:
            self._svuota_viste()
            self.status.showMessage(tr("{testo}: il portafoglio è vuoto.", testo=testo))

    def _svuota_viste(self) -> None:
        """Riporta schede e riquadri allo stato iniziale (portafoglio vuoto)."""
        self.result = None
        self._ultimo_controllo = None
        self._ultima_analisi = None
        self.dash_banner.setText(tr("Aggiungi gli ETF del portafoglio e premi "
                                    "<b>Aggiorna dati</b>."))
        self.dash_banner.setStyleSheet("padding:8px 12px; border-radius:6px;"
                                       "background:#f1f5f9; color:#0f172a; font-size:13px;")
        for card in self.cards.values():
            card.set("-", "", _GREY)
        for model in (self.ctl_model, self.cmp_model, self.ctry_model, self.sect_model,
                      self.src_model, self.bond_sec_model, self.bond_etf_model):
            model.set_rows([])
        for grafico, modello, _vista, nota in self.bond_views.values():
            grafico.set_data([])
            modello.set_rows([])
            nota.setText("")
        self.bond_head.setText("")
        self.bond_note.setText("")
        self.cmp_parte.setText("")
        for chart in (self.dash_chart, self.dash_ctry_chart, self.dash_sect_chart,
                      self.dash_age_chart, self.cmp_chart, self.ctry_chart, self.sect_chart):
            chart.set_data([])
        for testo in (self.dash_alerts, self.dash_notes, self.quality):
            testo.clear()
        self._avvisi_dashboard = []
        self.ctry_nota.setText("")
        self.sect_nota.setText("")
        self._svuota_150()
        self._svuota_160()
        if self.contributi_dialog is not None:
            self.contributi_dialog.close()
        if self.avvisi_dialog is not None:
            self.avvisi_dialog.mostra([])

    def _set_busy(self, busy: bool, text: str = "") -> None:
        self._busy = busy
        self.refresh_published_button.setEnabled(not busy)
        if not busy:
            self._aggiornamento_in_corso = False
            self._interruzione_chiesta = False
            self.btn_interrompi.setVisible(False)
            self.act_interrompi.setEnabled(False)
        # "Dettagli" resta attivo anche durante il lavoro: dalla 1.6.0 la finestra
        # si apre subito e si riempie quando il lavoro finisce. Anche "Rimuovi" e
        # "Rimuovi tutti" restano attivi: un ETF si deve poter togliere sempre.
        if not busy:
            self._applica_rimozioni_in_attesa()
            if self._rimozioni_applicate:
                # aggiornamento e analisi lo gestiscono subito; per gli altri lavori
                # (esportazioni, report, indici) ci pensa questo, a gestore finito
                QTimer.singleShot(0, self._aggiorna_dopo_rimozioni)
        for a in (self.act_add, self.act_refresh, self.act_force,
                  self.act_offline, self.act_analyse, self.act_manual,
                  self.act_load, self.act_save, self.act_export, self.act_pdf,
                  self.act_simula, self.act_broker, self.act_confronta,
                  self.act_modifica):
            a.setEnabled(not busy)
        self.progress.setVisible(busy)
        if self.avvisi_dialog is not None:
            self.avvisi_dialog.btn_aggiorna.setEnabled(not busy)
        for d in list(getattr(self, "_dettagli", {}).values()):
            try:
                d.imposta_occupato(busy)
            except RuntimeError:
                pass
        if not busy and self._closing and not self._chiuso:
            # Dalla 1.7.0: chiusura chiesta durante QUALSIASI lavoro (indici,
            # esportazione, PDF, catalogo...): si chiude appena finisce. Prima
            # lo facevano solo aggiornamento e analisi, e la finestra restava
            # aperta per chiudersi da sola alla prima analisi successiva.
            QTimer.singleShot(0, self.close)
            return
        if not busy and getattr(self, "_dettagli_in_attesa", None):
            for isin in list(self._dettagli_in_attesa):
                self._carica_dettaglio(isin)
            self._dettagli_in_attesa.clear()
        if text:
            self.status.showMessage(text)

    def on_refresh(self, force: bool = False, offline: bool = False) -> None:
        if self._busy:
            return
        self._offline_mode = offline
        if not self.service.portfolio.positions:
            QMessageBox.information(self, tr("Portafoglio vuoto"),
                                    tr("Aggiungi almeno un ETF."))
            return
        self._set_busy(True, tr("Aggiornamento in corso..."))
        self.progress.setRange(0, len(self.service.portfolio.positions))
        self.progress.setValue(0)
        if not offline:
            self._aggiornamento_in_corso = True
            self.btn_interrompi.setText(tr("Interrompi"))
            self.btn_interrompi.setEnabled(True)
            self.btn_interrompi.setVisible(True)
            self.act_interrompi.setEnabled(True)
        w = RefreshWorker(self.service, force=force, offline=offline)
        w.signals.progress.connect(self._on_progress)
        w.signals.finished.connect(self._on_refresh_done)
        w.signals.failed.connect(self._on_worker_failed)
        self.pool.start(w)

    def on_interrompi(self) -> None:
        """Ferma l'aggiornamento in corso dopo l'ETF che si sta scaricando."""
        if not (self._busy and self._aggiornamento_in_corso):
            return
        self._interruzione_chiesta = True
        if hasattr(self.service, "request_cancel"):
            self.service.request_cancel()
        self.btn_interrompi.setEnabled(False)
        self.btn_interrompi.setText(tr("Interruzione..."))
        self.act_interrompi.setEnabled(False)
        self.status.showMessage(tr("Interruzione: il programma finisce l'ETF in corso e si "
                                   "ferma. I dati già scaricati restano."))

    def _show_published(self):
        from app.emittente.report import render_published
        stati, nomi = {}, {}
        if self._has_store():
            try:
                stati, nomi = self.service.stato_ripartizioni()
            except Exception:                               # noqa: BLE001
                log.exception("stato delle ripartizioni non disponibile")
        self.published_text.setHtml(
            render_published(getattr(self.service, "ripartizioni", {}), stati, nomi,
                             traduci=tr_testo))

    def _check_published_updates(self):
        if (self._busy or self._offline_mode or self._closing or self._chiuso
                or not self.auto_published.isChecked()):
            return
        if self.service.published_updates_due():
            self._start_published_update()

    def _start_published_update(self, force=False):
        if self._busy or not self.service.portfolio.positions:
            return
        if force:
            self._offline_mode = False
        self._set_busy(True, tr("Controllo delle pubblicazioni DWS/MSCI..."))
        self.progress.setRange(0, 0)
        worker = PublishedWorker(self.service, force=force)
        worker.signals.finished.connect(self._published_updated)
        worker.signals.failed.connect(self._published_failed)
        self.pool.start(worker)

    def _published_updated(self, result):
        self._set_busy(False)
        self._show_published()
        self.status.showMessage(tr("Controllo indici completato. Date e stato in Dati "
                                   "ufficiali."))

    def _published_failed(self, message):
        self._set_busy(False)
        self._show_published()
        self.status.showMessage(tr("Aggiornamento indici non riuscito: {errore}",
                                   errore=tr_testo(message)))

    def _on_progress(self, i: int, n: int, isin: str, msg: str) -> None:
        if ((self._interruzione_chiesta or self._closing)
                and hasattr(self.service, "request_cancel")):
            # la richiesta fatta prima che il lavoro partisse davvero viene
            # azzerata all'avvio dell'aggiornamento: qui la si ripete
            self.service.request_cancel()
        self.progress.setRange(0, n)
        self.progress.setValue(i)
        self.status.showMessage(tr("Aggiornamento {i}/{n} - {isin}: {messaggio}", i=i, n=n,
                                   isin=isin, messaggio=tr_testo(msg)))

    def _on_refresh_done(self, report) -> None:
        self._set_busy(False)
        if self._closing:
            self.close()
            return
        if self._rimozioni_applicate:
            self._rimozioni_applicate = False
            if not self.service.portfolio.positions:
                self._svuota_viste()
                self.status.showMessage(tr("ETF rimossi: il portafoglio è vuoto."))
                return
            if getattr(report, "cancelled", False):
                # interrotto per una rimozione: si analizza cio' che resta, dai dati salvati
                self._refresh_portfolio_table()
                self.status.showMessage(tr("ETF rimossi. Analisi di quelli rimasti..."))
                self.on_analyse()
                return
        if getattr(report, "cancelled", False):
            self._refresh_portfolio_table()
            # Dalla 1.7.0 (pulsante Interrompi): l'analisi si rifa' con i dati che
            # ci sono, cosi' gli ETF gia' aggiornati compaiono subito nei risultati.
            if self.service.portfolio.positions:
                self.status.showMessage(
                    tr("Aggiornamento interrotto dopo {n} ETF: analisi con i dati già "
                       "salvati...", n=len(report.outcomes)))
                self.on_analyse()
            else:
                self.status.showMessage(tr("Aggiornamento interrotto."))
            return
        valutazioni = getattr(report, "valutazioni", None) or []
        if valutazioni:
            self._autosave()            # gli importi delle posizioni in quote sono cambiati
        self._refresh_portfolio_table()
        fails = len(report.failures)
        stale = len(report.stale)
        parts = [tr("Aggiornamento completato ({n} ETF)", n=len(report.outcomes))]
        if fails:
            parts.append(trn(fails, "{n} fallito", "{n} falliti"))
        if stale:
            parts.append(tr("{n} da cache non aggiornata", n=stale))
        if valutazioni:
            calcolati = sum(1 for e in valutazioni if e.importo is not None)
            parts.append(tr("importi dalle quote ricalcolati per {calcolati} ETF su {n}",
                            calcolati=calcolati, n=len(valutazioni)))
        self.status.showMessage(". ".join(_maiuscola(p) for p in parts) + ".")
        self.on_analyse()
        # dalla 1.8.0: anche le notizie, per segnalare quelle sul portafoglio
        try:
            self._leggi_notizie_in_sottofondo()
        except Exception as exc:                     # noqa: BLE001
            log.debug("Lettura delle notizie in sottofondo non avviata: %s", exc)

    def _on_worker_failed(self, msg: str) -> None:
        self._set_busy(False)
        if self._closing:
            self.close()
            return
        # Dalla 1.7.0 il testo arriva gia' leggibile (workers.messaggio_errore)
        msg = tr_testo(msg)
        QMessageBox.warning(self, tr("Operazione non riuscita"), semplice(msg))
        self.status.showMessage(tr("Operazione non riuscita: {errore}", errore=msg[:160]))

    def on_analyse(self) -> None:
        if self._busy:
            return
        if not self.service.portfolio.positions:
            self.status.showMessage(tr("Portafoglio vuoto: aggiungi almeno un ETF (Aggiungi ETF, "
                                       "Ctrl+N) o importalo dal file del broker."))
            return
        self._set_busy(True, tr("Analisi in corso..."))
        self.progress.setRange(0, 0)
        w = AnalyseWorker(self.service)
        w.signals.finished.connect(self._on_analysed)
        w.signals.failed.connect(self._on_worker_failed)
        self.pool.start(w)

    def _on_analysed(self, res) -> None:
        self._set_busy(False)
        if self._rimozioni_applicate:
            # un ETF e' stato tolto durante l'analisi: il risultato lo contiene ancora
            self._rimozioni_applicate = False
            if self.service.portfolio.positions:
                self.on_analyse()
            else:
                self._svuota_viste()
                self.status.showMessage(tr("ETF rimossi: il portafoglio è vuoto."))
            return
        self.result = res
        # Dalla 1.7.0 ogni scheda si riempie per conto suo: un errore in una non
        # lascia piu' vuote tutte quelle che seguono (ne' la tabella Portafoglio).
        for nome, riempi in (("Dashboard", self._fill_dashboard),
                             ("Aziende", self._fill_companies),
                             ("Paesi", self._fill_countries),
                             ("Settori", self._fill_sectors),
                             ("Fonti", self._fill_sources),
                             ("Qualità dati", self._fill_quality),
                             ("Obbligazioni", self._fill_bonds),
                             ("schede 1.5.0", self._fill_tutto_150),
                             ("Concentrazione e sovrapposizioni", self._fill_analisi),
                             ("Dati ufficiali", self._show_published)):
            try:
                riempi()
            except Exception:                        # noqa: BLE001
                log.exception("Scheda %s non riempita", nome)
        self._refresh_portfolio_table()
        try:
            self._ricarica_dettagli()
        except Exception:                            # noqa: BLE001
            log.exception("Finestre di dettaglio non ricaricate")
        if self.contributi_dialog is not None and self.contributi_dialog.isVisible():
            cat = self.contributi_dialog.tabella.cat
            if cat is not None:
                try:
                    self.contributi_dialog.mostra(
                        self.service.contributi(cat.dimensione, cat.etichetta), res.currency)
                except Exception:                    # noqa: BLE001
                    self.contributi_dialog.close()
        testo = tr("Analisi completata: {n} società, copertura aziende {copertura}",
                   n=res.n_companies, copertura=percentuale(res.coverage_company, 2))
        b = getattr(res, "bond", None)
        if b is not None and b.presente:
            testo = tr("{testo}; parte obbligazionaria {valore}", testo=testo,
                       valore=_money(b.valore, res.currency))
        self.status.showMessage(testo + ".")
        if self._closing:
            self.close()
            return
        self._aggiorna_avviso_notizie()          # dalla 1.8.0 (solo l'archivio locale)
        if self._online_check_after_analysis:
            self._online_check_after_analysis = False
            QTimer.singleShot(100, self.on_refresh)

    def on_manual_import(self) -> None:
        idx = self.pf_view.currentIndex()
        if not idx.isValid():
            QMessageBox.information(
                self, tr("Seleziona un ETF"),
                tr("Seleziona la riga dell'ETF per cui vuoi importare il file holdings."))
            return
        row = self._riga_pf(idx)
        if row is None:
            return
        isin = row[0]
        try:
            fonte = self.service.fonte_manuale(isin)      # dalla 1.11.0
        except Exception:                                 # noqa: BLE001 - solo un aiuto
            log.exception("Fonte per l'import manuale di %s non determinata", isin)
            fonte = None
        d = ManualImportDialog(isin, self, fonte=fonte)
        if d.exec() != ManualImportDialog.DialogCode.Accepted or not d.path:
            return
        out = self.service.import_manual(isin, d.path, header_row=d.result_header_row,
                                         mapping=d.result_mapping,
                                         holdings_date=d.result_date)
        if out.status == FetchStatus.FAILED:
            QMessageBox.critical(self, tr("Import fallito"), semplice(tr_testo(out.message)))
            return
        if out.validation_errors:
            QMessageBox.warning(self, tr("Import con avvisi"), semplice(tr_testo(out.message)))
        self._autosave()
        self._refresh_portfolio_table()
        self.on_analyse()

    # ------------------------------------------------ simulatore (1.5.0)
    def on_simulatore(self) -> None:
        if self._busy:
            return
        if not self.service.portfolio.positions:
            QMessageBox.information(self, tr("Simulatore"),
                                    tr("Aggiungi prima gli ETF del portafoglio."))
            return
        if self.result is None:
            QMessageBox.information(self, tr("Simulatore"),
                                    tr("Prima serve un'analisi del portafoglio attuale: premi "
                                       "'Aggiorna dati' (o 'Analizza')."))
            return
        from app.gui.simulatore_dialog import SimulatoreDialog
        d = SimulatoreDialog(self.service, self.pool, self)
        d.exec()
        applicato = d.applicato
        d.deleteLater()                  # dalla 1.7.0: non resta in memoria
        if applicato:
            self._dimentica_rimozione()
            self._autosave()
            self._refresh_portfolio_table()
            self.status.showMessage(tr("Portafoglio simulato applicato: aggiornamento dei "
                                       "dati..."))
            self.on_refresh()

    # --------------------------------------------- import dal broker (1.5.0)
    def on_importa_broker(self) -> None:
        if self._busy:
            return
        from app.gui.importa_broker_dialog import ImportaBrokerDialog
        d = ImportaBrokerDialog(self.service, self)
        if d.exec() != ImportaBrokerDialog.DialogCode.Accepted or not d.voci:
            return
        esito = self.service.importa_posizioni(d.voci, sostituisci=d.sostituisci)
        self._dimentica_rimozione()
        self._autosave()
        # Dalla 1.7.0 le schede si svuotano: mostravano ancora l'analisi del
        # portafoglio di prima finche' l'aggiornamento non finiva.
        self._svuota_viste()
        self._chiudi_dettagli_rimossi()
        self._refresh_portfolio_table()
        if esito["aggiornati"]:
            testo = tr("Importati dal file del broker. ETF nuovi: {n}; aggiornati: {aggiornati}",
                       n=esito["aggiunti"], aggiornati=esito["aggiornati"])
        else:
            testo = tr("Importati dal file del broker. ETF nuovi: {n}", n=esito["aggiunti"])
        if esito.get("copia") is not None:
            testo = tr("{testo}. Copia del portafoglio precedente: '{file}'", testo=testo,
                       file=esito["copia"].name)
        self.status.showMessage(tr("{testo}. Aggiornamento dei dati...", testo=testo))
        self.on_refresh()

    def on_save(self) -> None:
        # Dalla 1.12.0 le finestre «Salva» propongono app.config.cartella_salvataggi():
        # nel programma classico la cartella di sempre, nell'app del Microsoft Store
        # Documenti (la cartella dei dati del pacchetto sparisce con la disinstallazione).
        from app.config import cartella_salvataggi
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Salva portafoglio"),
            str(cartella_salvataggi("portfolios") / tr("portafoglio.json")),
            tr("Portafoglio (*.json)"))
        if not path:
            return
        try:
            p = self.service.save_portfolio(path)
            self.status.showMessage(tr("Portafoglio salvato in {percorso}", percorso=p))
        except Exception as exc:
            QMessageBox.critical(self, tr("Errore di salvataggio"),
                                 semplice(tr_testo(str(exc))))

    def on_load(self) -> None:
        if self._busy:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Carica portafoglio"), str(ensure_dirs()["portfolios"]),
            tr("Portafoglio (*.json)"))
        if not path:
            return
        try:
            self.service.load_portfolio(path)
        except Exception as exc:
            QMessageBox.warning(self, tr("Portafoglio non caricato"),
                                semplice(tr("Il file non è un portafoglio valido.") + "\n\n"
                                         + tr_testo(str(exc))))
            return
        # Dalla 1.7.0 le schede si svuotano: mostravano l'analisi del portafoglio
        # precedente, con gli avvisi e le finestre di dettaglio di ETF tolti.
        self._dimentica_rimozione()
        self._svuota_viste()
        self._chiudi_dettagli_rimossi()
        self._autosave()
        self._refresh_portfolio_table()
        self._show_published()
        self.status.showMessage(
            tr("Portafoglio caricato: {n} ETF. Premi Aggiorna dati (o Modalità offline per "
               "usare la cache).", n=len(self.service.portfolio.positions)))

    def _analisi_pronta(self) -> bool:
        if self.result is None:
            QMessageBox.information(
                self, tr("Nessuna analisi"),
                tr("Non c'è ancora un'analisi da esportare: aggiungi gli ETF e premi "
                   "'Aggiorna dati' (o 'Analizza')."))
            return False
        return True

    def on_export(self) -> None:
        """Esporta in CSV e XLSX: cartella datata con l'Excel (tabelle e grafici) e i CSV."""
        if self._busy or not self._analisi_pronta():
            return
        from app.config import cartella_salvataggi      # Documenti nell'app dello Store
        d = QFileDialog.getExistingDirectory(
            self, tr("Dove creare la cartella dell'esportazione"),
            str(cartella_salvataggi("exports")))
        if not d:
            return
        self._set_busy(True, tr("Esportazione in CSV e XLSX in corso..."))
        self.progress.setRange(0, 0)
        w = ExportWorker(self.service, d)
        w.signals.finished.connect(self._on_export_done)
        w.signals.failed.connect(self._on_worker_failed)
        self.pool.start(w)

    def _on_export_done(self, esito) -> None:
        self._set_busy(False)
        self._ultimo_export = esito
        cartella = Path(esito["cartella"])
        self.status.showMessage(tr("Esportazione completata in {cartella}", cartella=cartella))
        from html import escape as _esc
        from app.config import SETTINGS as _S
        formato = (tr("formato europeo: punto e virgola, virgola decimale")
                   if getattr(_S, "csv_format", "it") != "int"
                   else tr("formato internazionale: virgola, punto decimale"))
        self._esito_file(
            tr("Esportazione completata"),
            tr("<b>Creata la cartella</b> &laquo;{nome}&raquo;", nome=_esc(cartella.name))
            + "<br><small>" + tr("in {cartella}", cartella=_esc(str(cartella.parent)))
            + "</small><br><br>&bull; "
            + tr("<b>{file}</b>: riepilogo con grafici e tabelle (portafoglio, avvisi, aziende, "
                 "paesi, settori, aree, costi e fattori, sovrapposizioni, posizioni, fonti; "
                 "obbligazioni, obiettivi e variazioni quando ci sono)",
                 file=_esc(Path(esito['excel']).name))
            + "<br>&bull; "
            + tr("cartella <b>CSV</b>: {n} file per altri programmi", n=len(esito['csv']))
            + " <small>(" + tr("{formato}; si cambia in Impostazioni", formato=formato)
            + ")</small>",
            Path(esito["excel"]), tr("Apri il file Excel"), cartella)

    def on_report_pdf(self) -> None:
        """Produce il report PDF con le informazioni principali."""
        if self._busy or not self._analisi_pronta():
            return
        from datetime import datetime as _dt
        from app.config import cartella_salvataggi      # Documenti nell'app dello Store
        proposto = cartella_salvataggi("exports") / tr("Report portafoglio {data}.pdf",
                                                        data=f"{_dt.now():%Y-%m-%d}")
        path, _ = QFileDialog.getSaveFileName(self, tr("Salva il report PDF"), str(proposto),
                                              tr("Report PDF (*.pdf)"))
        if not path:
            return
        self._set_busy(True, tr("Preparazione del report PDF..."))
        self.progress.setRange(0, 0)
        w = ReportWorker(self.service, path)
        w.signals.finished.connect(self._on_report_done)
        w.signals.failed.connect(self._on_worker_failed)
        self.pool.start(w)

    def _on_report_done(self, path) -> None:
        self._set_busy(False)
        self._ultimo_report = Path(path)
        self.status.showMessage(tr("Report PDF creato: {percorso}", percorso=path))
        from html import escape as _esc
        p = Path(path)
        self._esito_file(tr("Report PDF creato"),
                         tr("<b>Creato il report</b> &laquo;{nome}&raquo;", nome=_esc(p.name))
                         + "<br><small>" + tr("in {cartella}", cartella=_esc(str(p.parent)))
                         + "</small><br><br>"
                         + tr("Contiene: stato dei dati, numeri principali, composizione, paesi, "
                              "settori, prime società, sovrapposizioni fra ETF, aree, costi e "
                              "obiettivi, avvisi e fonti (e la parte obbligazionaria, se c'è)."),
                         p, tr("Apri il report"), p.parent)

    def _esito_file(self, titolo: str, testo: str, file_principale: Path, etichetta: str,
                    cartella: Path) -> None:
        """Finestra di fine lavoro con i pulsanti per aprire il file o la cartella."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        box = QMessageBox(QMessageBox.Icon.Information, titolo, testo, parent=self)
        box.setTextFormat(Qt.TextFormat.RichText)
        apri = box.addButton(etichetta, QMessageBox.ButtonRole.AcceptRole)
        apri_cartella = box.addButton(tr("Apri la cartella"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(tr("Chiudi"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(apri)
        box.exec()
        # percorso_reale (1.12.0): nell'app del Microsoft Store dà agli altri programmi
        # la posizione vera del file; nel programma classico è il percorso di sempre.
        from app.config import percorso_reale
        if box.clickedButton() is apri:
            QDesktopServices.openUrl(QUrl.fromLocalFile(percorso_reale(file_principale)))
        elif box.clickedButton() is apri_cartella:
            QDesktopServices.openUrl(QUrl.fromLocalFile(percorso_reale(cartella)))

    # ------------------------------------------------------- avvisi e guida
    def on_avvisi(self) -> None:
        """Apre la scheda degli avvisi (clic sul riquadro "Avvisi")."""
        if self._ultimo_controllo is None:
            if self.result is not None:
                self._fill_dashboard()
            if self._ultimo_controllo is None:
                QMessageBox.information(
                    self, tr("Avvisi"),
                    tr("Non ci sono ancora avvisi da mostrare: aggiungi gli ETF e premi "
                       "'Aggiorna dati'."))
                return
        if self.avvisi_dialog is None:
            self.avvisi_dialog = AvvisiDialog(
                self, on_show_etf=self._mostra_etf_nel_portafoglio,
                on_refresh=self._aggiorna_da_avvisi, on_dettaglio=self.on_dettaglio_etf)
        self.avvisi_dialog.mostra(self._ultimo_controllo.avvisi, quando=self._ultima_analisi)
        self.avvisi_dialog.show()
        self.avvisi_dialog.raise_()
        self.avvisi_dialog.activateWindow()

    def _mostra_etf_nel_portafoglio(self, isin: str) -> bool:
        """Seleziona l'ETF nella tabella Portafoglio e porta la finestra davanti."""
        if getattr(self, "_schede_espanse", False):
            self.alterna_schede_espanse()          # la tabella deve essere visibile
        for r in range(self.pf_model.rowCount()):
            riga = self.pf_model.object_at(r)
            if riga and riga[0] == isin:
                # La ricerca o un filtro nella tabella potrebbero nasconderlo:
                # si azzerano (dalla 1.7.0 anche i filtri).
                if self.pf_search.text():
                    self.pf_search.clear()
                indice = self._indice_vista_pf(r)
                if not indice.isValid():
                    for combo in self.pf_filtri.values():
                        combo.setCurrentIndex(0)
                    indice = self._indice_vista_pf(r)
                if not indice.isValid():
                    self.status.showMessage(tr("{isin} è nascosto dai filtri della tabella.",
                                               isin=isin))
                    return False
                # Riga corrente (non solo evidenziata): "Import manuale" e
                # "Rimuovi" lavorano proprio sulla riga corrente.
                self.pf_view.setCurrentIndex(indice)
                self.pf_view.selectRow(indice.row())
                self.pf_view.scrollTo(indice)
                self.raise_()
                self.activateWindow()
                self.status.showMessage(tr("Selezionato {isin} nella tabella Portafoglio.",
                                           isin=isin))
                return True
        return False

    def _aggiorna_da_avvisi(self) -> None:
        if self.avvisi_dialog is not None:
            self.avvisi_dialog.close()
        self.on_refresh()

    def on_guida(self) -> None:
        # Dalla 1.7.0 una sola guida aperta: F1 la riporta davanti.
        if _viva(self._dlg_guida):
            self._dlg_guida.show()
            self._dlg_guida.raise_()
            self._dlg_guida.activateWindow()
            return
        dlg = GuidaDialog(self)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.show()
        self._dlg_guida = dlg
        self._guida = dlg

    def on_matrix(self) -> None:
        ProviderMatrixDialog(self).exec()

    def on_settings(self) -> None:
        dlg = SettingsDialog(self)
        if dlg.exec() == SettingsDialog.DialogCode.Accepted:
            if hasattr(self.service, "applica_impostazioni_rete"):
                self.service.applica_impostazioni_rete()
            if dlg.lingua_cambiata:
                self._proponi_riavvio()
            self._refresh_portfolio_table()
            if self.result:
                self._fill_dashboard()
                self._fill_sources()
                self._fill_quality()

    def _proponi_riavvio(self) -> None:
        """Dalla 1.9.0: la nuova lingua vale dal riavvio; lo si propone subito."""
        from app.i18n import LINGUE
        from app.i18n import lingua_salvata
        nome = LINGUE.get(lingua_salvata() or "", "")
        if not self._conferma(
                tr("Lingua dell'interfaccia"),
                tr("La lingua scelta ({lingua}) vale dal prossimo avvio del programma.",
                   lingua=nome) + "\n\n"
                + tr("Vuoi riavviarlo adesso? Il portafoglio aperto viene salvato come sempre."),
                tr("Riavvia adesso"), tr("Più tardi")):
            return
        QApplication.instance()._riavvia = True
        self.close()
        if not self._chiuso and not self._closing:
            QApplication.instance()._riavvia = False      # chiusura annullata

    # ------------------------------------------------------- riempimento
    def _refresh_portfolio_table(self) -> None:
        from app.analytics.controllo import valuta_etf
        stati = {}
        if self.result is not None:
            off = getattr(self.service, "last_refresh_offline", False)
            stati = {e.isin: valuta_etf(e, offline=off) for e in self.result.etfs}
        rows = []
        ter = {}
        if self._has_store():
            try:
                ter = {v.isin: v.ter for v in self.service.costi().voci}
            except Exception as exc:                 # noqa: BLE001
                log.debug("TER per la tabella non disponibili: %s", exc)
        # Dalla 1.6.0: replica dichiarata, natura della composizione e qualita'.
        from app.analytics.composizione import (
            ETICHETTE_DISPONIBILITA, disponibilita as _disponibilita,
        )
        from app.analytics.replica import determina_replica
        qualita = {}
        if self.result is not None:
            try:
                qualita = {k: v.etichetta for k, v in self.service.qualita_per_etf().items()}
            except Exception as exc:                 # noqa: BLE001
                log.debug("Qualità per la tabella non disponibile: %s", exc)
        profili = getattr(self.service, "profili", {}) or {}
        for pos in self.service.portfolio.positions:
            isin = pos.isin.upper()
            rep = self.service.reports.get(isin)
            snap = self.service.snapshots.get(isin)
            name = rep.name if rep and rep.name else isin
            meta = None
            if self._has_store():
                try:
                    meta = self.service.store.get_metadata(isin)
                except Exception:                    # noqa: BLE001
                    meta = None
            if name == isin and meta is not None and meta.name:
                name = meta.name
            rd = determina_replica(meta, profili.get(isin))
            if rd.metodo.value == "unknown" and snap is not None and snap.replication.value != "unknown":
                from app.analytics.replica import ETICHETTE as _ET
                replica_txt, replica_tip = _ET[snap.replication], (
                    N_("Metodo di replica registrato con i dati dell'emittente"))
            else:
                replica_txt, replica_tip = rd.etichetta, rd.descrizione
            disp = (ETICHETTE_DISPONIBILITA[_disponibilita(snap.n_holdings, snap.sum_weights,
                                                           snap.basket_kind, snap.status)[0]]
                    if snap is not None else N_("Non ancora scaricata"))
            ticker = (meta.ticker if meta is not None and meta.ticker else "")
            provider = rep.provider if rep else None
            hdate = snap.holdings_date if snap else (rep.holdings_date if rep else None)
            age = snap.age_days() if snap else None
            st = stati.get(isin)
            if st is not None:
                fresh = st.etichetta
                color = _LIV_BG.get(st.livello.value, _GREY)
            else:
                from app.config import cadence_for
                lvl = SETTINGS.freshness.level(age, cadence_for(provider))
                fresh = _FRESH_TEXT[lvl]
                color = {"green": _GREEN, "yellow": _YELLOW, "red": _RED}.get(lvl, _GREY)
            # testi in italiano (filtri e confronti): si traducono nelle colonne
            status = _STATUS_TEXT.get(rep.status, "-") if rep else N_("da aggiornare")
            if (rep and rep.status == FetchStatus.CACHED_STALE
                    and getattr(self.service, "last_refresh_offline", False)):
                status = N_("Dalla cache locale")
            if rep and rep.status in (FetchStatus.FAILED, FetchStatus.NOT_SUPPORTED,
                                      FetchStatus.SUSPECT):
                color = _RED
            from app.analytics.valutazione import descrivi
            rows.append([isin, name, pos.amount, provider or "-", hdate, age,
                         fresh, snap.n_holdings if snap else 0, status, color,
                         self._tipo_etf(isin), pos.quote, ter.get(isin),
                         descrivi(pos.valutazione, pos.quote),
                         # dalla 1.6.0
                         ticker, replica_txt, disp, qualita.get(isin, ""), replica_tip])
        self.pf_model.set_rows(rows)
        _limita_colonne(self.pf_view)
        # Dalla 1.7.0 il nome dell'ETF ha sempre spazio: con molte colonne la
        # colonna elastica si riduceva a poche lettere ("ne" al posto di
        # "Nome ETF"). Se non c'e' posto compare la barra di scorrimento.
        hdr = self.pf_view.horizontalHeader()
        altre = sum(hdr.sectionSize(c) for c in range(hdr.count()) if c != 1)
        if self.pf_view.viewport().width() - altre < 240:
            hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
            self.pf_view.resizeColumnToContents(1)
            hdr.resizeSection(1, min(max(hdr.sectionSize(1), 240), 420))
        else:
            hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._aggiorna_valori_filtri(rows)
        self._aggiorna_totale_pf()

    def _tipo_etf(self, isin: str) -> str:
        """Classe dell'ETF da mostrare nella tabella Portafoglio."""
        from app.models.core import ClasseETF
        if self.result is not None:
            for e in self.result.etfs:
                if e.isin == isin and getattr(e, "classe", None):
                    try:
                        classe = ClasseETF(e.classe)
                    except ValueError:
                        return ""
                    return "" if classe is ClasseETF.NON_DETERMINATA else classe.etichetta
        rep = getattr(self.service, "reports", {}).get(isin)
        dichiarata = getattr(rep, "asset_class", None) if rep is not None else None
        if not dichiarata and self._has_store():
            try:
                meta = self.service.store.get_metadata(isin)
                dichiarata = meta.asset_class if meta is not None else None
            except Exception:                        # noqa: BLE001
                dichiarata = None
        from app.analytics.classe import classe_dichiarata
        classe = classe_dichiarata(dichiarata) if isinstance(dichiarata, str) else None
        return classe.etichetta if classe is not None else ""

    def _controllo(self):
        """Riepilogo del centro di controllo (None se non calcolabile)."""
        if self.result is None:
            return None
        from app.analytics.controllo import riepiloga
        store = getattr(self.service, "store", None)
        try:
            # dalla 1.10.0: ETF forse chiusi o fusi (catalogo dell'emittente e notizie)
            chiusure = self.service.segnali_chiusura()
        except Exception as exc:                     # noqa: BLE001
            log.info("Segnali di chiusura o fusione non calcolati: %s", exc)
            chiusure = []
        try:
            return riepiloga(self.result,
                             offline=getattr(self.service, "last_refresh_offline", False),
                             newer_db_version=getattr(store, "newer_version_seen", None),
                             quote=self.service.quote_da_segnalare(), chiusure=chiusure)
        except Exception as exc:                     # noqa: BLE001
            log.warning("Centro di controllo non calcolato: %s", exc)
            return None

    def _fill_dashboard(self) -> None:
        r = self.result
        cur = r.currency
        ctl = self._controllo()
        self.cards["value"].set(_money(r.portfolio_value, cur),
                                tr("analizzato {importo}", importo=_money(r.analysed_value, cur)))
        self.cards["etfs"].set(str(len(r.etfs)))
        self.cards["companies"].set(str(r.n_companies))
        self.cards["securities"].set(str(len(r.securities)))
        # Il colore guarda la copertura del capitale ANALIZZATO: la parte esclusa
        # (ETF sintetici, fonti mancanti) e' gia' segnalata dalla sua scheda e
        # non deve far diventare rosse anche queste.
        # Dalla 1.4.0 le coperture riguardano la parte AZIONARIA (con un
        # portafoglio solo azionario e' il totale, come prima).
        con_obbligazioni = getattr(r, "bond_value", 0.0) > 0
        base_az = r.equity_base if hasattr(r, "equity_base") else r.portfolio_value
        analizzato_az = (getattr(r, "equity_analysed_value", 0.0) if con_obbligazioni
                         else r.analysed_value)
        quota_an = analizzato_az / base_az if base_az else 0.0
        # Le obbligazioni non hanno settore GICS: non e' un dato mancante.
        obblig = sum(b.exposure for b in r.sectors if b.label == BOND_NO_SECTOR)
        obblig_pct = 100.0 * obblig / base_az if base_az else 0.0
        for key, val in (("cov_comp", r.coverage_company),
                         ("cov_country", r.coverage_country),
                         ("cov_sector", r.coverage_sector)):
            base = val + (obblig_pct if key == "cov_sector" else 0.0)
            rel = base / quota_an if quota_an else 0.0
            col = _GREEN if rel >= 95 else (_YELLOW if rel >= 80 else _RED)
            quota = percentuale(min(rel, 100.0), 1)
            self.cards[key].set(_pct(val),
                                tr("della parte azionaria; {quota} dell'analizzato", quota=quota)
                                if con_obbligazioni
                                else tr("del totale; {quota} dell'analizzato", quota=quota),
                                color=col)
        tot = r.portfolio_value or 0.0
        az = getattr(r, "equity_value", 0.0) if con_obbligazioni else tot
        ob = getattr(r, "bond_value", 0.0)
        self.cards["parte_az"].set(
            percentuale(100.0 * az / tot, 1) if tot else "-",
            tr("{importo} in ETF azionari", importo=_money(az, cur)) if tot else "")
        bond = getattr(r, "bond", None)
        durata = getattr(bond, "duration_media", None) if bond is not None else None
        self.cards["parte_obb"].set(
            percentuale(100.0 * ob / tot, 1) if tot else "-",
            (tr("{importo}; duration {anni} anni", importo=_money(ob, cur),
                anni=numero(durata, 1)) if durata is not None
             else tr("{importo} - clicca per i dettagli", importo=_money(ob, cur)))
            if ob else tr("nessun ETF obbligazionario"))
        self.cards["excluded"].set(
            _money(r.excluded_value, cur),
            tr("fonti fallite o look-through non affidabile"),
            _RED if r.excluded_value > 0 else _GREEN)
        self.cards["oldest"].set(data(r.oldest_holdings_date, tr("n.d.")))
        self.cards["newest"].set(data(r.newest_holdings_date, tr("n.d.")))
        primi = [b for b in r.countries if b.label not in (UNCLASSIFIED, BOND_NO_SECTOR)]
        if primi:
            quota = percentuale(primi[0].pct_of(r.portfolio_value), 1)
            self.cards["first_country"].set(
                tr_testo(paese_it(primi[0].label)),
                tr("{quota} del capitale (azioni)", quota=quota) if con_obbligazioni
                else tr("{quota} del capitale", quota=quota))
        else:
            self.cards["first_country"].set(tr("n.d."))

        if ctl is not None:
            n = len(ctl.etf)
            col = _LIV_BG[ctl.livello_generale.value]
            self.cards["stato_dati"].set(
                tr("{ok} su {n}", ok=ctl.n_ok, n=n),
                tr("{quota} del valore; {attenzione} da controllare, {problemi} con problemi",
                   quota=percentuale(ctl.quota_valore_ok, 0), attenzione=ctl.n_attenzione,
                   problemi=ctl.n_problema),
                _GREEN if ctl.n_ok == n else (_RED if ctl.n_problema else _YELLOW))
            if ctl.controllo_piu_vecchio:
                self.cards["controllo"].set(
                    data_ora_breve(ctl.ultimo_controllo),
                    tr("il meno recente: {data}", data=data_ora(ctl.controllo_piu_vecchio)))
            else:
                self.cards["controllo"].set(tr("mai"), tr("premi Aggiorna dati"), _YELLOW)
            critici = (tr("nessun critico") if not ctl.n_critici
                       else trn(ctl.n_critici, "{n} critico", "{n} critici"))
            # Colore dal piu' grave: rosso se critico, giallo se alto o medio,
            # verde se ci sono solo avvisi informativi (o nessuno).
            peggiore = min((int(a.priorita) for a in ctl.avvisi), default=3)
            self.cards["avvisi"].set(
                str(len(ctl.avvisi)),
                (tr("{critici} - clicca per vederli", critici=critici) if ctl.avvisi
                 else tr("nessun avviso - clicca per i dettagli")),
                _RED if peggiore == 0 else (_YELLOW if peggiore in (1, 2) else _GREEN))
            from datetime import datetime as _dt
            self._ultimo_controllo = ctl
            self._ultima_analisi = _dt.now()
            if self.avvisi_dialog is not None and self.avvisi_dialog.isVisible():
                self.avvisi_dialog.mostra(ctl.avvisi, quando=self._ultima_analisi)
            testo = {
                "ok": tr("<b>Tutto in ordine.</b> Tutti gli ETF hanno dati aggiornati e "
                         "verificati sulla fonte."),
                "attenzione": trn(ctl.n_attenzione,
                                  "<b>Da controllare.</b> {n} ETF richiede attenzione: vedi gli "
                                  "avvisi qui sotto.",
                                  "<b>Da controllare.</b> {n} ETF richiedono attenzione: vedi "
                                  "gli avvisi qui sotto."),
                "problema": trn(ctl.n_problema,
                                "<b>Problemi.</b> {n} ETF ha dati assenti o vecchi: la parte di "
                                "portafoglio interessata non è analizzata correttamente.",
                                "<b>Problemi.</b> {n} ETF hanno dati assenti o vecchi: la parte "
                                "di portafoglio interessata non è analizzata correttamente."),
            }[ctl.livello_generale.value]
            if ctl.controllo_piu_vecchio:
                testo += " &nbsp;" + tr("Ultimo controllo online: {data}.",
                                        data=data_ora(ctl.ultimo_controllo))
            self.dash_banner.setText(testo)
            from app.gui import tema
            self.dash_banner.setStyleSheet(
                "padding:9px 14px; border-radius:8px; font-size:13px;"
                f"background:{col.name()}; color:#0f172a; font-weight:600;"
                f"border-left:6px solid {tema.filo(col)};")
            self.ctl_model.set_rows(ctl.etf)
            _limita_colonne(self.ctl_view)
            self._fill_alerts(ctl)
            eta_items = []
            eta_isin = []
            for st in sorted(ctl.etf, key=lambda x: -(x.eta_giorni or -1)):
                if st.eta_giorni is None:
                    continue
                eta_items.append((f"{st.isin} {st.nome[:22].rstrip()}", float(st.eta_giorni), 0.0,
                                  _LIV_BAR[st.livello.value]))
                eta_isin.append(st.isin)
            self.dash_age_chart.set_data(
                eta_items, cur, tr("Età dei dati per ETF (giorni dalla data delle posizioni)"),
                value_fmt=lambda v, p: tr("{giorni} gg", giorni=f"{v:.0f}"),
                tooltip_fmt=lambda l, v, p: (
                    f"{l}\n" + tr("{giorni} giorni dalla data delle posizioni",
                                  giorni=f"{v:.0f}")
                    + "\n" + tr("Clic: dettaglio dell'ETF")),
                empty_text=tr("Nessuna data disponibile."))
            # dalla 1.6.0: clic su una barra = dettaglio dell'ETF
            self.dash_age_chart._chiavi = [("etf", i) for i in eta_isin]
            if not getattr(self.dash_age_chart, "_collegato", False):
                self.dash_age_chart.barClicked.connect(
                    lambda i: self._clic_grafico(self.dash_age_chart, i))
                self.dash_age_chart._collegato = True

        items = [(c.name, c.exposure, company_weight(r, c.exposure), "aziende", str(c.key))
                 for c in r.companies]
        # Nel cruscotto niente barra "Altri": con migliaia di societa' pesa
        # quanto meta' portafoglio e schiaccia le barre che interessano. La
        # quota restante e' detta nel titolo; la scheda Aziende resta completa.
        resto = sum(x[2] for x in items[15:])
        if len(items) > 15:
            titolo = tr("Prime 15 società per esposizione (le altre {n} pesano il {quota})",
                        n=len(items) - 15, quota=percentuale(resto, 1))
        else:
            titolo = tr("Prime 15 società per esposizione")
        self._imposta_grafico(self.dash_chart, items[:15], None, titolo)
        self._imposta_grafico(
            self.dash_ctry_chart,
            [(paese_it(b.label), b.exposure, b.pct_of(r.portfolio_value), "paesi", b.label)
             for b in r.countries], 10, tr("Paesi (dalle posizioni effettive)"))
        self._imposta_grafico(
            self.dash_sect_chart,
            [(settore_it(b.label), b.exposure, b.pct_of(r.portfolio_value), "settori", b.label)
             for b in r.sectors], None, tr("Settori (GICS)"))

        notes = ["<h3>" + tr("Note sui dati") + "</h3><ul>"]
        notes.append("<li>" + tr("Cassa, derivati e partite tecniche: <b>{importo}</b>",
                                 importo=_money(r.non_security_exposure, cur)) + "</li>")
        notes.append("<li>" + tr("Esposizione non classificata per paese: <b>{importo}</b>",
                                 importo=_money(r.unclassified_country, cur)) + "</li>")
        senza_settore = max(0.0, r.unclassified_sector - obblig)
        if obblig:
            notes.append("<li>" + tr("Esposizione senza settore dichiarato: <b>{importo}</b>; "
                                     "in più <b>{obbligazioni}</b> in obbligazioni, per le "
                                     "quali il settore GICS non esiste",
                                     importo=_money(senza_settore, cur),
                                     obbligazioni=_money(obblig, cur)) + "</li>")
        else:
            notes.append("<li>" + tr("Esposizione senza settore dichiarato: <b>{importo}</b>",
                                     importo=_money(senza_settore, cur)) + "</li>")
        if r.unknown_type_exposure:
            notes.append("<li>" + tr("Titoli con tipo non dichiarato dalla fonte: "
                                     "<b>{importo}</b>",
                                     importo=_money(r.unknown_type_exposure, cur)) + "</li>")
        notes.append("<li>" + tr("Le percentuali sono calcolate sul valore <b>totale</b> del "
                                 "portafoglio e non sono normalizzate a 100%.") + "</li></ul>")
        self.dash_notes.setHtml("".join(notes))

    def _fill_alerts(self, ctl) -> None:
        from html import escape
        from app.analytics.controllo import NOMI_PRIORITA, dettaglio_tradotto
        from app.gui.aiuto_online import collegamento_segnala
        self._avvisi_dashboard = list(ctl.avvisi)
        if not ctl.avvisi:
            self.dash_alerts.setHtml("<p style='color:#166534'><b>" + tr("Nessun avviso.")
                                     + "</b></p>")
            return
        h = []
        for numero, a in enumerate(ctl.avvisi):
            col = _PRIO_COL[int(a.priorita)]
            # dalla 1.14.0: solo accanto ai guasti di una fonte automatica
            segnala = (" &nbsp;" + collegamento_segnala(numero)
                       if getattr(a, "guasto", None) is not None and a.isin else "")
            h.append(f"<p style='margin:0 0 6px 0'><span style='color:{col}'><b>"
                     f"[{tr_testo(NOMI_PRIORITA[a.priorita])}]</b></span> "
                     f"<b>{escape(tr_testo(a.titolo))}</b>{segnala}"
                     + (f"<br><span style='color:#334155'>{escape(dettaglio_tradotto(a))}</span>"
                        if a.dettaglio else "") + "</p>")
        self.dash_alerts.setHtml("".join(h))

    def _fill_companies(self) -> None:
        if self.result is None:
            return
        r = self.result
        by_company = self.cmp_mode.currentIndex() == 0
        rows = []
        source = r.companies if by_company else r.securities
        for i, c in enumerate(source, start=1):
            if by_company:
                tickers = ", ".join(c.tickers)
                isins = ", ".join(c.isins)
            else:
                tickers = c.ticker or ""
                isins = c.security_isin or ""
            etfs = ", ".join(sorted({x.etf_isin for x in c.contributions}))
            rows.append([i, c.name, tickers, isins,
                         paese_it(c.country), settore_it(c.sector),
                         c.exposure, company_weight(r, c.exposure),
                         len({x.etf_isin for x in c.contributions}), etfs])
        self.cmp_model.set_rows(rows)
        _limita_colonne(self.cmp_view, 200)
        self.cmp_parte.setText(self._testo_parte_azionaria())
        if by_company:
            items = [(c.name, c.exposure, company_weight(r, c.exposure), "aziende", str(c.key))
                     for c in source]
        else:
            # vista per titolo: il clic apre i contributi della societa' del titolo
            soc = {id(s): c for c in r.companies for s in c.securities}
            items = [(c.name, c.exposure, company_weight(r, c.exposure), "aziende",
                      str(soc[id(c)].key) if id(c) in soc else None) for c in source]
        self._imposta_grafico(self.cmp_chart, items, 20,
                              tr("Top 20 per esposizione (la tabella resta completa) - clic: "
                                 "ETF che la contengono"))

    def _testo_parte_azionaria(self) -> str:
        r = self.result
        if r is None or getattr(r, "bond_value", 0.0) <= 0:
            return ""
        return ("<i>" + tr("Questa scheda riguarda la <b>parte azionaria</b> del portafoglio "
                           "({azioni} su {totale}). Gli ETF obbligazionari ({obbligazioni}) sono "
                           "nella scheda <b>Obbligazioni</b>.",
                           azioni=_money(r.equity_value, r.currency),
                           totale=_money(r.portfolio_value, r.currency),
                           obbligazioni=_money(r.bond_value, r.currency)) + "</i>")

    def _confronto(self, dimensione: str):
        """Confronto con l'emittente, o None se non è stato ancora chiesto."""
        try:
            if not getattr(self.service, "ripartizioni", None):
                return None
            return self.service.confronto_emittente(dimensione)
        except Exception:                            # noqa: BLE001
            return None

    @staticmethod
    def _testo_confronto(conf) -> str:
        """Riga che spiega cosa c'è nelle tre colonne di destra."""
        if conf is None:
            return ("<i>" + tr("Colonne «Emittente» vuote: premi <b>Aggiorna dati</b> per "
                               "scaricare anche le ripartizioni pubblicate dagli emittenti.")
                    + "</i>")
        if not conf.disponibile:
            return ("<i>" + tr("Nessuna ripartizione confrontabile con il fondo disponibile. "
                               "La scheda Dati ufficiali mostra eventuali ripartizioni "
                               "dell'indice con la loro data; non vengono usate come "
                               "esposizioni del fondo.") + "</i>")
        pezzi = [tr("Confronto su <b>{quota}</b> del capitale",
                    quota=percentuale(conf.copertura, 1))]
        if conf.data_min:
            quando = (data(conf.data_min) if conf.data_min == conf.data_max
                      else f"{data(conf.data_min)} - {data(conf.data_max)}")
            pezzi.append(tr("dati dell'emittente al <b>{data}</b>", data=quando))
        pezzi.append(tr("scarto massimo <b>{scarto}</b> punti",
                        scarto=numero(conf.scarto_massimo, 3, segno=True)))
        if not conf.completo:
            pezzi.append(tr("<b>elenco parziale</b> (l'emittente pubblica solo le "
                            "prime voci)"))
        testo = ". ".join(_maiuscola(p) for p in pezzi) + "."
        if conf.note:
            testo += " " + " ".join(tr_testo(n) for n in conf.note[:2])
        return testo

    @staticmethod
    def _quota_classificata(buckets, esposizione: float) -> float:
        """Percentuale sui soli titoli classificati (denominatore dell'emittente)."""
        noto = sum(b.exposure for b in buckets
                   if b.label not in (UNCLASSIFIED, BOND_NO_SECTOR))
        return 100.0 * esposizione / noto if noto else 0.0

    def _righe_ripartizione(self, dimensione: str) -> list[list]:
        """Righe delle tabelle Paesi/Settori, con le righe che portano al 100%.

        Dalla 1.6.0, dopo le voci (compreso "Non classificato") ci sono le righe
        speciali: liquidità e derivati (non applicabile), quota non elencata nei
        file, ETF non scomponibili (non disponibile), parte obbligazionaria. Tutte
        insieme sommano al valore totale del portafoglio.
        """
        from app.analytics.contributi import righe_riconciliazione
        r = self.result
        traduci = paese_it if dimensione == "paesi" else settore_it
        voci = r.countries if dimensione == "paesi" else r.sectors
        conf = self._confronto(dimensione)
        emit = {v.etichetta: v for v in (conf.voci if conf else [])}
        rows = [[traduci(b.label), b.pct_of(r.portfolio_value), b.exposure,
                 self._quota_classificata(voci, b.exposure)
                 if b.label not in (UNCLASSIFIED, BOND_NO_SECTOR) else 0.0,
                 emit[b.label].emittente if b.label in emit else None,
                 emit[b.label].programma if b.label in emit else None,
                 emit[b.label].differenza if b.label in emit else None,
                 r.pct_azionaria(b.exposure) if hasattr(r, "pct_azionaria") else None,
                 b.label, "voce"]
                for b in voci]
        tot = r.portfolio_value or 0.0
        for etichetta, valore in righe_riconciliazione(r):
            rows.append([etichetta, 100.0 * valore / tot if tot else 0.0, valore, None, None,
                         None, None, None, etichetta, "speciale"])
        return rows

    def _fill_countries(self) -> None:
        r = self.result
        conf = self._confronto("paesi")
        rows = self._righe_ripartizione("paesi")
        self.ctry_nota.setText(self._testo_confronto(conf)
                               + ("<br>" + self._testo_parte_azionaria()
                                  if self._testo_parte_azionaria() else "")
                               + "<br>" + self._testo_riconciliazione(rows))
        self.ctry_model.set_rows(rows)
        _limita_colonne(self.ctry_view)
        self._imposta_grafico(
            self.ctry_chart,
            [(x[0], x[2], x[1], "speciale" if x[9] == "speciale" else "paesi", x[8])
             for x in rows], 20,
            tr("Distribuzione geografica (dalle holdings, non dal domicilio dell'ETF) - "
               "clic su una barra: ETF che la formano"))

    def _fill_sectors(self) -> None:
        r = self.result
        conf = self._confronto("settori")
        rows = self._righe_ripartizione("settori")
        self.sect_nota.setText(self._testo_confronto(conf)
                               + ("<br>" + self._testo_parte_azionaria()
                                  if self._testo_parte_azionaria() else "")
                               + "<br>" + self._testo_riconciliazione(rows))
        self.sect_model.set_rows(rows)
        _limita_colonne(self.sect_view)
        self._imposta_grafico(
            self.sect_chart,
            [(x[0], x[2], x[1], "speciale" if x[9] == "speciale" else "settori", x[8])
             for x in rows], None,
            tr("Distribuzione settoriale (GICS a 11 settori) - clic su una barra: ETF che la "
               "formano"))

    def _testo_riconciliazione(self, rows) -> str:
        r = self.result
        tot = sum(x[2] for x in rows)
        return ("<i>" + tr("Le righe della tabella sommano a {somma} su {totale} ({quota}).",
                           somma=_money(tot, r.currency),
                           totale=_money(r.portfolio_value, r.currency),
                           quota=percentuale(100.0 * tot / r.portfolio_value, 2)
                           if r.portfolio_value else "-")
                + " "
                + tr("Righe grigie: «Liquidità e derivati» (paese e settore non applicabili), "
                     "«Quota non elencata» (parte del fondo non pubblicata nel file), «ETF non "
                     "scomponibili» (sintetici, ibridi o senza dati: esposizione non "
                     "disponibile). «Non classificato» è invece un titolo vero senza paese o "
                     "settore dichiarato.") + "</i>")

    def _fill_bonds(self) -> None:
        """Scheda Obbligazioni (dalla 1.4.0)."""
        from html import escape
        from app.analytics.normalization import categoria_obbligazionaria_it
        r = self.result
        b = getattr(r, "bond", None) if r is not None else None
        cur = r.currency if r is not None else "EUR"
        tot = r.portfolio_value if r is not None else 0.0
        if b is None or not b.presente:
            self.bond_head.setText(
                "<p>" + tr("<b>Nessun ETF obbligazionario nel portafoglio.</b> Quando ne "
                           "aggiungi uno (classe dichiarata dall'emittente: reddito fisso / "
                           "obbligazionario), qui trovi paesi, tipo di emittente, scadenze, "
                           "rating e valute delle obbligazioni che contiene, separati dalla "
                           "parte azionaria.") + "</p>")
            for grafico, modello, _v, nota in self.bond_views.values():
                grafico.set_data([], cur, "", empty_text=tr("Nessun ETF obbligazionario."))
                modello.set_rows([])
                nota.setText("")
            self.bond_sec_model.set_rows([])
            self.bond_etf_model.set_rows([])
            self.bond_note.setText("")
            return
        quota = 100.0 * b.valore / tot if tot else 0.0
        pezzi = [tr("<b>Parte obbligazionaria: {valore}</b> ({quota} del portafoglio), in {n} "
                    "ETF; scomposti nei singoli titoli {analizzato}.",
                    valore=_money(b.valore, cur), quota=percentuale(quota, 1), n=len(b.etf),
                    analizzato=_money(b.valore_analizzato, cur))]
        cifre = []
        if b.duration_media is not None:
            cifre.append(tr("duration media <b>{anni} anni</b> (dichiarata dagli emittenti, "
                            "copertura {copertura})", anni=numero(b.duration_media, 2),
                            copertura=percentuale(b.copertura_duration, 0)))
        if b.rendimento_medio is not None:
            cifre.append(tr("rendimento medio <b>{rendimento}</b> (dichiarato, copertura "
                            "{copertura})", rendimento=percentuale(b.rendimento_medio, 2),
                            copertura=percentuale(b.copertura_rendimento, 0)))
        if b.vita_residua_media is not None:
            cifre.append(tr("vita residua media <b>{anni} anni</b> (calcolata dalle scadenze, "
                            "copertura {copertura})", anni=numero(b.vita_residua_media, 1),
                            copertura=percentuale(b.copertura_vita, 0)))
        if b.cedola_media is not None:
            cifre.append(tr("cedola media <b>{cedola}</b> (calcolata, copertura {copertura})",
                            cedola=percentuale(b.cedola_media, 2),
                            copertura=percentuale(b.copertura_cedola, 0)))
        ig = b.investment_grade
        if ig is not None:
            cifre.append(tr("investment grade <b>{quota}</b> delle obbligazioni con rating "
                            "(rating noto per il {copertura})", quota=percentuale(ig, 1),
                            copertura=percentuale(b.copertura_rating, 0)))
        if cifre:
            pezzi.append("<br>" + "; ".join(cifre) + ".")
        self.bond_head.setText("".join(pezzi))
        def riempi(chiave, voci, traduci, titolo):
            grafico, modello, _vista, nota = self.bond_views[chiave]
            righe = [[traduci(v.etichetta) or v.etichetta, b.quota_titoli(v.esposizione),
                      100.0 * v.esposizione / tot if tot else 0.0, v.esposizione]
                     for v in voci]
            modello.set_rows(righe)
            # etichette in italiano: le traduce il grafico (vedi charts.py)
            grafico.set_data(top_n_with_other([(x[0], x[3], x[1]) for x in righe], 20),
                             cur, tr("{titolo} (% delle obbligazioni)", titolo=titolo),
                             empty_text=tr("Dato non pubblicato dagli emittenti."))
            return nota
        riempi("paesi", b.paesi, paese_it, tr("Paese dell'emittente")).setText(
            "<i>" + tr("Paese di rischio dell'emittente come lo pubblica l'emittente dell'ETF; "
                       "«Sovranazionale» = BEI, Unione europea, Banca mondiale e simili. "
                       "Copertura {copertura}.", copertura=percentuale(b.copertura_paese, 1))
            + "</i>")
        riempi("categorie", b.categorie, categoria_obbligazionaria_it,
               tr("Tipo di emittente")).setText(
            "<i>" + tr("Chi ha emesso le obbligazioni, dalla classificazione pubblicata dagli "
                       "emittenti degli ETF. Copertura {copertura}.",
                       copertura=percentuale(b.copertura_categoria, 1)) + "</i>")
        riempi("scadenze", b.scadenze, str, tr("Vita residua")).setText(
            "<i>" + tr("Anni che mancano alla scadenza, dalla data delle posizioni. Le fasce non "
                       "dicono quanto è sensibile ai tassi il portafoglio: per quello conta la "
                       "duration (nell'intestazione).") + "</i>")
        riempi("rating", b.rating, str, tr("Classe di rating")).setText(
            "<i>" + escape(" ".join(tr_testo(n) for n in b.note[:1])
                           or tr("Rating come lo pubblicano gli emittenti per ogni titolo; "
                                 "«Rating non pubblicato» = la fonte non lo scrive."))
            + " " + tr("Rating noto per il {quota} delle obbligazioni.",
                       quota=percentuale(b.copertura_rating, 1)) + "</i>")
        riempi("valute", b.valute, str, tr("Valuta")).setText(
            "<i>" + tr("Valuta di emissione dei titoli. Alcuni ETF coprono il rischio di cambio "
                       "con contratti a termine (righe di derivati, fuori da questa tabella).")
            + "</i>")
        righe = []
        for i, t in enumerate(b.titoli, start=1):
            righe.append([i, t.nome, t.isin or "", paese_it(t.paese) if t.paese else "",
                          categoria_obbligazionaria_it(t.categoria) if t.categoria else "",
                          t.cedola, t.scadenza, t.rating or "", t.valuta or "", t.esposizione,
                          100.0 * t.esposizione / tot if tot else 0.0,
                          ", ".join(sorted({c.etf_isin for c in t.contributi}))])
        self.bond_sec_model.set_rows(righe)
        _limita_colonne(self.bond_sec_view, 260)
        self.bond_etf_model.set_rows(b.etf)
        _limita_colonne(self.bond_etf_view)
        note = [tr("Liquidità e derivati negli ETF obbligazionari: {importo}.",
                   importo=_money(b.esposizione_non_titoli, cur))]
        if b.esposizione_altro:
            note.append(tr("Altri strumenti (azioni, fondi) negli ETF obbligazionari: "
                           "{importo}.", importo=_money(b.esposizione_altro, cur)))
        if b.esposizione_completata:
            note.append(tr("Obbligazioni con almeno un dato preso da altri emittenti (per "
                           "ISIN): {importo}.", importo=_money(b.esposizione_completata, cur)))
        note += [tr_testo(n) for n in b.note[1:]]
        self.bond_note.setText("<i>" + " ".join(escape(n) for n in note) + "</i>")

    # ------------------------------------------------------ dettaglio ETF
    def _dettaglio_da_portafoglio(self, index) -> None:
        # Importo e Quote (le sole colonne modificabili): si modifica la cella.
        # Prima si confrontava il titolo della colonna, che cambia con la lingua.
        if index.isValid() and index.flags() & Qt.ItemFlag.ItemIsEditable:
            self.pf_view.edit(index)
            return
        row = self._riga_pf(index)
        if not row:
            return
        # Il primo clic del doppio clic, se era sul nome, ha gia' aperto il
        # dettaglio: non si apre una seconda volta.
        import time
        if self._ultimo_link is not None:
            isin_link, quando = self._ultimo_link
            soglia = QApplication.doubleClickInterval() / 1000.0 + 0.25
            if isin_link == row[0] and time.monotonic() - quando < soglia:
                return
        self.on_dettaglio_etf(row[0])

    def _dettaglio_da_link(self, index) -> None:
        """Clic sul nome dell'ETF nella tabella Portafoglio."""
        import time
        row = self._riga_pf(index)
        if not row:
            return
        self._ultimo_link = (row[0], time.monotonic())
        self.on_dettaglio_etf(row[0])

    def _dettaglio_da_obbligazioni(self, index) -> None:
        e = self.bond_etf_model.object_at(index.row()) if index.isValid() else None
        if e is not None:
            self.on_dettaglio_etf(e.isin)

    def eventFilter(self, obj, ev):  # noqa: N802
        """Invio sulla tabella Portafoglio apre il dettaglio della riga corrente."""
        from PySide6.QtCore import QEvent
        if (obj is getattr(self, "pf_view", None) and ev.type() == QEvent.Type.KeyPress
                and ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and self.pf_view.state() != QAbstractItemView.State.EditingState):
            row = self._riga_pf(self.pf_view.currentIndex())
            if row:
                self.on_dettaglio_etf(row[0])
                return True
        return super().eventFilter(obj, ev)

    def _menu_portafoglio(self, pos) -> None:
        from PySide6.QtWidgets import QMenu
        indice = self.pf_view.indexAt(pos)
        row = self._riga_pf(indice)
        menu = QMenu(self)
        if row:
            isin = row[0]
            menu.addAction(tr("Dettagli di {isin}", isin=isin),
                           lambda: self.on_dettaglio_etf(isin))
            menu.addAction(tr("Modifica..."), lambda: self.on_modifica(isin))
            menu.addAction(tr("Confronta con altri ETF..."), lambda: self.on_confronta([isin]))
            menu.addSeparator()
            menu.addAction(tr("Import manuale..."), self.on_manual_import)
            menu.addAction(tr("Rimuovi"), self.on_remove)
        else:
            menu.addAction(tr("Aggiungi ETF"), self.on_add)
        menu.exec(self.pf_view.viewport().mapToGlobal(pos))

    def on_dettaglio_etf(self, isin: str | None = None) -> None:
        """Dettaglio del singolo ETF: una finestra per ETF, dati caricati in background.

        Dalla 1.6.0 la finestra non è più modale: si può continuare a usare il
        programma. Se il dettaglio di quell'ETF è già aperto, torna in primo
        piano invece di aprirne un secondo. Durante un aggiornamento la finestra
        si apre subito e si riempie appena il lavoro in corso finisce.
        """
        if not isin:
            row = self._riga_pf(self.pf_view.currentIndex())
            isin = row[0] if row else None
        if not isin:
            QMessageBox.information(self, tr("Dettagli"),
                                    tr("Seleziona un ETF nella tabella Portafoglio (oppure fai "
                                       "clic sul suo nome o doppio clic sulla sua riga)."))
            return
        isin = str(isin).strip().upper()
        from app.gui.scheda_etf_dialog import ETFDetailDialog
        d = self._dettagli.get(isin)
        if d is not None:
            try:
                d.isVisible()
            except RuntimeError:                         # finestra gia' distrutta
                d = None
        if d is not None:
            d.show()
            d.raise_()
            d.activateWindow()
            return
        d = ETFDetailDialog(None, self.service.portfolio.currency, self, isin=isin)
        d.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)   # dalla 1.7.0
        d.richiestaAggiornamento.connect(self._aggiorna_etf_da_dettaglio)
        d.finished.connect(lambda _r, i=isin: self._dettagli.pop(i, None))
        self._dettagli[isin] = d
        d.show()
        if self._busy:
            d.in_caricamento(tr("Operazione in corso: il dettaglio si carica appena termina."))
            self._dettagli_in_attesa.add(isin)
        else:
            self._carica_dettaglio(isin)

    def _carica_dettaglio(self, isin: str) -> None:
        d = self._dettagli.get(isin)
        if d is None:
            return
        richiesta = d.nuova_richiesta()
        d.in_caricamento()
        w = SchedaWorker(self.service, isin, richiesta)
        w.signals.pronta.connect(self._scheda_pronta)
        w.signals.errore.connect(self._scheda_errore)
        self.pool.start(w)

    def _scheda_pronta(self, isin: str, richiesta: int, scheda) -> None:
        d = self._dettagli.get(isin)
        if d is None:
            return
        try:
            if d.applica_risultato(isin, richiesta, scheda):
                d.imposta_occupato(self._busy)
        except RuntimeError:
            self._dettagli.pop(isin, None)

    def _scheda_errore(self, isin: str, richiesta: int, testo: str) -> None:
        d = self._dettagli.get(isin)
        if d is not None:
            try:
                d.applica_errore(isin, richiesta, testo)
            except RuntimeError:
                self._dettagli.pop(isin, None)

    def _ricarica_dettagli(self) -> None:
        """Dopo un aggiornamento o un'analisi le finestre aperte mostrano i dati nuovi."""
        posizioni = {p.isin.upper() for p in self.service.portfolio.positions}
        for isin in list(self._dettagli):
            if isin in posizioni or isin in getattr(self.service, "snapshots", {}):
                self._carica_dettaglio(isin)
        self._dettagli_in_attesa.clear()

    def _chiudi_dettagli_rimossi(self) -> None:
        posizioni = {p.isin.upper() for p in self.service.portfolio.positions}
        for isin, d in list(self._dettagli.items()):
            if isin not in posizioni:
                try:
                    d.close()
                except RuntimeError:
                    pass
                self._dettagli.pop(isin, None)

    def _aggiorna_etf_da_dettaglio(self, isin: str) -> None:
        if self._busy:
            self.status.showMessage(tr("Attendi la fine dell'operazione in corso."))
            return
        if self._offline_mode:
            self._offline_mode = False
        self._set_busy(True, tr("Aggiornamento di {isin} dalla fonte online...", isin=isin))
        self.progress.setRange(0, 0)
        d = self._dettagli.get(isin)
        if d is not None:
            d.in_caricamento(tr("Aggiornamento di {isin} dalla fonte online...", isin=isin))
        w = AggiornaETFWorker(self.service, isin)
        w.signals.finished.connect(self._etf_aggiornato)
        w.signals.failed.connect(lambda msg, i=isin: self._etf_non_aggiornato(i, msg))
        self.pool.start(w)

    def _etf_non_aggiornato(self, isin: str, msg: str) -> None:
        """Dalla 1.7.0 l'errore va nella finestra di dettaglio che l'ha chiesto:
        prima restava bloccata su "Aggiornamento dalla fonte online..."."""
        self._set_busy(False)
        if self._closing:
            return
        msg = tr_testo(msg)
        self.status.showMessage(tr("{isin}: aggiornamento non riuscito. {errore}", isin=isin,
                                   errore=msg)[:240])
        d = self._dettagli.get(isin)
        if _viva(d):
            d.errore(tr("Aggiornamento non riuscito: {errore} Restano i dati precedenti con la "
                        "loro data.", errore=msg))
        else:
            QMessageBox.warning(self, tr("Aggiornamento non riuscito"),
                                semplice(f"{isin}: {msg}"))

    def _etf_aggiornato(self, esito) -> None:
        self._set_busy(False)
        if self._closing:
            return
        self._refresh_portfolio_table()
        testo = f"{esito.isin}: {tr_testo(esito.message) or esito.status.value}"
        self.status.showMessage(testo[:240])
        d = self._dettagli.get(esito.isin)
        if esito.status in (FetchStatus.FAILED, FetchStatus.CACHED_STALE,
                            FetchStatus.SUSPECT, FetchStatus.NOT_SUPPORTED):
            # I dati non sono cambiati: niente nuova analisi, che ricaricando il
            # dettaglio cancellava subito questo messaggio (dalla 1.7.0).
            if _viva(d):
                d.errore(tr("Aggiornamento non riuscito: {errore} Restano i dati precedenti "
                            "con la loro data.", errore=tr_testo(esito.message)))
            return
        if self.service.portfolio.positions:
            self.on_analyse()
        else:
            self._ricarica_dettagli()

    # -------------------------------------------------- contributi (1.6.0)
    def mostra_contributi(self, dimensione: str, etichetta: str) -> None:
        """Quali ETF formano una voce (azienda, paese, settore o riga speciale)."""
        if self.result is None:
            QMessageBox.information(self, tr("Contributi degli ETF"),
                                    tr("Serve un'analisi: premi 'Aggiorna dati' o 'Analizza'."))
            return
        try:
            cat = self.service.contributi(dimensione, etichetta)
        except Exception as exc:                     # noqa: BLE001
            log.exception("Contributi di %s/%s non calcolati", dimensione, etichetta)
            QMessageBox.warning(self, tr("Contributi degli ETF"),
                                semplice(tr("Calcolo non riuscito: {errore}",
                                            errore=tr_testo(str(exc)))))
            return
        from app.gui.contributi_dialog import ContributiDialog
        if self.contributi_dialog is None:
            self.contributi_dialog = ContributiDialog(self.service.portfolio.currency, self,
                                                      apri_dettaglio=self.on_dettaglio_etf)
        self.contributi_dialog.mostra(cat, self.result.currency)
        self.contributi_dialog.show()
        self.contributi_dialog.raise_()
        self.contributi_dialog.activateWindow()

    def _imposta_grafico(self, grafico, voci, n: int | None, titolo: str, **kw) -> None:
        """Riempie un grafico ricordando a quale voce corrisponde ogni barra.

        voci: (etichetta, esposizione, percentuale, dimensione, chiave). Con n le
        voci oltre la n-esima vanno in "Altri (N)", ma le righe speciali
        (non classificato, liquidità, non scomponibile) restano sempre visibili.
        """
        from app.gui.charts import e_speciale
        voci = list(voci)
        normali = [x for x in voci if not e_speciale(x[0])]
        speciali = [x for x in voci if e_speciale(x[0])]
        if n is not None and len(normali) > n:
            resto = normali[n:]
            # etichetta in italiano (e_speciale la riconosce): la traduce il grafico
            normali = normali[:n] + [(N_("Altri ({n})").format(n=len(resto)),
                                      sum(x[1] for x in resto),
                                      sum(x[2] for x in resto), None, None)]
        finali = normali + speciali
        grafico.set_data([(x[0], x[1], x[2]) for x in finali],
                         self.result.currency if self.result else "EUR", titolo, **kw)
        grafico._chiavi = [(x[3], x[4]) for x in finali]
        if not getattr(grafico, "_collegato", False):
            grafico.barClicked.connect(lambda i, g=grafico: self._clic_grafico(g, i))
            grafico._collegato = True

    def _clic_grafico(self, grafico, i: int) -> None:
        chiavi = getattr(grafico, "_chiavi", [])
        if not 0 <= i < len(chiavi):
            return
        dimensione, chiave = chiavi[i]
        if dimensione is None:
            self.status.showMessage(tr("«Altri» somma le voci non mostrate una per una: "
                                       "l'elenco completo, con i contributi, è nella tabella."))
            return
        if dimensione == "etf":
            self.on_dettaglio_etf(chiave)
            return
        self.mostra_contributi(dimensione, chiave)

    def _contributi_da_tabella(self, dimensione: str, modello, indice) -> None:
        if not indice.isValid():
            return
        sorgente = indice
        if hasattr(indice.model(), "mapToSource"):
            sorgente = indice.model().mapToSource(indice)
        r = modello.object_at(sorgente.row())
        if r is None:
            return
        chiave, tipo = (r[8], r[9]) if len(r) > 9 else (r[0], "voce")
        self.mostra_contributi("speciale" if tipo == "speciale" else dimensione, chiave)

    # ----------------------------------------- filtri del portafoglio (1.6.0)
    def _applica_filtro_pf(self, chiave: str, colonna: int) -> None:
        combo = self.pf_filtri[chiave]
        valore = combo.currentData()
        if valore is None:
            self.pf_proxy.set_filtro(chiave, None)
        else:
            self.pf_proxy.set_filtro(
                chiave, lambda r, k=colonna, v=valore: r is not None and len(r) > k and r[k] == v)
        self._aggiorna_totale_pf()

    def _aggiorna_valori_filtri(self, righe) -> None:
        for chiave, colonna in (("emittente", 3), ("replica", 15), ("disponibilita", 16),
                                ("qualita", 17)):
            combo = self.pf_filtri[chiave]
            scelto = combo.currentData()
            # il dato della voce resta il valore della riga (in italiano), il
            # testo mostrato e' tradotto
            valori = sorted({r[colonna] for r in righe if len(r) > colonna and r[colonna]},
                            key=lambda v: tr_testo(str(v)))
            if scelto is not None and scelto not in valori:
                valori.append(scelto)
            combo.blockSignals(True)
            prima = combo.itemText(0)
            combo.clear()
            combo.addItem(prima, None)
            for v in valori:
                combo.addItem(tr_testo(str(v)), v)
            i = combo.findData(scelto) if scelto is not None else 0
            combo.setCurrentIndex(max(0, i))
            combo.blockSignals(False)

    # ------------------------------------------- confronto e catalogo (1.6.0)
    def on_confronta(self, preselezionati: list[str] | None = None) -> None:
        if len(self.service.portfolio.positions) < 2:
            QMessageBox.information(self, tr("Confronta ETF"),
                                    tr("Servono almeno due ETF nel portafoglio."))
            return
        if self._busy:
            self.status.showMessage(tr("Attendi la fine dell'operazione in corso."))
            return
        if not preselezionati:
            sel = []
            for i in self.pf_view.selectionModel().selectedRows():
                r = self._riga_pf(i)
                if r and r[0] not in sel:
                    sel.append(r[0])
            preselezionati = sel
        from app.gui.confronto_dialog import ConfrontoDialog
        # Dalla 1.7.0 una sola finestra di confronto, che si chiude da sola e
        # libera la memoria. Prima il riferimento si chiamava "_confronto" come
        # il metodo omonimo, che sostituiva: dopo il primo confronto ogni nuova
        # analisi si interrompeva a meta' (schede Paesi e Settori vuote).
        vecchia = self._dlg_confronto
        if _viva(vecchia):
            vecchia.close()
        d = ConfrontoDialog(self.service, self, preselezionati=preselezionati,
                            apri_dettaglio=self.on_dettaglio_etf)
        d.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._dlg_confronto = d
        d.show()

    def on_catalogo(self) -> None:
        from app.gui.catalogo_dialog import CatalogoDialog
        if self._catalogo is None:
            self._catalogo = CatalogoDialog(self.service, self.pool, self,
                                            aggiungi=self._aggiungi_da_catalogo)
        self._catalogo.ricarica()
        self._catalogo.show()
        self._catalogo.raise_()
        self._catalogo.activateWindow()

    def on_notizie(self) -> None:
        """Finestra Notizie ETF (dalla 1.7.0), non modale: una sola per sessione."""
        from app.gui.notizie_dialog import NotizieDialog
        if self._notizie is None:
            self._notizie = NotizieDialog(self.service, self,
                                          offline=lambda: bool(self._offline_mode))
            # dalla 1.8.0: il pulsante «Notizie ETF (N)» si azzera alla chiusura
            self._notizie.chiusa.connect(self._aggiorna_avviso_notizie)
            self._notizie.letta.connect(self._aggiorna_avviso_notizie)
        self._notizie.apri()

    # --------------------------------------- notizie in evidenza (dalla 1.8.0)
    def _aggiorna_avviso_notizie(self) -> tuple[int, int]:
        """Il pulsante «Notizie ETF» dice quante notizie NUOVE (uscite dopo l'ultima
        apertura della finestra) riguardano il portafoglio. Solo l'archivio locale."""
        n_etf = n_em = 0
        if self._has_store() and self.service.portfolio.positions:
            try:
                from app.gui.notizie_dialog import conta_notizie_in_evidenza
                n_etf, n_em = conta_notizie_in_evidenza(self.service)
            except Exception as exc:                 # noqa: BLE001
                log.debug("Notizie in evidenza non contate: %s", exc)
        n = n_etf + n_em
        if not hasattr(self, "_tip_notizie"):
            self._tip_notizie = self.act_notizie.toolTip()
        if n:
            self.act_notizie.setText(tr("Notizie ETF ({n})", n=n))
            parti = []
            if n_etf:
                parti.append(tr("{n} su ETF del tuo portafoglio", n=n_etf))
            if n_em:
                parti.append(tr("{n} sui loro emittenti", n=n_em))
            self.act_notizie.setToolTip(
                trn(n, "{n} notizia nuova riguarda il tuo portafoglio ({dettaglio}).",
                    "{n} notizie nuove riguardano il tuo portafoglio ({dettaglio}).",
                    dettaglio=", ".join(parti)) + f" {self._tip_notizie}")
        else:
            self.act_notizie.setText(tr("Notizie ETF"))
            self.act_notizie.setToolTip(self._tip_notizie)
        for barra in getattr(self, "barre_azioni", []):
            w = barra.widgetForAction(self.act_notizie)
            if w is not None:
                f = w.font()
                f.setBold(bool(n))
                w.setFont(f)
        return n_etf, n_em

    def _leggi_notizie_in_sottofondo(self) -> None:
        """Dopo "Aggiorna dati" (online) rilegge le fonti delle notizie, se non
        lette nelle ultime 2 ore (impostazione attiva per default)."""
        from app.config import SETTINGS as _S
        if not getattr(_S, "notizie_con_aggiornamento", True) or self._offline_mode:
            return
        if self._notizie is not None and self._notizie.isVisible():
            return                      # la finestra aperta legge le fonti da sé
        from app.gui.notizie_dialog import LetturaInSottofondo
        if getattr(self, "_lettura_notizie", None) is None:
            self._lettura_notizie = LetturaInSottofondo(self)
            self._lettura_notizie.finita.connect(self._notizie_lette_in_sottofondo)
        self._lettura_notizie.avvia(annullato=lambda: bool(self._closing))

    def _notizie_lette_in_sottofondo(self, esito) -> None:
        if self._closing:
            return
        n_etf, n_em = self._aggiorna_avviso_notizie()
        if esito is not None and esito.nuove and (n_etf or n_em) and not self._busy:
            n = n_etf + n_em
            self.status.showMessage(
                trn(n, "{n} notizia nuova riguarda il tuo portafoglio: pulsante «Notizie ETF» "
                       "(Ctrl+Maiusc+N).",
                    "{n} notizie nuove riguardano il tuo portafoglio: pulsante «Notizie ETF» "
                    "(Ctrl+Maiusc+N)."))
        if self._notizie is not None and self._notizie.isVisible():
            self._notizie.ricarica()

    def _aggiungi_da_catalogo(self, isin: str, importo_eur: float) -> None:
        if self._busy:
            self.status.showMessage(tr("Attendi la fine dell'operazione in corso."))
            return
        self.service.add_position(isin, importo_eur, None)
        self._autosave()
        self._refresh_portfolio_table()
        self.status.showMessage(tr("{isin} aggiunto al portafoglio. Premi Aggiorna dati.",
                                   isin=isin))

    def _fill_sources(self) -> None:
        from app.analytics.composizione import DESCRIZIONI, tipo_composizione
        r = self.result
        try:
            qualita = {k: v.etichetta for k, v in self.service.qualita_per_etf().items()}
        except Exception:                            # noqa: BLE001
            qualita = {}
        rows = []
        for e in r.etfs:
            tipo = DESCRIZIONI[tipo_composizione(e.basket_kind)]
            rows.append([e.name, e.isin, e.provider or "-", e.method or "-",
                         e.holdings_date, e.download_timestamp, e.n_holdings,
                         # un ETF obbligazionario non ha aziende: "-" e non 0%
                         e.sum_weights, (None if e.classe == "obbligazionario"
                                         else e.coverage_company),
                         (tr_testo(_STATUS_TEXT.get(e.status, e.status.value))
                          if e.lookthrough_reliable
                          else tr("Escluso dal look-through — vedi Qualità dati")),
                         e.source_url or "-",
                         getattr(e, "checked_at", None),
                         f"{tipo.lettera} - {tr_testo(tipo.etichetta)}" if e.n_holdings
                         else tr("nessuna"),
                         tr_testo(qualita.get(e.isin, ""))])
        self.src_model.set_rows(rows)
        _limita_colonne(self.src_view)

    def _fill_quality(self) -> None:
        from html import escape
        r = self.result
        cur = r.currency
        h = ["<h2>" + tr("Qualità dei dati") + "</h2>"]
        h.append("<p>" + tr("Il programma preferisce dichiarare un dato mancante piuttosto "
                            "che stimarlo. Tutto ciò che non è stato classificato resta "
                            "visibile come <i>Non classificato</i>.") + "</p>")
        b = getattr(r, "bond", None)
        con_obb = b is not None and getattr(b, "presente", False)
        h.append("<h3>" + (tr("Copertura della parte azionaria") if con_obb
                           else tr("Copertura")) + "</h3><ul>")
        h.append("<li>" + tr("Aziende: <b>{quota}</b>",
                             quota=percentuale(r.coverage_company, 2)) + "</li>")
        h.append("<li>" + tr("Paesi: <b>{quota}</b>",
                             quota=percentuale(r.coverage_country, 2)) + "</li>")
        h.append("<li>" + tr("Settori: <b>{quota}</b>",
                             quota=percentuale(r.coverage_sector, 2)) + "</li></ul>")
        if con_obb:
            h.append("<h3>" + tr("Copertura della parte obbligazionaria") + "</h3><p>"
                     + tr("Quota delle obbligazioni (esclusi liquidità e derivati) per cui "
                          "l'emittente dell'ETF, o un altro emittente per lo stesso ISIN, "
                          "pubblica il dato:") + "</p><ul>")
            for voce, quota in ((N_("Paese dell'emittente: <b>{quota}</b>"), b.copertura_paese),
                                (N_("Tipo di emittente: <b>{quota}</b>"), b.copertura_categoria),
                                (N_("Scadenza: <b>{quota}</b>"), b.copertura_vita),
                                (N_("Cedola: <b>{quota}</b>"), b.copertura_cedola),
                                (N_("Rating: <b>{quota}</b>"), b.copertura_rating)):
                h.append("<li>" + tr(voce, quota=percentuale(quota, 2)) + "</li>")
            h.append("<li>" + tr("Duration e rendimento dichiarati dall'emittente: "
                                 "<b>{quota}</b> della parte obbligazionaria",
                                 quota=percentuale(b.copertura_duration, 2)) + "</li></ul>")
            if b.esposizione_completata:
                h.append("<p>" + tr("Obbligazioni con almeno un dato ripreso da altri emittenti "
                                    "(per ISIN): <b>{importo}</b>.",
                                    importo=_money(b.esposizione_completata, cur)) + "</p>")
        # Dalla 1.6.0: livelli di qualita' e natura della composizione, con i criteri.
        from app.analytics.composizione import (
            CRITERI_QUALITA, DESCRIZIONI, ETICHETTE_QUALITA, tipo_composizione,
        )
        try:
            giudizi = self.service.qualita_per_etf()
        except Exception:                            # noqa: BLE001
            giudizi = {}
        h.append("<h3>" + tr("Come si giudica la qualità") + "</h3><ul>")
        h += [f"<li><b>{tr_testo(a)}</b>: {tr_testo(b)}</li>" for a, b in CRITERI_QUALITA]
        h.append("</ul><p>" + tr(
            "Livelli, dal migliore: {livelli}. «Non classificato» (titolo senza paese o "
            "settore), «non applicabile» (liquidità, obbligazioni senza settore GICS), «non "
            "disponibile» (ETF non scomponibile) e «Altri» (voci raggruppate solo nei grafici) "
            "sono cose diverse e restano distinte.",
            livelli=", ".join(f"<i>{tr_testo(t)}</i>" for t in ETICHETTE_QUALITA.values()))
            + "</p>")
        intestazioni = ("ISIN", "ETF", tr("Tipo"), tr("Freschezza"), tr("Età"), tr("Somma pesi"),
                        tr("Look-through"), tr("Composizione"), tr("Qualità"), tr("Avvisi"))
        h.append("<h3>" + tr("Per ETF") + "</h3><table border='1' cellspacing='0' "
                 "cellpadding='4' width='100%'><tr>"
                 + "".join(f"<th>{t}</th>" for t in intestazioni) + "</tr>")
        # Dalla 1.3.3 la colonna Freschezza mostra lo stesso stato della Dashboard e
        # della tabella Portafoglio (prima un'etichetta basata solo sull'eta', che
        # ignorava per esempio il controllo delle ultime 24 ore).
        from app.analytics.controllo import valuta_etf
        off = getattr(self.service, "last_refresh_offline", False)
        nd = tr("n.d.")
        for e in r.etfs:
            st = valuta_etf(e, offline=off)
            colour = _LIV_FG.get(st.livello.value, "#334155")
            warn = "<br>".join(f"- {escape(tr_testo(w))}" for w in e.warnings) or "-"
            if e.message:
                warn = f"<i>{escape(tr_testo(e.message))}</i><br>" + warn
            tipo = escape(tr_testo(self._tipo_etf(e.isin))) or nd
            if getattr(e, "classe_fonte", ""):
                tipo += "<br><i>" + escape(tr_testo(e.classe_fonte)) + "</i>"
            affidabile = tr("sì") if e.lookthrough_reliable else "<b>" + tr("NO") + "</b>"
            composizione = (tr_testo(DESCRIZIONI[tipo_composizione(e.basket_kind)].etichetta)
                            if e.n_holdings else "-")
            if e.isin in giudizi:
                qualita = (tr_testo(giudizi[e.isin].etichetta) + "<br><small>"
                           + "; ".join(escape(tr_testo(m)) for m in giudizi[e.isin].motivi)
                           + "</small>")
            else:
                qualita = "-"
            h.append(
                f"<tr><td>{escape(e.isin)}</td><td>{escape(e.name or '')}</td>"
                f"<td>{tipo}</td>"
                f"<td style='color:{colour}'><b>{tr_testo(st.etichetta)}</b></td>"
                f"<td align='right'>{e.age_days if e.age_days is not None else nd}</td>"
                f"<td align='right'>{percentuale(e.sum_weights, 2)}</td>"
                f"<td>{affidabile} ({e.basket_kind.value})</td>"
                f"<td>{composizione}</td>"
                f"<td>{qualita}</td>"
                f"<td>{warn}</td></tr>")
        h.append("</table>")
        if r.warnings:
            h.append("<h3>" + tr("Avvisi di portafoglio") + "</h3><ul>")
            for w in r.warnings:
                h.append(f"<li>{escape(tr_testo(w))}</li>")
            h.append("</ul>")
        h.append("<h3>" + tr("Voci non riconducibili a titoli") + "</h3><p>"
                 + tr("Cassa, derivati e partite tecniche: <b>{importo}</b>",
                      importo=_money(r.non_security_exposure, cur)) + "</p>")

        # Dati ricostruiti: vanno detti, non nascosti fra gli avvisi.
        tot = r.portfolio_value or 0.0
        dc, ds = r.derived_country_exposure, r.derived_sector_exposure
        h.append("<h3>" + tr("Dati ricostruiti da altre fonti") + "</h3>")
        if dc or ds:
            h.append(
                "<p>" + tr("Alcuni emittenti non pubblicano il paese o il settore riga per "
                           "riga (è il caso di UBS). Per quelle righe il dato non è stato "
                           "stimato: è stato preso, <b>abbinando per ISIN del titolo</b>, da "
                           "quanto dichiarano altri emittenti nei propri file di composizione. "
                           "Ogni ETF interessato ha una nota nella tabella qui sopra con i nomi "
                           "delle fonti usate.") + "</p><ul>")
            if tot:
                h.append("<li>" + tr("Paese ricostruito su <b>{importo}</b> ({quota} del "
                                     "portafoglio)", importo=_money(dc, cur),
                                     quota=percentuale(100.0 * dc / tot, 2)) + "</li>")
                h.append("<li>" + tr("Settore ricostruito su <b>{importo}</b> ({quota} del "
                                     "portafoglio)", importo=_money(ds, cur),
                                     quota=percentuale(100.0 * ds / tot, 2)) + "</li></ul>")
            else:
                h.append("<li>" + tr("Paese ricostruito su <b>{importo}</b>",
                                     importo=_money(dc, cur)) + "</li>")
                h.append("<li>" + tr("Settore ricostruito su <b>{importo}</b>",
                                     importo=_money(ds, cur)) + "</li></ul>")
        else:
            h.append("<p>" + tr("Nessuno: per ogni riga il paese e il settore sono quelli "
                                "dichiarati dall'emittente del fondo.") + "</p>")
        self.quality.setHtml("".join(h))

    # -------------------------------------------------------------- utility
    def _open_company_detail(self, index) -> None:
        if self.result is None:
            return
        src = self.cmp_proxy.mapToSource(index)
        row = self.cmp_model.object_at(src.row())
        if row is None:
            return
        rank = row[0] - 1
        source = (self.result.companies if self.cmp_mode.currentIndex() == 0
                  else self.result.securities)
        if 0 <= rank < len(source):
            obj = source[rank]
            if self.cmp_mode.currentIndex() == 1:
                from app.analytics.aggregation import CompanyExposure
                obj = CompanyExposure(key=obj.key, name=obj.name, country=obj.country,
                                      sector=obj.sector, exposure=obj.exposure,
                                      securities=[obj], contributions=obj.contributions)
            # Dalla 1.6.0: contributi completi per ETF (stesso calcolo di paesi e
            # settori) e finestra non modale, da cui si apre il dettaglio dell'ETF.
            cat = None
            try:
                from app.analytics.contributi import da_mappa
                q = {k: v.etichetta for k, v in self.service.qualita_per_etf().items()}
                per_etf: dict[str, float] = {}
                for x in obj.contributions:
                    per_etf[x.etf_isin] = per_etf.get(x.etf_isin, 0.0) + x.exposure
                cat = da_mappa(self.result, "aziende", str(obj.key), obj.name, per_etf,
                               qualita=q)
            except Exception:                        # noqa: BLE001
                log.exception("Contributi della società non calcolati")
            # Dalla 1.7.0 una sola finestra per volta (prima se ne apriva una
            # nuova a ogni doppio clic, e restavano tutte in memoria).
            if _viva(self._dlg_azienda):
                self._dlg_azienda.close()
            d = CompanyDetailDialog(obj, self.result.currency, self.result.portfolio_value,
                                    self, cat=cat, apri_dettaglio=self.on_dettaglio_etf)
            d.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self._dlg_azienda = d
            d.show()

    def _copy_source_url(self) -> None:
        idx = self.src_view.currentIndex()
        if not idx.isValid():
            return
        row = self.src_model.object_at(idx.row())
        if row and row[10]:
            QApplication.clipboard().setText(str(row[10]))
            self.status.showMessage(tr("URL della fonte copiato negli appunti."))

    def _open_raw_dir(self) -> None:
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        from app.config import percorso_reale           # posizione vera nell'app dello Store
        QDesktopServices.openUrl(QUrl.fromLocalFile(percorso_reale(ensure_dirs()["raw"])))

    def _conferma(self, titolo: str, testo: str, testo_si: str | None = None,
                  testo_no: str | None = None) -> bool:
        """Domanda Sì/No con pulsanti già tradotti (anche senza traduzioni di Qt)."""
        box = QMessageBox(QMessageBox.Icon.Question, titolo, testo, parent=self)
        si = box.addButton(testo_si or tr("Sì"), QMessageBox.ButtonRole.YesRole)
        no = box.addButton(testo_no or tr("No"), QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(no)
        box.exec()
        return box.clickedButton() is si

    def closeEvent(self, event):  # noqa: N802
        if self._chiuso:
            event.accept()
            return
        if self._busy:
            # Prima la finestra si rifiutava di chiudersi senza spiegare quanto
            # mancasse; e la 1.0.0, chiusa durante un aggiornamento, andava in
            # errore ("Signal source has been deleted"). Ora si chiede, si
            # interrompe al prossimo ETF e si chiude quando il lavoro in
            # background e' davvero finito.
            if not self._closing:
                if not self._conferma(
                        tr("Operazione in corso"),
                        tr("C'è un'operazione in corso. Interromperla e chiudere il "
                           "programma?") + "\n\n"
                        + tr("I dati già scaricati restano salvati.")):
                    event.ignore()
                    return
                self._closing = True
                if hasattr(self.service, "request_cancel"):
                    self.service.request_cancel()
                self.status.showMessage(tr("Interruzione in corso: il programma si chiude "
                                           "appena termina il download attuale..."))
            event.ignore()
            return
        # Dalla 1.7.0: un importo o un numero di quote che si sta scrivendo
        # nella cella si salva ADESSO, prima di chiudere (prima la modifica
        # arrivava dopo la chiusura e faceva partire un'analisi senza servizio).
        try:
            editor = QApplication.focusWidget()
            if editor is not None and self.pf_view.isAncestorOf(editor):
                self.pf_view.commitData(editor)
                self.pf_view.closeEditor(editor, QAbstractItemDelegate.EndEditHint.NoHint)
        except Exception:                            # noqa: BLE001
            pass
        self._chiuso = True
        self._autosave()
        self._salva_misure_portafoglio()
        self._salva_geometria()
        self.published_timer.stop()
        for finestra in (self._notizie, self._catalogo, self._dlg_confronto, self._dlg_guida,
                         self._dlg_azienda, self.contributi_dialog, self.avvisi_dialog,
                         *list(self._dettagli.values())):
            if _viva(finestra):
                try:
                    finestra.close()
                except Exception:                    # noqa: BLE001
                    pass
        # i lavori brevi ancora in corso (dettaglio di un ETF, simulazione)
        # finiscono prima che il database si chiuda
        try:
            self.pool.waitForDone(3000)
        except Exception:                            # noqa: BLE001
            pass
        try:
            self.service.close()
        except Exception:
            pass
        super().closeEvent(event)


def _installa_traduzioni_qt(app) -> bool:
    """Testi standard di Qt nella lingua dell'interfaccia (menu contestuali,
    finestre di sistema), e numeri e date dei campi di Qt alla stessa maniera.

    I pulsanti delle nostre finestre sono già tradotti: questo copre il resto
    (es. "Copia", "Seleziona tutto" nel menu del tasto destro). Qt è già in
    inglese; se il file di traduzione manca, il programma funziona comunque.
    """
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
    from app.i18n import lingua
    paesi = {"it": (QLocale.Language.Italian, QLocale.Country.Italy),
             "en": (QLocale.Language.English, QLocale.Country.UnitedKingdom),
             "fr": (QLocale.Language.French, QLocale.Country.France),
             "de": (QLocale.Language.German, QLocale.Country.Germany),
             "es": (QLocale.Language.Spanish, QLocale.Country.Spain)}
    loc = QLocale(*paesi.get(lingua(), paesi["it"]))
    QLocale.setDefault(loc)
    if lingua() == "en":
        return True
    cartelle = [QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)]
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cartelle += [str(Path(base) / "PySide6" / "translations"), str(Path(base) / "translations")]
    for cartella in cartelle:
        traduttore = QTranslator(app)
        if traduttore.load(loc, "qtbase", "_", cartella):
            app.installTranslator(traduttore)
            app._traduttore_qt = traduttore          # evita la garbage collection
            return True
    log.info("Traduzioni Qt (%s) non trovate: testi di sistema in inglese.", lingua())
    return False


def _installa_gestore_errori() -> None:
    """Dalla 1.7.0 un errore imprevisto finisce nel registro e in un messaggio
    comprensibile, invece di perdersi (o chiudere il programma senza dire nulla)."""
    precedente = sys.excepthook
    in_corso = {"attivo": False}

    def gestore(tipo, valore, tb):
        if issubclass(tipo, KeyboardInterrupt):
            precedente(tipo, valore, tb)
            return
        log.error("Errore imprevisto", exc_info=(tipo, valore, tb))
        if in_corso["attivo"] or QApplication.instance() is None:
            return
        in_corso["attivo"] = True
        try:
            from app.config import ensure_dirs as _cartelle
            registro = _cartelle().get("logs", "")
            QMessageBox.warning(
                None, tr("Errore imprevisto"),
                tr("Si è verificato un errore imprevisto. Il programma continua a funzionare; "
                   "se l'operazione non è andata a buon fine riprova.") + "\n\n"
                + tr("Dettaglio: {errore}",
                     errore=f"{tipo.__name__}: {tr_testo(str(valore))[:300]}") + "\n\n"
                + tr("Il dettaglio tecnico è nel registro del programma ({cartella}).",
                     cartella=registro))
        except Exception:                            # noqa: BLE001
            pass
        finally:
            in_corso["attivo"] = False

    sys.excepthook = gestore


def run_gui(argv: list[str] | None = None) -> int:
    setup_logging()
    app = QApplication(sys.argv[:1] + list(argv or []))
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    # Dalla 1.12.0 l'icona del programma vale per tutte le finestre (la principale, le
    # finestre secondarie, la barra delle applicazioni): prima l'aveva solo la scelta
    # della lingua, le altre mostravano l'icona generica.
    from app.gui.lingua_dialog import icona_programma
    app.setWindowIcon(icona_programma())
    # Dalla 1.9.0 la lingua si sceglie in Impostazioni (o è quella di Windows);
    # _installa_traduzioni_qt imposta anche numeri e date dei campi di Qt
    from app.i18n import inizializza
    inizializza()
    from app.gui import tema
    tema.applica(app)                 # Fusion + tavolozza e foglio di stile del programma
    # Dalla 1.12.0: la prima volta (o a ogni avvio, se l'utente lo ha chiesto) si sceglie
    # la lingua qui, prima delle traduzioni di Qt e della finestra principale: la scelta
    # vale subito, senza riavvio. Con ETFPA_LINGUA la finestra non compare, e nemmeno nel
    # riavvio che segue un cambio di lingua in Impostazioni (VARIABILE_RIAVVIO).
    import os
    from app.i18n import VARIABILE_RIAVVIO
    try:
        from app.gui.lingua_dialog import chiedi_lingua_all_avvio
        chiedi_lingua_all_avvio()
    except Exception:                                # noqa: BLE001
        log.warning("Scelta della lingua all'avvio non riuscita", exc_info=True)
    finally:
        # vale solo per questo avvio: non passa ai programmi aperti da qui
        os.environ.pop(VARIABILE_RIAVVIO, None)
    _installa_traduzioni_qt(app)
    _installa_gestore_errori()
    try:
        from app.gui.dialogs import load_persisted_settings
        load_persisted_settings()
    except Exception as exc:                         # noqa: BLE001
        log.warning("Impostazioni salvate non lette: %s", exc)
    try:
        service = AppService()
    except Exception as exc:                         # noqa: BLE001
        log.exception("Avvio non riuscito")
        QMessageBox.critical(
            None, tr("{app} - avvio non riuscito", app=NOME_PROGRAMMA),
            semplice(
                tr("Il programma non riesce ad aprire i suoi dati.") + "\n\n"
                + tr("Succede di solito se è già aperto (anche in un'altra finestra) o se la "
                     "cartella dei dati non è scrivibile. Chiudi le altre copie e riprova.")
                + "\n\n" + tr("Dettaglio: {errore}", errore=tr_testo(str(exc)))))
        return 1
    win = MainWindow(service)
    win.show()
    # dalla 1.14.0: avviso di versione nuova, una volta al giorno, in sottofondo
    win.avvia_controllo_aggiornamenti()
    esito = app.exec()
    if getattr(app, "_riavvia", False):
        _riavvia_programma()
    return esito


def _riavvia_programma() -> None:
    """Dalla 1.9.0: nuovo avvio del programma (cambio di lingua), a finestra chiusa.

    Dalla 1.12.0 il nuovo avvio riceve la variabile d'ambiente VARIABILE_RIAVVIO: la
    lingua è appena stata scelta in Impostazioni, quindi in quell'avvio la scelta della
    lingua non ricompare, nemmeno con «Mostra la scelta della lingua a ogni avvio».

    Programma compilato: il nuovo avvio riceve anche PYINSTALLER_RESET_ENVIRONMENT=1, che
    lo rende un programma a sé (documentazione di PyInstaller, «Common Issues and
    Pitfalls», dalla 6.9). Senza, l'eseguibile a file unico riuserebbe la cartella
    temporanea di questo avvio, che si cancella quando questo avvio si chiude.
    """
    from PySide6.QtCore import QProcess, QProcessEnvironment
    from app.i18n import VARIABILE_RIAVVIO
    compilato = getattr(sys, "frozen", False)
    if compilato:
        programma, argomenti = sys.executable, sys.argv[1:]
    else:
        programma = sys.executable
        argomenti = [str(Path(__file__).resolve().parents[2] / "main.py")] + sys.argv[1:]
    try:
        processo = QProcess()
        processo.setProgram(programma)
        processo.setArguments(argomenti)
        ambiente = QProcessEnvironment.systemEnvironment()      # quello di questo programma
        ambiente.insert(VARIABILE_RIAVVIO, "1")
        if compilato:
            ambiente.insert("PYINSTALLER_RESET_ENVIRONMENT", "1")
        processo.setProcessEnvironment(ambiente)
        processo.startDetached()
    except Exception:                                  # noqa: BLE001
        log.warning("Riavvio del programma non riuscito", exc_info=True)
