"""Finestra "Simulatore" (dalla 1.5.0): prova un portafoglio diverso senza toccarlo.

A sinistra l'elenco degli ETF con l'importo di oggi e quello da simulare
(modificabile; 0 = tolto); si possono aggiungere ETF nuovi. "Simula" esegue
la stessa analisi del programma sul portafoglio ipotetico (scaricando, dalle
fonti ufficiali, i dati degli ETF che non ha ancora) e mostra a destra il
confronto prima/dopo. "Applica al portafoglio" lo rende reale, dopo conferma.
"""
from __future__ import annotations

import re
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.gui.testo_sicuro import PaginaSicura, semplice
from app.i18n import N_, tr, tr_testo, trn
from app.utils.formato import importo, numero, percentuale
from app.utils.parsing import is_valid_isin, parse_importo

#: nome provvisorio di un ETF aggiunto che non ha ancora dati (sostituito dopo la simulazione)
_NUOVO = N_("(nuovo: dati da scaricare)")


class SimulatoreDialog(QDialog):
    def __init__(self, service, pool, parent=None):
        super().__init__(parent)
        self.service = service
        self.pool = pool
        self.applicato = False
        self._ultima = None
        self._in_corso = False
        self.setWindowTitle(tr("Simulatore: che cosa cambierebbe"))
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 1280, 820)
        v = QVBoxLayout(self)
        intro = QLabel(tr(
            "<b>Prova un portafoglio diverso senza modificare quello vero.</b> Cambia gli importi "
            "nella colonna «Simulato» (0 = togli l'ETF) o aggiungi un ETF, poi premi "
            "<b>Simula</b>. Il confronto usa gli stessi dati ufficiali e lo stesso metodo "
            "dell'analisi."))
        intro.setWordWrap(True)
        v.addWidget(intro)
        sp = QSplitter(Qt.Orientation.Horizontal)
        sinistra = QWidget()
        sl = QVBoxLayout(sinistra)
        self.tabella = QTableWidget(0, 4)
        self.tabella.setHorizontalHeaderLabels(["ISIN", "ETF", tr("Oggi"), tr("Simulato")])
        self.tabella.verticalHeader().setVisible(False)
        self.tabella.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabella.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        sl.addWidget(self.tabella, 1)
        riga = QHBoxLayout()
        self.nuovo_isin = QLineEdit()
        self.nuovo_isin.setPlaceholderText(tr("ISIN da aggiungere"))
        self.nuovo_importo = QLineEdit()
        self.nuovo_importo.setPlaceholderText(tr("importo"))
        self.nuovo_importo.setMaximumWidth(110)
        b_add = QPushButton(tr("Aggiungi"))
        b_add.clicked.connect(self._aggiungi)
        self.nuovo_importo.returnPressed.connect(self._aggiungi)
        riga.addWidget(self.nuovo_isin, 1)
        riga.addWidget(self.nuovo_importo)
        riga.addWidget(b_add)
        sl.addLayout(riga)
        riga2 = QHBoxLayout()
        b_togli = QPushButton(tr("Togli selezionato"))
        b_togli.clicked.connect(self._togli)
        b_ripr = QPushButton(tr("Ripristina com'è oggi"))
        b_ripr.clicked.connect(self._riempi)
        riga2.addWidget(b_togli)
        riga2.addWidget(b_ripr)
        riga2.addStretch(1)
        sl.addLayout(riga2)
        self.totali = QLabel("")
        sl.addWidget(self.totali)
        sp.addWidget(sinistra)
        self.risultato = PaginaSicura()
        self.risultato.setHtml("<p><i>" + tr("Modifica il portafoglio a sinistra e premi "
                                             "«Simula».") + "</i></p>")
        sp.addWidget(self.risultato)
        sp.setStretchFactor(0, 2)
        sp.setStretchFactor(1, 3)
        v.addWidget(sp, 1)
        basso = QHBoxLayout()
        self.stato = QLabel("")
        basso.addWidget(self.stato, 1)
        self.btn_simula = QPushButton(tr("Simula"))
        self.btn_simula.clicked.connect(self.simula)
        # Dalla 1.8.0: la simulazione che scarica ETF nuovi si può fermare.
        self.btn_interrompi = QPushButton(tr("Interrompi"))
        self.btn_interrompi.setToolTip(tr(
            "Ferma i download dopo l'ETF in corso e mostra subito il confronto: gli ETF nuovi "
            "non ancora scaricati contano nell'importo ma non nelle esposizioni."))
        self.btn_interrompi.setVisible(False)
        self.btn_interrompi.clicked.connect(self.interrompi)
        self._annulla = None
        self.btn_applica = QPushButton(tr("Applica al portafoglio..."))
        self.btn_applica.setEnabled(False)
        self.btn_applica.clicked.connect(self._applica)
        b_chiudi = QPushButton(tr("Chiudi"))
        b_chiudi.clicked.connect(self.reject)
        basso.addWidget(self.btn_simula)
        basso.addWidget(self.btn_interrompi)
        basso.addWidget(self.btn_applica)
        basso.addWidget(b_chiudi)
        v.addLayout(basso)
        # Invio nella casella dell'importo aggiunge l'ETF e basta (prima partiva
        # anche la simulazione, perche' "Simula" era il pulsante predefinito);
        # Invio nella casella dell'ISIN passa all'importo.
        for b in (b_add, b_togli, b_ripr, self.btn_simula, self.btn_interrompi,
                  self.btn_applica, b_chiudi):
            b.setAutoDefault(False)
            b.setDefault(False)
        self.nuovo_isin.returnPressed.connect(self.nuovo_importo.setFocus)
        self.tabella.itemChanged.connect(lambda _it: self._aggiorna_totali())
        self._riempi()

    # ------------------------------------------------------------- tabella
    def _riga(self, isin: str, nome: str, oggi: float, simulato: float) -> None:
        self.tabella.blockSignals(True)
        r = self.tabella.rowCount()
        self.tabella.insertRow(r)
        for col, testo in enumerate([isin, nome, importo(oggi, self._valuta())]):
            it = QTableWidgetItem(testo)
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if col == 2:
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.tabella.setItem(r, col, it)
        it = QTableWidgetItem(numero(simulato, 2))
        it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        it.setToolTip(tr("Importo da simulare in euro (0 = togli l'ETF). Doppio clic per "
                         "modificarlo."))
        self.tabella.setItem(r, 3, it)
        self.tabella.blockSignals(False)

    def _valuta(self) -> str:
        return self.service.portfolio.currency

    def _riempi(self) -> None:
        self.tabella.setRowCount(0)
        nomi = self.service.nomi_etf()
        for p in self.service.portfolio.positions:
            self._riga(p.isin.upper(), nomi.get(p.isin.upper(), p.isin), p.amount, p.amount)
        self.tabella.resizeColumnToContents(0)
        self._aggiorna_totali()

    def posizioni(self) -> tuple[list[tuple[str, float]], list[str]]:
        out, errori = [], []
        for r in range(self.tabella.rowCount()):
            isin = self.tabella.item(r, 0).text().strip().upper()
            testo = (self.tabella.item(r, 3).text() or "").strip()
            # Dalla 1.7.0 qualunque scrittura dello zero ("0.00", "0,000", "0 €")
            # toglie l'ETF: prima alcune davano l'errore "numero ambiguo".
            if not testo or re.fullmatch(r"[0\s.,€]*", testo.replace("EUR", "")):
                continue
            valore, errore = parse_importo(testo)
            if errore:
                errori.append(f"{isin}: {errore}")
                continue
            out.append((isin, valore))
        return out, errori

    def _aggiorna_totali(self) -> None:
        pos, errori = self.posizioni()
        oggi = self.service.portfolio.total_amount
        dopo = sum(a for _, a in pos)
        testo = tr("Oggi {oggi}; simulato {simulato} ({differenza} di differenza)",
                   oggi=importo(oggi, self._valuta()), simulato=importo(dopo, self._valuta()),
                   differenza=importo(dopo - oggi, self._valuta()))
        if errori:
            testo += " - " + tr("importi da correggere: {errori}", errori="; ".join(errori[:3]))
        self.totali.setText(testo)
        # "Applica" rende reale cio' che e' stato simulato: se dopo la simulazione
        # gli importi cambiano, va prima ripetuta la simulazione.
        simulate = getattr(self, "_posizioni", None)
        if self._ultima is not None and simulate is not None and not self._in_corso:
            cambiato = bool(errori) or sorted(pos) != sorted(simulate)
            self.btn_applica.setEnabled(not cambiato)
            if cambiato:
                self.stato.setText(tr("Importi cambiati dopo l'ultima simulazione: premi "
                                      "«Simula» per aggiornare il confronto prima di "
                                      "applicarlo."))
            else:
                self.stato.setText(tr("Simulazione completata."))

    def _aggiungi(self) -> None:
        isin = self.nuovo_isin.text().strip().upper()
        if not is_valid_isin(isin):
            QMessageBox.warning(self, tr("ISIN non valido"),
                                tr("'{isin}' non è un ISIN valido.", isin=isin))
            return
        valore, errore = parse_importo(self.nuovo_importo.text())
        if errore:
            QMessageBox.warning(self, tr("Importo non valido"), errore)
            return
        for r in range(self.tabella.rowCount()):
            if self.tabella.item(r, 0).text() == isin:
                self.tabella.item(r, 3).setText(numero(valore, 2))
                break
        else:
            meta = None
            try:
                meta = self.service.store.get_metadata(isin)
            except Exception:                         # noqa: BLE001
                pass
            self._riga(isin, (meta.name if meta and meta.name else tr(_NUOVO)),
                       0.0, valore)
        self.nuovo_isin.clear()
        self.nuovo_importo.clear()
        self._aggiorna_totali()

    def _togli(self) -> None:
        r = self.tabella.currentRow()
        if r < 0:
            return
        self.tabella.item(r, 3).setText("0")
        self._aggiorna_totali()

    # ------------------------------------------------------------ simulazione
    def simula(self) -> None:
        if self._in_corso:
            return
        pos, errori = self.posizioni()
        if errori:
            QMessageBox.warning(self, tr("Importi da correggere"), "\n".join(errori[:10]))
            return
        if not pos:
            QMessageBox.information(self, tr("Simulatore"), tr("Il portafoglio simulato è vuoto."))
            return
        import threading
        from app.gui.workers import SimulaWorker
        self._in_corso = True
        self.btn_simula.setEnabled(False)
        self.btn_applica.setEnabled(False)
        self.btn_interrompi.setText(tr("Interrompi"))
        self.btn_interrompi.setEnabled(True)
        self.btn_interrompi.setVisible(True)
        self.stato.setText(tr("Simulazione in corso..."))
        self._posizioni = pos
        # Un segnale di interruzione per ogni simulazione: niente stato condiviso
        # con l'aggiornamento della finestra principale.
        self._annulla = threading.Event()
        w = SimulaWorker(self.service, pos, annulla=self._annulla)
        w.signals.progress.connect(self._progresso)
        w.signals.finished.connect(self._fatto)
        w.signals.failed.connect(self._fallito)
        self.pool.start(w)

    def _progresso(self, i, n, isin, msg) -> None:
        if self._annulla is not None and self._annulla.is_set():
            return                        # resta il messaggio dell'interruzione
        self.stato.setText(semplice(f"{isin}: {tr_testo(msg)} ({i}/{n})"))

    def interrompi(self) -> None:
        """Ferma i download della simulazione dopo l'ETF in corso (dalla 1.8.0)."""
        if not self._in_corso or self._annulla is None:
            return
        self._annulla.set()
        self.btn_interrompi.setEnabled(False)
        self.btn_interrompi.setText(tr("Interruzione..."))
        self.stato.setText(tr("Interruzione: finito l'ETF in corso, il confronto usa i dati già "
                              "disponibili."))

    def _fine_lavoro(self) -> None:
        self._in_corso = False
        self.btn_interrompi.setVisible(False)
        self.btn_interrompi.setEnabled(True)
        self.btn_interrompi.setText(tr("Interrompi"))

    def reject(self) -> None:
        """Chiudi, Esc o la X durante una simulazione: si chiude quando finisce.

        Dalla 1.7.0. Prima la finestra si chiudeva subito e veniva distrutta
        mentre il calcolo (che può scaricare i dati degli ETF nuovi) era
        ancora in corso: alla fine il lavoro scriveva in una finestra che non
        c'era più. Dalla 1.8.0 la chiusura ferma anche i download (come
        «Interrompi»), così la finestra si chiude dopo l'ETF in corso.
        """
        if self._in_corso:
            self._chiudi_a_fine = True
            if self._annulla is not None:
                self._annulla.set()
            self.btn_simula.setEnabled(False)
            self.btn_applica.setEnabled(False)
            self.btn_interrompi.setEnabled(False)
            self.stato.setText(tr("La finestra si chiude appena finisce l'ETF in corso..."))
            return
        super().reject()

    def _fallito(self, messaggio: str) -> None:
        self._fine_lavoro()
        if getattr(self, "_chiudi_a_fine", False):
            super().reject()
            return
        self.btn_simula.setEnabled(True)
        self.stato.setText(tr("Simulazione non riuscita."))
        QMessageBox.warning(self, tr("Simulazione non riuscita"), semplice(messaggio))

    def _fatto(self, sim) -> None:
        self._fine_lavoro()
        if getattr(self, "_chiudi_a_fine", False):
            super().reject()
            return
        self.btn_simula.setEnabled(True)
        self.btn_applica.setEnabled(True)
        self._ultima = sim
        non_scaricati = getattr(sim, "non_scaricati", None) or []
        if non_scaricati:
            self.stato.setText(trn(len(non_scaricati),
                                   "Simulazione interrotta: {n} ETF nuovo senza dati. Premi "
                                   "«Simula» per scaricarlo e completare il confronto.",
                                   "Simulazione interrotta: {n} ETF nuovi senza dati. Premi "
                                   "«Simula» per scaricarli e completare il confronto."))
        else:
            self.stato.setText(tr("Simulazione completata."))
        self.risultato.setHtml(html_simulazione(sim, self._valuta()))
        # gli ETF nuovi ora hanno un nome (letto dall'emittente durante la simulazione)
        nomi = {e.isin: e.nome for e in sim.etf if getattr(e, "nome", None)}
        self.tabella.blockSignals(True)
        for r in range(self.tabella.rowCount()):
            isin = self.tabella.item(r, 0).text()
            cella = self.tabella.item(r, 1)
            if cella is not None and cella.text() == tr(_NUOVO) and nomi.get(isin) \
                    and nomi[isin] != isin:
                cella.setText(nomi[isin])
        self.tabella.blockSignals(False)

    def _applica(self) -> None:
        pos, errori = self.posizioni()
        if errori or not pos:
            return
        if sorted(pos) != sorted(getattr(self, "_posizioni", None) or []):
            QMessageBox.information(self, tr("Applica al portafoglio"),
                                    tr("Gli importi sono cambiati dopo l'ultima simulazione: "
                                       "premi «Simula» e controlla il confronto prima di "
                                       "applicarlo."))
            return
        box = QMessageBox(QMessageBox.Icon.Question, tr("Applica al portafoglio"),
                          tr("Rendere reale il portafoglio simulato? Gli importi diventano "
                             "quelli della colonna «Simulato» (gli ETF a 0 vengono tolti). Il "
                             "portafoglio attuale si può riaprire dalla copia automatica."),
                          parent=self)
        si = box.addButton(tr("Sì, applica"), QMessageBox.ButtonRole.YesRole)
        box.addButton(tr("No"), QMessageBox.ButtonRole.NoRole)
        box.exec()
        if box.clickedButton() is not si:
            return
        try:
            self.service.save_portfolio(self.service.percorso_copia(
                self.service.PREFISSO_COPIA_SIMULAZIONE))
            # come per "Rimuovi tutti": al massimo 3 copie, nessuna oltre 30 giorni
            if hasattr(self.service, "pulisci_copie_rimozione"):
                self.service.pulisci_copie_rimozione()
        except Exception:                             # noqa: BLE001
            pass
        self.service.applica_simulazione(pos)
        self.applicato = True
        self.accept()


