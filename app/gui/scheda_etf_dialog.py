"""Finestra "Dettaglio ETF": descrizione e composizione del singolo ETF.

Dalla 1.4.0 (doppio clic). Dalla 1.6.0:
  * si apre con un clic sul NOME dell'ETF, con il doppio clic sulla riga, con
    il pulsante "Dettagli", con Invio o Ctrl+D; una sola finestra per ETF (se
    è già aperta torna in primo piano);
  * non blocca il programma: si apre subito e i dati arrivano da un lavoro in
    background. Ogni richiesta ha un numero: una risposta arrivata in ritardo
    (per esempio dopo un secondo aggiornamento) viene scartata, così la
    finestra non può mostrare i dati di un altro ETF o di una richiesta vecchia;
  * identità completa (classe, ticker, mercato), replica con la fonte,
    natura della composizione, qualità, date di dati, acquisizione e ultima
    verifica, anomalie, avvertenze per sintetici e ibridi;
  * schede in più: Concentrazione, Patrimonio detenuto (sintetici e ibridi),
    Indice di riferimento (se l'emittente lo pubblica), Fonti e qualità;
  * pulsante "Aggiorna dati dell'ETF" (rilegge la fonte online per questo ETF).

Il contenuto arriva già calcolato da app/analytics/scheda_etf.py: qui c'è
solo la presentazione.
"""
from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QPushButton, QSplitter, QTableView, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout, QWidget,
)

from app.gui.charts import HBarChart, top_n_with_other
from app.gui.models import Column, ObjectTableModel, SortFilterProxy
from app.gui.testo_sicuro import PaginaSicura, semplice
from app.i18n import N_, maiuscola_iniziale, minuscola_iniziale, tr, tr_testo
from app.utils import formato
from app.utils.formato import accenti, importo, numero, percentuale
from app.utils.parsing import e_indirizzo_web


def _tabella(view: QTableView, stretch: int | None = 0) -> None:
    from PySide6.QtCore import QSortFilterProxyModel
    ordinabile = isinstance(view.model(), QSortFilterProxyModel)
    view.setSortingEnabled(ordinabile)
    view.setAlternatingRowColors(True)
    view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    view.verticalHeader().setVisible(False)
    view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    if stretch is not None:
        view.horizontalHeader().setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    view.resizeColumnsToContents()


def _data(d, ora: bool = False) -> str:
    if not d:
        return ""
    return formato.data_ora(d) if ora else formato.data(d)


#: esito dell'ultimo controllo online (si traduce quando si mostra)
_ESITI = {"ok": N_("riuscita"), "failed": N_("fallita"), "suspect": N_("dati sospetti, scartati"),
          "not_supported": N_("nessuna fonte automatica")}


def _esito(codice) -> str:
    return tr_testo(_ESITI.get(codice, codice))


def _testo(t) -> str:
    """Testo arrivato dalle analisi, tradotto e con le lettere accentate."""
    return accenti(tr_testo(t))


def _valore_chiave(valore: str) -> str:
    """Valore dei Dati chiave: «Accumulazione» ha l'iniziale maiuscola solo per la tabella,
    il catalogo ha «accumulazione». Si traduce la forma minuscola e si rimette la maiuscola."""
    tradotto = tr_testo(valore)
    if tradotto == valore and valore[:1].isupper() and not valore[1:2].isupper():
        minuscolo = valore[:1].lower() + valore[1:]      # la chiave italiana, anche in tedesco
        if tr_testo(minuscolo) != minuscolo:
            return maiuscola_iniziale(tr_testo(minuscolo))
    return tradotto


