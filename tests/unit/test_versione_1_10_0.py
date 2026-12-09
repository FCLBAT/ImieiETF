"""Versione 1.10.0: fonti delle notizie in francese, tedesco e spagnolo; avviso per gli
ETF chiusi o fusi; appendice del report PDF con le notizie sul portafoglio.

I feed qui sotto sono SINTETICI (struttura dei feed veri, testi inventati) e gli
ISIN sono quelli dei file di prova: nessuna richiesta in rete.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import i18n
from app.analytics.chiusure import CATALOGO, NOTIZIE, SegnaleChiusura, assenza_dal_catalogo
from app.analytics.controllo import CATEGORIE, Priorita, dettaglio_tradotto, riepiloga
from app.database.store import Store
from app.exporters.dati_report import notizie_report
from app.models.core import PortfolioPosition
from app.notizie import fonti as F
from app.notizie.chiusure import cita_chiusura, notizie_su_chiusure, parla_di_chiusura
from app.notizie.lettore import Notizia, leggi_feed
from app.notizie.portafoglio import LIVELLO_EMITTENTE, LIVELLO_ETF, Richiamo, chiavi_portafoglio
from app.providers.base import segna_catalogo_completo

ORA = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
ISIN = "IE00B4L5Y983"
ISIN_2 = "IE00BK5BQT80"


@pytest.fixture(autouse=True)
def _italiano_alla_fine():
    yield
    i18n.imposta_lingua("it")


@dataclass
class _Meta:
    name: str
    provider: str
    ticker: str | None = None


def _chiavi():
    pos = [PortfolioPosition(ISIN, 1000.0), PortfolioPosition(ISIN_2, 500.0)]
    meta = {ISIN: _Meta("iShares Core MSCI World UCITS ETF USD (Acc)", "iShares", "SWDA"),
            ISIN_2: _Meta("Vanguard FTSE All-World UCITS ETF (USD) Accumulating", "Vanguard",
                          "VWCE")}
    return chiavi_portafoglio(pos, meta)


def _notizia(titolo, sommario="", giorni=1, fonte="agefi", uid=None):
    from app.notizie.fonti import emittenti_citati
    return Notizia(fonte=fonte, titolo=titolo, link=f"https://www.agefi.fr/{uid or titolo[:8]}",
                   data=ORA - timedelta(days=giorni), sommario=sommario,
                   uid=uid or titolo[:20], emittenti=emittenti_citati(f"{titolo} {sommario}"))


# ------------------------------------------------------------------ fonti nuove
class TestFontiNuove:
    NUOVE = {"agefi": "fr", "allnews": "fr", "institutionalmoney": "de",
             "boersefrankfurt": "de", "fundspeople_es": "es", "fundssociety": "es"}

    def test_fonti_in_francese_tedesco_spagnolo(self):
        for chiave, lingua in self.NUOVE.items():
            f = F.PER_CHIAVE[chiave]
            assert f.lingua == lingua
            assert f.feed.startswith("https://")
        assert {f.lingua for f in F.FONTI} == {"it", "en", "fr", "de", "es"}
        assert set(F.LINGUE) == set(F.ACCEPT_LANGUAGE) == {"it", "en", "fr", "de", "es"}
        assert F.ACCEPT_LANGUAGE["de"].startswith("de")

    @pytest.mark.parametrize("testo", [
        "Les trackers les moins chers", "Les fonds indiciels progressent", "la gestion passive",
        "Indexfonds im Vergleich", "börsengehandelte Indexfonds", "passives Investieren",
        "Los fondos indexados crecen", "fondos cotizados en España", "la gestión pasiva"])
    def test_filtro_etf_nelle_tre_lingue(self, testo):
        assert F.RE_ETF.search(testo)

    @pytest.mark.parametrize("testo", [
        "Le marché immobilier à Paris", "Die Zinsen steigen weiter", "El Ibex sube un 1%"])
    def test_filtro_etf_non_scatta_a_vuoto(self, testo):
        assert not F.RE_ETF.search(testo)

    def test_nomi_delle_lingue_tradotti(self):
        i18n.imposta_lingua("de")
        assert [i18n.tr(F.LINGUE[c]) for c in ("fr", "de", "es")] == [
            "Französisch", "Deutsch", "Spanisch"]


def _rss(dominio, voci, prima=b""):
    """voci: (titolo, sommario, autore, categorie)."""
    items = "".join(
        f"""<item><title>{t}</title><link>https://www.{dominio}/a{i}</link>
