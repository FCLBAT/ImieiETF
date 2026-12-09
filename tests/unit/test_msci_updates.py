import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import copy
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from app.database.store import Store
from app.emittente.aggiornamento import PublishedUpdater
from app.emittente.factsheet_msci import ACWI, WORLD, USA, SOURCES, parse
from app.emittente.report import render_published
from app.models.core import ETFMetadata, Portfolio, PortfolioPosition
from app.networking.http import HttpResponse
from app.providers.xtrackers import XtrackersProvider
from app.service import AppService

FIX = Path(__file__).resolve().parents[1] / 'fixtures'
ISIN = 'LU2903252349'
NOW = datetime(2026, 9, 19, 12)


class TestMsciFactsheet(unittest.TestCase):
    def test_three_original_factsheets_and_exact_weights(self):
        for key, source, first in [('acwi', ACWI, 4.90), ('world', WORLD, 5.56), ('usa', USA, 7.70)]:
            with self.subTest(index=key):
                result = parse((FIX / f'msci_{key}.pdf').read_bytes(), ISIN, source, today=NOW.date())
                self.assertEqual(result.data, date(2026, 8, 31))
                self.assertEqual(len(result.componenti), 10)
                self.assertEqual(result.componenti[0].percentuale, first)
                self.assertEqual(len(result.settori), 11)
                self.assertAlmostEqual(sum(v.percentuale for v in result.settori), 100, delta=.06)
                self.assertFalse(result.completa)
                self.assertFalse(result.confrontabile_col_fondo)
                if key == 'acwi':
                    self.assertEqual(result.paesi[0].percentuale, 63.59)
                    self.assertAlmostEqual(sum(v.percentuale for v in result.componenti), 24.27)
                if key == 'usa':
                    self.assertEqual(result.paesi, [])  # non inventare una tabella assente

    def test_wrong_index_rejected_even_if_mentioned_as_comparator(self):
        with self.assertRaisesRegex(ValueError, 'identità'):
            parse((FIX / 'msci_acwi.pdf').read_bytes(), ISIN, WORLD)

    def test_error_page_rejected(self):
        with self.assertRaisesRegex(ValueError, 'non PDF'):
            parse(b'<html>Challenge Validation</html>', ISIN, ACWI)

    def test_future_date_rejected(self):
        with self.assertRaisesRegex(ValueError, 'futuro'):
            parse((FIX / 'msci_acwi.pdf').read_bytes(), ISIN, ACWI, today=date(2026, 8, 1))

    def test_inconsistent_weights_rejected(self):
        from app.emittente.factsheet_amundi import _linee
        def damaged(page):
            for x, right, y, text in _linee(page):
                yield x, right, y, '90.00' if text == '4.90' else text
        with patch('app.emittente.factsheet_msci._linee', damaged):
            with self.assertRaisesRegex(ValueError, 'incoerente'):
                parse((FIX / 'msci_acwi.pdf').read_bytes(), ISIN, ACWI)

    def test_no_fuzzy_benchmark_matching(self):
        for name in ['MSCI ACWI IMI Index', 'MSCI World ESG Index', 'MSCI USA Value Index']:
            self.assertNotIn(name, SOURCES)


