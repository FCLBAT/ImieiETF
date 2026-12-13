"""Versione 1.14.0, controllo di sicurezza e privacy prima della pubblicazione.

* app/gui/testo_sicuro.py: un nome di società, un messaggio o una notizia scritti da altri si
  vedono così come sono; non diventano mai immagini o collegamenti (un'immagine su un server
  di rete farebbe dire a Windows il nome dell'utente e del PC a quel server);
* suggerimenti a comparsa di tabelle, grafici e mappa, pagina «Qualità dei dati», finestra
  degli avvisi e finestre di errore passano tutti da lì;
* app/networking/http.py: nessuna credenziale del PC (.netrc) ai siti, i token restano al sito
  che li ha dati, mai da HTTPS a HTTP dopo un rinvio, certificati sempre controllati;
* app/utils/xlsxread.py e app/utils/xml_sicuro.py: un file Excel che aperto diventa enorme
  o che ha parti XML insolite non si legge; l'XML scaricato lo decodifica Python;
* app/segnalazione.py: nel testo della segnalazione non finiscono il nome dell'utente, del PC
  e del proxy, né gli indirizzi di rete;
* app/models/core.py, app/service.py: un portafoglio ricevuto da altri non fa aprire nessun
  percorso e non porta HTML nella finestra; quello salvato non contiene percorsi del PC;
* app/exporters: di un file si scrive solo il nome, mai le cartelle (c'è il nome dell'utente);
* collegamenti solo http(s); librerie senza i difetti di sicurezza noti; flusso della release
  che non lascia la chiave di GitHub nella cartella del codice.

NESSUNA RETE verso l'esterno: il solo server è quello di prova, su questo computer.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova)
import ast
import io
import json
import os
import re
import threading
import zipfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QColor, QImage, Qt, QTextDocument  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QTextBrowser  # noqa: E402

from app import i18n, segnalazione  # noqa: E402
from app.gui import charts, dialogs, mappa  # noqa: E402
from app.exporters.celle import cella_csv, senza_cartelle, testo_excel  # noqa: E402
from app.gui.models import Column, ObjectTableModel  # noqa: E402
from app.gui.testo_sicuro import PaginaSicura, semplice  # noqa: E402
from app.models.core import (  # noqa: E402
    ETFMetadata, FetchStatus, Holding, HoldingsSnapshot, Portfolio, PortfolioPosition)
from app.networking.http import HttpClient, SessioneSicura  # noqa: E402
from app.utils import xlsxread, xml_sicuro  # noqa: E402
from app.utils.parsing import e_indirizzo_web  # noqa: E402

RADICE = Path(__file__).resolve().parents[2]
GUI = RADICE / "app" / "gui"
#: un nome costruito apposta: con l'HTML attivo Windows si collegherebbe a «server-di-prova»
OSTILE = "Societa <img src='file://server-di-prova/cartella/x.png'> & <b>Figli</b>"


@pytest.fixture(autouse=True)
def _italiano():
    i18n.imposta_lingua("it")
    yield
    i18n.imposta_lingua("it")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _visibile(testo: str) -> str:
    """Il testo come lo vede l'utente, se Qt lo mostra con il formato automatico."""
    if not Qt.mightBeRichText(testo):
        return testo
    d = QTextDocument()
    d.setHtml(testo)
    return d.toPlainText()


def _innocuo(testo: str) -> bool:
    return not Qt.mightBeRichText(testo) or "<img" not in testo


# --------------------------------------------------------------- testi da fuori
class TestTestoSemplice:
    @pytest.mark.parametrize("testo", [
        "", "Apple Inc", "AT&T", "S&P 500 & Co", "a < b", "1 < 2 e 3 > 2", "BUNDESREPUB. 2.5% 25",
        "riga uno\nriga due", "Dell'Acqua \"Nord\"", "5 <-> 6"])
    def test_i_testi_normali_non_cambiano(self, testo):
        assert semplice(testo) == testo

    def test_niente_diventa_vuoto(self):
        assert semplice(None) == ""

    @pytest.mark.parametrize("testo", [
        OSTILE, "<b>x</b>", "<a href='file://server/x'>clic</a>", "<script>x</script>",
        "Nome &lt;img&gt;", "prima <img src=x>\nseconda riga"])
    def test_un_testo_che_somiglia_all_html_si_vede_com_e(self, app, testo):
        sicuro = semplice(testo)
        assert _visibile(sicuro) == testo
        assert "<img" not in sicuro and "<a " not in sicuro and "<script" not in sicuro