<dc:creator>{a}</dc:creator><pubDate>Fri, 04 Dec 2026 16:09:19 +0000</pubDate>
{''.join(f'<category>{c}</category>' for c in cat)}
<guid>https://www.{dominio}/?p={i}</guid><description><![CDATA[{s}]]></description></item>"""
        for i, (t, s, a, cat) in enumerate(voci))
    return prima + f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>x</title>
<link>https://www.{dominio}/</link>{items}</channel></rss>""".encode()


class TestLettoreFontiNuove:
    def test_righe_vuote_prima_della_dichiarazione_xml(self):
        feed = _rss("fundssociety.com", [("Nuevo ETF de renta fija", "Texto.", "Redacción", [])],
                    prima=b"\n\n  \r\n")
        n, = leggi_feed(feed, F.PER_CHIAVE["fundssociety"])
        assert n.titolo == "Nuevo ETF de renta fija"

    def test_frasi_di_servizio_in_francese_spagnolo_tedesco(self):
        feed = _rss("fundspeople.com", [(
            "Los ETF de renta variable", "<p>Los fondos cotizados crecen.</p><p>La entrada "
            "<a href='x'>Los ETF</a> se publicó primero en FundsPeople. Leer más</p>", "A", [])])
        n, = leggi_feed(feed, F.PER_CHIAVE["fundspeople_es"])
        assert n.sommario == "Los fondos cotizados crecen."
        from app.notizie.lettore import testo_pulito
        assert testo_pulito("Texte. L'article X est apparu en premier sur Y.") == "Texte."
        assert testo_pulito("Text. Der Beitrag X erschien zuerst auf Y.") == "Text."
        assert testo_pulito("Texte. Lire la suite") == "Texte."

    def test_sommario_fatto_solo_di_autore_e_data(self):
        feed = _rss("allnews.ch", [("Les ETF obligataires", "Les ETF obligataires frqu Thu, "
                                    "12/03/2026 - 13:41", "frqu", [])])
        n, = leggi_feed(feed, F.PER_CHIAVE["allnews"])
        assert n.sommario == ""

    def test_diritto_d_autore_non_e_un_autore(self):
        feed = _rss("agefi.fr", [("Les ETF à la peine", "Texte.", "© L'Agefi - tous droits "
                                  "réservés", []), ("Un ETF de plus", "Texte.", "Jean Dupont", [])])
        autori = [n.autore for n in leggi_feed(feed, F.PER_CHIAVE["agefi"])]
        assert autori == ["", "Jean Dupont"]

    def test_advertorial_escluso(self):
        feed = _rss("institutional-money.com", [
            ("ETF-Anbieter senkt Gebühren", "Ein ETF wird billiger.", "A", ["Fonds"]),
            ("Warum ETFs jetzt kaufen", "Ein ETF für alle.", "B", ["Advertorial"])])
        titoli = [n.titolo for n in leggi_feed(feed, F.PER_CHIAVE["institutionalmoney"])]
        assert titoli == ["ETF-Anbieter senkt Gebühren"]


