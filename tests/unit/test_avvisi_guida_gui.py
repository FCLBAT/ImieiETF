"""Riquadro Avvisi cliccabile, scheda degli avvisi e Guida (1.2.1), con la finestra vera.

Girano con QT_QPA_PLATFORM=offscreen: nessuna finestra compare sullo schermo.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import re
import unittest
from datetime import date
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import Qt, QUrl
    from PySide6.QtGui import QTextDocument
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLabel
    QT = True
except Exception:                                  # pragma: no cover
    QT = False

if QT:
    from app.analytics.aggregation import analyse
    from app.analytics.controllo import Avviso, Priorita
    from app.gui.dialogs import (
        AddETFDialog, AvvisiDialog, CompanyDetailDialog, GuidaDialog, guida_path,
    )
    from app.gui.main_window import MainWindow
    from app.models.core import Portfolio, PortfolioPosition
    from app.service import AppService
    from tests.unit.test_cross_provider import snapshots_dei_sette


def _finestra():
    """Finestra vera su dati reali (fixture dei sette emittenti), senza rete ne' database."""
    snaps = snapshots_dei_sette()
    pf = Portfolio([PortfolioPosition(i, 1000.0 * (n + 1)) for n, i in enumerate(snaps)])
    res = analyse(pf, snaps, today=date(2026, 9, 13))
    svc = AppService.__new__(AppService)
    svc.portfolio, svc.snapshots, svc.reports, svc.last_result = pf, snaps, {}, res
    svc.ripartizioni = {}
    win = MainWindow(svc)
    win.show()
    win._on_analysed(res)
    return win, res


