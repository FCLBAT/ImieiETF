"""Finestra "Confronta ETF" (dalla 1.6.0): da 2 a 4 ETF affiancati.

Dati generali (replica e sua fonte, natura della composizione, date, fonte,
qualità, concentrazione), paesi e settori in colonne affiancate (% del FONDO)
e sovrapposizione fra ogni coppia. I calcoli sono in app/analytics/confronto_etf.py.
"""
from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel,
    QListWidget, QListWidgetItem, QPushButton, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout,
)

from app.gui.testo_sicuro import semplice
from app.i18n import tr, tr_testo
from app.utils.formato import percentuale

MIN_ETF, MAX_ETF = 2, 4
#: righe dei dati generali con nomi propri o indirizzi: non si traducono
_SENZA_TRADUZIONE = {"Emittente", "Benchmark", "Fonte"}


class ConfrontoDialog(QDialog):
    def __init__(self, service, parent=None, preselezionati: list[str] | None = None,
                 apri_dettaglio=None):
        super().__init__(parent)
        self.service = service
        self._apri_dettaglio = apri_dettaglio
        self.setWindowTitle(tr("Confronta ETF"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 1200, 780)
        v = QVBoxLayout(self)
        alto = QHBoxLayout()
        sinistra = QVBoxLayout()
        sinistra.addWidget(QLabel(tr("Scegli da {min} a {max} ETF del portafoglio:",
                                     min=MIN_ETF, max=MAX_ETF)))
        self.lista = QListWidget()
        self.lista.setMaximumWidth(380)
        nomi = {}
        try:
            nomi = service.nomi_etf()
        except Exception:                              # noqa: BLE001
            nomi = {}
        pre = {i.upper() for i in (preselezionati or [])}
        for pos in service.portfolio.positions:
            isin = pos.isin.upper()
            it = QListWidgetItem(f"{isin}  {nomi.get(isin, '')}".strip())
            it.setData(Qt.ItemDataRole.UserRole, isin)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if isin in pre else Qt.CheckState.Unchecked)
            self.lista.addItem(it)
        self.lista.itemChanged.connect(lambda _i: self._aggiorna_pulsante())
        sinistra.addWidget(self.lista, 1)
        self.btn_confronta = QPushButton(tr("Confronta"))
        self.btn_confronta.clicked.connect(self.confronta)
        sinistra.addWidget(self.btn_confronta)
        self.avviso = QLabel("")
        self.avviso.setWordWrap(True)
        sinistra.addWidget(self.avviso)
        alto.addLayout(sinistra)
        self.schede = QTabWidget()
        alto.addWidget(self.schede, 1)
        v.addLayout(alto, 1)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        basso = QHBoxLayout()
        basso.addStretch(1)
        chiudi = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        chiudi.button(QDialogButtonBox.StandardButton.Close).setText(tr("Chiudi"))
        chiudi.rejected.connect(self.reject)
        chiudi.button(QDialogButtonBox.StandardButton.Close).clicked.connect(self.accept)
        basso.addWidget(chiudi)
        v.addLayout(basso)
        self.risultato = None
        self._aggiorna_pulsante()
        if MIN_ETF <= len(pre) <= MAX_ETF:
            self.confronta()

    def scelti(self) -> list[str]:
        out = []
        for i in range(self.lista.count()):
            it = self.lista.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                out.append(it.data(Qt.ItemDataRole.UserRole))
        return out

    def _aggiorna_pulsante(self) -> None:
        n = len(self.scelti())
        ok = MIN_ETF <= n <= MAX_ETF
        self.btn_confronta.setEnabled(ok)
        self.avviso.setText("" if ok else
                            tr("Selezionati {n}: servono da {min} a {max} ETF.",
                               n=n, min=MIN_ETF, max=MAX_ETF))

    def confronta(self) -> None:
        isins = self.scelti()
        if not MIN_ETF <= len(isins) <= MAX_ETF:
            return
        try:
            c = self.service.confronta_etf(isins)
        except Exception as exc:                       # noqa: BLE001
            self.avviso.setText(semplice(tr("Confronto non riuscito: {errore}",
                                            errore=tr_testo(str(exc)))))
            return
        self.risultato = c
        while self.schede.count():
            w = self.schede.widget(0)
            self.schede.removeTab(0)
            w.deleteLater()
        intest = [f"{e.nome[:34].rstrip()}\n{e.isin}" for e in c.etf]
        self.tabella_generale = self._tabella(
            [tr("Voce")] + intest,
            [[tr_testo(k)] + (list(vals) if k in _SENZA_TRADUZIONE
                              else [tr_testo(x) for x in vals])
             for k, vals in c.generali])
        self.schede.addTab(self.tabella_generale, tr("Dati generali"))
        for titolo, colonna, righe in ((tr("Paesi"), tr("Paese"), c.paesi),
                                       (tr("Settori"), tr("Settore"), c.settori)):
            dati = [[tr_testo(k)] + ["-" if x is None else percentuale(x, 2) for x in vals]
                    for k, vals in righe]
            self.schede.addTab(self._tabella([colonna] + intest, dati),
                               tr("{titolo} (% del fondo)", titolo=titolo))
        sov = [[f"{s.nome_a[:30]} ({s.etf_a})", f"{s.nome_b[:30]} ({s.etf_b})",
                percentuale(s.quota, 2), str(s.societa_comuni),
                percentuale(s.quota_a_in_b, 2), percentuale(s.quota_b_in_a, 2),
                tr("sì") if s.parziale else tr("no")] for s in c.sovrapposizioni]
        self.schede.addTab(self._tabella(["ETF A", "ETF B", tr("Sovrapposizione"),
                                          tr("Società comuni"), tr("Quota di A presente in B"),
                                          tr("Quota di B presente in A"), tr("Parziale")], sov),
                           tr("Sovrapposizione"))
        note = [tr_testo(n) for n in c.note]
        note.append(tr("Sovrapposizione = somma, società per società, del peso minore fra i due "
                       "ETF (0% nulla in comune, 100% stesso contenuto). Paesi e settori sono "
                       "percentuali di ciascun fondo, non del portafoglio."))
        self.note.setText("<i>" + " ".join(escape(n) for n in note) + "</i>")

    @staticmethod
    def _tabella(intestazioni: list[str], righe: list[list[str]]) -> QTableWidget:
        t = QTableWidget(len(righe), len(intestazioni))
        t.setHorizontalHeaderLabels(intestazioni)
        for r, riga in enumerate(righe):
            for c, val in enumerate(riga):
                it = QTableWidgetItem(str(val))
                if c > 0:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                        | Qt.AlignmentFlag.AlignVCenter)
                t.setItem(r, c, it)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.verticalHeader().setVisible(False)
        t.setWordWrap(True)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        t.resizeColumnsToContents()
        for c in range(1, len(intestazioni)):
            if t.columnWidth(c) > 260:
                t.setColumnWidth(c, 260)
        return t