# ------------------------------------------------------------ chiusure e fusioni
class TestParoleDiChiusura:
    @pytest.mark.parametrize("testo", [
        "BlackRock to liquidate three iShares ETFs", "Invesco merges two bond ETFs",
        "Vanguard closes three ETFs in Europe", "ETF delisted from the London Stock Exchange",
        "Amundi annuncia la chiusura di due ETF", "Amundi chiude due ETF",
        "Il fondo sarà liquidato a marzo", "Le fonds sera liquidé le 15 mars",
        "Le compartiment sera absorbé par un autre fonds", "Amundi va fermer deux ETF",
        "iShares ferme deux ETF", "Lyxor clôture trois fonds indiciels",
        "Der ETF wird aufgelöst", "Verschmelzung zweier ETFs", "BlackRock cierra cinco ETF",
        "Liquidación del fondo", "Fusión de dos ETF"])
    def test_chiusure_e_fusioni_in_cinque_lingue(self, testo):
        assert parla_di_chiusura(testo)

    @pytest.mark.parametrize("testo", [
        "Piazza Affari chiude in rialzo, bene gli ETF", "S&P 500 closes higher as ETF inflows surge",
        "Il prezzo di chiusura dell'ETF", "Chiusura settimanale positiva per gli ETF",
        "ETF closing price data", "Merger arbitrage ETF gathers assets",
        "Cours de clôture de l'ETF", "Les ETF les plus liquides", "Fermeture des marchés lundi",
        "Une demande ferme pour les ETF", "La Bourse de Paris clôture en hausse, les ETF suivent",
        "Schlusskurs des ETF", "Al cierre de la sesión, los ETF",
        "El Ibex cierra en positivo con los ETF", "The consolidated tape for ETFs"])
    def test_modi_di_dire_di_borsa_non_contano(self, testo):
        assert not parla_di_chiusura(testo)

    def test_etf_e_chiusura_nella_stessa_frase_o_nel_titolo(self):
        k = next(c for c in _chiavi().etf if c.isin == ISIN)
        assert cita_chiusura(_notizia(f"{ISIN} sera liquidé"), k.regex)
        assert cita_chiusura(_notizia("iShares ferme deux ETF", f"Le fonds {ISIN} est concerné."),
                             k.regex)
        assert cita_chiusura(_notizia("Revue de la semaine", "Le iShares Core MSCI World sera "
                                      "fusionné."), k.regex)
        # rassegna: la fusione riguarda un altro fondo, l'ETF è in un'altra frase
        assert not cita_chiusura(_notizia("Revue de la semaine", "Deux fonds Amundi seront "
                                          "fusionnés. SWDA attire des flux."), k.regex)
        assert not cita_chiusura(_notizia("Amundi chiude due ETF"), k.regex)   # non cita l'ETF

    def test_notizie_su_chiusure_per_isin_e_recenti(self):
        notizie = [_notizia(f"{ISIN} wird aufgelöst", giorni=3, uid="a"),
                   _notizia(f"Fusion: {ISIN} absorbé", giorni=10, uid="b"),
                   _notizia(f"{ISIN} wird liquidiert", giorni=200, uid="c"),   # troppo vecchia
                   _notizia("VWCE erreicht neues Hoch", giorni=1, uid="d")]
        out = notizie_su_chiusure(notizie, _chiavi(), ora=ORA)
        assert list(out) == [ISIN]
        assert [n.uid for n in out[ISIN]] == ["a", "b"]

    def test_richiamo_della_finestra_notizie(self):
        chiavi = _chiavi()
        from app.notizie.portafoglio import richiamo
        r = richiamo(_notizia(f"{ISIN} sera liquidé"), chiavi)
        assert r.livello == LIVELLO_ETF and r.chiusura
        assert r.breve == "★ ETF: SWDA (chiusura o fusione?)"
        assert not richiamo(_notizia(f"{ISIN} attire des flux"), chiavi).chiusura
        i18n.imposta_lingua("fr")
        r = Richiamo(LIVELLO_ETF, etf=("SWDA",), emittenti=("Amundi",), chiusura=True)
        assert r.breve_tradotto() == "★ ETF : SWDA (fermeture ou fusion ?)"
        assert r.spiegazione_tradotta() == (
            "cite un ETF de votre portefeuille : SWDA ; cite l'émetteur de vos ETF : "
            "Amundi ; évoque une fermeture, une liquidation ou une fusion (à vérifier)")
        i18n.imposta_lingua("en")
        assert Richiamo(LIVELLO_EMITTENTE, emittenti=("Amundi",)).breve_tradotto() == "Issuer: Amundi"


