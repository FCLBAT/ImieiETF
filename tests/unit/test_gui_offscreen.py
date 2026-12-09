"""La GUI provata davvero, senza schermo (Qt offscreen).

Finora l'interfaccia era verificata solo dal fatto che l'eseguibile si avvia.
Qui si va oltre: si costruisce la finestra vera, le si consegna il risultato di
un'analisi fatta su fixture reali e si controlla che nelle tabelle e nel
cruscotto finiscano **gli stessi numeri** calcolati dal motore. Se qualcuno
cambia un formato, una colonna o un campo, questo test se ne accorge.

Se PySide6 non e' installato (per esempio in un ambiente senza Qt) il test
viene saltato dichiarandolo, non dato per superato.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import unittest
from pathlib import Path
from datetime import date

from app.models.core import Portfolio, PortfolioPosition

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QT = True
except Exception:                                  # pragma: no cover
    QT = False

if QT:
    from app.analytics.aggregation import analyse
    from app.gui.main_window import MainWindow
    from app.service import AppService
    from tests.unit.test_cross_provider import snapshots_dei_sette

IMPORTI = [12000.0, 9000.0, 15000.0, 8000.0, 6000.0, 7000.0, 3000.0]


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestFinestraPrincipale(unittest.TestCase):
    app = None

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.snaps = snapshots_dei_sette()
        cls.pf = Portfolio(positions=[
            PortfolioPosition(isin, imp)
            for isin, imp in zip(cls.snaps.keys(), IMPORTI)])
        cls.res = analyse(cls.pf, cls.snaps, today=date(2026, 9, 13))

        svc = AppService.__new__(AppService)      # senza database ne' rete
        svc.portfolio = cls.pf
        svc.snapshots = cls.snaps
        svc.reports = {}
        svc.last_result = cls.res
        cls.svc = svc
        cls.win = MainWindow(svc)
        cls.win._on_analysed(cls.res)

    @classmethod
    def tearDownClass(cls):
        cls.win.close()

    def test_finestra_costruita_con_tutte_le_schede(self):
        titoli = [self.win.tabs.tabText(i) for i in range(self.win.tabs.count())]
        for atteso in ("Dashboard", "Aziende", "Paesi", "Settori", "Fonti dati"):
            self.assertIn(atteso, titoli)

    def test_operazioni_concorrenti_disabilitate(self):
        try:
            self.win._set_busy(True)
            for action in (self.win.act_load, self.win.act_save, self.win.act_export):
                self.assertFalse(action.isEnabled())
        finally:
            self.win._set_busy(False)
        self.assertTrue(self.win.act_export.isEnabled())

    def test_tabella_portafoglio_ha_una_riga_per_ETF(self):
        self.assertEqual(self.win.pf_model.rowCount(), len(IMPORTI))

    def test_tabella_aziende_riempita_con_i_numeri_del_motore(self):
        self.assertEqual(self.win.cmp_model.rowCount(), len(self.res.companies))
        prima = self.win.cmp_model.object_at(0)
        self.assertEqual(prima[1], self.res.companies[0].name)
        self.assertAlmostEqual(prima[6], self.res.companies[0].exposure, places=6)

    def test_tabella_paesi_e_settori_riempite(self):
        # Dalla 1.6.0 dopo le voci ci sono le righe che portano al 100% del
        # portafoglio (liquidita', quota non elencata, ETF non scomponibili...).
        from app.analytics.contributi import righe_riconciliazione
        speciali = righe_riconciliazione(self.res)
        self.assertEqual(self.win.ctry_model.rowCount(), len(self.res.countries) + len(speciali))
        self.assertEqual(self.win.sect_model.rowCount(), len(self.res.sectors) + len(speciali))
        for modello in (self.win.ctry_model, self.win.sect_model):
            somma = sum(modello.object_at(i)[2] for i in range(modello.rowCount()))
            self.assertAlmostEqual(somma, self.res.portfolio_value, places=4)
        primo = self.win.ctry_model.object_at(0)
        # A schermo l'etichetta e' in italiano ("Stati Uniti"), mentre la chiave
        # interna resta canonica in inglese ("United States"): e' cosi' che si
        # riconciliano fonti in lingue diverse. Il test fissa entrambe le cose.
        from app.analytics.normalization import paese_it
        self.assertEqual(primo[0], paese_it(self.res.countries[0].label))
        self.assertNotEqual(self.res.countries[0].label, "")
        self.assertAlmostEqual(primo[2], self.res.countries[0].exposure, places=6)

    def test_tabella_fonti_ha_una_riga_per_ETF(self):
        self.assertEqual(self.win.src_model.rowCount(), len(self.res.etfs))

    def test_cruscotto_mostra_il_valore_del_portafoglio(self):
        testo = self.win.cards["value"].value.text()
        cifre = "".join(ch for ch in testo if ch.isdigit())
        atteso = "".join(ch for ch in f"{self.res.portfolio_value:,.2f}" if ch.isdigit())
        self.assertEqual(cifre, atteso, f"il cruscotto mostra {testo!r}")
        self.assertIn("EUR", testo)
        sotto = self.win.cards["value"].sub.text()
        self.assertIn("analizzato", sotto)

    def test_cruscotto_conta_ETF_societa_e_titoli(self):
        self.assertEqual(self.win.cards["etfs"].value.text(), str(len(self.res.etfs)))
        self.assertEqual(self.win.cards["companies"].value.text(), str(self.res.n_companies))
        self.assertEqual(self.win.cards["securities"].value.text(),
                         str(len(self.res.securities)))

    def test_le_coperture_mostrate_sono_quelle_calcolate(self):
        """Il cruscotto mostra la copertura reale, non un 100% di comodo."""
        for chiave, valore in (("cov_comp", self.res.coverage_company),
                               ("cov_country", self.res.coverage_country),
                               ("cov_sector", self.res.coverage_sector)):
            testo = self.win.cards[chiave].value.text()
            atteso = f"{valore:.2f}%".replace(".", ",")       # formato italiano (1.2.1)
            self.assertEqual(testo, atteso, f"{chiave}: mostrato {testo!r}, atteso {atteso}")
        # Le fixture contengono solo le prime righe di ogni ETF, quindi la
        # copertura e' bassa per costruzione: l'importante e' che la finestra
        # mostri quella reale invece di arrotondarla a 100%.
        self.assertLess(self.res.coverage_sector, 100.0)

    def test_un_ETF_sintetico_resta_visibile_nella_scheda_fonti(self):
        """Requisito 14: escluso dai calcoli, ma mai nascosto all'utente."""
        isin_in_tabella = {self.win.src_model.object_at(i)[0]
                           for i in range(self.win.src_model.rowCount())}
        self.assertEqual(isin_in_tabella, {e.isin for e in self.res.etfs})


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestVersioneEBuildVisibili(unittest.TestCase):
    """I deliverable chiedono versione **e data di build** visibili.

    La data non e' una costante da aggiornare a mano (invecchierebbe in
    silenzio): viene dal file dell'eseguibile, o dal sorgente piu' recente.
    """

    def test_etichetta_di_build(self):
        from app.config import APP_VERSION, build_label, build_timestamp
        etichetta = build_label()
        self.assertIn(APP_VERSION, etichetta)
        self.assertIn("build del", etichetta)
        self.assertIn(f"{build_timestamp():%d/%m/%Y}", etichetta)

    def test_la_finestra_la_mostra(self):
        from tests.conftest import MOTIVO, file_degli_emittenti_presenti
        if (not hasattr(TestFinestraPrincipale, "win")
                and not file_degli_emittenti_presenti()):
            # la finestra si costruisce con i file degli emittenti: senza, niente finestra
            self.skipTest(MOTIVO)
        win = TestFinestraPrincipale.win
        from app.config import APP_VERSION
        self.assertIn(APP_VERSION, win.build_label.text())
        self.assertIn("build del", win.build_label.text())
        self.assertIn(APP_VERSION, win.windowTitle())


