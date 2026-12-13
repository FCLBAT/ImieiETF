"""Finestre di dialogo: aggiunta ETF, import manuale, dettaglio società, impostazioni."""
from __future__ import annotations

from html import escape
from math import isfinite

from datetime import date

from PySide6.QtCore import QDate, Qt, QUrl
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
    QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)

from app.config import NOME_PROGRAMMA, SETTINGS
from app.gui.testo_sicuro import PaginaSicura, semplice
from app.i18n import N_, tr, trn, tr_testo  # noqa: F401
from app.providers.manual import AUTO_COLUMNS, auto_mapping, guess_header_row, read_table
from app.analytics.normalization import paese_it, settore_it
from app.utils.formato import data_ora, importo, numero, percentuale, separatore_decimale
from app.utils.parsing import is_valid_isin, parse_importo


def _num_item(testo: str) -> QTableWidgetItem:
    """Cella numerica allineata a destra, come nelle tabelle principali."""
    it = QTableWidgetItem(testo)
    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return it


def italiano(box: QDialogButtonBox) -> QDialogButtonBox:
    """Testi dei pulsanti standard nella lingua dell'interfaccia, indipendenti
    dalle traduzioni di Qt (il nome è rimasto quello di quando erano solo in italiano)."""
    testi = {QDialogButtonBox.StandardButton.Ok: tr("OK"),
             QDialogButtonBox.StandardButton.Cancel: tr("Annulla"),
             QDialogButtonBox.StandardButton.Close: tr("Chiudi"),
             QDialogButtonBox.StandardButton.Yes: tr("Sì"),
             QDialogButtonBox.StandardButton.No: tr("No")}
    for std, testo in testi.items():
        b = box.button(std)
        if b is not None:
            b.setText(testo)
    return box




