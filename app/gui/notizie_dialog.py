"""Finestra "Notizie ETF" (dalla 1.7.0).

Le notizie dal mondo degli ETF pubblicate da fonti verificate (app/notizie/
fonti.py): stampa specializzata, riviste per professionisti del risparmio
gestito, ricerca sui flussi, autorità europea di vigilanza. Si apre subito con
l'archivio locale; se l'ultima lettura ha più di 2 ore rilegge le fonti in
sottofondo, senza bloccare il programma.

Titolo, data, autore e sommario sono quelli della fonte; un clic apre
l'articolo originale nel browser.

Dalla 1.8.0 le notizie che riguardano il portafoglio sono IN EVIDENZA (vedi
app/notizie/portafoglio.py): in giallo con la stella quelle che citano un ETF
posseduto (nome del fondo, ISIN o ticker), in azzurro quelle che citano solo
il suo emittente. "Solo il mio portafoglio" tiene soltanto queste.
"""
from __future__ import annotations

import html
import logging
import threading
from datetime import date, datetime, timedelta, timezone

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QMenu, QProgressBar,
    QPushButton, QSplitter, QTableView, QVBoxLayout,
)

from app.gui.models import Column, ObjectTableModel, SortFilterProxy
from app.gui.testo_sicuro import PaginaSicura
from app.i18n import N_, tr, tr_testo, trc, trn
from app.notizie.fonti import FONTI, LINGUE as _LINGUE, PER_CHIAVE, TIPI
from app.notizie.lettore import dominio_ammesso
from app.notizie.portafoglio import (
    LIVELLO_ETF, ChiaviPortafoglio, chiavi_portafoglio, richiami,
)
from app.utils.formato import data, data_ora

log = logging.getLogger(__name__)

_PERIODI = ((N_("Ultimi 7 giorni"), 7), (N_("Ultimi 30 giorni"), 30),
            (N_("Ultimi 90 giorni"), 90), (N_("Tutto l'archivio"), None))
_CHIAVE_VISITA = "notizie/ultima_visita"


def _locale(d: datetime | None) -> datetime | None:
    return d.astimezone() if d else None


def _data_it(d: datetime | None) -> str:
    return data_ora(_locale(d)) if d else tr("n.d.")


def _lingua(codice: str) -> str:
    """Nome della lingua di una fonte, nella lingua dell'interfaccia."""
    return tr(_LINGUE[codice]) if codice in _LINGUE else codice


class _Modello(ObjectTableModel):
    """Notizie nuove (uscite dopo l'ultima apertura della finestra) in grassetto."""

    def __init__(self, columns, finestra):
        super().__init__(columns)
        self._finestra = finestra

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.FontRole and index.isValid():
            n = self.object_at(index.row())
            if n is not None and self._finestra.e_nuova(n):
                f = QFont()
                f.setBold(True)
                return f
            return None
        return super().data(index, role)


class _Segnali(QObject):
    avanzamento = Signal(int, int, str)
    fatto = Signal(object)
    errore = Signal(str)


def chiavi_del_servizio(service) -> ChiaviPortafoglio:
    """Emittenti ed ETF del portafoglio da cercare nelle notizie (dalla 1.8.0)."""
    if service is None:
        return ChiaviPortafoglio()
    try:
        meta = service.metadati()
    except Exception:                                 # noqa: BLE001
        meta = {}
    return chiavi_portafoglio(getattr(service.portfolio, "positions", []), meta)


#: una sola lettura delle fonti alla volta (finestra Notizie o lettura in
#: sottofondo dopo "Aggiorna dati"): niente richieste doppie ai siti
_LETTURA = threading.Lock()


def ultima_visita() -> datetime | None:
    """Momento in cui la finestra Notizie è stata chiusa l'ultima volta."""
    from app.gui.impostazioni import qsettings
    try:
        v = qsettings().value(_CHIAVE_VISITA)
        d = datetime.fromisoformat(str(v)) if v else None
    except (TypeError, ValueError):
        return None
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def conta_notizie_in_evidenza(service) -> tuple[int, int]:
    """(su ETF del portafoglio, sui loro emittenti) fra le notizie in archivio
    uscite dopo l'ultima apertura della finestra Notizie (dalla 1.8.0).
    Solo il file locale: nessuna richiesta in rete."""
    chiavi = chiavi_del_servizio(service)
    if not chiavi:
        return 0, 0
    from app.notizie.archivio import ArchivioNotizie
    from app.notizie.portafoglio import da_segnalare
    return da_segnalare(ArchivioNotizie().notizie(), chiavi, ultima_visita())


