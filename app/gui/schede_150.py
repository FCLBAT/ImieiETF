"""Schede della finestra principale aggiunte nella 1.5.0.

  * Paesi -> "Aree e mercati" e "Mappa" (accanto alla tabella per paese);
  * "Costi e fattori": TER di ogni ETF, costo annuo, dimensione e stile delle
    aziende, P/E e P/B;
  * "Obiettivi": allocazione obiettivo, scostamenti, ribilanciamento e
    ripartizione di un versamento (solo descrittivo);
  * "Variazioni": cosa è cambiato fra due aggiornamenti.

Sono in un modulo a parte (mixin di MainWindow) per tenere leggibile
main_window.py. Ogni riempimento è protetto: un errore in una scheda nuova
non deve mai impedire di vedere l'analisi.
"""
from __future__ import annotations

import logging
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSplitter, QTableView,
    QTabWidget, QVBoxLayout, QWidget,
)

from app.gui.charts import HBarChart
from app.gui.models import Column, ObjectTableModel
from app.gui.testo_sicuro import PaginaSicura
from app.i18n import tr, tr_testo, trc, trn
from app.utils import formato
from app.utils.formato import importo, numero, percentuale

log = logging.getLogger(__name__)

_ROSSO = QColor("#fee2e2")
_VERDE = QColor("#dcfce7")


def _protetto(nome):
    """Decoratore: un errore nel riempimento di una scheda nuova si registra e basta."""
    def deco(fn):
        def wrapper(self, *a, **kw):
            try:
                return fn(self, *a, **kw)
            except Exception:                         # noqa: BLE001
                log.exception("Scheda %s non riempita", nome)
                return None
        wrapper.__name__ = fn.__name__
        return wrapper
    return deco


