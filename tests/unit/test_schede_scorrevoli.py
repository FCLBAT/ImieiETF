"""Schede che scorrono con la rotella ed espandibili (segnalazione del 22/11/2026).

Prima, con il riquadro delle schede basso, la scheda Settori mostrava 6 barre su
11 e nessuna tabella, senza modo di scorrere. Finestra vera, offscreen.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication, QScrollArea
    QT = True
except Exception:                                    # pragma: no cover
    QT = False


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestSchedeScorrevoli(unittest.TestCase):
    def setUp(self):
        from app.database.store import Store
        from app.gui.main_window import MainWindow
        from app.models.core import ETFMetadata, Portfolio, PortfolioPosition
        from app.service import AppService
        from tests.unit.test_cross_provider import snapshots_dei_sette
        from tests.unit.test_rimozione_e_etp import _HttpConta
        self.app = QApplication.instance() or QApplication([])
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        os.environ["ETFPA_DATA_DIR"] = self._tmp.name
        self.st = Store(Path(self._tmp.name) / "s.db")
        snaps = snapshots_dei_sette()
        for n, (isin, snap) in enumerate(snaps.items()):
            self.st.save_metadata(ETFMetadata(isin=isin, name=f"ETF {n}", provider="iShares / BlackRock",
                                              provider_key=str(n), aggiornato_il=datetime.now()))
            snap.download_timestamp = datetime(2026, 11, 20, 9, 0)
            self.st.save_snapshot(snap)
        self.svc = AppService(store=self.st, http=_HttpConta())
        self.svc.set_portfolio(Portfolio([PortfolioPosition(i, 1000.0) for i in snaps]))
        self.svc.refresh_all(offline=True)
        self.win = MainWindow(self.svc)
        self.win.resize(1400, 800)
        self.win.show()
        self.win._on_analysed(self.svc.analyse())
        self.app.processEvents()

    def tearDown(self):
        QThreadPool.globalInstance().waitForDone(5000)
        self.win._busy = False
        self.win.close()
        self.win.deleteLater()
        self.app.processEvents()
        self.svc.close()
        self._tmp.cleanup()

    def _scheda(self, titolo):
        for i in range(self.win.tabs.count()):
            if self.win.tabs.tabText(i) == titolo:
                self.win.tabs.setCurrentIndex(i)
                self.app.processEvents()
                return self.win.tabs.currentWidget()
        self.fail(titolo)

    def test_ogni_scheda_scorre(self):
        for i in range(self.win.tabs.count()):
            pagina = self.win.tabs.widget(i)
            scorre = isinstance(pagina, QScrollArea) or pagina.findChild(QScrollArea) is not None
            self.assertTrue(scorre, self.win.tabs.tabText(i))

    def test_settori_tutte_le_barre_e_barra_di_scorrimento(self):
        self.win.divisore.imposta_altezza(10_000)          # riquadro delle schede al minimo
        area = self._scheda("Settori")
        self.app.processEvents()
        grafico = self.win.sect_chart
        self.assertGreater(len(grafico.etichette()), 6)
        # il grafico non e' mai piu' basso di quanto serve per tutte le barre
        self.assertGreaterEqual(grafico.height(), grafico.altezza_naturale())
        self.assertGreaterEqual(self.win.sect_view.height(), 200)   # tabella non schiacciata
        self.assertGreater(area.verticalScrollBar().maximum(), 0)   # si scorre con la rotella

    def test_espandi_e_riduci(self):
        self.assertTrue(self.win.pf_box.isVisible())
        self.assertEqual(self.win.btn_espandi.text(), "Espandi schede")
        self.win.alterna_schede_espanse()
        self.assertFalse(self.win.pf_box.isVisible())
        self.assertEqual(self.win.btn_espandi.text(), "Riduci schede")
        # "Mostra l'ETF nel portafoglio" (finestra degli avvisi) riporta la tabella
        isin = self.svc.portfolio.positions[0].isin
        self.win._mostra_etf_nel_portafoglio(isin)
        self.assertTrue(self.win.pf_box.isVisible())
        self.assertEqual(self.win.btn_espandi.text(), "Espandi schede")

    def test_i_riquadri_della_dashboard_aprono_la_scheda_giusta(self):
        self.win._vai_alla_scheda(self.win.costi_page)
        self.assertEqual(self.win.tabs.tabText(self.win.tabs.currentIndex()), "Costi e fattori")
        self.win._vai_alla_scheda(self.win.bond_page)
        self.assertEqual(self.win.tabs.tabText(self.win.tabs.currentIndex()), "Obbligazioni")


if __name__ == "__main__":
    unittest.main()