class AddETFDialog(QDialog):
    """Inserimento di uno o più ETF: ISIN + importo (o numero di quote) (+ hint opzionale)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Aggiungi ETF"))
        self.setMinimumWidth(600)
        v = QVBoxLayout(self)

        spiegazione = QLabel(
            "<b>" + tr("Inserisci ISIN e importo investito.") + "</b><br>"
            + tr("Un ETF per riga, separando ISIN e cifra con uno spazio, un tab "
                 "o un punto e virgola. Importi all'italiana: 25000, 25.000 o 25.000,50.")
            + "<br>" + tr("Esempio:") + "<br><code>IE00B4L5Y983 25000<br>IE00B5BMR087 15000<br>"
            "IE00B6YX5C33 120q</code><br>"
            "<small>" + tr("Facoltativo: una cifra seguita da <b>q</b> (es. 120q) è un <b>numero di "
                           "quote</b>: l'importo si calcola da quote x NAV ufficiale dell'emittente, "
                           "convertito in euro con il cambio BCE, a ogni aggiornamento.") + "</small>")
        spiegazione.setWordWrap(True)
        v.addWidget(spiegazione)

        modo = QHBoxLayout()
        modo.addWidget(QLabel(tr("Le cifre senza «q» sono:")))
        self.modo = QComboBox()
        self.modo.addItems([tr("Importi in euro"), tr("Numeri di quote (importo dal NAV ufficiale)")])
        modo.addWidget(self.modo, 1)
        v.addLayout(modo)

        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("IE00B4L5Y983 25000")
        self.text.setMinimumHeight(150)
        v.addWidget(self.text)

        hintbox = QGroupBox(tr("Opzionale: identificativo fondo per provider senza ricerca automatica"))
        f = QFormLayout(hintbox)
        self.hint = QLineEdit()
        self.hint.setPlaceholderText(tr("es. 'smh' per VanEck, il numero del prodotto per iShares o Vanguard"))
        f.addRow(tr("Hint (si applica all'ultima riga):"), self.hint)
        v.addWidget(hintbox)

        self.buttons = italiano(QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                                 QDialogButtonBox.StandardButton.Cancel))
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)
        #: (isin, importo, hint) oppure (isin, importo provvisorio, hint, quote)
        self.positions: list[tuple] = []

    @staticmethod
    def leggi_quote(testo: str) -> tuple[float | None, str | None]:
        """'120' / '12,5' / '1.200' -> quote (valore, errore)."""
        import re as _re
        t = (testo or "").strip().replace("\u00a0", "")
        if not t:
            return None, tr("numero di quote mancante")
        from app.i18n import lingua
        if lingua() == "en":
            t = t.replace(",", "")          # 1,200.5: in inglese la virgola separa le migliaia
        elif "," in t:
            t = t.replace(".", "").replace(",", ".")
        elif _re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
            t = t.replace(".", "")
        try:
            q = float(t)
        except ValueError:
            return None, tr("'{testo}' non è un numero di quote valido", testo=testo)
        if not (q > 0) or q == float("inf"):
            return None, tr("il numero di quote deve essere positivo")
        return q, None

    def _accept(self) -> None:
        out: list[tuple] = []
        errors: list[str] = []
        quote_predefinite = self.modo.currentIndex() == 1
        for n, line in enumerate(self.text.toPlainText().splitlines(), start=1):
            line = line.strip()
            if not line:
                continue
            parts = [p for p in line.replace(";", " ").replace("\t", " ").split(" ") if p]
            if len(parts) < 2:
                errors.append(tr("Riga {n}: manca l'importo.", n=n))
                continue
            isin = parts[0].strip().upper()
            if not is_valid_isin(isin):
                errors.append(tr("Riga {n}: '{isin}' non è un ISIN valido "
                                 "(12 caratteri, controllo della cifra finale).", n=n, isin=isin))
                continue
            cifra = "".join(parts[1:])
            in_quote = quote_predefinite
            basso = cifra.lower()
            for suffisso in ("quote", "q"):
                if basso.endswith(suffisso):
                    cifra, in_quote = cifra[:-len(suffisso)], True
                    break
            if in_quote:
                q, errore = self.leggi_quote(cifra)
                if errore:
                    errors.append(tr("Riga {n}: {errore}.", n=n, errore=errore))
                    continue
                out.append((isin, 0.0, None, q))
                continue
            amount, errore = parse_importo(cifra)
            if errore:
                errors.append(tr("Riga {n}: {errore}.", n=n, errore=tr_testo(errore)))
                continue
            out.append((isin, amount, None))
        if errors:
            QMessageBox.warning(self, tr("Dati non validi"), semplice("\n".join(errors[:12])))
            return
        if not out:
            QMessageBox.warning(self, tr("Nessun ETF"), tr("Inserisci almeno un ETF."))
            return
        hint = self.hint.text().strip() or None
        if hint:
            ultima = list(out[-1])
            ultima[2] = hint
            out[-1] = tuple(ultima)
        self.positions = out
        self.accept()


class ModificaETFDialog(QDialog):
    """Modifica di un ETF già nel portafoglio (dalla 1.6.2): ISIN, importo o quote, hint."""

    def __init__(self, isin: str, nome: str, importo_attuale: float, quote: float | None,
                 hint: str | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Modifica ETF"))
        self.setMinimumWidth(520)
        self.isin_iniziale = isin.strip().upper()
        v = QVBoxLayout(self)
        testa = QLabel(f"<b>{escape(nome or self.isin_iniziale)}</b>")
        testa.setWordWrap(True)
        v.addWidget(testa)

        f = QFormLayout()
        self.isin = QLineEdit(self.isin_iniziale)
        self.isin.setMaxLength(12)
        self.isin.setToolTip(tr("Cambialo solo se avevi scritto l'ISIN sbagliato: l'ETF resta "
                                "nella stessa riga e i dati si riscaricano con 'Aggiorna dati'"))
        f.addRow("ISIN:", self.isin)
        self.modo = QComboBox()
        self.modo.addItems([tr("Importo in euro"), tr("Numero di quote (importo dal NAV ufficiale)")])
        f.addRow(tr("Inserito come:"), self.modo)
        self.importo = QLineEdit(numero(importo_attuale, 2))
        self.etichetta_importo = QLabel(tr("Importo in euro:"))
        f.addRow(self.etichetta_importo, self.importo)
        self.quote = QLineEdit("" if quote is None else
                               numero(quote, 4).rstrip("0").rstrip(separatore_decimale()))
        self.quote.setPlaceholderText(tr("es. 120 oppure 12,5"))
        self.etichetta_quote = QLabel(tr("Numero di quote:"))
        f.addRow(self.etichetta_quote, self.quote)
        self.hint = QLineEdit(hint or "")
        self.hint.setPlaceholderText(tr("facoltativo: es. 'smh' per VanEck"))
        self.hint.setToolTip(tr("Identificativo del fondo per gli emittenti senza ricerca "
                                "automatica. Di norma si lascia vuoto."))
        f.addRow(tr("Hint (facoltativo):"), self.hint)
        v.addLayout(f)
        self.nota = QLabel("")
        self.nota.setWordWrap(True)
        self.nota.setStyleSheet("color:#334155;")
        v.addWidget(self.nota)

        self.buttons = italiano(QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                                 QDialogButtonBox.StandardButton.Cancel))
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)
        self.modo.currentIndexChanged.connect(self._mostra_campi)
        self.modo.setCurrentIndex(1 if quote is not None else 0)
        self._mostra_campi()
        #: risultato: (nuovo ISIN, importo oppure None, quote oppure None, hint oppure None)
        self.esito: tuple | None = None

    def _mostra_campi(self) -> None:
        in_quote = self.modo.currentIndex() == 1
        self.quote.setVisible(in_quote)
        self.etichetta_quote.setVisible(in_quote)
        self.importo.setVisible(not in_quote)
        self.etichetta_importo.setVisible(not in_quote)
        self.nota.setText(
            tr("L'importo si calcola da quote x NAV ufficiale dell'emittente, convertito in euro "
               "con il cambio BCE, a ogni aggiornamento.") if in_quote else
            tr("L'importo resta quello scritto qui finché non lo cambi."))

    def _accept(self) -> None:
        isin = self.isin.text().strip().upper()
        if not is_valid_isin(isin):
            QMessageBox.warning(self, tr("ISIN non valido"),
                                tr("'{isin}' non è un ISIN valido (12 caratteri, controllo "
                                   "della cifra finale).", isin=isin))
            return
        hint = self.hint.text().strip() or None
        if self.modo.currentIndex() == 1:
            q, errore = AddETFDialog.leggi_quote(self.quote.text())
            if errore:
                QMessageBox.warning(self, tr("Quote non valide"),
                                    f"{errore[:1].upper()}{errore[1:]}.")
                return
            self.esito = (isin, None, q, hint)
        else:
            valore, errore = parse_importo(self.importo.text())
            if errore:
                errore = tr_testo(errore)
                QMessageBox.warning(self, tr("Importo non valido"),
                                    f"{errore[:1].upper()}{errore[1:]}.")
                return
            self.esito = (isin, valore, None, hint)
        self.accept()


#: file ancora in scrittura dai browser
_SCARICAMENTO_IN_CORSO = (".crdownload", ".part", ".partial", ".download", ".tmp")


def trova_download(cartella: str, prefisso: str, dal: float) -> str | None:
    """Dalla 1.11.0: il file più recente della cartella il cui nome inizia con
    `prefisso` (senza distinguere maiuscole), modificato dopo `dal` (secondi
    dell'epoca). Si ignorano i file che il browser sta ancora scaricando."""
    from pathlib import Path
    if not cartella or not prefisso:
        return None
    base = Path(cartella)
    if not base.is_dir():
        return None
    pref = prefisso.lower()
    candidati = []
    try:
        voci = list(base.iterdir())
    except OSError:
        return None
    for f in voci:
        nome = f.name.lower()
        if (not nome.startswith(pref) or nome.endswith(_SCARICAMENTO_IN_CORSO)
                or f.suffix.lower() not in (".xlsx", ".xls", ".csv")):
            continue
        try:
            st = f.stat()
        except OSError:
            continue
        if st.st_mtime >= dal:
            candidati.append((st.st_mtime, str(f)))
    return max(candidati)[1] if candidati else None


class ManualImportDialog(QDialog):
    """Import manuale di un file holdings con mappatura colonne."""

    #: (campo, etichetta): le etichette si traducono quando si mostrano
    FIELDS = [("name", N_("Nome titolo (obbligatorio)")), ("weight", N_("Peso % (obbligatorio)")),
              ("isin", N_("ISIN titolo")), ("ticker", N_("Ticker")), ("country", N_("Paese")),
              ("sector", N_("Settore")), ("currency", N_("Valuta")),
              ("asset_type", N_("Tipo strumento")), ("shares", N_("Quantità")),
              ("market_value", N_("Valore di mercato")), ("sedol", "SEDOL"),
              ("cusip", "CUSIP")]

    #: Dalla 1.11.0: per quanto tempo si cerca il file scaricato dal browser
    ATTESA_DOWNLOAD_MS = 5 * 60 * 1000
    INTERVALLO_CONTROLLO_MS = 1500

    def __init__(self, isin: str, parent=None, fonte: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Import manuale holdings - {isin}", isin=isin))
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 940, 680)
        self.isin = isin
        self.rows: list[list] = []
        self.path: str | None = None
        self.fonte = fonte or None
        self.formato: str | None = None
        self._attesa_dal: float | None = None
        self._dimensioni: dict[str, int] = {}

        v = QVBoxLayout(self)
        intro = QLabel(
            "<b>" + tr("Rete di sicurezza.") + "</b> "
            + tr("Scarica il file holdings dal sito ufficiale "
                 "dell'emittente (CSV o XLSX) e caricalo qui. Le colonne vengono "
                 "riconosciute automaticamente e puoi correggerle a mano."))
        intro.setWordWrap(True)
        v.addWidget(intro)

        # Dalla 1.11.0: emittenti che non consentono il download ai programmi
        self.btn_sito = None
        self.stato_download = QLabel("")
        self.stato_download.setWordWrap(True)
        if self.fonte:
            box = QGroupBox(self.fonte.get("emittente") or "")
            bl = QVBoxLayout(box)
            spiega = QLabel(" ".join(t for t in (tr_testo(self.fonte.get("motivo") or ""),
                                                 tr_testo(self.fonte.get("istruzioni") or ""))
                                     if t))
            spiega.setWordWrap(True)
            bl.addWidget(spiega)
            if self.fonte.get("url"):
                riga = QHBoxLayout()
                self.btn_sito = QPushButton(tr("Scarica dal sito dell'emittente"))
                self.btn_sito.clicked.connect(self._apri_sito)
                riga.addWidget(self.btn_sito)
                riga.addWidget(self.stato_download, 1)
                bl.addLayout(riga)
            v.addWidget(box)
        from PySide6.QtCore import QTimer
        self._timer = QTimer(self)
        self._timer.setInterval(self.INTERVALLO_CONTROLLO_MS)
        self._timer.timeout.connect(self._cerca_download)

        self.formato_label = QLabel("")
        self.formato_label.setWordWrap(True)
        self.formato_label.setVisible(False)

        h = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setReadOnly(True)
        btn = QPushButton(tr("Scegli file..."))
        btn.clicked.connect(self._choose)
        h.addWidget(self.path_edit, 1)
        h.addWidget(btn)
        v.addLayout(h)
        v.addWidget(self.formato_label)

        form = QFormLayout()
        self.header_spin = QSpinBox()
        self.header_spin.setMinimum(1)
        self.header_spin.setMaximum(200)
        self.header_spin.valueChanged.connect(self._refresh_preview)
        form.addRow(tr("Riga delle intestazioni:"), self.header_spin)

        self.date_check = QCheckBox(tr("Imposta manualmente la data delle holdings"))
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        from app.i18n import lingua
        self.date_edit.setDisplayFormat("dd.MM.yyyy" if lingua() == "de" else "dd/MM/yyyy")
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setEnabled(False)
        self.date_check.toggled.connect(self.date_edit.setEnabled)
        dh = QHBoxLayout()
        dh.addWidget(self.date_check)
        dh.addWidget(self.date_edit)
        dh.addStretch(1)
        form.addRow(tr("Data holdings:"), self._wrap(dh))
        v.addLayout(form)

        # Dalla 1.7.0 su due colonne: in una sola la finestra era alta 680 pixel
        # anche al minimo e su uno schermo 1366x768 i pulsanti uscivano di sotto.
        self.map_box = QGroupBox(tr("Mappatura colonne"))
        self.map_form = QGridLayout(self.map_box)
        self.combos: dict[str, QComboBox] = {}
        meta = (len(self.FIELDS) + 1) // 2
        for i, (key, label) in enumerate(self.FIELDS):
            cb = QComboBox()
            self.combos[key] = cb
            riga, colonna = i % meta, 2 * (i // meta)
            self.map_form.addWidget(QLabel(tr(label)), riga, colonna)
            self.map_form.addWidget(cb, riga, colonna + 1)
        self.map_form.setColumnStretch(1, 1)
        self.map_form.setColumnStretch(3, 1)
        v.addWidget(self.map_box)

        self.preview = QTableWidget()
        self.preview.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preview.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Interactive)
        v.addWidget(QLabel(tr("Anteprima (prime 12 righe dopo l'intestazione):")))
        v.addWidget(self.preview, 1)

        self.buttons = italiano(QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                                 QDialogButtonBox.StandardButton.Cancel))
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
        v.addWidget(self.buttons)

        self.result_mapping: dict[str, int] = {}
        self.result_header_row = 0
        self.result_date: date | None = None

    @staticmethod
    def _wrap(layout) -> QWidget:
        w = QWidget()
        w.setLayout(layout)
        return w

    @staticmethod
    def cartella_download() -> str:
        from PySide6.QtCore import QStandardPaths
        return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)

    def _choose(self) -> None:
        # con un emittente "solo manuale" si parte dalla cartella Download
        cartella = self.cartella_download() if self.fonte else ""
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Seleziona il file holdings"), cartella,
            tr("Fogli e CSV") + " (*.csv *.xlsx *.xls *.txt);;" + tr("Tutti i file") + " (*)")
        if not path:
            return
        self.carica_file(path)

    def carica_file(self, path: str, *, avvisa: bool = True) -> bool:
        """Legge il file scelto (o trovato nella cartella Download) e prepara l'anteprima."""
        from app.providers.manual import controlla_nome_file, formato_riconosciuto
        try:
            controlla_nome_file(self.isin, path)
            rows, fmt = read_table(path)
        except Exception as exc:
            if avvisa:
                QMessageBox.critical(self, tr("File non leggibile"), semplice(tr_testo(str(exc))))
            return False
        if not rows:
            if avvisa:
                QMessageBox.warning(self, tr("File vuoto"), tr("Il file non contiene righe."))
            return False
        self.path = path
        self.rows = rows
        self.path_edit.setText(path)
        self.formato = formato_riconosciuto(rows) if fmt == "xlsx" else None
        if self.formato == "xtrackers":
            self.formato_label.setText(tr(
                "Formato riconosciuto: file delle posizioni Xtrackers (DWS). Colonne, unità dei "
                "pesi e rating si leggono da soli."))
        self.formato_label.setVisible(self.formato is not None)
        self.map_box.setEnabled(self.formato is None)
        self.header_spin.setEnabled(self.formato is None)
        guessed = guess_header_row(rows)
        self.header_spin.blockSignals(True)
        self.header_spin.setMaximum(min(len(rows), 200))
        self.header_spin.setValue(guessed + 1)
        self.header_spin.blockSignals(False)
        self._refresh_preview()
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(True)
        return True

    # --------------------------------------------- download dal browser (1.11.0)
    def _apri_sito(self) -> None:
        from PySide6.QtGui import QDesktopServices
        import time as _time
        url = (self.fonte or {}).get("url")
        if not url:
            return
        if not QDesktopServices.openUrl(QUrl(url)):
            QMessageBox.warning(self, tr("Browser non disponibile"),
                                tr("Non è stato possibile aprire il browser. Indirizzo da aprire: "
                                   "{url}", url=url))
            return
        if (self.fonte or {}).get("file"):
            self._attesa_dal = _time.time()
            self._dimensioni = {}
            self.stato_download.setText(tr("In attesa del file «{file}» nella cartella Download...",
                                           file=self.fonte["file"]))
            self._timer.start()

    def _cerca_download(self) -> None:
        """Il file arrivato nella cartella Download dopo il clic (dimensione stabile)."""
        import time as _time
        from pathlib import Path
        if self._attesa_dal is None:
            self._timer.stop()
            return
        if (_time.time() - self._attesa_dal) * 1000 > self.ATTESA_DOWNLOAD_MS:
            self._timer.stop()
            self._attesa_dal = None
            self.stato_download.setText(tr(
                "Il file non è arrivato nella cartella Download: se il browser l'ha salvato "
                "altrove, selezionalo con «Scegli file...»."))
            return
        trovato = trova_download(self.cartella_download(), (self.fonte or {}).get("file") or "",
                                 self._attesa_dal - 5)
        if trovato is None:
            return
        dimensione = Path(trovato).stat().st_size
        if self._dimensioni.get(trovato) != dimensione or dimensione == 0:
            self._dimensioni[trovato] = dimensione      # ancora in scrittura
            return
        self._timer.stop()
        self._attesa_dal = None
        if self.carica_file(trovato, avvisa=True):
            self.stato_download.setText(tr("File trovato nella cartella Download: {file}",
                                           file=Path(trovato).name))

    def done(self, r) -> None:              # noqa: D401 - chiusura della finestra
        self._timer.stop()
        super().done(r)

    def _refresh_preview(self) -> None:
        if not self.rows:
            return
        hr = self.header_spin.value() - 1
        hr = max(0, min(hr, len(self.rows) - 1))
        header = self.rows[hr]
        titles = [str(c) if c not in (None, "") else tr("Colonna {n}", n=i + 1)
                  for i, c in enumerate(header)]
        auto = auto_mapping(header)
        for key, cb in self.combos.items():
            cb.blockSignals(True)
            cb.clear()
            cb.addItem(tr("(non disponibile)"), -1)
            for i, t in enumerate(titles):
                cb.addItem(f"{i + 1}. {t}", i)
            idx = auto.get(key)
            cb.setCurrentIndex((idx + 1) if idx is not None else 0)
            cb.blockSignals(False)

        body = self.rows[hr + 1:hr + 13]
        self.preview.clear()
        self.preview.setColumnCount(len(titles))
        self.preview.setHorizontalHeaderLabels(titles)
        self.preview.setRowCount(len(body))
        for r, row in enumerate(body):
            for c in range(len(titles)):
                val = row[c] if c < len(row) else ""
                self.preview.setItem(r, c, QTableWidgetItem(
                    "" if val is None else str(val)))
        self.preview.resizeColumnsToContents()

    def _accept(self) -> None:
        mapping = {}
        for key, cb in self.combos.items():
            idx = cb.currentData()
            if idx is not None and idx >= 0:
                mapping[key] = idx
        # un formato riconosciuto (1.11.0: file Xtrackers) si legge con il suo
        # parser, non con la mappatura: la mappatura qui è bloccata
        if self.formato is None and ("name" not in mapping or "weight" not in mapping):
            QMessageBox.warning(self, tr("Mappatura incompleta"),
                                tr("Devi indicare almeno la colonna del nome e quella del peso."))
            return
        self.result_mapping = mapping
        self.result_header_row = self.header_spin.value() - 1
        if self.date_check.isChecked():
            d = self.date_edit.date()
            self.result_date = date(d.year(), d.month(), d.day())
        self.accept()


