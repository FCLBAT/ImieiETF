"""Finestra "Imposta obiettivi" (dalla 1.5.0).

Tre livelli facoltativi, ciascuno con obiettivi che sommano a 100%:
tipi di investimento, aree geografiche della parte azionaria, singoli ETF.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QGridLayout, QGroupBox, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from app.analytics.aree import AREE
from app.analytics.obiettivi import ETICHETTE_TIPI, TIPI, TOLLERANZA_PREDEFINITA, problemi, pulisci
from app.gui.dialogs import italiano
from app.gui.testo_sicuro import semplice
from app.i18n import tr, tr_testo
from app.utils.formato import percentuale


class _Gruppo(QGroupBox):
    """Un livello di obiettivi: casella per attivarlo, una riga per voce, somma."""

    def __init__(self, titolo: str, voci: list[tuple[str, str]], valori: dict[str, float],
                 attuali: dict[str, float], spiegazione: str, parent=None):
        super().__init__(titolo, parent)
        v = QVBoxLayout(self)
        self.attivo = QCheckBox(tr("Usa questi obiettivi"))
        self.attivo.setChecked(bool(valori))
        v.addWidget(self.attivo)
        lab = QLabel(spiegazione)
        lab.setWordWrap(True)
        lab.setStyleSheet("color:#334155;")
        v.addWidget(lab)
        g = QGridLayout()
        g.addWidget(QLabel("<b>" + tr("Voce") + "</b>"), 0, 0)
        g.addWidget(QLabel("<b>" + tr("Oggi") + "</b>"), 0, 1)
        g.addWidget(QLabel("<b>" + tr("Obiettivo %") + "</b>"), 0, 2)
        self.spin: dict[str, QDoubleSpinBox] = {}
        self.attuali = attuali
        for i, (chiave, etichetta) in enumerate(voci, start=1):
            g.addWidget(QLabel(semplice(etichetta)), i, 0)
            g.addWidget(QLabel(percentuale(attuali.get(chiave, 0.0), 1)), i, 1)
            sb = QDoubleSpinBox()
            sb.setRange(0.0, 100.0)
            sb.setDecimals(1)
            sb.setSingleStep(1.0)
            sb.setSuffix(" %")
            sb.setValue(float(valori.get(chiave, 0.0)))
            sb.valueChanged.connect(self._somma)
            g.addWidget(sb, i, 2)
            self.spin[chiave] = sb
        v.addLayout(g)
        riga = QHBoxLayout()
        b = QPushButton(tr("Riempi con la situazione di oggi"))
        b.clicked.connect(self._da_oggi)
        riga.addWidget(b)
        riga.addStretch(1)
        self.totale = QLabel("")
        riga.addWidget(self.totale)
        v.addLayout(riga)
        self.attivo.toggled.connect(self._somma)
        self._somma()

    def _da_oggi(self) -> None:
        for k, sb in self.spin.items():
            sb.setValue(round(self.attuali.get(k, 0.0), 1))
        # arrotondamenti: la differenza va sulla voce piu' grande
        diff = 100.0 - sum(sb.value() for sb in self.spin.values())
        if self.spin and abs(diff) <= 1.0:
            maggiore = max(self.spin.values(), key=lambda s: s.value())
            maggiore.setValue(round(maggiore.value() + diff, 1))
        self.attivo.setChecked(True)

    def _somma(self) -> None:
        tot = sum(sb.value() for sb in self.spin.values())
        ok = abs(tot - 100.0) <= 0.5
        if not self.attivo.isChecked():
            self.totale.setText("<i>" + tr("non usati") + "</i>")
        else:
            colore = "#166534" if ok else "#b91c1c"
            somma = tr("Somma: {valore}", valore=percentuale(tot, 1))
            self.totale.setText(f"<b style='color:{colore}'>{somma}</b>")
        for sb in self.spin.values():
            sb.setEnabled(self.attivo.isChecked())

    def valori(self) -> dict[str, float]:
        if not self.attivo.isChecked():
            return {}
        return {k: sb.value() for k, sb in self.spin.items() if sb.value() > 0}


class ObiettiviDialog(QDialog):
    def __init__(self, service, esito_attuale=None, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle(tr("Imposta obiettivi del portafoglio"))
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 760, 760)
        ob = pulisci(service.portfolio.obiettivi or {})
        att: dict[str, dict[str, float]] = {"tipi": {}, "aree": {}, "etf": {}}
        if esito_attuale is not None:
            for c in esito_attuale.confronti:
                att[c.livello] = {v.chiave: v.pct_attuale for v in c.voci}
        # senza obiettivi, l'esito non contiene le voci attuali: si calcolano qui
        if not att["etf"]:
            tot = service.portfolio.total_amount
            att["etf"] = {p.isin.upper(): 100.0 * p.amount / tot if tot else 0.0
                          for p in service.portfolio.positions}
        if (not att["tipi"] or not att["aree"]) and service.last_result is not None:
            # obiettivi provvisori, solo per farsi dare le quote di oggi
            salvati = service.portfolio.obiettivi
            prova = dict(ob)
            prova.setdefault("tipi", {"azioni": 100.0})
            prova.setdefault("aree", {AREE[0]: 100.0})
            try:
                service.portfolio.obiettivi = prova
                e = service.esito_obiettivi(0.0)
                for c in e.confronti:
                    if not att.get(c.livello):
                        att[c.livello] = {v.chiave: v.pct_attuale for v in c.voci}
            except Exception:                         # noqa: BLE001
                pass
            finally:
                service.portfolio.obiettivi = salvati

        v = QVBoxLayout(self)
        intro = QLabel(tr(
            "<b>Come vorresti il portafoglio?</b> Scegli uno o più livelli; in ciascuno gli "
            "obiettivi devono sommare a 100%. Il programma mostra gli scostamenti e i conti per "
            "riallinearlo: <i>non è un consiglio di investimento</i>."))
        intro.setWordWrap(True)
        v.addWidget(intro)
        area = QScrollArea()
        area.setWidgetResizable(True)
        interno = QWidget()
        iv = QVBoxLayout(interno)
        self.g_tipi = _Gruppo(
            tr("Tipi di investimento (sul totale)"),
            [(k, tr_testo(ETICHETTE_TIPI[k])) for k in TIPI],
            ob.get("tipi", {}), att["tipi"],
            tr("Quota di azioni, obbligazioni e altro (materie prime, ETF non classificati) "
               "sul valore totale del portafoglio."))
        iv.addWidget(self.g_tipi)
        self.g_aree = _Gruppo(
            tr("Aree geografiche (sulla parte azionaria)"), [(a, tr_testo(a)) for a in AREE],
            ob.get("aree", {}), att["aree"],
            tr("Quota di ogni area sulla parte azionaria di cui si conosce il paese, dal paese "
               "delle aziende (scheda Paesi > Aree e mercati)."))
        iv.addWidget(self.g_aree)
        nomi = service.nomi_etf()
        self.g_etf = _Gruppo(
            tr("Singoli ETF (sul totale)"),
            [(p.isin.upper(), f"{nomi.get(p.isin.upper(), p.isin)} ({p.isin.upper()})")
             for p in service.portfolio.positions],
            ob.get("etf", {}), att["etf"],
            tr("Quota di ogni ETF sul totale: è il livello su cui si agisce davvero, comprando "
               "o vendendo quote."))
        iv.addWidget(self.g_etf)
        iv.addStretch(1)
        area.setWidget(interno)
        v.addWidget(area, 1)
        riga = QHBoxLayout()
        riga.addWidget(QLabel(tr("Tolleranza (punti percentuali oltre i quali una voce è "
                                 "segnalata):")))
        self.tolleranza = QDoubleSpinBox()
        self.tolleranza.setRange(0.0, 50.0)
        self.tolleranza.setDecimals(1)
        self.tolleranza.setValue(float(ob.get("tolleranza", TOLLERANZA_PREDEFINITA)))
        riga.addWidget(self.tolleranza)
        riga.addStretch(1)
        v.addLayout(riga)
        bottoni = italiano(QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                            | QDialogButtonBox.StandardButton.Cancel))
        self.btn_cancella = bottoni.addButton(tr("Togli tutti gli obiettivi"),
                                              QDialogButtonBox.ButtonRole.ResetRole)
        self.btn_cancella.clicked.connect(self._togli)
        bottoni.accepted.connect(self._accetta)
        bottoni.rejected.connect(self.reject)
        v.addWidget(bottoni)

    def obiettivi(self) -> dict:
        out = {}
        for chiave, g in (("tipi", self.g_tipi), ("aree", self.g_aree), ("etf", self.g_etf)):
            val = g.valori()
            if val:
                out[chiave] = val
        if out:
            out["tolleranza"] = self.tolleranza.value()
        return out

    def _togli(self) -> None:
        for g in (self.g_tipi, self.g_aree, self.g_etf):
            g.attivo.setChecked(False)

    def _accetta(self) -> None:
        ob = self.obiettivi()
        errori = problemi(pulisci(ob))
        if errori:
            QMessageBox.warning(self, tr("Obiettivi da correggere"),
                                "\n".join(tr_testo(e) for e in errori))
            return
        errori = self.service.imposta_obiettivi(ob)
        if errori:
            QMessageBox.warning(self, tr("Obiettivi da correggere"),
                                "\n".join(tr_testo(e) for e in errori))
            return
        if not ob:
            self.service.portfolio.obiettivi = {}
        self.accept()