class TestPaginaSicura:
    @staticmethod
    def _rossa(tmp_path) -> str:
        im = QImage(40, 40, QImage.Format.Format_RGB32)
        im.fill(QColor("red"))
        assert im.save(str(tmp_path / "rossa.png"))
        return QUrl.fromLocalFile(str(tmp_path / "rossa.png")).toString()

    @staticmethod
    def _c_e_rosso(app, w) -> bool:
        w.resize(200, 120)
        w.show()
        app.processEvents()
        g = w.grab().toImage()
        rosso = any(g.pixelColor(x, y) == QColor("red")
                    for x in range(0, g.width(), 4) for y in range(0, g.height(), 4))
        w.close()
        return rosso

    def test_non_carica_immagini(self, app, tmp_path):
        html = f"<p>a <img src='{self._rossa(tmp_path)}'> b</p>"
        normale, sicura = QTextBrowser(), PaginaSicura()
        normale.setHtml(html)
        sicura.setHtml(html)
        assert self._c_e_rosso(app, normale)          # la prova funziona: qui si vede
        assert not self._c_e_rosso(app, sicura)

    def test_etichetta_con_testo_semplice_non_carica_immagini(self, app, tmp_path):
        nome = f"Societa <img src='{self._rossa(tmp_path)}'>"
        assert self._c_e_rosso(app, QLabel(nome))     # il difetto che si vuole evitare
        assert not self._c_e_rosso(app, QLabel(semplice(nome)))

    def test_tutte_le_pagine_del_programma_meno_la_guida(self):
        """Un QTextBrowser normale serve solo alla guida, che ha le sue figure."""
        trovati = []
        for p in sorted(GUI.glob("*.py")):
            for nodo in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
                if isinstance(nodo, ast.Call) and getattr(nodo.func, "id", "") in (
                        "QTextBrowser", "QTextEdit"):
                    trovati.append(p.name)
        assert trovati == ["dialogs.py"]
        assert "self.browser = QTextBrowser()" in (GUI / "dialogs.py").read_text(encoding="utf-8")


class TestDoveCompaionoITesti:
    def test_suggerimenti_delle_tabelle(self, app):
        m = ObjectTableModel([Column("Nome", lambda r: r),
                              Column("Altro", lambda r: "x", tooltip=lambda r: r)], [OSTILE, "AT&T"])
        ruolo = Qt.ItemDataRole.ToolTipRole
        for c in (0, 1):
            assert _visibile(m.data(m.index(0, c), ruolo)) == OSTILE
            assert "<img" not in m.data(m.index(0, c), ruolo)
            assert m.data(m.index(1, c), ruolo) == "AT&T"
        # la cella mostra il testo com'è: le tabelle non interpretano mai l'HTML
        assert m.data(m.index(0, 0), Qt.ItemDataRole.DisplayRole) == OSTILE

    def test_suggerimenti_di_grafici_e_mappa(self):
        """Ogni suggerimento aperto a mano passa da ``semplice`` (o è un testo fisso)."""
        for nome in ("charts.py", "mappa.py", "collegamenti.py"):
            albero = ast.parse((GUI / nome).read_text(encoding="utf-8"))
            chiamate = [n for n in ast.walk(albero) if isinstance(n, ast.Call)
                        and getattr(n.func, "attr", "") == "showText"]
            assert chiamate, nome
            for c in chiamate:
                assert getattr(c.args[1].func, "id", "") in ("semplice", "tr"), (nome, c.lineno)

    def test_suggerimento_del_grafico_da_tastiera(self, app, monkeypatch):
        mostrati = []
        monkeypatch.setattr(charts, "QToolTip", SimpleNamespace(
            showText=lambda _p, t, _w=None: mostrati.append(t), hideText=lambda: None))
        g = charts.HBarChart()
        g.set_data([(OSTILE, 10.0, 1.0)])
        g.resize(400, 300)
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QKeyEvent
        g.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down,
                                  Qt.KeyboardModifier.NoModifier))
        (t,) = mostrati
        assert "<img" not in t and _visibile(t).startswith(OSTILE)
        assert mappa.semplice is semplice

    def test_finestra_degli_avvisi(self, app):
        from app.analytics.controllo import Avviso
        from app.analytics import controllo
        priorita = next(iter(controllo.NOMI_PRIORITA))
        a = Avviso(priorita=priorita, categoria="prova", titolo=OSTILE, dettaglio=OSTILE,
                   azione="nessuna", isin="IE00B4L5Y983")
        d = dialogs.AvvisiDialog()
        try:
            d.mostra([a], quando=datetime(2026, 12, 13, 9, 0))
            for c in range(d.tabella.columnCount()):
                assert "<img" not in d.tabella.item(0, c).toolTip()
            assert "<img" not in d.dettaglio.toHtml()
            assert OSTILE in d.dettaglio.toPlainText()
        finally:
            d.close()

    def test_pagina_qualita(self, app):
        """Nome dell'ETF, messaggio della fonte e note finivano nella pagina come HTML."""
        from app.gui.main_window import MainWindow
        from tests.unit.test_versione_1_14_0 import _analisi, _servizio_finto
        res, _ctl = _analisi()
        e = res.etfs[0]
        e.name = e.message = e.classe_fonte = OSTILE
        e.warnings = [OSTILE]
        res.warnings = [OSTILE]
        win = MainWindow(_servizio_finto())
        try:
            win.result = res
            win._fill_quality()
            assert "<img" not in win.quality.toHtml()
            testo = win.quality.toPlainText()
            assert testo.count(OSTILE) >= 4
        finally:
            win._chiuso = True
            win.close()

    def test_errore_di_un_operazione(self, app, monkeypatch):
        from app.gui.main_window import MainWindow
        from tests.unit.test_versione_1_14_0 import _servizio_finto
        mostrati = []
        monkeypatch.setattr(QMessageBox, "warning",
                            staticmethod(lambda _p, _t, testo, *a, **k: mostrati.append(testo)))
        win = MainWindow(_servizio_finto())
        try:
            win._on_worker_failed(OSTILE)
            win._on_worker_failed("Errore di rete")
        finally:
            win._chiuso = True
            win.close()
        assert _innocuo(mostrati[0]) and _visibile(mostrati[0]) == OSTILE
        assert mostrati[1] == "Errore di rete"

    def test_collegamenti_solo_http(self):
        for buono in ("https://www.ishares.com/x", "http://example.com", " HTTPS://A.B/c"):
            assert e_indirizzo_web(buono)
        for cattivo in (None, "", "file://server/x", "\\\\server\\x", "javascript:alert(1)",
                        "ms-settings:x", "ftp://a/b", "C:\\Windows\\x.exe", "httpx://a"):
            assert not e_indirizzo_web(cattivo)

    def test_dati_ufficiali_senza_collegamento_se_l_indirizzo_non_e_web(self):
        from app.emittente.report import render_published
        base = dict(data=None, riferimento="fondo", completa=True, documento="Documento",
                    verificato_il=None, prossimo_controllo=None, errore_aggiornamento=None, note=[],
                    componenti=[], paesi=[], settori=[])
        buono = SimpleNamespace(fonte_url="https://example.com/a?b=1&c=2", **base)
        cattivo = SimpleNamespace(fonte_url="file://server-di-prova/x", **base)
        assert 'href="https://example.com/a?b=1&amp;c=2"' in render_published({"A": buono})
        assert "href" not in render_published({"A": cattivo})


