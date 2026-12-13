"""Mappa del mondo dell'esposizione per paese (dalla 1.5.0).

Disegnata con QPainter, come gli altri grafici: nessuna dipendenza in più.
Confini: Natural Earth 1:110m (dominio pubblico), semplificati in
resources/mappa/mondo.json (vedi tools/genera_mappa.py). Proiezione
equirettangolare (longitudine e latitudine lineari), ritagliata fra 60 gradi
sud e 84 gradi nord: è la più semplice da leggere e non deforma i confronti
di colore, che sono l'informazione della mappa.

Colore: scala sequenziale di un solo tono, a classi (0; fino a 0,5%; 2%; 5%;
15%; oltre); grigio chiaro = nessuna esposizione. I paesi troppo piccoli per
la scala (Singapore, Hong Kong, Lussemburgo...) sono cerchi. Al passaggio del
mouse: nome del paese, percentuale ed euro.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from app.gui.testo_sicuro import semplice
from app.i18n import tr, tr_testo
from app.utils.formato import importo, numero, percentuale

log = logging.getLogger(__name__)

LAT_MIN, LAT_MAX = -58.0, 84.0
#: soglie delle classi di colore (percentuale della parte analizzata)
SOGLIE = [0.5, 2.0, 5.0, 15.0]
COLORI = ["#dbeafe", "#93c5fd", "#3b82f6", "#1d4ed8", "#1e3a8a"]
COLORE_VUOTO = "#e5e7eb"
COLORE_BORDO = "#ffffff"


def _percorso_dati() -> Path:
    import sys
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent.parent))
    return base / "resources" / "mappa" / "mondo.json"


_DATI = None


def dati_mappa() -> dict:
    global _DATI
    if _DATI is None:
        try:
            _DATI = json.loads(_percorso_dati().read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.warning("Dati della mappa non leggibili: %s", exc)
            _DATI = {"paesi": {}, "punti": {}}
    return _DATI


def classe_colore(pct: float) -> int:
    for i, s in enumerate(SOGLIE):
        if pct <= s:
            return i
    return len(SOGLIE)


class MappaMondo(QWidget):
    """set_dati({iso2: (nome_it, pct, euro)}, titolo)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._valori: dict[str, tuple[str, float, float]] = {}
        self._titolo = ""
        self._nota = ""
        self._percorsi: dict[str, QPainterPath] = {}
        self._punti: dict[str, QPointF] = {}
        self._dimensione = None
        self.setMouseTracking(True)
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_dati(self, valori: dict, titolo: str = "", nota: str = "") -> None:
        self._valori = dict(valori)
        self._titolo = titolo
        self._nota = nota
        self.update()

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(900, 470)

    # ------------------------------------------------------------ geometria
    def _area(self) -> QRectF:
        margine_alto = 26 if self._titolo else 6
        legenda = 34
        w = self.width() - 12
        h = self.height() - margine_alto - legenda
        # rapporto 360 x (LAT_MAX-LAT_MIN) gradi
        rapporto = 360.0 / (LAT_MAX - LAT_MIN)
        if w / max(h, 1) > rapporto:
            ww, hh = h * rapporto, h
        else:
            ww, hh = w, w / rapporto
        return QRectF(6 + (w - ww) / 2, margine_alto, ww, hh)

    def _proietta(self, lon: float, lat: float, r: QRectF) -> QPointF:
        lat = max(LAT_MIN, min(LAT_MAX, lat))
        x = r.left() + (lon + 180.0) / 360.0 * r.width()
        y = r.top() + (LAT_MAX - lat) / (LAT_MAX - LAT_MIN) * r.height()
        return QPointF(x, y)

    def _prepara(self) -> None:
        dim = (self.width(), self.height(), bool(self._titolo))
        if self._dimensione == dim and self._percorsi:
            return
        self._dimensione = dim
        r = self._area()
        d = dati_mappa()
        self._percorsi = {}
        for iso, anelli in (d.get("paesi") or {}).items():
            p = QPainterPath()
            for anello in anelli:
                poly = QPolygonF([self._proietta(x, y, r) for x, y in anello])
                p.addPolygon(poly)
                p.closeSubpath()
            self._percorsi[iso] = p
        self._punti = {iso: self._proietta(x, y, r)
                       for iso, (x, y) in (d.get("punti") or {}).items()}

    def resizeEvent(self, event):  # noqa: N802
        self._dimensione = None
        super().resizeEvent(event)

    # -------------------------------------------------------------- disegno
    def paintEvent(self, _event):  # noqa: N802
        self._prepara()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        testo = pal.color(pal.ColorRole.WindowText)
        if self._titolo:
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(testo)
            p.drawText(QRectF(8, 2, self.width() - 16, 22), Qt.AlignmentFlag.AlignLeft
                       | Qt.AlignmentFlag.AlignVCenter, self._titolo)
            p.setFont(self.font())
        bordo = QPen(QColor(COLORE_BORDO), 0.6)
        for iso, percorso in self._percorsi.items():
            v = self._valori.get(iso)
            colore = QColor(COLORI[classe_colore(v[1])]) if v and v[1] > 0 else QColor(COLORE_VUOTO)
            p.setPen(bordo)
            p.setBrush(QBrush(colore))
            p.drawPath(percorso)
        for iso, centro in self._punti.items():
            v = self._valori.get(iso)
            if not v or v[1] <= 0:
                continue
            raggio = 3.5 + 1.2 * classe_colore(v[1])
            p.setPen(QPen(QColor("#ffffff"), 1.2))
            p.setBrush(QBrush(QColor(COLORI[classe_colore(v[1])])))
            p.drawEllipse(centro, raggio, raggio)
        self._legenda(p, testo)
        p.end()

    def _legenda(self, p: QPainter, testo: QColor) -> None:
        y = self.height() - 26
        x = 10
        # "fino a 0,5%", "0,5-2%", "2-5%", "5-15%", "oltre 15%" con i numeri della lingua in uso
        etichette = [tr("fino a {soglia}", soglia=percentuale(0.5, 1)),
                     f"{numero(0.5, 1)}-{percentuale(2, 0)}", f"2-{percentuale(5, 0)}",
                     f"5-{percentuale(15, 0)}", tr("oltre {soglia}", soglia=percentuale(15, 0))]
        p.setPen(testo)
        for colore, etichetta in zip(COLORI, etichette):
            p.setBrush(QBrush(QColor(colore)))
            p.setPen(QPen(QColor("#64748b"), 0.6))
            p.drawRect(QRectF(x, y + 4, 14, 12))
            p.setPen(testo)
            w = p.fontMetrics().horizontalAdvance(etichetta) + 26
            p.drawText(QRectF(x + 18, y, w, 20), Qt.AlignmentFlag.AlignVCenter, etichetta)
            x += w + 4
        p.setBrush(QBrush(QColor(COLORE_VUOTO)))
        p.setPen(QPen(QColor("#64748b"), 0.6))
        p.drawRect(QRectF(x, y + 4, 14, 12))
        p.setPen(testo)
        p.drawText(QRectF(x + 18, y, 260, 20), Qt.AlignmentFlag.AlignVCenter,
                   tr("nessuna esposizione"))
        if self._nota:
            p.drawText(QRectF(x + 170, y, self.width() - x - 180, 20),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self._nota)

    # ---------------------------------------------------------------- mouse
    def paese_in(self, punto: QPointF) -> str | None:
        self._prepara()
        for iso, centro in self._punti.items():
            if (centro - punto).manhattanLength() <= 9:
                return iso
        for iso, percorso in self._percorsi.items():
            if percorso.contains(punto):
                return iso
        return None

    def mouseMoveEvent(self, event):  # noqa: N802
        iso = self.paese_in(event.position())
        if iso is None:
            QToolTip.hideText()
            return
        v = self._valori.get(iso)
        if v:
            testo = f"{tr_testo(v[0])}: {percentuale(v[1], 2)} ({importo(v[2])})"
        else:
            from app.analytics.normalization import PAESI_IT
            nome = next((PAESI_IT.get(c, c) for c, i in _iso_per_nome().items() if i == iso), iso)
            testo = tr("{paese}: nessuna esposizione", paese=tr_testo(nome))
        QToolTip.showText(event.globalPosition().toPoint(), semplice(testo), self)


def _iso_per_nome() -> dict[str, str]:
    from app.analytics.normalization import _ISO2
    return _ISO2


def valori_da_paesi(esposizioni: list[tuple[str, float]], base: float) -> tuple[dict, float]:
    """[(paese canonico, euro)] -> ({iso2: (nome_it, pct, euro)}, euro senza paese)."""
    from app.analytics.normalization import country_iso2, paese_it
    out: dict[str, tuple[str, float, float]] = {}
    senza = 0.0
    for paese, euro in esposizioni:
        iso = country_iso2(paese)
        if not iso:
            senza += euro
            continue
        nome, pct, val = out.get(iso, (paese_it(paese), 0.0, 0.0))
        out[iso] = (nome, pct + (100.0 * euro / base if base else 0.0), val + euro)
    return out, senza
