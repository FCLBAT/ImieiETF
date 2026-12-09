"""Scheda "Concentrazione e sovrapposizioni" della finestra principale (dalla 1.6.0).

Tre sotto-schede, tutte calcolate dall'analisi del portafoglio:
  * Pesi degli ETF: quanto pesa ogni ETF, se entra nelle aggregazioni e con che
    composizione (grafico + tabella; clic o Invio aprono il dettaglio);
  * Concentrazione: peso della prima, delle prime 5, 10 e 20 aziende, paesi e
    settori, sul portafoglio e sul solo classificato, con HHI;
  * Sovrapposizioni: ogni coppia di ETF scomposti, con la formula dichiarata;
    doppio clic su una coppia apre "Confronta ETF".
"""
from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QSplitter, QTableView, QTabWidget, QVBoxLayout, QWidget,
)

from app.gui.charts import HBarChart
from app.gui.models import Column, ObjectTableModel, SortFilterProxy
from app.i18n import N_, tr, tr_testo
from app.utils.formato import importo, numero, percentuale


class Schede160:
    """Mixin della MainWindow: scheda di analisi aggiunta nella 1.6.0."""

    def _build_analisi_tab(self) -> None:
        w = QWidget()
        self.analisi_page = w
        v = QVBoxLayout(w)
        self.analisi_tabs = QTabWidget()
        v.addWidget(self.analisi_tabs, 1)
        cur = lambda: self.service.portfolio.currency  # noqa: E731

        # ---------------------------------------------------- pesi degli ETF
        p = QWidget()
        pl = QVBoxLayout(p)
        self.pesi_chart = HBarChart()
        self.pesi_chart.barClicked.connect(self._pesi_clic)
        si, no = tr("sì"), tr("no")
        # replica, composizione e qualità arrivano dalle analisi in italiano
        self.pesi_model = ObjectTableModel([
            Column("ETF", lambda r: r["nome"]),
            Column("ISIN", lambda r: r["isin"]),
            Column(tr("Importo"), lambda r: r["importo"], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: importo(v, cur())),
            Column(tr("Peso nel portafoglio %"), lambda r: r["peso"], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 2)),
            Column(tr("Replica"), lambda r: tr_testo(r["replica"])),
            Column(tr("Composizione usata"), lambda r: tr_testo(r["composizione"])),
            Column(tr("Nelle aggregazioni"), lambda r: si if r["incluso"] else no),
            Column(tr("Qualità dei dati"), lambda r: tr_testo(r["qualita"])),
        ])
        self.pesi_proxy = SortFilterProxy(self)
        self.pesi_proxy.setSourceModel(self.pesi_model)
        self.pesi_view = QTableView()
        self.pesi_view.setModel(self.pesi_proxy)
        self._setup_table(self.pesi_view, stretch_col=0)
        self.pesi_view.sortByColumn(3, Qt.SortOrder.DescendingOrder)
        self.pesi_view.doubleClicked.connect(self._pesi_da_tabella)
        self.pesi_view.activated.connect(self._pesi_da_tabella)
        sp = QSplitter(Qt.Orientation.Vertical)
        sp.addWidget(self.pesi_chart)
        sp.addWidget(self.pesi_view)
        pl.addWidget(sp, 1)
        nota = QLabel("<i>" + tr("Peso = importo dell'ETF / valore totale del portafoglio "
                                 "(importi della tabella Portafoglio: valore inserito, oppure "
                                 "quote x NAV ufficiale). Clic su una barra, doppio clic o Invio "
                                 "su una riga: dettaglio dell'ETF.") + "</i>")
        nota.setWordWrap(True)
        pl.addWidget(nota)
        self.analisi_tabs.addTab(p, tr("Pesi degli ETF"))

        # ---------------------------------------------------- concentrazione
        c = QWidget()
        cl = QVBoxLayout(c)
        self.conc_model = ObjectTableModel([
            Column(tr("Dimensione"), lambda r: r[0]),
            Column(tr("Prima voce"), lambda r: r[1], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 2)),
            Column(tr("Prime {n}", n=5), lambda r: r[2], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 2)),
            Column(tr("Prime {n}", n=10), lambda r: r[3], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 2)),
            Column(tr("Prime {n}", n=20), lambda r: r[4], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 2)),
            Column(tr("Base"), lambda r: r[5]),
            Column(tr("Voci"), lambda r: r[6], Qt.AlignmentFlag.AlignRight),
            Column("HHI (0-1)", lambda r: r[7], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else numero(v, 4)),
            Column(tr("Numero equivalente"), lambda r: r[8], Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: "" if v is None else numero(v, 1)),
        ])
        self.conc_view = QTableView()
        self.conc_view.setModel(self.conc_model)
        self._setup_table(self.conc_view, stretch_col=5)
        self.conc_view.setMaximumHeight(230)
        cl.addWidget(self.conc_view)
        grafici = QHBoxLayout()
        self.conc_chart = HBarChart()
        self.conc_top_chart = HBarChart()
        self.conc_top_chart.barClicked.connect(self._conc_top_clic)
        grafici.addWidget(self.conc_chart, 1)
        grafici.addWidget(self.conc_top_chart, 1)
        cl.addLayout(grafici, 1)
        self.conc_nota = QLabel("")
        self.conc_nota.setWordWrap(True)
        cl.addWidget(self.conc_nota)
        self.analisi_tabs.addTab(c, tr("Concentrazione"))

        # ---------------------------------------------------- sovrapposizioni
        s = QWidget()
        sl = QVBoxLayout(s)
        self.sov_model = ObjectTableModel([
            Column(tr("ETF A"), lambda o: f"{o.nome_a} ({o.etf_a})"),
            Column(tr("ETF B"), lambda o: f"{o.nome_b} ({o.etf_b})"),
            Column(tr("Sovrapposizione %"), lambda o: o.quota, Qt.AlignmentFlag.AlignRight,
                   fmt=lambda v: percentuale(v, 2)),
            Column(tr("Società comuni"), lambda o: o.societa_comuni, Qt.AlignmentFlag.AlignRight),
            Column(tr("Quota di A presente in B"), lambda o: o.quota_a_in_b,
                   Qt.AlignmentFlag.AlignRight, fmt=lambda v: percentuale(v, 2)),
            Column(tr("Quota di B presente in A"), lambda o: o.quota_b_in_a,
                   Qt.AlignmentFlag.AlignRight, fmt=lambda v: percentuale(v, 2)),
            Column(tr("Parziale"), lambda o: si if o.parziale else no,
                   tooltip=lambda o: " ".join(tr_testo(n) for n in o.note)
                   or tr("Calcolata su composizioni complete")),
        ])
        self.sov_proxy = SortFilterProxy(self)
        self.sov_proxy.setSourceModel(self.sov_model)
        self.sov_view = QTableView()
        self.sov_view.setModel(self.sov_proxy)
        self._setup_table(self.sov_view, stretch_col=0)
        self.sov_view.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        self.sov_view.doubleClicked.connect(self._sov_confronta)
        self.sov_view.activated.connect(self._sov_confronta)
        sl.addWidget(self.sov_view, 1)
        barra = QHBoxLayout()
        self.btn_confronta = QPushButton(tr("Confronta ETF..."))
        self.btn_confronta.clicked.connect(lambda: self.on_confronta())
        barra.addWidget(self.btn_confronta)
        barra.addStretch(1)
        sl.addLayout(barra)
        self.sov_nota = QLabel("")
        self.sov_nota.setWordWrap(True)
        sl.addWidget(self.sov_nota)
        self.analisi_tabs.addTab(s, tr("Sovrapposizioni"))
        self.tabs.addTab(w, tr("Concentrazione e sovrapposizioni"))

    # ------------------------------------------------------------ riempimento
    def _fill_analisi(self) -> None:
        r = self.result
        if r is None:
            return
        from app.analytics.composizione import DESCRIZIONI, tipo_composizione
        from app.analytics.replica import ETICHETTE
        from app.models.core import ReplicationMethod
        tot = r.portfolio_value or 0.0
        try:
            qualita = {k: v.etichetta for k, v in self.service.qualita_per_etf().items()}
        except Exception:                               # noqa: BLE001
            qualita = {}
        righe = []
        for e in r.etfs:
            try:
                rep = ReplicationMethod(e.replication)
            except ValueError:
                rep = ReplicationMethod.UNKNOWN
            righe.append({
                "isin": e.isin, "nome": e.name or e.isin, "importo": e.amount,
                "peso": 100.0 * e.amount / tot if tot else 0.0,
                "replica": ETICHETTE[rep],
                "composizione": DESCRIZIONI[tipo_composizione(e.basket_kind)].etichetta
                if e.n_holdings else N_("nessuna"),
                "incluso": bool(e.lookthrough_reliable), "qualita": qualita.get(e.isin, ""),
            })
        righe.sort(key=lambda x: -x["peso"])
        self._righe_pesi = righe
        self.pesi_model.set_rows(righe)
        self.pesi_view.resizeColumnsToContents()
        self.pesi_chart.set_data(
            [(f"{x['nome'][:40].rstrip()} ({x['isin']})", x["importo"], x["peso"]) for x in righe],
            r.currency, tr("Peso di ogni ETF nel portafoglio"),
            tooltips=[tr("Replica: {replica}. Composizione: {composizione}. "
                         "Nelle aggregazioni: {incluso}.",
                         replica=tr_testo(x["replica"]),
                         composizione=tr_testo(x["composizione"]),
                         incluso=tr("sì") if x["incluso"] else tr("no")) for x in righe],
            empty_text=tr("Nessun ETF nel portafoglio."))

        conc = self.service.concentrazione()
        nomi = {"aziende": (tr("Aziende - sul portafoglio"), tr("Aziende - sul classificato")),
                "paesi": (tr("Paesi - sul portafoglio"), tr("Paesi - sul classificato")),
                "settori": (tr("Settori - sul portafoglio"), tr("Settori - sul classificato"))}
        righe_c = []
        for chiave in ("aziende", "paesi", "settori"):
            c = conc.get(chiave)
            if c is None:
                continue
            righe_c.append([nomi[chiave][0], c.quote_prime[1],
                            c.quote_prime[5], c.quote_prime[10], c.quote_prime[20],
                            tr("valore totale ({quota} classificato)",
                               quota=percentuale(c.copertura, 1)),
                            c.n_voci, c.hhi, c.numero_equivalente])
            righe_c.append([nomi[chiave][1],
                            c.quote_prime_classificato[1], c.quote_prime_classificato[5],
                            c.quote_prime_classificato[10], c.quote_prime_classificato[20],
                            tr("sole voci classificate"), c.n_voci, c.hhi, c.numero_equivalente])
        self.conc_model.set_rows(righe_c)
        self.conc_view.resizeColumnsToContents()
        az = conc.get("aziende")
        if az is not None:
            self.conc_chart.set_data(
                [(tr("Prima azienda") if n == 1 else tr("Prime {n} aziende", n=n),
                  tot * az.quote_prime[n] / 100.0, az.quote_prime[n]) for n in (1, 5, 10, 20)],
                r.currency, tr("Peso cumulato delle prime aziende (% del portafoglio)"))
            # chiave della societa' (non il nome): due societa' omonime restano distinte
            self._conc_top = [(c.name, str(c.key)) for c in r.companies[:10]]
            self.conc_top_chart.set_data(
                [(c.name, c.exposure, 100.0 * c.exposure / tot if tot else 0.0)
                 for c in r.companies[:10]], r.currency,
                tr("Le 10 aziende con il peso maggiore (clic: ETF che le contengono)"))
            self.conc_nota.setText(
                "<i>" + tr("Base «sul portafoglio»: valore totale ({totale}), quindi "
                           "la parte non classificata o non scomponibile resta fuori dalle prime "
                           "voci; aziende classificate: {quota} del portafoglio. Base «sul "
                           "classificato»: solo le voci classificate (servono per HHI e numero "
                           "equivalente = 1/HHI). «Non classificato», liquidità e simili non "
                           "sono mai una voce.", totale=importo(tot, r.currency),
                           quota=percentuale(az.copertura, 2)) + "</i>")

        es = self.service.sovrapposizioni()
        self.sov_model.set_rows(es.coppie if es is not None else [])
        self.sov_view.resizeColumnsToContents()
        testo = ("<i>" + tr("Sovrapposizione fra A e B = somma, società per società, del peso "
                            "minore fra i due fondi (0% nulla in comune, 100% stesso contenuto con "
                            "gli stessi pesi). «Quota di A presente in B» = peso in A delle "
                            "società che ci sono anche in B. Si confrontano solo ETF scomposti "
                            "(titoli detenuti usati come esposizione); una coppia è «parziale» "
                            "se uno dei due ha meno del 95% in società riconosciute."))
        if es is not None and es.esclusi:
            testo += " " + tr("Non confrontati: {elenco}.", elenco="; ".join(
                f"{escape(i)} ({escape(tr_testo(m))})" for i, m in sorted(es.esclusi.items())))
        self.sov_nota.setText(testo + "</i>")

    def _svuota_160(self) -> None:
        self.pesi_model.set_rows([])
        self.pesi_chart.set_data([])
        self.conc_model.set_rows([])
        self.conc_chart.set_data([])
        self.conc_top_chart.set_data([])
        self.sov_model.set_rows([])
        self.conc_nota.setText("")
        self.sov_nota.setText("")

    # ------------------------------------------------------------- interazione
    def _pesi_clic(self, i: int) -> None:
        righe = getattr(self, "_righe_pesi", [])
        if 0 <= i < len(righe):
            self.on_dettaglio_etf(righe[i]["isin"])

    def _pesi_da_tabella(self, indice) -> None:
        if not indice.isValid():
            return
        r = self.pesi_model.object_at(self.pesi_proxy.mapToSource(indice).row())
        if r is not None:
            self.on_dettaglio_etf(r["isin"])

    def _conc_top_clic(self, i: int) -> None:
        voci = getattr(self, "_conc_top", [])
        if 0 <= i < len(voci):
            self.mostra_contributi("aziende", voci[i][1])

    def _sov_confronta(self, indice) -> None:
        if not indice.isValid():
            return
        o = self.sov_model.object_at(self.sov_proxy.mapToSource(indice).row())
        if o is not None:
            self.on_confronta([o.etf_a, o.etf_b])
