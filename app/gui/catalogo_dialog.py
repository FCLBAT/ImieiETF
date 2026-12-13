"""Finestra "Catalogo ETF" (dalla 1.6.0).

Mostra l'inventario dei cataloghi ufficiali degli emittenti supportati
(app/catalogo/inventario.py): una riga per classe (ISIN), con replica
dichiarata e sua fonte, stato nel catalogo, composizione attesa e, se fatta,
la verifica delle posizioni. Si cerca per nome, ISIN o ticker e si filtra per
emittente, replica, stato e verifica. Da qui si aggiunge un ETF al portafoglio.
"""
from __future__ import annotations

from collections import Counter
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QMessageBox, QProgressBar, QPushButton, QTableView, QVBoxLayout,
)

from app.gui.models import Column, ObjectTableModel, SortFilterProxy
from app.gui.testo_sicuro import semplice
from app.i18n import N_, tr, tr_testo
from app.utils.formato import data_ora

#: esito della verifica delle posizioni quando non è stata fatta (anche valore dei filtri)
_NON_ESEGUITA = N_("non eseguita")


class CatalogoDialog(QDialog):
    def __init__(self, service, pool, parent=None, aggiungi=None):
        super().__init__(parent)
        self.service = service
        self.pool = pool
        self._aggiungi = aggiungi
        self._lavoro = False
        self.setWindowTitle(tr("Catalogo ETF degli emittenti supportati"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 1350, 780)
        v = QVBoxLayout(self)
        self.testa = QLabel("")
        self.testa.setWordWrap(True)
        self.testa.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.testa)

        barra = QHBoxLayout()
        self.cerca = QLineEdit()
        self.cerca.setPlaceholderText(tr("Cerca per nome, ISIN o ticker..."))
        self.cerca.setClearButtonEnabled(True)
        barra.addWidget(self.cerca, 1)
        self.filtri: dict[str, QComboBox] = {}
        for chiave, tutti, nome in (
                ("emittente", tr("Emittente: tutti"), tr("Filtro Emittente")),
                ("replica", tr("Replica: tutti"), tr("Filtro Replica")),
                ("stato", tr("Stato: tutti"), tr("Filtro Stato")),
                ("verifica", tr("Verifica: tutti"), tr("Filtro Verifica"))):
            c = QComboBox()
            c.addItem(tutti, None)
            c.setAccessibleName(nome)
            c.currentIndexChanged.connect(lambda _i, k=chiave: self._filtra(k))
            self.filtri[chiave] = c
            barra.addWidget(c)
        v.addLayout(barra)

        self.modello = ObjectTableModel([
            Column(tr("Emittente"), lambda x: x.emittente),
            Column(tr("ISIN (classe)"), lambda x: x.isin),
            Column(tr("Nome"), lambda x: x.nome or ""),
            Column(tr("Fondo"), lambda x: x.fondo or ""),
            Column(tr("Classe"), lambda x: x.classe or ""),
            Column("Ticker", lambda x: x.ticker or ""),
            Column(tr("Domicilio"), lambda x: x.domicilio or ""),
            Column(tr("Perimetro"), lambda x: tr_testo(x.perimetro)),
            Column(tr("Replica"), lambda x: tr_testo(x.replica_etichetta),
                   tooltip=lambda x: tr("Fonte: {fonte}", fonte=tr_testo(x.fonte_replica))
                   + (f" «{x.testo_replica}»" if x.testo_replica else "")),
            Column(tr("Fonte della replica"), lambda x: tr_testo(x.fonte_replica)),
            Column(tr("Leva/inverso"), lambda x: tr_testo(x.leva or "")),
            Column(tr("Stato"), lambda x: tr_testo(x.stato),
                   tooltip=lambda x: (tr("Nome precedente: {nome}.", nome=x.nome_precedente)
                                      + " " if x.nome_precedente else "")
                   + " ".join(tr_testo(n) for n in x.note)),
            Column(tr("Composizione attesa"), lambda x: tr_testo(x.composizione_attesa)),
            Column(tr("Verifica posizioni"),
                   lambda x: tr_testo((x.verifica or {}).get("esito", _NON_ESEGUITA)),
                   tooltip=lambda x: tr_testo((x.verifica or {}).get("dettaglio", ""))
                   or tr("Verifica non eseguita: vedi tools/verifica_catalogo.py")),
            Column(tr("Verificata il"), lambda x: (x.verifica or {}).get("quando", "")),
            Column(tr("In portafoglio"),
                   lambda x: tr("sì") if x.isin in self._in_portafoglio() else ""),
        ])
        self.proxy = SortFilterProxy(self)
        self.proxy.setSourceModel(self.modello)
        self.cerca.textChanged.connect(self.proxy.set_search)
        self.cerca.textChanged.connect(lambda _t: self._conta())
        self.vista = QTableView()
        self.vista.setModel(self.proxy)
        self.vista.setSortingEnabled(True)
        self.vista.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.vista.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.vista.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.vista.verticalHeader().setVisible(False)
        self.vista.setAlternatingRowColors(True)
        self.vista.doubleClicked.connect(lambda _i: self.aggiungi_selezionato())
        v.addWidget(self.vista, 1)
        self.conteggio = QLabel("")
        v.addWidget(self.conteggio)

        basso = QHBoxLayout()
        self.btn_aggiorna = QPushButton(tr("Aggiorna catalogo (online)"))
        self.btn_aggiorna.setToolTip(tr(
            "Rilegge i cataloghi ufficiali (per Xtrackers le mappe del sito pubblicate da DWS per "
            "i motori di ricerca). Può richiedere qualche minuto."))
        self.btn_aggiorna.clicked.connect(self.aggiorna)
        basso.addWidget(self.btn_aggiorna)
        self.btn_ferma = QPushButton(tr("Interrompi"))
        self.btn_ferma.setEnabled(False)
        self.btn_ferma.clicked.connect(self._interrompi)
        basso.addWidget(self.btn_ferma)
        self.progresso = QProgressBar()
        self.progresso.setVisible(False)
        basso.addWidget(self.progresso, 1)
        self.btn_aggiungi = QPushButton(tr("Aggiungi al portafoglio..."))
        self.btn_aggiungi.clicked.connect(self.aggiungi_selezionato)
        basso.addWidget(self.btn_aggiungi)
        self.btn_esporta = QPushButton(tr("Esporta inventario (CSV)..."))
        self.btn_esporta.clicked.connect(self.esporta)
        basso.addWidget(self.btn_esporta)
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(self.close)
        basso.addWidget(chiudi)
        v.addLayout(basso)
        self.voci = []

    # ------------------------------------------------------------- dati
    def _in_portafoglio(self) -> set[str]:
        return {p.isin.upper() for p in self.service.portfolio.positions}

    def ricarica(self) -> None:
        try:
            self.voci = self.service.catalogo()
        except Exception as exc:                       # noqa: BLE001
            self.voci = []
            self.testa.setText(semplice(tr("Catalogo non leggibile: {errore}",
                                           errore=tr_testo(str(exc)))))
            return
        self.modello.set_rows(self.voci)
        self.vista.resizeColumnsToContents()
        for col in (2, 3, 12):
            if self.vista.columnWidth(col) > 330:
                self.vista.setColumnWidth(col, 330)
        for chiave, getter in (("emittente", lambda x: x.emittente),
                               ("replica", lambda x: x.replica_etichetta),
                               ("stato", lambda x: x.stato),
                               ("verifica", lambda x: (x.verifica or {}).get("esito",
                                                                            _NON_ESEGUITA))):
            c = self.filtri[chiave]
            scelto = c.currentData()
            c.blockSignals(True)
            prima = c.itemText(0)
            c.clear()
            c.addItem(prima, None)
            for val in sorted({getter(x) for x in self.voci}):
                # il testo si traduce, il valore del filtro resta quello dell'inventario
                c.addItem(val if chiave == "emittente" else tr_testo(val), val)
            i = c.findData(scelto) if scelto is not None else 0
            c.setCurrentIndex(max(0, i))
            c.blockSignals(False)
        self._testa()
        self._conta()

    def _testa(self) -> None:
        if not self.voci:
            self.testa.setText(tr(
                "<b>Inventario vuoto.</b> Premi «Aggiorna catalogo (online)» per leggere i "
                "cataloghi ufficiali di Amundi, Xtrackers, iShares, SPDR, Vanguard e HSBC. "
                "Una riga per classe di quote (ISIN); fondo e quotazione sono attributi della "
                "classe, non righe in più."))
            return
        per_rep = Counter(x.replica_etichetta for x in self.voci
                          if not x.stato.startswith("non più"))
        per_em = Counter(x.emittente for x in self.voci)
        ultimo = max((x.aggiornato_il or "" for x in self.voci), default="")
        try:
            from datetime import datetime as _dt
            ultimo_it = data_ora(_dt.fromisoformat(ultimo)) if ultimo else tr("mai")
        except ValueError:
            ultimo_it = ultimo[:16] or tr("mai")
        fuori = sum(1 for x in self.voci if not x.perimetro.startswith("UCITS"))
        self.testa.setText(
            tr("<b>{n} classi di ETF</b> in archivio ({emittenti})",
               n=len(self.voci),
               emittenti=", ".join(f"{escape(k)} {n}" for k, n in sorted(per_em.items())))
            + (tr(", di cui {n} fuori perimetro (colonna Perimetro)", n=fuori) if fuori else "")
            + ". "
            + tr("Replica: {repliche}",
                 repliche=", ".join(f"{escape(tr_testo(k))} {n}" for k, n in per_rep.most_common()))
            + ". "
            + tr("Ultima lettura: {data}.", data=ultimo_it) + " "
            + tr("«Presente nel catalogo» non vuol dire «composizione completa disponibile»: "
                 "vedi le colonne «Composizione attesa» e «Verifica posizioni»."))

    def _filtra(self, chiave: str) -> None:
        val = self.filtri[chiave].currentData()
        getter = {"emittente": lambda x: x.emittente, "replica": lambda x: x.replica_etichetta,
                  "stato": lambda x: x.stato,
                  "verifica": lambda x: (x.verifica or {}).get("esito", _NON_ESEGUITA)}[chiave]
        self.proxy.set_filtro(chiave, None if val is None
                              else (lambda x, g=getter, v=val: x is not None and g(x) == v))
        self._conta()

    def _conta(self) -> None:
        self.conteggio.setText(tr("{n} di {totale} righe mostrate. Doppio clic su una riga per "
                                  "aggiungerla al portafoglio.",
                                  n=self.proxy.rowCount(), totale=len(self.voci)))

    def selezionata(self):
        i = self.vista.currentIndex()
        if not i.isValid():
            return None
        return self.modello.object_at(self.proxy.mapToSource(i).row())

    # --------------------------------------------------------- comandi
    def aggiungi_selezionato(self) -> None:
        v = self.selezionata()
        if v is None:
            QMessageBox.information(self, tr("Aggiungi"), tr("Seleziona un ETF nella tabella."))
            return
        if v.isin in self._in_portafoglio():
            QMessageBox.information(self, tr("Aggiungi"),
                                    tr("{isin} è già nel portafoglio.", isin=v.isin))
            return
        importo, ok = QInputDialog.getDouble(
            self, tr("Aggiungi al portafoglio"),
            semplice(tr("Importo in euro per\n{nome} ({isin}):", nome=v.nome or v.isin,
                        isin=v.isin)),
            1000.0, 0.0, 1e12, 2)
        if ok and self._aggiungi is not None:
            self._aggiungi(v.isin, float(importo))
            self.modello.set_rows(self.voci)

    def esporta(self) -> None:
        from app.catalogo.inventario import COLONNE_CSV
        # Dalla 1.12.0 la cartella proposta è quella dei salvataggi: nel programma
        # classico la solita cartella "exports", nell'app del Microsoft Store Documenti.
        from app.config import cartella_salvataggi
        percorso, _ = QFileDialog.getSaveFileName(
            self, tr("Esporta inventario"),
            str(cartella_salvataggi("exports") / "inventario_etf.csv"), "CSV (*.csv)")
        if not percorso:
            return
        from app.exporters.celle import formato_csv
        try:
            with formato_csv(None):          # formato scelto in Impostazioni (dalla 1.8.0)
                scrivi_csv(Path(percorso), self.voci)
        except OSError as exc:
            QMessageBox.critical(self, tr("Esporta"),
                                 semplice(tr("File non scritto: {errore}",
                                             errore=tr_testo(str(exc)))))
            return
        QMessageBox.information(self, tr("Esporta"),
                                tr("Inventario salvato in\n{percorso}\n({righe} righe, "
                                   "{colonne} colonne).", percorso=percorso,
                                   righe=len(self.voci), colonne=len(COLONNE_CSV)))

    def aggiorna(self) -> None:
        if self._lavoro:
            return
        finestra = self.parent()
        if finestra is not None and getattr(finestra, "_busy", False):
            QMessageBox.information(self, tr("Catalogo"),
                                    tr("Attendi la fine dell'operazione in corso."))
            return
        from app.gui.workers import CatalogoWorker
        self._lavoro = True
        self.btn_aggiorna.setEnabled(False)
        self.btn_ferma.setEnabled(True)
        self.progresso.setVisible(True)
        self.progresso.setRange(0, 0)
        if finestra is not None and hasattr(finestra, "_set_busy"):
            finestra._set_busy(True, tr("Lettura dei cataloghi ufficiali..."))
        w = CatalogoWorker(self.service)
        w.signals.progress.connect(self._avanza)
        w.signals.finished.connect(self._fatto)
        w.signals.failed.connect(self._errore)
        self.pool.start(w)

    def _interrompi(self) -> None:
        if hasattr(self.service, "request_cancel"):
            self.service.request_cancel()
        self.btn_ferma.setEnabled(False)
        self.conteggio.setText(tr("Interruzione richiesta: termina la richiesta in corso..."))

    def _avanza(self, i: int, n: int, chi: str, msg: str) -> None:
        if n:
            self.progresso.setRange(0, n)
            self.progresso.setValue(i)
        else:
            self.progresso.setRange(0, 0)
        self.conteggio.setText(semplice(f"{chi}: {tr_testo(msg)}"))

    def _fine_lavoro(self) -> None:
        self._lavoro = False
        self.btn_aggiorna.setEnabled(True)
        self.btn_ferma.setEnabled(False)
        self.progresso.setVisible(False)
        finestra = self.parent()
        if finestra is not None and hasattr(finestra, "_set_busy"):
            finestra._set_busy(False)

    def _fatto(self, esito) -> None:
        self._fine_lavoro()
        self.ricarica()
        c = esito.get("conteggi", {})
        testo = tr("Catalogo aggiornato: {voci} classi lette; nuove {nuovi}, già note "
                   "{presenti}, non più nel catalogo {spariti}, nome cambiato {rinominati}.",
                   voci=esito.get("voci", 0), nuovi=c.get("nuovi", 0),
                   presenti=c.get("presenti", 0), spariti=c.get("spariti", 0),
                   rinominati=c.get("rinominati", 0))
        if esito.get("interrotto"):
            testo += " " + tr("Lettura interrotta: gli emittenti non completati restano come "
                              "prima.")
        if esito.get("errori"):
            testo += " " + tr("Non letti: {errori}", errori="; ".join(
                f"{k} ({tr_testo(v)})" for k, v in esito["errori"].items()))
        QMessageBox.information(self, tr("Catalogo"), semplice(testo))

    def _errore(self, testo: str) -> None:
        self._fine_lavoro()
        QMessageBox.warning(self, tr("Catalogo"),
                            semplice(tr("Aggiornamento non riuscito: {errore}", errore=testo)))


def scrivi_csv(percorso: Path, voci) -> None:
    from app.catalogo.inventario import scrivi_csv as _scrivi
    _scrivi(percorso, voci)
