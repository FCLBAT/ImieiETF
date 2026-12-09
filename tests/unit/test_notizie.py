"""Notizie ETF (dalla 1.7.0): lettura dei feed, filtri, sicurezza, archivio, finestra.

I feed qui sotto sono SINTETICI: riproducono la struttura dei feed veri delle
fonti (RSS 2.0 di WordPress, RSS del Financial Times, Atom, RSS dell'ESMA con
i campi Drupal nel sommario) con testi inventati. Nessuna richiesta in rete.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from app.networking.http import HttpError
from app.notizie import fonti as F
from app.notizie.archivio import ArchivioNotizie, INTERVALLO_MINIMO, MAX_CRAWL_DELAY
from app.notizie.lettore import (
    FeedNonValido, Notizia, dominio_ammesso, leggi_data, leggi_feed, testo_pulito,
)

ORA = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)


def _rss_wordpress(dominio: str, voci: list[tuple[str, str, str, str]]) -> bytes:
    """voci: (titolo, percorso, data RFC 822, sommario)."""
    items = "".join(
        f"""<item>
  <title>{t}</title>
  <link>https://www.{dominio}/{p}/</link>
  <dc:creator><![CDATA[Redazione Prova]]></dc:creator>
  <pubDate>{d}</pubDate>
  <category><![CDATA[Notizie]]></category><category><![CDATA[Mercati]]></category>
  <guid isPermaLink="false">https://www.{dominio}/?p={i}</guid>
  <description><![CDATA[<p>{s}</p><p>The post <a href="https://www.{dominio}/{p}/">{t}</a>
  appeared first on <a href="https://www.{dominio}">Sito</a>.</p>]]></description>
</item>""" for i, (t, p, d, s) in enumerate(voci))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"
     xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel><title>Prova</title><link>https://www.{dominio}/</link>{items}</channel></rss>""".encode()


ATOM = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Prova Atom</title>
  <entry>
    <title type="html">Nuovo ETF &lt;b&gt;UCITS&lt;/b&gt; sulle obbligazioni</title>
    <link rel="self" href="https://www.etfexpress.com/self/1"/>
    <link rel="alternate" href="https://www.etfexpress.com/2026/12/05/nuovo-etf/"/>
    <id>tag:etfexpress.com,2026:1</id>
    <updated>2026-12-05T08:30:00Z</updated>
    <author><name>Autore Atom</name></author>
    <summary>Un emittente quota su Xetra un ETF di Amundi.</summary>
  </entry>
</feed>"""

ESMA = b"""<?xml version="1.0" encoding="utf-8"?>
<rss xmlns:dc="http://purl.org/dc/elements/1.1/" version="2.0" xml:base="https://www.esma.europa.eu/">
<channel><title>ESMA</title><link>https://www.esma.europa.eu/</link>
<item>
  <title>ESMA publishes guidelines on fund names</title>
  <link>https://www.esma.europa.eu/press-news/esma-news/esma-publishes-guidelines-fund-names</link>
  <description>&lt;span class="field field--name-title"&gt;ESMA publishes guidelines on fund names&lt;/span&gt;
&lt;span class="field field--name-created"&gt;&lt;time datetime="2026-12-01T09:37:45+01:00" class="datetime"&gt;01 December 2026&lt;/time&gt;&lt;/span&gt;
&lt;div class="field field--name-field-news-section field__items"&gt;
  &lt;div class="field__item"&gt;Investment management&lt;/div&gt;
&lt;/div&gt;
&lt;div class="clearfix text-formatted field field--name-field-news-introduction field__item"&gt;&lt;p&gt;The European Securities and Markets Authority publishes guidelines for UCITS funds.&lt;/p&gt;
&lt;/div&gt;
&lt;div class="field field--name-field-news-body"&gt;&lt;p&gt;Testo lungo che non va nel sommario.&lt;/p&gt;&lt;/div&gt;</description>
  <dc:creator>esma</dc:creator>
  <guid isPermaLink="false">1001 at https://www.esma.europa.eu</guid>
