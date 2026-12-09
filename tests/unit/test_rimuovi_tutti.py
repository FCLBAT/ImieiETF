"""Versione 1.3.1: "Rimuovi tutti" e rimozione di piu' ETF selezionati insieme."""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QItemSelectionModel
    from PySide6.QtWidgets import QApplication, QMessageBox
    QT = True
except Exception:                                  # pragma: no cover
    QT = False


class TestServizioRimuoviTutti(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.environ["ETFPA_DATA_DIR"] = self.dir
        from app.service import AppService
        self.svc = AppService()
        for isin, imp in (("IE00B4L5Y983", 1000.0), ("IE00B5BMR087", 2500.5),
                          ("IE000BI8OT95", 300.0)):
            self.svc.add_position(isin, imp)

    def tearDown(self):
        self.svc.close()

    def test_svuota_e_salva_una_copia(self):
        copia = self.svc.remove_all()
        self.assertEqual(self.svc.portfolio.positions, [])
        self.assertEqual(self.svc.snapshots, {})
        self.assertIsNone(self.svc.last_result)
        self.assertTrue(copia.exists())
        self.assertTrue(copia.name.startswith("portafoglio prima della rimozione "))
        dati = json.loads(copia.read_text(encoding="utf-8"))
        self.assertEqual([(p["isin"], p["amount"]) for p in dati["positions"]],
                         [("IE00B4L5Y983", 1000.0), ("IE00B5BMR087", 2500.5),
                          ("IE000BI8OT95", 300.0)])

    def test_la_copia_si_riapre_con_carica_portafoglio(self):
        copia = self.svc.remove_all()
        self.svc.load_portfolio(copia)
        self.assertEqual(len(self.svc.portfolio.positions), 3)

    def test_portafoglio_vuoto_nessuna_copia(self):
        self.svc.remove_all()
        self.assertIsNone(self.svc.remove_all())


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestPulsanteRimuoviTutti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from tests.unit.test_avvisi_guida_gui import _finestra
        self.win, self.res = _finestra()

    def tearDown(self):
        self.win._closing = True
        self.win.hide()

    def test_pulsante_nella_barra(self):
        self.assertEqual(self.win.act_del_all.text(), "Rimuovi tutti")
        self.assertEqual(self.win.act_del_all.shortcut().toString(), "Ctrl+Shift+Del")

    def test_senza_conferma_non_toglie_nulla(self):
        n = len(self.win.service.portfolio.positions)
        with mock.patch.object(self.win, "_conferma", return_value=False):
            self.win.on_remove_all()
        self.assertEqual(len(self.win.service.portfolio.positions), n)
        self.assertIsNotNone(self.win.result)

    def test_con_conferma_svuota_tutto(self):
        n = len(self.win.service.portfolio.positions)
        with mock.patch.object(self.win, "_conferma", return_value=True):
            self.win.on_remove_all()
        self.assertEqual(self.win.service.portfolio.positions, [])
        self.assertEqual(self.win.pf_model.rowCount(), 0)
        self.assertIsNone(self.win.result)
        self.assertEqual(self.win.cards["value"].value.text(), "-")
        self.assertIn(f"Rimossi tutti i {n} ETF", self.win.status.currentMessage())
        from app.config import ensure_dirs
        copie = list(ensure_dirs()["portfolios"].glob("portafoglio prima della rimozione *.json"))
        self.assertEqual(len(copie), 1)

    def test_portafoglio_gia_vuoto(self):
        with mock.patch.object(self.win, "_conferma", return_value=True):
            self.win.on_remove_all()
        with mock.patch.object(QMessageBox, "information") as info, \
                mock.patch.object(self.win, "_conferma") as conferma:
            self.win.on_remove_all()
        info.assert_called_once()
        conferma.assert_not_called()

    def test_rimozione_di_piu_etf_selezionati(self):
        n = len(self.win.service.portfolio.positions)
        sel = self.win.pf_view.selectionModel()
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        da_togliere = [self.win.pf_model.object_at(r)[0] for r in (0, 2)]
        sel.select(self.win._indice_vista_pf(0), flags)
        sel.select(self.win._indice_vista_pf(2), flags)
        with mock.patch.object(self.win, "_conferma", return_value=True) as conferma, \
                mock.patch.object(self.win, "on_analyse") as analizza:
            self.win.on_remove()
        conferma.assert_called_once()
        analizza.assert_called_once()
        rimasti = [p.isin for p in self.win.service.portfolio.positions]
        self.assertEqual(len(rimasti), n - 2)
        for isin in da_togliere:
            self.assertNotIn(isin, rimasti)

    def test_un_solo_etf_senza_domanda(self):
        self.win.pf_view.setCurrentIndex(self.win._indice_vista_pf(0))
        with mock.patch.object(self.win, "_conferma") as conferma, \
                mock.patch.object(self.win, "on_analyse"):
            self.win.on_remove()
        conferma.assert_not_called()


if __name__ == "__main__":
    unittest.main()