class CompanyDetailDialog(QDialog):
    """Dettaglio di una società: share class e contributo di ogni ETF."""

    def __init__(self, company, currency: str, portfolio_value: float, parent=None, *,
                 cat=None, apri_dettaglio=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Dettaglio - {nome}", nome=company.name))
        self.resize(1000 if cat is not None else 720, 640 if cat is not None else 520)
        v = QVBoxLayout(self)

        pct = 100.0 * company.exposure / portfolio_value if portfolio_value else 0.0
        nd = tr("non disponibile")
        paese = tr_testo(paese_it(company.country)) if company.country else nd
        settore = tr_testo(settore_it(company.sector)) if company.sector else nd
        head = QLabel(
            f"<h2>{escape(company.name)}</h2>"
            f"<p><b>{tr('Esposizione totale:')}</b> {importo(company.exposure, currency)}<br>"
            f"<b>{tr('Peso portafoglio:')}</b> {percentuale(pct, 3)}<br>"
            f"<b>{tr('Presente in:')}</b> {trn(company.etf_count, '{n} ETF', '{n} ETF')}<br>"
            f"<b>{tr('Paese:')}</b> {escape(paese or nd)}<br>"
            f"<b>{tr('Settore:')}</b> {escape(settore or nd)}<br>"
            f"<b>ISIN:</b> {escape(', '.join(company.isins) or nd)}<br>"
            f"<b>{tr('Ticker:')}</b> {escape(', '.join(company.tickers) or nd)}</p>")
        head.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(head)

        if len(company.securities) > 1:
            v.addWidget(QLabel("<b>" + tr("Share class / titoli") + "</b>"))
            t = QTableWidget(len(company.securities), 4)
            t.setHorizontalHeaderLabels([tr("Titolo"), tr("Share class"), "ISIN",
                                         tr("Esposizione ({valuta})", valuta=currency)])
            for r, s in enumerate(company.securities):
                t.setItem(r, 0, QTableWidgetItem(s.name))
                t.setItem(r, 1, QTableWidgetItem(s.share_class or "-"))
                t.setItem(r, 2, QTableWidgetItem(s.security_isin or "-"))
                t.setItem(r, 3, _num_item(numero(s.exposure, 2)))
            t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            v.addWidget(t)

        v.addWidget(QLabel("<b>" + tr("Contributo per ETF") + "</b>"
                           + (" " + tr("(doppio clic o Invio su una riga: dettaglio dell'ETF)")
                              if cat is not None else "")))
        if cat is not None:
            # Dalla 1.6.0: peso nel portafoglio, peso nell'ETF, contributo in punti,
            # quota della societa', fonte, data e qualita', come per paesi e settori.
            from app.gui.contributi_dialog import TabellaContributi
            self.contributi = TabellaContributi(currency, self)
            self.contributi.mostra(cat)
            if apri_dettaglio is not None:
                self.contributi.apriEtf.connect(apri_dettaglio)
            v.addWidget(self.contributi, 1)
        else:
            by_etf: dict[str, list] = {}
            for c in company.contributions:
                by_etf.setdefault(c.etf_isin, []).append(c)
            t2 = QTableWidget(len(by_etf), 4)
            t2.setHorizontalHeaderLabels(["ETF", tr("ISIN ETF"), tr("Peso nell'ETF %"),
                                          tr("Esposizione ({valuta})", valuta=currency)])
            for r, (isin, lst) in enumerate(sorted(by_etf.items(),
                                                   key=lambda kv: -sum(x.exposure for x in kv[1]))):
                t2.setItem(r, 0, QTableWidgetItem(lst[0].etf_name))
                t2.setItem(r, 1, QTableWidgetItem(isin))
                t2.setItem(r, 2, _num_item(numero(sum(x.weight_in_etf for x in lst), 4)))
                t2.setItem(r, 3, _num_item(numero(sum(x.exposure for x in lst), 2)))
            t2.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            t2.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            v.addWidget(t2, 1)

        b = italiano(QDialogButtonBox(QDialogButtonBox.StandardButton.Close))
        b.rejected.connect(self.reject)
        b.accepted.connect(self.accept)
        b.button(QDialogButtonBox.StandardButton.Close).clicked.connect(self.accept)
        v.addWidget(b)


_PERSISTED = [
    ("freshness/green", "freshness.green_max_days", int),
    ("freshness/yellow", "freshness.yellow_max_days", int),
    ("freshness/monthly_green", "freshness.monthly_green_max_days", int),
    ("freshness/monthly_yellow", "freshness.monthly_yellow_max_days", int),
    ("net/timeout", "http_timeout", float),
    ("net/retries", "http_retries", int),
    ("net/rate", "rate_limit_per_host", float),
    ("cache/keep_raw", "keep_raw_files", bool),
    ("export/csv_format", "csv_format", str),       # dalla 1.8.0
    ("notizie/con_aggiornamento", "notizie_con_aggiornamento", bool),   # dalla 1.8.0
    ("aggiornamenti/controlla", "controlla_aggiornamenti", bool),       # dalla 1.14.0
]


def _target(path: str):
    obj = SETTINGS
    parts = path.split(".")
    for part in parts[:-1]:
        obj = getattr(obj, part)
    return obj, parts[-1]


def load_persisted_settings() -> None:
    """Rilegge le impostazioni salvate (soglie, rete, cache) all'avvio."""
    from app.gui.impostazioni import qsettings
    qs = qsettings()
    for key, path, typ in _PERSISTED:
        if not qs.contains(key):
            continue
        try:
            obj, attr = _target(path)
            setattr(obj, attr, qs.value(key, getattr(obj, attr), type=typ))
        except Exception:                            # noqa: BLE001
            continue
    f = SETTINGS.freshness
    if f.yellow_max_days <= f.green_max_days:
        f.green_max_days, f.yellow_max_days = 5, 20
    if f.monthly_yellow_max_days <= f.monthly_green_max_days:
        f.monthly_green_max_days, f.monthly_yellow_max_days = 50, 75
    from app.exporters.celle import FORMATI_CSV
    if not qs.contains("export/csv_format"):
        # Dalla 1.9.0: senza una scelta salvata, il formato che Excel apre con un
        # doppio clic nella lingua dell'interfaccia (in inglese la virgola).
        from app.i18n import lingua
        SETTINGS.csv_format = "int" if lingua() == "en" else "it"
    if SETTINGS.csv_format not in FORMATI_CSV:
        SETTINGS.csv_format = "it"


def save_persisted_settings() -> None:
    from app.gui.impostazioni import qsettings
    qs = qsettings()
    for key, path, _typ in _PERSISTED:
        obj, attr = _target(path)
        qs.setValue(key, getattr(obj, attr))


class SettingsDialog(QDialog):
    """Soglie di freschezza e opzioni di rete."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Impostazioni"))
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        f = QFormLayout()

        giorni = " " + tr("giorni")
        self.green = QSpinBox()
        self.green.setRange(0, 365)
        self.green.setValue(SETTINGS.freshness.green_max_days)
        self.green.setSuffix(giorni)
        self.yellow = QSpinBox()
        self.yellow.setRange(1, 730)
        self.yellow.setValue(SETTINGS.freshness.yellow_max_days)
        self.yellow.setSuffix(giorni)
        f.addRow(tr("Verde (dati recenti) fino a:"), self.green)
        f.addRow(tr("Giallo (attenzione) fino a:"), self.yellow)
        self.m_green = QSpinBox()
        self.m_green.setRange(1, 365)
        self.m_green.setValue(SETTINGS.freshness.monthly_green_max_days)
        self.m_green.setSuffix(giorni)
        self.m_yellow = QSpinBox()
        self.m_yellow.setRange(2, 730)
        self.m_yellow.setValue(SETTINGS.freshness.monthly_yellow_max_days)
        self.m_yellow.setSuffix(giorni)
        f.addRow(tr("Fonti mensili (Vanguard) - verde fino a:"), self.m_green)
        f.addRow(tr("Fonti mensili (Vanguard) - giallo fino a:"), self.m_yellow)

        self.timeout = QDoubleSpinBox()
        self.timeout.setRange(5, 300)
        self.timeout.setValue(SETTINGS.http_timeout)
        self.timeout.setSuffix(" s")
        self.retries = QSpinBox()
        self.retries.setRange(0, 8)
        self.retries.setValue(SETTINGS.http_retries)
        self.rate = QDoubleSpinBox()
        self.rate.setRange(0.0, 10.0)
        self.rate.setSingleStep(0.25)
        self.rate.setValue(SETTINGS.rate_limit_per_host)
        self.rate.setSuffix(" s")
        f.addRow(tr("Timeout richieste:"), self.timeout)
        f.addRow(tr("Tentativi di retry:"), self.retries)
        f.addRow(tr("Intervallo minimo per host:"), self.rate)

        self.keep_raw = QCheckBox(tr("Conserva l'ultimo file originale scaricato"))
        self.keep_raw.setToolTip(tr("Per ogni ETF si tiene solo il file più recente: "
                                    "le versioni superate si cancellano da sole."))
        self.keep_raw.setChecked(SETTINGS.keep_raw_files)
        f.addRow("", self.keep_raw)

        # Dalla 1.8.0: formato dei CSV esportati (italiano o internazionale).
        from app.exporters.celle import FORMATI_CSV
        self.formato_csv = QComboBox()
        self.formato_csv.setAccessibleName(tr("Formato dei file CSV"))
        for chiave, formato in FORMATI_CSV.items():
            self.formato_csv.addItem(tr_testo(formato.etichetta), chiave)
            self.formato_csv.setItemData(self.formato_csv.count() - 1,
                                         tr_testo(formato.descrizione),
                                         Qt.ItemDataRole.ToolTipRole)
        indice = self.formato_csv.findData(SETTINGS.csv_format)
        self.formato_csv.setCurrentIndex(max(0, indice))
        self.formato_csv.setToolTip(
            tr("Vale per i CSV di «Esporta in CSV e XLSX» e del Catalogo ETF. Il file Excel "
               "(.xlsx) non cambia: contiene numeri veri, che Excel mostra nella lingua del PC."))
        f.addRow(tr("Formato dei file CSV:"), self.formato_csv)

        self.notizie_con_aggiornamento = QCheckBox(
            tr("Con «Aggiorna dati» leggi anche le notizie ETF"))
        self.notizie_con_aggiornamento.setToolTip(
            tr("In sottofondo, dalle stesse fonti verificate della finestra Notizie (al più ogni "
               "2 ore). Il pulsante «Notizie ETF» mostra poi quante notizie nuove riguardano il "
               "tuo portafoglio. Alle fonti non arriva nessun dato del portafoglio."))
        self.notizie_con_aggiornamento.setChecked(SETTINGS.notizie_con_aggiornamento)
        f.addRow("", self.notizie_con_aggiornamento)

        # Dalla 1.14.0: avviso di versione nuova (app/aggiornamenti.py). Nell'edizione del
        # Microsoft Store la casella non c'è: lì gli aggiornamenti arrivano dallo Store.
        from app.aggiornamenti import edizione_store
        self.controlla_aggiornamenti: QCheckBox | None = None
        self.nota_aggiornamenti: QLabel | None = None
        if not edizione_store():
            nota = tr("Il programma chiede a GitHub solo il numero dell'ultima versione: non "
                      "invia nessun dato.")
            self.controlla_aggiornamenti = QCheckBox(
                tr("Controlla una volta al giorno se c'è una versione nuova"))
            self.controlla_aggiornamenti.setToolTip(nota)
            self.controlla_aggiornamenti.setChecked(
                bool(getattr(SETTINGS, "controlla_aggiornamenti", True)))
            f.addRow("", self.controlla_aggiornamenti)
            self.nota_aggiornamenti = QLabel("<small>" + escape(nota, quote=False) + "</small>")
            self.nota_aggiornamenti.setWordWrap(True)
            f.addRow("", self.nota_aggiornamenti)

        # Dalla 1.9.0: lingua dell'interfaccia (vale dal riavvio successivo).
        from app.i18n import LINGUE, lingua
        self.lingua = QComboBox()
        self.lingua.setAccessibleName(tr("Lingua dell'interfaccia"))
        for codice, nome in LINGUE.items():
            self.lingua.addItem(nome, codice)
        self.lingua.setCurrentIndex(max(0, self.lingua.findData(lingua())))
        self.lingua.setToolTip(
            tr("Lingua di finestre, report ed esportazioni. Il cambio vale dal prossimo avvio "
               "del programma: dopo l'OK puoi riavviarlo subito."))
        f.addRow(tr("Lingua / Language:"), self.lingua)
        # Dalla 1.12.0: la scelta della lingua compare la prima volta che si apre il
        # programma; qui la si può chiedere a ogni apertura (stessa casella della finestra
        # di scelta, vedi app/gui/lingua_dialog.py).
        from app.i18n import chiedi_a_ogni_avvio
        self.chiedi_lingua = QCheckBox(tr("Mostra la scelta della lingua a ogni avvio"))
        self.chiedi_lingua.setToolTip(
            tr("A ogni apertura il programma chiede la lingua prima di mostrare la finestra "
               "principale. Senza la spunta la chiede solo la prima volta."))
        self.chiedi_lingua.setChecked(chiedi_a_ogni_avvio())
        f.addRow("", self.chiedi_lingua)
        #: True se l'utente ha scelto un'altra lingua (la finestra principale propone il riavvio)
        self.lingua_cambiata = False
        v.addLayout(f)

        note = QLabel(
            "<i>" + tr("Oltre la soglia gialla i dati sono considerati vecchi (rosso). "
                       "Le soglie influenzano solo gli indicatori visivi, mai i calcoli.")
            + "<br>" + tr("Per ogni ETF il programma conserva solo i dati più recenti; quelli "
                          "degli ETF tolti dal portafoglio da più di 30 giorni vengono "
                          "cancellati.") + "</i>")
        note.setWordWrap(True)
        v.addWidget(note)

        b = italiano(QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                      QDialogButtonBox.StandardButton.Cancel))
        b.accepted.connect(self._accept)
        b.rejected.connect(self.reject)
        v.addWidget(b)

    def _accept(self) -> None:
        if (self.yellow.value() <= self.green.value()
                or self.m_yellow.value() <= self.m_green.value()):
            QMessageBox.warning(self, tr("Soglie non valide"),
                                tr("La soglia gialla deve essere maggiore di quella verde."))
            return
        SETTINGS.freshness.monthly_green_max_days = self.m_green.value()
        SETTINGS.freshness.monthly_yellow_max_days = self.m_yellow.value()
        SETTINGS.freshness.green_max_days = self.green.value()
        SETTINGS.freshness.yellow_max_days = self.yellow.value()
        SETTINGS.http_timeout = self.timeout.value()
        SETTINGS.http_retries = self.retries.value()
        SETTINGS.rate_limit_per_host = self.rate.value()
        SETTINGS.keep_raw_files = self.keep_raw.isChecked()
        SETTINGS.csv_format = self.formato_csv.currentData() or "it"
        SETTINGS.notizie_con_aggiornamento = self.notizie_con_aggiornamento.isChecked()
        if self.controlla_aggiornamenti is not None:                   # dalla 1.14.0
            SETTINGS.controlla_aggiornamenti = self.controlla_aggiornamenti.isChecked()
        try:
            save_persisted_settings()
        except Exception:                            # noqa: BLE001
            pass
        from app.i18n import lingua, salva_chiedi_a_ogni_avvio, salva_lingua
        scelta = self.lingua.currentData() or lingua()
        if scelta != lingua():
            try:
                # scelta dall'utente: la finestra di scelta all'apertura non deve più
                # chiederla (salvo la casella qui sotto)
                salva_lingua(scelta, chiesta=True)
                self.lingua_cambiata = True
            except Exception:                        # noqa: BLE001
                pass
        try:
            salva_chiedi_a_ogni_avvio(self.chiedi_lingua.isChecked())
        except Exception:                            # noqa: BLE001
            pass
        self.accept()


class ProviderMatrixDialog(QDialog):
    """Matrice di verifica dei provider, con esiti dei test reali."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from app.providers.registry import VERIFICATION_MATRIX
        self.setWindowTitle(tr("Matrice di verifica dei provider"))
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 1180, 680)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(
            "<b>" + tr("Esiti dei test realmente eseguiti sulle fonti.") + "</b> "
            + tr("Dove leggi NON VERIFICATO non è stato implementato alcun automatismo: "
                 "si usa l'import manuale.")))
        t = QTableWidget(len(VERIFICATION_MATRIX), 7)
        t.setHorizontalHeaderLabels([tr("Provider"), tr("Metodo"), tr("Fonte ufficiale"),
                                     tr("Holdings complete"), tr("Data presente"),
                                     tr("Test reale"), tr("Fallback")])
        for r, x in enumerate(VERIFICATION_MATRIX):
            for c, val in enumerate([x.provider, x.method, x.official_source,
                                     x.complete_holdings, x.date_present,
                                     x.real_test, x.fallback]):
                if c > 0:                            # la prima colonna è il nome dell'emittente
                    val = tr_testo(val)
                it = QTableWidgetItem(val)
                it.setToolTip(val)
                t.setItem(r, c, it)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        # Le celle contengono frasi lunghe (il metodo, l'esito del test reale).
        # Con resizeColumnsToContents e word wrap disattivato la tabella
        # diventava larga migliaia di pixel: si vedeva solo l'ultima colonna e
        # le intestazioni finivano fuori schermo. Qui si va a capo dentro la
        # cella e ogni colonna ha una larghezza massima.
        t.setWordWrap(True)
        t.setTextElideMode(Qt.TextElideMode.ElideNone)
        t.resizeColumnsToContents()
        larghezze_max = [170, 260, 260, 190, 170, 330, 200]
        for c, wmax in enumerate(larghezze_max):
            t.setColumnWidth(c, min(t.columnWidth(c), wmax))
        t.verticalHeader().setVisible(False)
        t.horizontalHeader().setStretchLastSection(True)
        t.resizeRowsToContents()
        t.scrollToTop()
        t.horizontalScrollBar().setValue(0)
        v.addWidget(t, 1)
        b = italiano(QDialogButtonBox(QDialogButtonBox.StandardButton.Close))
        b.rejected.connect(self.reject)
        b.button(QDialogButtonBox.StandardButton.Close).clicked.connect(self.accept)
        v.addWidget(b)