class ETFDetailDialog(QDialog):
    """Descrizione e composizione di un ETF del portafoglio."""

    #: chiede alla finestra principale di rileggere online i dati di questo ETF
    richiestaAggiornamento = Signal(str)

    def __init__(self, scheda=None, valuta: str = "EUR", parent=None, *, isin: str | None = None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.valuta = valuta
        self.scheda = None
        self.isin = (isin or (scheda.isin if scheda is not None else "")).upper()
        #: numero dell'ultima richiesta di dati: le risposte di richieste
        #: precedenti vengono ignorate (vedi applica_risultato)
        self.richiesta = 0
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 1180, 800)
        v = QVBoxLayout(self)
        self.testa = QLabel("")
        self.testa.setTextFormat(Qt.TextFormat.RichText)
        self.testa.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.testa.setWordWrap(True)
        v.addWidget(self.testa)
        self.stato = QLabel("")
        self.stato.setWordWrap(True)
        self.stato.setStyleSheet("padding:4px 8px; border-radius:4px; background:#f1f5f9; color:#0f172a;")
        self.stato.setVisible(False)
        v.addWidget(self.stato)
        self.schede = QTabWidget()
        v.addWidget(self.schede, 1)

        basso = QHBoxLayout()
        self.btn_aggiorna = QPushButton(tr("Aggiorna dati dell'ETF"))
        self.btn_aggiorna.setToolTip(tr("Rilegge la fonte online di questo ETF (posizioni, scheda "
                                        "del fondo, ripartizioni pubblicate). Se la fonte non "
                                        "risponde restano i dati precedenti con la loro data."))
        self.btn_aggiorna.clicked.connect(lambda: self.richiestaAggiornamento.emit(self.isin))
        basso.addWidget(self.btn_aggiorna)
        self.btn_pagina = QPushButton(tr("Apri la pagina dell'emittente"))
        self.btn_pagina.setEnabled(False)
        self.btn_pagina.clicked.connect(self._apri_pagina)
        basso.addWidget(self.btn_pagina)
        self.btn_copia = QPushButton(tr("Copia ISIN"))
        self.btn_copia.clicked.connect(
            lambda: QGuiApplication.clipboard().setText(self.isin))
        basso.addWidget(self.btn_copia)
        basso.addStretch(1)
        chiudi = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        chiudi.button(QDialogButtonBox.StandardButton.Close).setText(tr("Chiudi"))
        chiudi.rejected.connect(self.reject)
        chiudi.button(QDialogButtonBox.StandardButton.Close).clicked.connect(self.accept)
        basso.addWidget(chiudi)
        v.addLayout(basso)

        self.setWindowTitle(tr("Dettaglio ETF - {nome}", nome=self.isin))
        if scheda is not None:
            self.mostra(scheda)
        else:
            self.in_caricamento()

    # ------------------------------------------------------------ stati
    def nuova_richiesta(self) -> int:
        self.richiesta += 1
        return self.richiesta

    def in_caricamento(self, testo: str | None = None) -> None:
        self.stato.setText(tr("Caricamento dei dati dell'ETF...") if testo is None
                           else semplice(testo))
        self.stato.setStyleSheet("padding:4px 8px; border-radius:4px; background:#e0f2fe; color:#0f172a;")
        self.stato.setVisible(True)
        if self.scheda is None:
            self.testa.setText(f"<h2 style='margin:0'>{escape(self.isin)}</h2>")
        self.btn_aggiorna.setEnabled(False)

    def errore(self, testo: str) -> None:
        self.stato.setText(semplice(testo))
        self.stato.setStyleSheet("padding:4px 8px; border-radius:4px; background:#fee2e2;"
                                 "color:#991b1b;")
        self.stato.setVisible(True)
        self.btn_aggiorna.setEnabled(True)

    def imposta_occupato(self, occupato: bool) -> None:
        """Mentre la finestra principale lavora il pulsante di aggiornamento è spento."""
        self.btn_aggiorna.setEnabled(not occupato and self.scheda is not None)

    def applica_risultato(self, isin: str, richiesta: int, scheda) -> bool:
        """Mostra il risultato solo se è dell'ETF di questa finestra e dell'ultima richiesta."""
        if (isin or "").upper() != self.isin or richiesta != self.richiesta:
            return False
        if scheda is None or getattr(scheda, "isin", "").upper() != self.isin:
            return False
        self.mostra(scheda)
        return True

    def applica_errore(self, isin: str, richiesta: int, testo: str) -> bool:
        if (isin or "").upper() != self.isin or richiesta != self.richiesta:
            return False
        self.errore(tr("Dettaglio non disponibile: {errore}", errore=tr_testo(testo)))
        return True

    # ------------------------------------------------------------ contenuto
    def mostra(self, scheda) -> None:
        self.scheda = scheda
        self.isin = scheda.isin.upper()
        self.setWindowTitle(tr("Dettaglio ETF - {nome}", nome=scheda.nome))
        self.stato.setVisible(False)
        self.btn_aggiorna.setEnabled(True)
        self.testa.setText(self._html_testa())
        url = getattr(scheda, "pagina_web", None)
        self._url_pagina = url
        # Solo una pagina web vera: per alcuni emittenti le fonti sono servizi dati.
        self.btn_pagina.setEnabled(bool(url))
        self.btn_pagina.setToolTip(
            semplice(url) if url else tr("Per questo emittente il programma non conosce l'indirizzo "
                                    "della pagina del fondo (le sue fonti sono servizi dati): "
                                    "cerca l'ISIN sul sito dell'emittente."))
        corrente = self.schede.tabText(self.schede.currentIndex()) if self.schede.count() else ""
        while self.schede.count():
            w = self.schede.widget(0)
            self.schede.removeTab(0)
            w.deleteLater()
        self._costruisci_schede()
        for i in range(self.schede.count()):
            if self.schede.tabText(i) == corrente:
                self.schede.setCurrentIndex(i)
                break

    def _apri_pagina(self) -> None:
        if getattr(self, "_url_pagina", None):
            QDesktopServices.openUrl(QUrl(str(self._url_pagina)))

    def _costruisci_schede(self) -> None:
        s = self.scheda
        self.descrizione = PaginaSicura()
        self.descrizione.setOpenExternalLinks(True)
        self.descrizione.setHtml(self._html_descrizione())
        self.schede.addTab(self.descrizione, tr("Descrizione"))

        if not s.composizione_mostrata:
            msg = PaginaSicura()
            msg.setOpenExternalLinks(True)
            corpo = ("<h3>" + tr("Esposizione economica non disponibile") + "</h3>"
                     f"<p>{escape(_testo(s.motivo_non_mostrata))}</p>")
            if s.avvertenze_replica:
                corpo += "<ul>" + "".join(f"<li>{escape(_testo(a))}</li>"
                                          for a in s.avvertenze_replica) + "</ul>"
            msg.setHtml(corpo)
            self.schede.addTab(msg, tr("Composizione"))
        elif s.obbligazionario:
            # il primo argomento di _scheda_voci è una chiave (in italiano): si traduce dentro
            self._scheda_posizioni(s.posizioni, obbligazioni=True, titolo=tr("Titoli"))
            self._scheda_voci(N_("Paesi"), s.paesi, tr("Paese dell'emittente (rischio)"))
            self._scheda_voci(N_("Tipo di emittente"), s.categorie,
                              tr("Chi ha emesso le obbligazioni"))
            self._scheda_voci(N_("Scadenze"), s.scadenze, tr("Vita residua dei titoli"),
                              ordina=False)
            nota_rating = (tr("Ripartizione per rating del fondo pubblicata dall'emittente")
                           if s.rating_da_pagina else
                           tr("Rating dei titoli come lo pubblica l'emittente"))
            self._scheda_voci(N_("Rating"), s.rating, nota_rating, ordina=False)
            self._scheda_voci(N_("Valute"), s.valute, tr("Valuta in cui sono emessi i titoli"))
        else:
            self._scheda_posizioni(s.posizioni, obbligazioni=False, titolo=tr("Posizioni"))
            self._scheda_voci(N_("Paesi"), s.paesi, tr("Distribuzione geografica dell'ETF"))
            self._scheda_voci(N_("Settori"), s.settori, tr("Settori GICS dell'ETF"))
            self._scheda_concentrazione()
        if s.posizioni_detenute:
            self._scheda_detenuto()
        if s.indice_pubblicato is not None:
            self._scheda_indice()
        self._scheda_fonti()

    # ----------------------------------------------------------- intestazione
    def _html_testa(self) -> str:
        s = self.scheda
        from app.analytics.composizione import DESCRIZIONI, ETICHETTE_DISPONIBILITA
        pezzi_id = [escape(s.isin), escape(s.emittente),
                    f"<b>{escape(tr_testo(s.classe.classe.etichetta))}</b>"]
        if s.classe_quota:
            pezzi_id.append(tr("classe {classe}", classe=escape(str(s.classe_quota))))
        if s.ticker:
            pezzi_id.append(tr("ticker {ticker}", ticker=escape(str(s.ticker))))
        if s.mercato:
            pezzi_id.append(tr("mercato {mercato}", mercato=escape(str(s.mercato))))
        rep = s.replica
        replica = (tr("Replica: <b>{replica}</b>", replica=escape(tr_testo(rep.etichetta)))
                   + " <span style='color:#334155'>"
                   f"({escape(tr_testo(rep.fonte))}{' «' + escape(rep.testo_fonte) + '»' if rep.testo_fonte else ''})"
                   f"</span>") if rep is not None else ""
        tipo = (tr("Composizione mostrata: <b>{tipo}</b>",
                   tipo=escape(tr_testo(DESCRIZIONI[s.tipo_composizione].etichetta)))
                if s.tipo_composizione is not None else tr("Composizione: <b>non disponibile</b>"))
        qual = (tr("Qualità: <b>{qualita}</b>", qualita=escape(tr_testo(s.qualita.etichetta)))
                if s.qualita is not None else "")
        disp = (f"<b>{escape(tr_testo(ETICHETTE_DISPONIBILITA.get(s.disponibilita, '')))}</b>"
                if s.disponibilita is not None else "")
        if s.data_posizioni:
            quando = tr("Dati al <b>{data}</b>", data=_data(s.data_posizioni))
            if s.eta_giorni is not None:
                quando += " " + tr("({n} gg)", n=s.eta_giorni)
        else:
            quando = tr("Data delle posizioni <b>non dichiarata</b>")
        date = [quando]
        if s.data_download:
            date.append(tr("acquisiti il {data}", data=_data(s.data_download, True)))
        if s.ultimo_controllo:
            date.append(tr("ultima verifica online {data}", data=_data(s.ultimo_controllo, True)))
        else:
            date.append(tr("mai verificati online da questa installazione"))
        if s.esito_ultimo_controllo and s.esito_ultimo_controllo != "ok":
            date.append("<span style='color:#b91c1c'>"
                        + tr("ultimo tentativo {data}: {esito}",
                             data=_data(s.ultimo_tentativo, True),
                             esito=escape(_esito(s.esito_ultimo_controllo)))
                        + "</span>")
        soldi = tr("il tuo importo: <b>{importo}</b>", importo=importo(s.importo, self.valuta))
        if s.peso_portafoglio is not None:
            soldi += " " + tr("({peso} del portafoglio)", peso=percentuale(s.peso_portafoglio, 2))
        stato = (" &middot; " + tr("stato: <b>{stato}</b>", stato=escape(tr_testo(s.stato_dati)))
                 if s.stato_dati else "")
        return (f"<h2 style='margin:0'>{escape(s.nome)}</h2>"
                f"<p style='margin:4px 0'>{' &middot; '.join(pezzi_id)} &middot; {soldi}</p>"
                f"<p style='margin:4px 0'>{replica} &middot; {tipo} &middot; {qual}"
                f"{' &middot; ' + disp if disp else ''}</p>"
                f"<p style='margin:4px 0'>{' &middot; '.join(date)}{stato}</p>")

    # ----------------------------------------------------------- descrizione
    def _html_descrizione(self) -> str:
        s = self.scheda
        h = []
        if s.avvertenze_replica:
            h.append("<div style='background:#fef9c3; color:#0f172a;padding:6px'><h3 style='margin:2px 0'>"
                     + tr("Che cosa stai guardando") + "</h3><ul>")
            h += [f"<li>{escape(_testo(a))}</li>" for a in s.avvertenze_replica]
            h.append("</ul></div>")
        h.append("<h3>" + tr("In breve") + "</h3><ul>")
        h += [f"<li>{escape(maiuscola_iniziale(_testo(f)))}</li>" for f in s.sintesi]
        h.append("</ul>")
        if s.obiettivo:
            # Dalla 1.9.0 la nota compare se il testo non è nella lingua dell'interfaccia
            from app.i18n import lingua as lingua_interfaccia
            note = {"it": tr("(testo dell'emittente, in italiano)"),
                    "en": tr("(testo dell'emittente, in inglese)"),
                    "nl": tr("(testo dell'emittente, in olandese)"),
                    "fr": tr("(testo dell'emittente, in francese)"),
                    "de": tr("(testo dell'emittente, in tedesco)"),
                    "es": tr("(testo dell'emittente, in spagnolo)")}
            codice = s.lingua_obiettivo or ""
            lingua = ("" if codice in ("", lingua_interfaccia()) else " " + note.get(codice, ""))
            h.append("<h3>" + tr("Obiettivo dichiarato dall'emittente") + f"{escape(lingua)}</h3>")
            h.append(f"<blockquote style='margin-left:12px'>{escape(s.obiettivo)}</blockquote>")
        if s.punti_chiave:
            h.append("<h4>" + tr("Punti chiave secondo l'emittente") + "</h4><ul>")
            h += [f"<li>{escape(p)}</li>" for p in s.punti_chiave]
            h.append("</ul>")
        if s.benchmark:
            h.append("<p><b>" + tr("Indice di riferimento (benchmark):")
                     + f"</b> {escape(s.benchmark)}</p>")
        if s.descrizione_indice:
            h.append("<h4>" + tr("L'indice, secondo l'emittente (in inglese)") + "</h4>")
            h.append(f"<p>{escape(s.descrizione_indice)}</p>")
        if s.dati_chiave:
            h.append("<h3>" + tr("Dati chiave") + "</h3><table cellspacing='0' cellpadding='3'>")
            for etichetta, valore in s.dati_chiave:
                h.append(f"<tr><td style='color:#334155;padding-right:18px'>{escape(tr_testo(etichetta))}</td>"
                         f"<td><b>{escape(_valore_chiave(valore))}</b></td></tr>")
            h.append("</table>")
        else:
            h.append("<p><i>" + tr("L'emittente non pubblica dati chiave leggibili per questo ETF "
                                   "(o non sono ancora stati scaricati: premi «Aggiorna dati»).")
                     + "</i></p>")
        from app.analytics.scheda_etf import apribile_nel_browser, e_pagina_web
        fonti = []
        if s.fonte_profilo and str(s.fonte_profilo).startswith("http"):
            letto = (", " + tr("letti il {data}", data=formato.data_ora(s.profilo_letto_il))
                     if getattr(s, "profilo_letto_il", None) else "")
            url = escape(s.fonte_profilo)
            if e_pagina_web(s.fonte_profilo):
                dove = tr("<a href='{url}'>pagina dell'emittente</a>", url=url)
            elif apribile_nel_browser(s.fonte_profilo):
                dove = tr("<a href='{url}'>servizio dati dell'emittente</a> "
                          "(non è una pagina web)", url=url)
            else:
                dove = tr("servizio dati dell'emittente <i>{url}</i> (risponde "
                          "solo al programma, non si apre nel browser)", url=url)
            fonti.append(tr("Descrizione e dati chiave: {dove}{letto}.", dove=dove, letto=letto))
        if s.fonte_url and str(s.fonte_url).startswith("http"):
            url = escape(s.fonte_url)
            if apribile_nel_browser(s.fonte_url):
                dove = tr("<a href='{url}'>file delle posizioni</a>", url=url)
            else:
                dove = tr("servizio dati dell'emittente <i>{url}</i> (non si apre "
                          "nel browser)", url=url)
            fonti.append(tr("Composizione: {dove} ({metodo}), {n} righe, somma dei pesi {somma}.",
                            dove=dove, metodo=escape(tr_testo(s.metodo or "")), n=s.n_posizioni,
                            somma=percentuale(s.somma_pesi, 2)))
        if fonti:
            h.append("<h4>" + tr("Fonti") + "</h4><p>" + "<br>".join(fonti) + "</p>")
        if s.qualita is not None:
            h.append("<h4>" + tr("Qualità dei dati: {qualita}",
                                 qualita=escape(tr_testo(s.qualita.etichetta))) + "</h4><ul>")
            h += [f"<li>{escape(_testo(m))}</li>" for m in s.qualita.motivi]
            h.append("</ul>")
        if s.anomalie:
            h.append("<h4>" + tr("Anomalie osservate nel file (nessuna correzione applicata)")
                     + "</h4><ul>")
            h += [f"<li>{escape(_testo(a))}</li>" for a in s.anomalie]
            h.append("</ul>")
        if s.avvisi:
            h.append("<h4>" + tr("Note sui dati") + "</h4><ul>")
            h += [f"<li style='color:#334155'>{escape(_testo(a))}</li>" for a in s.avvisi[:10]]
            h.append("</ul>")
        return "".join(h)

    # ------------------------------------------------------------- posizioni
    def _widget_posizioni(self, righe, *, obbligazioni: bool, nota: str) -> QWidget:
        cur = self.valuta
        w = QWidget()
        lay = QVBoxLayout(w)
        barra = QHBoxLayout()
        cerca = QLineEdit()
        cerca.setPlaceholderText(tr("Cerca titolo, ISIN, paese..."))
        cerca.setClearButtonEnabled(True)
        somma = sum(r.peso for r in righe)
        barra.addWidget(QLabel(tr("{n} righe pubblicate dall'emittente, somma dei pesi {somma}",
                                  n=len(righe), somma=percentuale(somma, 2))))
        barra.addStretch(1)
        barra.addWidget(cerca, 1)
        lay.addLayout(barra)
        si = tr("sì")
        # paesi, settori, tipi e rating arrivano dalle analisi in italiano: si traducono
        # nella colonna (anche ordinamento e ricerca usano il testo mostrato)
        col = [
            Column(tr("Titolo"), lambda r: r.nome),
            Column("ISIN", lambda r: r.isin or ""),
            Column(tr("Paese"), lambda r: tr_testo(r.paese or "")),
        ]
        if obbligazioni:
            col += [
                Column(tr("Tipo di emittente"), lambda r: tr_testo(r.settore or "")),
                Column(tr("Cedola %"), lambda r: r.cedola, Qt.AlignmentFlag.AlignRight,
                       fmt=lambda x: "" if x is None else numero(x, 3)),
                Column(tr("Scadenza"), lambda r: r.scadenza,
                       fmt=lambda d: formato.data(d),
                       sort_getter=lambda r: r.scadenza.toordinal() if r.scadenza else 0),
                Column(tr("Rating"), lambda r: tr_testo(r.rating or "")),
                Column(tr("Valuta"), lambda r: r.valuta or ""),
            ]
        else:
            col += [
                Column(tr("Settore"), lambda r: tr_testo(r.settore or "")),
                Column(tr("Ticker"), lambda r: r.ticker or ""),
                Column(tr("Tipo"), lambda r: tr_testo(r.tipo)),
            ]
        col += [
            Column(tr("Peso %"), lambda r: r.peso, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: percentuale(x, 4)),
            Column(tr("Il tuo importo ({valuta})", valuta=cur), lambda r: r.valore,
                   Qt.AlignmentFlag.AlignRight, fmt=lambda x: numero(x, 2)),
            Column(tr("Dati da altri emittenti"), lambda r: si if r.completato else ""),
        ]
        modello = ObjectTableModel(col, righe, w)
        proxy = SortFilterProxy(w)
        proxy.setSourceModel(modello)
        cerca.textChanged.connect(proxy.set_search)
        vista = QTableView()
        vista.setModel(proxy)
        _tabella(vista, stretch=0)
        vista.sortByColumn(len(col) - 3, Qt.SortOrder.DescendingOrder)
        grafico = HBarChart()
        grafico.setMinimumHeight(160)
        prime = [(r.nome, r.valore, r.peso) for r in righe[:15]]
        grafico.set_data(prime, cur, tr("Prime {n} righe per peso (% del fondo)", n=len(prime)),
                         empty_text=tr("Nessuna posizione."))
        sp = QSplitter(Qt.Orientation.Vertical)
        sp.addWidget(grafico)
        sp.addWidget(vista)
        sp.setStretchFactor(0, 2)
        sp.setStretchFactor(1, 3)
        lay.addWidget(sp, 1)
        etichetta = QLabel(f"<i>{nota}</i>")
        etichetta.setWordWrap(True)
        lay.addWidget(etichetta)
        w.vista = vista
        w.grafico = grafico
        return w

    def _scheda_posizioni(self, righe, *, obbligazioni: bool, titolo: str) -> None:
        w = self._widget_posizioni(
            righe, obbligazioni=obbligazioni,
            nota=tr("Peso % = quota del fondo come la pubblica l'emittente (denominatore: "
                    "patrimonio del fondo). «Il tuo importo» = importo investito x peso. La colonna "
                    "«Dati da altri emittenti» segna le righe completate per ISIN con i file di "
                    "altri emittenti (vedi guida)."))
        self.posizioni_view = w.vista
        self.posizioni_grafico = w.grafico
        self.schede.addTab(w, titolo)

    # ---------------------------------------------------------------- voci
    def _widget_voci(self, titolo: str, voci, sottotitolo: str, *, ordina: bool = True,
                     unita: str | None = None, nota: str = "") -> QWidget:
        """titolo: chiave in italiano ("Paesi", "Settori"...); sottotitolo, unità e nota
        arrivano già tradotti."""
        cur = self.valuta
        if unita is None:
            unita = tr("% del fondo")
        w = QWidget()
        lay = QVBoxLayout(w)
        grafico = HBarChart()
        # etichette in italiano: il grafico le traduce quando le disegna
        elementi = [(v.etichetta, v.valore, v.peso) for v in voci]
        grafico.set_data(top_n_with_other(elementi, 20) if ordina else elementi, cur,
                         f"{sottotitolo} ({unita})",
                         empty_text=tr("L'emittente non pubblica questo dato per l'ETF."))
        modello = ObjectTableModel([
            Column(tr({"Paesi": N_("Paese"), "Settori": N_("Settore"),
                       "Scadenze": N_("Vita residua"), "Valute": N_("Valuta")}.get(titolo, titolo)),
                   lambda r: tr_testo(r.etichetta)),
            Column(unita[:1].upper() + unita[1:], lambda r: r.peso, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: percentuale(x, 3)),
            Column(tr("Il tuo importo ({valuta})", valuta=cur), lambda r: r.valore,
                   Qt.AlignmentFlag.AlignRight, fmt=lambda x: numero(x, 2)),
        ], list(voci), w)
        vista = QTableView()
        vista.setModel(modello)
        _tabella(vista, stretch=0)
        sp = QSplitter(Qt.Orientation.Vertical)
        sp.addWidget(grafico)
        sp.addWidget(vista)
        sp.setStretchFactor(0, 3)
        sp.setStretchFactor(1, 2)
        lay.addWidget(sp, 1)
        somma = sum(v.peso for v in voci)
        testo = ("<i>" + tr("Denominatore: patrimonio del fondo (100%). Somma delle righe: "
                            "{somma}; la differenza da 100% è liquidità, derivati o "
                            "posizioni non pubblicate, non ridistribuita.",
                            somma=percentuale(somma, 2)))
        if nota:
            testo += " " + escape(nota)
        etichetta = QLabel(testo + "</i>")
        etichetta.setWordWrap(True)
        lay.addWidget(etichetta)
        w.grafico, w.modello, w.vista = grafico, modello, vista
        return w

    def _scheda_voci(self, titolo: str, voci, sottotitolo: str, *, ordina: bool = True) -> None:
        w = self._widget_voci(titolo, voci, sottotitolo, ordina=ordina)
        if titolo == "Paesi":
            self.paesi_grafico, self.paesi_modello = w.grafico, w.modello
        elif titolo == "Settori":
            self.settori_grafico, self.settori_modello = w.grafico, w.modello
        self.schede.addTab(w, tr(titolo))

    # -------------------------------------------------------- concentrazione
    def _scheda_concentrazione(self) -> None:
        from app.analytics.concentrazione import SOGLIE, del_fondo
        conc = del_fondo(self.scheda)
        w = QWidget()
        lay = QVBoxLayout(w)
        t = QTableWidget(3, len(SOGLIE) + 3)
        t.setHorizontalHeaderLabels([tr("Dimensione")]
                                    + [(tr("Prima voce") if n == 1 else tr("Prime {n}", n=n))
                                       for n in SOGLIE]
                                    + [tr("Voci classificate"), "HHI (0-1)"])
        for r, chiave in enumerate(("aziende", "paesi", "settori")):
            c = conc[chiave]
            t.setItem(r, 0, QTableWidgetItem({"aziende": tr("Posizioni (titoli)"),
                                              "paesi": tr("Paesi"),
                                              "settori": tr("Settori")}[chiave]))
            for j, n in enumerate(SOGLIE, start=1):
                t.setItem(r, j, QTableWidgetItem(percentuale(c.quote_prime[n], 2)))
            t.setItem(r, len(SOGLIE) + 1, QTableWidgetItem(str(c.n_voci)))
            t.setItem(r, len(SOGLIE) + 2, QTableWidgetItem(
                "" if c.hhi is None else numero(c.hhi, 4)))
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.verticalHeader().setVisible(False)
        t.resizeColumnsToContents()
        lay.addWidget(t)
        grafico = HBarChart()
        az = conc["aziende"]
        grafico.set_data([(tr("Prima posizione") if n == 1 else tr("Prime {n} posizioni", n=n),
                           self.scheda.importo * az.quote_prime[n] / 100.0, az.quote_prime[n])
                          for n in SOGLIE], self.valuta,
                         tr("Peso cumulato delle prime posizioni (% del fondo)"))
        lay.addWidget(grafico, 1)
        nota = QLabel("<i>" + tr("Percentuali sul patrimonio del fondo. Le voci «Non classificato», "
                                 "liquidità e derivati non sono contate come posizioni. HHI = "
                                 "somma dei quadrati delle quote sulle sole voci classificate "
                                 "(1 = tutto in una voce): non si calcola se ci sono pesi "
                                 "negativi.") + "</i>")
        nota.setWordWrap(True)
        lay.addWidget(nota)
        self.concentrazione_tabella = t
        self.schede.addTab(w, tr("Concentrazione"))

    # ---------------------------------------------- patrimonio detenuto (D, E)
    def _scheda_detenuto(self) -> None:
        s = self.scheda
        from app.analytics.composizione import DESCRIZIONI
        w = QWidget()
        lay = QVBoxLayout(w)
        tipo = (tr_testo(DESCRIZIONI[s.tipo_composizione].etichetta)
                if s.tipo_composizione is not None else tr("contenuto del file"))
        avviso = QLabel(
            "<b>" + tr("Questo NON è l'esposizione economica dell'ETF.") + "</b> "
            + tr("È il {tipo} pubblicato dall'emittente: titoli che il fondo possiede ma il cui "
                 "rendimento non è quello che riceve l'investitore. Non entra in aziende, paesi e "
                 "settori del portafoglio.", tipo=escape(minuscola_iniziale(tipo))))
        avviso.setWordWrap(True)
        avviso.setStyleSheet("background:#fef3c7; color:#0f172a; padding:6px; border-radius:4px;")
        lay.addWidget(avviso)
        interne = QTabWidget()
        interne.addTab(self._widget_posizioni(
            s.posizioni_detenute, obbligazioni=False,
            nota=tr("Pesi come li pubblica l'emittente per il patrimonio detenuto. «Il tuo "
                    "importo» è solo la proporzione dell'importo investito: NON è una tua "
                    "esposizione.")),
            tr("Titoli detenuti"))
        unita = tr("% del patrimonio detenuto")
        interne.addTab(self._widget_voci(N_("Paesi"), s.paesi_detenuti,
                                         tr("Paesi del patrimonio detenuto"), unita=unita),
                       tr("Paesi del patrimonio detenuto"))
        interne.addTab(self._widget_voci(N_("Settori"), s.settori_detenuti,
                                         tr("Settori del patrimonio detenuto"), unita=unita),
                       tr("Settori del patrimonio detenuto"))
        lay.addWidget(interne, 1)
        self.detenuto_tabs = interne
        self.schede.addTab(w, tr("Patrimonio detenuto"))

    # -------------------------------------------------- indice di riferimento (C)
    def _scheda_indice(self) -> None:
        from app.analytics.scheda_etf import VoceScheda
        r = self.scheda.indice_pubblicato
        w = QWidget()
        lay = QVBoxLayout(w)
        quando = _data(r.data) if r.data else tr("data non dichiarata")
        pezzi = [tr("<b>Composizione dell'indice di riferimento</b> ({indice}), pubblicata da "
                    "{emittente} nel documento «{documento}», dati al <b>{data}</b>.",
                    indice=escape(r.benchmark or self.scheda.benchmark or tr("indice del fondo")),
                    emittente=escape(self.scheda.emittente),
                    documento=escape(tr_testo(r.documento)), data=quando)]
        pezzi.append(tr("È un'<b>approssimazione</b> dell'esposizione economica: l'indice e il "
                        "fondo differiscono per data, ribilanciamenti, costi e risultato dello "
                        "swap. Non entra nelle aggregazioni del portafoglio."))
        if not r.completa:
            pezzi.append(tr("<b>Elenco parziale</b>: l'emittente pubblica solo le prime voci."))
        if r.note:
            pezzi += [escape(tr_testo(n)) for n in r.note[:3]]
        if e_indirizzo_web(r.fonte_url):
            pezzi.append(tr("Fonte: <a href='{url}'>{url}</a>", url=escape(r.fonte_url)))
        testa = QLabel(" ".join(pezzi))
        testa.setTextFormat(Qt.TextFormat.RichText)
        testa.setOpenExternalLinks(True)
        testa.setWordWrap(True)
        testa.setStyleSheet("background:#e0f2fe; color:#0f172a; padding:6px; border-radius:4px;")
        lay.addWidget(testa)
        interne = QTabWidget()
        imp = self.scheda.importo
        for titolo, voci, nome in ((N_("Paesi"), r.paesi, tr("Paesi dell'indice")),
                                   (N_("Settori"), r.settori, tr("Settori dell'indice"))):
            if not voci:
                continue
            righe = [VoceScheda(v.etichetta_fonte, v.percentuale, imp * v.percentuale / 100.0)
                     for v in voci]
            interne.addTab(self._widget_voci(
                titolo, righe, nome, unita=tr("% dell'indice"),
                nota=tr("Importo = proporzione dell'importo investito (approssimazione).")),
                nome)
        lay.addWidget(interne, 1)
        self.schede.addTab(w, tr("Indice di riferimento"))

    # ------------------------------------------------------- fonti e qualita'
    def _scheda_fonti(self) -> None:
        s = self.scheda
        from app.analytics.composizione import (
            CRITERI_QUALITA, DESCRIZIONI, ETICHETTE_DISPONIBILITA,
        )
        righe = [
            ("ISIN", s.isin), (tr("Nome"), s.nome), (tr("Emittente"), s.emittente),
            (tr("Classe (share class)"), s.classe_quota or tr("non indicata dall'emittente")),
            (tr("Ticker"), s.ticker or tr("non indicato")),
            (tr("Mercato di quotazione"),
             s.mercato or tr("non indicato dal catalogo dell'emittente")),
            (tr("Valuta"), s.valuta or "-"), (tr("Domicilio"), tr_testo(s.domicilio) or "-"),
            (tr("Benchmark"), s.benchmark or tr("non indicato")),
            (tr("Metodo di replica"),
             tr_testo(s.replica.etichetta) if s.replica else tr("Non determinata")),
            (tr("Fonte della replica"), (tr_testo(s.replica.fonte)
                                         + (f": «{s.replica.testo_fonte}»"
                                            if s.replica.testo_fonte else ""))
             if s.replica else "-"),
            (tr("Tipo di composizione"), (f"{DESCRIZIONI[s.tipo_composizione].lettera} - "
                                          f"{tr_testo(DESCRIZIONI[s.tipo_composizione].etichetta)}")
             if s.tipo_composizione is not None else tr("nessuna")),
            (tr("Disponibilità"), tr_testo(ETICHETTE_DISPONIBILITA.get(s.disponibilita, "-"))
             + (f" ({tr_testo(s.motivo_disponibilita)})" if s.motivo_disponibilita else "")),
            (tr("Qualità"), tr_testo(s.qualita.etichetta) if s.qualita else "-"),
            (tr("Data di riferimento dei dati"),
             _data(s.data_posizioni) or tr("non dichiarata dalla fonte")),
            (tr("Acquisizione (download)"), _data(s.data_download, True) or "-"),
            (tr("Ultima verifica online riuscita"), _data(s.ultimo_controllo, True) or tr("mai")),
            (tr("Ultimo tentativo"), (_data(s.ultimo_tentativo, True) or "-")
             + (" - " + tr("esito: {esito}", esito=_esito(s.esito_ultimo_controllo))
                if s.esito_ultimo_controllo else "")),
            (tr("Errore dell'ultimo tentativo"),
             tr_testo(s.errore_ultimo_controllo) or tr("nessuno")),
            (tr("Metodo di acquisizione"), tr_testo(s.metodo) or "-"),
            (tr("Fonte delle posizioni (URL)"), s.fonte_url or "-"),
            (tr("Fonte della descrizione (URL)"), s.fonte_profilo or "-"),
            (tr("Pagina del fondo"), s.pagina_web or tr("non nota")),
            (tr("Righe del file / somma dei pesi"),
             f"{s.n_posizioni} / {percentuale(s.somma_pesi, 4)}"),
            (tr("Quota con paese o settore da altri emittenti"),
             tr("{quota} del fondo", quota=percentuale(s.quota_ricostruita, 2))),
        ]
        rip = s.ripartizione
        if rip is not None:
            righe.append((tr("Ripartizione pubblicata"),
                          tr("{documento} ({riferimento}), dati al {data}",
                             documento=tr_testo(rip.documento),
                             riferimento=tr_testo(rip.riferimento),
                             data=_data(rip.data) or tr("n.d."))))
            righe.append((tr("Fonte della ripartizione (URL)"), rip.fonte_url or "-"))
        w = QWidget()
        lay = QVBoxLayout(w)
        t = QTableWidget(len(righe), 2)
        t.setHorizontalHeaderLabels([tr("Voce"), tr("Valore")])
        for i, (k, val) in enumerate(righe):
            t.setItem(i, 0, QTableWidgetItem(k))
            it = QTableWidgetItem(str(val))
            if str(val).startswith("http"):
                it.setForeground(Qt.GlobalColor.blue)
                it.setToolTip(tr("Doppio clic per aprire l'indirizzo (o copiarlo se è un "
                                 "servizio dati che il browser non mostra)"))
            t.setItem(i, 1, it)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.verticalHeader().setVisible(False)
        t.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        t.resizeColumnToContents(0)
        t.cellDoubleClicked.connect(self._apri_cella)
        lay.addWidget(t, 1)
        criteri = QLabel("<b>" + tr("Come si giudica la qualità") + "</b><br>" + "<br>".join(
            f"&bull; <b>{escape(tr_testo(a))}</b>: {escape(tr_testo(b))}"
            for a, b in CRITERI_QUALITA))
        criteri.setWordWrap(True)
        lay.addWidget(criteri)
        self.fonti_tabella = t
        self.schede.addTab(w, tr("Fonti e qualità"))

    def _apri_cella(self, riga: int, colonna: int) -> None:
        from app.analytics.scheda_etf import apribile_nel_browser
        it = self.fonti_tabella.item(riga, 1)
        testo = it.text() if it is not None else ""
        if not testo.startswith("http"):
            return
        if apribile_nel_browser(testo):
            QDesktopServices.openUrl(QUrl(testo))
        else:
            QGuiApplication.clipboard().setText(testo)
            self.stato.setText(tr("Indirizzo copiato negli appunti: è un servizio dati che "
                                  "risponde solo al programma e nel browser non mostra il fondo."))
            self.stato.setStyleSheet("padding:4px 8px; border-radius:4px; background:#f1f5f9; color:#0f172a;")
            self.stato.setVisible(True)
