"""1.8.0: accenti veri, CSV internazionale, Interrompi nel simulatore, notizie in
evidenza sul portafoglio, stati del catalogo scritti dalle versioni precedenti.

Nessuna rete: le notizie arrivano da un archivio scritto dal test, i download
del simulatore da un resolver finto.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import csv
import io
import json
import os
import re
import tempfile
import threading
import tokenize
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

RADICE = Path(__file__).resolve().parents[2]

try:
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication
    QT = True
except Exception:                                  # pragma: no cover
    QT = False


# ------------------------------------------------------------------ accenti
#: parole che, scritte con l'apostrofo al posto dell'accento, non devono più
#: comparire nei testi del programma ("perche'", "e'", "qualita'"...)
_ACCENTATE = re.compile(
    r"(?<![A-Za-z0-9#_'\\])(?:e|E|piu|Piu|PIU|puo|Puo|gia|cosi|Cosi|perche|Perche|PERCHE|cioe|cio|"
    r"pero|finche|ne|[A-Za-z]{2,}ita|[A-Za-z]{2,}ITA|sara|meta|eta|Eta|giu|si|Si)(\\?)'"
    r"(?![A-Za-z])")
#: le stesse parole subito dopo un apostrofo: "c'e'", "com'e'", "l'unita'", "dell'eta'"
_DOPO_APOSTROFO = re.compile(
    r"(?:(?<=[A-Za-z]')|(?<=[A-Za-z]\\'))(?:e|E|eta|[A-Za-z]{2,}ita)(\\?)'(?![A-Za-z])")


def _stringhe(percorso: Path):
    src = percorso.read_text(encoding="utf-8")
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type == tokenize.STRING or t.type == getattr(tokenize, "FSTRING_MIDDLE", -1):
            yield t.start[0], t.string


class TestAccentiVeri(unittest.TestCase):
    def test_nessun_accento_con_l_apostrofo_nei_testi_del_programma(self):
        trovati = []
        for f in sorted((RADICE / "app").rglob("*.py")) + [RADICE / "main.py"]:
            for riga, testo in _stringhe(f):
                corpo = testo
                # togli prefisso e virgolette del letterale
                m = re.match(r"(?is)^[rbuf]*('''|\"\"\"|'|\")(.*)\1$", testo)
                if m:
                    corpo = m.group(2)
                for regola in (_ACCENTATE, _DOPO_APOSTROFO):
                    for mm in regola.finditer(corpo):
                        trovati.append(f"{f.relative_to(RADICE)}:{riga}: {mm.group(0)}")
        self.assertEqual(trovati, [])

    def test_guida_con_le_lettere_accentate(self):
        testo = (RADICE / "resources" / "guida" / "guida.html").read_text(encoding="utf-8")
        resti = [m.group(0) for m in re.finditer(r"(?<![A-Za-z'])[A-Za-z]+[aeiou]'(?![A-Za-z])",
                                                testo) if m.group(0) != "po'"]
        resti += [m.group(0) for m in _DOPO_APOSTROFO.finditer(testo)]
        self.assertEqual(resti, [])

    def test_pulsanti_e_formato_runtime(self):
        from app.utils.formato import accenti
        # i messaggi salvati dalle versioni precedenti si correggono ancora a video
        self.assertEqual(accenti("Qualita' dati, e' piu' recente"), "Qualità dati, è più recente")
        if QT:
            from PySide6.QtWidgets import QDialogButtonBox
            from app.gui.dialogs import italiano
            QApplication.instance() or QApplication([])
            b = italiano(QDialogButtonBox(QDialogButtonBox.StandardButton.Yes))
            self.assertEqual(b.button(QDialogButtonBox.StandardButton.Yes).text(), "Sì")


class TestCatalogoVersioniPrecedenti(unittest.TestCase):
    def test_stato_scritto_con_l_apostrofo_letto_come_oggi(self):
        from app.catalogo import inventario as inv
        from app.database.store import Store
        with tempfile.TemporaryDirectory() as d:
            st = Store(Path(d) / "s.db")
            try:
                inv.salva(st, [inv.VoceCatalogo(isin="IE00B4L5Y983", emittente="iShares",
                                                nome="iShares Core MSCI World")], {"iShares"})
                # come l'avrebbe scritto la 1.7.0
                riga = st.conn.execute("SELECT payload FROM catalogo_etf").fetchone()[0]
                dati = json.loads(riga)
                dati["stato"] = "non piu' nel catalogo (cessato, fuso o ritirato)"
                st.conn.execute("UPDATE catalogo_etf SET payload=?", (json.dumps(dati),))
                st.conn.commit()
                voci = inv.carica(st)
                self.assertEqual(voci[0].stato, inv.STATO_ASSENTE)
                self.assertTrue(voci[0].stato.startswith("non più"))
                # una nuova lettura senza il prodotto non aggiunge una seconda nota
                note_prima = len(voci[0].note)
                inv.salva(st, [], {"iShares"})
                self.assertEqual(len(inv.carica(st)[0].note), note_prima)
            finally:
                st.close()


# ----------------------------------------------------------------- CSV
class TestCsvInternazionale(unittest.TestCase):
    def setUp(self):
        from tests.unit.test_versione_1_7_0_export import _analisi
        self.res, self.snaps, self.pf = _analisi()
        self.dir = tempfile.TemporaryDirectory()
        self.out = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def _leggi(self, nome, separatore):
        with (self.out / nome).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f, delimiter=separatore))

    def test_celle_con_il_punto(self):
        from app.exporters.celle import cella_csv, formato_csv, numero_da_csv
        self.assertEqual(cella_csv(0.125, "."), "0.125")
        self.assertEqual(cella_csv("19.800000", "."), "19.800000")
        self.assertEqual(cella_csv("=1+1", "."), "'=1+1")       # formule sempre neutralizzate
        self.assertEqual(numero_da_csv("1234.5", "."), 1234.5)
        with formato_csv("int"):
            self.assertEqual(cella_csv(12.5), "12.5")
            with formato_csv("it"):
                self.assertEqual(cella_csv(12.5), "12,5")
            self.assertEqual(cella_csv(12.5), "12.5")
        self.assertEqual(cella_csv(12.5), "12,5")                # predefinito: italiano
        with formato_csv("sconosciuto"):
            self.assertEqual(cella_csv(12.5), "12,5")

    def test_esportazione_internazionale(self):
        from app.exporters.celle import formato_csv, numero_da_csv
        from app.exporters.csv_export import export_all
        with formato_csv("int"):
            export_all(self.res, self.snaps, self.out)
        paesi = self._leggi("countries.csv", ",")
        self.assertIn("portfolio_weight", paesi[0])
        totale = sum(numero_da_csv(r["portfolio_weight"], ".") for r in paesi)
        self.assertAlmostEqual(totale, 100.0, places=4)
        for r in paesi:
            self.assertNotIn(",", r["portfolio_weight"])
            float(r["exposure_eur"])                             # punto decimale vero
        # un campo con le virgole resta intero (fra virgolette)
        aziende = self._leggi("companies.csv", ",")
        self.assertTrue(all(len(r) == len(aziende[0]) for r in aziende))
        nomi = [r["HOLDING_NAME"] for r in self._leggi("holdings.csv", ",")]
        self.assertIn("'=HYPERLINK(\"http://esempio.invalid\",\"Apple\")", nomi)
        leggimi = (self.out / "LEGGIMI_export.txt").read_text(encoding="utf-8-sig")
        self.assertIn("FORMATO INTERNAZIONALE", leggimi)
        self.assertIn("pandas.read_csv", leggimi)

    def test_esportazione_italiana_invariata(self):
        from app.exporters.csv_export import export_all
        export_all(self.res, self.snaps, self.out)
        paesi = self._leggi("countries.csv", ";")
        self.assertTrue(all("." not in r["portfolio_weight"] for r in paesi))
        leggimi = (self.out / "LEGGIMI_export.txt").read_text(encoding="utf-8-sig")
        self.assertIn("FORMATO EUROPEO", leggimi)
        self.assertIn("VIRGOLA decimale", leggimi)

    def test_servizio_usa_l_impostazione(self):
        from app.config import SETTINGS
        from app.service import AppService
        svc = AppService.__new__(AppService)
        svc.last_result = self.res
        svc.snapshots = self.snaps
        svc.ripartizioni = {}
        svc.qualita_per_etf = lambda: {}
        svc.dati_report = lambda: None
        svc.controllo = lambda: (_ for _ in ()).throw(RuntimeError("non serve"))
        vecchio = SETTINGS.csv_format
        try:
            SETTINGS.csv_format = "int"
            svc.export_csv(self.out / "a")
            with (self.out / "a" / "countries.csv").open(encoding="utf-8-sig") as f:
                self.assertTrue(f.readline().startswith("country,paese,"))
            # il parametro esplicito vince sull'impostazione
            svc.export_csv(self.out / "b", formato="it")
            with (self.out / "b" / "countries.csv").open(encoding="utf-8-sig") as f:
                self.assertTrue(f.readline().startswith("country;paese;"))
        finally:
            SETTINGS.csv_format = vecchio

    def test_impostazione_salvata_e_valori_non_validi(self):
        from app.config import SETTINGS
        from app.gui import dialogs
        chiavi = {k: p for k, p, _t in dialogs._PERSISTED}
        self.assertEqual(chiavi["export/csv_format"], "csv_format")
        self.assertEqual(chiavi["notizie/con_aggiornamento"], "notizie_con_aggiornamento")
        valori = {"export/csv_format": "xyz"}

        class _Q:
            def contains(self, k):
                return k in valori

            def value(self, k, d=None, type=None):     # noqa: A002
                return valori.get(k, d)

        vecchio = SETTINGS.csv_format
        try:
            with mock.patch("app.gui.impostazioni.qsettings", lambda: _Q()):
                dialogs.load_persisted_settings()
            self.assertEqual(SETTINGS.csv_format, "it")
        finally:
            SETTINGS.csv_format = vecchio


# ---------------------------------------------------------- simulatore
class TestSimulazioneInterrotta(unittest.TestCase):
    def setUp(self):
        from tests.unit.test_versione_1_5_0 import TestServizio150
        self._base = TestServizio150()
        self._base.setUp()
        self.svc, self.st = self._base.svc, self._base.st
        from app.models.core import ETFMetadata
        for isin, nome in (("IE00BK5BQT80", "Vanguard FTSE All-World"),
                           ("IE00B3RBWM25", "Vanguard FTSE All-World High Dividend")):
            self.st.save_metadata(ETFMetadata(isin=isin, name=nome, provider="Vanguard",
                                              provider_key=isin, asset_class="Equity",
                                              aggiornato_il=datetime.now()))
        self.svc.analyse()

    def tearDown(self):
        self._base.tearDown()

    def _posizioni(self):
        return [("IE00B4L5Y983", 6000.0), ("IE00B5BMR087", 4000.0),
                ("IE00BK5BQT80", 5000.0), ("IE00B3RBWM25", 1000.0)]

    def test_interrotta_prima_dei_download(self):
        annulla = threading.Event()
        annulla.set()
        with mock.patch.object(self.svc.resolver, "refresh") as scarica:
            sim = self.svc.simula(self._posizioni(), annulla=annulla)
        scarica.assert_not_called()
        self.assertEqual(sim.non_scaricati, ["IE00BK5BQT80", "IE00B3RBWM25"])
        self.assertTrue(sim.interrotta)
        self.assertEqual({i for i, _m in sim.problemi}, {"IE00BK5BQT80", "IE00B3RBWM25"})
        self.assertAlmostEqual(sim.totale_dopo, 16000.0)        # nell'importo ci sono
        from app.gui.simulatore_dialog import html_simulazione
        self.assertIn("Simulazione interrotta", html_simulazione(sim))

    def test_interrotta_durante_il_primo_download(self):
        from app.models.core import FetchStatus
        from app.providers.resolver import RefreshOutcome
        from tests.unit.test_versione_1_5_0 import TITOLI_A, _snap
        annulla = threading.Event()

        def scarica(pos):
            annulla.set()                   # l'utente preme Interrompi adesso
            return RefreshOutcome(isin=pos.isin, meta=self.st.get_metadata(pos.isin),
                                  snapshot=_snap(pos.isin, TITOLI_A), status=FetchStatus.OK,
                                  message="ok")

        with mock.patch.object(self.svc.resolver, "refresh", side_effect=scarica) as s:
            sim = self.svc.simula(self._posizioni(), annulla=annulla)
        self.assertEqual(s.call_count, 1)                       # l'ETF in corso si completa
        self.assertEqual(sim.non_scaricati, ["IE00B3RBWM25"])
        self.assertNotIn("IE00BK5BQT80", {i for i, _m in sim.problemi})

    def test_senza_interruzione_come_prima(self):
        sim = self.svc.simula(self._posizioni()[:2], offline=True)
        self.assertEqual(sim.non_scaricati, [])
        self.assertFalse(sim.interrotta)


class _ServizioLento:
    """Servizio finto per la finestra del simulatore: la simulazione aspetta
    che la finestra chieda l'interruzione."""

    def __init__(self):
        from app.models.core import Portfolio, PortfolioPosition
        self.portfolio = Portfolio([PortfolioPosition("IE00B4L5Y983", 1000.0)])
        self.store = mock.Mock()
        self.store.get_metadata.return_value = None
        self.partita = threading.Event()
        self.ricevuto = None

    def nomi_etf(self):
        return {"IE00B4L5Y983": "iShares Core MSCI World"}

    def simula(self, posizioni, progress=None, annulla=None):
        from app.analytics.simulatore import Simulazione
        self.ricevuto = annulla
        self.partita.set()
        if progress:
            progress(1, 2, "IE00BK5BQT80", "dati per la simulazione")
        annulla.wait(10)
        return Simulazione(totale_prima=1000.0, totale_dopo=3000.0,
                           problemi=[("IE00BK5BQT80", "non scaricato: simulazione interrotta")],
                           non_scaricati=["IE00BK5BQT80"])