class TestCatalogoDellEmittente:
    def _store(self):
        self._tmp = tempfile.TemporaryDirectory()
        store = Store(Path(self._tmp.name) / "p.db")
        store.save_provider_index("ishares", [{"isin": ISIN, "name": "iShares Core MSCI World"},
                                              {"isin": "IE00B5BMR087", "name": "iShares S&P 500"}])
        return store

    def _invecchia(self, store, isin, giorni=8):
        prima = (datetime.now() - timedelta(days=giorni)).isoformat(timespec="seconds")
        store.conn.execute("UPDATE provider_index SET updated_at=? WHERE isin=?", (prima, isin))
        store.conn.commit()

    def test_letture_complete_registrate(self):
        store = self._store()
        assert store.index_complete_info("ishares") is None
        segna_catalogo_completo(store, "ishares", 1200)
        segna_catalogo_completo(store, "ishares", 1210)
        info = store.index_complete_info("ishares")
        assert (info["n"], info["n_prima"]) == (1210, 1200)
        assert isinstance(info["quando"], datetime)
        segna_catalogo_completo(object(), "ishares", 5)        # archivio senza il metodo: niente
        store.close()
        self._tmp.cleanup()

    def test_etf_sparito_dal_catalogo(self):
        store = self._store()
        segna_catalogo_completo(store, "ishares", 1200)
        assert assenza_dal_catalogo(store, ISIN, "ishares", "iShares") is None   # c'è ancora
        self._invecchia(store, ISIN)
        s = assenza_dal_catalogo(store, ISIN, "ishares", "iShares")
        assert s is not None and s.fonte == CATALOGO and s.emittente == "iShares"
        assert s.visto_il < s.letto_il
        # emittente senza catalogo completo, ETF mai visto: nessun segnale
        assert assenza_dal_catalogo(store, ISIN, "ubs") is None
        assert assenza_dal_catalogo(store, "LU0000000000", "ishares") is None
        store.close()
        self._tmp.cleanup()

    def test_catalogo_arrivato_a_meta_non_conta(self):
        store = self._store()
        segna_catalogo_completo(store, "ishares", 1200)
        segna_catalogo_completo(store, "ishares", 600)           # metà dei prodotti: sospetto
        self._invecchia(store, ISIN)
        assert assenza_dal_catalogo(store, ISIN, "ishares") is None
        store.close()
        self._tmp.cleanup()


@pytest.fixture(scope="module")
def res():
    from tests.unit.test_export_report import _portafoglio_reale
    return _portafoglio_reale()[2]


class TestAvvisiChiusura:
    def _segnali(self, res):
        e0, e1 = res.etfs[0], res.etfs[1]
        notizie = [_notizia(f"Fusion : {e1.isin} absorbé", giorni=g, uid=f"n{g}")
                   for g in (1, 2, 3, 4)]
        return [SegnaleChiusura(isin=e0.isin, fonte=CATALOGO, emittente="iShares",
                                letto_il=datetime(2026, 12, 6, 9), visto_il=datetime(2026, 11, 29, 9)),
                SegnaleChiusura(isin=e1.isin, fonte=NOTIZIE, notizie=notizie)]

    def test_avvisi_con_priorita_categoria_e_citazione(self, res):
        ctl = riepiloga(res, chiusure=self._segnali(res))
        avvisi = [a for a in ctl.avvisi if a.categoria == CATEGORIE["chiusura_catalogo"]]
        assert len(avvisi) == 2
        catalogo, notizie = sorted(avvisi, key=lambda a: a.priorita)
        assert catalogo.priorita == Priorita.ALTO and notizie.priorita == Priorita.MEDIO
        assert "non più nel catalogo dell'emittente" in catalogo.titolo
        assert "06/12/2026" in catalogo.dettaglio and "29/11/2026" in catalogo.dettaglio
        assert "4 notizie parlano di chiusura o fusione" in notizie.titolo
        assert notizie.citazione.count("«Fusion : ") == 3 and notizie.citazione.endswith("; …")
        assert "L'Agefi - ETF" in notizie.citazione
        assert notizie.azione and catalogo.azione != notizie.azione

    def test_avvisi_tradotti_titoli_delle_notizie_intatti(self, res):
        i18n.imposta_lingua("de")
        ctl = riepiloga(res, chiusure=self._segnali(res))
        avvisi = {a.priorita: a for a in ctl.avvisi
                  if a.categoria == CATEGORIE["chiusura_catalogo"]}
        assert i18n.tr_testo(avvisi[Priorita.ALTO].titolo).endswith(
            ": nicht mehr im Katalog des Emittenten")
        d = dettaglio_tradotto(avvisi[Priorita.ALTO])
        assert d.startswith("Fehlt beim letzten vollständigen Abruf des Katalogs von iShares "
                            "(06.12.2026); beim Abruf vom 29.11.2026")
        d = dettaglio_tradotto(avvisi[Priorita.MEDIO])
        assert d.startswith("Die Nachrichten nennen diesen ETF")
        assert "„Fusion : " in d and "absorbé“ (L'Agefi - ETF, " in d   # titolo come scritto
        assert i18n.tr_testo(avvisi[Priorita.MEDIO].categoria) == "Schließung oder Verschmelzung"

    def test_nessun_segnale_nessun_avviso(self, res):
        ctl = riepiloga(res, chiusure=[])
        assert not [a for a in ctl.avvisi if a.categoria == CATEGORIE["chiusura_catalogo"]]