class Schede150:
    """Mixin di MainWindow: costruzione e riempimento delle schede nuove."""

    # ====================================================== Paesi: aree e mappa
    def _build_aree_e_mappa(self, contenitore_paesi: QWidget, pagina_paesi: QWidget) -> None:
        """La scheda Paesi ha tre sotto-schede: per paese (com'era), aree, mappa."""
        self.paesi_tabs = QTabWidget()
        self.paesi_tabs.addTab(pagina_paesi, tr("Per paese"))

        cur = lambda: self.service.portfolio.currency  # noqa: E731
        # --- aree e mercati
        aree = QWidget()
        va = QVBoxLayout(aree)
        self.aree_head = QLabel("")
        self.aree_head.setWordWrap(True)
        va.addWidget(self.aree_head)
        sopra = QSplitter(Qt.Orientation.Horizontal)
        self.aree_chart = HBarChart()
        self.mercati_chart = HBarChart()
        sopra.addWidget(self.aree_chart)
        sopra.addWidget(self.mercati_chart)
        self.aree_model = ObjectTableModel([
            Column(tr("Raggruppamento"), lambda r: r[0]),
            # la voce (area, mercato, "Non classificato"...) arriva in italiano
            Column(tr("Voce"), lambda r: tr_testo(r[1])),
            Column(tr("Azioni (EUR)"), lambda r: r[2], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: importo(v, cur())),
            Column(tr("% parte azionaria"), lambda r: r[3], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 2)),
            Column(tr("Obbligazioni (EUR)"), lambda r: r[4], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else importo(v, cur())),
            Column(tr("% parte obbligazionaria"), lambda r: r[5], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else percentuale(v, 2)),
            Column(tr("Paesi principali"), lambda r: r[6]),
        ])
        self.aree_view = QTableView()
        self.aree_view.setModel(self.aree_model)
        self._setup_table(self.aree_view, stretch_col=6)
        sp = QSplitter(Qt.Orientation.Vertical)
        sp.addWidget(sopra)
        sp.addWidget(self.aree_view)
        sp.setStretchFactor(0, 3)
        sp.setStretchFactor(1, 2)
        va.addWidget(sp, 1)
        self.aree_nota = QLabel("")
        self.aree_nota.setWordWrap(True)
        va.addWidget(self.aree_nota)
        self.paesi_tabs.addTab(aree, tr("Aree e mercati"))

        # --- mappa
        from app.gui.mappa import MappaMondo
        mappa = QWidget()
        vm = QVBoxLayout(mappa)
        riga = QHBoxLayout()
        riga.addWidget(QLabel(tr("Mostra:")))
        self.mappa_parte = QComboBox()
        self.mappa_parte.addItems([tr("Parte azionaria (paese delle aziende)"),
                                   tr("Parte obbligazionaria (paese degli emittenti)")])
        self.mappa_parte.currentIndexChanged.connect(lambda _i: self._fill_mappa())
        riga.addWidget(self.mappa_parte)
        riga.addStretch(1)
        vm.addLayout(riga)
        self.mappa = MappaMondo()
        vm.addWidget(self.mappa, 1)
        self.mappa_nota = QLabel("")
        self.mappa_nota.setWordWrap(True)
        vm.addWidget(self.mappa_nota)
        self.paesi_tabs.addTab(mappa, tr("Mappa"))

        nuovo = QVBoxLayout(contenitore_paesi)
        nuovo.setContentsMargins(0, 0, 0, 0)
        nuovo.addWidget(self.paesi_tabs)

    @_protetto("aree")
    def _fill_aree(self) -> None:
        from app.analytics.aree import FONTE_MERCATI, NON_CLASSIFICATO
        from app.analytics.normalization import paese_it
        r = self.result
        if r is None:
            return
        cur = r.currency
        base_az = r.equity_base
        bond = getattr(r, "bond", None)
        base_ob = bond.valore if bond is not None and getattr(bond, "presente", False) else 0.0
        righe = []
        resto = self.service.aree_resto()
        for per, titolo in (("area", tr("Area geografica")), ("mercato", tr("Mercato (MSCI)"))):
            az = self.service.aree(per)
            ob = {v.etichetta: v for v in self.service.aree_obbligazioni(per)} if base_ob else {}
            chiavi = [v.etichetta for v in az] + [k for k in ob if k not in {v.etichetta for v in az}]
            per_et = {v.etichetta: v for v in az}
            for k in chiavi:
                a = per_et.get(k)
                o = ob.get(k)
                paesi = ", ".join(f"{tr_testo(paese_it(p))} "
                                  f"{percentuale(100 * e / base_az if base_az else 0, 1)}"
                                  for p, e in (a.paesi[:4] if a else []) if p and p != NON_CLASSIFICATO)
                righe.append([titolo, k, a.esposizione if a else 0.0,
                              a.pct_di(base_az) if a else 0.0,
                              (o.esposizione if o else 0.0) if base_ob else None,
                              (o.pct_di(base_ob) if o else 0.0) if base_ob else None, paesi])
            # cio' che non ha un paese, perche' le quote sommino al 100% della parte azionaria
            for etichetta, euro in resto:
                righe.append([titolo, etichetta, euro, 100 * euro / base_az if base_az else 0.0,
                              None if not base_ob else None, None, ""])
            voci = [(v.etichetta, v.esposizione, v.pct_di(base_az)) for v in az]
            voci += [(e, x, 100 * x / base_az if base_az else 0.0) for e, x in resto]
            grafico = self.aree_chart if per == "area" else self.mercati_chart
            # etichette in italiano: il grafico le traduce quando le disegna
            grafico.set_data(voci, cur, tr("Aree geografiche (% della parte azionaria)")
                             if per == "area" else
                             tr("Mercati sviluppati ed emergenti (% della parte azionaria)"))
        self.aree_model.set_rows(righe)
        self.aree_view.resizeColumnsToContents()
        self.aree_head.setText(
            tr("<b>Dove investono le aziende del portafoglio</b>, raggruppate per area geografica "
               "e per tipo di mercato. Si parte dai paesi delle singole posizioni (scheda Per "
               "paese): nessun dato nuovo, nessuna stima.") + (
                " " + tr("La parte obbligazionaria usa il paese di chi ha emesso il titolo.")
                if base_ob else ""))
        self.aree_nota.setText("<i>" + escape(tr_testo(FONTE_MERCATI)) + " "
                               + tr("Le aree sono geografiche "
                                    "(il Giappone è a parte: da solo pesa quanto un'area). "
                                    "«Non classificato»: posizioni senza paese dichiarato. "
                                    "Liquidità, derivati, quota non elencata nei file ed ETF non "
                                    "analizzati non hanno un paese: sono mostrati a parte, non "
                                    "attribuiti a un'area.") + "</i>")

    @_protetto("mappa")
    def _fill_mappa(self) -> None:
        from app.gui.mappa import valori_da_paesi
        r = self.result
        if r is None:
            self.mappa.set_dati({}, "")
            return
        obbl = self.mappa_parte.currentIndex() == 1
        bond = getattr(r, "bond", None)
        if obbl:
            if bond is None or not getattr(bond, "presente", False):
                self.mappa.set_dati({}, tr("Nessun ETF obbligazionario nel portafoglio"))
                self.mappa_nota.setText("")
                return
            coppie = [(v.etichetta, v.esposizione) for v in bond.paesi]
            base = bond.valore
            titolo = tr("Parte obbligazionaria: paese dell'emittente dei titoli")
        else:
            coppie = [(b.label, b.exposure) for b in r.countries]
            base = r.equity_base
            titolo = tr("Parte azionaria: paese delle aziende (dalle posizioni effettive)")
        valori, senza = valori_da_paesi(coppie, base)
        self.mappa.set_dati(valori, titolo)
        if obbl:
            # liquidita' e derivati degli ETF obbligazionari, titoli non scomposti
            senza += max(0.0, base - sum(x for _p, x in coppie))
            spiega = tr("non classificato, sovranazionale, liquidità, ETF non scomposti")
        else:
            senza += sum(x for _e, x in self.service.aree_resto())
            spiega = tr("non classificato, liquidità e derivati, quota non elencata nei file, "
                        "ETF non analizzati")
        quota_senza = 100.0 * senza / base if base else 0.0
        self.mappa_nota.setText(
            "<i>" + (tr("Percentuali sulla parte obbligazionaria.") if obbl else
                     tr("Percentuali sulla parte azionaria."))
            + " " + tr("Senza paese sulla mappa ({spiega}): {quota}.", spiega=spiega,
                       quota=percentuale(quota_senza, 2))
            + " " + tr("Passa con il mouse su un paese per i numeri.")
            + " " + tr("Confini: Natural Earth (dominio pubblico).") + "</i>")

    # ================================================= Costi e fattori
    def _build_costi_tab(self) -> None:
        w = QWidget()
        self.costi_page = w
        v = QVBoxLayout(w)
        self.costi_head = QLabel("")
        self.costi_head.setWordWrap(True)
        self.costi_head.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.costi_head)
        cur = lambda: self.service.portfolio.currency  # noqa: E731
        self.costi_model = ObjectTableModel([
            Column("ETF", lambda c: c.nome),
            Column("ISIN", lambda c: c.isin),
            Column(tr("Importo"), lambda c: c.importo, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: importo(x, cur())),
            Column("TER %", lambda c: c.ter, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: tr("non pubblicato") if x is None else numero(x, 3)),
            Column(tr("Costo annuo"), lambda c: c.costo_annuo, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: "-" if x is None else importo(x, cur())),
            Column(tr("Fonte del TER"), lambda c: tr_testo(c.fonte)),
            Column(tr("Letto il"), lambda c: c.letto_il,
                   fmt=lambda d: formato.data(d)),
        ])
        self.costi_view = QTableView()
        self.costi_view.setModel(self.costi_model)
        self._setup_table(self.costi_view, stretch_col=0)
        self.costi_view.doubleClicked.connect(
            lambda i: self.on_dettaglio_etf(getattr(self.costi_model.object_at(i.row()), "isin", None)))
        sp = QSplitter(Qt.Orientation.Vertical)
        sp.addWidget(self.costi_view)

        self.fattori_tabs = QTabWidget()
        pagina = QWidget()
        pl = QVBoxLayout(pagina)
        grafici = QSplitter(Qt.Orientation.Horizontal)
        self.dim_chart = HBarChart()
        self.stile_chart = HBarChart()
        grafici.addWidget(self.dim_chart)
        grafici.addWidget(self.stile_chart)
        pl.addWidget(grafici, 1)
        self.fattori_nota = QLabel("")
        self.fattori_nota.setWordWrap(True)
        pl.addWidget(self.fattori_nota)
        self.fattori_tabs.addTab(pagina, tr("Dimensione e stile"))

        pagina2 = QWidget()
        pl2 = QVBoxLayout(pagina2)
        self.valutazione_head = QLabel("")
        self.valutazione_head.setWordWrap(True)
        pl2.addWidget(self.valutazione_head)
        self.fattori_model = ObjectTableModel([
            Column("ETF", lambda f: f.nome),
            Column(tr("Parte azionaria"), lambda f: f.valore_azionario, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: importo(x, cur())),
            Column(tr("Indice"), lambda f: f.indice or ""),
            Column(trc("aziende", "Dimensione"), lambda f: tr_testo(f.dimensione)),
            Column(tr("Stile"), lambda f: tr_testo(f.stile) + (" - ESG" if f.esg else "")),
            Column("P/E", lambda f: f.pe, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: "" if x is None else numero(x, 2)),
            Column("P/B", lambda f: f.pb, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda x: "" if x is None else numero(x, 2)),
            Column(tr("Tipo di P/E"), lambda f: tr_testo(f.tipo_pe or "")),
            Column(tr("Dati al"), lambda f: f.data_pe,
                   fmt=lambda d: formato.data(d)),
        ])
        self.fattori_view = QTableView()
        self.fattori_view.setModel(self.fattori_model)
        self._setup_table(self.fattori_view, stretch_col=2)
        pl2.addWidget(self.fattori_view, 1)
        self.fattori_tabs.addTab(pagina2, tr("Valutazione (P/E, P/B)"))
        sp.addWidget(self.fattori_tabs)
        sp.setStretchFactor(0, 1)
        sp.setStretchFactor(1, 1)
        v.addWidget(sp, 1)
        self.tabs.addTab(w, tr("Costi e fattori"))

    @_protetto("costi e fattori")
    def _fill_costi(self) -> None:
        from app.analytics.costi import frase_costi
        from app.analytics.fattori import DIM_NON_CLASSIFICATA
        r = self.result
        cur = r.currency if r is not None else "EUR"
        c = self.service.costi()
        self._ultimi_costi = c
        self.costi_model.set_rows(c.voci)
        self.costi_view.resizeColumnsToContents()
        self.costi_head.setText(
            "<b>" + escape(tr_testo(frase_costi(c))) + "</b><br><i>"
            + tr("Il TER (o OCF, costi correnti) è "
                 "la percentuale annua che il fondo trattiene dal proprio patrimonio: non è "
                 "addebitata a parte ma è già compresa nel valore della quota. Non comprende "
                 "commissioni del broker, imposte e costi di compravendita.") + "</i>")
        f = self.service.fattori()
        self._ultimi_fattori = f
        tot = f.totale_azionario
        # etichette in italiano: il grafico le traduce quando le disegna
        self.dim_chart.set_data([(d.etichetta, d.valore, d.pct_di(tot)) for d in f.dimensioni],
                                cur, tr("Dimensione delle aziende (% della parte azionaria)"),
                                empty_text=tr("Nessun ETF azionario."))
        self.stile_chart.set_data([(d.etichetta, d.valore, d.pct_di(tot)) for d in f.stili],
                                  cur, tr("Stile dell'indice (% della parte azionaria)"),
                                  empty_text=tr("Nessun ETF azionario."))
        non_cl = next((d for d in f.dimensioni if d.etichetta == DIM_NON_CLASSIFICATA), None)
        nota = ("<i>" + tr("Dimensione e stile vengono dal nome dell'indice replicato, come lo "
                           "dichiara l'emittente, secondo il regolamento pubblico del fornitore "
                           "dell'indice (es. MSCI: indici «standard» = grandi e medie aziende, "
                           "«IMI» = anche le piccole, «Small Cap» = piccole).") + " ")
        if non_cl is not None:
            nota += tr("Non classificato {quota}: indice il cui nome non indica il segmento.",
                       quota=percentuale(non_cl.pct_di(tot), 1)) + " "
        if f.valore_esg:
            nota += tr("Indici con criteri ESG o di sostenibilità: {quota}.",
                       quota=percentuale(f.copertura(f.valore_esg), 1)) + " "
        self.fattori_nota.setText(nota + "</i>")
        self.fattori_model.set_rows(f.etf)
        self.fattori_view.resizeColumnsToContents()
        if f.valutazioni:
            pezzi = []
            for val in f.valutazioni:
                parti = []
                if val.pe is not None:
                    parti.append(tr("P/E <b>{valore}</b> (copertura {copertura})",
                                    valore=numero(val.pe, 1),
                                    copertura=percentuale(f.copertura(val.valore_coperto_pe), 0)))
                if val.pb is not None:
                    parti.append(tr("P/B <b>{valore}</b> (copertura {copertura})",
                                    valore=numero(val.pb, 2),
                                    copertura=percentuale(f.copertura(val.valore_coperto_pb), 0)))
                if parti:
                    tipo = tr_testo(val.tipo)
                    pezzi.append(f"{escape(tipo[:1].upper() + tipo[1:])}: " + ", ".join(parti))
            testo = (tr("<b>Valutazione della parte azionaria</b>, media armonica ponderata sugli "
                        "euro dei valori pubblicati dagli emittenti. Tipi diversi di P/E non si "
                        "mescolano.") + "<br>" + "<br>".join(pezzi))
        else:
            testo = ("<b>" + tr("Nessun emittente del portafoglio pubblica P/E o P/B in una forma "
                                "leggibile.") + "</b>")
        self.valutazione_head.setText(testo)

    # ======================================================== Obiettivi
    def _build_obiettivi_tab(self) -> None:
        w = QWidget()
        self.obiettivi_page = w
        v = QVBoxLayout(w)
        riga = QHBoxLayout()
        self.btn_obiettivi = QPushButton(tr("Imposta obiettivi..."))
        self.btn_obiettivi.clicked.connect(self.on_obiettivi)
        riga.addWidget(self.btn_obiettivi)
        riga.addSpacing(20)
        riga.addWidget(QLabel(tr("Nuovo versamento da ripartire (EUR):")))
        self.versamento = QLineEdit()
        self.versamento.setPlaceholderText(tr("es. 5000"))
        self.versamento.setMaximumWidth(140)
        self.versamento.returnPressed.connect(self._fill_obiettivi)
        riga.addWidget(self.versamento)
        b = QPushButton(tr("Calcola"))
        b.clicked.connect(self._fill_obiettivi)
        riga.addWidget(b)
        riga.addStretch(1)
        v.addLayout(riga)
        self.obiettivi_head = QLabel("")
        self.obiettivi_head.setWordWrap(True)
        self.obiettivi_head.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.obiettivi_head)
        self.obiettivi_tabs = QTabWidget()
        cur = lambda: self.service.portfolio.currency  # noqa: E731
        self.obiettivi_views = {}
        def per_obiettivo(y) -> str:
            if y is None:
                return ""
            if abs(y) < 0.5:
                return tr("in linea")
            return (tr("aggiungere {importo}", importo=importo(abs(y), cur())) if y > 0 else
                    tr("in eccesso {importo}", importo=importo(abs(y), cur())))

        for livello, titolo in (("tipi", tr("Tipi di investimento")),
                                ("aree", tr("Aree geografiche (azioni)")),
                                ("etf", tr("Singoli ETF"))):
            modello = ObjectTableModel([
                # tipi e aree arrivano in italiano (per gli ETF è il nome del fondo)
                Column(tr("Voce"), lambda x: tr_testo(x[0].etichetta)),
                Column(tr("Attuale"), lambda x: x[0].attuale, Qt.AlignmentFlag.AlignRight,
                       fmt=lambda y: importo(y, cur())),
                Column(tr("Attuale %"), lambda x: x[0].pct_attuale, Qt.AlignmentFlag.AlignRight,
                       fmt=lambda y: percentuale(y, 2)),
                Column(tr("Obiettivo %"), lambda x: x[0].pct_obiettivo, Qt.AlignmentFlag.AlignRight,
                       fmt=lambda y: "" if y is None else percentuale(y, 2)),
                Column(tr("Scostamento (punti)"), lambda x: x[0].scostamento,
                       Qt.AlignmentFlag.AlignRight,
                       fmt=lambda y: "" if y is None else numero(y, 2, segno=True)),
                Column(tr("Per tornare all'obiettivo"), lambda x: x[0].euro_per_obiettivo,
                       Qt.AlignmentFlag.AlignRight, fmt=per_obiettivo),
                Column(tr("Dal versamento"), lambda x: x[1], Qt.AlignmentFlag.AlignRight,
                       fmt=lambda y: "" if y is None else importo(y, cur())),
            ])
            modello.set_row_color(lambda x: x[2])
            vista = QTableView()
            vista.setModel(modello)
            self._setup_table(vista, stretch_col=0)
            pagina = QWidget()
            pl = QVBoxLayout(pagina)
            pl.addWidget(vista, 1)
            nota = QLabel("")
            nota.setWordWrap(True)
            pl.addWidget(nota)
            self.obiettivi_tabs.addTab(pagina, titolo)
            self.obiettivi_views[livello] = (modello, vista, nota)
        v.addWidget(self.obiettivi_tabs, 1)
        nota_obiettivi = QLabel("<i>" + tr("Solo descrittivo: il programma confronta il "
                                           "portafoglio con gli obiettivi che hai scelto e fa i "
                                           "conti, ma non dà consigli di investimento e non "
                                           "compra né vende nulla.") + "</i>")
        # 1.6.0: a capo, altrimenti la riga imponeva alla finestra ~2000 pixel di larghezza
        nota_obiettivi.setWordWrap(True)
        v.addWidget(nota_obiettivi)
        self.tabs.addTab(w, tr("Obiettivi"))

    def _versamento(self) -> float:
        from app.utils.parsing import parse_importo
        testo = self.versamento.text().strip()
        if not testo:
            return 0.0
        v, errore = parse_importo(testo)
        if errore:
            self.status.showMessage(tr("Versamento non valido: {errore}.", errore=tr_testo(errore)))
            return 0.0
        return v or 0.0

    @_protetto("obiettivi")
    def _fill_obiettivi(self) -> None:
        ob = self.service.portfolio.obiettivi or {}
        if self.result is None:
            return
        versamento = self._versamento()
        esito = self.service.esito_obiettivi(versamento)
        self._ultimo_esito_obiettivi = esito
        if not ob:
            self.obiettivi_head.setText(
                "<b>" + tr("Nessun obiettivo impostato.") + "</b> "
                + tr("Premi «Imposta obiettivi...» per indicare come vorresti il portafoglio "
                     "(quota di azioni e obbligazioni, aree geografiche, singoli ETF): qui "
                     "vedrai gli scostamenti e quanto servirebbe per riallinearlo."))
            for modello, _v, nota in self.obiettivi_views.values():
                modello.set_rows([])
                nota.setText("")
            return
        fuori = esito.fuori
        testo = (tr("Tolleranza: <b>{punti} punti</b>.", punti=numero(esito.tolleranza, 1)) + " "
                 + ("<b style='color:#b91c1c'>"
                    + trn(len(fuori), "{n} voce fuori tolleranza", "{n} voci fuori tolleranza") + "</b>: "
                    + ", ".join(escape(tr_testo(v.etichetta)) for _t, v in fuori[:6])
                    if fuori else "<b style='color:#166534'>"
                                  + tr("Tutte le voci sono entro la tolleranza.") + "</b>"))
        if versamento > 0:
            testo += ("<br>" + tr("Versamento di <b>{importo}</b>: colonna «Dal versamento», per "
                                  "avvicinarsi agli obiettivi senza vendere.",
                                  importo=importo(versamento, self.result.currency)))
        self.obiettivi_head.setText(testo)
        for livello, (modello, vista, nota) in self.obiettivi_views.items():
            c = esito.confronto(livello)
            if c is None:
                modello.set_rows([])
                nota.setText("<i>" + tr("Nessun obiettivo per questo livello.") + "</i>")
                continue
            righe = [(v, c.versamento.get(v.chiave) if c.versamento else None,
                      _ROSSO if v.fuori_tolleranza(esito.tolleranza) else None) for v in c.voci]
            modello.set_rows(righe)
            vista.resizeColumnsToContents()
            nota.setText("<i>" + " ".join(escape(tr_testo(n)) for n in c.note) + "</i>"
                         if c.note else "")

    def on_obiettivi(self) -> None:
        from app.gui.obiettivi_dialog import ObiettiviDialog
        if not self.service.portfolio.positions:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, tr("Obiettivi"),
                                    tr("Aggiungi prima gli ETF del portafoglio."))
            return
        attuale = None
        try:
            if self.result is not None:
                attuale = self.service.esito_obiettivi(0.0)
        except Exception:                             # noqa: BLE001
            attuale = None
        d = ObiettiviDialog(self.service, attuale, self)
        if d.exec() != ObiettiviDialog.DialogCode.Accepted:
            return
        self._autosave()
        self.status.showMessage(tr("Obiettivi salvati nel portafoglio."))
        if self.result is not None:
            self._fill_obiettivi()
            self._fill_dashboard_150()

    # ======================================================== Variazioni
    def _build_variazioni_tab(self) -> None:
        w = QWidget()
        self.variazioni_page = w
        v = QVBoxLayout(w)
        self.var_head = QLabel("")
        self.var_head.setWordWrap(True)
        self.var_head.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.var_head)
        self.var_tabs = QTabWidget()
        self.var_portafoglio = PaginaSicura()
        self.var_tabs.addTab(self.var_portafoglio, tr("Nel portafoglio"))
        pagina = QWidget()
        pl = QVBoxLayout(pagina)
        self.var_etf_model = ObjectTableModel([
            Column("ETF", lambda x: x[1]),
            Column("ISIN", lambda x: x[0]),
            Column(tr("Composizione precedente del"), lambda x: x[2].data_prima,
                   fmt=lambda d: formato.data(d)),
            Column(tr("Composizione nuova del"), lambda x: x[2].data_dopo,
                   fmt=lambda d: formato.data(d)),
            Column(tr("Titoli entrati"), lambda x: x[2].entrati, Qt.AlignmentFlag.AlignRight),
            Column(tr("Titoli usciti"), lambda x: x[2].usciti, Qt.AlignmentFlag.AlignRight),
            Column(tr("Rotazione"), lambda x: x[2].rotazione, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda y: percentuale(y, 2)),
            Column(tr("Cambi fra i primi 10"), lambda x: len(x[2].entrate_primi),
                   Qt.AlignmentFlag.AlignRight),
        ])
        self.var_etf_view = QTableView()
        self.var_etf_view.setModel(self.var_etf_model)
        self._setup_table(self.var_etf_view, stretch_col=0)
        self.var_etf_view.clicked.connect(self._mostra_variazione_etf)
        self.var_etf_dettaglio = PaginaSicura()
        sp = QSplitter(Qt.Orientation.Vertical)
        sp.addWidget(self.var_etf_view)
        sp.addWidget(self.var_etf_dettaglio)
        pl.addWidget(sp, 1)
        self.var_tabs.addTab(pagina, tr("Dentro gli ETF"))
        v.addWidget(self.var_tabs, 1)
        self.tabs.addTab(w, tr("Variazioni"))

    @_protetto("variazioni")
    def _fill_variazioni(self) -> None:
        from app.analytics.normalization import paese_it, settore_it
        vp = self.service.variazioni_portafoglio()
        nomi = self.service.nomi_etf()
        etf = self.service.variazioni_etf()
        righe = []
        for isin, lista in etf.items():
            righe.append((isin, nomi.get(isin, isin), lista[0]))
        self.var_etf_model.set_rows(righe)
        self.var_etf_view.resizeColumnsToContents()
        self.var_etf_dettaglio.setHtml(
            "<p><i>" + tr("Seleziona un ETF per vedere che cosa è cambiato nella sua "
                          "composizione.") + "</i></p>" if righe else
            "<p><i>" + tr("Nessun confronto ancora: si registra quando un emittente pubblica una "
                          "composizione con una data nuova (di solito il giorno lavorativo "
                          "successivo).") + "</i></p>")
        if vp is None:
            self.var_head.setText(
                "<b>" + tr("Serve un secondo giorno di analisi.") + "</b> "
                + tr("Ogni giorno il programma conserva "
                     "una fotografia del portafoglio fatta solo di percentuali; dal prossimo "
                     "aggiornamento in un giorno diverso qui vedrai che cosa è cambiato."))
            self.var_portafoglio.setHtml("")
            return
        from datetime import date as _date

        def gg(t):
            try:
                return formato.data(_date.fromisoformat(t))
            except (TypeError, ValueError):
                return str(t)

        self.var_head.setText(tr("Confronto fra l'analisi del <b>{prima}</b> e quella "
                                 "del <b>{dopo}</b> (percentuali; parte azionaria per "
                                 "aziende, paesi e settori).",
                                 prima=gg(vp.giorno_prima), dopo=gg(vp.giorno_dopo)))

        def tabella(titolo, voci, traduci=str, unita=None):
            # titolo già tradotto; traduci: dall'etichetta salvata al testo da mostrare
            if unita is None:
                unita = tr("punti")
            if not voci:
                return (f"<h3>{escape(titolo)}</h3><p><i>" + tr("Nessuna variazione.")
                        + "</i></p>")
            differenza = tr("Differenza ({unita})", unita=unita)
            h = [f"<h3>{escape(titolo)}</h3><table cellspacing='0' cellpadding='3' border='1'>"
                 f"<tr><th align='left'>{tr('Voce')}</th><th>{tr('Prima')}</th>"
                 f"<th>{tr('Dopo')}</th><th>{differenza}</th></tr>"]
            for d in voci:
                colore = "#166534" if d.diff > 0 else "#b91c1c"
                h.append(f"<tr><td>{escape(traduci(d.etichetta))}</td>"
                         f"<td align='right'>{percentuale(d.prima, 2)}</td>"
                         f"<td align='right'>{percentuale(d.dopo, 2)}</td>"
                         f"<td align='right' style='color:{colore}'>"
                         f"{numero(d.diff, 2, segno=True)}</td></tr>")
            return "".join(h) + "</table>"

        h = []
        if vp.portafoglio_cambiato:
            h.append("<h2>" + tr("Che cosa hai cambiato tu") + "</h2>")
            if vp.etf_aggiunti:
                h.append("<p><b>" + tr("ETF aggiunti:") + "</b> " + ", ".join(
                    escape(nomi.get(i, i)) for i in vp.etf_aggiunti) + "</p>")
            if vp.etf_tolti:
                h.append("<p><b>" + tr("ETF tolti:") + "</b> "
                         + ", ".join(escape(i) for i in vp.etf_tolti) + "</p>")
            if vp.pesi_etf:
                h.append(tabella(tr("Peso degli ETF nel portafoglio"), vp.pesi_etf))
        h.append("<h2>" + tr("Che cosa è cambiato nei dati") + "</h2>")
        if vp.dati_nuovi:
            h.append("<p><b>" + tr("Composizioni nuove pubblicate dagli emittenti:") + "</b> "
                     + ", ".join(f"{escape(n)} ({gg(a) if a else '-'} &rarr; {gg(b) if b else '-'})"
                                 for n, a, b in vp.dati_nuovi) + "</p>")
        else:
            h.append("<p><i>" + tr("Nessun emittente ha pubblicato una composizione nuova fra "
                                   "le due date: le differenze qui sotto vengono solo dagli "
                                   "importi.") + "</i></p>")
        # le etichette salvate sono in italiano (paesi e settori in forma canonica)
        if vp.parti:
            h.append(tabella(tr("Parti del portafoglio"), vp.parti, tr_testo))
        if vp.entrate_primi or vp.uscite_primi:
            h.append(tabella(tr("Entrate fra le prime 10 aziende"), vp.entrate_primi))
            h.append(tabella(tr("Uscite dalle prime 10 aziende"), vp.uscite_primi))
        h.append(tabella(tr("Aziende: variazioni di peso più grandi"), vp.aziende))
        h.append(tabella(tr("Paesi"), vp.paesi, lambda e: tr_testo(paese_it(e))))
        h.append(tabella(tr("Settori"), vp.settori, lambda e: tr_testo(settore_it(e))))
        self.var_portafoglio.setHtml("".join(h))

    def _mostra_variazione_etf(self, index) -> None:
        x = self.var_etf_model.object_at(index.row()) if index.isValid() else None
        if x is None:
            return
        v = x[2]

        def righe(titolo, voci):
            if not voci:
                return f"<h3>{escape(titolo)}</h3><p><i>" + tr("Nessuna.") + "</i></p>"
            h = [f"<h3>{escape(titolo)}</h3><table cellspacing='0' cellpadding='3' border='1'>"
                 f"<tr><th align='left'>{tr('Titolo')}</th><th>{tr('Peso prima')}</th>"
                 f"<th>{tr('Peso dopo')}</th><th>{tr('Differenza (punti)')}</th></tr>"]
            for m in voci:
                h.append(f"<tr><td>{escape(m.nome)}</td><td align='right'>"
                         f"{percentuale(m.peso_prima, 3)}</td><td align='right'>"
                         f"{percentuale(m.peso_dopo, 3)}</td><td align='right'>"
                         f"{numero(m.differenza, 3, segno=True)}</td></tr>")
            return "".join(h) + "</table>"

        quando = (f"{formato.data(v.data_prima)} &rarr; {formato.data(v.data_dopo)}"
                  if v.data_prima and v.data_dopo else "")
        self.var_etf_dettaglio.setHtml(
            f"<h2>{escape(x[1])}</h2><p>"
            + tr("Composizione {quando}: {prima} &rarr; {dopo} titoli; entrati {entrati}, "
                 "usciti {usciti}; rotazione {rotazione} (metà della somma delle variazioni "
                 "di peso).", quando=quando, prima=v.n_prima, dopo=v.n_dopo, entrati=v.entrati,
                 usciti=v.usciti, rotazione=percentuale(v.rotazione, 2)) + "</p>"
            + righe(tr("Entrati fra i primi 10"), v.entrate_primi)
            + righe(tr("Usciti dai primi 10"), v.uscite_primi)
            + righe(tr("Variazioni di peso più grandi"), v.maggiori))

    # ================================================ Dashboard (aggiunte)
    @_protetto("dashboard 1.5.0")
    def _fill_dashboard_150(self) -> None:
        r = self.result
        if r is None:
            return
        c = getattr(self, "_ultimi_costi", None) or self.service.costi()
        if c.ter_medio is not None:
            self.cards["costo"].set(
                tr("{importo} l'anno", importo=importo(c.costo_annuo, r.currency)),
                tr("TER medio {ter}", ter=percentuale(c.ter_medio, 3))
                + ("" if c.completo else
                   "; " + tr("noto per il {quota}", quota=percentuale(c.copertura, 0))),
                _VERDE if c.completo else QColor("#fef9c3"))
        else:
            self.cards["costo"].set(tr("n.d."), tr("TER non pubblicati"), QColor("#f1f5f9"))
        ob = self.service.portfolio.obiettivi or {}
        if not ob:
            self.cards["obiettivi"].set("-", tr("nessun obiettivo: clicca per impostarli"),
                                        QColor("#f1f5f9"))
        else:
            esito = self.service.esito_obiettivi(0.0)
            fuori = esito.fuori
            self.cards["obiettivi"].set(
                tr("in linea") if not fuori else tr("{n} fuori", n=len(fuori)),
                tr("tolleranza {punti} punti - clicca per i dettagli",
                   punti=numero(esito.tolleranza, 1)),
                _VERDE if not fuori else QColor("#fef9c3"))

    def _fill_tutto_150(self) -> None:
        self._fill_aree()
        self._fill_mappa()
        self._fill_costi()
        self._fill_obiettivi()
        self._fill_variazioni()
        self._fill_dashboard_150()

    def _svuota_150(self) -> None:
        for m in (getattr(self, n, None) for n in ("aree_model", "costi_model", "fattori_model",
                                                    "var_etf_model")):
            if m is not None:
                m.set_rows([])
        for modello, _v, nota in getattr(self, "obiettivi_views", {}).values():
            modello.set_rows([])
            nota.setText("")
        for g in (getattr(self, n, None) for n in ("aree_chart", "mercati_chart", "dim_chart",
                                                    "stile_chart")):
            if g is not None:
                g.set_data([])
        for t in (getattr(self, n, None) for n in ("aree_head", "aree_nota", "mappa_nota",
                                                    "costi_head", "fattori_nota",
                                                    "valutazione_head", "obiettivi_head",
                                                    "var_head")):
            if t is not None:
                t.setText("")
        for t in (getattr(self, n, None) for n in ("var_portafoglio", "var_etf_dettaglio")):
            if t is not None:
                t.clear()
        if getattr(self, "mappa", None) is not None:
            self.mappa.set_dati({}, "")
