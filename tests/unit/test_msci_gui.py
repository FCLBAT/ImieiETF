"""Verifica il timer reale e i controlli GUI senza effettuare richieste online."""
import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtWidgets import QApplication
    from app.gui.main_window import MainWindow
    from app.gui.workers import PublishedWorker
    QT = True
except ImportError:
    QT = False

from app.models.core import Portfolio, PortfolioPosition


@unittest.skipUnless(QT, 'Qt non disponibile')
class TestScheduledIndexUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.service = Mock(portfolio=Portfolio([PortfolioPosition('LU2903252349', 1000)]),
                            reports={}, snapshots={}, ripartizioni={})
        self.win = MainWindow(self.service)
        self.win.published_timer.stop()
        self.win.auto_published.blockSignals(True)
        self.win.auto_published.setChecked(True)
        self.service.published_updates_due.return_value = True

    def tearDown(self):
        self.win._busy = False
        self.win.close()

    def test_due_check_runs_but_not_while_offline_busy_or_disabled(self):
        with patch.object(self.win, '_start_published_update') as start:
            self.win._check_published_updates()
            start.assert_called_once()
            start.reset_mock()
            self.win._offline_mode = True
            self.win._check_published_updates()
            self.win._offline_mode = False
            self.win._busy = True
            self.win._check_published_updates()
            self.win._busy = False
            self.win.auto_published.setChecked(False)
            self.win._check_published_updates()
            start.assert_not_called()

    def test_not_due_does_not_schedule_network(self):
        self.service.published_updates_due.return_value = False
        with patch.object(self.win, '_start_published_update') as start:
            self.win.published_timer.timeout.emit()
            start.assert_not_called()

    def test_worker_passes_force_without_downloading_holdings(self):
        worker = PublishedWorker(self.service, force=True)
        worker.run()
        self.service.aggiorna_ripartizioni.assert_called_once_with(xtrackers_only=True, force=True)
        self.service.refresh_all.assert_not_called()

    def test_update_button_is_disabled_during_other_work(self):
        self.win._set_busy(True)
        self.assertFalse(self.win.refresh_published_button.isEnabled())
        self.win._set_busy(False)
        self.assertTrue(self.win.refresh_published_button.isEnabled())
