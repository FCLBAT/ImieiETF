"""Finestra "Contributi degli ETF" (dalla 1.6.0).

Si apre con un clic (o Invio) su un paese, un settore o un'azienda nelle
tabelle e nei grafici del portafoglio. Mostra, per ogni ETF che contribuisce
alla voce: peso nel portafoglio, peso della voce nell'ETF, contributo in punti
percentuali, quota della voce attribuibile all'ETF, esposizione, fonte, data e
qualità dei dati. I numeri sono quelli dell'analisi (app/analytics/contributi.py):
la riga "Totale" coincide con il valore della voce nella tabella.
"""
from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QSplitter, QTableView,
    QVBoxLayout, QWidget,
)

from app.gui.charts import HBarChart, StackedBarChart
from app.gui.models import Column, ObjectTableModel, SortFilterProxy
from app.i18n import tr, tr_testo
from app.utils.formato import data, importo, numero, percentuale


class TabellaContributi(QWidget):
    """Barra impilata + barre per ETF + tabella dei contributi a una voce."""

    apriEtf = Signal(str)

    def __init__(self, valuta: str = "EUR", parent=None):
        super().__init__(parent)
        self.valuta = valuta
        self.cat = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.impilata = StackedBarChart()
        self.impilata.segmentClicked.connect(self._da_indice)
        self.barre = HBarChart()
        self.barre.barClicked.connect(self._da_indice)
        cur = lambda: self.valuta  # noqa: E731
        self.modello = ObjectTableModel([
            Column("ETF", lambda r: r.nome),
            Column("ISIN", lambda r: r.isin),
            Column(tr("Peso nel portafoglio %"), lambda r: r.peso_portafoglio,
                   Qt.AlignmentFlag.AlignRight, fmt=lambda v: percentuale(v, 3)),
            Column(tr("Peso della voce nell'ETF %"), lambda r: r.peso_nella_categoria,
                   Qt.AlignmentFlag.AlignRight, fmt=lambda v: percentuale(v, 3)),
            Column(tr("Contributo (punti %)"), lambda r: r.contributo_pp,
                   Qt.AlignmentFlag.AlignRight, fmt=lambda v: numero(v, 4)),
            Column(tr("Quota della voce %"), lambda r: r.quota_categoria,
                   Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: tr("non definita") if v is None else percentuale(v, 2),
                   sort_getter=lambda r: r.quota_categoria if r.quota_categoria is not None
                   else float("-inf")),
            Column(tr("Esposizione"), lambda r: r.esposizione, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: importo(v, cur())),
            Column(tr("Dati al"), lambda r: r.data_dati,
                   fmt=lambda d: data(d, tr("n.d.")),
                   sort_getter=lambda r: r.data_dati.toordinal() if r.data_dati else 0),
            Column(tr("Qualità"), lambda r: tr_testo(r.qualita)),
            Column(tr("Composizione usata"), lambda r: tr_testo(r.tipo_composizione)),
            Column(tr("Fonte"), lambda r: r.fonte),
        ])
        self.proxy = SortFilterProxy(self)
        self.proxy.setSourceModel(self.modello)
        self.vista = QTableView()
        self.vista.setModel(self.proxy)
        self.vista.setSortingEnabled(True)
        self.vista.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.vista.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.vista.verticalHeader().setVisible(False)
        self.vista.setAlternatingRowColors(True)
        self.vista.doubleClicked.connect(self._da_vista)
        self.vista.activated.connect(self._da_vista)        # Invio sulla riga
        alto = QSplitter(Qt.Orientation.Vertical)
        alto.addWidget(self.impilata)
        alto.addWidget(self.barre)
        alto.addWidget(self.vista)
        alto.setStretchFactor(0, 1)
        alto.setStretchFactor(1, 2)
        alto.setStretchFactor(2, 3)
        lay.addWidget(alto, 1)
        self.totale = QLabel("")
        self.totale.setWordWrap(True)
        lay.addWidget(self.totale)

    def mostra(self, cat) -> None:
        self.cat = cat
        righe = list(cat.righe)
        self.modello.set_rows(righe)
        self.vista.sortByColumn(4, Qt.SortOrder.DescendingOrder)
        self.vista.resizeColumnsToContents()
        self.impilata.set_data(
            [(f"{r.nome[:38].rstrip()} ({r.isin})", r.contributo_pp,
              (tr("{punti} punti, {quota} della voce", punti=numero(r.contributo_pp, 3),
                  quota=percentuale(r.quota_categoria, 1))
               if r.quota_categoria is not None
               else tr("{punti} punti", punti=numero(r.contributo_pp, 3)))) for r in righe],
            tr("Come si compone «{voce}»: {quota} del portafoglio",
               voce=tr_testo(cat.etichetta_it), quota=percentuale(cat.totale_pp, 3)))
        self.barre.set_data(
            [(f"{r.nome[:40].rstrip()} ({r.isin})", r.esposizione, r.contributo_pp) for r in righe],
            self.valuta, tr("Contributo di ogni ETF (punti percentuali del portafoglio)"),
            value_fmt=lambda v, p: tr("{punti} pt   {importo}", punti=numero(p, 3),
                                      importo=importo(v, self.valuta, 0)),
            tooltips=[self._spiegazione(r) for r in righe],
            empty_text=tr("Nessun ETF contribuisce a questa voce."))
        somma = sum(r.contributo_pp for r in righe)
        self.totale.setText(tr(
            "<b>Totale</b>: {punti} punti = {quota} del portafoglio ({esposizione} su "
            "{valore}). Contributo = 100 x peso dell'ETF nel portafoglio x peso della voce "
            "nell'ETF; quota della voce = contributo / totale della voce.",
            punti=numero(somma, 4), quota=percentuale(cat.totale_pp, 4),
            esposizione=importo(cat.totale_esposizione, self.valuta),
            valore=importo(cat.valore_portafoglio, self.valuta)))

    @staticmethod
    def _spiegazione(r) -> str:
        quando = (tr("Dati al {data}", data=data(r.data_dati)) if r.data_dati
                  else tr("Data dei dati non dichiarata"))
        return tr("Peso nel portafoglio {peso} x peso della voce nell'ETF {peso_voce} = "
                  "{punti} punti. {quando}; qualità: {qualita}.",
                  peso=percentuale(r.peso_portafoglio, 2),
                  peso_voce=percentuale(r.peso_nella_categoria, 2),
                  punti=numero(r.contributo_pp, 4), quando=quando,
                  qualita=tr_testo(r.qualita) or tr("n.d."))

    def isin_selezionato(self) -> str | None:
        i = self.vista.currentIndex()
        if not i.isValid():
            return None
        r = self.modello.object_at(self.proxy.mapToSource(i).row())
        return r.isin if r is not None else None

    def _da_vista(self, indice) -> None:
        if not indice.isValid():
            return
        r = self.modello.object_at(self.proxy.mapToSource(indice).row())
        if r is not None:
            self.apriEtf.emit(r.isin)

    def _da_indice(self, i: int) -> None:
        if self.cat is not None and 0 <= i < len(self.cat.righe):
            self.apriEtf.emit(self.cat.righe[i].isin)


