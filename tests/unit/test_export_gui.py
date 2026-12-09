"""Pulsanti "Esporta in CSV e XLSX" e "Produci report PDF" (1.3.0), con la finestra vera."""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
    QT = True
except Exception:                                  # pragma: no cover
    QT = False

if QT:
    from tests.unit.test_avvisi_guida_gui import _finestra


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestPulsantiExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        cls.win, cls.res = _finestra()
        # i lavori in background girano subito, nello stesso thread
        cls.win.pool = mock.Mock()
        cls.win.pool.start.side_effect = lambda w: w.run()

    @classmethod
    def tearDownClass(cls):
        cls.win._closing = True
        cls.win.hide()

    def test_pulsanti_nella_barra(self):
        testi = [a.text() for a in self.win.findChildren(type(self.win.act_export))]
        self.assertIn("Esporta in CSV e XLSX", testi)
        self.assertIn("Produci report PDF", testi)
        self.assertNotIn("Esporta", testi)
        self.assertEqual(self.win.act_export.shortcut().toString(), "Ctrl+E")
        self.assertEqual(self.win.act_pdf.shortcut().toString(), "Ctrl+P")

    def test_esporta_crea_cartella_con_excel_e_csv(self):
        base = tempfile.mkdtemp()
        with mock.patch.object(QFileDialog, "getExistingDirectory", return_value=base), \
                mock.patch.object(self.win, "_esito_file") as esito:
            self.win.on_export()
        esito.assert_called_once()
        cartella = Path(self.win._ultimo_export["cartella"])
        self.assertTrue(cartella.is_dir())
        self.assertTrue(list(cartella.glob("Analisi portafoglio *.xlsx")))
        self.assertTrue((cartella / "CSV" / "controllo.csv").exists())
        self.assertFalse(self.win._busy)
        self.assertTrue(self.win.act_export.isEnabled())

    def test_report_pdf(self):
        dest = Path(tempfile.mkdtemp()) / "report"
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(dest), "")), \
                mock.patch.object(self.win, "_esito_file") as esito:
            self.win.on_report_pdf()
        esito.assert_called_once()
        pdf = Path(str(dest) + ".pdf")
        self.assertTrue(pdf.exists())
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
        self.assertFalse(self.win._busy)

    def test_annullare_la_scelta_non_fa_nulla(self):
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")), \
                mock.patch.object(self.win, "_esito_file") as esito:
            self.win.on_report_pdf()
        esito.assert_not_called()

    def test_file_aperto_in_un_altro_programma(self):
        from app.gui.workers import _messaggio_file
        self.assertIn("aperto in un altro programma", _messaggio_file(PermissionError("x")))

    def test_senza_analisi_spiega_cosa_fare(self):
        salvato = self.win.result
        self.win.result = None
        try:
            with mock.patch.object(QMessageBox, "information") as info, \
                    mock.patch.object(QFileDialog, "getSaveFileName") as scelta:
                self.win.on_report_pdf()
            info.assert_called_once()
            scelta.assert_not_called()
        finally:
            self.win.result = salvato


if __name__ == "__main__":
    unittest.main()