# ------------------------------------------------------------------------ rete
class _Sito(BaseHTTPRequestHandler):
    ricevute: list[tuple[str, dict]] = []

    def do_GET(self):  # noqa: N802
        type(self).ricevute.append((self.path, dict(self.headers)))
        if self.path == "/rinvio":
            self.send_response(302)
            self.send_header("Location", "/arrivo")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


@pytest.fixture
def sito(monkeypatch):
    for v in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    _Sito.ricevute = []
    server = HTTPServer(("127.0.0.1", 0), _Sito)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()
    t.join(5)


class TestRete:
    def test_nessuna_credenziale_dal_file_netrc(self, sito, tmp_path, monkeypatch):
        import requests
        netrc = tmp_path / "netrc"
        netrc.write_text("default login utente-finto password parola-finta\n", encoding="ascii")
        monkeypatch.setenv("NETRC", str(netrc))
        with requests.Session() as normale:                # la prova funziona: qui partono
            normale.get(sito + "/normale", timeout=10)
        assert "Authorization" in _Sito.ricevute[-1][1]
        _Sito.ricevute.clear()
        c = HttpClient(rispetta_robots=False, rate_limit=0)
        try:
            assert c.get(sito + "/rinvio").content == b"ok"
        finally:
            c.close()
        assert [p for p, _h in _Sito.ricevute] == ["/rinvio", "/arrivo"]
        for _p, h in _Sito.ricevute:
            assert "Authorization" not in h and "Cookie" not in h

    def test_che_cosa_riceve_un_sito(self, sito):
        """Solo il nome tecnico del programma e le intestazioni comuni: nulla del PC."""
        from app.config import APP_VERSION
        c = HttpClient(rispetta_robots=False, rate_limit=0)
        try:
            c.get(sito + "/pagina")
        finally:
            c.close()
        ((_p, h),) = _Sito.ricevute
        assert set(h) == {"Host", "User-Agent", "Accept-Language", "Accept-Encoding",
                          "Cache-Control", "Pragma", "Accept", "Connection"}
        assert h["User-Agent"] == (f"ETFPortfolioAnalyzer/{APP_VERSION} (portfolio look-through "
                                   "tool; contact: local user)")

    def test_il_token_resta_al_sito_che_lo_ha_dato(self, sito):
        c = HttpClient(rispetta_robots=False, rate_limit=0)
        try:
            c.get(sito + "/rinvio", headers={"Authorization": "Bearer prova"})
        finally:
            c.close()
        assert [h.get("Authorization") for _p, h in _Sito.ricevute] == ["Bearer prova"] * 2
        s = SessioneSicura()
        for nuovo, atteso in (("https://a.example/y", True), ("https://altro.example/y", False)):
            richiesta = SimpleNamespace(url=nuovo, headers={"Authorization": "Bearer prova"})
            s.rebuild_auth(richiesta, SimpleNamespace(
                request=SimpleNamespace(url="https://a.example/x")))
            assert ("Authorization" in richiesta.headers) is atteso

    @pytest.mark.parametrize("da, a, atteso", [
        ("https://a.example/x", "http://b.example/y?z=1", "https://b.example/y?z=1"),
        ("https://a.example/x", "http://a.example:80/y", "https://a.example/y"),
        ("https://a.example/x", "https://b.example/y", "https://b.example/y"),
        ("https://a.example/x", "/y", "/y"),
        ("http://a.example/x", "http://b.example/y", "http://b.example/y"),
    ])
    def test_mai_da_https_a_http(self, da, a, atteso):
        import requests
        r = requests.Response()
        r.url, r.status_code = da, 302
        r.headers["Location"] = a
        assert SessioneSicura().get_redirect_target(r) == atteso

    def test_nessun_rinvio(self):
        import requests
        r = requests.Response()
        r.url, r.status_code = "https://a.example/x", 200
        assert SessioneSicura().get_redirect_target(r) is None

    def test_certificati_sempre_controllati(self):
        assert SessioneSicura().verify is True
        for p in (RADICE / "app").rglob("*.py"):
            assert not re.search(r"verify\s*=\s*False|CERT_NONE|_create_unverified",
                                 p.read_text(encoding="utf-8")), p.name

    def test_un_solo_modo_di_andare_in_rete(self):
        """Tutte le richieste passano da SessioneSicura: nessun altro modulo ne apre di sue."""
        for p in (RADICE / "app").rglob("*.py"):
            if p.name == "http.py":
                continue
            t = p.read_text(encoding="utf-8")
            assert not re.search(r"requests\.(?:get|post|Session|request)\(|urlopen\(|"
                                 r"http\.client|socket\.socket", t), p.name


