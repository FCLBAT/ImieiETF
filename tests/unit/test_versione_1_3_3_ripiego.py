"""Versione 1.3.3: cosa succede se il report mensile Amundi non si legge.

Domanda dell'utente (26/10/2026): "mantiene la ricerca tramite API nel caso non
funzioni?". Le fonti sono due e indipendenti:

1. le POSIZIONI dell'ETF (API pubblica Amundi getProductsData): sono la base di
   tutti i calcoli (Aziende, Paesi, Settori, Dashboard, export, report PDF);
2. il REPORT MENSILE (PDF): serve solo alla scheda "Dati ufficiali".

Se il report non si legge si prova quello dei mesi precedenti; se nessuno si
legge resta l'ultimo valido salvato, con la nota "Aggiornamento non
completato", e si riprova dopo un'ora. L'analisi non cambia in nessun caso.
Questi test lo dimostrano sul codice vero.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import re
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
FIX = RADICE / "tests" / "fixtures"
GUIDA = RADICE / "resources" / "guida" / "guida.html"
ISIN = "LU2109787551"


def _report(data: date, isin: str = ISIN):
    from app.emittente.modelli import RIF_INDICE, RipartizionePubblicata, VocePubblicata
    return RipartizionePubblicata(
        etf_isin=isin, documento="Report mensile", fonte_url="https://www.amundietf.it/x",
        data=data, riferimento=RIF_INDICE,
        paesi=[VocePubblicata(etichetta_fonte="Taiwan", percentuale=60.0),
               VocePubblicata(etichetta_fonte="Cina", percentuale=40.0)],
        settori=[VocePubblicata(etichetta_fonte="Finanziari", percentuale=100.0)])


def _risposta(contenuto: bytes):
    r = mock.Mock()
    r.content = contenuto
    return r


class TestRipiegoReportAmundi(unittest.TestCase):
    def _provider(self, risposte):
        from app.providers.amundi import AmundiProvider
        http = mock.Mock()
        http.get.side_effect = risposte
        return AmundiProvider(http, None), http

    def test_report_del_mese_illeggibile_si_usa_quello_prima(self):
        from app.models.core import ETFMetadata
        p, http = self._provider([_risposta(b"%PDF-1.4 a"), _risposta(b"%PDF-1.4 b")])
        letture = [None, _report(date(2026, 8, 31))]
        with mock.patch("app.emittente.factsheet_amundi.leggi", side_effect=letture):
            r = p.ripartizione_pubblicata(ETFMetadata(isin=ISIN))
        self.assertEqual(http.get.call_count, 2)
        self.assertEqual(r.data, date(2026, 8, 31))
        primo, secondo = (c.args[0] for c in http.get.call_args_list)
        self.assertNotEqual(primo, secondo)          # due mesi diversi

    def test_nessun_report_disponibile(self):
        """Pagine di errore al posto del PDF: tre mesi provati, nessuna invenzione."""
        from app.models.core import ETFMetadata
        p, http = self._provider([_risposta(b"<html>404</html>")] * 3)
        self.assertIsNone(p.ripartizione_pubblicata(ETFMetadata(isin=ISIN)))
        self.assertEqual(http.get.call_count, p.FACTSHEET_MESI_INDIETRO)

    def test_sito_irraggiungibile(self):
        from app.models.core import ETFMetadata
        p, http = self._provider(ConnectionError("rete assente"))
        self.assertIsNone(p.ripartizione_pubblicata(ETFMetadata(isin=ISIN)))


class TestUltimoReportValidoConservato(unittest.TestCase):
    def setUp(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.database.store import Store
        from app.emittente.aggiornamento import PublishedUpdater
        self.store = Store()
        self.up = PublishedUpdater(self.store)

    def tearDown(self):
        self.store.close()

    def test_report_illeggibile_non_cancella_quello_salvato(self):
        from app.emittente.report import render_published
        t0 = datetime(2026, 10, 1, 9, 0)
        self.up.update(ISIN, lambda: _report(date(2026, 8, 31)), now=t0)
        t1 = t0 + timedelta(hours=25)
        r = self.up.update(ISIN, lambda: None, now=t1)
        self.assertEqual(r.data, date(2026, 8, 31))
        self.assertEqual([v.percentuale for v in r.paesi], [60.0, 40.0])
        self.assertTrue(r.errore_aggiornamento)
        self.assertEqual(self.up.stato(ISIN)["prossimo"], t1 + timedelta(hours=1))
        html = render_published({ISIN: r})
        self.assertIn("31/08/2026", html)
        self.assertIn("Aggiornamento non completato", html)

    def test_un_report_piu_vecchio_non_sostituisce_quello_nuovo(self):
        t0 = datetime(2026, 10, 26, 9, 0)
        self.up.update(ISIN, lambda: _report(date(2026, 9, 30)), now=t0)
        r = self.up.update(ISIN, lambda: _report(date(2026, 8, 31)), now=t0 + timedelta(days=2))
        self.assertEqual(r.data, date(2026, 9, 30))


class TestAnalisiIndipendenteDalReport(unittest.TestCase):
    """Le posizioni (API) fanno l'analisi; il report non entra nei calcoli."""

    def test_stessi_risultati_con_e_senza_report(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.database.store import Store
        from app.models.core import (BasketKind, ETFMetadata, FetchStatus, Portfolio,
                                     PortfolioPosition, ReplicationMethod)
        from app.providers.amundi import AmundiProvider
        from app.service import AppService
        isin = "IE000BI8OT95"
        snap = AmundiProvider(mock.Mock(), None).parse_payload(
            ETFMetadata(isin=isin, replication=ReplicationMethod.PHYSICAL),
            (FIX / "amundi_composition.json").read_text(encoding="utf-8"))
        # come fa la pipeline dopo il download: paniere = portafoglio, scaricato OK
        snap.basket_kind = BasketKind.PORTFOLIO
        snap.status = FetchStatus.OK
        store = Store()
        try:
            svc = AppService(store=store, http=mock.Mock())
            svc.set_portfolio(Portfolio([PortfolioPosition(isin, 10000.0)]))
            svc.snapshots[isin] = snap

            def impronta(res):
                return ([(c.name, round(c.exposure, 6)) for c in res.companies],
                        [(b.label, round(b.exposure, 6)) for b in res.countries],
                        [(b.label, round(b.exposure, 6)) for b in res.sectors],
                        round(res.coverage_country, 6))

            senza = impronta(svc.analyse())
            svc.ripartizioni[isin] = _report(date(2026, 9, 30), isin)
            con = impronta(svc.analyse())
            svc.ripartizioni[isin] = None                 # report illeggibile
            illeggibile = impronta(svc.analyse())
            self.assertTrue(senza[0], "l'analisi deve avere le societa' delle posizioni")
            self.assertEqual(senza, con)
            self.assertEqual(senza, illeggibile)
        finally:
            store.close()


class TestTestiCorretti(unittest.TestCase):
    def test_prossimo_controllo_automatico_solo_dove_lo_e(self):
        """Prima la scheda prometteva a tutti un controllo automatico che il
        programma fa solo per le pubblicazioni DWS/MSCI (ETF Xtrackers)."""
        from app.emittente.report import render_published
        r = _report(date(2026, 9, 30))
        r.prossimo_controllo = datetime(2026, 10, 27, 9, 0)
        html = render_published({ISIN: r}, {ISIN: {"controllato": True, "automatico": False}})
        self.assertNotIn("Prossimo controllo automatico", html)
        self.assertIn("al primo <i>Aggiorna dati</i> dopo il 27/10/2026 09:00", html)
        html = render_published({ISIN: r}, {ISIN: {"controllato": True, "automatico": True}})
        self.assertIn("Prossimo controllo automatico: 27/10/2026 09:00", html)

    def test_stato_dice_quali_etf_si_controllano_da_soli(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.database.store import Store
        from app.models.core import ETFMetadata, Portfolio, PortfolioPosition
        from app.service import AppService
        store = Store()
        try:
            store.save_metadata(ETFMetadata(isin="IE00BJ0KDQ92", provider="Xtrackers / DWS"))
            store.save_metadata(ETFMetadata(isin=ISIN, provider="Amundi ETF"))
            svc = AppService(store=store, http=mock.Mock())
            svc.set_portfolio(Portfolio([PortfolioPosition("IE00BJ0KDQ92", 1.0),
                                         PortfolioPosition(ISIN, 1.0)]))
            stati, _nomi = svc.stato_ripartizioni()
            # Dalla 1.11.0 anche Xtrackers non si controlla più da solo: la
            # scheda DWS sta in un percorso escluso dal robots.txt del sito.
            self.assertFalse(stati["IE00BJ0KDQ92"]["automatico"])
            self.assertFalse(stati[ISIN]["automatico"])
        finally:
            store.close()

    def test_importo_ambiguo_spiega_le_due_letture(self):
        from app.utils.parsing import parse_importo
        valore, errore = parse_importo("25,000")
        self.assertIsNone(valore)
        self.assertIn("25.000 euro o 25 euro", errore)
        self.assertNotIn("mille o uno virgola zero", errore)
        self.assertIn("1.500 euro o 1,5 euro", parse_importo("1,500")[1])


class TestGuida133(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = GUIDA.read_text(encoding="utf-8")
        cls.testo = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", cls.html))

    def test_versione_della_guida_uguale_al_programma(self):
        from app.config import APP_VERSION
        self.assertIn(f"Versione {APP_VERSION}.", self.testo)

    def test_spiega_le_due_fonti_e_il_ripiego(self):
        self.assertIn('id="fonti-e-ripiego"', self.html)
        for frase in ("getProductsData", "Report mensile", "ultimi tre mesi",
                      "ultimo report valido", "Aggiornamento non completato",
                      "L'analisi non cambia"):
            self.assertIn(frase, self.testo, frase)

    def test_spiega_perche_il_report_amundi_e_diverso(self):
        self.assertIn('id="faq-amundi"', self.html)

    def test_frasi_non_piu_vere_eliminate(self):
        for frase in ("quelle degli altri emittenti a ogni Aggiorna dati",
                      "Le tabelle si aggiornano a ogni Aggiorna dati",
                      "mille o venticinque"):
            self.assertNotIn(frase, self.testo, frase)


if __name__ == "__main__":
    unittest.main()


class TestImportManualeConservato(unittest.TestCase):
    """Dopo un Import manuale, Aggiorna dati non deve perdere la data e le
    colonne scelte nella finestra di import (difetto trovato nella revisione
    della guida, 26/10/2026: il file veniva riletto senza quelle scelte e l'ETF
    risultava "Data non dichiarata")."""

    ISIN = "IE000W8WMSL2"

    def setUp(self):
        import shutil
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.models.core import Portfolio, PortfolioPosition
        from app.service import AppService
        self.svc = AppService()
        self.svc.completa_dati_mancanti = mock.Mock()          # nessuna rete nei test
        self.file = Path(tempfile.mkdtemp()) / "holdings.csv"
        shutil.copy(FIX / "ishares_holdings_it.csv", self.file)
        self.svc.set_portfolio(Portfolio([PortfolioPosition(self.ISIN, 10000.0)]))

    def tearDown(self):
        self.svc.close()

    def test_data_inserita_a_mano_resta_dopo_aggiorna_dati(self):
        from app.models.core import FetchStatus
        primo = self.svc.import_manual(self.ISIN, str(self.file), holdings_date=date(2026, 10, 1))
        self.assertEqual(primo.status, FetchStatus.MANUAL)
        n = primo.snapshot.n_holdings
        for _ in range(2):
            out = self.svc.refresh_all().outcomes[self.ISIN]
            self.assertEqual(out.status, FetchStatus.MANUAL)
            self.assertEqual(out.snapshot.holdings_date, date(2026, 10, 1))
            self.assertEqual(out.snapshot.n_holdings, n)
            self.assertIn("Dati da import manuale", out.message)
        self.assertEqual(self.svc.snapshots[self.ISIN].holdings_date, date(2026, 10, 1))

    def test_file_modificato_dopo_l_import_viene_riletto(self):
        from app.models.core import FetchStatus
        self.svc.import_manual(self.ISIN, str(self.file), holdings_date=date(2026, 10, 1))
        futuro = datetime.now().timestamp() + 60
        os.utime(self.file, (futuro, futuro))
        out = self.svc.refresh_all().outcomes[self.ISIN]
        self.assertEqual(out.status, FetchStatus.MANUAL)
        self.assertEqual(out.message, "Import manuale riuscito.")

    def test_un_altro_file_viene_importato(self):
        """Come con --manual ISIN=FILE da riga di comando."""
        import shutil
        from app.models.core import FetchStatus
        self.svc.import_manual(self.ISIN, str(self.file), holdings_date=date(2026, 10, 1))
        altro = self.file.with_name("holdings_nuovo.csv")
        shutil.copy(self.file, altro)
        self.svc.portfolio.positions[0].manual_file = str(altro)
        out = self.svc.refresh_all().outcomes[self.ISIN]
        self.assertEqual(out.status, FetchStatus.MANUAL)
        self.assertEqual(out.message, "Import manuale riuscito.")


class TestForzaDownloadNonTornaIndietro(unittest.TestCase):
    """Con "Forza download" un file con una data piu' vecchia di quella dei dati
    salvati non sostituisce quei dati: e' trattato come sospetto (verificato
    durante la revisione della guida, 26/10/2026)."""

    def test_file_piu_vecchio_ignorato_anche_forzando(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.database.store import Store
        from app.models.core import (ETFMetadata, FetchStatus, Holding, HoldingsSnapshot,
                                     PortfolioPosition, SourceType)
        from app.providers.resolver import Resolver
        isin = "IE00BMFKG444"
        store = Store()
        try:
            store.save_metadata(ETFMetadata(isin=isin, provider="Finto", provider_key="k"))
            date_pubblicate = iter([date(2026, 10, 22), date(2026, 10, 15)])

            def scarica(_meta):
                d = next(date_pubblicate)
                s = HoldingsSnapshot(
                    etf_isin=isin, holdings_date=d, download_timestamp=datetime.now(),
                    holdings=[Holding(etf_isin=isin, name=f"S{i}", weight=2.0,
                                      security_isin=None) for i in range(50)],
                    source_type=SourceType.OFFICIAL_ENDPOINT, file_hash=f"byte-{d}")
                s.status = FetchStatus.OK
                return s

            prov = mock.Mock(display_name="Finto", key="finto")
            prov.get_holdings.side_effect = scarica
            r = Resolver.__new__(Resolver)
            r.store, r.providers, r.last_resolve_blocked, r.http = store, [prov], [], mock.Mock()
            pos = PortfolioPosition(isin, 1000.0)
            primo = r.refresh(pos, today=date(2026, 10, 25))
            self.assertEqual(primo.snapshot.holdings_date, date(2026, 10, 22))
            forzato = r.refresh(pos, force=True, today=date(2026, 10, 25))
            self.assertEqual(forzato.snapshot.holdings_date, date(2026, 10, 22))
            # Dalla 1.7.0 un file piu' vecchio non e' "sospetto": la fonte e'
            # stata verificata e non ha dati piu' recenti (prima l'ETF restava
            # "non aggiornato" e si riscaricava a ogni avvio).
            self.assertEqual(forzato.status, FetchStatus.OK)
            self.assertIn("la cache ha una data più recente", forzato.message)
            self.assertEqual(store.latest_snapshot(isin).holdings_date, date(2026, 10, 22))
        finally:
            store.close()


class TestImpostazioniDiReteSubito(unittest.TestCase):
    def test_valgono_senza_riaprire_il_programma(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.config import SETTINGS
        from app.networking.http import HttpClient
        from app.service import AppService
        prima = (SETTINGS.http_timeout, SETTINGS.http_retries, SETTINGS.rate_limit_per_host)
        svc = AppService(http=HttpClient())
        try:
            SETTINGS.http_timeout, SETTINGS.http_retries, SETTINGS.rate_limit_per_host = 60.0, 5, 2.0
            svc.applica_impostazioni_rete()
            self.assertEqual((svc.http.timeout, svc.http.retries, svc.http.limiter.min_interval),
                             (60.0, 5, 2.0))
        finally:
            SETTINGS.http_timeout, SETTINGS.http_retries, SETTINGS.rate_limit_per_host = prima
            svc.close()


try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    _QT = True
except ImportError:
    _QT = False


@unittest.skipUnless(_QT, "Qt non disponibile")
class TestControlloAutomaticoDopoLaRiapertura(unittest.TestCase):
    """Il caricamento dalla cache all'avvio non e' la Modalita' offline: il
    controllo automatico DWS/MSCI deve restare attivo (prima si bloccava per
    tutta la sessione se all'avvio non partiva un aggiornamento online)."""

    def test_avvio_dalla_cache_non_blocca_il_controllo(self):
        from app.gui.main_window import MainWindow
        from app.models.core import Portfolio, PortfolioPosition
        app = QApplication.instance() or QApplication([])  # noqa: F841
        service = mock.Mock(portfolio=Portfolio([]), reports={}, snapshots={}, ripartizioni={})
        service.load_autosave.side_effect = lambda: service.portfolio.positions.append(
            PortfolioPosition("IE00BJ0KDQ92", 1000.0)) or True
        service.last_online_check.return_value = datetime.now()
        service.stato_ripartizioni.return_value = ({}, {})
        win = MainWindow(service)
        try:
            win.published_timer.stop()
            with mock.patch.object(win.pool, "start"), \
                    mock.patch.object(win, "_mostra_guida_una_volta", return_value=False), \
                    mock.patch.dict(os.environ):
                os.environ.pop("ETFPA_NO_AUTOLOAD", None)
                win._startup()
            self.assertFalse(win._offline_mode)
            win._set_busy(False)
            win.auto_published.setChecked(True)
            service.published_updates_due.return_value = True
            with mock.patch.object(win, "_start_published_update") as avvio:
                win._check_published_updates()
                avvio.assert_called_once()
            # la Modalita' offline scelta dall'utente invece lo ferma ancora
            with mock.patch.object(win.pool, "start"):
                win.on_refresh(offline=True)
            win._set_busy(False)
            with mock.patch.object(win, "_start_published_update") as avvio:
                win._check_published_updates()
                avvio.assert_not_called()
        finally:
            win._busy = False
            win.close()
