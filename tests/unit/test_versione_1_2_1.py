"""Versione 1.2.1: avvisi cliccabili, guida, formato dei numeri e correzioni.

Test senza interfaccia grafica (girano anche dove PySide6 non c'e'). Le
prove con la finestra vera sono in test_avvisi_guida_gui.py.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import re
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from app.models.core import BasketKind, FetchStatus

RADICE = Path(__file__).resolve().parents[2]
GUIDA = RADICE / "resources" / "guida" / "guida.html"


# ------------------------------------------------------------------ numeri
class TestFormatoItaliano(unittest.TestCase):
    def test_importi(self):
        from app.utils.formato import importo
        self.assertEqual(importo(140000), "140.000,00 EUR")
        self.assertEqual(importo(2374.31), "2.374,31 EUR")      # era "2.374.31 EUR"
        self.assertEqual(importo(9320.4, "EUR", 0), "9.320 EUR")
        self.assertEqual(importo(-1234567.891), "-1.234.567,89 EUR")
        self.assertEqual(importo(0.5, "USD"), "0,50 USD")

    def test_percentuali(self):
        from app.utils.formato import numero, percentuale
        self.assertEqual(percentuale(28.441), "28,44%")
        self.assertEqual(percentuale(28.441, 3), "28,441%")
        self.assertEqual(percentuale(100), "100,00%")
        self.assertEqual(numero(0.006, 3, segno=True), "+0,006")
        self.assertEqual(numero(-0.008, 3, segno=True), "-0,008")
        self.assertEqual(numero(0.0004, 3, segno=True), "0,000")     # zero senza segno

    def test_niente_meno_zero_e_valori_non_numerici(self):
        from app.utils.formato import importo, numero, percentuale
        self.assertEqual(numero(-0.0001, 2), "0,00")
        for v in (None, "abc", float("nan"), float("inf")):
            self.assertEqual(numero(v), "-")
            self.assertEqual(importo(v), "-")
            self.assertEqual(percentuale(v), "-")

    def test_avvisi_usano_il_formato_italiano(self):
        from app.analytics.aggregation import AnalysisResult
        from app.analytics.controllo import riepiloga
        from tests.unit.test_audit_2026_10_25 import _rep
        res = AnalysisResult(portfolio_value=25000, analysed_value=12500, excluded_value=12500)
        res.coverage_company = res.coverage_country = res.coverage_sector = 50.0
        res.etfs = [_rep(amount=12500.0, checked=datetime(2026, 10, 25, 15)),
                    _rep(isin="IE00BDVPNG13", provider=None, d=None, amount=12500.0,
                         status=FetchStatus.NOT_SUPPORTED, n=0, reliable=False)]
        ctl = riepiloga(res, now=datetime(2026, 10, 25, 16))
        critico = [a for a in ctl.avvisi if a.isin == "IE00BDVPNG13"][0]
        self.assertIn("12.500 EUR non analizzati", critico.dettaglio)


# --------------------------------------------------------------- importi
class TestImportiInseriti(unittest.TestCase):
    def test_formati_accettati_e_rifiutati(self):
        from app.utils.parsing import parse_importo
        casi = {"25000": 25000.0, "25.000": 25000.0, "25.000,50": 25000.5,
                "1.234,56": 1234.56, "25,5": 25.5, "25.5": 25.5, "1,234.56": 1234.56,
                "8.500,50 EUR": 8500.5, "€ 10.000": 10000.0, "1.000.000": 1e6}
        for testo, atteso in casi.items():
            valore, errore = parse_importo(testo)
            self.assertIsNone(errore, testo)
            self.assertAlmostEqual(valore, atteso, places=6, msg=testo)
        for testo in ("25,000", "-100", "0", "abc", "", "12a"):
            valore, errore = parse_importo(testo)
            self.assertIsNone(valore, testo)
            self.assertTrue(errore, testo)


# ---------------------------------------------------------------- avvisi
class TestOgniAvvisoSpiegaCosaFare(unittest.TestCase):
    def test_tutti_i_tipi_hanno_azione_e_categoria(self):
        from app.analytics.controllo import AZIONI, CATEGORIE
        self.assertEqual(set(AZIONI), set(CATEGORIE))
        for tipo in AZIONI:
            self.assertTrue(AZIONI[tipo].strip(), tipo)
            self.assertTrue(CATEGORIE[tipo].strip(), tipo)

    def test_avvisi_di_un_portafoglio_misto(self):
        from app.analytics.aggregation import AnalysisResult
        from app.analytics.controllo import riepiloga
        from tests.unit.test_audit_2026_10_25 import _rep
        now = datetime(2026, 10, 25, 16)
        res = AnalysisResult(portfolio_value=70000, analysed_value=40000, excluded_value=30000)
        res.etfs = [
            _rep(checked=now),
            _rep(isin="IE00BDVPNG13", provider=None, d=None, status=FetchStatus.NOT_SUPPORTED,
                 n=0, reliable=False),
            _rep(isin="LU1681043599", reliable=False, checked=now),
            _rep(isin="IE00BK5BQT80", provider="Vanguard", d=date(2026, 9, 30),
                 cadence="monthly", checked=now),
            _rep(isin="IE00B5BMR087", d=date(2026, 9, 1), checked=now),
            _rep(isin="IE00B3RBWM25", checked=now - timedelta(days=3)),
            _rep(isin="IE00BKM4GZ66", d=None, checked=now),
        ]
        res.coverage_country = res.coverage_sector = 50.0
        ctl = riepiloga(res, now=now)
        self.assertGreaterEqual(len(ctl.avvisi), 6)
        for a in ctl.avvisi:
            self.assertTrue(a.azione, a.titolo)
            self.assertTrue(a.categoria, a.titolo)

    def test_import_manuale_vecchio_suggerisce_di_reimportare(self):
        from app.analytics.aggregation import AnalysisResult
        from app.analytics.controllo import riepiloga
        from tests.unit.test_audit_2026_10_25 import _rep
        now = datetime(2026, 10, 25, 16)
        res = AnalysisResult(portfolio_value=10000, analysed_value=10000)
        res.coverage_company = res.coverage_country = res.coverage_sector = 100.0
        res.etfs = [_rep(d=date(2026, 9, 1), status=FetchStatus.MANUAL)]
        ctl = riepiloga(res, now=now)
        self.assertEqual(len(ctl.avvisi), 1)
        self.assertIn("Import manuale", ctl.avvisi[0].azione)


# ------------------------------------------------------- import manuale
class TestImportManualeIntestazioni(unittest.TestCase):
    def test_entita_html_nelle_intestazioni_ishares(self):
        from app.providers.manual import auto_mapping, guess_header_row, read_table
        righe, formato = read_table(RADICE / "tests" / "fixtures" / "ishares_holdings_it.csv")
        self.assertEqual(formato, "csv")
        h = guess_header_row(righe)
        self.assertIn("Ticker dell'emittente", righe[h])
        self.assertFalse(any("&#39;" in str(c) for r in righe for c in r))
        self.assertIn("ticker", auto_mapping(righe[h]))

    def test_nomi_con_e_commerciale_intatti(self):
        from app.providers.manual import read_table
        d = tempfile.mkdtemp()
        p = Path(d) / "h.csv"
        # tabulazione: "&amp;" contiene un punto e virgola
        p.write_text("Nome\tPeso\nAT&T INC\t1,5\nS&P GLOBAL\t2\nA &amp; B\t3\nAB&GT\t4\n",
                     encoding="utf-8")
        righe, _ = read_table(p)
        self.assertEqual([r[0] for r in righe[1:]], ["AT&T INC", "S&P GLOBAL", "A & B", "AB&GT"])


class TestImportManualeDopoAggiorna(unittest.TestCase):
    """Un ETF importato a mano e senza fonte automatica non e' "fonte non raggiunta"."""

    def setUp(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from unittest import mock
        from app.database.store import Store
        from app.providers.resolver import Resolver
        self.store = Store()
        self.resolver = Resolver.__new__(Resolver)
        self.resolver.store = self.store
        self.resolver.providers = []
        self.resolver.last_resolve_blocked = []
        self.resolver.http = mock.Mock()

    def tearDown(self):
        self.store.close()

    def _importa(self):
        from app.models.core import Holding, HoldingsSnapshot, SourceType
        s = HoldingsSnapshot(etf_isin="IE00B4WXJJ64", holdings_date=date(2026, 10, 1),
                             download_timestamp=datetime.now(),
                             holdings=[Holding(etf_isin="IE00B4WXJJ64", name=f"S{i}", weight=10.0)
                                       for i in range(10)],
                             source_type=SourceType.MANUAL_IMPORT, file_hash="manuale")
        s.status = FetchStatus.MANUAL
        self.store.save_snapshot(s)

    def test_aggiorna_dati_mantiene_import_manuale(self):
        from app.models.core import PortfolioPosition
        self._importa()
        out = self.resolver.refresh(PortfolioPosition("IE00B4WXJJ64", 10000.0))
        self.assertEqual(out.status, FetchStatus.MANUAL)
        self.assertEqual(out.snapshot.n_holdings, 10)
        self.assertIn("import manuale", out.message.lower())
        self.assertNotIn("connessione", out.message.lower())

    def test_etf_senza_fonte_offline_resta_senza_fonte(self):
        from app.models.core import PortfolioPosition
        online = self.resolver.refresh(PortfolioPosition("IE00B4WXJJ64", 10000.0))
        self.assertEqual(online.status, FetchStatus.NOT_SUPPORTED)
        offline = self.resolver.load_from_cache("IE00B4WXJJ64")
        self.assertEqual(offline.status, FetchStatus.NOT_SUPPORTED)
        self.assertIn("ultimo controllo online", offline.message)

    def test_etf_mai_scaricato_offline(self):
        out = self.resolver.load_from_cache("IE00B4L5Y983")
        self.assertEqual(out.status, FetchStatus.FAILED)
        self.assertIn("Aggiorna dati", out.message)

    def test_offline_mantiene_import_manuale(self):
        self._importa()
        out = self.resolver.load_from_cache("IE00B4WXJJ64")
        self.assertEqual(out.status, FetchStatus.MANUAL)


class TestFileDellImportManualeSpostato(unittest.TestCase):
    """Se il file importato a mano sparisce, l'ETF non deve perdere i dati."""

    def test_aggiorna_dati_usa_i_dati_gia_importati(self):
        import shutil
        from unittest import mock
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.models.core import Portfolio, PortfolioPosition
        from app.service import AppService
        svc = AppService()
        try:
            svc.completa_dati_mancanti = mock.Mock()          # nessuna rete nei test
            copia = Path(tempfile.mkdtemp()) / "holdings.csv"
            shutil.copy(RADICE / "tests" / "fixtures" / "ishares_holdings_it.csv", copia)
            svc.set_portfolio(Portfolio([PortfolioPosition("IE00B4WXJJ64", 10000.0,
                                                           manual_file=str(copia))]))
            primo = svc.refresh_all().outcomes["IE00B4WXJJ64"]
            self.assertEqual(primo.status, FetchStatus.MANUAL)
            n = primo.snapshot.n_holdings
            self.assertGreater(n, 0)
            copia.unlink()
            secondo = svc.refresh_all().outcomes["IE00B4WXJJ64"]
            self.assertEqual(secondo.status, FetchStatus.MANUAL)
            self.assertEqual(secondo.snapshot.n_holdings, n)
            self.assertIn("non leggibile", secondo.message)
            self.assertIn("IE00B4WXJJ64", svc.snapshots)
        finally:
            svc.close()


class TestFileRigeneratoConStessePosizioni(unittest.TestCase):
    """L'XLSX DWS cambia byte a ogni download anche quando le posizioni non cambiano."""

    def test_stesse_posizioni_file_diverso_non_e_un_aggiornamento(self):
        from unittest import mock
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.database.store import Store
        from app.models.core import (ETFMetadata, Holding, HoldingsSnapshot, PortfolioPosition,
                                     SourceType)
        from app.providers.resolver import Resolver
        store = Store()
        try:
            meta = ETFMetadata(isin="IE00BJ0KDQ92", provider="Finto", provider_key="k")
            store.save_metadata(meta)
            contatore = {"n": 0}

            def scarica(_meta):
                contatore["n"] += 1
                s = HoldingsSnapshot(
                    etf_isin="IE00BJ0KDQ92", holdings_date=date(2026, 10, 22),
                    download_timestamp=datetime.now(),
                    holdings=[Holding(etf_isin="IE00BJ0KDQ92", name=f"S{i}", weight=2.0,
                                      security_isin=None) for i in range(50)],
                    source_type=SourceType.OFFICIAL_ENDPOINT, file_hash=f"byte-{contatore['n']}")
                s.status = FetchStatus.OK
                return s

            prov = mock.Mock(display_name="Finto", key="finto")
            prov.get_holdings.side_effect = scarica
            r = Resolver.__new__(Resolver)
            r.store, r.providers, r.last_resolve_blocked, r.http = store, [prov], [], mock.Mock()
            primo = r.refresh(PortfolioPosition("IE00BJ0KDQ92", 1000.0), today=date(2026, 10, 25))
            self.assertIn("primo download", primo.message)
            secondo = r.refresh(PortfolioPosition("IE00BJ0KDQ92", 1000.0), today=date(2026, 10, 25))
            self.assertIn("contenuto identico", secondo.message)
            n = store.conn.execute("SELECT COUNT(*) FROM holdings_snapshot WHERE etf_isin=?",
                                   ("IE00BJ0KDQ92",)).fetchone()[0]
            self.assertEqual(n, 1)
        finally:
            store.close()


# ------------------------------------------------------- dati ufficiali
class TestDatiUfficialiSpiegaIlPerche(unittest.TestCase):
    def test_motivi_distinti(self):
        from app.emittente.report import render_published
        stati = {
            "IE00B4WXJJ64": {"controllato": False, "identificato": False},
            "IE00BKX55S42": {"controllato": True, "identificato": True,
                             "errore": "Nessuna ripartizione pubblicata disponibile.",
                             "prossimo": datetime(2026, 10, 25, 19, 42)},
            "LU0446734104": {"controllato": True, "identificato": True,
                             "errore": "HTTP 503", "prossimo": None},
            "IE00B4L5Y983": {"controllato": False, "identificato": True},
        }
        html = render_published({k: None for k in stati}, stati,
                                {"IE00BKX55S42": "Vanguard FTSE Developed Europe ex UK"})
        self.assertIn("ETF senza tabella ufficiale", html)
        self.assertIn("non riconosciuto automaticamente", html)
        self.assertIn("non pubblica una ripartizione", html)
        self.assertIn("Vanguard FTSE Developed Europe ex UK", html)
        self.assertIn("HTTP 503", html)
        self.assertIn("non ancora controllato", html)
        self.assertNotIn("Eseguire Aggiorna dati per identificare il fondo", html)
        self.assertNotIn("Nessuna ripartizione ufficiale disponibile in questa sessione", html)

    def test_stato_registrato_dal_controllo(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.database.store import Store
        from app.emittente.aggiornamento import PublishedUpdater
        store = Store()
        try:
            up = PublishedUpdater(store)
            self.assertIsNone(up.stato("IE00BKX55S42"))
            up.update("IE00BKX55S42", lambda: None, now=datetime(2026, 10, 25, 18))
            st = up.stato("IE00BKX55S42")
            self.assertTrue(st["controllato"])
            self.assertIn("Nessuna ripartizione", st["errore"])
            self.assertEqual(st["prossimo"], datetime(2026, 10, 25, 19))
        finally:
            store.close()


# ------------------------------------------------------------------ guida
class TestGuida(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = GUIDA.read_text(encoding="utf-8")
        cls.testo = re.sub(r"<[^>]+>", " ", cls.html)
        cls.sorgente_finestra = (RADICE / "app" / "gui" / "main_window.py").read_text(encoding="utf-8")

    def test_esiste_ed_e_corposa(self):
        self.assertTrue(GUIDA.exists())
        self.assertGreater(len(self.testo), 20000)
        self.assertIn('id="indice"', self.html)

    def test_immagini_presenti(self):
        immagini = re.findall(r'<img[^>]+src="([^"]+)"', self.html)
        self.assertGreaterEqual(len(immagini), 15)
        for src in immagini:
            self.assertTrue((GUIDA.parent / src).exists(), src)

    def test_collegamenti_interni_validi(self):
        ancore = set(re.findall(r'id="([^"]+)"', self.html))
        for href in re.findall(r'href="#([^"]+)"', self.html):
            self.assertIn(href, ancore, href)

    def test_spiega_ogni_pulsante_e_ogni_scheda(self):
        # dalla 1.9.0 i testi sono dentro tr("...")
        pulsanti = re.findall(r'act\((?:tr\()?"([^"]+)"', self.sorgente_finestra)
        self.assertGreaterEqual(len(pulsanti), 13)
        for p in pulsanti:
            self.assertIn(p.rstrip("."), self.html, p)
        schede = re.findall(r'addTab\(\w+, (?:tr\()?"([^"]+)"\)', self.sorgente_finestra)
        self.assertGreaterEqual(len(schede), 7)
        for s in schede:
            nome = s.replace("Qualita' dati", "Qualità dati")
            self.assertIn(nome, self.html, s)

    def test_spiega_ogni_stato_e_ogni_gravita(self):
        from app.analytics.controllo import CATEGORIE, ETICHETTE, NOMI_PRIORITA
        for etichetta in ETICHETTE.values():
            self.assertIn(etichetta, self.html, etichetta)
        for nome in NOMI_PRIORITA.values():
            self.assertIn(nome, self.html, nome)
        for categoria in set(CATEGORIE.values()):
            self.assertIn(categoria.replace("Qualita'", "Qualità"), self.html, categoria)

    def test_spiega_ogni_riquadro_della_dashboard(self):
        titoli = re.findall(r'\("(\w+)", (?:tr\()?"([^"]+)"\)', self.sorgente_finestra)
        riquadri = [t for k, t in titoli if k in {
            "value", "excluded", "etfs", "stato_dati", "controllo", "avvisi", "oldest",
            "companies", "securities", "cov_comp", "cov_country", "cov_sector",
            "first_country", "newest"}]
        self.assertEqual(len(riquadri), 14, riquadri)
        testo = self.html.replace("à", "a'").replace("ù", "u'").replace("è", "e'")
        for t in riquadri:
            parola = t.split()[0]
            self.assertIn(parola, testo, t)

    def test_inclusa_nell_eseguibile(self):
        spec = (RADICE / "build.spec").read_text(encoding="utf-8")
        self.assertIn("resources/guida", spec.replace("\\\\", "/").replace("\\", "/"))


if __name__ == "__main__":
    unittest.main()