# ---------------------------------------------------------------------- file Excel
def _xlsx(righe=3) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    for i in range(righe):
        wb.active.append([f"Titolo {i}", i])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


class TestFileExcel:
    def test_un_file_normale_si_legge(self):
        righe, _foglio = xlsxread.read_sheet_rows(_xlsx())
        assert righe == [["Titolo 0", 0], ["Titolo 1", 1], ["Titolo 2", 2]]
        assert xlsxread.sheet_names(_xlsx()) == ["Sheet"]

    def test_un_file_che_aperto_diventa_enorme_no(self, tmp_path, monkeypatch):
        from app.importazione.broker import FileNonLeggibile, leggi_file
        b = io.BytesIO(_xlsx())
        with zipfile.ZipFile(b, "a", zipfile.ZIP_DEFLATED) as z:
            z.writestr("xl/zeri.bin", b"\0" * (5 * 1024 * 1024))
        assert len(b.getvalue()) < 100_000                     # piccolo da chiuso
        monkeypatch.setattr(xlsxread, "DIMENSIONE_MASSIMA_APERTO", 4 * 1024 * 1024)
        with pytest.raises(ValueError, match=r"troppo grande \(5 MB\)"):
            xlsxread.read_sheet_rows(b.getvalue())
        f = tmp_path / "grande.xlsx"
        f.write_bytes(b.getvalue())
        with pytest.raises(FileNonLeggibile, match="troppo grande"):
            leggi_file(f)

    def test_limite(self):
        assert xlsxread.DIMENSIONE_MASSIMA_APERTO == 1024 ** 3

    @pytest.mark.parametrize("parte", [
        '<?xml version="1.0" encoding="UTF-16"?><a/>'.encode("utf-16"),
        '<a/>'.encode("utf-16-le"), '<a/>'.encode("utf-16-be"),
        b'<?xml version="1.0" encoding="x-ignota"?><a/>', b'<?xml version="1.0" encoding=""?><a/>',
        b' ' * 3 + '<?xml version="1.0"?><a/>'.encode("utf-16-le"),
        b'<!--' + b'x' * 70000 + b'--><!DOCTYPE a []><a/>', b'<?i <a ?><!DOCTYPE a []><a/>',
        b'<!-- <a> --><!DOCTYPE a []><a/>', b' ' * 70000 + b'<!DOCTYPE a []><a/>',
        b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>'],
        ids=lambda p: repr(p[:24]))
    @pytest.mark.parametrize("nome", ["xl/strana.xml", "xl/media/image1.png"])
    def test_parti_insolite_non_arrivano_al_lettore(self, parte, nome, monkeypatch):
        b = io.BytesIO(_xlsx())
        with zipfile.ZipFile(b, "a") as z:
            z.writestr(nome, parte)
        monkeypatch.setattr(xlsxread, "load_workbook",
                            lambda *a, **k: pytest.fail("il file è arrivato al lettore"))
        with pytest.raises(ValueError, match="per sicurezza non si legge"):
            xlsxread.read_sheet_rows(b.getvalue())

    def test_immagini_e_dati_binari_sono_ammessi(self):
        b = io.BytesIO(_xlsx())
        with zipfile.ZipFile(b, "a") as z:
            z.writestr("xl/media/image1.png", b"\x89PNG\r\n\x1a\n" + bytes(range(256)))
            z.writestr("xl/media/image2.emf", b"\x01\x00\x00\x00" + b"<!DOCTYPE" + b"\x00" * 50)
            z.writestr("xl/printerSettings/printerSettings1.bin", "Stampante".encode("utf-16-le"))
        assert len(xlsxread.read_sheet_rows(b.getvalue())[0]) == 3

    def test_le_parti_scritte_da_excel_sono_ammesse(self):
        for inizio in (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n<a/>',
                       b'\xef\xbb\xbf<?xml version="1.0" encoding="utf-8"?><a/>',
                       b"<?xml version='1.0' encoding='us-ascii'?><a/>", b"<a/>", b"",
                       b'<?xml version="1.0"?><!-- <!DOCTYPE a> --><?mso-application x?><a/>',
                       b'<a><![CDATA[<!DOCTYPE b>]]></a>', b'<a>' + b'x' * 65533):
            assert not xml_sicuro.parte_xml_insolita(inizio), inizio


# ------------------------------------------------------------------- XML dalla rete
class TestXML:
    FEED = ('<?xml version="1.0" encoding="{c}"?><rss><channel><item><title>Novità sugli ETF '
            'azionari</title><link>https://www.etfworld.it/a</link></item></channel></rss>')

    @pytest.mark.parametrize("dichiarata, vera", [
        ("UTF-8", "utf-8"), ("UTF-8", "utf-8-sig"), ("ISO-8859-1", "latin-1"),
        ("windows-1252", "cp1252"), ("UTF-16", "utf-16")])
    def test_ogni_codifica_arriva_al_lettore_come_testo(self, dichiarata, vera, monkeypatch):
        from app.notizie import fonti, lettore
        dati = []
        vero = lettore.ET.fromstring
        monkeypatch.setattr(lettore, "ET", SimpleNamespace(
            fromstring=lambda t: dati.append(t) or vero(t), ParseError=SyntaxError))
        feed = self.FEED.format(c=dichiarata).encode(vera)
        lettore.leggi_feed(feed, fonti.PER_CHIAVE["etfworld"])
        assert len(dati) == 1 and isinstance(dati[0], str) and "Novità sugli ETF" in dati[0]

    def test_entita_rifiutate_anche_lontano_dall_inizio(self):
        from app.notizie import fonti, lettore
        doc = (b'<?xml version="1.0"?><!DOCTYPE rss [' + b" " * 70000
               + b'<!ENTITY a "b">]><rss><channel/></rss>')
        for feed in (doc, doc.decode().encode("utf-16")):
            with pytest.raises(lettore.FeedNonValido, match="entità XML"):
                lettore.leggi_feed(feed, fonti.PER_CHIAVE["etfworld"])

    def test_cambi_della_bce(self):
        from app.analytics.valutazione import leggi_xml_bce
        buono = ('<?xml version="1.0" encoding="UTF-8"?><x><Cube time="2026-12-11">'
                 '<Cube currency="USD" rate="1.1"/></Cube></x>')
        for doc in (buono, buono.encode(), buono.encode("utf-16")):
            (tassi,) = leggi_xml_bce(doc).values()
            assert tassi == {"USD": 1.1}
        assert leggi_xml_bce(b'<!DOCTYPE x [<!ENTITY a "b">]>' + buono[38:].encode()) == {}

    def test_nessun_altro_punto_legge_xml(self):
        usano = {p.name for p in (RADICE / "app").rglob("*.py")
                 if re.search(r"ElementTree|minidom|xml\.sax|expat\b|lxml", p.read_text(encoding="utf-8"))}
        assert usano == {"valutazione.py", "lettore.py"}


# ----------------------------------------------------- portafoglio ricevuto da altri
ISIN, ALTRO = "IE00B4L5Y983", "IE00B5BMR087"
#: percorso di rete scritto in un portafoglio da chi vuole far collegare il PC al suo server
DI_RETE = "\\\\server-di-prova\\cartella\\x.csv"


@pytest.fixture
def servizio(tmp_path, monkeypatch):
    """Il servizio vero con una cartella dati sua, dentro un finto profilo di Windows."""
    from app import config
    from app.database.store import Store
    from app.service import AppService
    dati = tmp_path / "Users" / "utente Rossi" / "AppData" / "dati"
    monkeypatch.setattr(config, "data_dir", lambda: dati, raising=False)
    monkeypatch.setenv("ETFPA_DATA_DIR", str(dati))
    svc = AppService(store=Store(dati / "prova.sqlite3"))
    yield svc
    svc.close()


def _ostile() -> dict:
    return {"name": f"Mio {OSTILE}", "currency": OSTILE, "positions": [
        {"isin": ISIN, "amount": 1000, "label": OSTILE * 20, "provider_hint": {"a": 1},
         "manual_file": DI_RETE, "quote": 5,
         "valutazione": {"nav": 10, "valuta": OSTILE, "fonte_nav": OSTILE}}]}


class TestPortafoglioRicevuto:
    def test_solo_dati_controllati(self):
        pf = Portfolio.from_dict(_ostile())
        (p,) = pf.positions
        assert pf.currency == "EUR"
        assert p.manual_file is None and p.valutazione is None and p.provider_hint is None
        assert len(p.label) == 300 and "\n" not in p.label

    @pytest.mark.parametrize("scritta, letta", [
        ("EUR", "EUR"), (" usd ", "USD"), ("GBX", "GBX"), (None, "EUR"), ("", "EUR"), ("EURO", "EUR"),
        ("E<b", "EUR"), (5, "EUR"), (["EUR"], "EUR"), ("È€R", "EUR")])
    def test_valuta(self, scritta, letta):
        assert Portfolio.from_dict({"currency": scritta, "positions": []}).currency == letta

    def test_nessun_percorso_del_file_viene_aperto(self, servizio, tmp_path, monkeypatch):
        f = tmp_path / "ricevuto.json"
        f.write_text(json.dumps(_ostile()), encoding="utf-8")
        toccati = []

        def osserva(percorso):
            toccati.append(str(percorso))
            return False
        servizio.load_portfolio(f)
        monkeypatch.setattr(os.path, "exists", osserva)
        monkeypatch.setattr(servizio.resolver, "import_manual",
                            lambda _i, percorso, **k: toccati.append(str(percorso)))
        servizio.refresh_all(offline=True)
        servizio._import_manuale_salvato(servizio.portfolio.positions[0])
        assert not [t for t in toccati if "server-di-prova" in t]
        assert servizio.portfolio.positions[0].manual_file is None

    def test_ritrova_il_file_importato_su_questo_pc(self, servizio, tmp_path):
        """Chi riapre un proprio portafoglio non perde l'import manuale già fatto."""
        miei = str(tmp_path / "posizioni.csv")
        servizio.store.save_snapshot(HoldingsSnapshot(
            etf_isin=ISIN, holdings=[Holding(ISIN, "Apple", 100.0)], source_url=miei,
            status=FetchStatus.MANUAL, download_timestamp=datetime.now()))
        f = tmp_path / "p.json"
        for campo, atteso in (({"import_manuale": True}, miei), ({"manual_file": DI_RETE}, miei),
                              ({}, None)):
            f.write_text(json.dumps({"positions": [
                {"isin": ISIN, "amount": 1, **campo},
                {"isin": ALTRO, "amount": 1, **campo}]}), encoding="utf-8")
            uno, due = servizio.load_portfolio(f).positions
            assert uno.manual_file == atteso                  # mai quello scritto nel file
            assert due.manual_file is None                    # qui non era importato

    def test_salvato_senza_percorsi_ma_non_il_salvataggio_automatico(self, servizio, tmp_path):
        mio = r"C:\Users\utente Rossi\Downloads\posizioni.csv"
        servizio.portfolio = Portfolio([PortfolioPosition(ISIN, 1.0, manual_file=mio),
                                        PortfolioPosition(ALTRO, 1.0)])
        testo = servizio.save_portfolio(tmp_path / "mio.json").read_text(encoding="utf-8")
        assert "Rossi" not in testo and "posizioni.csv" not in testo
        uno, due = json.loads(testo)["positions"]
        assert uno["import_manuale"] is True and uno["manual_file"] is None
        assert "import_manuale" not in due
        automatico = servizio.autosave()
        assert json.loads(automatico.read_text(encoding="utf-8"))["positions"][0]["manual_file"] == mio
        servizio.portfolio = Portfolio()
        assert servizio.load_autosave()
        assert servizio.portfolio.positions[0].manual_file == mio

    def test_la_finestra_non_mostra_html(self, app, monkeypatch):
        """Totale sotto la tabella e finestra degli obiettivi: erano etichette con l'HTML."""
        from app.gui.main_window import MainWindow
        from app.gui.obiettivi_dialog import _Gruppo
        from tests.unit.test_versione_1_14_0 import _servizio_finto
        svc = _servizio_finto()
        svc.portfolio = Portfolio.from_dict(_ostile())
        win = MainWindow(svc)
        g = _Gruppo("Prova", [("a", OSTILE)], {}, {}, "spiegazione")
        try:
            win._refresh_portfolio_table()
            assert win.pf_totale.text().endswith("EUR")
            testi = [x.text() for w in (win, g) for x in w.findChildren(QLabel)]
            assert any(_visibile(x) == OSTILE for x in testi)
            assert all(_innocuo(x) for x in testi)
        finally:
            win._chiuso = True
            win.close()


# --------------------------------------------------------- file che si danno ad altri
class TestFileDaCondividere:
    @pytest.mark.parametrize("scritto, resta", [
        (r"C:\Users\utente Rossi\Downloads\posizioni.csv", "posizioni.csv"),
        ("C:/Users/utente Rossi/Downloads/posizioni.csv", "posizioni.csv"),
        (r"c:\users\utente Rossi", ""),
        (r"D:\Dati di Dell'Acqua\x.xlsx", "x.xlsx"),
        (r"\\server\cartella\x.csv", "x.csv"), ("//server/cartella/x.csv", "x.csv"),
        ("File non leggibile (C:\\Users\\utente Rossi\\a b.csv): mostrati i dati",
         "File non leggibile (a b.csv): mostrati i dati"),
        ("[Errno 2] No such file or directory: 'C:\\\\Users\\\\utente Rossi\\\\x.csv'",
         "[Errno 2] No such file or directory: 'x.csv'"),
        ("file:///C:/Users/utente Rossi/x.csv", "file:///x.csv")])
    def test_via_le_cartelle(self, scritto, resta):
        assert senza_cartelle(scritto) == resta
        assert "rossi" not in cella_csv(scritto).lower() and testo_excel(scritto) == resta

    @pytest.mark.parametrize("testo", [
        "", "Apple Inc", "AT&T", "https://www.ishares.com/it/a/b.csv?x=//y", "10:30", "A/B 50/50",
        "Fonte: https://example.com/a", "12/12/2026", "Rapporto 1:2", "http://example.com:8080/a/b"])
    def test_il_resto_non_cambia(self, testo):
        assert senza_cartelle(testo) == testo

    def test_un_nome_di_file_non_diventa_una_formula(self):
        assert cella_csv(r"C:\cartella\=1+1.csv") == "'=1+1.csv"

    def test_esportazioni_senza_il_nome_dell_utente(self, servizio, tmp_path, monkeypatch):
        """CSV, Excel e PDF veri, con dati scaricati e un import manuale sotto il profilo."""
        import main
        from app.exporters import pdf_report
        snaps, _dichiarate = main._snapshot_di_prova()
        miei = r"C:\Users\utente Rossi\Downloads\posizioni.csv"
        for k, (isin, s) in enumerate(snaps.items()):
            s.provider, s.source_url = "Prova", "https://example.com/a.csv"
            s.raw_path = servizio.store.save_raw(isin, "prova", s.holdings_date, b"dati", "csv")
            assert "utente Rossi" in s.raw_path
            if k == 0:
                s.status, s.source_url = FetchStatus.MANUAL, miei
                s.warnings = [f"letto da {miei}"]
            servizio.store.save_snapshot(s)
            servizio.store.save_metadata(ETFMetadata(isin=isin, name=f"ETF {k}"))
        servizio.set_portfolio(Portfolio([PortfolioPosition(i, 1000.0) for i in snaps]))
        servizio.refresh_all(offline=True)
        servizio.reports[ISIN].message = f"non leggibile ({miei}): ecco"
        servizio.analyse()
        nel_pdf = []

        class Paragrafo(pdf_report.Paragraph):
            def __init__(self, testo, *a, **k):
                nel_pdf.append(str(testo))
                super().__init__(testo, *a, **k)
        monkeypatch.setattr(pdf_report, "Paragraph", Paragrafo)
        usciti = tmp_path / "usciti"
        servizio.export_csv(usciti)
        servizio.export_excel(usciti / "a.xlsx")
        servizio.report_pdf(usciti / "a.pdf")
        contenuti = {"pdf": "\n".join(nel_pdf)}
        for f in usciti.iterdir():
            if f.suffix == ".xlsx":
                with zipfile.ZipFile(f) as z:
                    for v in z.namelist():
                        contenuti[f"{f.name}/{v}"] = z.read(v).decode("utf-8", "replace")
            elif f.suffix != ".pdf":
                contenuti[f.name] = f.read_text(encoding="utf-8-sig")
        assert len(contenuti) > 20 and len(nel_pdf) > 50
        for nome, testo in contenuti.items():
            for traccia in ("rossi", "appdata", "downloads", "users"):
                assert traccia not in testo.lower(), (nome, traccia)
        assert "posizioni.csv" in contenuti["data_sources.csv"]      # il nome del file resta
        assert "https://example.com/a.csv" in contenuti["data_sources.csv"]

    def test_messaggio_dell_import_fallito_senza_percorso(self, servizio, tmp_path):
        assente = tmp_path / "Users" / "utente Rossi" / "assente.csv"
        out = servizio.resolver.import_manual(ISIN, str(assente))
        assert out.status == FetchStatus.FAILED
        assert "assente.csv" in out.message and "Rossi" not in out.message


# ------------------------------------------------------------------- segnalazione
class TestSegnalazione:
    @pytest.fixture(autouse=True)
    def _pc_finto(self, monkeypatch):
        monkeypatch.setenv("USERNAME", "utenteprova")
        monkeypatch.setenv("COMPUTERNAME", "PC-DI-PROVA")
        monkeypatch.setenv("USERDOMAIN", "UFFICIOFINTO")
        monkeypatch.delenv("USER", raising=False)
        monkeypatch.setattr(segnalazione, "getproxies",
                            lambda: {"https": "http://proxy.ditta.example:8080"})

    @pytest.mark.parametrize("testo, vietati", [
        ("Accesso negato a UtenteProva su PC-di-prova", ("utenteprova", "pc-di-prova")),
        ("UFFICIOFINTO\\utenteprova non autorizzato", ("ufficiofinto", "utenteprova")),
        ("Unable to connect to proxy (host='proxy.ditta.example', port=8080)", ("ditta",)),
        ("Connessione rifiutata da 203.0.113.20:8080", ("203.0", "8080")),
        ("non risponde 198.51.100.7.", ("198.51.100.7",)),
    ])
    def test_nomi_e_indirizzi_di_rete(self, testo, vietati):
        pulito = segnalazione.ripulisci(testo).lower()
        assert "…" in pulito
        for v in vietati:
            assert v not in pulito

    @pytest.mark.parametrize("testo", [
        "HTTP 404", "Somma dei pesi bassa (12.50%)", "Versione 1.14.0", "utenteprovato",
        "403 Forbidden: la fonte rifiuta l'accesso automatico."])
    def test_il_resto_non_cambia(self, testo):
        assert segnalazione.ripulisci(testo) == testo

    def test_indirizzo_intero(self):
        from urllib.parse import unquote
        u = unquote(segnalazione.indirizzo_guasto(
            "iShares / BlackRock", "IE00B4L5Y983",
            r"Errore di utenteprova: 'C:\Users\utente Rossi\AppData\x' sul PC-DI-PROVA "
            "(203.0.113.20)")).lower()
        for v in ("utenteprova", "pc-di-prova", "203.0", "appdata", "rossi", "c:"):
            assert v not in u
        assert "ie00b4l5y983" in u and "ishares" in u

    def test_proxy_scritto_senza_protocollo_o_assente(self, monkeypatch):
        monkeypatch.setattr(segnalazione, "getproxies", lambda: {"http": "proxy.ditta.example:3128"})
        assert "ditta" not in segnalazione.ripulisci("host proxy.ditta.example spento")
        monkeypatch.setattr(segnalazione, "getproxies", dict)
        assert segnalazione.ripulisci("host x spento") == "host x spento"


# ----------------------------------------------------------- librerie e release
class TestLibrerieERelease:
    @staticmethod
    def _fissate() -> dict[str, tuple[int, ...]]:
        righe = (RADICE / "requirements-versioni.txt").read_text(encoding="utf-8").splitlines()
        return {m[1].lower(): tuple(int(x) for x in m[2].split("."))
                for m in (re.match(r"([\w.-]+)==([\d.]+)$", r.strip()) for r in righe) if m}

    def test_versioni_senza_difetti_noti(self):
        v = self._fissate()
        assert v["urllib3"] >= (2, 8, 0)          # CVE-2026-97687, -97688, -97689
        assert v["certifi"] >= (2026, 10, 19)     # CVE-2026-144304

    def test_vale_anche_per_chi_lo_avvia_dal_codice(self):
        requisiti = (RADICE / "requirements.txt").read_text(encoding="utf-8")
        assert re.search(r"(?m)^urllib3>=2\.8\b", requisiti)
        assert re.search(r"(?m)^certifi>=2026\.10\.19\b", requisiti)

    @pytest.mark.parametrize("flusso", ["rilascio.yml", "sentinella.yml"])
    def test_la_chiave_di_github_non_resta_nella_cartella(self, flusso):
        t = (RADICE / ".github" / "workflows" / flusso).read_text(encoding="utf-8")
        assert len(re.findall(r"uses: actions/checkout@", t)) == 1
        assert re.search(r"uses: actions/checkout@\S+  # v7\S+\n        with:\n(?:          #.*\n)*"
                         r"          persist-credentials: false\n", t)
        # ogni azione è indicata con l'impronta del suo codice: un'etichetta si può spostare
        azioni = re.findall(r"(?m)^ +uses: (.+)$", t)
        assert azioni and all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}  # v\d+(?:\.\d+)+", a) for a in azioni)
        # una proposta di modifica o una segnalazione di un estraneo non fa partire nulla
        avvii = re.search(r"(?m)^on:\n((?:  .*\n|\s*\n|#.*\n)+)", t)[1]
        assert set(re.findall(r"(?m)^  ([a-z_]+):", avvii)) <= {"workflow_dispatch", "schedule",
                                                                "push"}