class TestServizio:
    def _servizio(self, monkeypatch, store=None):
        monkeypatch.setenv("ETFPA_DATA_DIR", tempfile.mkdtemp())
        from app.service import AppService

        class _Prov:
            display_name, key = "iShares", "ishares"

        class _Resolver:
            providers = [_Prov()]

        from app.models.core import Portfolio
        svc = AppService.__new__(AppService)
        svc.portfolio = Portfolio([PortfolioPosition(ISIN, 1000.0)])
        svc.store, svc.resolver = store, _Resolver()
        svc.metadati = lambda: {ISIN: _Meta("iShares Core MSCI World UCITS ETF", "iShares",
                                            "SWDA")}
        return svc

    def test_segnale_dal_catalogo_senza_notizie(self, monkeypatch):
        tmp = tempfile.TemporaryDirectory()
        store = Store(Path(tmp.name) / "p.db")
        store.save_provider_index("ishares", [{"isin": ISIN}])
        prima = (datetime.now() - timedelta(days=8)).isoformat(timespec="seconds")
        store.conn.execute("UPDATE provider_index SET updated_at=?", (prima,))
        store.conn.commit()
        store.mark_index_complete("ishares", 1000)
        segnali = self._servizio(monkeypatch, store).segnali_chiusura()
        assert [(s.isin, s.fonte, s.emittente) for s in segnali] == [(ISIN, CATALOGO, "iShares")]
        store.close()
        tmp.cleanup()

    def test_notizie_del_report_solo_se_lette(self, monkeypatch):
        svc = self._servizio(monkeypatch)
        assert svc.notizie_report() is None                   # fonti mai lette: niente appendice
        # il servizio conta i 90 giorni dalla data vera di oggi: la notizia deve essere
        # di due giorni fa rispetto a oggi, non rispetto a una data fissa
        adesso = datetime.now(timezone.utc)
        notizia = _notizia(f"{ISIN} sera liquidé", giorni=2, uid="x")
        notizia.data = adesso - timedelta(days=2)
        svc._archivio_notizie = lambda: ([notizia], adesso)
        nr = svc.notizie_report()
        assert nr.lette_il == adesso and len(nr.sugli_etf) == 1 and nr.sugli_etf[0].chiusura


class TestGuide:
    @pytest.mark.parametrize("lingua", ("it", "en", "fr", "de", "es"))
    def test_guide_con_fonti_nuove_avvisi_e_appendice(self, lingua):
        import html
        import re

        from app.analytics import chiusure as A
        from app.notizie import chiusure as C
        guida = Path(__file__).resolve().parents[2] / "resources" / "guida" / (
            "guida.html" if lingua == "it" else f"guida_{lingua}.html")
        testo = html.unescape(guida.read_text(encoding="utf-8")).replace(" ", " ")

        def capitolo(ancora):
            i = testo.index(f'<h2 id="{ancora}">')
            return testo[i:testo.index("<h2 ", i + 10)]

        i18n.imposta_lingua(lingua)
        for chiave in TestFontiNuove.NUOVE:
            assert F.PER_CHIAVE[chiave].nome in capitolo("notizie"), chiave
        avvisi = capitolo("avvisi")
        assert i18n.tr("Chiusura o fusione") in avvisi
        assert f" {C.GIORNI} " in avvisi
        assert re.search(rf"\b{int(A.QUOTA_MINIMA * 100)} ?%", avvisi)
        for e in ("iShares", "Amundi", "Vanguard", "SPDR", "HSBC", "Franklin Templeton"):
            assert e in avvisi
        assert len(A.EMITTENTI_CATALOGO_COMPLETO) == 6
        assert i18n.tr("Appendice: notizie sul portafoglio").replace(" ", " ") in \
            capitolo("report")

    @pytest.mark.parametrize("lingua", ("it", "en", "fr", "de", "es"))
    def test_versione_e_installatore_della_guida_aggiornati(self, lingua):
        """La guida nomina l'installatore della versione in corso e dice che è QUESTA
        versione a leggere i dati delle precedenti (nella 1.10.0 erano rimasti alla 1.9.0)."""
        import re

        from app.config import APP_VERSION
        guida = Path(__file__).resolve().parents[2] / "resources" / "guida" / (
            "guida.html" if lingua == "it" else f"guida_{lingua}.html")
        testo = re.sub(r"\s+", " ", guida.read_text(encoding="utf-8"))
        # il riquadro delle novità racconta le versioni passate («installatore 1.8.0»): resta
        i = testo.index('<td class="box"')
        testo = testo[:i] + testo[testo.index("</td>", i):]
        # dalla 1.13.0 l'installatore si chiama ImieiETF_Setup_<versione>.exe
        installatori = set(re.findall(r"ImieiETF_Setup_([\d.]+)\.exe", testo))
        assert installatori == {APP_VERSION}
        legge = re.findall(r"(\d+\.\d+\.\d+) (?:legge gli stessi|reads the same|lit les mêmes|"
                           r"liest dieselben|lee los mismos) ", testo)
        assert legge == [APP_VERSION]
        assert re.search(rf"(?:Versione|Version|Versión) {re.escape(APP_VERSION)}\.", testo)


