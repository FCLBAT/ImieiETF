"""Nome dell'ETF come collegamento nella tabella Portafoglio (dalla 1.6.0).

Il testo della colonna "Nome ETF" è disegnato come un collegamento
(sottolineato, colore dei link) e un clic SUL TESTO apre il dettaglio.
Dalla 1.6.2 a sinistra del nome c'è anche un pulsantino tondo con il punto
di domanda: un clic sul pulsantino apre lo stesso dettaglio.
Regole per non disturbare il resto della tabella:
  * solo tasto sinistro e nessun tasto modificatore: Ctrl+clic e Maiusc+clic
    restano la selezione multipla (per "Rimuovi");
  * solo se pressione e rilascio avvengono sullo stesso nome (o pulsantino):
    trascinare per selezionare più righe non apre nulla;
  * il clic seleziona comunque la riga (il comportamento della tabella non
    cambia), e l'apertura avviene subito dopo, a selezione aggiornata.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QToolTip

from app.gui import tema
from app.i18n import N_, tr

#: margine sinistro del testo nella cella (come lo disegna lo stile Fusion)
MARGINE = 4
#: diametro del pulsantino "?" e spazio che occupa a sinistra del nome
DIAMETRO = 16
SPAZIO_PULSANTE = MARGINE + DIAMETRO + 2
#: suggerimento del pulsantino (si traduce quando si mostra)
SUGGERIMENTO = N_("Dettagli dell'ETF: descrizione, composizione, fonti e qualità dei dati")


def _rettangolo_pulsante(cella: QRect) -> QRect:
    d = max(8, min(DIAMETRO, cella.height() - 2))
    return QRect(cella.left() + MARGINE, cella.center().y() - d // 2 + 1, d, d)


class DelegatoCollegamento(QStyledItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._solo_sfondo = False

    def initStyleOption(self, option, index):  # noqa: N802
        super().initStyleOption(option, index)
        if self._solo_sfondo:
            option.text = ""
            return
        f = option.font
        f.setUnderline(True)
        option.font = f
        option.palette.setColor(option.palette.ColorRole.Text,
                                option.palette.color(option.palette.ColorRole.Link))

    def paint(self, painter, option, index):  # noqa: N802
        # 1) sfondo, selezione e riquadro del fuoco su tutta la cella
        self._solo_sfondo = True
        try:
            super().paint(painter, option, index)
        finally:
            self._solo_sfondo = False
        if not str(index.data(Qt.ItemDataRole.DisplayRole) or ""):
            return
        # 2) il nome, spostato a destra per lasciare posto al pulsantino
        opt = QStyleOptionViewItem(option)
        opt.rect = option.rect.adjusted(SPAZIO_PULSANTE, 0, 0, 0)
        opt.state &= ~QStyle.StateFlag.State_HasFocus
        super().paint(painter, opt, index)
        # 3) il pulsantino: disco blu, punto di domanda bianco, bordo bianco
        #    (resta visibile anche sulla riga selezionata)
        r = _rettangolo_pulsante(option.rect)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(tema.CARTA), 1.5))
        painter.setBrush(QColor(tema.ACCENTO))
        painter.drawEllipse(r)
        f = QFont(option.font)
        f.setUnderline(False)
        f.setBold(True)
        f.setPixelSize(max(8, r.height() - 5))
        painter.setFont(f)
        painter.setPen(QColor(tema.CARTA))
        painter.drawText(r, Qt.AlignmentFlag.AlignCenter, "?")
        painter.restore()

    def sizeHint(self, option, index):  # noqa: N802
        s = super().sizeHint(option, index)
        s.setWidth(s.width() + SPAZIO_PULSANTE)
        return s

    def helpEvent(self, event, view, option, index):  # noqa: N802
        if (event.type() == QEvent.Type.ToolTip and index.isValid()
                and str(index.data(Qt.ItemDataRole.DisplayRole) or "")
                and _rettangolo_pulsante(option.rect).contains(event.pos())):
            QToolTip.showText(event.globalPos(), tr(SUGGERIMENTO), view)
            return True
        return super().helpEvent(event, view, option, index)


class CollegamentoNome(QObject):
    def __init__(self, vista, *, colonna: int, on_apri):
        super().__init__(vista)
        self.vista = vista
        self.colonna = colonna
        self.on_apri = on_apri
        self._premuto = None
        self.delegato = DelegatoCollegamento(vista)
        vista.setItemDelegateForColumn(colonna, self.delegato)
        vista.setMouseTracking(True)
        vista.viewport().installEventFilter(self)

    def rettangolo_pulsante(self, indice) -> QRect | None:
        """Il pulsantino "?" a sinistra del nome (None se la cella è vuota)."""
        if not indice.isValid() or indice.column() != self.colonna:
            return None
        if not str(indice.data(Qt.ItemDataRole.DisplayRole) or ""):
            return None
        return _rettangolo_pulsante(self.vista.visualRect(indice))

    def rettangolo_testo(self, indice) -> QRect | None:
        if not indice.isValid() or indice.column() != self.colonna:
            return None
        cella = self.vista.visualRect(indice)
        testo = str(indice.data(Qt.ItemDataRole.DisplayRole) or "")
        if not testo:
            return None
        f = self.vista.font()
        f.setUnderline(True)
        largo = QFontMetrics(f).horizontalAdvance(testo)
        margine = self.vista.style().pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin) + 1
        margine = max(margine, MARGINE)
        sinistra = cella.left() + SPAZIO_PULSANTE + margine
        return QRect(sinistra, cella.top(),
                     max(1, min(largo, cella.right() - margine - sinistra)), cella.height())

    def _sul_testo(self, pos):
        """Indice della riga se `pos` è sul nome o sul pulsantino "?"."""
        indice = self.vista.indexAt(pos)
        for r in (self.rettangolo_pulsante(indice), self.rettangolo_testo(indice)):
            if r is not None and r.contains(pos):
                return indice
        return None

    def eventFilter(self, obj, ev):  # noqa: N802
        t = ev.type()
        if t == QEvent.Type.MouseMove:
            if self._sul_testo(ev.position().toPoint()) is not None:
                self.vista.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                self.vista.viewport().unsetCursor()
        elif t == QEvent.Type.MouseButtonPress:
            ok = (ev.button() == Qt.MouseButton.LeftButton
                  and ev.modifiers() == Qt.KeyboardModifier.NoModifier)
            self._premuto = self._sul_testo(ev.position().toPoint()) if ok else None
        elif t == QEvent.Type.MouseButtonRelease:
            premuto, self._premuto = self._premuto, None
            if (premuto is not None and ev.button() == Qt.MouseButton.LeftButton
                    and ev.modifiers() == Qt.KeyboardModifier.NoModifier):
                ora = self._sul_testo(ev.position().toPoint())
                if ora is not None and ora.row() == premuto.row():
                    riga = ora
                    QTimer.singleShot(0, lambda: self.on_apri(riga))
        elif t == QEvent.Type.Leave:
            self.vista.viewport().unsetCursor()
        return False
