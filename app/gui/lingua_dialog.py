"""Scelta della lingua all'apertura del programma (dalla 1.12.0).

Fino alla 1.11.0 la lingua si sceglieva da sola (quella di Windows, o l'italiano
per chi aggiornava) e si cambiava solo in Impostazioni, con un riavvio: chi
apriva il programma su un Windows in un'altra lingua non sapeva dove cambiarla.

Ora, la prima volta che si apre il programma (e una volta sola dopo
l'aggiornamento da una versione precedente), prima della finestra principale
compare questa piccola finestra: un invito scritto in tutte e cinque le lingue,
l'elenco delle lingue con quella che il programma userebbe da solo già
selezionata, la casella per rivederla a ogni avvio e il pulsante di conferma.
Scegliendo una lingua nell'elenco i testi della finestra cambiano subito in
quella lingua. La finestra principale non esiste ancora: la scelta vale subito,
senza riavvio.

La finestra non decide nulla e, finché non si conferma, non cambia nulla:
quando mostrarla e che cosa salvare lo dicono ``va_chiesta_la_lingua`` e
``registra_scelta_lingua`` di ``app/i18n``. ``chiedi_lingua_all_avvio`` le mette
insieme ed è l'unica funzione chiamata da ``run_gui``.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from app.config import NOME_PROGRAMMA, resource_path
from app.i18n import LINGUE, N_, lingua, normalizza, tr_in

# NOME_PROGRAMMA (app/config.py, l'unico punto che lo definisce) è il titolo di questa
# finestra, la prima che si vede: lo stesso del menu Start e dell'installatore (AppNome
# in installer/ImieiETF.iss), delle proprietà del file (ProductName in
# build.spec) e del Microsoft Store. APP_NAME (il nome con cui il programma è nato)
# resta il nome tecnico di cartelle e impostazioni.

#: Invito fisso, mai tradotto: ognuno lo riconosce nella propria lingua, qualunque
#: sia quella con cui la finestra si apre.
INVITI = {"it": "Scegli la lingua", "en": "Choose your language",
          "fr": "Choisissez la langue", "de": "Sprache wählen", "es": "Elige el idioma"}
RIGA_INVITO = " · ".join(INVITI[c] for c in LINGUE)
#: spazio non separabile: tiene unite le parole di ogni invito quando la riga va a capo
_UNITO = "\N{NO-BREAK SPACE}"

#: Testi che seguono la lingua selezionata nell'elenco (tradotti con tr_in).
TESTO_CASELLA = N_("Mostra questa scelta a ogni avvio")
TESTO_NOTA = N_("Puoi cambiare lingua quando vuoi da Impostazioni.")
TESTO_CONFERMA = N_("Continua")
TESTO_ELENCO = N_("Lingua dell'interfaccia")          # nome dell'elenco per i lettori di schermo


def icona_programma() -> QIcon:
    """L'icona del programma (resources/app.ico); vuota se il file non c'è."""
    f = resource_path("resources/app.ico")
    return QIcon(str(f)) if f.is_file() else QIcon()


class _ElencoLingue(QListWidget):
    """Elenco alto quanto le sue righe: le lingue si vedono tutte, senza scorrere.

    Se la finestra deve rimpicciolirsi (schermo piccolo) si riduce fino a due
    righe e scorre.
    """

    def _altezza_righe(self, quante: int) -> int:
        righe = sum(self.sizeHintForRow(r) for r in range(min(quante, self.count())))
        return righe + 2 * self.frameWidth()

    def sizeHint(self) -> QSize:                       # noqa: N802 (nome di Qt)
        return QSize(super().sizeHint().width(), self._altezza_righe(self.count()))

    def minimumSizeHint(self) -> QSize:                # noqa: N802 (nome di Qt)
        return QSize(super().minimumSizeHint().width(), self._altezza_righe(2))


class SceltaLinguaDialog(QDialog):
    """Le cinque lingue, la casella «a ogni avvio» e il pulsante di conferma.

    ``preselezionata`` è la lingua già selezionata all'apertura (se manca, quella in
    uso: è la lingua che il programma userebbe da solo). Dopo ``exec()``:
    ``codice_scelto()`` e ``a_ogni_avvio()``. Chiusa con la X o con Esc non cambia
    nulla: l'anteprima dei testi non tocca la lingua in uso.
    """

    #: larghezza con il carattere normale di Windows (cresce con caratteri più grandi)
    LARGHEZZA = 460

    def __init__(self, parent=None, *, preselezionata: str | None = None,
                 a_ogni_avvio: bool = False):
        super().__init__(parent)
        self._iniziale = normalizza(preselezionata) or lingua()
        self.setWindowTitle(NOME_PROGRAMMA)
        # anche fuori da run_gui (che dalla 1.12.0 la imposta per tutto il programma)
        icona = icona_programma()
        if not icona.isNull():
            self.setWindowIcon(icona)
        v = QVBoxLayout(self)

        # Il contenuto sta in un'area che scorre: con uno schermo piccolo o con i
        # caratteri molto ingranditi la finestra si rimpicciolisce, ma il pulsante di
        # conferma resta sempre visibile in basso.
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._interno = QWidget()
        iv = QVBoxLayout(self._interno)
        iv.setContentsMargins(0, 0, 0, 0)

        # negli inviti lo spazio non separabile: la riga va a capo solo fra una lingua e l'altra
        self.invito = QLabel(f"{_UNITO}· ".join(INVITI[c].replace(" ", _UNITO) for c in LINGUE))
        self.invito.setWordWrap(True)
        grassetto = self.invito.font()
        grassetto.setBold(True)
        self.invito.setFont(grassetto)
        iv.addWidget(self.invito)

        self.elenco = _ElencoLingue()
        self.elenco.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.elenco.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.elenco.setAccessibleDescription(RIGA_INVITO)
        metrica = self.elenco.fontMetrics()
        for codice, nome in LINGUE.items():
            voce = QListWidgetItem(nome)
            voce.setData(Qt.ItemDataRole.UserRole, codice)
            # righe un po' più alte del testo: più facili da centrare con il mouse o col dito
            voce.setSizeHint(QSize(metrica.horizontalAdvance(nome) + 28, metrica.height() + 14))
            self.elenco.addItem(voce)
        iv.addWidget(self.elenco)

        self.casella = QCheckBox()
        self.casella.setChecked(bool(a_ogni_avvio))
        iv.addWidget(self.casella)
        self.nota = QLabel()
        self.nota.setWordWrap(True)
        corsivo = self.nota.font()
        corsivo.setItalic(True)
        self.nota.setFont(corsivo)
        iv.addWidget(self.nota)
        iv.addStretch(1)
        self.area.setWidget(self._interno)
        v.addWidget(self.area, 1)

        riga = QHBoxLayout()
        riga.addStretch(1)
        self.btn_conferma = QPushButton()
        self.btn_conferma.setDefault(True)            # Invio conferma, anche dall'elenco
        self.btn_conferma.setMinimumWidth(metrica.averageCharWidth() * 18)
        self.btn_conferma.clicked.connect(self.accept)
        riga.addWidget(self.btn_conferma)
        v.addLayout(riga)
        self._riga_conferma = riga

        QWidget.setTabOrder(self.elenco, self.casella)
        QWidget.setTabOrder(self.casella, self.btn_conferma)
        self._dimensiona()
        self.seleziona(self._iniziale)
        self._mostra_testi(self.codice_scelto())
        self.elenco.currentRowChanged.connect(self._lingua_selezionata)
        self.elenco.itemDoubleClicked.connect(lambda _voce: self.accept())
        self.elenco.setFocus()                        # frecce e Invio funzionano subito

    # ------------------------------------------------------------------ scelta
    def codici(self) -> list[str]:
        """I codici delle lingue nell'ordine dell'elenco."""
        return [self.elenco.item(r).data(Qt.ItemDataRole.UserRole)
                for r in range(self.elenco.count())]

    def seleziona(self, codice) -> bool:
        """Seleziona una lingua nell'elenco (come un clic); False se non c'è."""
        c = normalizza(codice)
        if c not in self.codici():
            return False
        self.elenco.setCurrentRow(self.codici().index(c))
        return True

    def codice_scelto(self) -> str:
        voce = self.elenco.currentItem()
        return voce.data(Qt.ItemDataRole.UserRole) if voce is not None else self._iniziale

    def a_ogni_avvio(self) -> bool:
        return self.casella.isChecked()

    # ------------------------------------------------------------------- testi
    def _lingua_selezionata(self, _riga: int) -> None:
        self._mostra_testi(self.codice_scelto())
        self._porta_in_vista()

    def _porta_in_vista(self) -> None:
        """Finestra rimpicciolita (schermo piccolo): l'area scorre fino alla lingua
        selezionata, anche quando ci si sposta con le frecce."""
        voce = self.elenco.currentItem()
        if voce is None:
            return
        riga = self.elenco.visualItemRect(voce)
        centro = self.elenco.viewport().mapTo(self._interno, riga.center())
        self.area.ensureVisible(centro.x(), centro.y(), 0, riga.height())

    def showEvent(self, evento) -> None:               # noqa: N802 (nome di Qt)
        super().showEvent(evento)
        # appena la finestra ha preso le sue misure: la lingua già selezionata si deve vedere
        QTimer.singleShot(0, self._porta_in_vista)

    def _mostra_testi(self, codice: str) -> None:
        """Casella, nota e pulsante nella lingua indicata; la lingua in uso non cambia."""
        self.casella.setText(tr_in(codice, TESTO_CASELLA))
        self.nota.setText(tr_in(codice, TESTO_NOTA))
        self.btn_conferma.setText(tr_in(codice, TESTO_CONFERMA))
        self.elenco.setAccessibleName(tr_in(codice, TESTO_ELENCO))

    # -------------------------------------------------------------- dimensioni
    def _dimensiona(self) -> None:
        """Misura che mostra tutto nella lingua con i testi più lunghi (la finestra
        non cambia misura mentre si prova una lingua), mai oltre lo schermo."""
        from app.gui.schermo import QUOTA_MASSIMA, adatta_allo_schermo
        margini = self.layout().contentsMargins()
        bordo = margini.left() + margini.right()
        larghezza = max(self.LARGHEZZA, self.fontMetrics().averageCharWidth() * 64)
        for codice in LINGUE:
            self._mostra_testi(codice)
            larghezza = max(larghezza, self._interno.minimumSizeHint().width() + bordo,
                            self._riga_conferma.minimumSize().width() + bordo)
        schermo = self.screen() or QApplication.primaryScreen()
        if schermo is not None:
            disponibile = schermo.availableGeometry().width()
            larghezza = min(larghezza, int(disponibile * QUOTA_MASSIMA))
        altezza = 0
        for codice in LINGUE:
            self._mostra_testi(codice)
            # altezza del contenuto con i testi andati a capo a questa larghezza
            contenuto = self._interno.heightForWidth(larghezza - bordo)
            if contenuto < 0:
                contenuto = self._interno.sizeHint().height()
            altezza = max(altezza, contenuto)
        altezza += (self._riga_conferma.sizeHint().height() + self.layout().spacing()
                    + margini.top() + margini.bottom())
        adatta_allo_schermo(self, larghezza, altezza)


def _mostra_modale(finestra: SceltaLinguaDialog) -> bool:
    """Apre la finestra e aspetta: True se l'utente ha confermato."""
    return finestra.exec() == QDialog.DialogCode.Accepted


def chiedi_lingua_all_avvio(mostra=None) -> str:
    """Se va chiesta, mostra la scelta della lingua; restituisce la lingua in uso.

    Si chiama dopo ``inizializza()`` (la lingua che il programma userebbe da solo è
    già attiva: è quella selezionata nell'elenco) e prima di costruire la finestra
    principale. Conferma: la lingua scelta diventa subito quella del programma e si
    salva. Chiusura con la X o con Esc: non si salva nulla, il programma parte con la
    lingua che avrebbe usato da solo e la scelta ricompare all'avvio successivo.
    ``mostra`` sostituisce l'apertura della finestra nelle prove automatiche.
    """
    from app import i18n
    if not i18n.va_chiesta_la_lingua():
        return i18n.lingua()
    finestra = SceltaLinguaDialog(preselezionata=i18n.lingua(),
                                  a_ogni_avvio=i18n.chiedi_a_ogni_avvio())
    if not (mostra or _mostra_modale)(finestra):
        return i18n.lingua()
    return i18n.registra_scelta_lingua(finestra.codice_scelto(), finestra.a_ogni_avvio())