class AvvisiDialog(QDialog):
    """Scheda degli avvisi: che cosa sono, quanto sono gravi, cosa fare.

    Si apre facendo clic sul riquadro "Avvisi" della Dashboard. Non è
    modale: può restare aperta mentre si lavora e si aggiorna da sola dopo
    ogni nuova analisi (vedi `mostra`).
    """

    _COLORI = {0: ("#fee2e2", "#b91c1c"), 1: ("#ffedd5", "#9a3412"),
               2: ("#fef9c3", "#854d0e"), 3: ("#f1f5f9", "#334155")}
    #: (testo del filtro, priorità ammesse); il testo si traduce quando si mostra
    _FILTRI = [(N_("Tutti gli avvisi"), None), (N_("Solo critici e alti"), {0, 1}),
               (N_("Critici"), {0}), (N_("Alti"), {1}), (N_("Medi"), {2}),
               (N_("Informativi"), {3})]

    def __init__(self, parent=None, *, on_show_etf=None, on_refresh=None, on_dettaglio=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Avvisi"))
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 980, 620)
        self._avvisi = []
        self._visibili = []
        self._on_show_etf = on_show_etf
        self._on_refresh = on_refresh
        v = QVBoxLayout(self)

        self.intestazione = QLabel("")
        self.intestazione.setWordWrap(True)
        self.intestazione.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.intestazione)

        riga = QHBoxLayout()
        riga.addWidget(QLabel(tr("Mostra:")))
        self.filtro = QComboBox()
        for testo, _ in self._FILTRI:
            self.filtro.addItem(tr(testo))
        self.filtro.currentIndexChanged.connect(self._riempi)
        riga.addWidget(self.filtro)
        riga.addStretch(1)
        v.addLayout(riga)

        self.tabella = QTableWidget(0, 4)
        self.tabella.setHorizontalHeaderLabels([tr("Gravità"), tr("Tipo"), tr("Avviso"), "ISIN"])
        self.tabella.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabella.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabella.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabella.verticalHeader().setVisible(False)
        self.tabella.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tabella.itemSelectionChanged.connect(self._dettaglio)
        self.tabella.itemDoubleClicked.connect(lambda *_: self._mostra_etf())
        v.addWidget(self.tabella, 3)

        self.dettaglio = PaginaSicura()
        self.dettaglio.setMinimumHeight(140)
        # dalla 1.14.0: il collegamento «Segnala un problema» (solo accanto ai guasti di una
        # fonte automatica) apre la segnalazione nel browser, non dentro questo riquadro
        self.dettaglio.setOpenLinks(False)
        self.dettaglio.anchorClicked.connect(self._collegamento)
        self._quando = None
        #: l'avviso mostrato nel riquadro del dettaglio: il collegamento «Segnala un problema»
        #: segnala sempre quello che si sta leggendo (vedi _collegamento)
        self._avviso_dettaglio = None
        v.addWidget(self.dettaglio, 2)

        voci_legenda = [
            ("#b91c1c", tr("Critico"), tr("una parte del portafoglio non è analizzata.")),
            ("#9a3412", tr("Alto"), tr("dati da verificare prima di fidarsi dei numeri.")),
            ("#854d0e", tr("Medio"), tr("da sapere, i numeri restano corretti.")),
            ("#334155", tr("Info"), tr("solo informativo.")),
        ]
        legenda = QLabel("<small>" + " ".join(f"<b style='color:{c}'>{nome}</b>: {testo}"
                                              for c, nome, testo in voci_legenda) + "</small>")
        legenda.setWordWrap(True)
        v.addWidget(legenda)

        pulsanti = QHBoxLayout()
        self.btn_etf = QPushButton(tr("Mostra l'ETF nel portafoglio"))
        self.btn_etf.clicked.connect(self._mostra_etf)
        # Dalla 1.6.0: l'avviso porta al dettaglio del problema
        self.btn_dettaglio = QPushButton(tr("Apri il dettaglio dell'ETF"))
        self.btn_dettaglio.clicked.connect(self._apri_dettaglio)
        self.btn_aggiorna = QPushButton(tr("Aggiorna dati"))
        self.btn_aggiorna.clicked.connect(self._aggiorna)
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(self.close)
        pulsanti.addWidget(self.btn_etf)
        pulsanti.addWidget(self.btn_dettaglio)
        pulsanti.addWidget(self.btn_aggiorna)
        pulsanti.addStretch(1)
        pulsanti.addWidget(chiudi)
        v.addLayout(pulsanti)
        self.btn_etf.setEnabled(False)
        self.btn_dettaglio.setEnabled(False)
        self.btn_aggiorna.setEnabled(on_refresh is not None)
        self._on_dettaglio = on_dettaglio

    # ------------------------------------------------------------------ API
    def mostra(self, avvisi, *, quando=None) -> None:
        """Carica (o ricarica) l'elenco degli avvisi."""
        from app.analytics.controllo import NOMI_PRIORITA, conteggio_priorita
        self._avvisi = list(avvisi or [])
        self._quando = quando
        conta = {p: 0 for p in range(4)}
        for a in self._avvisi:
            conta[int(a.priorita)] += 1
        if not self._avvisi:
            testo = ("<h3 style='color:#166534'>" + tr("Nessun avviso: è tutto in ordine.")
                     + "</h3>")
        else:
            parti = [conteggio_priorita(p, conta[int(p)])
                     for p in sorted(NOMI_PRIORITA) if conta[int(p)]]
            testo = (f"<h3>{trn(len(self._avvisi), '{n} avviso', '{n} avvisi')}: "
                     + ", ".join(parti) + "</h3>")
        if quando is not None:
            testo += ("<small>" + tr("Situazione all'analisi del {data}.", data=data_ora(quando))
                      + "</small>")
        testo += ("<br><small>" + tr("Seleziona un avviso per leggere il dettaglio e cosa fare.")
                  + " " + tr("Doppio clic: mostra l'ETF nella tabella Portafoglio.") + "</small>")
        self.intestazione.setText(testo)
        self._riempi()

    @property
    def righe_visibili(self) -> int:
        return self.tabella.rowCount()

    # ------------------------------------------------------------- interni
    def _riempi(self) -> None:
        from PySide6.QtGui import QColor
        from app.analytics.controllo import NOMI_PRIORITA, dettaglio_tradotto
        ammesse = self._FILTRI[self.filtro.currentIndex()][1]
        self._visibili = [a for a in self._avvisi
                          if ammesse is None or int(a.priorita) in ammesse]
        self.tabella.setRowCount(len(self._visibili))
        for r, a in enumerate(self._visibili):
            sfondo, testo = self._COLORI[int(a.priorita)]
            celle = [tr_testo(NOMI_PRIORITA[a.priorita]), tr_testo(a.categoria) or "-",
                     tr_testo(a.titolo), a.isin or "-"]
            for c, valore in enumerate(celle):
                it = QTableWidgetItem(valore)
                it.setToolTip(semplice(dettaglio_tradotto(a) or valore))
                if c == 0:
                    it.setBackground(QColor(sfondo))
                    it.setForeground(QColor(testo))
                self.tabella.setItem(r, c, it)
        self.tabella.resizeColumnsToContents()
        self.tabella.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        if self._visibili:
            self.tabella.selectRow(0)
            # se la riga 0 era già selezionata (cambio del filtro, nuova analisi a finestra
            # aperta) la selezione non cambia e il segnale non parte: il dettaglio si rifà
            # comunque, altrimenti resterebbe quello dell'avviso di prima
            self._dettaglio()
        else:
            self._avviso_dettaglio = None
            self.dettaglio.setHtml("<p><i>" + tr("Nessun avviso con questo filtro.") + "</i></p>")
            self.btn_etf.setEnabled(False)

    def _corrente(self):
        r = self.tabella.currentRow()
        return self._visibili[r] if 0 <= r < len(self._visibili) else None

    def _dettaglio(self) -> None:
        from html import escape
        from app.analytics.controllo import NOMI_PRIORITA
        a = self._corrente()
        self._avviso_dettaglio = a
        if a is None:
            return
        _, colore = self._COLORI[int(a.priorita)]
        h = [f"<p><b style='color:{colore}'>[{tr_testo(NOMI_PRIORITA[a.priorita])}]</b> "
             f"<b>{escape(tr_testo(a.titolo))}</b></p>"]
        if a.dettaglio:
            h.append(f"<p>{escape(tr_testo(a.dettaglio))}</p>")
        if getattr(a, "citazione", ""):
            # dalla 1.10.0: titoli delle notizie, come li ha scritti la fonte
            h.append(f"<p style='color:#334155'><i>{escape(a.citazione)}</i></p>")
        if a.azione:
            h.append(f"<p><b>{tr('Cosa fare:')}</b> {escape(tr_testo(a.azione))}</p>")
        if getattr(a, "guasto", None) is not None and a.isin:
            # dalla 1.14.0: guasto di una fonte automatica (app/analytics/controllo.py)
            from app.gui.aiuto_online import collegamento_segnala
            h.append(f"<p>{collegamento_segnala(self.tabella.currentRow())}</p>")
        self.dettaglio.setHtml("".join(h))
        self.btn_etf.setEnabled(bool(a.isin) and self._on_show_etf is not None)
        self.btn_dettaglio.setEnabled(bool(a.isin) and self._on_dettaglio is not None)

    def _collegamento(self, url) -> None:
        """Clic su «Segnala un problema» nel dettaglio dell'avviso (dalla 1.14.0).

        Si segnala l'avviso MOSTRATO nel dettaglio (non la riga con quel numero: dopo un
        cambio del filtro o una nuova analisi potrebbe essere un altro ETF), e solo se è il
        guasto di una fonte automatica."""
        from app.gui.aiuto_online import numero_da_collegamento, segnala_guasto
        a = self._avviso_dettaglio
        if (numero_da_collegamento(url) is None or a is None
                or getattr(a, "guasto", None) is None or not a.isin):
            return
        quando = self._quando.date() if hasattr(self._quando, "date") else self._quando
        segnala_guasto(a, quando)

    def _mostra_etf(self) -> None:
        a = self._corrente()
        if a is not None and a.isin and self._on_show_etf is not None:
            self._on_show_etf(a.isin)

    def _apri_dettaglio(self) -> None:
        a = self._corrente()
        if a is not None and a.isin and self._on_dettaglio is not None:
            self._on_dettaglio(a.isin)

    def _aggiorna(self) -> None:
        if self._on_refresh is not None:
            self._on_refresh()


