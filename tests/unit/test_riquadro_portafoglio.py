"""Versione 1.3.2: riquadro Portafoglio piu' alto e allargabile trascinando la barra."""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QT = True
except Exception:                                  # pragma: no cover
    QT = False


class _ImpostazioniFinte:
    """Sostituisce QSettings: i test non devono toccare il registro di Windows."""
    valori: dict = {}

    def __init__(self, *a, **k):
        pass

    def value(self, chiave, predefinito=None, type=None):  # noqa: A002
        v = self.valori.get(chiave, predefinito)
        if type is bool and isinstance(v, str):
            return v.lower() == "true"
        return v

    def setValue(self, chiave, valore):  # noqa: N802
        self.valori[chiave] = valore

    def contains(self, chiave):
        return chiave in self.valori


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestRiquadroPortafoglio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        _ImpostazioniFinte.valori = {}
        # Dalla 1.6.0 la finestra legge le impostazioni da qsettings().
        self.patch = mock.patch("app.gui.main_window.qsettings", _ImpostazioniFinte)
        self.patch.start()
        from tests.unit.test_avvisi_guida_gui import _finestra
        self.win, self.res = _finestra()
        self.win.resize(1440, 900)
        for _ in range(3):
            self.app.processEvents()

    def tearDown(self):
        self.patch.stop()
        self.win._closing = True
        self.win.hide()

    def _altezza(self):
        return self.win.divisore.sizes()[0]

    def test_barra_visibile_con_suggerimento(self):
        from app.gui.main_window import ManigliaPortafoglio
        maniglia = self.win.divisore.handle(1)
        self.assertIsInstance(maniglia, ManigliaPortafoglio)
        self.assertGreaterEqual(self.win.divisore.handleWidth(), 12)
        self.assertIn("Trascina", maniglia.toolTip())
        self.assertFalse(self.win.divisore.childrenCollapsible())

    def test_all_apertura_mostra_almeno_otto_righe(self):
        v = self.win.pf_view
        riga = v.verticalHeader().defaultSectionSize()
        visibili = (v.viewport().height()) / riga
        self.assertGreaterEqual(visibili, 7.9, f"righe visibili: {visibili:.1f}")
        self.assertGreater(self._altezza(), 200)

    def test_si_allarga_trascinando_la_barra(self):
        prima = self._altezza()
        maniglia = self.win.divisore.handle(1)
        centro = maniglia.rect().center()
        QTest.mousePress(maniglia, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, centro)
        QTest.mouseMove(maniglia, centro + QPoint(0, 150))
        QTest.mouseRelease(maniglia, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                           centro + QPoint(0, 150))
        self.app.processEvents()
        self.assertGreater(self._altezza(), prima + 100)

    def test_limiti_e_doppio_clic(self):
        d = self.win.divisore
        tot = sum(d.sizes())
        d.imposta_altezza(10)
        self.assertEqual(self._altezza(), d.MINIMO_TABELLA)
        d.imposta_altezza(10_000)
        self.assertEqual(self._altezza(), tot - d.MINIMO_SCHEDE)
        d.imposta_altezza(d.misura_iniziale())
        iniziale = self._altezza()
        d.alterna()
        self.assertGreater(self._altezza(), tot * 0.6)
        d.alterna()
        self.assertEqual(self._altezza(), iniziale)

    def test_doppio_clic_sulla_barra(self):
        prima = self._altezza()
        maniglia = self.win.divisore.handle(1)
        QTest.mouseDClick(maniglia, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertGreater(self._altezza(), prima)

    def test_l_altezza_scelta_si_ritrova_alla_riapertura(self):
        from app.gui.main_window import DivisorePortafoglio
        self.win.divisore.imposta_altezza(420)
        with mock.patch.object(QApplication, "platformName", return_value="windows"):
            self.win._salva_misure_portafoglio()
        self.assertEqual(_ImpostazioniFinte.valori[DivisorePortafoglio.CHIAVE], 420)
        from tests.unit.test_avvisi_guida_gui import _finestra
        win2, _ = _finestra()
        win2.resize(1440, 900)
        for _ in range(3):
            self.app.processEvents()
        self.assertEqual(win2.divisore.sizes()[0], 420)
        win2._closing = True
        win2.hide()

    def test_le_prove_automatiche_non_salvano(self):
        from app.gui.main_window import DivisorePortafoglio
        self.win._salva_misure_portafoglio()          # piattaforma offscreen
        self.assertNotIn(DivisorePortafoglio.CHIAVE, _ImpostazioniFinte.valori)

    def test_impostazioni_senza_versioni_storiche(self):
        from app.gui.dialogs import SettingsDialog, _PERSISTED
        self.assertNotIn("cache/versions", [k for k, *_ in _PERSISTED])
        dlg = SettingsDialog(self.win)
        self.assertFalse(hasattr(dlg, "versions"))
        dlg.close()


if __name__ == "__main__":
    unittest.main()