def _avvisi_di_prova(isin):
    return [
        Avviso(Priorita.CRITICO, "A critico", "Dettaglio del critico", isin,
               azione="Fai questo", categoria="Fonte non disponibile"),
        Avviso(Priorita.ALTO, "B alto", "Dettaglio alto", None, azione="Aggiorna",
               categoria="Collegamento"),
        Avviso(Priorita.MEDIO, "C medio", "Dettaglio medio", isin, azione="Niente",
               categoria="ETF escluso"),
        Avviso(Priorita.INFO, "D info", "Dettaglio info", None, azione="Niente",
               categoria="Freschezza dei dati"),
    ]


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestRiquadroAvvisi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.win, cls.res = _finestra()

    @classmethod
    def tearDownClass(cls):
        cls.win._closing = True
        cls.win.hide()

    def tearDown(self):
        if self.win.avvisi_dialog is not None:
            self.win.avvisi_dialog.close()

    def test_il_riquadro_e_cliccabile_e_apre_la_scheda(self):
        card = self.win.cards["avvisi"]
        self.assertEqual(card.cursor().shape(), Qt.CursorShape.PointingHandCursor)
        self.assertIn("clicca", card.sub.text())
        QTest.mouseClick(card, Qt.MouseButton.LeftButton)
        dlg = self.win.avvisi_dialog
        self.assertIsNotNone(dlg)
        self.assertTrue(dlg.isVisible())
        n = len(self.win._ultimo_controllo.avvisi)
        self.assertGreater(n, 0)
        self.assertEqual(dlg.righe_visibili, n)
        self.assertEqual(card.value.text(), str(n))
        self.assertIn(f"{n} avvis", dlg.intestazione.text())

    def test_tasto_invio_sul_riquadro(self):
        card = self.win.cards["avvisi"]
        card.setFocus()
        QTest.keyClick(card, Qt.Key.Key_Return)
        self.assertTrue(self.win.avvisi_dialog.isVisible())
        self.win.avvisi_dialog.close()
        QTest.keyClick(card, Qt.Key.Key_Space)
        self.assertTrue(self.win.avvisi_dialog.isVisible())

    def test_gli_altri_riquadri_non_sono_cliccabili(self):
        self.assertFalse(self.win.cards["value"]._clickable)
        with mock.patch.object(self.win, "on_avvisi") as apri:
            QTest.mouseClick(self.win.cards["value"], Qt.MouseButton.LeftButton)
        apri.assert_not_called()

    def test_ogni_avviso_reale_ha_cosa_fare(self):
        for a in self.win._ultimo_controllo.avvisi:
            self.assertTrue(a.azione, a.titolo)
            self.assertTrue(a.categoria, a.titolo)


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestSchedaAvvisi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.win, cls.res = _finestra()
        cls.isin = cls.win.service.portfolio.positions[2].isin

    def setUp(self):
        self.aggiorna = mock.Mock()
        self.dlg = AvvisiDialog(self.win, on_show_etf=self.win._mostra_etf_nel_portafoglio,
                                on_refresh=self.aggiorna)
        self.dlg.mostra(_avvisi_di_prova(self.isin))
        self.dlg.show()

    def tearDown(self):
        self.dlg.close()

    def test_intestazione_e_righe(self):
        self.assertEqual(self.dlg.righe_visibili, 4)
        testo = self.dlg.intestazione.text()
        self.assertIn("4 avvisi", testo)
        self.assertIn("1 critico", testo)
        self.assertEqual(self.dlg.tabella.item(0, 0).text(), "Critico")
        self.assertEqual(self.dlg.tabella.item(0, 1).text(), "Fonte non disponibile")
        self.assertEqual(self.dlg.tabella.item(1, 3).text(), "-")

    def test_filtri(self):
        attesi = {"Tutti gli avvisi": 4, "Solo critici e alti": 2, "Critici": 1,
                  "Alti": 1, "Medi": 1, "Informativi": 1}
        for i in range(self.dlg.filtro.count()):
            self.dlg.filtro.setCurrentIndex(i)
            self.assertEqual(self.dlg.righe_visibili, attesi[self.dlg.filtro.currentText()],
                             self.dlg.filtro.currentText())
        self.dlg.filtro.setCurrentIndex(0)

    def test_dettaglio_con_cosa_fare(self):
        self.dlg.tabella.selectRow(0)
        testo = self.dlg.dettaglio.toPlainText()
        self.assertIn("Dettaglio del critico", testo)
        self.assertIn("Cosa fare: Fai questo", testo)

    def test_mostra_etf_nel_portafoglio(self):
        self.dlg.tabella.selectRow(0)
        self.assertTrue(self.dlg.btn_etf.isEnabled())
        QTest.mouseClick(self.dlg.btn_etf, Qt.MouseButton.LeftButton)
        idx = self.win.pf_view.currentIndex()
        self.assertTrue(idx.isValid())
        self.assertEqual(self.win._riga_pf(idx)[0], self.isin)

    def test_avviso_senza_etf_disattiva_il_pulsante(self):
        self.dlg.tabella.selectRow(1)
        self.assertFalse(self.dlg.btn_etf.isEnabled())

    def test_doppio_clic_mostra_l_etf(self):
        self.win.pf_view.setCurrentIndex(self.win._indice_vista_pf(0))
        item = self.dlg.tabella.item(2, 2)                 # "C medio", con ISIN
        self.dlg.tabella.itemDoubleClicked.emit(item)
        idx = self.win.pf_view.currentIndex()
        self.assertEqual(self.win._riga_pf(idx)[0], self.isin)

    def test_pulsante_aggiorna(self):
        QTest.mouseClick(self.dlg.btn_aggiorna, Qt.MouseButton.LeftButton)
        self.aggiorna.assert_called_once()

    def test_nessun_avviso(self):
        self.dlg.mostra([])
        self.assertEqual(self.dlg.righe_visibili, 0)
        self.assertIn("Nessun avviso", self.dlg.intestazione.text())
        self.assertFalse(self.dlg.btn_etf.isEnabled())

    def test_aggiorna_dati_dalla_scheda_della_finestra(self):
        self.win.on_avvisi()
        with mock.patch.object(self.win, "on_refresh") as aggiorna:
            QTest.mouseClick(self.win.avvisi_dialog.btn_aggiorna, Qt.MouseButton.LeftButton)
        aggiorna.assert_called_once()
        self.assertFalse(self.win.avvisi_dialog.isVisible())


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestGuidaNelProgramma(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_la_guida_si_apre_con_testo_e_immagini(self):
        dlg = GuidaDialog()
        self.assertTrue(dlg.caricata)
        testo = dlg.browser.toPlainText()
        self.assertGreater(len(testo), 20000)
        self.assertIn("Avvio rapido", testo)
        html = guida_path().read_text(encoding="utf-8")
        immagini = re.findall(r'<img[^>]+src="([^"]+)"', html)
        self.assertGreaterEqual(len(immagini), 15)
        for src in immagini:
            dati = dlg.browser.loadResource(int(QTextDocument.ResourceType.ImageResource.value),
                                            QUrl(src))
            self.assertTrue(dati, src)
        dlg.close()

    def test_guida_aperta_una_sola_volta(self):
        win, _ = _finestra()
        memoria = {}
        finto = mock.Mock()
        finto.value.side_effect = lambda k, default=None, type=None: memoria.get(k, default)
        finto.setValue.side_effect = lambda k, v: memoria.__setitem__(k, v)
        with mock.patch("app.gui.main_window.qsettings", return_value=finto), \
                mock.patch.object(win, "on_guida") as apri:
            self.assertTrue(win._mostra_guida_una_volta())
            self.assertFalse(win._mostra_guida_una_volta())
        apri.assert_called_once()
        win._closing = True
        win.hide()

    def test_pulsante_e_tasto_f1(self):
        win, _ = _finestra()
        self.assertEqual(win.act_guida.shortcut().toString(), "F1")
        win.act_guida.trigger()
        self.assertTrue(win._guida.isVisible())
        win._guida.close()
        win._closing = True
        win.hide()


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestCorrezioni121(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_rimuovere_un_etf_ricalcola_l_analisi(self):
        win, res = _finestra()
        win.pf_view.setCurrentIndex(win._indice_vista_pf(0))
        with mock.patch.object(win, "on_analyse") as analizza:
            win.on_remove()
        analizza.assert_called_once()
        self.assertEqual(len(win.service.portfolio.positions), len(res.etfs) - 1)
        win.hide()

    def test_rimuovere_l_ultimo_svuota_la_dashboard(self):
        win, _ = _finestra()
        with mock.patch.object(win, "on_analyse"):
            while win.service.portfolio.positions:
                win.pf_view.setCurrentIndex(win._indice_vista_pf(0))
                win.on_remove()
        self.assertIsNone(win.result)
        self.assertEqual(win.cards["value"].value.text(), "-")
        self.assertEqual(win.ctl_model.rowCount(), 0)
        self.assertEqual(win.cmp_model.rowCount(), 0)
        win.hide()

    def test_importi_in_formato_italiano_nella_finestra(self):
        win, res = _finestra()
        testo = win.cards["value"].value.text()
        self.assertRegex(testo, r"^\d{1,3}(\.\d{3})*,\d{2} EUR$")
        win.hide()

    def test_dettaglio_societa_in_italiano(self):
        win, res = _finestra()
        c = next(c for c in res.companies if c.country and c.sector)
        dlg = CompanyDetailDialog(c, "EUR", res.portfolio_value)
        testi = " ".join(lbl.text() for lbl in dlg.findChildren(QLabel))
        self.assertNotIn("United States", testi)
        self.assertNotIn("Information Technology", testi)
        self.assertRegex(testi, r"Esposizione totale:</b> [\d.]+,\d{2} EUR")
        chiudi = dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Close)
        self.assertEqual(chiudi.text(), "Chiudi")
        win.hide()

    def test_tabella_aziende_parte_dalla_prima_societa(self):
        from app.gui.models import ROLE_OBJECT
        win, _ = _finestra()
        primo = win.cmp_proxy.data(win.cmp_proxy.index(0, 0), ROLE_OBJECT)
        self.assertEqual(primo[0], 1)
        self.assertTrue(win.cmp_view.isSortingEnabled())
        # niente freccia di ordinamento dove il clic non ordinerebbe nulla
        self.assertFalse(win.ctry_view.isSortingEnabled())
        # dalla 1.5.0 la tabella Portafoglio e' ordinabile (e filtrabile), ma si
        # apre nell'ordine in cui gli ETF sono stati inseriti
        self.assertTrue(win.pf_view.isSortingEnabled())
        self.assertEqual(win.pf_view.horizontalHeader().sortIndicatorSection(), -1)
        ordine = [win._riga_pf(win._indice_vista_pf(r))[0] for r in range(win.pf_model.rowCount())]
        self.assertEqual(ordine, [p.isin.upper() for p in win.service.portfolio.positions])
        win.hide()

    def test_pulsanti_in_italiano(self):
        d = AddETFDialog()
        self.assertEqual(d.buttons.button(QDialogButtonBox.StandardButton.Cancel).text(),
                         "Annulla")

    def test_aggiungi_etf_25_punto_000(self):
        d = AddETFDialog()
        d.text.setPlainText("IE00B4L5Y983 25.000\nIE00B5BMR087\t1.234,56\nIE000BI8OT95 8.500,50 EUR")
        d._accept()
        self.assertEqual([(i, a) for i, a, _ in d.positions],
                         [("IE00B4L5Y983", 25000.0), ("IE00B5BMR087", 1234.56),
                          ("IE000BI8OT95", 8500.5)])


if __name__ == "__main__":
    unittest.main()