# --------------------------------------------------------- appendice del report
class TestNotizieReport:
    def test_finestre_ordine_e_massimi(self):
        notizie = ([_notizia(f"SWDA news {g}", giorni=g, uid=f"e{g}") for g in (5, 1, 80, 100)]
                   + [_notizia(f"Vanguard lance un ETF {g}", giorni=g, uid=f"v{g}")
                      for g in (2, 20, 40)]
                   + [Notizia(fonte="agefi", titolo="SWDA senza data", link="https://www.agefi.fr/z",
                              data=None, uid="z")])
        nr = notizie_report(notizie, _chiavi(), ORA, ora=ORA)
        assert [r.titolo for r in nr.sugli_etf] == ["SWDA news 1", "SWDA news 5", "SWDA news 80"]
        assert [r.titolo for r in nr.sugli_emittenti] == ["Vanguard lance un ETF 2",
                                                          "Vanguard lance un ETF 20"]
        r = nr.sugli_etf[0]
        assert (r.fonte, r.lingua, r.riguarda, r.sul_etf) == ("L'Agefi - ETF", "fr", "SWDA", True)
        assert nr.sugli_emittenti[0].riguarda == "Vanguard"
        nr = notizie_report(notizie, _chiavi(), ORA, ora=ORA, max_etf=2)
        assert len(nr.sugli_etf) == 2 and nr.altre_etf == 1


class TestAppendicePDF:
    @staticmethod
    def _pdf(con_notizie: bool, lingua: str = "it"):
        from pdfminer.high_level import extract_text

        from app.exporters.dati_report import costruisci_dati
        from app.exporters.pdf_report import genera_report_pdf
        from tests.unit.test_export_report import _portafoglio_reale
        i18n.imposta_lingua(lingua)
        pf, _, res = _portafoglio_reale()
        dati = costruisci_dati(res, ctl=riepiloga(res), nome_portafoglio=pf.name)
        if con_notizie:
            notizie = [_notizia(f"{ISIN} wird zum 15. März aufgelöst", giorni=2, uid="a",
                                fonte="institutionalmoney"),
                       _notizia("Amundi lance un ETF obligataire", giorni=3, uid="b")]
            chiavi = chiavi_portafoglio(pf.positions, {ISIN: _Meta("x", "iShares"),
                                                       res.etfs[1].isin: _Meta("y", "Amundi")})
            dati.notizie = notizie_report(notizie, chiavi, ORA, ora=ORA)
        p = genera_report_pdf(dati, Path(tempfile.mkdtemp()) / "r.pdf")
        return p.read_bytes(), " ".join(extract_text(str(p)).split())     # senza gli a capo

    def test_appendice_con_notizie(self):
        byte, testo = self._pdf(True)
        for parte in ("Appendice: notizie sul portafoglio", "Notizie che citano i tuoi ETF",
                      f"{ISIN} wird zum 15. März aufgelöst", "Institutional Money", "Tedesco",
                      "chiusura o fusione?", "Notizie che citano i loro emittenti",
                      "Amundi lance un ETF obligataire", "Il programma non verifica"):
            assert parte in testo, parte
        assert b"https://www.agefi.fr/" in byte                 # titoli con il collegamento

    def test_senza_notizie_niente_appendice(self):
        _, testo = self._pdf(False)
        assert "Appendice" not in testo

    def test_appendice_in_inglese(self):
        _, testo = self._pdf(True, "en")
        assert "Appendix: news about the portfolio" in testo
        assert "closure or merger?" in testo and "German" in testo