class LetturaInSottofondo(QObject):
    """Rilegge le fonti delle notizie senza finestra (dopo "Aggiorna dati").

    Stesse regole della finestra: solo le fonti non lette nelle ultime 2 ore,
    robots.txt e pause dei siti rispettati. Thread "demone": chiudere il
    programma non aspetta la fine della lettura.
    """

    finita = Signal(object)          # EsitoNotizie, oppure None se non c'era niente da fare

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread: threading.Thread | None = None

    def in_corso(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def avvia(self, annullato=None) -> bool:
        if self.in_corso():
            return False

        def lavora():
            esito = None
            if _LETTURA.acquire(blocking=False):
                try:
                    from app.notizie.archivio import ArchivioNotizie
                    archivio = ArchivioNotizie()
                    if archivio.da_aggiornare():
                        esito = archivio.aggiorna(manuale=False, annullato=annullato)
                except Exception as exc:              # noqa: BLE001
                    log.info("Notizie non lette in sottofondo: %s", exc)
                finally:
                    _LETTURA.release()
            try:
                self.finita.emit(esito)
            except RuntimeError:                      # programma già chiuso
                pass

        self._thread = threading.Thread(target=lavora, name="notizie-sottofondo", daemon=True)
        self._thread.start()
        return True


class NotizieDialog(QDialog):
    #: dalla 1.8.0: la finestra è stata chiusa (le notizie viste non sono più nuove)
    chiusa = Signal()
    #: dalla 1.8.0: lettura delle fonti finita (l'archivio è cambiato)
    letta = Signal()

    def __init__(self, service=None, parent=None, offline=None):
        super().__init__(parent)
        self.service = service
        #: funzione che dice se il programma e' in modalita' offline
        self._offline = offline or (lambda: False)
        self._lavoro = False
        self._thread: threading.Thread | None = None
        self._chiusa = False
        self.notizie = []
        self._esito = None
        self._chiavi = ChiaviPortafoglio()
        #: uid -> Richiamo delle notizie che riguardano il portafoglio
        self._richiami: dict = {}
        self._visita_precedente = None
        self._leggi_visita()

        self.setWindowTitle(tr("Notizie dal mondo degli ETF"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 1260, 800)
        v = QVBoxLayout(self)
        self.testa = QLabel(tr(
            "<b>Notizie ETF</b> da fonti verificate: stampa specializzata sugli ETF, riviste per i "
            "professionisti del risparmio gestito, ricerca sui flussi, autorità europea di "
            "vigilanza (pulsante «Fonti...»). Titoli e sommari sono quelli pubblicati dalle fonti: "
            "il programma non li modifica e non li riassume. Doppio clic o Invio per aprire "
            "l'articolo originale. In <b>grassetto</b> le notizie uscite dopo l'ultima apertura "
            "di questa finestra; <span style='background:#fef3c7;color:#0f172a'>&nbsp;★ in "
            "giallo&nbsp;</span> quelle che citano un ETF del tuo portafoglio, "
            "<span style='background:#e0f2fe;color:#0f172a'>&nbsp;in azzurro&nbsp;</span> "
            "quelle che citano il suo emittente."))
        self.testa.setWordWrap(True)
        self.testa.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.testa)

        barra = QHBoxLayout()
        self.cerca = QLineEdit()
        self.cerca.setPlaceholderText(tr("Cerca nel titolo, nel sommario, nella fonte o "
                                         "nell'emittente..."))
        self.cerca.setClearButtonEnabled(True)
        self.cerca.setAccessibleName(tr("Cerca nelle notizie"))
        barra.addWidget(self.cerca, 1)
        self.f_tipo = QComboBox()
        self.f_tipo.addItem(tr("Tipo di fonte: tutti"), None)
        for t in TIPI:
            self.f_tipo.addItem(tr_testo(t), t)
        self.f_fonte = QComboBox()
        self.f_fonte.addItem(tr("Fonte: tutte"), None)
        for f in FONTI:
            self.f_fonte.addItem(tr(f.nome), f.chiave)
        self.f_lingua = QComboBox()
        self.f_lingua.addItem(tr("Lingua: tutte"), None)
        for k, nome in _LINGUE.items():
            self.f_lingua.addItem(tr(nome), k)
        self.f_periodo = QComboBox()
        for nome, giorni in _PERIODI:
            self.f_periodo.addItem(tr(nome), giorni)
        self.f_miei = QCheckBox(tr("Solo il mio portafoglio"))
        self.f_miei.setToolTip(tr("Solo le notizie che citano un ETF del portafoglio (nome del "
                                  "fondo, ISIN o ticker) o il suo emittente (iShares, Amundi, "
                                  "Vanguard, Xtrackers...)"))
        for w, nome in ((self.f_tipo, tr("Filtro tipo di fonte")),
                        (self.f_fonte, tr("Filtro fonte")),
                        (self.f_lingua, tr("Filtro lingua")),
                        (self.f_periodo, tr("Filtro periodo"))):
            w.setAccessibleName(nome)
            barra.addWidget(w)
        barra.addWidget(self.f_miei)
        v.addLayout(barra)

        self.modello = _Modello([
            Column(tr("Data"), lambda n: n.data, fmt=_data_it,
                   sort_getter=lambda n: n.data.timestamp() if n.data else 0.0),
            # Dalla 1.8.0: perché la notizia riguarda il portafoglio (clic
            # sull'intestazione = prima quelle sugli ETF, poi sugli emittenti)
            Column(tr("Portafoglio"), lambda n: self._breve(n),
                   sort_getter=lambda n: (self._livello(n),
                                          n.data.timestamp() if n.data else 0.0),
                   tooltip=lambda n: self._spiegazione(n)),
            Column(tr("Fonte"), lambda n: (tr(PER_CHIAVE[n.fonte].nome)
                                           if n.fonte in PER_CHIAVE else n.fonte),
                   tooltip=lambda n: (f"{tr_testo(PER_CHIAVE[n.fonte].tipo)}. "
                                      f"{tr_testo(PER_CHIAVE[n.fonte].descrizione)}"
                                      if n.fonte in PER_CHIAVE else "")),
            Column(tr("Lingua"), lambda n: (PER_CHIAVE[n.fonte].lingua.upper()
                                            if n.fonte in PER_CHIAVE else ""),
                   align=Qt.AlignmentFlag.AlignCenter),
            Column(trc("notizia", "Titolo"), lambda n: n.titolo, tooltip=lambda n: n.sommario or n.titolo),
            Column(tr("Emittenti citati"), lambda n: ", ".join(n.emittenti)),
        ], self)
        self.modello.set_row_color(self._colore_riga)
        self.proxy = SortFilterProxy(self)
        self.proxy.setSourceModel(self.modello)
        self.vista = QTableView()
        self.vista.setModel(self.proxy)
        self.vista.setSortingEnabled(True)
        self.vista.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        self.vista.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.vista.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.vista.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.vista.verticalHeader().setVisible(False)
        self.vista.setAlternatingRowColors(True)
        self.vista.setWordWrap(False)
        self.vista.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.vista.customContextMenuRequested.connect(self._menu)
        # "activated" = doppio clic o Invio (collegare anche doubleClicked
        # aprirebbe l'articolo due volte)
        self.vista.activated.connect(lambda _i: self.apri_selezionata())
        self.vista.selectionModel().currentRowChanged.connect(lambda *_: self._mostra_dettaglio())
        self.vista.setAccessibleName(tr("Elenco delle notizie"))

        self.dettaglio = PaginaSicura()
        self.dettaglio.setOpenLinks(False)
        self.dettaglio.anchorClicked.connect(self._apri_url)
        self.dettaglio.setAccessibleName(tr("Dettaglio della notizia"))
        divisore = QSplitter(Qt.Orientation.Vertical)
        divisore.addWidget(self.vista)
        divisore.addWidget(self.dettaglio)
        divisore.setStretchFactor(0, 3)
        divisore.setStretchFactor(1, 1)
        divisore.setChildrenCollapsible(False)
        v.addWidget(divisore, 1)

        self.conteggio = QLabel("")
        self.conteggio.setWordWrap(True)
        self.conteggio.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.conteggio)

        basso = QHBoxLayout()
        self.btn_aggiorna = QPushButton(tr("Aggiorna notizie"))
        self.btn_aggiorna.setToolTip(tr("Rilegge le fonti (F5). Una fonte letta da meno di 5 "
                                        "minuti non viene richiesta di nuovo."))
        self.btn_aggiorna.clicked.connect(lambda: self.aggiorna(manuale=True))
        basso.addWidget(self.btn_aggiorna)
        self.progresso = QProgressBar()
        self.progresso.setVisible(False)
        self.progresso.setTextVisible(True)
        basso.addWidget(self.progresso, 1)
        basso.addStretch(0)
        self.btn_apri = QPushButton(tr("Apri l'articolo"))
        self.btn_apri.clicked.connect(self.apri_selezionata)
        basso.addWidget(self.btn_apri)
        self.btn_copia = QPushButton(tr("Copia titolo e link"))
        self.btn_copia.clicked.connect(self.copia_selezionata)
        basso.addWidget(self.btn_copia)
        self.btn_fonti = QPushButton(tr("Fonti..."))
        self.btn_fonti.setToolTip(tr("Le fonti usate, perché sono state scelte e com'è andata "
                                     "l'ultima lettura di ciascuna"))
        self.btn_fonti.clicked.connect(self.mostra_fonti)
        basso.addWidget(self.btn_fonti)
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(self.close)
        basso.addWidget(chiudi)
        v.addLayout(basso)

        self._sc_aggiorna = QShortcut(QKeySequence("F5"), self)
        self._sc_aggiorna.activated.connect(lambda: self.aggiorna(manuale=True))
        self._sc_cerca = QShortcut(QKeySequence("Ctrl+F"), self)
        self._sc_cerca.activated.connect(self.cerca.setFocus)

        self._segnali = _Segnali(self)
        self._segnali.avanzamento.connect(self._avanza)
        self._segnali.fatto.connect(self._fatto)
        self._segnali.errore.connect(self._errore)

        self._carica_preferenze()
        self.cerca.textChanged.connect(lambda _t: self._applica_filtri())
        for c in (self.f_tipo, self.f_fonte, self.f_lingua, self.f_periodo):
            c.currentIndexChanged.connect(lambda _i: self._applica_filtri())
        self.f_miei.toggled.connect(lambda _b: self._applica_filtri())
        self.ricarica()

    # ---------------------------------------------------------- preferenze
    def _carica_preferenze(self) -> None:
        from app.gui.impostazioni import qsettings
        qs = qsettings()
        for combo, chiave, predefinito in ((self.f_periodo, "notizie/periodo", 30),
                                           (self.f_lingua, "notizie/lingua", None)):
            val = qs.value(chiave, predefinito)
            if val in ("", "None"):
                val = None
            try:
                val = int(val) if combo is self.f_periodo and val is not None else val
            except (TypeError, ValueError):
                val = predefinito
            i = combo.findData(val)
            combo.setCurrentIndex(i if i >= 0 else 0)
        self.f_miei.setChecked(qs.value("notizie/solo_miei", False, type=bool))

    def _leggi_visita(self) -> None:
        """Momento in cui la finestra è stata chiusa l'ultima volta."""
        self._visita_precedente = ultima_visita()

    def _salva_preferenze(self) -> None:
        from app.gui.impostazioni import qsettings
        qs = qsettings()
        per = self.f_periodo.currentData()
        qs.setValue("notizie/periodo", "" if per is None else int(per))
        qs.setValue("notizie/lingua", self.f_lingua.currentData() or "")
        qs.setValue("notizie/solo_miei", self.f_miei.isChecked())

    # ---------------------------------------------------------------- dati
    def e_nuova(self, n) -> bool:
        return bool(self._visita_precedente and n.data and n.data > self._visita_precedente)

    def richiamo(self, n):
        """Perché la notizia riguarda il portafoglio (None se non lo riguarda)."""
        return self._richiami.get(n.uid)

    def _livello(self, n) -> int:
        r = self._richiami.get(n.uid)
        return r.livello if r is not None else 0

    def _breve(self, n) -> str:
        r = self._richiami.get(n.uid)
        return r.breve_tradotto() if r is not None else ""

    def _spiegazione(self, n) -> str:
        r = self._richiami.get(n.uid)
        return (tr("In evidenza: {spiegazione}", spiegazione=r.spiegazione_tradotta())
                if r is not None else "")

    def _colore_riga(self, n):
        r = self._richiami.get(n.uid)
        if r is None:
            return None
        from app.gui import tema
        return QColor(tema.STATO_NOTA if r.livello == LIVELLO_ETF else tema.STATO_INFO)

    def ricarica(self, esito=None) -> None:
        """Mostra l'archivio locale (o l'esito appena arrivato)."""
        if esito is None:
            try:
                from app.notizie.archivio import ArchivioNotizie
                esito = ArchivioNotizie().esito()
            except Exception as exc:                  # noqa: BLE001
                log.warning("Archivio delle notizie non letto: %s", exc)
                esito = None
        self._esito = esito
        self.notizie = list(esito.notizie) if esito is not None else []
        self._chiavi = chiavi_del_servizio(self.service)
        self._richiami = richiami(self.notizie, self._chiavi)
        n_etf = len(self._chiavi.etf)
        self.f_miei.setText(tr("Solo il mio portafoglio ({n} ETF)", n=n_etf) if n_etf
                            else tr("Solo il mio portafoglio"))
        self.f_miei.setEnabled(bool(self._chiavi) or self.f_miei.isChecked())
        sel = self.selezionata()
        self.modello.set_rows(self.notizie)
        self._applica_filtri()
        self.vista.resizeColumnsToContents()
        for col, massimo in ((1, 260), (2, 220), (4, 720), (5, 220)):
            if self.vista.columnWidth(col) > massimo:
                self.vista.setColumnWidth(col, massimo)
        if sel is not None:
            self._seleziona_uid(sel.uid)
        if self.selezionata() is None and self.proxy.rowCount():
            self.vista.selectRow(0)
        self._mostra_dettaglio()

    def _applica_filtri(self) -> None:
        tipo = self.f_tipo.currentData()
        fonte = self.f_fonte.currentData()
        lingua = self.f_lingua.currentData()
        giorni = self.f_periodo.currentData()
        testo = self.cerca.text().strip().lower()
        soglia = (datetime.now(timezone.utc) - timedelta(days=giorni)) if giorni else None
        solo_portafoglio = self.f_miei.isChecked()

        def passa(n) -> bool:
            f = PER_CHIAVE.get(n.fonte)
            if f is None:
                return False
            if tipo and f.tipo != tipo:
                return False
            if fonte and n.fonte != fonte:
                return False
            if lingua and f.lingua != lingua:
                return False
            if soglia is not None and (n.data is None or n.data < soglia):
                return False
            if solo_portafoglio and n.uid not in self._richiami:
                return False
            if testo:
                pagliaio = " ".join([n.titolo, n.sommario, f.nome, " ".join(n.emittenti),
                                     " ".join(n.categorie), n.autore,
                                     self._breve(n)]).lower()
                if testo not in pagliaio:
                    return False
            return True

        self.proxy.set_filtro("notizie", passa)
        self._conta()

    def _conta(self) -> None:
        e = self._esito
        parti = [trn(self.proxy.rowCount(), "<b>{n}</b> notizia mostrata su {totale} in archivio",
                     "<b>{n}</b> notizie mostrate su {totale} in archivio",
                     totale=len(self.notizie))]
        if self._richiami:
            su_etf = sum(1 for r in self._richiami.values() if r.livello == LIVELLO_ETF)
            parti.append(tr("<span style='background:#fef3c7;color:#0f172a'>&nbsp;★ {etf} su "
                            "ETF del tuo portafoglio&nbsp;</span>, {emittenti} sui loro "
                            "emittenti (in tutto l'archivio)",
                            etf=su_etf, emittenti=len(self._richiami) - su_etf))
        if e is not None:
            ultimo = e.ultimo_aggiornamento
            parti.append(tr("ultima lettura delle fonti: {data}", data=_data_it(ultimo)) if ultimo
                         else tr("fonti mai lette"))
            errori = e.fonti_in_errore
            if errori:
                nomi = ", ".join(tr(PER_CHIAVE[s.chiave].nome) for s in errori)
                parti.append("<span style='color:#9a3412'>" + trn(
                    len(errori),
                    "{n} fonte non letta nell'ultimo tentativo ({nomi}): restano le notizie già "
                    "lette, dettagli in «Fonti...»",
                    "{n} fonti non lette nell'ultimo tentativo ({nomi}): restano le notizie già "
                    "lette, dettagli in «Fonti...»",
                    nomi=html.escape(nomi)) + "</span>")
            if getattr(e, "offline", False):
                parti.append(tr("modalità offline: notizie dall'archivio, nessuna richiesta in "
                                "rete"))
        if not self.notizie:
            parti.append(tr("premi «Aggiorna notizie» per leggere le fonti"))
        self.conteggio.setText("; ".join(parti) + ".")

    def selezionata(self):
        i = self.vista.currentIndex()
        if not i.isValid():
            return None
        return self.modello.object_at(self.proxy.mapToSource(i).row())

    def _seleziona_uid(self, uid: str) -> None:
        for r in range(self.proxy.rowCount()):
            n = self.modello.object_at(self.proxy.mapToSource(self.proxy.index(r, 0)).row())
            if n is not None and n.uid == uid:
                self.vista.selectRow(r)
                return

    def _mostra_dettaglio(self) -> None:
        n = self.selezionata()
        if n is None:
            self.dettaglio.setHtml("<p style='color:#334155'>"
                                   + (tr("Seleziona una notizia per leggerne il sommario.")
                                      if self.notizie else tr("Nessuna notizia in archivio."))
                                   + "</p>")
            self.btn_apri.setEnabled(False)
            self.btn_copia.setEnabled(False)
            return
        self.btn_apri.setEnabled(True)
        self.btn_copia.setEnabled(True)
        f = PER_CHIAVE.get(n.fonte)
        e = html.escape
        riga = [e(tr(f.nome)) if f else e(n.fonte)]
        if f:
            riga.append(e(tr_testo(f.tipo)))
            riga.append(_lingua(f.lingua))
        riga.append(_data_it(n.data))
        if n.autore:
            riga.append(e(n.autore))
        corpo = []
        r = self._richiami.get(n.uid)
        if r is not None:
            sfondo = "#fef3c7" if r.livello == LIVELLO_ETF else "#e0f2fe"
            stella = "★ " if r.livello == LIVELLO_ETF else ""
            corpo.append(f"<p style='background:{sfondo};color:#0f172a;padding:4px;"
                         f"margin:0 0 6px 0'>"
                         + tr("<b>{stella}Riguarda il tuo portafoglio</b>: {spiegazione}.",
                              stella=stella, spiegazione=e(r.spiegazione_tradotta()))
                         + "</p>")
        corpo += [f"<h3 style='margin:0 0 4px 0'>{e(n.titolo)}</h3>",
                  f"<p style='color:#334155;margin:0 0 8px 0'>{' &middot; '.join(riga)}</p>"]
        if n.sommario:
            corpo.append(f"<p>{e(n.sommario)}</p>")
        extra = []
        if n.categorie:
            extra.append(tr("Categorie della fonte: {categorie}",
                            categorie=e(", ".join(n.categorie))))
        if n.emittenti:
            tuoi = [x for x in n.emittenti if x in self._chiavi.emittenti]
            testo = tr("Emittenti citati: {emittenti}", emittenti=e(", ".join(n.emittenti)))
            if tuoi:
                testo += " <b>" + tr("(nel tuo portafoglio: {emittenti})",
                                     emittenti=e(", ".join(tuoi))) + "</b>"
            extra.append(testo)
        if extra:
            corpo.append("<p style='color:#334155'>" + "<br>".join(extra) + "</p>")
        nota = f" &mdash; <i>{e(tr_testo(f.nota))}</i>" if f and f.nota else ""
        apri = tr("Apri l'articolo originale")
        corpo.append(f"<p><a href='{e(n.link, quote=True)}'>{apri}</a>{nota}"
                     f"<br><span style='color:#334155'>{e(n.link)}</span></p>")
        self.dettaglio.setHtml("".join(corpo))

    # ------------------------------------------------------------- comandi
    def _apri_url(self, url) -> None:
        testo = url.toString() if isinstance(url, QUrl) else str(url)
        domini = tuple(d for f in FONTI for d in f.domini)
        if dominio_ammesso(testo, domini):
            QDesktopServices.openUrl(QUrl(testo))
        else:
            log.warning("Collegamento non aperto (dominio non tra le fonti): %s", testo)

    def apri_selezionata(self) -> None:
        n = self.selezionata()
        if n is not None:
            self._apri_url(n.link)

    def copia_selezionata(self) -> None:
        n = self.selezionata()
        if n is None:
            return
        f = PER_CHIAVE.get(n.fonte)
        QGuiApplication.clipboard().setText(
            f"{n.titolo} ({tr(f.nome) if f else n.fonte}, {_data_it(n.data)})\n{n.link}")

    def _menu(self, pos) -> None:
        if self.selezionata() is None:
            return
        m = QMenu(self)
        m.addAction(tr("Apri l'articolo nel browser"), self.apri_selezionata)
        m.addAction(tr("Copia titolo e collegamento"), self.copia_selezionata)
        n = self.selezionata()
        m.addSeparator()
        m.addAction(tr("Mostra solo «{fonte}»", fonte=tr(PER_CHIAVE[n.fonte].nome)),
                    lambda: self.f_fonte.setCurrentIndex(self.f_fonte.findData(n.fonte)))
        m.exec(self.vista.viewport().mapToGlobal(pos))

    def mostra_fonti(self) -> None:
        d = QDialog(self)
        d.setWindowTitle(tr("Fonti delle notizie"))
        d.resize(980, 640)
        lay = QVBoxLayout(d)
        b = PaginaSicura()
        b.setOpenLinks(False)
        b.anchorClicked.connect(self._apri_url)
        e = html.escape
        stati = self._esito.stati if self._esito is not None else {}
        righe = []
        for f in FONTI:
            s = stati.get(f.chiave)
            if s is None or s.ultimo_tentativo is None:
                stato = tr("mai letta")
            elif s.errore:
                stato = ("<span style='color:#b91c1c'>"
                         + tr("non letta il {data}: {errore}", data=_data_it(s.ultimo_tentativo),
                              errore=e(tr_testo(s.errore)))
                         + "</span><br>"
                         + tr("ultima lettura riuscita: {data}",
                              data=_data_it(s.ultima_lettura_ok)))
            else:
                stato = trn(s.lette, "letta il {data}: {n} notizia pertinente nel feed",
                            "letta il {data}: {n} notizie pertinenti nel feed",
                            data=_data_it(s.ultima_lettura_ok))
            nota = f"<br><i>{e(tr_testo(f.nota))}</i>" if f.nota else ""
            righe.append(
                f"<tr><td><a href='{e(f.sito, quote=True)}'><b>{e(tr(f.nome))}</b></a><br>"
                f"<span style='color:#334155'>{e(tr_testo(f.tipo))} &middot; "
                f"{_lingua(f.lingua)}</span></td>"
                f"<td>{e(tr_testo(f.descrizione))}{nota}</td><td>{stato}</td></tr>")
        b.setHtml(
            "<p>" + tr(
                "<b>Come sono state scelte.</b> Testate e istituzioni riconosciute nel settore, "
                "con redazione e autori dichiarati, che pubblicano un feed RSS/Atom ufficiale. Il "
                "programma legge solo il feed (titolo, data, autore, sommario), rispetta il "
                "robots.txt e le pause chieste da ogni sito, non aggira protezioni o abbonamenti, "
                "e per le testate generaliste tiene solo le notizie che parlano di ETF. Le "
                "richieste non contengono nessun dato del tuo portafoglio.") + "</p>"
            "<table cellspacing='0' cellpadding='6' border='1' style='border-collapse:collapse'>"
            "<tr><th align='left'>" + tr("Fonte") + "</th><th align='left'>"
            + tr("Che cosa pubblica") + "</th>"
            "<th align='left'>" + tr("Ultima lettura") + "</th></tr>" + "".join(righe)
            + "</table>"
            "<p style='color:#334155'>"
            + tr("Escluse dopo la verifica del {data}: ETF Stream e Morningstar (bloccano i "
                 "programmi automatici), ETF.com (feed pubblico fermo da aprile 2026).",
                 data=data(date(2026, 12, 6)))
            # dalla 1.10.0: fonti in francese, tedesco e spagnolo
            + " " + tr("Fra le testate in francese, tedesco e spagnolo: Funds Magazine (blocca i "
                       "programmi automatici), FONDS professionell, DAS INVESTMENT, justETF ed "
                       "extraETF (nessun feed pubblico leggibile).")
            + "</p>")
        lay.addWidget(b)
        chiudi = QPushButton(tr("Chiudi"))
        chiudi.clicked.connect(d.close)
        riga = QHBoxLayout()
        riga.addStretch(1)
        riga.addWidget(chiudi)
        lay.addLayout(riga)
        d.exec()

    # ------------------------------------------------------- aggiornamento
    def aggiorna_se_serve(self) -> None:
        """All'apertura: rilegge le fonti se l'ultima lettura ha più di 2 ore."""
        if self._lavoro or self._offline():
            if self._offline() and self._esito is not None:
                self._esito.offline = True
                self._conta()
            return
        try:
            from app.notizie.archivio import ArchivioNotizie
            serve = ArchivioNotizie().da_aggiornare()
        except Exception:                             # noqa: BLE001
            serve = True
        if serve:
            self.aggiorna(manuale=False)

    def aggiorna(self, manuale: bool = True) -> None:
        if self._lavoro or (self._thread is not None and self._thread.is_alive()):
            return
        offline = self._offline()
        if offline:
            self.ricarica()
            if self._esito is not None:
                self._esito.offline = True
            self._conta()
            return
        self._lavoro = True
        self.btn_aggiorna.setEnabled(False)
        self.progresso.setVisible(True)
        self.progresso.setRange(0, 0)
        self.progresso.setFormat(tr("Lettura delle fonti..."))
        # Thread "demone": se si chiude il programma durante la lettura (le
        # pause chieste dai siti arrivano a 20 secondi) l'uscita non aspetta.
        # L'archivio si scrive in modo atomico: un'interruzione non lo rovina.
        self._thread = threading.Thread(target=self._lavora, args=(manuale,), name="notizie",
                                        daemon=True)
        self._thread.start()

    def _lavora(self, manuale: bool) -> None:
        # Si emette sempre (anche a finestra nascosta): e' cosi' che la finestra
        # sa che la lettura e' finita. Chiudere la finestra ferma la lettura
        # prima della fonte successiva ("annullato").
        def emetti(segnale, *valori):
            try:
                segnale.emit(*valori)
            except RuntimeError:                      # finestra gia' distrutta
                pass
        try:
            from app.notizie.archivio import ArchivioNotizie
            # se è in corso la lettura in sottofondo si aspetta che finisca: poi
            # le fonti risultano lette da poco e non si richiedono di nuovo
            with _LETTURA:
                esito = ArchivioNotizie().aggiorna(
                    manuale=manuale,
                    progress=lambda i, n, nome: emetti(self._segnali.avanzamento, i, n, nome),
                    annullato=lambda: self._chiusa)
        except Exception as exc:                      # noqa: BLE001
            log.warning("Notizie non aggiornate: %s", exc, exc_info=True)
            emetti(self._segnali.errore, str(exc))
            return
        emetti(self._segnali.fatto, esito)

    def _avanza(self, i: int, n: int, nome: str) -> None:
        # nomi delle fonti: solo traduzione esatta (tr), mai i modelli di tr_testo, che
        # trasformerebbero «ETF Express» come se fosse «ETF {tipo}» (revisione de, 1.9.0)
        self.progresso.setRange(0, max(1, n))
        self.progresso.setValue(i - 1)
        self.progresso.setFormat(tr("{nome} ({i} di {n})", nome=tr(nome), i=i, n=n))

    def _fine(self) -> None:
        self._lavoro = False
        self.btn_aggiorna.setEnabled(True)
        self.progresso.setVisible(False)

    def _fatto(self, esito) -> None:
        self._fine()
        self.ricarica(esito)
        self.letta.emit()
        # (prima il numero delle notizie nuove finiva nella barra di avanzamento,
        # appena nascosta: non si vedeva mai)
        if esito.lette_ora:
            msg = (tr("nessuna notizia nuova") if esito.nuove == 0 else
                   trn(esito.nuove, "{n} notizia nuova", "{n} notizie nuove"))
            self.conteggio.setText(self.conteggio.text().rstrip(".") + f"; <b>{msg}</b>.")
        elif esito.recenti:
            self.conteggio.setText(self.conteggio.text().rstrip(".")
                                   + "; " + tr("le fonti erano state lette da pochi minuti."))

    def _errore(self, testo: str) -> None:
        self._fine()
        self.conteggio.setText(tr("Notizie non aggiornate: {errore}",
                                  errore=html.escape(tr_testo(testo))))

    # -------------------------------------------------------------- finestra
    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self._chiusa = False

    def closeEvent(self, event):  # noqa: N802
        self._chiusa = True
        self._salva_preferenze()
        from app.gui.impostazioni import qsettings
        # le notizie viste ora non sono piu' "nuove" alla prossima apertura
        qsettings().setValue(_CHIAVE_VISITA, datetime.now(timezone.utc).isoformat())
        super().closeEvent(event)
        self.chiusa.emit()

    def apri(self) -> None:
        """Mostra la finestra (o la riporta in primo piano) e rilegge se serve."""
        gia_visibile = self.isVisible()
        if not gia_visibile:
            self._leggi_visita()
            self.ricarica()
        self.show()
        self.raise_()
        self.activateWindow()
        if not gia_visibile:
            self.aggiorna_se_serve()
