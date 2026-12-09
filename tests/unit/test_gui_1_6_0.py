"""Interfaccia della 1.6.0, con la finestra vera (offscreen) e dati reali.

Le posizioni sono quelle dei file veri dei sette emittenti (tests/fixtures),
salvate in un database temporaneo: la finestra di dettaglio le carica in
background come nel programma. Nessuna rete: il client HTTP finto fallisce
ogni richiesta come un sito irraggiungibile.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import tempfile
import time
import unittest
from datetime import date, datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QPoint, Qt, QThreadPool
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QT = True
except Exception:                                  # pragma: no cover
    QT = False

OGGI = date(2026, 11, 20)


class _HttpFinto:
    def __init__(self):
        from app.networking.http import RateLimiter
        self.limiter = RateLimiter(0.0)

    def request(self, *a, **k):
        from app.networking.http import HttpError
        raise HttpError("rete disabilitata nei test")

    get = post = request

    def close(self):
        pass


def _attendi(app, condizione, secondi: float = 15.0) -> bool:
    fine = time.time() + secondi
    while time.time() < fine:
        QThreadPool.globalInstance().waitForDone(50)
        app.processEvents()
        if condizione():
            return True
    return False


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestInterfaccia160(unittest.TestCase):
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
        nomi = {}
        emittenti = ["iShares / BlackRock", "Amundi ETF", "Vanguard", "UBS ETF",
                     "SPDR / State Street", "Xtrackers / DWS", "WisdomTree"]
        for n, (isin, snap) in enumerate(cls.snaps.items()):
            nomi[isin] = f"ETF di prova {n} ({emittenti[n]})"
            cls.st.save_metadata(ETFMetadata(isin=isin, name=nomi[isin],
                                             provider=emittenti[n],
                                             provider_key=str(n), asset_class="Equity",
                                             ticker=f"T{n}", replication=snap.replication,
                                             aggiornato_il=datetime.now()))
            snap.download_timestamp = datetime(2026, 11, 20, 9, 0)
            cls.st.save_snapshot(snap)
        cls.svc = AppService(store=cls.st, http=_HttpFinto())
        cls.svc.set_portfolio(Portfolio([PortfolioPosition(i, 1000.0 * (k + 1))
                                         for k, i in enumerate(cls.snaps)]))
        cls.svc.refresh_all(offline=True)
        cls.res = cls.svc.analyse()
        cls.win = MainWindow(cls.svc)
        cls.win.resize(1440, 900)
        cls.win.show()
        cls.win._on_analysed(cls.res)
        for _ in range(3):
            cls.app.processEvents()

    @classmethod
    def tearDownClass(cls):
        QThreadPool.globalInstance().waitForDone(3000)
        cls.win._closing = True
        for d in list(cls.win._dettagli.values()):
            d.close()
        cls.win.hide()
        cls.svc.close()
        cls.st.close()
        from tests import DATI_DI_PROVA
        os.environ["ETFPA_DATA_DIR"] = DATI_DI_PROVA   # mai i dati veri dell'utente

    def setUp(self):
        for d in list(self.win._dettagli.values()):
            d.close()
        self.win._dettagli.clear()
        self.win._ultimo_link = None
        self.win.pf_search.clear()
        for c in self.win.pf_filtri.values():
            c.setCurrentIndex(0)
        self.win.pf_proxy.sort(-1)
        self.app.processEvents()

    # ------------------------------------------------------------ dettaglio
    def _isin_vista(self, riga: int) -> str:
        return self.win._riga_pf(self.win.pf_proxy.index(riga, 0))[0]

    def _clic_sul_nome(self, riga: int, modificatori=Qt.KeyboardModifier.NoModifier):
        indice = self.win.pf_proxy.index(riga, 1)
        r = self.win._collegamento_nome.rettangolo_testo(indice)
        self.assertIsNotNone(r)
        QTest.mouseClick(self.win.pf_view.viewport(), Qt.MouseButton.LeftButton,
                         modificatori, r.center())
        self.app.processEvents()
        return indice

    def test_clic_sul_nome_apre_il_dettaglio_giusto(self):
        self._clic_sul_nome(2)
        isin = self._isin_vista(2)
        self.assertTrue(_attendi(self.app, lambda: isin in self.win._dettagli
                                 and self.win._dettagli[isin].scheda is not None))
        d = self.win._dettagli[isin]
        self.assertEqual(d.scheda.isin, isin)
        self.assertIn(isin, d.testa.text())
        titoli = [d.schede.tabText(i) for i in range(d.schede.count())]
        self.assertEqual(titoli[0], "Descrizione")
        self.assertIn("Fonti e qualità", titoli)

    def test_clic_fuori_dal_testo_e_ctrl_clic_non_aprono(self):
        self._clic_sul_nome(1, Qt.KeyboardModifier.ControlModifier)
        indice = self.win.pf_proxy.index(1, 1)
        cella = self.win.pf_view.visualRect(indice)
        QTest.mouseClick(self.win.pf_view.viewport(), Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, QPoint(cella.right() - 3, cella.center().y()))
        _attendi(self.app, lambda: False, 0.3)
        self.assertEqual(self.win._dettagli, {})

    def test_doppio_clic_dopo_il_clic_sul_nome_non_duplica(self):
        indice = self._clic_sul_nome(0)
        r = self.win._collegamento_nome.rettangolo_testo(indice)
        QTest.mouseDClick(self.win.pf_view.viewport(), Qt.MouseButton.LeftButton,
                          Qt.KeyboardModifier.NoModifier, r.center())
        _attendi(self.app, lambda: False, 0.3)
        self.assertEqual(len(self.win._dettagli), 1)
        # un'altra richiesta per lo stesso ETF riporta in primo piano la stessa finestra
        prima = next(iter(self.win._dettagli.values()))
        self.win.on_dettaglio_etf(self._isin_vista(0))
        self.assertIs(next(iter(self.win._dettagli.values())), prima)
        self.assertEqual(len(self.win._dettagli), 1)

    def test_doppio_clic_su_altra_colonna_e_tasto_invio(self):
        isin1 = self._isin_vista(1)
        c = self.win.pf_view.visualRect(self.win.pf_proxy.index(1, 0)).center()
        QTest.mouseClick(self.win.pf_view.viewport(), Qt.MouseButton.LeftButton, pos=c)
        QTest.mouseDClick(self.win.pf_view.viewport(), Qt.MouseButton.LeftButton, pos=c)
        self.assertTrue(_attendi(self.app, lambda: isin1 in self.win._dettagli))
        isin3 = self._isin_vista(3)
        self.win.pf_view.setCurrentIndex(self.win.pf_proxy.index(3, 0))
        QTest.keyClick(self.win.pf_view, Qt.Key.Key_Return)
        self.assertTrue(_attendi(self.app, lambda: isin3 in self.win._dettagli))

    def test_dopo_ordinamento_e_filtro_si_apre_il_prodotto_giusto(self):
        self.win.pf_proxy.sort(0, Qt.SortOrder.DescendingOrder)
        self.app.processEvents()
        atteso = self._isin_vista(0)
        self.assertEqual(atteso, max(self.snaps))
        self._clic_sul_nome(0)
        self.assertTrue(_attendi(self.app, lambda: atteso in self.win._dettagli))
        self.setUp()
        bersaglio = sorted(self.snaps)[2]
        self.win.pf_search.setText(bersaglio)
        self.app.processEvents()
        self.assertEqual(self.win.pf_proxy.rowCount(), 1)
        self._clic_sul_nome(0)
        self.assertTrue(_attendi(self.app, lambda: bersaglio in self.win._dettagli))
        self.assertEqual(list(self.win._dettagli), [bersaglio])

    def test_risposta_in_ritardo_scartata(self):
        from app.gui.scheda_etf_dialog import ETFDetailDialog
        a, b = sorted(self.snaps)[:2]
        sa, sb = self.svc.scheda_etf(a), self.svc.scheda_etf(b)
        d = ETFDetailDialog(None, "EUR", self.win, isin=a)
        vecchia = d.nuova_richiesta()
        nuova = d.nuova_richiesta()
        self.assertFalse(d.applica_risultato(a, vecchia, sa))      # richiesta superata
        self.assertFalse(d.applica_risultato(b, nuova, sb))        # ETF diverso
        self.assertFalse(d.applica_risultato(a, nuova, sb))        # scheda di un altro ETF
        self.assertIsNone(d.scheda)
        self.assertTrue(d.applica_risultato(a, nuova, sa))
        self.assertEqual(d.scheda.isin, a)
        d.close()

    def test_errore_di_caricamento_visibile(self):
        from app.gui.scheda_etf_dialog import ETFDetailDialog
        d = ETFDetailDialog(None, "EUR", self.win, isin="IE00B4L5Y983")
        r = d.nuova_richiesta()
        self.assertTrue(d.applica_errore("IE00B4L5Y983", r, "database non leggibile"))
        self.assertIn("database non leggibile", d.stato.text())
        self.assertTrue(d.btn_aggiorna.isEnabled())
        d.close()

    # ------------------------------------------------------------ filtri
    def test_filtri_emittente_e_replica(self):
        combo = self.win.pf_filtri["emittente"]
        self.assertGreater(combo.count(), 2)
        combo.setCurrentIndex(1)
        valore = combo.currentData()
        self.app.processEvents()
        attesi = sum(1 for i in range(self.win.pf_model.rowCount())
                     if self.win.pf_model.object_at(i)[3] == valore)
        self.assertEqual(self.win.pf_proxy.rowCount(), attesi)
        combo.setCurrentIndex(0)
        self.assertEqual(self.win.pf_proxy.rowCount(), self.win.pf_model.rowCount())
        rep = self.win.pf_filtri["replica"]
        valori = [rep.itemData(i) for i in range(1, rep.count())]
        self.assertIn("Fisica", valori)

    def test_ricerca_per_ticker(self):
        self.win.pf_search.setText("T3")
        self.app.processEvents()
        self.assertEqual(self.win.pf_proxy.rowCount(), 1)

    # ----------------------------------------------- contributi e grafici
    def test_contributi_da_tabella_paesi_coincidono_con_la_riga(self):
        vista, modello = self.win.ctry_view, self.win.ctry_model
        riga = modello.object_at(0)
        self.win._contributi_da_tabella("paesi", modello, modello.index(0, 0))
        d = self.win.contributi_dialog
        self.assertTrue(d.isVisible())
        cat = d.tabella.cat
        self.assertEqual(cat.etichetta, riga[8])
        self.assertAlmostEqual(cat.totale_pp, riga[1], places=9)
        self.assertAlmostEqual(sum(r.contributo_pp for r in cat.righe), riga[1], places=9)
        self.assertEqual(d.tabella.modello.rowCount(), len(cat.righe))
        # barra impilata e barre per ETF mostrano gli stessi numeri della tabella
        self.assertEqual([round(v, 9) for v in d.tabella.barre.percentuali()],
                         [round(r.contributo_pp, 9) for r in cat.righe])
        self.assertAlmostEqual(sum(d.tabella.impilata.valori()), cat.totale_pp, places=9)
        del vista

    def test_riga_speciale_apre_i_contributi(self):
        m = self.win.ctry_model
        for i in range(m.rowCount()):
            r = m.object_at(i)
            if r[9] == "speciale":
                self.win._contributi_da_tabella("paesi", m, m.index(i, 0))
                cat = self.win.contributi_dialog.tabella.cat
                self.assertEqual(cat.dimensione, "speciale")
                self.assertAlmostEqual(cat.totale_esposizione, r[2], places=6)
                return
        self.skipTest("nessuna riga speciale con questi dati")

    def test_grafici_uguali_alle_tabelle(self):
        righe = [self.win.ctry_model.object_at(i) for i in range(self.win.ctry_model.rowCount())]
        normali = [r for r in righe if r[9] == "voce" and r[0] != "Non classificato"]
        g = self.win.ctry_chart
        for etichetta, valore, pct in zip(g.etichette(), g.valori(), g.percentuali()):
            if etichetta.startswith("Altri ("):
                continue
            r = next(x for x in righe if x[0] == etichetta)
            self.assertAlmostEqual(valore, r[2], places=6)
            self.assertAlmostEqual(pct, r[1], places=9)
        self.assertGreaterEqual(len(normali), 1)
        # settori: tutte le righe della tabella sono nel grafico, nello stesso ordine
        srighe = [self.win.sect_model.object_at(i) for i in range(self.win.sect_model.rowCount())]
        from app.gui.charts import e_speciale
        attese = [r[0] for r in srighe if not e_speciale(r[0])] + \
                 [r[0] for r in srighe if e_speciale(r[0])]
        self.assertEqual(self.win.sect_chart.etichette(), attese)

    def test_clic_e_tastiera_sul_grafico(self):
        g = self.win.sect_chart
        g.setFocus()
        self.app.processEvents()
        ricevuti = []
        g.barClicked.connect(ricevuti.append)
        QTest.keyClick(g, Qt.Key.Key_Home)          # prima barra
        QTest.keyClick(g, Qt.Key.Key_Down)          # seconda
        QTest.keyClick(g, Qt.Key.Key_Return)
        self.assertEqual(ricevuti, [1])
        self.assertTrue(self.win.contributi_dialog.isVisible())
        self.assertEqual(self.win.contributi_dialog.tabella.cat.etichetta,
                         g._chiavi[1][1])

    def test_grafico_con_valori_negativi(self):
        from app.gui.charts import HBarChart
        g = HBarChart()
        g.resize(600, 300)
        g.set_data([("A", 100.0, 10.0), ("B", -50.0, -5.0)], "EUR", "prova")
        g.grab()                                    # disegna senza errori
        self.assertEqual(g.valori(), [100.0, -50.0])

    # ------------------------------------------------ scheda di analisi
    def test_scheda_concentrazione_e_sovrapposizioni(self):
        w = self.win
        self.assertEqual(w.pesi_model.rowCount(), len(self.res.etfs))
        somma = sum(w.pesi_model.object_at(i)["peso"] for i in range(w.pesi_model.rowCount()))
        self.assertAlmostEqual(somma, 100.0, places=9)
        self.assertEqual(w.conc_model.rowCount(), 6)
        n = len([e for e in self.res.etfs if e.lookthrough_reliable])
        self.assertEqual(w.sov_model.rowCount(), n * (n - 1) // 2)
        self.assertEqual(w.pesi_chart.percentuali()[0], w.pesi_model.object_at(0)["peso"])

    def test_confronta_etf(self):
        a, b = sorted(self.snaps)[:2]
        # 1,5 s dopo l'apertura la finestra avvia da sola il controllo delle pubblicazioni
        # DWS/MSCI (nel portafoglio c'è un ETF Xtrackers): finché è in corso «Confronta ETF»
        # chiede giustamente di attendere. Il test aspetta la fine del lavoro, come l'utente.
        self.assertTrue(_attendi(self.app, lambda: not self.win._busy))
        self.win.on_confronta([a, b])
        d = self.win._dlg_confronto
        # 1.7.0: la finestra non deve piu' oscurare il metodo _confronto, usato
        # dalle schede Paesi e Settori a ogni nuova analisi.
        self.assertTrue(callable(self.win._confronto))
        self.assertIsNotNone(d.risultato)
        self.assertEqual([e.isin for e in d.risultato.etf], [a, b])
        titoli = [d.schede.tabText(i) for i in range(d.schede.count())]
        self.assertEqual(titoli, ["Dati generali", "Paesi (% del fondo)",
                                  "Settori (% del fondo)", "Sovrapposizione"])
        d.close()

    def test_avvisi_portano_al_dettaglio(self):
        self.win.on_avvisi()
        dlg = self.win.avvisi_dialog
        self.assertTrue(hasattr(dlg, "btn_dettaglio"))
        dlg.close()

    # ------------------------------------------------ catalogo
    def test_catalogo_ricerca_filtri_e_stati(self):
        from app.catalogo.inventario import STATO_ASSENTE, VoceCatalogo, carica, salva
        voci = [VoceCatalogo("Amundi ETF", "LU1681043599", nome="Amundi MSCI World Swap",
                             replica="synthetic", fonte_replica="catalogo/API dell'emittente"),
                VoceCatalogo("Amundi ETF", "IE000BI8OT95", nome="Amundi Core MSCI World",
                             replica="physical", fonte_replica="catalogo/API dell'emittente")]
        salva(self.st, voci, {"Amundi ETF"})
        self.win.on_catalogo()
        d = self.win._catalogo
        self.assertEqual(d.modello.rowCount(), 2)
        d.cerca.setText("swap")
        self.assertEqual(d.proxy.rowCount(), 1)
        d.cerca.clear()
        combo = d.filtri["replica"]
        combo.setCurrentIndex(combo.findData("Sintetica (swap)"))
        self.assertEqual(d.proxy.rowCount(), 1)
        combo.setCurrentIndex(0)
        # seconda lettura senza uno dei due: resta, marcato "non piu' nel catalogo"
        salva(self.st, voci[:1], {"Amundi ETF"})
        stati = {v.isin: v.stato for v in carica(self.st)}
        self.assertEqual(stati["IE000BI8OT95"], STATO_ASSENTE)
        d.close()


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestAggiornamentoSingolo(unittest.TestCase):
    """Fonte irraggiungibile: errore visibile, dati precedenti con la loro data."""

    def test_aggiornamento_fallito_conserva_i_dati(self):
        from app.database.store import Store
        from app.models.core import ETFMetadata, FetchStatus, Portfolio, PortfolioPosition
        from app.service import AppService
        from tests.unit.test_cross_provider import snapshots_dei_sette
        snap = snapshots_dei_sette()["IE00B4L5Y983"]
        with tempfile.TemporaryDirectory() as t:
            st = Store(Path(t) / "s.db")
            st.save_metadata(ETFMetadata("IE00B4L5Y983", name="iShares Core MSCI World",
                                         provider="iShares / BlackRock", provider_key="251882",
                                         aggiornato_il=datetime.now()))
            snap.download_timestamp = datetime(2026, 11, 1, 9, 0)
            data_prima = snap.holdings_date
            st.save_snapshot(snap)
            svc = AppService(store=st, http=_HttpFinto())
            svc.set_portfolio(Portfolio([PortfolioPosition("IE00B4L5Y983", 1000.0)]))
            out = svc.aggiorna_un_etf("IE00B4L5Y983")
            self.assertEqual(out.status, FetchStatus.CACHED_STALE)
            self.assertIn("Aggiornamento fallito", out.message)
            self.assertEqual(svc.snapshots["IE00B4L5Y983"].holdings_date, data_prima)
            info = svc.controllo_info("IE00B4L5Y983")
            self.assertEqual(info["last_status"], "failed")
            self.assertIsNotNone(info["last_attempt"])
            scheda = svc.scheda_etf("IE00B4L5Y983")
            self.assertEqual(scheda.esito_ultimo_controllo, "failed")
            self.assertEqual(scheda.data_posizioni, data_prima)
            svc.close()
            st.close()


if __name__ == "__main__":
    unittest.main()