def guida_path(codice: str | None = None):
    """File HTML della guida, valido sia da sorgente sia dall'eseguibile.

    Dalla 1.9.0 c'è una guida per lingua (guida_en.html...); l'italiano è
    guida.html, che vale anche se la guida della lingua mancasse.
    """
    from app.config import resource_path
    from app.i18n import lingua
    codice = codice or lingua()
    if codice != "it":
        tradotta = resource_path(f"resources/guida/guida_{codice}.html")
        if tradotta.exists():
            return tradotta
    return resource_path("resources/guida/guida.html")


def nome_guida_documentazione(codice: str | None = None) -> str:
    """Nome della copia della guida nella cartella Documentazione (GUIDA.html, GUIDE_EN.html...)."""
    from app.i18n import lingua
    codice = codice or lingua()
    return "GUIDA.html" if codice == "it" else f"GUIDE_{codice.upper()}.html"


#: Edizione della guida: quando cambia, la guida si riapre da sola una volta al
#: primo avvio della versione nuova (vedi MainWindow._mostra_guida_una_volta).
EDIZIONE_GUIDA = "1.14.0"


class GuidaDialog(QDialog):
    """La guida all'uso, dentro il programma (tasto F1 o pulsante 'Guida').

    Dalla 1.5.0: casella di ricerca (Ctrl+F, Invio = occorrenza successiva) e
    pulsante "Indietro" per tornare dove si era prima di seguire un collegamento.
    """

    def __init__(self, parent=None):
        from PySide6.QtGui import QKeySequence, QShortcut
        super().__init__(parent)
        self.setWindowTitle(tr("Guida all'uso") + " - " + NOME_PROGRAMMA)
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 1040, 760)
        v = QVBoxLayout(self)
        ricerca = QHBoxLayout()
        ricerca.addWidget(QLabel(tr("Cerca nella guida:")))
        self.cerca = QLineEdit()
        self.cerca.setPlaceholderText(tr("una parola, per esempio: quote, TER, mappa, broker..."))
        self.cerca.setClearButtonEnabled(True)
        self.cerca.returnPressed.connect(lambda: self.trova())
        ricerca.addWidget(self.cerca, 1)
        prec = QPushButton(tr("Precedente"))
        prec.clicked.connect(lambda: self.trova(indietro=True))
        succ = QPushButton(tr("Successivo"))
        succ.clicked.connect(lambda: self.trova())
        ricerca.addWidget(prec)
        ricerca.addWidget(succ)
        self.esito_ricerca = QLabel("")
        self.esito_ricerca.setStyleSheet("color:#b91c1c;")
        ricerca.addWidget(self.esito_ricerca)
        v.addLayout(ricerca)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=self._vai_alla_ricerca)
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        p = guida_path()
        self.caricata = p.exists()
        if self.caricata:
            self.browser.setSearchPaths([str(p.parent)])
            self.browser.setSource(QUrl.fromLocalFile(str(p)))
        else:
            self.browser.setHtml("<h2>" + tr("Guida non trovata") + "</h2><p>"
                                 + tr("Il file della guida non è "
                                      "presente in questa installazione. Lo trovi anche nella "
                                      "cartella Documentazione ({file}).",
                                      file=nome_guida_documentazione()) + "</p>")
        v.addWidget(self.browser)
        riga = QHBoxLayout()
        self.btn_indietro = QPushButton(tr("Indietro"))
        self.btn_indietro.setToolTip(tr("Torna al punto in cui eri prima di seguire un collegamento"))
        self.btn_indietro.setEnabled(False)
        self.btn_indietro.clicked.connect(self.browser.backward)
        self.browser.backwardAvailable.connect(self.btn_indietro.setEnabled)
        indice = QPushButton(tr("Torna all'indice"))
        indice.clicked.connect(lambda: self.browser.scrollToAnchor("indice"))
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(self.close)
        riga.addWidget(self.btn_indietro)
        riga.addWidget(indice)
        riga.addStretch(1)
        riga.addWidget(chiudi)
        # Invio nella casella di ricerca = occorrenza successiva e basta: in una
        # finestra di dialogo Qt preme anche il pulsante predefinito, che con
        # l'impostazione automatica poteva essere "Precedente".
        for b in (prec, succ, self.btn_indietro, indice, chiudi):
            b.setAutoDefault(False)
            b.setDefault(False)
        v.addLayout(riga)

    def _vai_alla_ricerca(self) -> None:
        self.cerca.setFocus()
        self.cerca.selectAll()

    def trova(self, indietro: bool = False) -> bool:
        """Evidenzia l'occorrenza successiva (o precedente); ricomincia dall'inizio."""
        from PySide6.QtGui import QTextCursor, QTextDocument
        testo = self.cerca.text().strip()
        if not testo:
            self.esito_ricerca.setText("")
            return False
        opzioni = (QTextDocument.FindFlag.FindBackward if indietro
                   else QTextDocument.FindFlag(0))
        trovato = self.browser.find(testo, opzioni)
        if not trovato:
            cursore = self.browser.textCursor()
            cursore.movePosition(QTextCursor.MoveOperation.End if indietro
                                 else QTextCursor.MoveOperation.Start)
            self.browser.setTextCursor(cursore)
            trovato = self.browser.find(testo, opzioni)
        self.esito_ricerca.setText("" if trovato else tr("non trovato"))
        return trovato