class ContributiDialog(QDialog):
    """Quali ETF formano una voce del portafoglio. Non modale, una sola finestra."""

    def __init__(self, valuta: str = "EUR", parent=None, apri_dettaglio=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Contributi degli ETF"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 1100, 760)
        self._apri_dettaglio = apri_dettaglio
        v = QVBoxLayout(self)
        self.testa = QLabel("")
        self.testa.setTextFormat(Qt.TextFormat.RichText)
        self.testa.setWordWrap(True)
        self.testa.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.testa)
        self.tabella = TabellaContributi(valuta, self)
        self.tabella.apriEtf.connect(self._apri)
        v.addWidget(self.tabella, 1)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        basso = QHBoxLayout()
        self.btn_dettaglio = QPushButton(tr("Apri il dettaglio dell'ETF selezionato"))
        self.btn_dettaglio.clicked.connect(
            lambda: self._apri(self.tabella.isin_selezionato()))
        basso.addWidget(self.btn_dettaglio)
        basso.addStretch(1)
        chiudi = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        chiudi.button(QDialogButtonBox.StandardButton.Close).setText(tr("Chiudi"))
        chiudi.rejected.connect(self.reject)
        chiudi.button(QDialogButtonBox.StandardButton.Close).clicked.connect(self.close)
        basso.addWidget(chiudi)
        v.addLayout(basso)

    def mostra(self, cat, valuta: str | None = None) -> None:
        if valuta:
            self.tabella.valuta = valuta
        nomi = {"paesi": tr("Paese"), "settori": tr("Settore"), "aziende": tr("Azienda"),
                "speciale": tr("Voce")}
        voce = tr_testo(cat.etichetta_it)
        self.setWindowTitle(tr("Contributi degli ETF - {voce}", voce=voce))
        self.testa.setText(
            f"<h2 style='margin:0'>{escape(nomi.get(cat.dimensione, tr('Voce')))}: "
            f"{escape(voce)}</h2>"
            "<p style='margin:4px 0'>"
            + tr("<b>{quota}</b> del portafoglio ({esposizione}), formata da <b>{n}</b> ETF. "
                 "Denominatore: valore totale del portafoglio ({valore}). Doppio clic o Invio su "
                 "una riga (o clic su una barra) per aprire il dettaglio dell'ETF.",
                 quota=percentuale(cat.totale_pp, 3),
                 esposizione=importo(cat.totale_esposizione, self.tabella.valuta),
                 n=len(cat.righe), valore=importo(cat.valore_portafoglio, self.tabella.valuta))
            + "</p>")
        self.tabella.mostra(cat)
        self.note.setText("<i>" + " ".join(escape(tr_testo(n)) for n in cat.note) + "</i>"
                          if cat.note else "")

    def _apri(self, isin: str | None) -> None:
        if isin and self._apri_dettaglio is not None:
            self._apri_dettaglio(isin)
