"""Finestra "Importa dal broker" (dalla 1.5.0). Vedi app.importazione.broker."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
    QRadioButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from app.gui.dialogs import italiano
from app.gui.testo_sicuro import semplice
from app.importazione.broker import (
    ETICHETTE, FileNonLeggibile, broker_riconosciuto, estrai_righe, leggi_file,
    numeri_ambigui, proponi_mappatura, trova_intestazione, unisci_doppioni,
)
from app.i18n import tr, tr_testo, trn
from app.utils.formato import importo, numero, separatore_decimale


class ImportaBrokerDialog(QDialog):
    #: dalla 1.5.0 anche la valuta: con un controvalore non in euro la riga lo segnala
    CAMPI = ["isin", "quantita", "valore", "nome", "prezzo", "valuta"]

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle(tr("Importa il portafoglio dal file del broker"))
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 1100, 760)
        self.righe_file: list[list] = []
        self.righe = []
        self.voci: list[dict] = []
        self.sostituisci = False
        v = QVBoxLayout(self)
        intro = QLabel(tr(
            "<b>Scarica dal sito del tuo broker l'elenco dei titoli in portafoglio</b> (Fineco, "
            "Directa, Degiro o altri: CSV o Excel) e aprilo qui. Il programma riconosce le "
            "colonne ISIN, quantità e controvalore; controlla l'anteprima, togli la spunta "
            "alle righe che non sono ETF e premi OK. Il file resta sul tuo computer."))
        intro.setWordWrap(True)
        v.addWidget(intro)
        riga = QHBoxLayout()
        self.percorso = QLineEdit()
        self.percorso.setReadOnly(True)
        b = QPushButton(tr("Scegli file..."))
        b.clicked.connect(self._scegli)
        riga.addWidget(self.percorso, 1)
        riga.addWidget(b)
        v.addLayout(riga)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        v.addWidget(self.info)

        box = QGroupBox(tr("Colonne del file (correggile se il riconoscimento non è giusto)"))
        f = QFormLayout(box)
        self.intestazione = QSpinBox()
        self.intestazione.setRange(1, 1)
        self.intestazione.valueChanged.connect(self._cambia_intestazione)
        f.addRow(tr("Riga di intestazione:"), self.intestazione)
        self.combo: dict[str, QComboBox] = {}
        for campo in self.CAMPI:
            c = QComboBox()
            c.currentIndexChanged.connect(self._anteprima)
            self.combo[campo] = c
            f.addRow(tr_testo(ETICHETTE[campo]) + ":", c)
        self.decimale = QComboBox()
        # la scelta si rilegge per posizione (currentIndex), non dal testo
        self.decimale.addItems([tr("Automatico"), tr("Virgola (1.234,56)"),
                                tr("Punto (1,234.56)")])
        self.decimale.currentIndexChanged.connect(self._anteprima)
        f.addRow(tr("Numeri scritti con:"), self.decimale)
        v.addWidget(box)
        # Dalla 1.7.0: avviso ben visibile (prima era solo un suggerimento sul
        # menu) quando il file non dice se "1.500" vuol dire 1500 o 1,5.
        self.avviso = QLabel("")
        self.avviso.setWordWrap(True)
        self.avviso.setStyleSheet("background:#fef3c7; color:#78350f; padding:6px 8px;"
                                  "border:1px solid #f59e0b; border-radius:4px;")
        self.avviso.setVisible(False)
        v.addWidget(self.avviso)

        modo = QHBoxLayout()
        modo.addWidget(QLabel(tr("Importo di ogni ETF:")))
        self.da_valore = QRadioButton(tr("dal controvalore del file (euro)"))
        self.da_quote = QRadioButton(tr("dalle quote x NAV ufficiale (si aggiorna da solo)"))
        self.da_valore.setChecked(True)
        self.da_valore.toggled.connect(self._anteprima)
        modo.addWidget(self.da_valore)
        modo.addWidget(self.da_quote)
        modo.addStretch(1)
        v.addLayout(modo)

        self.tabella = QTableWidget(0, 6)
        self.tabella.setHorizontalHeaderLabels([tr("Importa"), "ISIN", tr("Nome"),
                                                tr("Quantità"), tr("Controvalore"), tr("Note")])
        self.tabella.verticalHeader().setVisible(False)
        self.tabella.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabella.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.tabella, 1)
        sel = QHBoxLayout()
        b1 = QPushButton(tr("Seleziona tutto"))
        b1.clicked.connect(lambda: self._seleziona(True))
        b2 = QPushButton(tr("Deseleziona tutto"))
        b2.clicked.connect(lambda: self._seleziona(False))
        sel.addWidget(b1)
        sel.addWidget(b2)
        sel.addStretch(1)
        self.totale = QLabel("")
        sel.addWidget(self.totale)
        v.addLayout(sel)

        dest = QHBoxLayout()
        dest.addWidget(QLabel(tr("Nel portafoglio:")))
        self.unisci = QRadioButton(tr("aggiungi gli ETF e aggiorna quelli già presenti"))
        self.rimpiazza = QRadioButton(tr("sostituisci tutto il portafoglio (con copia di "
                                         "sicurezza)"))
        self.unisci.setChecked(True)
        dest.addWidget(self.unisci)
        dest.addWidget(self.rimpiazza)
        dest.addStretch(1)
        v.addLayout(dest)
        bottoni = italiano(QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                            | QDialogButtonBox.StandardButton.Cancel))
        bottoni.accepted.connect(self._accetta)
        bottoni.rejected.connect(self.reject)
        # Dalla 1.7.0 OK si accende solo con almeno una riga spuntata (prima,
        # senza file, portava solo al messaggio "Spunta almeno un ETF").
        self.btn_ok = bottoni.button(QDialogButtonBox.StandardButton.Ok)
        self.btn_ok.setEnabled(False)
        self.btn_ok.setToolTip(tr("Scegli il file del broker e spunta gli ETF da importare."))
        v.addWidget(bottoni)
        self.tabella.itemChanged.connect(lambda _it: self._conta())

    # ------------------------------------------------------------- file
    def _scegli(self) -> None:
        p, _ = QFileDialog.getOpenFileName(
            self, tr("File del portafoglio esportato dal broker"), str(Path.home()),
            tr("File del broker") + " (*.csv *.txt *.xlsx *.xls);;" + tr("Tutti i file") + " (*)")
        if p:
            self.carica(p)

    def carica(self, percorso: str) -> bool:
        try:
            righe, formato = leggi_file(percorso)
        except (FileNonLeggibile, OSError) as exc:
            QMessageBox.warning(self, tr("File non leggibile"), semplice(tr_testo(str(exc))))
            return False
        if not righe:
            QMessageBox.warning(self, tr("File vuoto"), tr("Il file non contiene righe."))
            return False
        self.righe_file = righe
        self.percorso.setText(percorso)
        h = trova_intestazione(righe)
        self.intestazione.blockSignals(True)
        self.intestazione.setRange(1, max(1, min(len(righe), 60)))
        self.intestazione.setValue(h + 1)
        self.intestazione.blockSignals(False)
        self._imposta_colonne(h)
        broker = broker_riconosciuto(righe[h])
        self.info.setText(tr("File {formato}, {n} righe.", formato=formato.upper(), n=len(righe))
                          + " "
                          + (tr("Intestazioni tipiche di <b>{broker}</b>.", broker=broker)
                             if broker else
                             tr("Formato generico: colonne riconosciute per nome.")))
        self._anteprima()
        return True

    def _imposta_colonne(self, h: int) -> None:
        intest = [str(c) if c is not None else "" for c in self.righe_file[h]]
        m = proponi_mappatura(self.righe_file[h])
        for campo, c in self.combo.items():
            c.blockSignals(True)
            c.clear()
            c.addItem(tr("(nessuna)"), None)
            for i, t in enumerate(intest):
                c.addItem(f"{i + 1}: {t}" if t else f"{i + 1}: {tr('(senza nome)')}", i)
            idx = m.get(campo)
            c.setCurrentIndex(0 if idx is None else idx + 1)
            c.blockSignals(False)

    def _cambia_intestazione(self) -> None:
        if not self.righe_file:
            return
        self._imposta_colonne(self.intestazione.value() - 1)
        self._anteprima()

    def mappatura(self) -> dict[str, int]:
        return {campo: c.currentData() for campo, c in self.combo.items()
                if c.currentData() is not None}

    # -------------------------------------------------------- anteprima
    def _anteprima(self) -> None:
        if not self.righe_file:
            return
        dec = {0: None, 1: ",", 2: "."}[self.decimale.currentIndex()]
        h = self.intestazione.value() - 1
        noti = set()
        try:
            candidati = [str(r[self.mappatura()["isin"]]).strip().upper()
                         for r in self.righe_file[h + 1:]
                         if "isin" in self.mappatura() and len(r) > self.mappatura()["isin"]]
            noti = self.service.isin_noti_cataloghi([c for c in candidati if len(c) == 12])
        except Exception:                             # noqa: BLE001
            noti = set()
        righe, usato = estrai_righe(self.righe_file, h, self.mappatura(), decimale=dec,
                                    isin_noti=noti)
        self.righe = unisci_doppioni(righe)
        ambiguo = False
        if dec is None:
            testo = {",": tr("virgola decimale (1.234,56)"), ".": tr("punto decimale (1,234.56)"),
                     None: tr("non determinabile dal file: verifica i numeri e scegli il "
                              "formato")}[usato]
            self.decimale.setToolTip(tr("Riconosciuto: {formato}", formato=testo))
            if usato is None:
                m = self.mappatura()
                campione = [r[m[c]] for r in self.righe_file[h + 1:]
                            for c in ("valore", "quantita", "prezzo") if c in m and m[c] < len(r)]
                ambiguo = numeri_ambigui(campione)
        if ambiguo:
            self.avviso.setText(tr(
                "<b>Formato dei numeri da scegliere.</b> Dal file non si capisce se i numeri usano "
                "la virgola o il punto per i decimali (per esempio «1.500» può valere 1500 oppure "
                "1,5). Scegli il formato in <b>Numeri scritti con</b> e controlla quantità e "
                "controvalori nell'anteprima: finché non lo fai nessuna riga è spuntata."))
        elif dec is None and usato is not None:
            self.avviso.setText(
                tr("Numeri riconosciuti con la <b>virgola decimale</b> (1.234,56): controlla "
                   "quantità e controvalori nell'anteprima; se sono sbagliati scegli il formato "
                   "in <b>Numeri scritti con</b>.") if usato == "," else
                tr("Numeri riconosciuti con il <b>punto decimale</b> (1,234.56): controlla "
                   "quantità e controvalori nell'anteprima; se sono sbagliati scegli il formato "
                   "in <b>Numeri scritti con</b>."))
        self.avviso.setVisible(ambiguo or (dec is None and usato is not None))
        self.avviso.setStyleSheet(
            "background:#fef3c7; color:#78350f; padding:6px 8px; border:1px solid #f59e0b;"
            "border-radius:4px;" if ambiguo else
            "background:#eff6ff; color:#1e3a8a; padding:6px 8px; border:1px solid #93c5fd;"
            "border-radius:4px;")
        self.tabella.blockSignals(True)
        self.tabella.setRowCount(0)
        for r in self.righe:
            i = self.tabella.rowCount()
            self.tabella.insertRow(i)
            spunta = QTableWidgetItem("")
            spunta.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            ok = r.importabile and r.etf_probabile and not ambiguo
            if self.da_quote.isChecked() and not (r.quantita or 0) > 0:
                ok = False
            if self.da_valore.isChecked() and not (r.valore or 0) > 0:
                ok = False
            spunta.setCheckState(Qt.CheckState.Checked if ok else Qt.CheckState.Unchecked)
            if not r.importabile:
                spunta.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tabella.setItem(i, 0, spunta)
            note = [tr_testo(x) for x in r.note]
            if r.importabile and not r.etf_probabile:
                note.append(tr("forse non è un ETF: spunta se lo è"))
            valori = [r.isin or "", r.nome,
                      "" if r.quantita is None
                      else numero(r.quantita, 4).rstrip("0").rstrip(separatore_decimale()),
                      "" if r.valore is None else importo(r.valore),
                      "; ".join(note)]
            for col, testo in enumerate(valori, start=1):
                it = QTableWidgetItem(testo)
                if col in (3, 4):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.tabella.setItem(i, col, it)
        self.tabella.blockSignals(False)
        self.tabella.resizeColumnToContents(1)
        self._conta()

    def _seleziona(self, stato: bool) -> None:
        for i, r in enumerate(self.righe):
            it = self.tabella.item(i, 0)
            if it is not None and r.importabile:
                it.setCheckState(Qt.CheckState.Checked if stato else Qt.CheckState.Unchecked)

    def scelte(self) -> list:
        out = []
        for i, r in enumerate(self.righe):
            it = self.tabella.item(i, 0)
            if it is not None and it.checkState() == Qt.CheckState.Checked and r.importabile:
                out.append(r)
        return out

    def _conta(self) -> None:
        s = self.scelte()
        tot = sum(r.valore or 0.0 for r in s)
        self.totale.setText(trn(len(s), "{n} riga scelta; controvalore {totale}",
                                "{n} righe scelte; controvalore {totale}", totale=importo(tot)))
        if hasattr(self, "btn_ok"):
            self.btn_ok.setEnabled(bool(s))

    def _accetta(self) -> None:
        scelte = self.scelte()
        if not scelte:
            QMessageBox.information(self, tr("Nessuna riga"),
                                    tr("Spunta almeno un ETF da importare."))
            return
        voci, scartati = [], []
        for r in scelte:
            if self.da_quote.isChecked():
                if not (r.quantita or 0) > 0:
                    scartati.append(r.isin)
                    continue
                voci.append({"isin": r.isin, "importo": r.valore or 0.0, "quote": r.quantita})
            else:
                if not (r.valore or 0) > 0:
                    scartati.append(r.isin)
                    continue
                voci.append({"isin": r.isin, "importo": r.valore, "quote": None})
        if scartati:
            QMessageBox.warning(self, tr("Righe senza dati"),
                                tr("Queste righe non hanno la quantità e non vengono importate: "
                                   "{isin}", isin=", ".join(scartati))
                                if self.da_quote.isChecked() else
                                tr("Queste righe non hanno il controvalore e non vengono "
                                   "importate: {isin}", isin=", ".join(scartati)))
        if not voci:
            return
        self.voci = voci
        self.sostituisci = self.rimpiazza.isChecked()
        self.accept()
