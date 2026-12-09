"""Centro di controllo (scheda Dashboard) provato con la finestra vera, offscreen."""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import unittest
from datetime import date
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QApplication, QMessageBox
    QT = True
except Exception:                                  # pragma: no cover
    QT = False

if QT:
    from app.analytics.aggregation import analyse
    from app.gui.main_window import MainWindow
    from app.models.core import Portfolio, PortfolioPosition
    from app.service import AppService
    from tests.unit.test_cross_provider import snapshots_dei_sette


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestCentroDiControlloGUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        snaps = snapshots_dei_sette()
        pf = Portfolio([PortfolioPosition(i, 1000.0 * (n + 1)) for n, i in enumerate(snaps)])
        cls.res = analyse(pf, snaps, today=date(2026, 9, 13))
        svc = AppService.__new__(AppService)      # niente database, niente rete
        svc.portfolio, svc.snapshots, svc.reports, svc.last_result = pf, snaps, {}, cls.res
        cls.svc = svc
        cls.win = MainWindow(svc)
        cls.win._on_analysed(cls.res)

    @classmethod
    def tearDownClass(cls):
        cls.win._busy = False
        cls.win._closing = False

    def test_una_riga_di_stato_per_ogni_etf(self):
        self.assertEqual(self.win.ctl_model.rowCount(), len(self.res.etfs))

    def test_semaforo_e_avvisi_compilati(self):
        self.assertTrue(self.win.dash_banner.text())
        self.assertTrue(self.win.dash_alerts.toPlainText().strip())
        for k in ("stato_dati", "controllo", "avvisi", "first_country"):
            self.assertNotEqual(self.win.cards[k].value.text(), "-", k)

    def test_dati_mai_controllati_online_non_sono_verdi(self):
        # Le fixture non hanno un controllo online registrato: nessun ETF puo'
        # risultare "in ordine" senza che la fonte sia mai stata verificata.
        self.assertTrue(self.win.cards["stato_dati"].value.text().startswith("0 su"))

    def test_grafici_nascondibili(self):
        self.win.chk_charts.setChecked(False)
        self.assertFalse(self.win.dash_charts_box.isVisibleTo(self.win))
        self.win.chk_charts.setChecked(True)

    def test_chiusura_durante_un_aggiornamento_chiede_conferma(self):
        self.win._busy = True
        self.svc.request_cancel = mock.Mock()
        try:
            with mock.patch.object(self.win, "_conferma", return_value=False):
                ev = QCloseEvent()
                self.win.closeEvent(ev)
                self.assertFalse(ev.isAccepted())
                self.assertFalse(self.win._closing)
                self.svc.request_cancel.assert_not_called()
            with mock.patch.object(self.win, "_conferma", return_value=True):
                ev = QCloseEvent()
                self.win.closeEvent(ev)
                self.assertFalse(ev.isAccepted())       # chiude solo a lavoro finito
                self.assertTrue(self.win._closing)
                self.svc.request_cancel.assert_called_once()
        finally:
            self.win._busy = False
            self.win._closing = False


if __name__ == "__main__":
    unittest.main()
