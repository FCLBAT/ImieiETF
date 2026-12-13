"""Grafici disegnati con QPainter.

Scelta tecnica: niente matplotlib/pyqtgraph/QtCharts. Un widget QPainter
non aggiunge dipendenze, non richiede hidden-import o plugin extra in
PyInstaller ed è la soluzione più stabile per un singolo .exe Windows.

Dalla 1.6.0:
  * valori con SEGNO: con valori negativi si disegna l'asse dello zero e le
    barre negative vanno a sinistra (prima si disegnava il valore assoluto);
  * tastiera: Tab porta sul grafico, frecce su/giù scelgono la barra,
    Invio o Spazio la aprono (come il clic);
  * accessibilità senza colori: le voci che NON sono una categoria vera
    ("Non classificato", "Altri", liquidità, ETF non scomponibili...) hanno
    un retino a righe oltre al grigio, e ogni barra ha il suo testo;
  * suggerimento (tooltip) per voce, se il chiamante lo fornisce;
  * StackedBarChart: una barra divisa in parti, per i contributi degli ETF a
    una voce; ogni parte ha un retino diverso e una legenda con i valori.

Dalla 1.9.0 le etichette arrivano IN ITALIANO (come le producono le analisi):
il grafico le confronta con PREFISSI_SPECIALI e le restituisce tali e quali
con etichette(); le traduce (tr_testo) solo quando le disegna o le mostra nei
suggerimenti. Titolo, testo per il grafico vuoto e suggerimenti aggiuntivi
li traduce invece il chiamante.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from app.gui.testo_sicuro import semplice
from app.i18n import N_, tr, tr_testo
from app.utils.formato import importo, percentuale

# Palette accessibile, coerente in chiaro e scuro
PALETTE = [
    QColor("#2563eb"), QColor("#0e7490"), QColor("#7c3aed"), QColor("#be185d"),
    QColor("#c2410c"), QColor("#15803d"), QColor("#a16207"), QColor("#0f766e"),
    QColor("#b91c1c"), QColor("#4338ca"), QColor("#4d7c0f"), QColor("#7e22ce"),
]
GREY = QColor("#64748b")

#: Inizio delle etichette che NON sono una categoria vera: barre grigie a righe.
#: Dalla 1.7.0 "altri" vale solo da solo o seguito da " (": prima anche Altria
#: o "ALTRI SGPS" (aziende vere) finivano grigie come «Altri».
PREFISSI_SPECIALI = ("non classificato", "altri (", "altri strumenti", "liquidità", "liquidita",
                     "etf non scomponibili", "quota non elencata", "parte obbligazionaria",
                     "obbligazioni (settore non applicabile)", "non disponibile")
ETICHETTE_SPECIALI = ("altri",)

#: Retini per distinguere le parti di una barra impilata senza i colori.
RETINI = [Qt.BrushStyle.SolidPattern, Qt.BrushStyle.BDiagPattern, Qt.BrushStyle.Dense4Pattern,
          Qt.BrushStyle.FDiagPattern, Qt.BrushStyle.CrossPattern, Qt.BrushStyle.HorPattern,
          Qt.BrushStyle.DiagCrossPattern, Qt.BrushStyle.VerPattern, Qt.BrushStyle.Dense2Pattern,
          Qt.BrushStyle.Dense6Pattern]


def e_speciale(etichetta: str) -> bool:
    t = str(etichetta).strip().lower()
    return t in ETICHETTE_SPECIALI or t.startswith(PREFISSI_SPECIALI)


def scala_barre(items) -> tuple[float, bool]:
    """Valore che riempie la larghezza del grafico e se ci sono barre interrotte.

    Dalla 1.7.0: una barra riassuntiva («Altri (3.000)», «Non classificato»...)
    molto più lunga delle voci vere le schiacciava tutte in pochi pixel. La
    scala segue allora le voci vere e le barre riassuntive che la superano si
    disegnano interrotte (il valore scritto a destra resta quello vero).
    items: (etichetta, valore, ...) con valori non negativi.
    """
    vmax = max((i[1] for i in items), default=0.0)
    vmax_voci = max((i[1] for i in items if not e_speciale(i[0])), default=0.0)
    if vmax_voci > 0 and vmax > 1.5 * vmax_voci:
        return vmax_voci * 1.15, True
    return vmax, False


class HBarChart(QWidget):
    """Bar chart orizzontale: etichetta, barra, valore e percentuale."""

    barClicked = Signal(int)   # indice della barra cliccata (o scelta da tastiera)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[tuple[str, float, float]] = []   # label, valore, pct
        self._mostrate: list[str] = []      # le etichette come si disegnano (tradotte)
        self._colors: list[QColor | None] = []
        self._tooltips: list[str | None] = []
        self._value_fmt = None
        self._tooltip_fmt = None
        self._empty_text = tr("Nessun dato da mostrare.\nAggiungi ETF e premi Analizza.")
        self._currency = "EUR"
        self._title = ""
        self._hover = -1
        self._current = -1
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._altezza_naturale = False

    # ------------------------------------------------------------------ API
    def usa_altezza_naturale(self, attiva: bool = True) -> None:
        """Dalla 1.6.0: il grafico non scende sotto l'altezza di TUTTE le sue barre.

        Prima l'altezza minima era fissa (220 pixel): in un riquadro basso il
        grafico si stringeva e le barre che non ci stavano sparivano (nella scheda
        Settori se ne vedevano 6 su 11). Va usato dentro un'area che scorre con la
        rotella del mouse (schede della finestra principale).
        """
        self._altezza_naturale = attiva
        self._aggiorna_altezza()

    def altezza_naturale(self) -> int:
        """Pixel che servono per disegnare titolo e tutte le barre."""
        return self._rows_top() + self._row_height() * max(1, len(self._items)) + 12

    def _aggiorna_altezza(self) -> None:
        if self._altezza_naturale:
            self.setMinimumHeight(max(140, self.altezza_naturale()))
        else:
            self.setMinimumHeight(220)
    def set_data(self, items, currency: str = "EUR", title: str = "", *,
                 value_fmt=None, tooltip_fmt=None, empty_text: str | None = None,
                 tooltips: list[str | None] | None = None) -> None:
        """items: iterabile di (etichetta, valore, percentuale[, colore]).

        value_fmt(valore, pct) -> testo a destra della barra (default: % e importo).
        Il colore facoltativo (es. "#15803d") serve ai grafici di stato, dove il
        colore ha un significato (verde/giallo/rosso) e non è decorativo.
        tooltips: testo aggiuntivo per ogni voce (stesso ordine di items).
        Le etichette vanno passate come le producono le analisi (in italiano):
        si traducono qui, solo per il disegno e i suggerimenti.
        """
        items = list(items)
        self._items = [(str(t[0]), float(t[1]), float(t[2])) for t in items]
        self._mostrate = [tr_testo(i[0]) for i in self._items]
        self._colors = [QColor(t[3]) if len(t) > 3 and t[3] else None for t in items]
        self._tooltips = list(tooltips) if tooltips else [None] * len(items)
        self._value_fmt = value_fmt
        self._tooltip_fmt = tooltip_fmt
        if empty_text is not None:
            self._empty_text = empty_text
        self._currency = currency
        self._title = title
        self._hover = -1
        self._current = -1
        self.setAccessibleName(title or tr("Grafico a barre"))
        self.setAccessibleDescription(self.riassunto())
        self._aggiorna_altezza()
        self.updateGeometry()
        self.update()

    def clear(self) -> None:
        self._items = []
        self._mostrate = []
        self._aggiorna_altezza()
        self.update()

    def _mostrata(self, idx: int) -> str:
        """Etichetta della voce come si mostra (tradotta)."""
        return self._mostrate[idx] if idx < len(self._mostrate) else self._items[idx][0]

    # --- usati dai test: il grafico mostra gli stessi numeri della tabella
    def etichette(self) -> list[str]:
        return [i[0] for i in self._items]

    def valori(self) -> list[float]:
        return [i[1] for i in self._items]

    def percentuali(self) -> list[float]:
        return [i[2] for i in self._items]

    def titolo(self) -> str:
        return self._title

    def riassunto(self) -> str:
        """Testo per le tecnologie assistive: le prime voci con il loro valore."""
        pezzi = [f"{self._mostrata(i)}: {percentuale(p, 2)}"
                 for i, (_lab, _v, p) in enumerate(self._items[:10])]
        return "; ".join(pezzi)

    def sizeHint(self):
        return QSize(560, max(220, 34 * max(1, len(self._items)) + 46))

    def minimumSizeHint(self):
        return QSize(300, max(200, 28 * max(1, len(self._items)) + 40))

    # ------------------------------------------------------------- painting
    def _row_height(self) -> int:
        return 28

    def _rows_top(self) -> int:
        return 34 if self._title else 10

    def paintEvent(self, event):  # noqa: N802 (API Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self.palette()
        fg = pal.windowText().color()
        p.fillRect(self.rect(), pal.base())

        if self._title:
            f = QFont(self.font())
            f.setBold(True)
            f.setPointSizeF(max(9.0, self.font().pointSizeF() + 1))
            p.setFont(f)
            p.setPen(QPen(fg))
            fm_t = QFontMetrics(f)
            p.drawText(QRect(10, 6, self.width() - 20, 24),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       fm_t.elidedText(self._title, Qt.TextElideMode.ElideRight,
                                       max(40, self.width() - 20)))
            p.setFont(self.font())

        if not self._items:
            p.setPen(QPen(GREY))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._empty_text)
            p.end()
            return

        fm = QFontMetrics(self.font())
        # Finestre strette: etichette e valori si accorciano invece di uscire.
        largo = self.width()
        label_w = min(230, max(70, max(fm.horizontalAdvance(self._mostrata(i))
                                       for i in range(len(self._items))) + 12),
                      max(70, int(largo * 0.34)))
        value_w = min(170, max(90, int(largo * 0.26)))
        left = 10 + label_w + 8
        right = largo - 10 - value_w
        avail = max(30, right - left)
        vmax = max((i[1] for i in self._items), default=0.0)
        vmin = min((i[1] for i in self._items), default=0.0)
        tagliate = False
        if vmin >= 0:
            vmax, tagliate = scala_barre(self._items)
            span, zero_x = (vmax or 1.0), left
        else:
            hi = max(vmax, 0.0)
            span = (hi - vmin) or 1.0
            zero_x = left + int(avail * (-vmin) / span)

        rh = self._row_height()
        y = self._rows_top()
        for idx, (label, value, pct) in enumerate(self._items):
            bar_w = int(avail * (abs(value) / span))
            interrotta = tagliate and bar_w > avail
            if interrotta:
                bar_w = avail
            fixed = self._colors[idx] if idx < len(self._colors) else None
            speciale = e_speciale(label)
            color = fixed or (GREY if speciale else PALETTE[idx % len(PALETTE)])
            if idx in (self._hover, self._current):
                p.fillRect(QRect(6, y - 2, self.width() - 12, rh),
                           QBrush(QColor(color.red(), color.green(), color.blue(), 28)))
            if idx == self._current and self.hasFocus():
                p.setPen(QPen(fg, 1, Qt.PenStyle.DotLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(QRect(6, y - 2, self.width() - 13, rh - 1))
            # etichetta
            p.setPen(QPen(fg))
            p.drawText(QRect(10, y, label_w, rh - 6),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(self._mostrata(idx), Qt.TextElideMode.ElideRight, label_w))
            # barra (verso sinistra se negativa)
            x0 = zero_x if value >= 0 else zero_x - bar_w
            rect = QRect(x0, y + 4, max(2, bar_w), rh - 14)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(color))
            p.drawRoundedRect(rect, 3, 3)
            if speciale:
                p.setBrush(QBrush(QColor("#ffffff"), Qt.BrushStyle.BDiagPattern))
                p.drawRect(rect)
            if interrotta:
                # segno di "barra interrotta": due tagli obliqui sul fondo della pagina
                xt = rect.right() - 26
                p.setPen(QPen(pal.base().color(), 4))
                for dx in (0, 8):
                    p.drawLine(xt + dx, rect.bottom() + 2, xt + dx + 6, rect.top() - 2)
            # valore
            p.setPen(QPen(fg))
            txt = (self._value_fmt(value, pct) if self._value_fmt
                   else f"{percentuale(pct, 2)}   {importo(value, self._currency, 0)}")
            p.drawText(QRect(right + 4, y, value_w - 8, rh - 6),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(txt, Qt.TextElideMode.ElideRight, value_w - 8))
            y += rh
        if vmin < 0:
            p.setPen(QPen(fg, 1))
            p.drawLine(zero_x, self._rows_top() - 2, zero_x, y)
        p.end()

    # ----------------------------------------------------------- interazione
    def _index_at(self, pos: QPoint) -> int:
        if not self._items:
            return -1
        i = (pos.y() - self._rows_top()) // self._row_height()
        return int(i) if 0 <= i < len(self._items) else -1

    def testo_suggerimento(self, idx: int) -> str:
        label, value, pct = self._items[idx]
        mostrata = self._mostrata(idx)
        testo = (self._tooltip_fmt(mostrata, value, pct) if self._tooltip_fmt
                 else f"{mostrata}\n"
                      + tr("{peso} del portafoglio", peso=percentuale(pct, 3))
                      + f"\n{importo(value, self._currency)}")
        extra = self._tooltips[idx] if idx < len(self._tooltips) else None
        if extra:
            testo += "\n" + extra
        elif label.lower().startswith(("altri (", tr("Altri").lower() + " (")):
            testo += "\n" + tr("Somma delle voci non mostrate singolarmente: l'elenco completo "
                               "è nella tabella.")
        return testo

    def mouseMoveEvent(self, event):  # noqa: N802
        idx = self._index_at(event.position().toPoint())
        if idx != self._hover:
            self._hover = idx
            self.update()
        if idx >= 0:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            QToolTip.showText(event.globalPosition().toPoint(),
                              semplice(self.testo_suggerimento(idx)), self)
        else:
            self.unsetCursor()
            QToolTip.hideText()

    def leaveEvent(self, event):  # noqa: N802
        self._hover = -1
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        idx = self._index_at(event.position().toPoint())
        if idx >= 0:
            self._current = idx
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.update()
            self.barClicked.emit(idx)

    def keyPressEvent(self, event):  # noqa: N802
        if not self._items:
            super().keyPressEvent(event)
            return
        k = event.key()
        if k in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_Home, Qt.Key.Key_End):
            n = len(self._items)
            if k == Qt.Key.Key_Home:
                self._current = 0
            elif k == Qt.Key.Key_End:
                self._current = n - 1
            else:
                passo = 1 if k == Qt.Key.Key_Down else -1
                partenza = self._current if self._current >= 0 else (-1 if passo > 0 else 0)
                self._current = max(0, min(n - 1, partenza + passo))
            self.update()
            r = QRect(0, self._rows_top() + self._current * self._row_height(), self.width(),
                      self._row_height())
            QToolTip.showText(self.mapToGlobal(r.center()),
                              semplice(self.testo_suggerimento(self._current)), self)
            event.accept()
            return
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self._current >= 0:
            self.barClicked.emit(self._current)
            event.accept()
            return
        super().keyPressEvent(event)

    def focusInEvent(self, event):  # noqa: N802
        if self._current < 0 and self._items:
            self._current = 0
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event):  # noqa: N802
        self.update()
        super().focusOutEvent(event)


class StackedBarChart(QWidget):
    """Una barra orizzontale divisa in parti (contributi di più ETF a una voce).

    Solo valori dello stesso segno: con contributi di segno opposto una barra
    impilata non ha un significato onesto e il widget mostra un messaggio
    (la tabella e il grafico a barre restano disponibili).
    """

    segmentClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._parti: list[tuple[str, float, str]] = []    # etichetta, valore, testo
        self._mostrate: list[str] = []                     # etichette tradotte
        self._titolo = ""
        self._messaggio = ""
        self._rects: list[QRect] = []
        self.setMouseTracking(True)
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_data(self, parti: list[tuple[str, float, str]], titolo: str = "") -> None:
        """parti: (etichetta, valore, testo del valore) nell'ordine di disegno."""
        self._parti = [(str(a), float(b), str(c)) for a, b, c in parti]
        self._mostrate = [tr_testo(a) for a, _b, _c in self._parti]
        self._titolo = titolo
        segni = {v > 0 for _a, v, _c in self._parti if abs(v) > 1e-12}
        self._messaggio = (tr("Contributi di segno opposto: la barra impilata non è adatta, "
                              "vedi grafico a barre e tabella.") if len(segni) > 1 else "")
        # tutta la legenda deve restare visibile (due colonne, una riga ogni 20 pixel)
        righe_legenda = (len(self._parti) + 1) // 2
        self.setMinimumHeight(max(120, (32 if titolo else 6) + 34 + 20 * righe_legenda + 8))
        self.setAccessibleName(titolo or tr("Contributi"))
        self.setAccessibleDescription("; ".join(f"{self._mostrate[i]}: {c}"
                                                for i, (_a, _b, c) in enumerate(self._parti[:12])))
        self.updateGeometry()
        self.update()

    def etichette(self) -> list[str]:
        return [a for a, _b, _c in self._parti]

    def valori(self) -> list[float]:
        return [b for _a, b, _c in self._parti]

    def sizeHint(self):
        righe_legenda = (len(self._parti) + 1) // 2
        return QSize(560, 90 + 20 * righe_legenda)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self.palette()
        fg = pal.windowText().color()
        p.fillRect(self.rect(), pal.base())
        y = 6
        if self._titolo:
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(QPen(fg))
            p.drawText(QRect(10, y, self.width() - 20, 22), Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(f).elidedText(self._titolo, Qt.TextElideMode.ElideRight,
                                                  self.width() - 20))
            p.setFont(self.font())
            y += 26
        self._rects = []
        totale = sum(abs(v) for _a, v, _c in self._parti)
        if not self._parti or totale <= 0 or self._messaggio:
            p.setPen(QPen(GREY))
            p.drawText(QRect(10, y, self.width() - 20, 40), Qt.AlignmentFlag.AlignLeft
                       | Qt.TextFlag.TextWordWrap, self._messaggio or tr("Nessun contributo."))
            p.end()
            return
        larghezza = self.width() - 20
        x = 10
        for i, (_a, v, _c) in enumerate(self._parti):
            w = int(round(larghezza * abs(v) / totale))
            if i == len(self._parti) - 1:
                w = 10 + larghezza - x
            r = QRect(x, y, max(1, w), 26)
            colore = GREY if e_speciale(_a) else PALETTE[i % len(PALETTE)]
            p.setPen(QPen(QColor("#ffffff"), 1))
            p.setBrush(QBrush(colore))
            p.drawRect(r)
            stile = RETINI[i % len(RETINI)]
            if stile != Qt.BrushStyle.SolidPattern:
                p.setBrush(QBrush(QColor("#ffffff"), stile))
                p.drawRect(r)
            self._rects.append(r)
            x += w
        y += 34
        fm = QFontMetrics(self.font())
        colonna = max(200, (self.width() - 20) // 2)
        for i, (a, _v, c) in enumerate(self._parti):
            cx = 10 + (i % 2) * colonna
            cy = y + (i // 2) * 20
            r = QRect(cx, cy + 3, 14, 12)
            colore = GREY if e_speciale(a) else PALETTE[i % len(PALETTE)]
            p.setPen(QPen(fg, 1))
            p.setBrush(QBrush(colore))
            p.drawRect(r)
            stile = RETINI[i % len(RETINI)]
            if stile != Qt.BrushStyle.SolidPattern:
                p.setBrush(QBrush(QColor("#ffffff"), stile))
                p.drawRect(r)
            p.setPen(QPen(fg))
            p.drawText(QRect(cx + 20, cy, colonna - 26, 18), Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(f"{self._mostrate[i]}: {c}", Qt.TextElideMode.ElideRight,
                                     colonna - 26))
        p.end()

    def _indice(self, pos: QPoint) -> int:
        for i, r in enumerate(self._rects):
            if r.contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, event):  # noqa: N802
        i = self._indice(event.position().toPoint())
        if i >= 0:
            _a, _v, c = self._parti[i]
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            QToolTip.showText(event.globalPosition().toPoint(),
                              semplice(f"{self._mostrate[i]}\n{c}"), self)
        else:
            self.unsetCursor()
            QToolTip.hideText()

    def mousePressEvent(self, event):  # noqa: N802
        i = self._indice(event.position().toPoint())
        if i >= 0:
            self.segmentClicked.emit(i)


def top_n_with_other(items, n: int = 20):
    """Prime n voci + una riga 'Altri' aggregata (la tabella resta completa).

    Le voci che non sono categorie ("Non classificato" e simili) non finiscono
    mai dentro "Altri": restano visibili per conto loro, in fondo. Così
    l'aggregazione non nasconde la parte non classificata.
    """
    items = list(items)
    normali = [i for i in items if not e_speciale(i[0])]
    speciali = [i for i in items if e_speciale(i[0])]
    if len(normali) <= n:
        return normali + speciali
    head = normali[:n]
    rest = normali[n:]
    rest_val = sum(i[1] for i in rest)
    rest_pct = sum(i[2] for i in rest)
    # etichetta in italiano (e_speciale la riconosce); il grafico la traduce quando la disegna
    head.append((N_("Altri ({n})").format(n=len(rest)), rest_val, rest_pct))
    return head + speciali
