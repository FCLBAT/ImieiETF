"""Pulsante "Interrompi" della 1.7.0: un aggiornamento lungo si ferma.

La finestra e' quella vera (offscreen) con le posizioni dei file veri dei
sette emittenti in un database temporaneo. Il client HTTP finto trattiene la
prima richiesta finche' il test non l'ha interrotta, poi fallisce come un sito
irraggiungibile: nessuna rete.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication
    QT = True
except Exception:                                  # pragma: no cover
    QT = False


class _HttpLento:
    """Trattiene ogni richiesta finche' `via` non e' impostato, poi fallisce."""

    def __init__(self):
        from app.networking.http import RateLimiter
        self.limiter = RateLimiter(0.0)
        self.via = threading.Event()
        self.richieste = 0

    def request(self, *a, **k):
        from app.networking.http import HttpError
        self.richieste += 1
        self.via.wait(10)
        raise HttpError("rete disabilitata nei test")

    get = post = request

    def close(self):
        pass


def _attendi(app, condizione, secondi: float = 20.0) -> bool:
    fine = time.time() + secondi
    while time.time() < fine:
        QThreadPool.globalInstance().waitForDone(50)
        app.processEvents()
        if condizione():
            return True
    return False


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestGraficoConAltri(unittest.TestCase):
    def test_scala_segue_le_voci_vere(self):
        from app.gui.charts import scala_barre
        voci = [("Apple", 40.0, 4.0), ("Microsoft", 30.0, 3.0), ("Altri (3000)", 700.0, 70.0)]
        vmax, tagliate = scala_barre(voci)
        self.assertTrue(tagliate)
        self.assertAlmostEqual(vmax, 46.0)
        # senza barre riassuntive dominanti la scala e' quella di sempre
        self.assertEqual(scala_barre(voci[:2]), (40.0, False))
        self.assertEqual(scala_barre([("Altri (3)", 50.0, 5.0), ("Apple", 40.0, 4.0)]),
                         (50.0, False))
        self.assertEqual(scala_barre([("Altri (3)", 50.0, 5.0)]), (50.0, False))

    def test_disegno_con_barra_interrotta(self):
        from app.gui.charts import HBarChart
        QApplication.instance() or QApplication([])
        g = HBarChart()
        g.resize(700, 200)
        g.set_data([("Apple", 40.0, 4.0), ("Altri (3000)", 700.0, 70.0)], "EUR", "prova")
        img = g.grab().toImage()
        self.assertFalse(img.isNull())
        self.assertEqual(g.valori(), [40.0, 700.0])         # i numeri restano quelli veri


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestInterrompiAggiornamento(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls._tmp = tempfile.TemporaryDirectory()
        os.environ["ETFPA_DATA_DIR"] = cls._tmp.name
        from app.database.store import Store
        from app.gui.main_window import MainWindow
        from app.models.core import ETFMetadata, Portfolio, PortfolioPosition
        from app.service import AppService
        from tests.unit.test_cross_provider import snapshots_dei_sette
        cls.snaps = snapshots_dei_sette()
        cls.st = Store(Path(cls._tmp.name) / "s.db")
        for n, (isin, snap) in enumerate(cls.snaps.items()):
            cls.st.save_metadata(ETFMetadata(isin=isin, name=f"ETF di prova {n}",
                                             provider="iShares / BlackRock",
                                             provider_key=str(n), asset_class="Equity",
                                             ticker=f"T{n}", replication=snap.replication,
                                             aggiornato_il=datetime.now()))
            snap.download_timestamp = datetime(2026, 11, 20, 9, 0)
            cls.st.save_snapshot(snap)
        cls.http = _HttpLento()
        cls.svc = AppService(store=cls.st, http=cls.http)
        cls.svc.set_portfolio(Portfolio([PortfolioPosition(i, 1000.0 * (k + 1))
                                         for k, i in enumerate(cls.snaps)]))
        cls.win = MainWindow(cls.svc)
        cls.win.auto_published.setChecked(False)
        cls.win.resize(1280, 800)
        cls.win.show()
        cls.app.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.http.via.set()
        QThreadPool.globalInstance().waitForDone(5000)
        cls.win._closing = True
        cls.win.hide()
        cls.svc.close()
        cls.st.close()
        from tests import DATI_DI_PROVA
        os.environ["ETFPA_DATA_DIR"] = DATI_DI_PROVA   # mai i dati veri dell'utente

    def test_pulsante_nascosto_a_riposo(self):
        self.assertTrue(self.win.btn_interrompi.isHidden())
        self.assertFalse(self.win.act_interrompi.isEnabled())
        self.assertEqual(self.win.act_interrompi.shortcut().toString(), "Esc")
        # senza aggiornamento in corso non fa nulla
        self.svc._cancel.clear()
        self.win.on_interrompi()
        self.assertFalse(self.svc.cancel_requested)

    def test_interrompi_ferma_e_poi_analizza(self):
        win, http = self.win, self.http
        http.via.clear()
        http.richieste = 0
        n = len(self.svc.portfolio.positions)
        risultati = []
        win.on_refresh(force=True)
        # subito, prima ancora che il lavoro in background abbia scaricato qualcosa
        self.assertFalse(win.btn_interrompi.isHidden())
        self.assertTrue(win.btn_interrompi.isEnabled())
        self.assertTrue(win.act_interrompi.isEnabled())
        win.act_interrompi.trigger()                    # come il tasto Esc
        self.assertFalse(win.btn_interrompi.isEnabled())
        self.assertEqual(win.btn_interrompi.text(), "Interruzione...")
        self.assertIn("Interruzione", win.status.currentMessage())
        # il download in corso riprende (e fallisce): l'aggiornamento si ferma
        self.assertTrue(_attendi(self.app, lambda: http.richieste > 0, 10))
        http.via.set()
        self.assertTrue(_attendi(self.app, lambda: not win._busy and
                                 self.svc.last_result is not None))
        risultati.append(self.svc.last_result)
        # si e' fermato ben prima di scaricare tutti gli ETF...
        self.assertLess(http.richieste, 50)
        # ...il pulsante sparisce e l'analisi usa i dati gia' salvati
        self.assertTrue(win.btn_interrompi.isHidden())
        self.assertFalse(win.act_interrompi.isEnabled())
        self.assertFalse(win._interruzione_chiesta)
        self.assertEqual(len(risultati[0].etfs), n)
        self.assertGreater(risultati[0].analysed_value, 0)

    def test_simulatore_si_chiude_solo_a_calcolo_finito(self):
        from app.gui.simulatore_dialog import SimulatoreDialog
        d = SimulatoreDialog(self.svc, QThreadPool.globalInstance(), self.win)
        d.show()
        d._in_corso = True                      # come durante il calcolo
        d.reject()
        self.assertTrue(d.isVisible())
        self.assertFalse(d.btn_simula.isEnabled())
        self.assertIn("si chiude appena finisce", d.stato.text())
        d._fallito("rete disabilitata")        # fine del calcolo: nessun messaggio, si chiude
        self.assertFalse(d.isVisible())
        self.assertEqual(d.result(), SimulatoreDialog.DialogCode.Rejected)
        d.deleteLater()
        # senza calcolo in corso si chiude subito
        d2 = SimulatoreDialog(self.svc, QThreadPool.globalInstance(), self.win)
        d2.show()
        d2.reject()
        self.assertFalse(d2.isVisible())
        d2.deleteLater()

    def test_import_broker_ok_solo_con_righe_spuntate(self):
        from app.gui.importa_broker_dialog import ImportaBrokerDialog
        isin = next(iter(self.snaps))
        with tempfile.TemporaryDirectory() as cartella:
            f = Path(cartella) / "broker.csv"
            f.write_text("ISIN;Descrizione;Quantita;Controvalore\n"
                         f"{isin};iShares Core MSCI World UCITS ETF;10;1.234,56\n",
                         encoding="utf-8")
            d = ImportaBrokerDialog(self.svc, self.win)
            self.assertFalse(d.btn_ok.isEnabled())          # nessun file ancora
            self.assertTrue(d.carica(str(f)))
            self.assertTrue(d.btn_ok.isEnabled())
            d._seleziona(False)
            self.assertFalse(d.btn_ok.isEnabled())
            d._seleziona(True)
            self.assertTrue(d.btn_ok.isEnabled())
            d.deleteLater()

    def test_aggiornamento_offline_senza_pulsante(self):
        win = self.win
        win.on_refresh(offline=True)
        self.assertTrue(win.btn_interrompi.isHidden())
        self.assertFalse(win.act_interrompi.isEnabled())
        self.assertTrue(_attendi(self.app, lambda: not win._busy))
        win._offline_mode = False


if __name__ == "__main__":
    unittest.main()