def _attendi(app, condizione, secondi: float = 15.0) -> bool:
    import time
    fine = time.time() + secondi
    while time.time() < fine:
        QThreadPool.globalInstance().waitForDone(30)
        app.processEvents()
        if condizione():
            return True
    return False


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestFinestraSimulatore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_interrompi_mostra_il_confronto_parziale(self):
        from app.gui.simulatore_dialog import SimulatoreDialog
        svc = _ServizioLento()
        d = SimulatoreDialog(svc, QThreadPool.globalInstance())
        d.show()
        self.assertTrue(d.btn_interrompi.isHidden())
        d.nuovo_isin.setText("IE00BK5BQT80")
        d.nuovo_importo.setText("2000")
        d._aggiungi()
        d.simula()
        self.assertFalse(d.btn_interrompi.isHidden())
        self.assertTrue(svc.partita.wait(5))
        d.interrompi()
        self.assertEqual(d.btn_interrompi.text(), "Interruzione...")
        self.assertFalse(d.btn_interrompi.isEnabled())
        self.assertIs(svc.ricevuto, d._annulla)
        self.assertTrue(_attendi(self.app, lambda: not d._in_corso))
        self.assertTrue(d.btn_interrompi.isHidden())
        self.assertIn("Simulazione interrotta", d.stato.text())
        self.assertIn("Simulazione interrotta", d.risultato.toHtml())
        self.assertTrue(d.btn_simula.isEnabled())
        d.close()

    def test_chiudere_ferma_i_download(self):
        from app.gui.simulatore_dialog import SimulatoreDialog
        svc = _ServizioLento()
        d = SimulatoreDialog(svc, QThreadPool.globalInstance())
        d.show()
        d.simula()
        self.assertTrue(svc.partita.wait(5))
        d.reject()                                  # Chiudi, Esc o la X
        self.assertTrue(d._annulla.is_set())
        self.assertTrue(_attendi(self.app, lambda: not d.isVisible()))