</item>
<item>
  <title>ESMA Board of Supervisors meeting calendar</title>
  <link>https://www.esma.europa.eu/press-news/esma-news/board-calendar</link>
  <description>Calendar of the Board for the next year.</description>
  <pubDate>Mon, 30 Nov 2026 09:00:00 +0100</pubDate>
</item>
</channel></rss>"""


class TestTestoEDate(unittest.TestCase):
    def test_testo_pulito_toglie_html_e_frasi_di_servizio(self):
        t = testo_pulito("<p>Primo &amp; secondo.</p><script>x()</script>"
                         "<p>L'articolo Titolo proviene da ETFWorld.</p>")
        self.assertEqual(t, "Primo & secondo.")
        self.assertEqual(testo_pulito("Testo [&hellip;]"), "Testo")
        self.assertEqual(testo_pulito("Testo. Read more"), "Testo.")
        lungo = testo_pulito("parola " * 400, massimo=100)
        self.assertLessEqual(len(lungo), 102)
        self.assertTrue(lungo.endswith("…"))
        self.assertEqual(testo_pulito(None), "")

    def test_date_dei_feed_in_utc(self):
        self.assertEqual(leggi_data("Fri, 04 Dec 2026 16:09:19 +0000"),
                         datetime(2026, 12, 4, 16, 9, 19, tzinfo=timezone.utc))
        self.assertEqual(leggi_data("2026-12-01T09:37:45+01:00"),
                         datetime(2026, 12, 1, 8, 37, 45, tzinfo=timezone.utc))
        self.assertEqual(leggi_data("2026-12-05T08:30:00Z").hour, 8)
        self.assertEqual(leggi_data("2026-12-05").day, 5)
        self.assertIsNone(leggi_data("ieri"))
        self.assertIsNone(leggi_data(""))

    def test_domini_ammessi(self):
        d = ("etfworld.it",)
        self.assertTrue(dominio_ammesso("https://www.etfworld.it/a", d))
        self.assertTrue(dominio_ammesso("http://etfworld.it/a", d))
        self.assertFalse(dominio_ammesso("https://etfworld.it.esempio.com/a", d))
        self.assertFalse(dominio_ammesso("https://xetfworld.it/a", d))
        self.assertFalse(dominio_ammesso("javascript:alert(1)", d))
        self.assertFalse(dominio_ammesso("file:///C:/x", d))

    def test_emittenti_citati(self):
        self.assertEqual(F.emittenti_citati("iShares e Lyxor (ora Amundi) contro JPM"),
                         ["iShares / BlackRock", "Amundi", "J.P. Morgan"])
        self.assertEqual(F.emittenti_citati("Nessun nome qui"), [])

    def test_filtri_di_pertinenza(self):
        self.assertTrue(F.RE_ETF.search("Nuovi ETF su Borsa Italiana"))
        self.assertTrue(F.RE_ETF.search("fondi indicizzati in crescita"))
        self.assertFalse(F.RE_ETF.search("Il mercato immobiliare a Milano"))
        self.assertFalse(F.RE_FLUSSI.search("Company X reports strong free cash flow"))
        self.assertTrue(F.RE_FLUSSI.search("Weekly fund flows: equity inflows"))
        self.assertTrue(F.RE_VIGILANZA.search("Guidelines on MiFID II costs and charges"))
        self.assertFalse(F.RE_VIGILANZA.search("Board of Supervisors meeting calendar"))

    def test_fonti_ben_formate(self):
        chiavi = [f.chiave for f in F.FONTI]
        self.assertEqual(len(chiavi), len(set(chiavi)))
        for f in F.FONTI:
            self.assertIn(f.tipo, F.TIPI)
            self.assertIn(f.lingua, F.LINGUE)                  # dalla 1.10.0 anche fr, de, es
            self.assertIn(f.lingua, F.ACCEPT_LANGUAGE)
            self.assertTrue(f.feed.startswith("https://"), f.chiave)
            self.assertTrue(dominio_ammesso(f.sito, f.domini), f.chiave)
            self.assertTrue(dominio_ammesso(f.feed, f.domini), f.chiave)


class TestLetturaFeed(unittest.TestCase):
    def test_rss_wordpress_con_filtro_e_pulizia(self):
        fonte = F.PER_CHIAVE["etfworld"]
        feed = _rss_wordpress("etfworld.it", [
            ("Amundi quota un nuovo ETF", "amundi-etf", "Fri, 04 Dec 2026 16:09:19 +0000",
             "Il nuovo fondo indicizzato replica l'indice MSCI World."),
            ("Il commento settimanale", "commento", "Thu, 03 Dec 2026 10:00:00 +0000",
             "Borse in calo, petrolio in rialzo."),
        ])
        notizie = leggi_feed(feed, fonte)
        self.assertEqual(len(notizie), 1)               # il commento non parla di ETF
        n = notizie[0]
        self.assertEqual(n.titolo, "Amundi quota un nuovo ETF")
        self.assertEqual(n.link, "https://www.etfworld.it/amundi-etf/")
        self.assertEqual(n.autore, "Redazione Prova")
        self.assertEqual(n.data, datetime(2026, 12, 4, 16, 9, 19, tzinfo=timezone.utc))
        self.assertEqual(n.sommario, "Il nuovo fondo indicizzato replica l'indice MSCI World.")
        self.assertEqual(n.categorie, ["Notizie", "Mercati"])
        self.assertEqual(n.emittenti, ["Amundi"])
        self.assertEqual(len(n.uid), 20)
        # andata e ritorno nell'archivio
        self.assertEqual(Notizia.from_dict(json.loads(json.dumps(n.to_dict()))), n)

    def test_contenuti_sponsorizzati_esclusi(self):
        fonte = F.PER_CHIAVE["etftrends"]
        feed = _rss_wordpress("etftrends.com", [
            ("ETF flows hit record", "etf-flows", "Fri, 04 Dec 2026 16:09:19 +0000", "Testo."),
            ("Sponsored view on ETFs", "content-hub/issuer/x", "Fri, 04 Dec 2026 15:00:00 +0000",
             "Testo."),
        ])
        self.assertEqual([n.titolo for n in leggi_feed(feed, fonte)], ["ETF flows hit record"])

    def test_atom(self):
        n, = leggi_feed(ATOM, F.PER_CHIAVE["etfexpress"])
        self.assertEqual(n.titolo, "Nuovo ETF UCITS sulle obbligazioni")
        self.assertEqual(n.link, "https://www.etfexpress.com/2026/12/05/nuovo-etf/")
        self.assertEqual(n.autore, "Autore Atom")
        self.assertEqual(n.data, datetime(2026, 12, 5, 8, 30, tzinfo=timezone.utc))
        self.assertEqual(n.emittenti, ["Amundi"])

    def test_esma_sezione_introduzione_e_data_dal_sommario(self):
        notizie = leggi_feed(ESMA, F.PER_CHIAVE["esma"])
        self.assertEqual(len(notizie), 1)              # il calendario non riguarda i fondi
        n = notizie[0]
        self.assertEqual(n.categorie[0], "Investment management")
        self.assertEqual(n.sommario, "The European Securities and Markets Authority publishes "
                                     "guidelines for UCITS funds.")
        self.assertEqual(n.data, datetime(2026, 12, 1, 8, 37, 45, tzinfo=timezone.utc))

    def test_collegamenti_fuori_dalla_fonte_scartati(self):
        feed = _rss_wordpress("altrosito.com", [
            ("ETF in crescita", "etf", "Fri, 04 Dec 2026 16:09:19 +0000", "Testo.")])
        self.assertEqual(leggi_feed(feed, F.PER_CHIAVE["etfworld"]), [])

    def test_documenti_rifiutati(self):
        fonte = F.PER_CHIAVE["etfexpress"]
        bomba = (b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]>'
                 b"<rss><channel><item><title>&b;</title></item></channel></rss>")
        for doc, motivo in ((b"", "vuota"), (bomba, "entit"),
                            (b"<!DOCTYPE html><html><body>Accesso negato</body></html>", "pagina web"),
                            (b"<rss><channel><item>", "XML non leggibile"),
                            (b"<?xml version='1.0'?><opml/>", "non riconosciuto"),
                            (b" " * (5 * 1024 * 1024 + 1), "troppo grande")):
            with self.assertRaises(FeedNonValido) as ctx:
                leggi_feed(doc, fonte)
            self.assertIn(motivo, str(ctx.exception))


# ----------------------------------------------------------------- archivio
class _Risposta:
    def __init__(self, contenuto: bytes):
        self.content = contenuto
        self.text = contenuto.decode("utf-8", "replace")


class _HttpFinto:
    """Risponde con i documenti di `pagine` (url -> bytes, o eccezione)."""

    user_agent = "ETFPortfolioAnalyzer/prova"

    def __init__(self, pagine: dict):
        self.pagine = pagine
        self.richieste: list[str] = []
        self.limiter = mock.Mock()

    def get(self, url, **_kw):
        self.richieste.append(url)
        v = self.pagine.get(url)
        if v is None:
            raise HttpError("HTTP 404", status=404, url=url)
        if isinstance(v, Exception):
            raise v
        return _Risposta(v)

    def close(self):
        pass


def _fonte(chiave="prova", dominio="esempio-notizie.it", filtro=None):
    return F.FonteNotizie(chiave, "Fonte di prova", F.TIPI[0], "it",
                          f"https://www.{dominio}/feed/", f"https://www.{dominio}/",
                          (dominio,), "Fonte inventata per le prove.", filtro=filtro)


class TestArchivio(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.percorso = Path(self.dir.name) / "notizie.json"
        self.fonte = _fonte()
        self.feed = _rss_wordpress("esempio-notizie.it", [
            ("ETF uno", "uno", "Fri, 04 Dec 2026 16:00:00 +0000", "Primo."),
            ("ETF due", "due", "Thu, 03 Dec 2026 16:00:00 +0000", "Secondo.")])

    def tearDown(self):
        self.dir.cleanup()

    def _archivio(self):
        return ArchivioNotizie(self.percorso, fonti=(self.fonte,))

    def test_lettura_salvataggio_e_intervallo_minimo(self):
        http = _HttpFinto({self.fonte.feed: self.feed,
                           "https://www.esempio-notizie.it/robots.txt": b"User-agent: *\nAllow: /\n"})
        a = self._archivio()
        self.assertTrue(a.da_aggiornare(ORA))
        e = a.aggiorna(http, ora=ORA)
        self.assertEqual([n.titolo for n in e.notizie], ["ETF uno", "ETF due"])
        self.assertEqual((e.nuove, e.lette_ora, e.recenti), (2, ["prova"], []))
        self.assertTrue(self.percorso.exists())
        self.assertFalse(a.da_aggiornare(ORA + timedelta(hours=1)))
        # riaperto: le notizie restano; entro 30 minuti la fonte non si rilegge
        b = self._archivio()
        self.assertEqual(len(b.notizie()), 2)
        http.richieste.clear()
        e = b.aggiorna(http, ora=ORA + INTERVALLO_MINIMO - timedelta(minutes=1))
        self.assertEqual((http.richieste, e.recenti, e.nuove), ([], ["prova"], 0))
        # con "Aggiorna" dell'utente bastano 5 minuti; robots.txt non si rilegge (24 ore)
        e = b.aggiorna(http, manuale=True, ora=ORA + timedelta(minutes=6))
        self.assertEqual(http.richieste, [self.fonte.feed])
        self.assertEqual(e.nuove, 0)

    def test_fonte_in_errore_non_cancella_le_notizie(self):
        robots = {"https://www.esempio-notizie.it/robots.txt": b""}
        a = self._archivio()
        a.aggiorna(_HttpFinto({self.fonte.feed: self.feed, **robots}), ora=ORA)
        http = _HttpFinto({self.fonte.feed: HttpError("HTTP 403", status=403), **robots})
        e = a.aggiorna(http, ora=ORA + timedelta(hours=3))
        self.assertEqual(len(e.notizie), 2)
        s = e.stati["prova"]
        self.assertIn("403", s.errore)
        self.assertEqual(s.ultima_lettura_ok, ORA)
        self.assertEqual(e.fonti_in_errore, [s])
        # una pagina web al posto del feed
        http = _HttpFinto({self.fonte.feed: b"<!DOCTYPE html><html></html>", **robots})
        e = a.aggiorna(http, ora=ORA + timedelta(hours=6))
        self.assertIn("pagina web", e.stati["prova"].errore)
        self.assertEqual(len(e.notizie), 2)

    def test_robots_txt_rispettato(self):
        http = _HttpFinto({self.fonte.feed: self.feed,
                           "https://www.esempio-notizie.it/robots.txt":
                               b"User-agent: *\nDisallow: /feed/\n"})
        e = self._archivio().aggiorna(http, ora=ORA)
        self.assertNotIn(self.fonte.feed, http.richieste)       # feed mai richiesto
        self.assertIn("robots.txt", e.stati["prova"].errore)
        self.assertEqual(e.notizie, [])

    def test_robots_assente_consente_errore_del_server_no(self):
        # 404 (assente): nessun divieto
        e = self._archivio().aggiorna(_HttpFinto({self.fonte.feed: self.feed}), ora=ORA)
        self.assertEqual(len(e.notizie), 2)
        self.percorso.unlink()
        # 503: il sito non si legge in questo giro
        http = _HttpFinto({self.fonte.feed: self.feed,
                           "https://www.esempio-notizie.it/robots.txt":
                               HttpError("HTTP 503", status=503)})
        e = self._archivio().aggiorna(http, ora=ORA)
        self.assertNotIn(self.fonte.feed, http.richieste)
        self.assertIn("robots.txt", e.stati["prova"].errore)

    def test_crawl_delay_rispettato_con_un_massimo(self):
        http = _HttpFinto({self.fonte.feed: self.feed,
                           "https://www.esempio-notizie.it/robots.txt":
                               b"User-agent: *\nCrawl-delay: 120\n"})
        self._archivio().aggiorna(http, ora=ORA)
        http.limiter.set_host_interval.assert_called_once_with("www.esempio-notizie.it",
                                                               MAX_CRAWL_DELAY)

    def test_offline_nessuna_richiesta(self):
        http = _HttpFinto({})
        e = self._archivio().aggiorna(http, offline=True, ora=ORA)
        self.assertTrue(e.offline)
        self.assertEqual(http.richieste, [])

    def test_pulizia_delle_notizie_vecchie_e_archivio_rovinato(self):
        vecchio = _rss_wordpress("esempio-notizie.it", [
            ("ETF vecchio", "vecchio", "Mon, 01 Jan 2024 10:00:00 +0000", "Vecchio.")])
        robots = {"https://www.esempio-notizie.it/robots.txt": b""}
        a = self._archivio()
        a.aggiorna(_HttpFinto({self.fonte.feed: vecchio, **robots}),
                   ora=datetime(2024, 1, 10, tzinfo=timezone.utc))
        self.assertEqual(len(a.notizie()), 1)
        a.aggiorna(_HttpFinto({self.fonte.feed: self.feed, **robots}), ora=ORA)
        self.assertEqual([n.titolo for n in a.notizie()], ["ETF uno", "ETF due"])
        self.percorso.write_text("{non e' json", encoding="utf-8")
        self.assertEqual(self._archivio().notizie(), [])

    def test_interruzione_alla_chiusura_della_finestra(self):
        e = self._archivio().aggiorna(_HttpFinto({}), annullato=lambda: True, ora=ORA)
        self.assertTrue(e.interrotto)
        self.assertEqual(e.lette_ora, [])

    def test_le_richieste_non_contengono_dati_del_portafoglio(self):
        http = _HttpFinto({self.fonte.feed: self.feed})
        self._archivio().aggiorna(http, ora=ORA)
        for url in http.richieste:
            self.assertNotRegex(url, r"[A-Z]{2}[A-Z0-9]{9}\d")      # nessun ISIN


class TestGuida(unittest.TestCase):
    """La guida descrive le stesse fonti e le stesse regole del programma."""

    def test_capitolo_notizie(self):
        import html as _html
        import re
        from app.notizie import archivio
        radice = Path(__file__).resolve().parents[2]
        testo = (radice / "resources" / "guida" / "guida.html").read_text(encoding="utf-8")
        i = testo.index('<h2 id="notizie">')
        cap = _html.unescape(testo[i:testo.index("<h2 ", i + 10)])
        for f in F.FONTI:
            self.assertIn(f.nome, cap, f.chiave)
        # una riga per fonte nella tabella «Le fonti» (dalla 1.8.0 il capitolo ha
        # anche la tabella delle notizie in evidenza)
        j = cap.index("<h3>Le fonti</h3>")
        tabella = cap[j:cap.index("</table>", j)]
        self.assertEqual(len(re.findall(r"<tr><td><b>", tabella)), len(F.FONTI))
        self.assertIn(f"più di {int(archivio.ETA_AGGIORNAMENTO_AUTOMATICO.total_seconds() // 3600)} ore",
                      cap)
        self.assertIn(f"{int(archivio.INTERVALLO_MINIMO_MANUALE.total_seconds() // 60)} minuti", cap)
        self.assertIn(f"per {archivio.CONSERVAZIONE.days}", cap)
        self.assertIn("robots.txt", cap)
        sorgente = (radice / "app" / "gui" / "main_window.py").read_text(encoding="utf-8")
        self.assertIn('act(tr("Notizie ETF")', sorgente)        # dalla 1.9.0 dentro tr()
        self.assertIn('"Ctrl+Shift+N"', sorgente)
        self.assertIn("Ctrl+Maiusc+N", cap)


# ------------------------------------------------------------------ finestra
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
    QT = True
except Exception:                                      # pragma: no cover
    QT = False


class _Impostazioni:
    valori: dict = {}

    def __init__(self, *a, **k):
        pass

    def value(self, chiave, predefinito=None, type=None):  # noqa: A002
        v = self.valori.get(chiave, predefinito)
        if type is bool and isinstance(v, str):
            return v.lower() == "true"
        return v

    def setValue(self, chiave, valore):  # noqa: N802
        self.valori[chiave] = valore


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestFinestraNotizie(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.vecchio = os.environ.get("ETFPA_DATA_DIR")
        os.environ["ETFPA_DATA_DIR"] = self.dir.name
        _Impostazioni.valori = {}
        self.patch = mock.patch("app.gui.impostazioni.qsettings", _Impostazioni)
        self.patch.start()
        adesso = datetime.now(timezone.utc)
        voci = []
        for i, (fonte, titolo, giorni) in enumerate((
                ("etfworld", "Amundi lancia un ETF", 1),
                ("ft_etfhub", "iShares cuts fees", 2),
                ("esma", "ESMA guidelines on UCITS", 3),
                ("etfexpress", "Old ETF story", 60))):
            voci.append((fonte, Notizia(fonte=fonte, titolo=titolo,
                                        link=F.PER_CHIAVE[fonte].sito + f"articolo-{i}",
                                        data=adesso - timedelta(days=giorni),
                                        sommario=f"Sommario {i}", uid=f"u{i}",
                                        emittenti=F.emittenti_citati(titolo))))
        dati = {"versione": 1, "robots": {}, "fonti": {}}
        for fonte, n in voci:
            dati["fonti"].setdefault(fonte, {"voci": [], "ultima_lettura_ok": adesso.isoformat(),
                                             "ultimo_tentativo": adesso.isoformat()})
            dati["fonti"][fonte]["voci"].append(n.to_dict())
        from app.notizie.archivio import percorso_archivio
        percorso_archivio().write_text(json.dumps(dati), encoding="utf-8")
        from app.models.core import Portfolio, PortfolioPosition
        self.service = mock.Mock(portfolio=Portfolio([PortfolioPosition("LU1681043599", 1000.0,
                                                                        label="Amundi MSCI World")]))
        self.service.metadati.return_value = {}

    def tearDown(self):
        self.patch.stop()
        if self.vecchio is None:
            os.environ.pop("ETFPA_DATA_DIR", None)
        else:
            os.environ["ETFPA_DATA_DIR"] = self.vecchio
        self.dir.cleanup()

    def _finestra(self):
        from app.gui.notizie_dialog import NotizieDialog
        d = NotizieDialog(self.service, offline=lambda: True)
        self.addCleanup(d.close)
        return d

    def _titoli(self, d):
        return [d.modello.object_at(d.proxy.mapToSource(d.proxy.index(r, 0)).row()).titolo
                for r in range(d.proxy.rowCount())]

    def test_filtri(self):
        d = self._finestra()
        # periodo iniziale: 30 giorni, dalla piu' recente
        self.assertEqual(self._titoli(d), ["Amundi lancia un ETF", "iShares cuts fees",
                                           "ESMA guidelines on UCITS"])
        d.f_periodo.setCurrentIndex(d.f_periodo.count() - 1)        # tutto l'archivio
        self.assertEqual(len(self._titoli(d)), 4)
        d.f_lingua.setCurrentIndex(d.f_lingua.findData("it"))
        self.assertEqual(self._titoli(d), ["Amundi lancia un ETF"])
        d.f_lingua.setCurrentIndex(0)
        d.f_tipo.setCurrentIndex(d.f_tipo.findData("Vigilanza"))
        self.assertEqual(self._titoli(d), ["ESMA guidelines on UCITS"])
        d.f_tipo.setCurrentIndex(0)
        d.cerca.setText("ishares")
        self.assertEqual(self._titoli(d), ["iShares cuts fees"])
        d.cerca.clear()
        # "Solo il mio portafoglio": l'ETF in portafoglio e' di Amundi
        self.assertIn("(1 ETF)", d.f_miei.text())
        d.f_miei.setChecked(True)
        self.assertEqual(self._titoli(d), ["Amundi lancia un ETF"])
        self.assertIn("4 in archivio", d.conteggio.text())

    def test_dettaglio_e_collegamenti(self):
        from PySide6.QtCore import QUrl
        d = self._finestra()
        self.assertEqual(d.selezionata().titolo, "Amundi lancia un ETF")
        html = d.dettaglio.toHtml()
        self.assertIn("Sommario 0", html)
        self.assertIn("nel tuo portafoglio", html)
        with mock.patch("app.gui.notizie_dialog.QDesktopServices.openUrl") as apri:
            d._apri_url(QUrl("https://www.etfworld.it/articolo-0"))
            d._apri_url(QUrl("https://sito-estraneo.com/x"))
            d._apri_url(QUrl("javascript:alert(1)"))
        self.assertEqual(apri.call_count, 1)
        d.copia_selezionata()
        self.assertIn("https://www.etfworld.it/articolo-0", QApplication.clipboard().text())

    def test_offline_nessuna_lettura_e_preferenze_salvate(self):
        d = self._finestra()
        with mock.patch("app.notizie.archivio.ArchivioNotizie.aggiorna") as agg:
            d.aggiorna(manuale=True)
        agg.assert_not_called()
        self.assertIn("modalità offline", d.conteggio.text())
        d.f_periodo.setCurrentIndex(d.f_periodo.findData(7))
        d.close()
        self.assertEqual(_Impostazioni.valori["notizie/periodo"], 7)
        self.assertIn("notizie/ultima_visita", _Impostazioni.valori)

    def test_esito_mostra_le_notizie_nuove(self):
        from app.notizie.archivio import ArchivioNotizie
        d = self._finestra()
        esito = ArchivioNotizie().esito()
        esito.lette_ora, esito.nuove = ["etfworld"], 3
        d._fatto(esito)
        self.assertIn("3 notizie nuove", d.conteggio.text())
        self.assertTrue(d.btn_aggiorna.isEnabled())
        self.assertFalse(d.progresso.isVisible())


if __name__ == "__main__":
    unittest.main()
