"""1.6.2: pulsantino «?» accanto al nome dell'ETF e pulsante «Modifica»."""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt                     # noqa: E402
from PySide6.QtTest import QTest                  # noqa: E402

from tests.unit.test_gui_1_6_0 import TestInterfaccia160 as _Base, _attendi  # noqa: E402


class TestPulsanteDettagli(_Base):
    def _pulsante(self, riga: int):
        indice = self.win.pf_proxy.index(riga, 1)
        r = self.win._collegamento_nome.rettangolo_pulsante(indice)
        self.assertIsNotNone(r)
        return indice, r

    def test_il_pulsante_sta_a_sinistra_del_nome_senza_sovrapporsi(self):
        indice, r = self._pulsante(0)
        testo = self.win._collegamento_nome.rettangolo_testo(indice)
        cella = self.win.pf_view.visualRect(indice)
        self.assertTrue(cella.contains(r))
        self.assertLess(r.right(), testo.left())
        self.assertGreaterEqual(r.width(), 12)

    def test_clic_sul_pulsante_apre_il_dettaglio_giusto(self):
        _indice, r = self._pulsante(2)
        QTest.mouseClick(self.win.pf_view.viewport(), Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, r.center())
        isin = self._isin_vista(2)
        self.assertTrue(_attendi(self.app, lambda: isin in self.win._dettagli))
        self.assertEqual(len(self.win._dettagli), 1)

    def test_ctrl_clic_sul_pulsante_non_apre(self):
        _indice, r = self._pulsante(1)
        QTest.mouseClick(self.win.pf_view.viewport(), Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.ControlModifier, r.center())
        _attendi(self.app, lambda: False, 0.3)
        self.assertEqual(self.win._dettagli, {})

    def test_il_pulsante_e_disegnato(self):
        from app.gui import tema
        from PySide6.QtGui import QColor
        _indice, r = self._pulsante(0)
        img = self.win.pf_view.viewport().grab().toImage()
        k = img.devicePixelRatio()
        blu = QColor(tema.ACCENTO)
        trovati = sum(1 for x in range(r.left(), r.right() + 1)
                      for y in range(r.top(), r.bottom() + 1)
                      if img.pixelColor(int(x * k), int(y * k)) == blu)
        self.assertGreater(trovati, 30)

    def test_pulsante_modifica_presente(self):
        self.assertEqual(self.win.act_modifica.text(), "Modifica")
        self.assertIn(self.win.act_modifica, self.win.barre_azioni[0].actions())


class TestModificaPosizione(unittest.TestCase):
    def setUp(self):
        from app.models.core import Portfolio, PortfolioPosition
        from app.service import AppService

        class _Finto:
            def cached(self, isin):
                return None
        self.svc = AppService.__new__(AppService)
        self.svc.portfolio = Portfolio([PortfolioPosition("IE00B4L5Y983", 1000.0),
                                        PortfolioPosition("IE00B5BMR087", 2000.0, quote=10.0)])
        self.svc.last_result = object()
        self.svc.snapshots, self.svc.reports, self.svc.ripartizioni = {"IE00B4L5Y983": 1}, {}, {}
        self.svc.published_updater = _Finto()
        self.svc._carica_profilo = lambda isin: None

    def test_importo(self):
        self.svc.modifica_posizione("IE00B4L5Y983", importo=1500.0)
        p = self.svc.portfolio.positions[0]
        self.assertEqual((p.amount, p.quote), (1500.0, None))
        self.assertIsNone(self.svc.last_result)

    def test_da_quote_a_euro_e_viceversa(self):
        self.svc.modifica_posizione("IE00B5BMR087", importo=300.0)
        p = self.svc.portfolio.positions[1]
        self.assertEqual((p.amount, p.quote), (300.0, None))
        self.svc.modifica_posizione("IE00B4L5Y983", quote=7.0)
        p = self.svc.portfolio.positions[0]
        self.assertEqual((p.amount, p.quote), (1000.0, 7.0))     # importo: l'ultimo noto

    def test_hint_si_mette_e_si_toglie(self):
        self.svc.modifica_posizione("IE00B4L5Y983", importo=1000.0, hint="smh")
        self.assertEqual(self.svc.portfolio.positions[0].provider_hint, "smh")
        self.svc.modifica_posizione("IE00B4L5Y983", importo=1000.0, hint=None)
        self.assertIsNone(self.svc.portfolio.positions[0].provider_hint)

    def test_cambio_isin_resta_nella_stessa_riga(self):
        fine = self.svc.modifica_posizione("IE00B4L5Y983", nuovo_isin="ie00bk5bqt80",
                                           importo=1200.0)
        self.assertEqual(fine, "IE00BK5BQT80")
        self.assertEqual([p.isin for p in self.svc.portfolio.positions],
                         ["IE00BK5BQT80", "IE00B5BMR087"])
        self.assertEqual(self.svc.portfolio.positions[0].amount, 1200.0)
        self.assertNotIn("IE00B4L5Y983", self.svc.snapshots)

    def test_errori(self):
        with self.assertRaises(ValueError):
            self.svc.modifica_posizione("IE00B4L5Y983", nuovo_isin="IE00B5BMR087", importo=1.0)
        with self.assertRaises(ValueError):
            self.svc.modifica_posizione("IE00B4L5Y983", importo=-1.0)
        with self.assertRaises(ValueError):
            self.svc.modifica_posizione("IE00B4L5Y983", quote=0.0)
        with self.assertRaises(KeyError):
            self.svc.modifica_posizione("LU0000000000", importo=1.0)
        self.assertEqual([p.isin for p in self.svc.portfolio.positions],
                         ["IE00B4L5Y983", "IE00B5BMR087"])


del _Base