class TestPersistentPublishedUpdates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = parse((FIX / 'msci_acwi.pdf').read_bytes(), ISIN, ACWI)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'ETFPA_DATA_DIR': self.tmp.name})
        self.env.start()
        self.path = Path(self.tmp.name) / 'test.db'
        self.store = Store(self.path)
        self.updater = PublishedUpdater(self.store)
        self.fetch = Mock(side_effect=lambda: copy.deepcopy(self.sample))

    def tearDown(self):
        self.store.close()
        self.env.stop()
        self.tmp.cleanup()

    def test_daily_interval_and_restart(self):
        self.updater.update(ISIN, self.fetch, now=NOW)
        self.assertFalse(self.updater.due(ISIN, NOW + timedelta(hours=23)))
        self.store.close()
        self.store = Store(self.path)
        self.updater = PublishedUpdater(self.store)
        cached = self.updater.update(ISIN, self.fetch, now=NOW + timedelta(hours=23))
        self.assertEqual(cached.data, date(2026, 8, 31))
        self.assertEqual(self.fetch.call_count, 1)
        self.updater.update(ISIN, self.fetch, now=NOW + timedelta(hours=24))
        self.assertEqual(self.fetch.call_count, 2)

    def test_offline_never_requests_network_even_when_forced(self):
        self.updater.update(ISIN, self.fetch, now=NOW)
        result = self.updater.update(ISIN, self.fetch, now=NOW + timedelta(days=10), force=True, offline=True)
        self.assertEqual(self.fetch.call_count, 1)
        self.assertEqual(result.verificato_il, NOW)

    def test_force_bypasses_daily_interval(self):
        self.updater.update(ISIN, self.fetch, now=NOW)
        self.updater.update(ISIN, self.fetch, now=NOW, force=True)
        self.assertEqual(self.fetch.call_count, 2)

    def test_failure_preserves_last_valid_and_retries_after_hour(self):
        self.updater.update(ISIN, self.fetch, now=NOW)
        self.fetch.side_effect = RuntimeError('offline')
        failed_at = NOW + timedelta(days=1)
        result = self.updater.update(ISIN, self.fetch, now=failed_at)
        self.assertEqual(result.data, self.sample.data)
        self.assertEqual(result.verificato_il, NOW)
        self.assertIn('offline', result.errore_aggiornamento)
        self.assertFalse(self.updater.due(ISIN, failed_at + timedelta(minutes=59)))
        self.assertTrue(self.updater.due(ISIN, failed_at + timedelta(hours=1)))
        self.assertIn('offline', self.updater.cached(ISIN).errore_aggiornamento)

    def test_old_publication_does_not_replace_newer(self):
        self.updater.update(ISIN, self.fetch, now=NOW)
        older = copy.deepcopy(self.sample)
        older.data = date(2026, 6, 30)
        result = self.updater.update(ISIN, lambda: older, now=NOW, force=True)
        self.assertEqual(result.data, date(2026, 8, 31))
        self.assertIn('meno recenti', result.errore_aggiornamento)

    def test_new_publication_replaces_saved_values(self):
        self.updater.update(ISIN, self.fetch, now=NOW)
        newer = copy.deepcopy(self.sample)
        newer.data = date(2026, 9, 30)
        newer.componenti[0].percentuale = 5.1
        result = self.updater.update(ISIN, lambda: newer, now=datetime(2026, 10, 2))
        self.assertEqual(result.componenti[0].percentuale, 5.1)
        self.assertEqual(self.updater.cached(ISIN).data, date(2026, 9, 30))

    def test_initial_failure_also_has_retry_deadline(self):
        self.updater.update(ISIN, Mock(side_effect=RuntimeError('offline')), now=NOW)
        self.assertIsNone(self.updater.cached(ISIN))
        self.assertFalse(self.updater.due(ISIN, NOW + timedelta(minutes=10)))

    def test_wrong_identity_and_future_publication_rejected(self):
        for attr, value in [('etf_isin', 'OTHER'), ('data', date(2027, 1, 1))]:
            candidate = copy.deepcopy(self.sample)
            setattr(candidate, attr, value)
            self.assertIsNone(self.updater.update(ISIN, lambda: candidate, force=True, now=NOW))

    def provider(self):
        pdf = (FIX / 'msci_acwi.pdf').read_bytes()
        http = Mock()
        http.get.side_effect = lambda url, **kw: HttpResponse(url, 200, pdf, '', {}, 0)
        return XtrackersProvider(http, self.store)

    def test_xtrackers_non_scarica_piu_le_ripartizioni_pubblicate(self):
        """Dalla 1.11.0 la scheda DWS (percorso /api/ escluso dal robots.txt)
        non si legge: niente indice dichiarato, quindi niente factsheet MSCI
        abbinato a un ETF Xtrackers, e nessuna richiesta."""
        provider = self.provider()
        meta = ETFMetadata(isin=ISIN, provider='Xtrackers / DWS', provider_key=ISIN,
                           name='Xtrackers MSCI AC World Screened UCITS ETF 1C')
        self.assertIsNone(provider.ripartizione_pubblicata(meta, refresh=True))
        self.assertIsNone(provider.ripartizione_pubblicata(meta))
        provider.http.get.assert_not_called()
        self.assertFalse(provider.ripartizioni_automatiche)

    def test_service_restores_data_when_portfolio_reopens(self):
        self.updater.update(ISIN, self.fetch, now=NOW)
        service = AppService(store=self.store, http=Mock())
        service.set_portfolio(Portfolio([PortfolioPosition(ISIN, 1000)]))
        service.aggiorna_ripartizioni(offline=True)
        self.assertEqual(service.ripartizioni[ISIN].data, date(2026, 8, 31))
        service.http.get.assert_not_called()

    def test_report_shows_publication_date_separately_from_check(self):
        result = self.updater.update(ISIN, self.fetch, now=NOW)
        html = render_published({ISIN: result})
        for text in ['31/08/2026', '19/09/2026', '20/09/2026', 'MSCI ACWI', '24,27%']:
            self.assertIn(text, html)
