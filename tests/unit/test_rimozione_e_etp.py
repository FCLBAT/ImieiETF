"""Un ETF si deve poter togliere sempre; un ETC/ETN/ETP non blocca il programma.

Caso reale del 22/11/2026: con il solo "iShares Bitcoin ETP" (XS2940466316) in
portafoglio, a ogni avvio l'aggiornamento automatico provava sei fonti iShares
che rispondevano con errore (circa 38 secondi) e in quel tempo "Rimuovi" non
faceva nulla: chiudendo e riaprendo il programma ricominciava da capo.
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

from app.models.core import (  # noqa: E402
    AssetType, BasketKind, ETFMetadata, FetchStatus, Holding, HoldingsSnapshot, Portfolio,
    PortfolioPosition, ReplicationMethod,
)

OGGI = date(2026, 11, 22)
ETP = "XS2940466316"            # iShares Bitcoin ETP (reale)
FISICO = "IE00B4L5Y983"         # iShares Core MSCI World (reale)
ALTRO = "IE00B5BMR087"          # iShares Core S&P 500 (reale)


class _HttpConta:
    """Client HTTP finto: conta le richieste e le fa fallire tutte."""

    def __init__(self):
        from app.networking.http import RateLimiter
        self.limiter = RateLimiter(0.0)
        self.chiesti = []

    def request(self, url="", *a, **k):
        from app.networking.http import HttpError
        self.chiesti.append(url)
        raise HttpError("rete disabilitata nei test")

    get = post = request

    def close(self):
        pass


def _snap(isin):
    from app.analytics.normalization import normalize_country, normalize_sector
    h = [Holding(etf_isin=isin, name=n, weight=w, security_isin=s, country_raw="United States",
                 country_normalized=normalize_country("United States"),
                 sector_raw="Information Technology",
                 sector_normalized=normalize_sector("Information Technology"),
                 asset_type=AssetType.EQUITY)
         for n, w, s in (("Apple", 60.0, "US0378331005"), ("Microsoft", 40.0, "US5949181045"))]
    s = HoldingsSnapshot(etf_isin=isin, holdings=h, holdings_date=OGGI,
                         replication=ReplicationMethod.PHYSICAL, status=FetchStatus.OK,
                         basket_kind=BasketKind.PORTFOLIO)
    s.download_timestamp = datetime(2026, 11, 22, 9, 0)
    return s


class TestETPRiconosciutoSubito(unittest.TestCase):
    def test_nessun_download_e_messaggio_chiaro(self):
        from app.database.store import Store
        from app.providers.resolver import Resolver
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        st = Store(Path(tmp.name) / "s.db")
        self.addCleanup(st.close)
        http = _HttpConta()
        r = Resolver(http=http, store=st)
        meta = ETFMetadata(isin=ETP, name="iShares Bitcoin ETP",
                           provider="iShares / BlackRock", provider_key="1")
        r.resolve = lambda isin, hint=None, use_cache=True: meta
        t = time.time()
        esito = r.refresh(PortfolioPosition(ETP, 10000.0), today=OGGI)
        self.assertLess(time.time() - t, 2.0)
        self.assertEqual(esito.status, FetchStatus.NOT_SUPPORTED)
        self.assertIn("ETC/ETN/ETP", esito.message)
        self.assertIn("Rimuovi", esito.message)
        self.assertEqual(http.chiesti, [])               # nessun tentativo di download

    def test_un_etf_ucits_non_e_un_etp(self):
        from app.catalogo.inventario import e_titolo_non_fondo
        self.assertTrue(e_titolo_non_fondo("iShares Bitcoin ETP"))
        self.assertTrue(e_titolo_non_fondo("AMUNDI PHYSICAL GOLD ETC (C)"))
        self.assertFalse(e_titolo_non_fondo("iShares Core MSCI World UCITS ETF"))
        self.assertFalse(e_titolo_non_fondo("Xtrackers ETC Industry UCITS ETF"))
        self.assertFalse(e_titolo_non_fondo(None))

    def test_conteggiato_fra_i_non_scomponibili(self):
        from app.analytics.aggregation import analyse
        from app.analytics.contributi import RIGA_NON_SCOMPONIBILE, righe_riconciliazione
        res = analyse(Portfolio([PortfolioPosition(ETP, 10000.0),
                                 PortfolioPosition(FISICO, 10000.0)]),
                      {FISICO: _snap(FISICO)}, today=OGGI)
        self.assertAlmostEqual(res.portfolio_value, 20000.0)
        self.assertAlmostEqual(res.analysed_value, 10000.0)
        righe = dict(righe_riconciliazione(res))
        self.assertAlmostEqual(righe.get(RIGA_NON_SCOMPONIBILE, 0.0), 10000.0)


class TestAggiornamentoIgnoraGliETFTolti(unittest.TestCase):
    def test_tolto_durante_il_download_di_un_altro(self):
        from app.database.store import Store
        from app.providers.resolver import RefreshOutcome
        from app.service import AppService
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        st = Store(Path(tmp.name) / "s.db")
        svc = AppService(store=st, http=_HttpConta())
        self.addCleanup(svc.close)
        svc.set_portfolio(Portfolio([PortfolioPosition(ETP, 10000.0),
                                     PortfolioPosition(FISICO, 5000.0)]))
        chiesti = []

        def refresh_finto(pos, **kw):
            chiesti.append(pos.isin)
            # l'utente toglie l'ETP mentre il programma lo sta scaricando
            svc.remove_position(ETP, solo_elenco=True)
            return RefreshOutcome(pos.isin, None, None, FetchStatus.FAILED, "errore di prova")

        svc.resolver.refresh = refresh_finto
        rapporto = svc.refresh_all(today=OGGI)
        self.assertEqual(chiesti, [ETP, FISICO])
        self.assertNotIn(ETP, rapporto.outcomes)          # il suo esito non si registra
        self.assertIn(FISICO, rapporto.outcomes)
        self.assertEqual([p.isin for p in svc.portfolio.positions], [FISICO])

    def test_tolto_prima_che_tocchi_a_lui(self):
        from app.database.store import Store
        from app.providers.resolver import RefreshOutcome
        from app.service import AppService
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        st = Store(Path(tmp.name) / "s.db")
        svc = AppService(store=st, http=_HttpConta())
        self.addCleanup(svc.close)
        svc.set_portfolio(Portfolio([PortfolioPosition(FISICO, 5000.0),
                                     PortfolioPosition(ETP, 10000.0)]))
        chiesti = []

        def refresh_finto(pos, **kw):
            chiesti.append(pos.isin)
            svc.remove_position(ETP, solo_elenco=True)
            return RefreshOutcome(pos.isin, None, None, FetchStatus.FAILED, "errore di prova")

        svc.resolver.refresh = refresh_finto
        svc.refresh_all(today=OGGI)
        self.assertEqual(chiesti, [FISICO])               # l'ETP non si scarica piu'


try:
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication
    QT = True
except Exception:                                    # pragma: no cover
    QT = False


def _attendi(app, condizione, secondi=15.0):
    fine = time.time() + secondi
    while time.time() < fine:
        QThreadPool.globalInstance().waitForDone(50)
        app.processEvents()
        if condizione():
            return True
    return False


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestRimuoviDuranteIlLavoro(unittest.TestCase):
    """Con la finestra vera: "Rimuovi" funziona mentre il programma e' occupato."""

    def setUp(self):
        from app.database.store import Store
        from app.gui.main_window import MainWindow
        from app.service import AppService
        self.app = QApplication.instance() or QApplication([])
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        os.environ["ETFPA_DATA_DIR"] = self._tmp.name
        self.st = Store(Path(self._tmp.name) / "s.db")
        for isin, nome in ((FISICO, "iShares Core MSCI World"), (ALTRO, "iShares Core S&P 500")):
            self.st.save_metadata(ETFMetadata(isin=isin, name=nome, provider="iShares / BlackRock",
                                              provider_key="1", aggiornato_il=datetime.now()))
            self.st.save_snapshot(_snap(isin))
        self.svc = AppService(store=self.st, http=_HttpConta())
        self.svc.set_portfolio(Portfolio([PortfolioPosition(FISICO, 6000.0),
                                          PortfolioPosition(ALTRO, 4000.0)]))
        self.svc.refresh_all(offline=True)
        self.win = MainWindow(self.svc)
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

    def _seleziona(self, isin):
        vista = self.win.pf_view
        modello = vista.model()
        for r in range(modello.rowCount()):
            riga = self.win._riga_pf(modello.index(r, 0))
            if riga and riga[0] == isin:
                vista.clearSelection()
                vista.selectRow(r)
                vista.setCurrentIndex(modello.index(r, 0))
                return
        self.fail(f"{isin} non e' nella tabella")

    def _isin_in_tabella(self):
        modello = self.win.pf_view.model()
        return [self.win._riga_pf(modello.index(r, 0))[0] for r in range(modello.rowCount())]

    def test_rimuovi_resta_attivo_e_toglie_subito(self):
        self.win._set_busy(True, "Aggiornamento di prova...")
        self.assertTrue(self.win.act_del.isEnabled())
        self.assertTrue(self.win.act_del_all.isEnabled())
        self.assertFalse(self.win.act_refresh.isEnabled())
        self._seleziona(ALTRO)
        self.win.on_remove()
        self.assertEqual([p.isin for p in self.svc.portfolio.positions], [FISICO])
        self.assertEqual(self._isin_in_tabella(), [FISICO])
        self.assertIn(ALTRO, self.svc.snapshots)          # ripulito a lavoro finito
        # il portafoglio salvato non lo contiene gia' piu' (riapertura del programma)
        salvato = Path(self.svc.autosave_path()).read_text(encoding="utf-8")
        self.assertNotIn(ALTRO, salvato)
        # fine del lavoro: dati ripuliti e analisi rifatta senza l'ETF tolto
        vecchio = self.svc.analyse()
        self.win._on_analysed(vecchio)
        self.assertNotIn(ALTRO, self.svc.snapshots)
        self.assertTrue(_attendi(self.app, lambda: not self.win._busy and self.win.result is not None
                                 and [e.isin for e in self.win.result.etfs] == [FISICO]))

    def test_rimuovi_tutti_durante_il_lavoro(self):
        self.win._conferma = lambda *a, **k: True
        self.win._set_busy(True, "Aggiornamento di prova...")
        self.win.on_remove_all()
        self.assertEqual(self.svc.portfolio.positions, [])
        self.assertEqual(self._isin_in_tabella(), [])
        self.assertTrue(self.svc.cancel_requested)        # niente piu' da aggiornare
        from app.service import RefreshReport
        self.win._on_refresh_done(RefreshReport({}, cancelled=True))
        self.assertIsNone(self.win.result)
        self.assertNotIn(FISICO, self.svc.snapshots)
        self.assertIn("vuoto", self.win.status.currentMessage())


if __name__ == "__main__":
    unittest.main()