# --------------------------------------------------- notizie in evidenza
def _notizia(titolo, sommario="", giorni=1, uid=None):
    from app.notizie.fonti import emittenti_citati
    from app.notizie.lettore import Notizia
    return Notizia(fonte="etfexpress", titolo=titolo, sommario=sommario,
                   link="https://www.etfexpress.com/x", uid=uid or titolo,
                   data=datetime.now(timezone.utc) - timedelta(days=giorni),
                   emittenti=emittenti_citati(f"{titolo} {sommario}"))


def _chiavi():
    from app.models.core import ETFMetadata, PortfolioPosition
    from app.notizie.portafoglio import chiavi_portafoglio
    pos = [PortfolioPosition("IE00B4L5Y983", 1000.0), PortfolioPosition("IE00BK5BQT80", 1000.0),
           PortfolioPosition("IE00B5BMR087", 500.0)]
    meta = {"IE00B4L5Y983": ETFMetadata(isin="IE00B4L5Y983",
                                        name="iShares Core MSCI World UCITS ETF USD (Acc)",
                                        provider="iShares / BlackRock", ticker="SWDA"),
            "IE00BK5BQT80": ETFMetadata(isin="IE00BK5BQT80",
                                        name="Vanguard FTSE All-World UCITS ETF (USD) Acc",
                                        provider="Vanguard", ticker="VWCE"),
            "IE00B5BMR087": ETFMetadata(isin="IE00B5BMR087", name="iShares Core S&P 500",
                                        provider="iShares / BlackRock", ticker="GOLD")}
    return chiavi_portafoglio(pos, meta)


