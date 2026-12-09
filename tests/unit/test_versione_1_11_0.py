"""Versione 1.11.0: il programma rispetta il robots.txt di ogni sito.

* app/networking/robots.py: regole di RFC 9309 (gruppo del programma o "*",
  regola più lunga, Allow a parità, caratteri * e $, 4xx = nessun divieto,
  errore = non si scarica ora);
* il client HTTP controlla ogni indirizzo prima di chiederlo;
* Xtrackers: solo sitemap; posizioni dal file scaricato con il browser e
  riconosciuto dall'import manuale;
* UBS e WisdomTree non si interrogano più; tolta la fonte di notizie Lipper.

Nessuna richiesta in rete: sessioni finte e file di prova.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import tempfile
import time
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

import pytest

from app.networking import robots as R
from app.networking.http import HttpClient, HttpError, PercorsoVietato
from app.networking.robots import CACHE, CacheRobots, RegoleRobots, RobotsNonRaggiungibile

FIX = Path(__file__).resolve().parents[1] / "fixtures"
UA = "ETFPortfolioAnalyzer/1.11.0 (portfolio look-through tool; contact: local user)"


# ------------------------------------------------------------------ regole
class TestRegoleRobots(unittest.TestCase):
    def test_regola_piu_lunga_e_allow_a_parita(self):
        r = RegoleRobots("User-agent: *\nDisallow: /fondi/\nAllow: /fondi/pubblici/\n"
                         "Disallow: /x\nAllow: /x\n")
        self.assertFalse(r.consentito("https://s.example/fondi/a", UA))
        self.assertTrue(r.consentito("https://s.example/fondi/pubblici/a", UA))
        self.assertTrue(r.consentito("https://s.example/x", UA))      # parità: Allow
        self.assertTrue(r.consentito("https://s.example/altro", UA))

    def test_caratteri_speciali_e_query(self):
        r = RegoleRobots("User-agent: *\nDisallow: /*.xlsx$\nDisallow: /*?export=\n"
                         "Disallow: /etfdata/*\n")
        self.assertFalse(r.consentito("https://s.example/a/b.xlsx", UA))
        self.assertTrue(r.consentito("https://s.example/a/b.xlsx?v=2", UA))   # $ = fine
        self.assertFalse(r.consentito("https://s.example/p?export=csv", UA))
        self.assertFalse(r.consentito("https://s.example/etfdata/export/x/", UA))
        self.assertTrue(r.consentito("https://s.example/etf/x", UA))

    def test_gruppo_del_programma_prima_di_asterisco(self):
        testo = ("User-agent: *\nDisallow: /\n\n"
                 "User-agent: ETFPortfolioAnalyzer\nDisallow: /privato/\n")
        r = RegoleRobots(testo)
        self.assertTrue(r.consentito("https://s.example/pubblico", UA))
        self.assertFalse(r.consentito("https://s.example/privato/x", UA))
        self.assertFalse(r.consentito("https://s.example/pubblico", "AltroBot/1.0"))

    def test_gruppi_con_piu_user_agent_e_righe_ignote(self):
        r = RegoleRobots("# commento\nUser-agent: googlebot\nUser-agent: *\n"
                         "Disallow: /api/   # niente API\nSitemap: https://s.example/s.xml\n"
                         "Host: s.example\nCrawl-delay: 4\n")
        self.assertFalse(r.consentito("https://s.example/api/v1", UA))
        self.assertEqual(r.crawl_delay(UA), 4.0)

    def test_robots_txt_sempre_consentito_e_testo_vuoto(self):
        r = RegoleRobots("User-agent: *\nDisallow: /\n")
        self.assertTrue(r.consentito("https://s.example/robots.txt", UA))
        self.assertFalse(r.consentito("https://s.example/", UA))
        self.assertTrue(RegoleRobots("").consentito("https://s.example/qualsiasi", UA))

    def test_disallow_vuoto_non_vieta(self):
        r = RegoleRobots("User-agent: *\nDisallow:\n")
        self.assertTrue(r.consentito("https://s.example/x", UA))

    def test_interfaccia_come_robotfileparser(self):
        r = RegoleRobots("User-agent: *\nDisallow: /feed/\n")
        self.assertFalse(r.can_fetch(UA, "https://s.example/feed/"))
        self.assertTrue(r.can_fetch(UA, "https://s.example/news/feed"))

    def test_decisione_dice_la_regola(self):
        r = RegoleRobots("User-agent: *\nDisallow: /api/\n")
        self.assertEqual(r.decisione("https://s.example/api/x", UA), (False, "/api/"))


class TestCacheRobots(unittest.TestCase):
    def test_un_solo_download_per_sito(self):
        c = CacheRobots()
        scarica = mock.Mock(return_value="User-agent: *\nDisallow: /a/\n")
        for _ in range(3):
            c.regole("https://s.example", scarica)
        self.assertEqual(scarica.call_count, 1)

    def test_4xx_vuol_dire_nessun_divieto(self):
        c = CacheRobots()
        self.assertIsNone(c.regole("https://s.example", lambda url: None))

    def test_errore_si_ricorda_per_poco_e_non_scarica(self):
        c = CacheRobots()
        scarica = mock.Mock(side_effect=RobotsNonRaggiungibile("s.example", "HTTP 503"))
        for _ in range(2):
            with self.assertRaises(RobotsNonRaggiungibile):
                c.regole("https://s.example", scarica)
        self.assertEqual(scarica.call_count, 1)

    def test_copia_valida_resta_se_il_sito_non_risponde(self):
        c = CacheRobots()
        c.imposta("https://s.example", "User-agent: *\nDisallow: /a/\n", eta=R.VALIDITA + 1)
        scarica = mock.Mock(side_effect=RobotsNonRaggiungibile("s.example", "timeout"))
        regole = c.regole("https://s.example", scarica)
        self.assertEqual(scarica.call_count, 1)
        self.assertFalse(regole.consentito("https://s.example/a/x", UA))

    def test_copia_scaduta_si_riscarica(self):
        c = CacheRobots()
        c.imposta("https://s.example", "", eta=R.VALIDITA + 1)
        scarica = mock.Mock(return_value="User-agent: *\nDisallow: /\n")
        regole = c.regole("https://s.example", scarica)
        self.assertFalse(regole.consentito("https://s.example/x", UA))


# ------------------------------------------------------------- client HTTP
class _Risposta:
    def __init__(self, status, content=b"", headers=None, url=""):
        self.status_code = status
        self.content = content
        self.headers = headers or {}
        self.url = url


class _Sito:
    """Sessione finta: un robots.txt e delle pagine; registra le richieste."""

    def __init__(self, robots=None, stato_robots=200):
        self.robots = robots
        self.stato_robots = stato_robots
        self.chieste: list[str] = []

    def __call__(self, method, url, **kw):
        from requests.models import PreparedRequest
        params = kw.get("params")
        if params:
            p = PreparedRequest()
            p.prepare_url(url, params)
            url = p.url
        self.chieste.append(url)
        if url.endswith("/robots.txt"):
            if self.stato_robots != 200:
                return _Risposta(self.stato_robots, b"", {}, url)
            return _Risposta(200, (self.robots or "").encode(), {"Content-Type": "text/plain"}, url)
        return _Risposta(200, b"a;b\n1;2\n", {"Content-Type": "text/csv"}, url)


class TestClientRispettaRobots(unittest.TestCase):
    def setUp(self):
        CACHE.azzera()
        self.http = HttpClient(retries=0, rate_limit=0.0)

    def tearDown(self):
        self.http.close()
        CACHE.azzera()

    def _sito(self, **kw):
        sito = _Sito(**kw)
        self.http.session.request = sito
        return sito

    def test_percorso_vietato_non_si_chiede(self):
        sito = self._sito(robots="User-agent: *\nDisallow: /api/\n")
        with self.assertRaises(PercorsoVietato) as ctx:
            self.http.get("https://a.example/api/dati")
        self.assertEqual(sito.chieste, ["https://a.example/robots.txt"])
        self.assertEqual(ctx.exception.regola, "/api/")
        self.assertIn("Disallow: /api/", str(ctx.exception))
        self.assertIn("import manuale", str(ctx.exception))

    def test_percorso_consentito_e_robots_letto_una_volta(self):
        sito = self._sito(robots="User-agent: *\nDisallow: /api/\n")
        self.http.get("https://b.example/file.csv")
        self.http.get("https://b.example/altro.csv")
        self.assertEqual(sito.chieste, ["https://b.example/robots.txt",
                                        "https://b.example/file.csv",
                                        "https://b.example/altro.csv"])

    def test_i_parametri_contano(self):
        sito = self._sito(robots="User-agent: *\nDisallow: /*?export=\n")
        with self.assertRaises(PercorsoVietato):
            self.http.get("https://c.example/pagina", params={"export": "csv"})
        self.assertEqual(len(sito.chieste), 1)

    def test_robots_assente_nessun_divieto(self):
        sito = self._sito(stato_robots=404)
        self.http.get("https://d.example/file.csv")
        self.assertEqual(len(sito.chieste), 2)

    def test_robots_irraggiungibile_non_si_scarica(self):
        for stato in (500, 503, 429):
            with self.subTest(stato=stato):
                CACHE.azzera()
                sito = self._sito(stato_robots=stato)
                with self.assertRaises(HttpError) as ctx:
                    self.http.get(f"https://e{stato}.example/file.csv")
                self.assertNotIsInstance(ctx.exception, PercorsoVietato)
                self.assertIn("robots.txt", str(ctx.exception))
                self.assertEqual(len(sito.chieste), 1)

    def test_gruppo_del_programma(self):
        sito = self._sito(robots="User-agent: *\nDisallow: /\n\n"
                                 "User-agent: etfportfolioanalyzer\nAllow: /\n")
        self.http.get("https://f.example/file.csv")
        self.assertEqual(len(sito.chieste), 2)

    def test_spegnibile_solo_esplicitamente(self):
        self.assertTrue(HttpClient().rispetta_robots)
        http = HttpClient(retries=0, rate_limit=0.0, rispetta_robots=False)
        sito = _Sito(robots="User-agent: *\nDisallow: /\n")
        http.session.request = sito
        http.get("https://g.example/file.csv")
        self.assertEqual(sito.chieste, ["https://g.example/file.csv"])


# ------------------------------------------------------------- notizie
class TestNotizie(unittest.TestCase):
    def test_lipper_tolta(self):
        from app.notizie.fonti import FONTI
        self.assertNotIn("lipper", {f.chiave for f in FONTI})
        self.assertFalse(any("lipperalpha" in f.feed for f in FONTI))

    def test_archivio_passa_il_robots_al_client(self):
        from app.notizie.archivio import ArchivioNotizie
        CACHE.azzera()
        with tempfile.TemporaryDirectory() as tmp:
            a = ArchivioNotizie(Path(tmp) / "notizie.json")
            http = mock.Mock()
            http.get.return_value = mock.Mock(text="User-agent: *\nDisallow: /privato/\n")
            ora = datetime(2026, 12, 6, 10, tzinfo=timezone.utc)
            regole = a._robots(http, "https://n.example", ora)
            self.assertFalse(regole.can_fetch(UA, "https://n.example/privato/feed"))
            scarica = mock.Mock()
            self.assertIsNotNone(CACHE.regole("https://n.example", scarica))
            scarica.assert_not_called()
        CACHE.azzera()


# ---------------------------------------------------------------- emittenti
class TestEmittenti(unittest.TestCase):
    def test_registro(self):
        from app.providers.registry import (
            EMITTENTI_SOLO_MANUALI, MANDATORY_PROVIDER_KEYS, build_providers,
        )
        chiavi = [p.key for p in build_providers(None, None)]
        self.assertNotIn("ubs", chiavi)
        self.assertNotIn("wisdomtree", chiavi)
        self.assertIn("xtrackers", chiavi)
        self.assertNotIn("ubs", MANDATORY_PROVIDER_KEYS)
        self.assertEqual(set(EMITTENTI_SOLO_MANUALI), {"UBS ETF", "WisdomTree"})

    def test_inventario_senza_ubs(self):
        from app.catalogo.inventario import EMITTENTI
        self.assertNotIn("ubs", EMITTENTI)
        self.assertIn("xtrackers", EMITTENTI)

    def test_nome_dalla_sitemap(self):
        from app.providers.xtrackers import nome_da_indirizzo, replica_dal_nome
        from app.models.core import ReplicationMethod
        nome = nome_da_indirizzo(
            "https://etf.dws.com/it-it/IE00BJ0KDQ92-msci-world-ucits-etf-1c/", "IE00BJ0KDQ92")
        self.assertEqual(nome, "Xtrackers MSCI World UCITS ETF 1C")
        nome = nome_da_indirizzo(
            "https://etf.dws.com/it-it/LU0490618542-s-p-500-swap-ucits-etf-1c/", "LU0490618542")
        self.assertIn("S&P 500 Swap", nome)
        self.assertEqual(replica_dal_nome(nome), ReplicationMethod.SYNTHETIC)
        self.assertEqual(replica_dal_nome("Xtrackers MSCI World UCITS ETF 1C"),
                         ReplicationMethod.UNKNOWN)


@pytest.fixture
def archivio(tmp_path, monkeypatch):
    monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path))
    from app.database.store import Store
    store = Store(tmp_path / "cache.db")
    yield store
    store.close()


def _resolver(store):
    from app.providers.resolver import Resolver
    http = mock.Mock()
    return Resolver(http, store), http


@pytest.mark.parametrize("emittente", ["UBS ETF", "WisdomTree"])
def test_ubs_e_wisdomtree_spiegano_l_import_manuale(archivio, emittente):
    from app.models.core import ETFMetadata, FetchStatus, PortfolioPosition
    isin = "IE00BD4TXV59" if emittente == "UBS ETF" else "IE00BDVPNG13"
    archivio.save_metadata(ETFMetadata(isin, name="Fondo", provider=emittente,
                                       provider_key="123"))
    r, http = _resolver(archivio)
    out = r.refresh(PortfolioPosition(isin, 1000))
    assert out.status == FetchStatus.NOT_SUPPORTED
    assert "Import manuale" in out.message
    http.get.assert_not_called()
    http.request.assert_not_called()


def test_isin_sconosciuto_cita_gli_emittenti_manuali(archivio):
    from app.models.core import FetchStatus, PortfolioPosition
    r, _http = _resolver(archivio)
    r.providers = []
    out = r.refresh(PortfolioPosition("IE00B4L5Y983", 1000))
    assert out.status == FetchStatus.NOT_SUPPORTED
    assert "UBS, WisdomTree e Fidelity" in out.message


def test_fonte_manuale_per_la_finestra(archivio):
    from app.models.core import ETFMetadata
    from app.service import AppService
    archivio.save_metadata(ETFMetadata("IE00BJ0KDQ92", name="Xtrackers MSCI World UCITS ETF 1C",
                                       provider="Xtrackers / DWS", provider_key="IE00BJ0KDQ92"))
    archivio.save_metadata(ETFMetadata("IE00BD4TXV59", name="UBS", provider="UBS ETF"))
    archivio.save_metadata(ETFMetadata("IE00B4L5Y983", name="iShares",
                                       provider="iShares / BlackRock"))
    svc = AppService(store=archivio, http=mock.Mock())
    x = svc.fonte_manuale("IE00BJ0KDQ92")
    assert x["emittente"] == "Xtrackers / DWS"
    assert "/etfdata/" in x["url"] and x["file"] == "Constituent_IE00BJ0KDQ92"
    assert "robots.txt" in x["motivo"]
    u = svc.fonte_manuale("IE00BD4TXV59")
    assert u["url"] is None and "UBS" in u["motivo"]
    assert svc.fonte_manuale("IE00B4L5Y983") is None
    assert svc.fonte_manuale("LU0000000000") is None
    svc.http.get.assert_not_called()


# --------------------------------------------------------- import del file DWS
def test_file_dws_riconosciuto_e_importato(archivio, tmp_path):
    import shutil
    from app.models.core import ETFMetadata, FetchStatus, ReplicationMethod
    from app.providers.manual import ManualProvider, formato_riconosciuto, read_table
    rows, fmt = read_table(FIX / "xtrackers_constituent.xlsx")
    assert fmt == "xlsx" and formato_riconosciuto(rows) == "xtrackers"
    rows, _ = read_table(FIX / "spdr_holdings.xlsx")
    assert formato_riconosciuto(rows) is None
    path = tmp_path / "Constituent_IE00BJ0KDQ92.xlsx"
    shutil.copy(FIX / "xtrackers_constituent.xlsx", path)
    meta = ETFMetadata("IE00BJ0KDQ92", name="Xtrackers MSCI World UCITS ETF 1C",
                       replication=ReplicationMethod.PHYSICAL)
    snap = ManualProvider.import_file("IE00BJ0KDQ92", path, mapping={}, header_row=0, meta=meta)
    assert snap.status == FetchStatus.MANUAL
    assert snap.n_holdings == 1268
    assert abs(snap.sum_weights - 100) < 0.01                  # frazioni -> percentuali
    assert snap.holdings_date == date(2026, 9, 13)
    assert snap.lookthrough_reliable()


def test_file_di_un_altro_etf_rifiutato(tmp_path):
    import shutil
    from app.providers.base import ProviderError
    from app.providers.manual import ManualProvider, controlla_nome_file, isin_dal_nome_file
    path = tmp_path / "Constituent_LU0274211480 (1).xlsx"
    shutil.copy(FIX / "xtrackers_constituent.xlsx", path)
    assert isin_dal_nome_file(path) == "LU0274211480"
    assert isin_dal_nome_file(tmp_path / "posizioni.xlsx") is None
    controlla_nome_file("LU0274211480", path)
    with pytest.raises(ProviderError, match="LU0274211480"):
        ManualProvider.import_file("IE00BJ0KDQ92", path, mapping={}, header_row=0)


def test_trova_download(tmp_path):
    from app.gui.dialogs import trova_download
    prima = time.time() - 100
    vecchio = tmp_path / "Constituent_IE00BJ0KDQ92.xlsx"
    vecchio.write_bytes(b"x")
    os.utime(vecchio, (prima - 1000, prima - 1000))
    assert trova_download(str(tmp_path), "Constituent_IE00BJ0KDQ92", prima) is None
    (tmp_path / "Constituent_IE00BJ0KDQ92 (1).xlsx.crdownload").write_bytes(b"x")
    (tmp_path / "Constituent_IE00BJ0KDQ92.pdf").write_bytes(b"x")
    assert trova_download(str(tmp_path), "Constituent_IE00BJ0KDQ92", prima) is None
    nuovo = tmp_path / "constituent_ie00bj0kdq92 (1).xlsx"
    nuovo.write_bytes(b"x")
    assert trova_download(str(tmp_path), "Constituent_IE00BJ0KDQ92", prima) == str(nuovo)
    assert trova_download(str(tmp_path / "manca"), "Constituent_", prima) is None
    assert trova_download(str(tmp_path), "", prima) is None


# ------------------------------------------------------------- finestra
@pytest.fixture
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def test_finestra_import_con_il_sito_dell_emittente(qapp, tmp_path, monkeypatch):
    import shutil
    from app.gui.dialogs import ManualImportDialog
    fonte = {"emittente": "Xtrackers / DWS", "motivo": "Motivo.", "istruzioni": "Istruzioni.",
             "url": "https://etf.dws.com/etfdata/export/GBR/ENG/excel/product/constituent/"
                    "IE00BJ0KDQ92/",
             "file": "Constituent_IE00BJ0KDQ92"}
    d = ManualImportDialog("IE00BJ0KDQ92", fonte=fonte)
    try:
        assert d.btn_sito is not None
        aperti = []
        monkeypatch.setattr("PySide6.QtGui.QDesktopServices.openUrl",
                            lambda url: aperti.append(url.toString()) or True)
        monkeypatch.setattr(ManualImportDialog, "cartella_download",
                            staticmethod(lambda: str(tmp_path)))
        d._apri_sito()
        assert aperti == [fonte["url"]]
        assert d._timer.isActive()
        shutil.copy(FIX / "xtrackers_constituent.xlsx", tmp_path / "Constituent_IE00BJ0KDQ92.xlsx")
        d._cerca_download()                 # prima lettura della dimensione
        assert d.path is None
        d._cerca_download()                 # dimensione stabile: file caricato
        assert d.path == str(tmp_path / "Constituent_IE00BJ0KDQ92.xlsx")
        assert d.formato == "xtrackers"
        assert not d._timer.isActive()
        assert not d.map_box.isEnabled()
        assert "Constituent_IE00BJ0KDQ92.xlsx" in d.stato_download.text()
        accettato = []
        monkeypatch.setattr(d, "accept", lambda: accettato.append(True))
        d._accept()
        assert accettato == [True]
    finally:
        d.done(0)
        d.deleteLater()


def test_finestra_import_senza_fonte_come_prima(qapp):
    from app.gui.dialogs import ManualImportDialog
    d = ManualImportDialog("IE00B4L5Y983")
    try:
        assert d.btn_sito is None
        assert d.formato is None
        assert d.map_box.isEnabled()
    finally:
        d.done(0)
        d.deleteLater()