def html_simulazione(sim, valuta: str = "EUR") -> str:
    """Confronto prima/dopo in HTML (anche per le prove automatiche)."""
    def tab(titolo, voci, *, euro=False, decimali=2, traduci=True):
        # traduci=False: le etichette sono nomi di aziende, da non tradurre
        if not voci:
            return ""
        h = [f"<h3>{escape(titolo)}</h3><table cellspacing='0' cellpadding='3' border='1' "
             f"width='100%'><tr><th align='left'>{tr('Voce')}</th><th>{tr('Oggi')}</th>"
             f"<th>{tr('Simulato')}</th><th>{tr('Differenza')}</th></tr>"]
        for c in voci:
            f = (lambda x: importo(x, valuta)) if euro else (lambda x: percentuale(x, decimali))
            d = c.differenza
            if d is None:
                colore, diff = "#334155", tr("n.d.")
            else:
                colore = "#334155" if abs(d) < 0.005 else ("#166534" if d > 0 else "#b91c1c")
                diff = (importo(d, valuta) if euro
                        else tr("{valore} punti", valore=numero(d, decimali, segno=True)))
            etichetta = tr_testo(c.etichetta) if traduci else c.etichetta
            h.append(f"<tr><td>{escape(etichetta)}</td><td align='right'>{f(c.prima)}</td>"
                     f"<td align='right'>{f(c.dopo)}</td>"
                     f"<td align='right' style='color:{colore}'>{diff}</td></tr>")
        return "".join(h) + "</table>"

    h = ["<h2>" + tr("Oggi {oggi} &rarr; simulato {simulato}",
                     oggi=importo(sim.totale_prima, valuta),
                     simulato=importo(sim.totale_dopo, valuta)) + "</h2>"]
    non_scaricati = getattr(sim, "non_scaricati", None) or []
    if non_scaricati:
        h.append("<p style='color:#92400e'>"
                 + trn(len(non_scaricati),
                       "<b>Simulazione interrotta.</b> {n} ETF nuovo non è stato scaricato "
                       "({isin}): conta nell'importo ma non nelle esposizioni. Premi «Simula» "
                       "per scaricarlo e completare il confronto.",
                       "<b>Simulazione interrotta.</b> {n} ETF nuovi non sono stati scaricati "
                       "({isin}): contano nell'importo ma non nelle esposizioni. Premi «Simula» "
                       "per scaricarli e completare il confronto.",
                       isin=escape(", ".join(non_scaricati)))
                 + "</p>")
    cambiati = [e for e in sim.etf if e.stato]
    if cambiati:
        h.append("<h3>" + tr("ETF cambiati") + "</h3><ul>")
        for e in cambiati:
            h.append(f"<li><b>{escape(tr_testo(e.stato))}</b>: {escape(e.nome)} ({e.isin}) "
                     f"{importo(e.importo_prima, valuta)} &rarr; {importo(e.importo_dopo, valuta)}</li>")
        h.append("</ul>")
    if sim.problemi:
        h.append("<p style='color:#b91c1c'>"
                 + tr("<b>Dati non disponibili</b> (questi ETF entrano nell'importo ma non nelle "
                      "esposizioni):") + "<br>" + "<br>".join(
                     f"{escape(i)}: {escape(tr_testo(m))}" for i, m in sim.problemi) + "</p>")
    h.append("<p>" + tr("Parte scomposta nei singoli titoli: oggi {oggi}, simulato {simulato}.",
                        oggi=percentuale(sim.copertura_prima, 1),
                        simulato=percentuale(sim.copertura_dopo, 1)) + "</p>")
    h.append(tab(tr("Parti del portafoglio"), sim.parti))
    for s in sim.sovrapposizioni:
        h.append("<h3>" + tr("Sovrapposizione di {nome} con il portafoglio di oggi",
                             nome=escape(s.nome)) + "</h3>"
                 "<p>" + tr("Il <b>{quota}</b> della parte azionaria del nuovo ETF è investito in "
                            "aziende che hai già ({n} aziende in comune). Sovrapposizione dei "
                            "pesi: <b>{sovrapposizione}</b> (somma, azienda per azienda, del peso "
                            "minore fra ETF e portafoglio: 100% = composizione identica, 0% = "
                            "nessuna azienda in comune).",
                            quota=percentuale(s.quota_gia_posseduta, 1), n=s.aziende_in_comune,
                            sovrapposizione=percentuale(s.percentuale, 1)) + "</p>")
        if s.principali:
            h.append("<table cellspacing='0' cellpadding='3' border='1'><tr><th align='left'>"
                     + tr("Azienda") + "</th><th>" + tr("Peso nel nuovo ETF") + "</th><th>"
                     + tr("Peso nel portafoglio") + "</th></tr>"
                     + "".join(f"<tr><td>{escape(n)}</td><td align='right'>{percentuale(a, 2)}"
                               f"</td><td align='right'>{percentuale(b, 2)}</td></tr>"
                               for n, a, b in s.principali[:8]) + "</table>")
    if sim.costi:
        h.append("<h3>" + tr("Costi") + "</h3><table cellspacing='0' cellpadding='3' border='1'>"
                 f"<tr><th align='left'>{tr('Voce')}</th><th>{tr('Oggi')}</th>"
                 f"<th>{tr('Simulato')}</th></tr>")
        for c in sim.costi:
            euro = "EUR" in c.etichetta

            def f(x, euro=euro):
                if x is None:
                    return tr("n.d.")     # TER non pubblicato: mai mostrato come 0%
                return importo(x, valuta) if euro else percentuale(x, 3)
            h.append(f"<tr><td>{escape(tr_testo(c.etichetta))}</td><td align='right'>{f(c.prima)}"
                     f"</td><td align='right'>{f(c.dopo)}</td></tr>")
        h.append("</table>")
    h.append(tab(tr("Aree geografiche (parte azionaria)"), sim.aree))
    h.append(tab(tr("Paesi principali (parte azionaria)"), sim.paesi))
    h.append(tab(tr("Settori (parte azionaria)"), sim.settori))
    h.append(tab(tr("Aziende principali (parte azionaria)"), sim.aziende, traduci=False))
    conc = [c for c in sim.concentrazione if "Numero" not in c.etichetta]
    h.append(tab(tr("Concentrazione"), conc))
    numero_az = next((c for c in sim.concentrazione if "Numero" in c.etichetta), None)
    if numero_az is not None:
        h.append("<p>" + tr("Aziende distinte: {prima} &rarr; {dopo}.",
                            prima=int(numero_az.prima), dopo=int(numero_az.dopo)) + "</p>")
    h.append("<p><i>" + tr("Simulazione descrittiva: non è un consiglio di investimento. I dati "
                           "sono quelli ufficiali già usati dal programma, con le loro date.")
             + "</i></p>")
    return "".join(h)