class TestNotizieInEvidenza(unittest.TestCase):
    def test_nome_distintivo(self):
        from app.notizie.portafoglio import nome_distintivo
        self.assertEqual(nome_distintivo("iShares Core MSCI World UCITS ETF USD (Acc)"),
                         "iShares Core MSCI World")
        self.assertEqual(nome_distintivo("Vanguard FTSE All-World UCITS ETF (USD) Acc"),
                         "Vanguard FTSE All-World")
        self.assertEqual(nome_distintivo("SPDR S&P 500 UCITS ETF"), "SPDR S&P 500")
        self.assertIsNone(nome_distintivo("MSCI World UCITS ETF"))     # troppo generico
        self.assertIsNone(nome_distintivo(None))

    def test_etf_emittente_o_niente(self):
        from app.notizie.portafoglio import LIVELLO_EMITTENTE, LIVELLO_ETF, richiamo
        k = _chiavi()
        casi = {
            "iShares Core MSCI World tops $100bn": (LIVELLO_ETF, ("SWDA",)),
            "Flows into VWCE and SWDA hit a record": (LIVELLO_ETF, ("SWDA", "VWCE")),
            "Fund IE00BK5BQT80 cuts its fee": (LIVELLO_ETF, ("VWCE",)),
            "BlackRock launches a new bond ETF": (LIVELLO_EMITTENTE, ()),
            "MSCI World rebalancing: what changes": None,
            "GOLD prices rally as ETFs buy": None,          # ticker che è una parola comune
            "Swda-like products": None,                     # il ticker conta solo in maiuscolo
        }
        for titolo, atteso in casi.items():
            r = richiamo(_notizia(titolo), k)
            if atteso is None:
                self.assertIsNone(r, titolo)
            else:
                self.assertEqual((r.livello, r.etf), atteso, titolo)
        r = richiamo(_notizia("iShares Core MSCI World tops $100bn"), k)
        self.assertIn("iShares / BlackRock", r.emittenti)
        self.assertTrue(r.breve.startswith("★ ETF: SWDA"))
        self.assertIn("ETF del tuo portafoglio", r.spiegazione)

    def test_conteggio_dopo_l_ultima_visita(self):
        from app.notizie.portafoglio import da_segnalare
        k = _chiavi()
        notizie = [_notizia("SWDA record", giorni=1), _notizia("Amundi news", giorni=1),
                   _notizia("BlackRock results", giorni=3), _notizia("SWDA old", giorni=30)]
        self.assertEqual(da_segnalare(notizie, k, None), (1, 1))
        visita = datetime.now(timezone.utc) - timedelta(days=2)
        self.assertEqual(da_segnalare(notizie, k, visita), (1, 0))
        self.assertEqual(da_segnalare(notizie, _chiavi().__class__(), None), (0, 0))


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestNotizieInEvidenzaFinestre(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.vecchio = os.environ.get("ETFPA_DATA_DIR")
        os.environ["ETFPA_DATA_DIR"] = self.dir.name
        from app.notizie.archivio import percorso_archivio
        adesso = datetime.now(timezone.utc)
        voci = [_notizia("SWDA passes $120bn", uid="a"),
                _notizia("Vanguard cuts fees", uid="b", giorni=2),
                _notizia("ESMA on liquidity", uid="c", giorni=3)]
        dati = {"versione": 1, "robots": {}, "fonti": {"etfexpress": {
            "voci": [n.to_dict() for n in voci], "ultima_lettura_ok": adesso.isoformat(),
            "ultimo_tentativo": adesso.isoformat()}}}
        percorso_archivio().write_text(json.dumps(dati), encoding="utf-8")
        from app.models.core import ETFMetadata, Portfolio, PortfolioPosition
        self.service = mock.Mock(portfolio=Portfolio([PortfolioPosition("IE00B4L5Y983", 1000.0),
                                                      PortfolioPosition("IE00BK5BQT80", 900.0)]))
        self.service.metadati.return_value = {
            "IE00B4L5Y983": ETFMetadata(isin="IE00B4L5Y983", name="iShares Core MSCI World",
                                        provider="iShares / BlackRock", ticker="SWDA"),
            "IE00BK5BQT80": ETFMetadata(isin="IE00BK5BQT80", name="Vanguard FTSE All-World",
                                        provider="Vanguard", ticker="VWCE")}

    def tearDown(self):
        if self.vecchio is None:
            os.environ.pop("ETFPA_DATA_DIR", None)
        else:
            os.environ["ETFPA_DATA_DIR"] = self.vecchio
        self.dir.cleanup()

    def test_finestra_colonna_colori_e_filtro(self):
        from app.gui import tema
        from app.gui.notizie_dialog import NotizieDialog
        from PySide6.QtCore import Qt
        d = NotizieDialog(self.service, offline=lambda: True)
        self.addCleanup(d.close)
        col = [d.modello.headerData(c, Qt.Orientation.Horizontal) for c in
               range(d.modello.columnCount())].index("Portafoglio")
        righe = {}
        for r in range(d.proxy.rowCount()):
            n = d.modello.object_at(d.proxy.mapToSource(d.proxy.index(r, 0)).row())
            sfondo = d.proxy.index(r, 0).data(Qt.ItemDataRole.BackgroundRole)
            sfondo = sfondo.color() if hasattr(sfondo, "color") else sfondo
            righe[n.uid] = (d.proxy.index(r, col).data(), sfondo)
        self.assertEqual(righe["a"][0], "★ ETF: SWDA")
        self.assertEqual(righe["a"][1].name(), tema.STATO_NOTA)
        self.assertEqual(righe["b"][0], "Emittente: Vanguard")
        self.assertEqual(righe["b"][1].name(), tema.STATO_INFO)
        self.assertEqual(righe["c"][0], "")
        self.assertIn("1 su ETF del tuo portafoglio", d.conteggio.text())
        d._seleziona_uid("a")
        self.assertIn("Riguarda il tuo portafoglio", d.dettaglio.toHtml())
        d.f_miei.setChecked(True)
        self.assertEqual(d.proxy.rowCount(), 2)
        self.assertIn("(2 ETF)", d.f_miei.text())

    def test_pulsante_della_finestra_principale(self):
        from app.gui.notizie_dialog import conta_notizie_in_evidenza
        with mock.patch("app.gui.notizie_dialog.ultima_visita", return_value=None):
            self.assertEqual(conta_notizie_in_evidenza(self.service), (1, 1))
        dopo = datetime.now(timezone.utc) - timedelta(hours=36)
        with mock.patch("app.gui.notizie_dialog.ultima_visita", return_value=dopo):
            self.assertEqual(conta_notizie_in_evidenza(self.service), (1, 0))

    def test_lettura_in_sottofondo_una_alla_volta(self):
        from app.gui import notizie_dialog as nd
        lettore = nd.LetturaInSottofondo()
        esiti = []
        lettore.finita.connect(esiti.append)
        with mock.patch("app.notizie.archivio.ArchivioNotizie.aggiorna") as agg, \
                mock.patch("app.notizie.archivio.ArchivioNotizie.da_aggiornare",
                           return_value=True):
            with nd._LETTURA:                    # la finestra sta già leggendo
                self.assertTrue(lettore.avvia())
                lettore._thread.join(5)
            agg.assert_not_called()
            self.assertTrue(_attendi(self.app, lambda: esiti == [None]))
            self.assertTrue(lettore.avvia())
            lettore._thread.join(5)
            agg.assert_called_once()


# ------------------------------------------------------------------ distribuzione
class TestDistribuzione(unittest.TestCase):
    """Installatore, versione a cartella, versione nelle proprietà del file, firma."""

    def test_file_unico_o_cartella(self):
        import sys

        from app.utils import istanza
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", r"C:\Temp\_MEI123456", create=True):
            self.assertTrue(istanza.file_unico())
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", r"C:\Programmi\ETF\_internal", create=True), \
                mock.patch.object(istanza, "segna_cartella") as segna:
            self.assertFalse(istanza.file_unico())
            istanza.avvia_pulizia_in_sottofondo()    # versione installata: nessun blocco
            segna.assert_not_called()
        self.assertFalse(istanza.file_unico())       # da sorgente

    def test_versione_letta_dagli_script(self):
        # crea_installatore.bat legge la versione con findstr /b "APP_VERSION"
        from app.config import APP_VERSION
        righe = [r for r in (RADICE / "app" / "config.py").read_text(encoding="utf-8").splitlines()
                 if r.startswith("APP_VERSION")]
        self.assertEqual(righe, [f'APP_VERSION = "{APP_VERSION}"'])
        iss = (RADICE / "installer" / "ImieiETF.iss").read_text(encoding="utf-8-sig")
        self.assertIn(f'#define AppVer "{APP_VERSION}"', iss)
        spec = (RADICE / "build.spec").read_text(encoding="utf-8")
        self.assertIn("version=VERSIONE_WINDOWS", spec)
        self.assertIn("ETFPA_BUILD_CARTELLA", spec)
        self.assertIn("COLLECT(", spec)

    def test_installatore(self):
        iss = (RADICE / "installer" / "ImieiETF.iss").read_text(encoding="utf-8-sig")
        for riga in ("PrivilegesRequired=lowest", "Italian.isl", "CloseApplications=yes",
                     "UninstallDisplayIcon={app}\\{#AppExe}",
                     "MB_DEFBUTTON2", "{localappdata}\\ETFPortfolioAnalyzer",
                     "Software\\ETFPortfolioAnalyzer"):
            self.assertIn(riga, iss)
        # AppId fisso: la versione nuova si installa sopra la precedente
        self.assertRegex(iss, r"AppId=\{\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-"
                              r"[0-9A-F]{12}\}")
        # la guida nel menu Start punta al file che PyInstaller mette in _internal
        self.assertIn('#define Guide "{app}\\_internal\\resources\\guida"', iss)
        for nome in ("guida.html", "guida_en.html", "guida_fr.html", "guida_de.html",
                     "guida_es.html"):            # 1.9.0: la guida nella lingua scelta
            self.assertIn("{#Guide}\\" + nome, iss)
        spec = (RADICE / "build.spec").read_text(encoding="utf-8")
        self.assertIn("resources", spec)

    def test_script_di_compilazione_senza_firma(self):
        # 1.9.0: il supporto alla firma digitale è stato tolto (richiesta dell'utente)
        self.assertFalse((RADICE / "tools" / "firma_eseguibili.ps1").exists())
        self.assertFalse((RADICE / "docs" / "FIRMA_DIGITALE.md").exists())
        iss = (RADICE / "installer" / "ImieiETF.iss").read_text(encoding="utf-8-sig")
        self.assertNotIn("SignTool", iss)
        self.assertNotIn("SignedUninstaller", iss)
        bat = (RADICE / "tools" / "crea_installatore.bat").read_text(encoding="utf-8")
        self.assertIn("ETFPA_BUILD_CARTELLA=1", bat)
        self.assertIn("--selftest-gui", bat)
        self.assertNotIn("FIRMA", bat.upper().replace("FIRMATO", ""))
        for nome in ("COMPILA_SU_QUESTO_PC.bat", "build.bat"):
            testo = (RADICE / nome).read_text(encoding="utf-8")
            self.assertIn("tools\\crea_installatore.bat", testo, nome)
            self.assertNotIn("FIRMA_DIGITALE", testo, nome)


if __name__ == "__main__":
    unittest.main()