class TestSpecDiBuild(unittest.TestCase):
    """Il build non deve escludere pezzi senza cui la GUI non parte.

    REGRESSIONE DEL 14/09/2026: `build.spec` elencava fra gli `excludes`
    `shiboken6.Shiboken` e `PySide6.QtOpenGL`. L'eseguibile continuava a
    funzionare in modalita' --cli (che non importa Qt), quindi il collaudo lo
    dichiarava OK, ma con un doppio clic non apriva nulla.
    """

    SPEC = Path(__file__).resolve().parents[2] / "build.spec"

    def test_shiboken_e_qtopengl_non_sono_esclusi(self):
        if not self.SPEC.exists():                  # pragma: no cover
            self.skipTest("build.spec non presente in questo albero")
        testo = self.SPEC.read_text(encoding="utf-8")
        inizio = testo.index("excludes = [")
        blocco = testo[inizio:testo.index("]", inizio)]
        righe = [r.split("#")[0] for r in blocco.splitlines()]   # via i commenti
        blocco_senza_commenti = "\n".join(righe)
        for pezzo in ('"shiboken6', '"PySide6.QtOpenGL"'):
            self.assertNotIn(pezzo, blocco_senza_commenti,
                             f"{pezzo} non va escluso: senza, la GUI non si apre")

    def test_la_gui_e_fra_gli_hidden_imports(self):
        if not self.SPEC.exists():                  # pragma: no cover
            self.skipTest("build.spec non presente in questo albero")
        testo = self.SPEC.read_text(encoding="utf-8")
        self.assertIn('collect_submodules("app.gui")', testo)


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestMatriceProviderLeggibile(unittest.TestCase):
    """La finestra "Fonti verificate" deve essere leggibile.

    REGRESSIONE DEL 14/09/2026: le colonne venivano dimensionate sul contenuto
    con il word wrap spento. Le celle contengono frasi lunghe, quindi la
    tabella diventava larga migliaia di pixel: aprendola si vedeva solo
    l'ultima colonna, con le intestazioni fuori schermo.
    """

    LARGHEZZA_MAX = 340

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from app.gui.dialogs import ProviderMatrixDialog
        cls.dlg = ProviderMatrixDialog()

    @classmethod
    def tearDownClass(cls):
        cls.dlg.close()

    def _tabella(self):
        from PySide6.QtWidgets import QTableWidget
        t = self.dlg.findChild(QTableWidget)
        self.assertIsNotNone(t, "tabella non trovata nella finestra")
        return t

    def test_ogni_colonna_sta_in_una_larghezza_ragionevole(self):
        t = self._tabella()
        for c in range(t.columnCount()):
            self.assertLessEqual(
                t.columnWidth(c), self.LARGHEZZA_MAX,
                f"colonna {c} larga {t.columnWidth(c)} px: la tabella diventa illeggibile")

    def test_la_tabella_non_e_larga_migliaia_di_pixel(self):
        """Prima della correzione la somma superava i 5.000 px e delle sette
        colonne se ne vedeva una sola. Un po' di scorrimento orizzontale va
        bene; una tabella larga tre schermi no."""
        t = self._tabella()
        totale = sum(t.columnWidth(c) for c in range(t.columnCount()))
        self.assertLessEqual(totale, 1600, f"le colonne sommano {totale} px")
        self.assertEqual(t.horizontalScrollBar().value(), 0,
                         "la tabella deve aprirsi sulla prima colonna")

    def test_le_celle_vanno_a_capo(self):
        self.assertTrue(self._tabella().wordWrap())

    def test_ci_sono_tutte_le_righe_e_le_intestazioni(self):
        from app.providers.registry import VERIFICATION_MATRIX
        t = self._tabella()
        self.assertEqual(t.rowCount(), len(VERIFICATION_MATRIX))
        intestazioni = [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())]
        for attesa in ("Provider", "Metodo", "Test reale", "Fallback"):
            self.assertIn(attesa, intestazioni)
        self.assertEqual(t.item(0, 0).text(), VERIFICATION_MATRIX[0].provider)


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestDoppiaPercentuale(unittest.TestCase):
    """Paesi e Settori mostrano due percentuali, con due denominatori diversi.

    Nasce da un confronto reale dell'utente (16/09/2026) con la pagina Vanguard:
    le sue percentuali sono calcolate sui soli titoli, le nostre sul capitale
    totale, quota non classificata inclusa. Entrambe sono corrette; adesso si
    vedono entrambe, invece di dover fare il conto a mano.
    """

    @classmethod
    def setUpClass(cls):
        # Finestra propria: l'ordine di esecuzione fra classi di test non e'
        # garantito e su Windows questa classe girava PRIMA di quella che
        # costruiva la finestra condivisa.
        cls.app = QApplication.instance() or QApplication([])
        from app.analytics.aggregation import analyse
        from app.gui.main_window import MainWindow
        from app.service import AppService
        from tests.unit.test_cross_provider import snapshots_dei_sette
        snaps = snapshots_dei_sette()
        pf = Portfolio(positions=[PortfolioPosition(i, imp)
                                  for i, imp in zip(snaps.keys(), IMPORTI)])
        res = analyse(pf, snaps, today=date(2026, 9, 13))
        svc = AppService.__new__(AppService)
        svc.portfolio, svc.snapshots, svc.reports, svc.last_result = pf, snaps, {}, res
        cls.win = MainWindow(svc)
        cls.win._on_analysed(res)

    @classmethod
    def tearDownClass(cls):
        cls.win.close()

    def test_le_colonne_esistono(self):
        win = self.win
        for modello in (win.ctry_model, win.sect_model):
            titoli = [modello.headerData(c, Qt.Orientation.Horizontal)
                      for c in range(modello.columnCount())]
            self.assertIn("% del capitale", titoli)
            self.assertIn("% sui soli titoli", titoli)
            # Le tre colonne del confronto con il dato pubblicato dall'emittente,
            # aggiunte il 18/09/2026: restano vuote finche' non si aggiornano le
            # ripartizioni, ma devono esistere.
            for c in ("Emittente", "Programma (stessi ETF)", "Differenza"):
                self.assertIn(c, titoli)

    def test_la_seconda_colonna_somma_a_cento_sul_classificato(self):
        from app.analytics.aggregation import BOND_NO_SECTOR, UNCLASSIFIED
        win = self.win
        for modello in (win.ctry_model, win.sect_model):
            righe = [modello.object_at(i) for i in range(modello.rowCount())]
            # dalla 1.6.0 le righe speciali (liquidita', non scomponibili...) non
            # hanno una percentuale "sui soli titoli": non sono titoli
            noti = [r for r in righe
                    if r[0] not in (UNCLASSIFIED, BOND_NO_SECTOR)
                    and not (len(r) > 9 and r[9] == "speciale")]
            if not noti:
                continue
            self.assertAlmostEqual(sum(r[3] for r in noti), 100.0, places=4)
            for r in righe:
                if len(r) > 9 and r[9] == "speciale":
                    self.assertIsNone(r[3])

    def test_la_riga_non_classificato_non_ha_percentuale_sul_classificato(self):
        from app.analytics.aggregation import BOND_NO_SECTOR, UNCLASSIFIED
        win = self.win
        for modello in (win.ctry_model, win.sect_model):
            for i in range(modello.rowCount()):
                r = modello.object_at(i)
                if r[0] in (UNCLASSIFIED, BOND_NO_SECTOR):
                    self.assertEqual(r[3], 0.0)
