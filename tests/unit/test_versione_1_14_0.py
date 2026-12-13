"""Versione 1.14.0: avviso di versione nuova e «Segnala un problema».

* app/config.py: versione 1.14.0; l'indirizzo del progetto su GitHub scritto in un solo
  punto (REPOSITORY_GITHUB) e da lì gli indirizzi della pagina, dell'API dell'ultima
  versione e delle segnalazioni; nessun altro file del programma li scrive a mano;
* app/aggiornamenti.py: confronto numerico delle versioni, lettura della risposta
  dell'API (solo tag_name e html_url; un tag non valido o una risposta di errore non
  danno avvisi; html_url di un altro sito non si apre), richiesta con il client HTTP del
  programma (User-Agent e robots.txt), decisione «controllare o no» (impostazione spenta,
  Modalità offline, edizione del Microsoft Store, autodiagnosi e test, già fatto oggi);
* app/gui/aiuto_online.py: controllo automatico e dal menu in sottofondo, finestra
  «Versione nuova disponibile» non bloccante con i tre pulsanti, versione saltata,
  messaggi «già l'ultima», «non è stato possibile» ed edizione Store;
* menu Aiuto: «Controlla aggiornamenti…» e «Segnala un problema…»; Impostazioni: la
  casella del controllo giornaliero (non nell'edizione Store);
* «Segnala un problema» accanto ai soli avvisi di guasto di una fonte automatica
  (Dashboard e finestra degli avvisi); l'indirizzo della segnalazione non contiene
  importi, altri ISIN, nomi di file o percorsi;
* i testi nuovi nelle cinque lingue, alla lettera; l'autodiagnosi di main.py
  (--selftest-gui, _selftest_1140);
* le correzioni dopo la revisione (in fondo, P1-P7): la segnalazione è sempre quella
  dell'avviso mostrato, percorsi con spazi tolti e errori del PC non presi per guasti,
  finestra automatica senza fuoco, attese brevi, messaggio se il browser non si apre,
  indirizzo dell'API preso da app/config.py anche in tools/check_robots.py.

NESSUNA RETE: ogni richiesta passa da un client finto; una richiesta vera farebbe fallire
il test (fixture _senza_rete). Le impostazioni stanno in una cartella temporanea.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import ast
import inspect
import json
import os
import re
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QUrl  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget  # noqa: E402

from app import aggiornamenti, config, i18n, segnalazione  # noqa: E402
from app.analytics import controllo  # noqa: E402
from app.analytics.aggregation import ETFReport, analyse  # noqa: E402
from app.analytics.controllo import Stato, guasto_della_fonte, riepiloga  # noqa: E402
from app.config import APP_VERSION, SETTINGS  # noqa: E402
from app.gui import aiuto_online, dialogs  # noqa: E402
from app.models.core import FetchStatus, Portfolio, PortfolioPosition  # noqa: E402
from app.networking.http import HttpError  # noqa: E402

RADICE = Path(__file__).resolve().parents[2]
LINGUE = ("it", "en", "fr", "de", "es")
NBSP = "\u00a0"

#: i testi decisi per l'interfaccia (D5), alla lettera; il nome del programma nel testo
#: della finestra viene da NOME_PROGRAMMA (nel codice è il segnaposto {app})
D5 = {
    "Controlla aggiornamenti…": {
        "en": "Check for updates…", "fr": "Rechercher des mises à jour…",
        "de": "Nach Updates suchen…", "es": "Buscar actualizaciones…"},
    "Segnala un problema…": {
        "en": "Report a problem…", "fr": "Signaler un problème…", "de": "Problem melden…",
        "es": "Informar de un problema…"},
    "Segnala un problema": {
        "en": "Report a problem", "fr": "Signaler un problème", "de": "Problem melden",
        "es": "Informar de un problema"},
    "Controlla una volta al giorno se c'è una versione nuova": {
        "en": "Check once a day for a new version",
        "fr": "Vérifier une fois par jour s'il existe une nouvelle version",
        "de": "Einmal am Tag nach einer neuen Version suchen",
        "es": "Comprobar una vez al día si hay una versión nueva"},
    "Il programma chiede a GitHub solo il numero dell'ultima versione: non invia nessun dato.": {
        "en": "The program only asks GitHub for the number of the latest version: it sends "
              "no data.",
        "fr": "Le programme demande seulement à GitHub le numéro de la dernière version"
              + NBSP + ": il n'envoie aucune donnée.",
        "de": "Das Programm fragt GitHub nur nach der Nummer der neuesten Version: Es sendet "
              "keine Daten.",
        "es": "El programa solo pregunta a GitHub el número de la última versión: no envía "
              "ningún dato."},
    "Versione nuova disponibile": {
        "en": "New version available", "fr": "Nouvelle version disponible",
        "de": "Neue Version verfügbar", "es": "Nueva versión disponible"},
    "È disponibile {app} {nuova}. Stai usando la versione {attuale}.": {
        "en": "{app} {nuova} is available. You are using version {attuale}.",
        "fr": "{app} {nuova} est disponible. Vous utilisez la version {attuale}.",
        "de": "{app} {nuova} ist verfügbar. Sie verwenden Version {attuale}.",
        "es": "{app} {nuova} está disponible. Estás usando la versión {attuale}."},
    "Apri la pagina di download": {
        "en": "Open the download page", "fr": "Ouvrir la page de téléchargement",
        "de": "Downloadseite öffnen", "es": "Abrir la página de descarga"},
    "Non ora": {"en": "Not now", "fr": "Plus tard", "de": "Nicht jetzt", "es": "Ahora no"},
    "Salta questa versione": {
        "en": "Skip this version", "fr": "Ignorer cette version",
        "de": "Diese Version überspringen", "es": "Omitir esta versión"},
    "Stai già usando l'ultima versione ({attuale}).": {
        "en": "You are already using the latest version ({attuale}).",
        "fr": "Vous utilisez déjà la dernière version ({attuale}).",
        "de": "Sie verwenden bereits die neueste Version ({attuale}).",
        "es": "Ya estás usando la última versión ({attuale})."},
    "Non è stato possibile controllare se c'è una versione nuova. Riprova più tardi.": {
        "en": "It was not possible to check for a new version. Try again later.",
        "fr": "Impossible de vérifier s'il existe une nouvelle version. Réessayez plus tard.",
        "de": "Es konnte nicht geprüft werden, ob eine neue Version verfügbar ist. Versuchen "
              "Sie es später erneut.",
        "es": "No se ha podido comprobar si hay una versión nueva. Inténtalo más tarde."},
    "In questa edizione gli aggiornamenti arrivano dal Microsoft Store.": {
        "en": "In this edition, updates come from the Microsoft Store.",
        "fr": "Dans cette édition, les mises à jour arrivent par le Microsoft Store.",
        "de": "In dieser Ausgabe kommen Updates über den Microsoft Store.",
        "es": "En esta edición, las actualizaciones llegan desde Microsoft Store."},
    "Prima di inviare controlla il testo: la segnalazione è pubblica.": {
        "en": "Check the text before sending: the report is public.",
        "fr": "Vérifiez le texte avant d'envoyer" + NBSP + ": le signalement est public.",
        "de": "Prüfen Sie den Text vor dem Senden: Die Meldung ist öffentlich.",
        "es": "Revisa el texto antes de enviarlo: el informe es público."},
}
#: titolo e righe della segnalazione di un guasto (tradotti come il resto del programma)
SEGNALAZIONE = {
    "{emittente} {isin}: problema con la fonte": {
        "en": "{emittente} {isin}: problem with the source",
        "fr": "{emittente} {isin}" + NBSP + ": problème avec la source",
        "de": "{emittente} {isin}: Problem mit der Quelle",
        "es": "{emittente} {isin}: problema con la fuente"},
    "Versione del programma: {versione}": {
        "en": "Program version: {versione}", "fr": "Version du programme" + NBSP + ": {versione}",
        "de": "Programmversion: {versione}", "es": "Versión del programa: {versione}"},
    "Emittente: {emittente}": {
        "en": "Issuer: {emittente}", "fr": "Émetteur" + NBSP + ": {emittente}",
        "de": "Emittent: {emittente}", "es": "Emisor: {emittente}"},
    "ISIN: {isin}": {"en": "ISIN: {isin}", "fr": "ISIN" + NBSP + ": {isin}",
                     "de": "ISIN: {isin}", "es": "ISIN: {isin}"},
    "Avviso: {testo}": {"en": "Alert: {testo}", "fr": "Alerte" + NBSP + ": {testo}",
                        "de": "Warnung: {testo}", "es": "Aviso: {testo}"},
    "Data: {data}": {"en": "Date: {data}", "fr": "Date" + NBSP + ": {data}",
                     "de": "Datum: {data}", "es": "Fecha: {data}"},
}

#: ISIN di prova (gli stessi dell'autodiagnosi di main.py)
ROTTO, RETE, SOLO_MANUALE, SOSPETTO = ("IE00B4L5Y983", "IE00B5BMR087", "LU0908500753",
                                       "IE00B4WXJJ64")
ISHARES = "iShares / BlackRock"
#: l'indirizzo deciso per il progetto (D1), scritto a pezzi: test_versione_1_12_0_repository.py
#: controlla che nessun file pubblico scriva per intero l'indirizzo del repository
GITHUB = "https://github.com/"
PROGETTO = GITHUB + "FCLBAT/ImieiETF"
PAGINA = config.PAGINA_PROGETTO + "/releases/tag/v99.1.0"


# ----------------------------------------------------------------------- ambiente
@pytest.fixture(autouse=True)
def _ambiente(tmp_path, monkeypatch):
    """Impostazioni in una cartella nuova, programma in italiano, impostazione di
    partenza ripristinata alla fine."""
    monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path / "dati"))
    i18n.imposta_lingua("it")
    prima = SETTINGS.controlla_aggiornamenti
    yield
    SETTINGS.controlla_aggiornamenti = prima
    i18n.imposta_lingua("it")


@pytest.fixture(autouse=True)
def _senza_rete(monkeypatch):
    """Una richiesta di rete vera fa fallire il test."""
    import requests

    def vietata(self, method, url, *a, **k):
        raise AssertionError(f"richiesta di rete in un test: {method} {url}")
    monkeypatch.setattr(requests.Session, "request", vietata)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class ClienteFinto:
    """Client HTTP finto: risponde con ``risposta`` (byte o eccezione) e conta le richieste."""

    def __init__(self, risposta=None):
        self.risposta = risposta
        self.richieste: list[tuple[str, dict]] = []

    def get(self, url, **opzioni):
        self.richieste.append((url, opzioni))
        if isinstance(self.risposta, BaseException):
            raise self.risposta
        return SimpleNamespace(content=self.risposta)


def _risposta(tag="v99.1.0", url=PAGINA, **altro) -> bytes:
    return json.dumps({"tag_name": tag, "html_url": url, "name": "x", "body": "note",
                       "assets": [], **altro}).encode("utf-8")


class PoolSincrono:
    """Al posto del QThreadPool: esegue il lavoro subito (i segnali arrivano diretti)."""

    def __init__(self):
        self.avviati = []

    def start(self, lavoro):
        self.avviati.append(lavoro)
        lavoro.run()


class Browser:
    """Al posto di QDesktopServices: annota gli indirizzi aperti."""

    aperti: list[str] = []

    @classmethod
    def openUrl(cls, url):  # noqa: N802
        cls.aperti.append(bytes(url.toEncoded()).decode("ascii") if isinstance(url, QUrl)
                          else str(url))
        return True


@pytest.fixture
def browser(monkeypatch):
    Browser.aperti = []
    monkeypatch.setattr(aiuto_online, "QDesktopServices", Browser)
    return Browser


def _controllo(app, cliente, *, offline=False):
    finestra = QWidget()
    c = aiuto_online.ControlloAggiornamenti(finestra, PoolSincrono(), offline=lambda: offline,
                                            http=cliente)
    c._tieni = finestra                      # la finestra vive quanto il controllo
    return c


def _costanti(percorso: Path) -> list[str]:
    """Testi scritti nel codice (docstring escluse)."""
    albero = ast.parse(percorso.read_text(encoding="utf-8"))
    docstring = set()
    for nodo in ast.walk(albero):
        corpo = getattr(nodo, "body", None)
        if isinstance(nodo, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) \
                and corpo and isinstance(corpo[0], ast.Expr) \
                and isinstance(corpo[0].value, ast.Constant):
            docstring.add(id(corpo[0].value))
    return [n.value for n in ast.walk(albero) if isinstance(n, ast.Constant)
            and isinstance(n.value, str) and id(n) not in docstring]


# ------------------------------------------------------------- versione e indirizzi
class TestVersioneEIndirizzi:
    def test_versione(self):
        assert APP_VERSION == "1.14.0"
        assert dialogs.EDIZIONE_GUIDA == "1.14.0"        # le guide nuove si riaprono una volta
        assert SETTINGS.user_agent.startswith("ETFPortfolioAnalyzer/1.14.0 ")

    def test_indirizzi_del_progetto(self):
        assert config.REPOSITORY_GITHUB == "FCLBAT/ImieiETF"
        assert config.PAGINA_PROGETTO == PROGETTO
        assert config.PAGINA_ULTIMA_VERSIONE == f"{PROGETTO}/releases/latest"
        assert config.API_ULTIMA_VERSIONE == \
            "https://api.github.com/repos/FCLBAT/ImieiETF/releases/latest"
        assert config.NUOVA_SEGNALAZIONE == f"{PROGETTO}/issues/new"
        testo = (RADICE / "app" / "config.py").read_text(encoding="utf-8")
        assert len(re.findall(r'(?m)^REPOSITORY_GITHUB = "FCLBAT/ImieiETF"$', testo)) == 1
        assert "copia derivata" in testo

    def test_nessun_altro_file_scrive_l_indirizzo(self):
        """D1: solo app/config.py scrive l'indirizzo (e il nome dell'utente GitHub)."""
        file_ = sorted((RADICE / "app").rglob("*.py")) + [RADICE / "main.py"]
        scritto = sorted(p.relative_to(RADICE).as_posix() for p in file_
                         if any("github.com" in s.lower() or "fclbat" in s.lower()
                                for s in _costanti(p)))
        assert scritto == ["app/config.py"]


# ---------------------------------------------------------------------- versioni
class TestConfrontoDelleVersioni:
    @pytest.mark.parametrize("testo, atteso", [
        ("v1.14.0", (1, 14, 0)), ("1.14.0", (1, 14, 0)), ("V2.0", (2, 0)),
        (" v1.14.1 ", (1, 14, 1)), ("v1.2.3.4", (1, 2, 3, 4)),
        ("", None), ("v", None), ("1", None), ("v1.14.0-beta", None), ("ultima", None),
        ("v1..0", None), ("v1.14.0.1.2", None), (None, None), (114, None)])
    def test_numeri_versione(self, testo, atteso):
        assert aggiornamenti.numeri_versione(testo) == atteso

    def test_confronto_numerico(self):
        assert aggiornamenti.piu_recente("v1.10.0", "1.9.0")      # non alfabetico
        assert aggiornamenti.piu_recente("v1.14.1", "1.14.0")
        assert aggiornamenti.piu_recente("v2.0", "1.14.0")
        assert not aggiornamenti.piu_recente("v1.14.0", "1.14.0")  # uguale
        assert not aggiornamenti.piu_recente("v1.14", "1.14.0")    # uguale
        assert not aggiornamenti.piu_recente("v1.13.9", "1.14.0")  # più vecchia
        assert not aggiornamenti.piu_recente("v1.9.0", "1.10.0")

    def test_tag_non_valido_nessun_avviso(self):
        for tag in ("v99.0.0-rc1", "nightly", "", None, "v99"):
            assert not aggiornamenti.piu_recente(tag, "1.14.0"), tag

    def test_predefinita_la_versione_in_uso(self, monkeypatch):
        monkeypatch.setattr(config, "APP_VERSION", "1.14.0")
        assert aggiornamenti.piu_recente("1.14.1")
        assert not aggiornamenti.piu_recente("1.14.0")


# --------------------------------------------------------------- risposta dell'API
class TestRispostaDellAPI:
    def test_legge_solo_tag_name_e_html_url(self):
        ultima = aggiornamenti.leggi_risposta(_risposta())
        assert ultima == aggiornamenti.UltimaVersione("99.1.0", PAGINA)
        assert set(vars(ultima)) == {"versione", "pagina"}

    def test_accetta_testo_byte_e_dizionario(self):
        for dati in (_risposta(), _risposta().decode(), json.loads(_risposta())):
            assert aggiornamenti.leggi_risposta(dati).versione == "99.1.0"

    @pytest.mark.parametrize("dati", [
        b"", b"<html>errore</html>", b"[1, 2]", b"\xff\xfe",
        json.dumps({"message": "Not Found",
                    "documentation_url": "https://docs.github.com/rest"}).encode(),
        json.dumps({"message": "API rate limit exceeded"}).encode(),
        _risposta(tag="v99.1.0-beta"), _risposta(tag=""), _risposta(tag=None),
        _risposta(draft=True), _risposta(prerelease=True)])
    def test_risposta_non_valida(self, dati):
        assert aggiornamenti.leggi_risposta(dati) is None

    @pytest.mark.parametrize("url", [
        "https://example.com/ImieiETF/releases/tag/v99.1.0",
        GITHUB + "altro/ImieiETF/releases/tag/v99.1.0",
        PROGETTO + "falso/releases",
        PROGETTO.replace("https:", "http:") + "/releases/tag/v99.1.0",
        "https://github.com.example.com/FCLBAT/ImieiETF/releases",
        PROGETTO + "/../../altro/x",
        PROGETTO + "/%2e%2e/%2e%2e/altro",
        PROGETTO + "/releases tag",
        PROGETTO + "/@evil.com/x", PROGETTO + "/releases/tag/v99.1.0#‮",
        PROGETTO + "/releases/tag/v99.1.0?x=javascript:alert(1)", PROGETTO + "/issues/1",
        "javascript:alert(1)", "", None, 12])
    def test_pagina_di_un_altro_sito_non_si_apre(self, url):
        assert aggiornamenti.pagina_di_download(url) == config.PAGINA_ULTIMA_VERSIONE
        assert aggiornamenti.leggi_risposta(_risposta(url=url)).pagina == \
            f"{PROGETTO}/releases/latest"

    def test_pagina_del_progetto_si_apre(self):
        for url in (PAGINA, config.PAGINA_PROGETTO + "/releases/latest",
                    config.PAGINA_PROGETTO + "/releases/tag/v1.15.0"):
            assert aggiornamenti.pagina_di_download(url) == url


# ------------------------------------------------------------------- richiesta
class TestRichiesta:
    def test_una_richiesta_all_api_del_progetto(self):
        cliente = ClienteFinto(_risposta())
        ultima = aggiornamenti.chiedi_ultima_versione(cliente)
        assert ultima.versione == "99.1.0"
        (url, opzioni), = cliente.richieste
        assert url == config.API_ULTIMA_VERSIONE
        assert opzioni["expect"] == "json"
        assert opzioni["headers"] == {"Accept": "application/vnd.github+json"}
        # nient'altro: nessun parametro, nessun dato
        assert set(opzioni) == {"expect", "headers"}

    def test_risposta_con_errore(self):
        with pytest.raises(HttpError):
            aggiornamenti.chiedi_ultima_versione(ClienteFinto(HttpError("HTTP 404", status=404)))
        with pytest.raises(aggiornamenti.ControlloNonRiuscito):
            aggiornamenti.chiedi_ultima_versione(ClienteFinto(b'{"message": "Not Found"}'))
        with pytest.raises(aggiornamenti.ControlloNonRiuscito):
            aggiornamenti.chiedi_ultima_versione(ClienteFinto(_risposta(tag="latest")))

    def test_client_del_programma_con_robots_e_user_agent(self, monkeypatch):
        """Senza un client passato: quello del programma (app/networking/http.py), con il
        suo User-Agent e il robots.txt del sito letto prima (qui: assente, nessun divieto)."""
        import requests
        from app.networking import robots
        viste = []

        def finta(sessione, method, url, headers=None, **_k):
            viste.append((method, url, sessione.headers.get("User-Agent"), dict(headers or {})))
            if url.endswith("/robots.txt"):
                return SimpleNamespace(status_code=404, headers={}, url=url, content=b"")
            return SimpleNamespace(status_code=200, url=url, content=_risposta(),
                                   headers={"Content-Type": "application/json"})
        monkeypatch.setattr(requests.Session, "request", finta)
        monkeypatch.setattr(SETTINGS, "rate_limit_per_host", 0.0)
        robots.CACHE.azzera()
        try:
            ultima = aggiornamenti.chiedi_ultima_versione()
        finally:
            robots.CACHE.azzera()
        assert ultima.versione == "99.1.0"
        assert [v[:2] for v in viste] == [("GET", "https://api.github.com/robots.txt"),
                                          ("GET", config.API_ULTIMA_VERSIONE)]
        assert all(v[2] == SETTINGS.user_agent for v in viste)
        assert viste[1][3] == {"Accept": "application/vnd.github+json"}

    def test_robots_che_vieta_niente_richiesta(self, monkeypatch):
        import requests
        from app.networking import robots
        from app.networking.http import PercorsoVietato
        viste = []

        def finta(sessione, method, url, **_k):
            viste.append(url)
            return SimpleNamespace(status_code=200, headers={}, url=url,
                                   content=b"User-agent: *\nDisallow: /\n")
        monkeypatch.setattr(requests.Session, "request", finta)
        robots.CACHE.azzera()
        try:
            with pytest.raises(PercorsoVietato):
                aggiornamenti.chiedi_ultima_versione()
        finally:
            robots.CACHE.azzera()
        assert viste == ["https://api.github.com/robots.txt"]


# --------------------------------------------------------------- quando controllare
class TestQuandoControllare:
    OGGI = date(2026, 12, 12)
    BASE = dict(attivo=True, ultimo_controllo="2026-12-11", oggi=OGGI, offline=False,
                store=False, prova=False)

    def test_una_volta_al_giorno(self):
        assert aggiornamenti.va_controllato(**self.BASE)
        assert aggiornamenti.va_controllato(**{**self.BASE, "ultimo_controllo": ""})
        assert aggiornamenti.va_controllato(**{**self.BASE, "ultimo_controllo": None})
        assert not aggiornamenti.va_controllato(**{**self.BASE, "ultimo_controllo": "2026-12-12"})

    @pytest.mark.parametrize("chiave, valore", [
        ("attivo", False), ("attivo", "false"), ("attivo", 0), ("offline", True),
        ("store", True), ("prova", True)])
    def test_quando_no(self, chiave, valore):
        assert not aggiornamenti.va_controllato(**{**self.BASE, chiave: valore})

    def test_impostazione_predefinita_si(self):
        assert config.Settings().controlla_aggiornamenti is True
        for valore in (None, "", True, "true", 1):
            assert aggiornamenti.va_controllato(**{**self.BASE, "attivo": valore}), valore

    def test_nei_test_e_nell_autodiagnosi_mai(self, monkeypatch):
        assert aggiornamenti.in_prova()                       # pytest
        assert not aggiornamenti.va_controllato(attivo=True, ultimo_controllo="")
        monkeypatch.delitem(sys.modules, "pytest")
        monkeypatch.setenv("QT_QPA_PLATFORM", "windows")
        monkeypatch.delenv("ETFPA_NO_AUTOLOAD", raising=False)
        monkeypatch.delenv("ETFPA_NO_AGGIORNAMENTI", raising=False)
        assert not aggiornamenti.in_prova()
        monkeypatch.setenv("ETFPA_NO_AUTOLOAD", "1")          # autodiagnosi e strumenti
        assert aggiornamenti.in_prova()
        monkeypatch.delenv("ETFPA_NO_AUTOLOAD")
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
        assert aggiornamenti.in_prova()

    def test_edizione_store(self, monkeypatch):
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: True)
        assert aggiornamenti.edizione_store()
        assert not aggiornamenti.va_controllato(attivo=True, ultimo_controllo="", prova=False)

    def test_versione_saltata(self):
        nuova = aggiornamenti.UltimaVersione("1.14.1", PAGINA)
        assert aggiornamenti.da_mostrare(nuova, attuale="1.14.0")
        assert not aggiornamenti.da_mostrare(nuova, saltata="1.14.1", attuale="1.14.0")
        assert not aggiornamenti.da_mostrare(nuova, saltata="v1.14.1", attuale="1.14.0")
        assert aggiornamenti.da_mostrare(nuova, saltata="1.14.0", attuale="1.14.0")
        assert not aggiornamenti.da_mostrare(aggiornamenti.UltimaVersione("1.14.0", PAGINA),
                                             attuale="1.14.0")
        assert not aggiornamenti.da_mostrare(None)


# -------------------------------------------------------------------- worker
class TestLavoroInSottofondo:
    def test_risultato_e_errore_con_i_segnali(self, app):
        from app.gui.workers import AggiornamentiWorker, WorkerSignals
        from PySide6.QtCore import QRunnable
        assert issubclass(AggiornamentiWorker, QRunnable)
        lavoro = AggiornamentiWorker(ClienteFinto(_risposta()))
        assert isinstance(lavoro.signals, WorkerSignals)
        finiti, falliti = [], []
        lavoro.signals.finished.connect(finiti.append)
        lavoro.signals.failed.connect(falliti.append)
        lavoro.run()
        assert [u.versione for u in finiti] == ["99.1.0"] and not falliti
        lavoro = AggiornamentiWorker(ClienteFinto(HttpError("HTTP 503", status=503)))
        lavoro.signals.finished.connect(finiti.append)
        lavoro.signals.failed.connect(falliti.append)
        lavoro.run()
        assert len(finiti) == 1 and len(falliti) == 1 and falliti[0]

    def test_il_controllo_usa_il_pool_del_programma(self):
        codice = inspect.getsource(aiuto_online.ControlloAggiornamenti._avvia)
        assert "self._pool.start(lavoro)" in codice
        from app.gui import main_window
        codice = inspect.getsource(main_window.MainWindow._aggiornamenti)
        assert "self.pool" in codice


# ------------------------------------------------------- controllo automatico
class TestControlloAutomatico:
    @pytest.fixture(autouse=True)
    def _fuori_dai_test(self, monkeypatch):
        """La regola «niente rete nei test» è provata a parte: qui si provano le altre."""
        monkeypatch.setattr(aggiornamenti, "in_prova", lambda: False)
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: False)
        SETTINGS.controlla_aggiornamenti = True

    def test_versione_nuova_finestra(self, app, browser):
        cliente = ClienteFinto(_risposta())
        c = _controllo(app, cliente)
        assert c.all_avvio()
        assert len(cliente.richieste) == 1
        assert aiuto_online.leggi(aggiornamenti.CHIAVE_ULTIMO_CONTROLLO) == date.today().isoformat()
        f = c.finestra_versione
        assert f is not None and f.isVisible()
        assert f.windowTitle() == "Versione nuova disponibile"
        assert f.text() == f"È disponibile ImieiETF 99.1.0. Stai usando la versione {APP_VERSION}."
        assert browser.aperti == []                             # niente si apre da solo
        f.close()

    def test_gia_fatto_oggi_nessuna_richiesta(self, app):
        cliente = ClienteFinto(_risposta())
        aiuto_online.scrivi(aggiornamenti.CHIAVE_ULTIMO_CONTROLLO, date.today().isoformat())
        c = _controllo(app, cliente)
        assert not c.all_avvio()
        assert cliente.richieste == [] and c.finestra_versione is None

    def test_ieri_si(self, app):
        cliente = ClienteFinto(_risposta())
        ieri = (date.today() - timedelta(days=1)).isoformat()
        aiuto_online.scrivi(aggiornamenti.CHIAVE_ULTIMO_CONTROLLO, ieri)
        assert _controllo(app, cliente).all_avvio()
        assert len(cliente.richieste) == 1
        # una volta sola al giorno: la seconda apertura non chiede più
        assert not _controllo(app, cliente).all_avvio()
        assert len(cliente.richieste) == 1

    def test_impostazione_spenta_nessuna_richiesta(self, app):
        SETTINGS.controlla_aggiornamenti = False
        cliente = ClienteFinto(_risposta())
        assert not _controllo(app, cliente).all_avvio()
        assert cliente.richieste == []

    def test_modalita_offline_nessuna_richiesta(self, app):
        cliente = ClienteFinto(_risposta())
        assert not _controllo(app, cliente, offline=True).all_avvio()
        assert cliente.richieste == []

    def test_edizione_store_nessuna_richiesta(self, app, monkeypatch):
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: True)
        cliente = ClienteFinto(_risposta())
        assert not _controllo(app, cliente).all_avvio()
        assert cliente.richieste == []

    def test_nei_test_nessuna_richiesta(self, app, monkeypatch):
        monkeypatch.setattr(aggiornamenti, "in_prova", lambda: True)
        cliente = ClienteFinto(_risposta())
        assert not _controllo(app, cliente).all_avvio()
        assert cliente.richieste == []

    @pytest.mark.parametrize("tag", [f"v{APP_VERSION}", "v1.13.0", "v1.0.0", "ultima",
                                     "v99.0.0-beta"])
    def test_uguale_piu_vecchia_o_non_valida_niente(self, app, tag):
        c = _controllo(app, ClienteFinto(_risposta(tag=tag)))
        assert c.all_avvio()
        assert c.finestra_versione is None and c.messaggio is None

    def test_errore_in_silenzio(self, app):
        c = _controllo(app, ClienteFinto(HttpError("HTTP 500", status=500)))
        assert c.all_avvio()
        assert c.finestra_versione is None and c.messaggio is None and not c.in_corso()

    def test_versione_saltata(self, app):
        aiuto_online.scrivi(aggiornamenti.CHIAVE_SALTA_VERSIONE, "99.1.0")
        c = _controllo(app, ClienteFinto(_risposta()))
        assert c.all_avvio() and c.finestra_versione is None
        # una versione ancora più nuova sì
        aiuto_online.scrivi(aggiornamenti.CHIAVE_ULTIMO_CONTROLLO, "")
        c = _controllo(app, ClienteFinto(_risposta(tag="v99.2.0")))
        assert c.all_avvio() and c.finestra_versione is not None
        c.finestra_versione.close()


# ------------------------------------------------------------ dal menu Aiuto
class TestControlloDalMenu:
    @pytest.fixture(autouse=True)
    def _fuori_dallo_store(self, monkeypatch):
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: False)

    def test_anche_se_gia_fatto_oggi_e_impostazione_spenta(self, app):
        aiuto_online.scrivi(aggiornamenti.CHIAVE_ULTIMO_CONTROLLO, date.today().isoformat())
        SETTINGS.controlla_aggiornamenti = False
        cliente = ClienteFinto(_risposta())
        c = _controllo(app, cliente)
        assert c.dal_menu()
        assert len(cliente.richieste) == 1 and c.finestra_versione is not None
        c.finestra_versione.close()

    def test_versione_saltata_dal_menu_si_vede(self, app):
        aiuto_online.scrivi(aggiornamenti.CHIAVE_SALTA_VERSIONE, "99.1.0")
        c = _controllo(app, ClienteFinto(_risposta()))
        c.dal_menu()
        assert c.finestra_versione is not None
        c.finestra_versione.close()

    def test_gia_l_ultima(self, app):
        c = _controllo(app, ClienteFinto(_risposta(tag=f"v{APP_VERSION}")))
        c.dal_menu()
        assert c.finestra_versione is None
        assert c.messaggio.text() == f"Stai già usando l'ultima versione ({APP_VERSION})."
        assert c.messaggio.windowTitle() == "Controlla aggiornamenti…"
        assert not c.messaggio.isModal()
        c.messaggio.close()

    @pytest.mark.parametrize("risposta", [HttpError("HTTP 404", status=404),
                                          HttpError("Errore di rete: x"),
                                          b'{"message": "Not Found"}', b"<html></html>",
                                          _risposta(tag="v99.1.0-rc1")])
    def test_non_e_stato_possibile(self, app, risposta):
        c = _controllo(app, ClienteFinto(risposta))
        c.dal_menu()
        assert c.finestra_versione is None
        assert c.messaggio.text() == ("Non è stato possibile controllare se c'è una versione "
                                      "nuova. Riprova più tardi.")
        assert c.messaggio.icon() == QMessageBox.Icon.Warning
        c.messaggio.close()

    def test_edizione_store_solo_il_messaggio(self, app, monkeypatch):
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: True)
        cliente = ClienteFinto(_risposta())
        c = _controllo(app, cliente)
        assert not c.dal_menu()
        assert cliente.richieste == []
        assert c.messaggio.text() == ("In questa edizione gli aggiornamenti arrivano dal "
                                      "Microsoft Store.")
        c.messaggio.close()

    def test_menu_durante_il_controllo_automatico(self, app):
        """Se il controllo automatico è in corso, la risposta del menu arriva con quello."""
        c = _controllo(app, ClienteFinto(_risposta(tag=f"v{APP_VERSION}")))
        c._in_corso = True
        c._pool = SimpleNamespace(start=lambda lavoro: pytest.fail("seconda richiesta"))
        assert c.dal_menu()
        c._finito(aggiornamenti.UltimaVersione(APP_VERSION, PAGINA))
        assert c.messaggio is not None and not c.in_corso()
        c.messaggio.close()


# ---------------------------------------------------------- finestra versione nuova
class TestFinestraVersioneNuova:
    def _finestra(self, pagina=PAGINA):
        genitore = QWidget()
        f = aiuto_online.FinestraVersioneNuova(aggiornamenti.UltimaVersione("99.1.0", pagina),
                                               genitore)
        f._genitore = genitore
        return f

    def test_non_blocca(self, app):
        genitore = QWidget()
        genitore.show()
        c = aiuto_online.ControlloAggiornamenti(genitore, PoolSincrono())
        f = c.mostra_versione(aggiornamenti.UltimaVersione("99.1.0", PAGINA))
        try:
            assert f.isVisible()
            assert not f.isModal()
            assert f.windowModality() == Qt.WindowModality.NonModal
            assert QApplication.activeModalWidget() is None
            assert genitore.isEnabled()
        finally:
            f.close()
            genitore.close()

    def test_tre_pulsanti(self, app):
        f = self._finestra()
        assert (f.btn_scarica.text(), f.btn_non_ora.text(), f.btn_salta.text()) == (
            "Apri la pagina di download", "Non ora", "Salta questa versione")
        assert len(f.buttons()) == 3
        assert f.defaultButton() is f.btn_scarica and f.escapeButton() is f.btn_non_ora

    def test_apri_la_pagina_di_download(self, app, browser):
        f = self._finestra()
        f.show()
        f.btn_scarica.click()
        assert f.scelta == "scarica"
        assert browser.aperti == [PAGINA]

    def test_html_url_di_un_altro_sito_non_si_apre(self, app, browser):
        f = self._finestra("https://example.com/falso")
        f.scegli(f.btn_scarica)
        assert browser.aperti == [config.PAGINA_ULTIMA_VERSIONE]

    def test_non_ora(self, app, browser):
        f = self._finestra()
        f.show()
        f.btn_non_ora.click()
        assert f.scelta == "non_ora" and browser.aperti == []
        assert aiuto_online.leggi(aggiornamenti.CHIAVE_SALTA_VERSIONE) == ""

    def test_salta_questa_versione(self, app, browser):
        f = self._finestra()
        f.show()
        f.btn_salta.click()
        assert f.scelta == "salta" and browser.aperti == []
        assert aiuto_online.leggi(aggiornamenti.CHIAVE_SALTA_VERSIONE) == "99.1.0"

    @pytest.mark.parametrize("lingua", LINGUE[1:])
    def test_tradotta(self, app, lingua):
        i18n.imposta_lingua(lingua)
        f = self._finestra()
        assert f.windowTitle() == D5["Versione nuova disponibile"][lingua]
        assert f.text() == D5["È disponibile {app} {nuova}. Stai usando la versione {attuale}."][
            lingua].format(app="ImieiETF", nuova="99.1.0", attuale=APP_VERSION)
        assert f.btn_scarica.text() == D5["Apri la pagina di download"][lingua]
        assert f.btn_non_ora.text() == D5["Non ora"][lingua]
        assert f.btn_salta.text() == D5["Salta questa versione"][lingua]


# ------------------------------------------------- menu Aiuto e Impostazioni
def _servizio_finto():
    from app.service import AppService
    svc = AppService.__new__(AppService)
    svc.portfolio = Portfolio([PortfolioPosition(ROTTO, 1000.0)], name="Prova")
    svc.snapshots, svc.reports, svc.last_result, svc.ripartizioni = {}, {}, None, {}
    return svc


class TestMenuAiuto:
    def _voci_aiuto(self, win):
        menu = [m.menu() for m in win.menuBar().actions() if m.menu()]
        return menu[-1].title(), [a for a in menu[-1].actions() if not a.isSeparator()]

    @pytest.mark.parametrize("lingua", ("it", "de"))
    def test_voci_nel_menu_aiuto(self, app, lingua):
        from app.gui.main_window import MainWindow
        i18n.imposta_lingua(lingua)
        win = MainWindow(_servizio_finto())
        try:
            titolo, voci = self._voci_aiuto(win)
            assert titolo == i18n.tr("&Aiuto")
            assert voci == [win.act_guida, win.act_aggiornamenti, win.act_segnala, win.act_info]
            atteso = {"it": ("Controlla aggiornamenti…", "Segnala un problema…"),
                      "de": ("Nach Updates suchen…", "Problem melden…")}[lingua]
            assert (win.act_aggiornamenti.text(), win.act_segnala.text()) == atteso
        finally:
            win._chiuso = True
            win.close()

    def test_le_voci_chiamano_il_controllo_e_la_segnalazione(self, app, browser, monkeypatch):
        from app.gui.main_window import MainWindow
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: False)
        win = MainWindow(_servizio_finto())
        try:
            win.act_segnala.trigger()
            assert browser.aperti == [config.NUOVA_SEGNALAZIONE + "?template=problema.md"]
            controllo_ = win._aggiornamenti()
            assert controllo_ is win._aggiornamenti()             # uno solo per finestra
            controllo_._pool = PoolSincrono()
            controllo_.http = ClienteFinto(_risposta(tag=f"v{APP_VERSION}"))
            win.act_aggiornamenti.trigger()
            assert len(controllo_.http.richieste) == 1
            assert controllo_.messaggio is not None
            controllo_.messaggio.close()
        finally:
            win._chiuso = True
            win.close()

    def test_controllo_automatico_solo_da_run_gui(self, app):
        """Il controllo automatico parte da run_gui, dopo l'apertura della finestra: le prove
        che costruiscono la finestra (test, autodiagnosi, strumenti) non lo avviano."""
        from app.gui import main_window
        sorgente = inspect.getsource(main_window.run_gui)
        assert sorgente.index("win.show()") < sorgente.index("win.avvia_controllo_aggiornamenti()")
        assert "avvia_controllo_aggiornamenti" not in inspect.getsource(
            main_window.MainWindow.__init__)
        assert "QTimer.singleShot(RITARDO_ALL_AVVIO" in inspect.getsource(
            main_window.MainWindow.avvia_controllo_aggiornamenti)

    def test_controllo_all_avvio_nei_test_senza_rete(self, app):
        from app.gui.main_window import MainWindow
        win = MainWindow(_servizio_finto())
        try:
            cliente = ClienteFinto(_risposta())
            win._aggiornamenti().http = cliente
            win._controlla_aggiornamenti_all_avvio()
            assert cliente.richieste == []
            assert not win._aggiornamenti().in_corso()
        finally:
            win._chiuso = True
            win.close()


class TestImpostazioni:
    def test_casella_e_nota(self, app, monkeypatch):
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: False)
        d = dialogs.SettingsDialog()
        try:
            casella = d.controlla_aggiornamenti
            assert casella.text() == "Controlla una volta al giorno se c'è una versione nuova"
            nota = ("Il programma chiede a GitHub solo il numero dell'ultima versione: non "
                    "invia nessun dato.")
            assert casella.toolTip() == nota and nota in d.nota_aggiornamenti.text()
            assert casella.isChecked()                          # predefinito: sì
        finally:
            d.close()

    @pytest.mark.parametrize("lingua", LINGUE[1:])
    def test_casella_tradotta(self, app, monkeypatch, lingua):
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: False)
        i18n.imposta_lingua(lingua)
        d = dialogs.SettingsDialog()
        try:
            assert d.controlla_aggiornamenti.text() == D5[
                "Controlla una volta al giorno se c'è una versione nuova"][lingua]
            assert d.controlla_aggiornamenti.toolTip() == D5[
                "Il programma chiede a GitHub solo il numero dell'ultima versione: non invia "
                "nessun dato."][lingua]
        finally:
            d.close()

    def test_salvata_come_le_altre(self, app, monkeypatch):
        from app.gui.impostazioni import qsettings
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: False)
        assert ("aggiornamenti/controlla", "controlla_aggiornamenti", bool) in dialogs._PERSISTED
        d = dialogs.SettingsDialog()
        d.controlla_aggiornamenti.setChecked(False)
        d._accept()
        assert SETTINGS.controlla_aggiornamenti is False
        assert qsettings().value(aggiornamenti.CHIAVE_CONTROLLA, True, type=bool) is False
        SETTINGS.controlla_aggiornamenti = True
        dialogs.load_persisted_settings()                     # all'avvio successivo
        assert SETTINGS.controlla_aggiornamenti is False

    def test_nell_edizione_store_non_compare(self, app, monkeypatch):
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: True)
        SETTINGS.controlla_aggiornamenti = True
        d = dialogs.SettingsDialog()
        try:
            assert d.controlla_aggiornamenti is None and d.nota_aggiornamenti is None
            testi = [w.text() for w in d.findChildren(QWidget) if hasattr(w, "text")
                     and isinstance(w.text(), str)]
            assert not any("GitHub" in t or "versione nuova" in t for t in testi)
            d._accept()
            assert SETTINGS.controlla_aggiornamenti is True       # nessun cambiamento
        finally:
            d.close()


# --------------------------------------------------------- guasti delle fonti
def _rep(status, provider=ISHARES, message="", isin=ROTTO):
    return ETFReport(isin=isin, name=isin, provider=provider, amount=0.0, method=None,
                     source_url=None, source_type=None, holdings_date=None, status=status,
                     message=message)


class TestGuastiDelleFonti:
    @pytest.mark.parametrize("status, provider, messaggio, stato", [
        (FetchStatus.FAILED, ISHARES, "Discovery fallita: HTTP 404", Stato.ERRORE),
        (FetchStatus.FAILED, "Vanguard", "403 Forbidden: la fonte rifiuta l'accesso automatico.",
         Stato.ERRORE),
        (FetchStatus.SUSPECT, "Amundi ETF", "Nuovo dataset sospetto: pesi 12%", Stato.ERRORE),
        (FetchStatus.FAILED, "Invesco", "Nessuna fonte holdings disponibile per questo ETF.",
         Stato.ERRORE),
        (FetchStatus.CACHED_STALE, "SPDR / State Street",
         "Aggiornamento fallito. Ultimi dati disponibili: 01/12/2026. Dettaglio: HTTP 500",
         Stato.NON_RAGGIUNTA),
        (FetchStatus.CACHED_STALE, "HSBC Asset Management",
         "Nuovo dataset sospetto: x La cache precedente NON è stata sovrascritta.",
         Stato.NON_RAGGIUNTA),
    ])
    def test_guasto(self, status, provider, messaggio, stato):
        g = guasto_della_fonte(_rep(status, provider, messaggio), stato)
        assert g is not None and g.emittente == provider and g.dettaglio == messaggio

    @pytest.mark.parametrize("status, provider, messaggio, stato", [
        # rete o collegamento: può dipendere dal PC
        (FetchStatus.FAILED, ISHARES, "Discovery fallita: Errore di rete: timed out",
         Stato.ERRORE),
        (FetchStatus.CACHED_STALE, ISHARES, "Aggiornamento fallito. Dettaglio: Errore di rete: x",
         Stato.NON_RAGGIUNTA),
        (FetchStatus.FAILED, ISHARES, "Il robots.txt di www.ishares.com non è raggiungibile (x)",
         Stato.ERRORE),
        (FetchStatus.FAILED, ISHARES, "La fonte online è troppo lenta: download interrotto.",
         Stato.ERRORE),
        # ISIN senza fonte automatica, ISIN non valido, emittenti solo manuali
        (FetchStatus.CACHED_STALE, ISHARES, "Nessun emittente con fonte automatica ha "
         "riconosciuto questo ISIN (iShares, ...).", Stato.NON_RAGGIUNTA),
        (FetchStatus.FAILED, ISHARES, "ISIN non valido (controllo di cifra fallito).",
         Stato.ERRORE),
        (FetchStatus.CACHED_STALE, "UBS ETF", "Il sito di UBS rifiuta le richieste",
         Stato.NON_RAGGIUNTA),
        (FetchStatus.CACHED_STALE, "WisdomTree", "Ultimi dati disponibili", Stato.NON_RAGGIUNTA),
        (FetchStatus.CACHED_STALE, "Xtrackers / DWS", "HTTP 404", Stato.NON_RAGGIUNTA),
        (FetchStatus.NOT_SUPPORTED, ISHARES, "Provider 'x' non disponibile.",
         Stato.NON_SUPPORTATO),
        (FetchStatus.FAILED, "Import manuale", "Import manuale fallito: x", Stato.ERRORE),
        (FetchStatus.FAILED, ISHARES, "Import manuale fallito: x", Stato.ERRORE),
        (FetchStatus.MANUAL, ISHARES, "Dati da import manuale", Stato.ERRORE),
        (FetchStatus.FAILED, None, "HTTP 404", Stato.ERRORE),
        # dati dalla cache per scelta, mai scaricati, errore del programma
        (FetchStatus.FAILED, ISHARES, "Nessun dato salvato per questo ETF: premi 'Aggiorna "
         "dati' per scaricarlo.", Stato.ERRORE),
        (FetchStatus.CACHED_STALE, ISHARES, "Modalità offline: dati dalla cache locale (x).",
         Stato.NON_RAGGIUNTA),
        (FetchStatus.CACHED_STALE, ISHARES, "Aggiornamento non riuscito per un errore imprevisto "
         "(KeyError).", Stato.NON_RAGGIUNTA),
        # stati che non sono guasti
        (FetchStatus.FAILED, ISHARES, "HTTP 404", Stato.VECCHIO),
        (FetchStatus.FAILED, ISHARES, "HTTP 404", Stato.IN_RITARDO),
        (FetchStatus.OK, ISHARES, "HTTP 404", Stato.ERRORE),
    ])
    def test_non_guasto(self, status, provider, messaggio, stato):
        assert guasto_della_fonte(_rep(status, provider, messaggio), stato) is None

    def test_offline_mai(self):
        rep = _rep(FetchStatus.FAILED, ISHARES, "HTTP 404")
        assert guasto_della_fonte(rep, Stato.ERRORE) is not None
        assert guasto_della_fonte(rep, Stato.ERRORE, offline=True) is None

    def test_nove_emittenti_automatici(self):
        assert controllo.emittenti_automatici() == {
            "iShares / BlackRock", "Amundi ETF", "SPDR / State Street", "HSBC Asset Management",
            "Vanguard", "J.P. Morgan Asset Management", "Franklin Templeton", "VanEck",
            "Invesco"}


def _analisi():
    """Portafoglio di quattro ETF: fonte che risponde con errore (nessun dato salvato),
    fonte non raggiunta per la rete (cache), emittente solo con l'import manuale (cache),
    file nuovo sospetto (cache): solo il primo e l'ultimo sono guasti della fonte."""
    import main
    snaps, dichiarate = main._snapshot_di_prova()
    pf = Portfolio([PortfolioPosition(i, 10000.0 * (n + 1)) for n, i in enumerate(snaps)],
                   name="Prova")
    snaps.pop(ROTTO)
    reports = {i: _rep(FetchStatus.OK, isin=i) for i in pf_isin(pf)}
    reports[ROTTO] = replace(_rep(FetchStatus.FAILED, message=(
        r"Discovery fallita: HTTP 404 su C:\Users\utente\Documenti\holdings.csv, "
        "fondo LU0908500753, 1.234,56 EUR")), name="iShares Core MSCI World UCITS ETF")
    for isin, provider, messaggio in (
            (RETE, ISHARES, "Aggiornamento fallito. Ultimi dati disponibili: 01/12/2026. "
                            "Dettaglio: Errore di rete: timed out"),
            (SOLO_MANUALE, "UBS ETF", "Ultimi dati disponibili: 01/12/2026. Il sito di UBS "
                                      "rifiuta le richieste dei programmi come questo."),
            (SOSPETTO, ISHARES, "Nuovo dataset sospetto: somma dei pesi 40,00%. La cache "
                                "precedente NON è stata sovrascritta.")):
        snaps[isin].status = FetchStatus.CACHED_STALE
        snaps[isin].message = messaggio
        reports[isin] = _rep(FetchStatus.CACHED_STALE, provider, messaggio, isin)
    res = analyse(pf, snaps, reports, dichiarate=dichiarate)
    from app.analytics.chiusure import CATALOGO, SegnaleChiusura
    ora = datetime.now()
    chiusura = SegnaleChiusura(isin=RETE, fonte=CATALOGO, emittente=ISHARES, letto_il=ora,
                               visto_il=ora - timedelta(days=2))
    return res, riepiloga(res, chiusure=[chiusura])


def pf_isin(pf):
    return [p.isin for p in pf.positions]


class TestAvvisiDelControllo:
    def test_guasto_solo_per_i_guasti(self):
        _res, ctl = _analisi()
        guasti = {(a.isin, a.tipo) for a in ctl.avvisi if a.guasto is not None}
        assert guasti == {(ROTTO, "errore"), (SOSPETTO, "non_raggiunta")}
        tipi = {a.tipo for a in ctl.avvisi}
        assert {"errore", "non_raggiunta", "chiusura_catalogo"} <= tipi
        # tutti gli altri senza: rete, solo import manuale, chiusure, informativi
        for a in ctl.avvisi:
            if (a.isin, a.tipo) not in guasti:
                assert a.guasto is None, (a.isin, a.tipo)
        rotto = next(a for a in ctl.avvisi if a.guasto is not None and a.isin == ROTTO)
        assert rotto.guasto.emittente == ISHARES
        # il dettaglio del guasto non ha l'importo del portafoglio (il dettaglio dell'avviso sì)
        assert "10.000" in rotto.dettaglio and "10.000" not in rotto.guasto.dettaglio

    def test_offline_nessun_guasto(self):
        res, _ = _analisi()
        assert not any(a.guasto for a in riepiloga(res, offline=True).avvisi)


class TestCollegamentoNegliAvvisi:
    def _finestra(self):
        from app.gui.main_window import MainWindow
        res, ctl = _analisi()
        win = MainWindow(_servizio_finto())
        win._ultima_analisi = datetime(2026, 12, 12, 9, 30)
        win._fill_alerts(ctl)
        return win, ctl

    def test_dashboard_solo_accanto_ai_guasti(self, app):
        win, ctl = self._finestra()
        try:
            html = win.dash_alerts.toHtml()
            numeri = sorted(int(n) for n in re.findall(r'href="segnala:(\d+)"', html))
            assert numeri == [i for i, a in enumerate(ctl.avvisi) if a.guasto is not None]
            assert len(numeri) == 2
            assert win.dash_alerts.toPlainText().count("Segnala un problema") == 2
            assert not win.dash_alerts.openLinks()
        finally:
            win._chiuso = True
            win.close()

    def test_dashboard_clic_apre_la_segnalazione(self, app, browser):
        win, ctl = self._finestra()
        try:
            numero = next(i for i, a in enumerate(ctl.avvisi)
                          if a.guasto is not None and a.isin == ROTTO)
            win._segnala_da_dashboard(QUrl(f"segnala:{numero}"))
            altro = next(i for i, a in enumerate(ctl.avvisi) if a.guasto is None)
            win._segnala_da_dashboard(QUrl(f"segnala:{altro}"))   # non è un guasto: niente
            win._segnala_da_dashboard(QUrl("segnala:999"))
            win._segnala_da_dashboard(QUrl("https://example.com"))
        finally:
            win._chiuso = True
            win.close()
        (indirizzo,) = browser.aperti
        _controlla_segnalazione(indirizzo, ROTTO, "2026-12-12")

    def test_finestra_degli_avvisi_solo_accanto_ai_guasti(self, app, browser):
        _res, ctl = _analisi()
        d = dialogs.AvvisiDialog()
        try:
            d.mostra(ctl.avvisi, quando=datetime(2026, 12, 11, 18, 0))
            assert not d.dettaglio.openLinks()
            con_collegamento = []
            for r in range(d.tabella.rowCount()):
                d.tabella.selectRow(r)
                html = d.dettaglio.toHtml()
                a = d._visibili[r]
                assert ("segnala:" in html) == (a.guasto is not None), (a.isin, a.tipo)
                if a.guasto is not None:
                    assert "Segnala un problema" in d.dettaglio.toPlainText()
                    con_collegamento.append(r)
                    d._collegamento(QUrl(f"segnala:{r}"))
            assert len(con_collegamento) == 2
        finally:
            d.close()
        assert len(browser.aperti) == 2
        for indirizzo in browser.aperti:
            campi = parse_qs(urlsplit(indirizzo).query)
            assert "2026-12-11" in campi["body"][0]
        isin = {parse_qs(urlsplit(i).query)["title"][0].split()[3].rstrip(":")
                for i in browser.aperti}
        assert isin == {ROTTO, SOSPETTO}

    @pytest.mark.parametrize("lingua", LINGUE[1:])
    def test_collegamento_tradotto(self, lingua):
        i18n.imposta_lingua(lingua)
        assert f">{D5['Segnala un problema'][lingua]}</a>" in aiuto_online.collegamento_segnala(3)
        assert aiuto_online.numero_da_collegamento(QUrl("segnala:3")) == 3
        assert aiuto_online.numero_da_collegamento("segnala:x") is None
        assert aiuto_online.numero_da_collegamento("https://example.com/segnala:3") is None


# ------------------------------------------------------------- segnalazione
def _controlla_segnalazione(indirizzo: str, isin: str, giorno: str) -> tuple[str, str]:
    """Titolo e testo della segnalazione di un guasto: niente importi, altri ISIN, file o
    percorsi; le informazioni decise ci sono."""
    assert indirizzo.startswith(f"{PROGETTO}/issues/new?")
    assert len(indirizzo) < 3000
    campi = parse_qs(urlsplit(indirizzo).query)
    assert set(campi) == {"title", "body"}
    titolo, testo = campi["title"][0], campi["body"][0]
    assert titolo == f"{ISHARES} {isin}: problema con la fonte"
    for atteso in (f"Versione del programma: {APP_VERSION}", f"Emittente: {ISHARES}",
                   f"ISIN: {isin}", f"Data: {giorno}",
                   "Prima di inviare controlla il testo: la segnalazione è pubblica."):
        assert atteso in testo, atteso
    tutto = titolo + "\n" + testo
    altri = set(re.findall(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b", tutto)) - {isin}
    assert not altri, altri
    for vietato in ("EUR", "€", "10.000", "1.234,56", "20.000", "Users", "utente", ".csv",
                    "C:", "\\", "Documenti"):
        assert vietato not in tutto, vietato
    return titolo, testo


class TestSegnalazione:
    def test_menu_con_il_modello(self):
        assert segnalazione.indirizzo_segnalazione() == \
            f"{PROGETTO}/issues/new?template=problema.md"
        assert (RADICE / ".github" / "ISSUE_TEMPLATE" / segnalazione.MODELLO_PROBLEMA).is_file()

    def test_guasto_titolo_e_testo(self):
        indirizzo = segnalazione.indirizzo_guasto(
            ISHARES, ROTTO, f"{ROTTO} iShares Core MSCI World: dati non disponibili. HTTP 404",
            date(2026, 12, 12))
        titolo, testo = _controlla_segnalazione(indirizzo, ROTTO, "2026-12-12")
        assert f"Avviso: {ROTTO} iShares Core MSCI World: dati non disponibili. HTTP 404" in testo
        # la frase sulla segnalazione pubblica si vede scrivendo, non nella pagina pubblicata
        assert "<!-- Prima di inviare controlla il testo: la segnalazione è pubblica. -->" in testo
        # costruito con urllib.parse: spazi come %20, nessun carattere fuori posto
        assert " " not in indirizzo and "\n" not in indirizzo and "%20" in indirizzo

    _PEZZI_VIETATI = ("1.234", "234", "250", "1,000", "10.000", "IE00B5BMR087", "LU0908500753",
                      "Users", "home", "server", "LOCALAPPDATA", ".csv", ".pdf", ".json",
                      ".xlsx", "@example", "ishares.com")

    @pytest.mark.parametrize("sporco", [
        "1.234,56 EUR", "EUR 1.234,56", "€ 250", "250 €", "$1,000", "10.000 EUR non analizzati",
        "1 234,56 EUR", "EUR 1 234,56",
        "IE00B5BMR087", "LU0908500753",
        "holdings.csv", "report.pdf", "nome@example.com",
        "https://www.ishares.com/it/x/IE00B5BMR087/holdings.csv"])
    def test_ripulisce_il_testo(self, sporco):
        pulito = segnalazione.ripulisci(f"HTTP 404 {sporco} fine", ROTTO)
        assert pulito.startswith("HTTP 404") and pulito.endswith("fine")
        for pezzo in self._PEZZI_VIETATI:
            assert pezzo not in pulito, (sporco, pulito)

    @pytest.mark.parametrize("sporco", [
        r"C:\Users\utente\Documenti\portafoglio.json", "/home/utente/dati/x.csv",
        r"\\server\condivisa\file.xlsx", "%LOCALAPPDATA%\\ETFPortfolioAnalyzer\\x"])
    def test_ripulisce_i_percorsi(self, sporco):
        """Un percorso senza virgolette arriva fino alla fine della riga o al primo
        carattere che non può stare in un nome di file («|» separa i messaggi delle fonti):
        anche le parole dopo il percorso se ne vanno, mai un pezzo del percorso resta."""
        for testo, atteso in ((f"HTTP 404 {sporco} fine", "HTTP 404 …"),
                              (f"HTTP 404 {sporco} | fine", "HTTP 404 … | fine")):
            pulito = segnalazione.ripulisci(testo, ROTTO)
            assert pulito == atteso, (sporco, pulito)
            for pezzo in self._PEZZI_VIETATI:
                assert pezzo not in pulito, (sporco, pulito)

    def test_l_isin_dell_etf_resta(self):
        assert segnalazione.ripulisci(f"{ROTTO}: dati non disponibili", ROTTO) == \
            f"{ROTTO}: dati non disponibili"

    def test_lunghezza_contenuta(self):
        lungo = "Nuovo dataset sospetto: " + "colonna mancante; " * 400
        indirizzo = segnalazione.indirizzo_guasto(ISHARES, ROTTO, lungo, date(2026, 12, 12))
        assert len(indirizzo) < 3000
        testo = parse_qs(urlsplit(indirizzo).query)["body"][0]
        riga = next(r for r in testo.splitlines() if r.startswith("- Avviso: "))
        assert len(riga) <= len("- Avviso: ") + segnalazione.LUNGHEZZA_AVVISO

    def test_solo_per_gli_avvisi_di_guasto(self):
        _res, ctl = _analisi()
        for a in ctl.avvisi:
            indirizzo = segnalazione.indirizzo_per_avviso(a, date(2026, 12, 12))
            assert (indirizzo is not None) == (a.guasto is not None), (a.isin, a.tipo)
            if indirizzo:
                _controlla_segnalazione(indirizzo, a.isin, "2026-12-12")

    @pytest.mark.parametrize("lingua", LINGUE[1:])
    def test_nella_lingua_del_programma(self, lingua):
        i18n.imposta_lingua(lingua)
        indirizzo = segnalazione.indirizzo_guasto(ISHARES, ROTTO, "HTTP 404", date(2026, 12, 12))
        campi = parse_qs(urlsplit(indirizzo).query)
        assert campi["title"][0] == SEGNALAZIONE["{emittente} {isin}: problema con la fonte"][
            lingua].format(emittente=ISHARES, isin=ROTTO)
        testo = campi["body"][0]
        assert D5["Prima di inviare controlla il testo: la segnalazione è pubblica."][lingua] \
            in testo
        for chiave, valori in (("Versione del programma: {versione}", {"versione": APP_VERSION}),
                               ("Emittente: {emittente}", {"emittente": ISHARES}),
                               ("ISIN: {isin}", {"isin": ROTTO}),
                               ("Data: {data}", {"data": "2026-12-12"})):
            assert SEGNALAZIONE[chiave][lingua].format(**valori) in testo, chiave


# ----------------------------------------------------------------- traduzioni
class TestTraduzioni:
    @pytest.mark.parametrize("lingua", LINGUE[1:])
    def test_testi_d5_alla_lettera(self, lingua):
        catalogo = json.loads((RADICE / "resources" / "i18n" / f"{lingua}.json")
                              .read_text(encoding="utf-8"))
        for chiave, tradotte in {**D5, **SEGNALAZIONE}.items():
            assert catalogo.get(chiave) == tradotte[lingua], (lingua, chiave)
        assert list(catalogo) == sorted(catalogo)

    def test_nel_programma(self):
        """Ogni testo nuovo è scritto nel codice dentro tr() (o N_()), quindi estratto."""
        strumento = RADICE / "tools" / "estrai_testi.py"
        if not strumento.is_file():
            pytest.skip("tools/estrai_testi.py non presente in questo albero")
        import importlib.util
        spec = importlib.util.spec_from_file_location("estrai_testi_1140", strumento)
        modulo = importlib.util.module_from_spec(spec)
        scrive_pyc = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(modulo)
        finally:
            sys.dont_write_bytecode = scrive_pyc
        testi, errori = modulo.estrai()
        assert not errori, errori[:5]
        for chiave in {**D5, **SEGNALAZIONE}:
            assert chiave in testi, chiave
            for lingua in LINGUE[1:]:
                tradotta = {**D5, **SEGNALAZIONE}[chiave][lingua]
                assert not modulo.problemi_traduzione(chiave, tradotta), (lingua, chiave)
        modello = json.loads((RADICE / "traduzioni" / "testi.json").read_text(encoding="utf-8"))
        assert {**D5, **SEGNALAZIONE}.keys() <= {v["it"] for v in modello}

    def test_il_nome_viene_da_config(self):
        """Il testo della finestra usa NOME_PROGRAMMA: nessun altro punto scrive il nome."""
        codice = inspect.getsource(aiuto_online.FinestraVersioneNuova.__init__)
        assert "app=config.NOME_PROGRAMMA" in codice


# --------------------------------------------------------------- autodiagnosi
class TestAutodiagnosi:
    @pytest.fixture
    def win(self, app):
        from app.gui.main_window import MainWindow
        w = MainWindow(_servizio_finto())
        yield w
        w._chiuso = True
        w.close()

    def test_selftest_1140(self, app):
        import main
        from app.gui.main_window import MainWindow
        i18n.imposta_lingua("es")                         # la finestra nasce in spagnolo
        finestra = MainWindow(_servizio_finto())
        try:
            esito = main._selftest_1140(finestra)
        finally:
            finestra._chiuso = True
            finestra.close()
        assert esito.startswith("1.14.0: avviso di versione nuova")
        assert "«Buscar actualizaciones…»" in esito and "«Informar de un problema…»" in esito
        assert esito.endswith("testi in 5 lingue")
        assert i18n.lingua() == "es"                      # la lingua in uso non cambia

    def test_senza_rete(self, win, monkeypatch):
        """La fixture _senza_rete fa fallire ogni richiesta vera: l'autodiagnosi passa."""
        import main
        assert main._selftest_1140(win).startswith("1.14.0: ")

    def test_si_accorge_dei_testi_non_tradotti(self, win, monkeypatch):
        import main
        vero = i18n._carica
        monkeypatch.setattr(i18n, "_carica", lambda codice: {
            k: v for k, v in vero(codice).items() if k != "Segnala un problema…"})
        with pytest.raises(RuntimeError, match="non tradotti"):
            main._selftest_1140(win)
        assert i18n.lingua() == "it"

    def test_si_accorge_della_voce_mancante(self, win):
        import main
        menu = [m.menu() for m in win.menuBar().actions() if m.menu()][-1]
        menu.removeAction(win.act_segnala)
        with pytest.raises(RuntimeError, match="menu Aiuto"):
            main._selftest_1140(win)

    def test_si_accorge_di_una_richiesta_di_rete(self, win, monkeypatch):
        import main
        monkeypatch.setattr(aggiornamenti, "in_prova", lambda: False)
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: False)
        with pytest.raises(RuntimeError, match="richiesta di rete"):
            main._selftest_1140(win)

    def test_nell_elenco_dell_autodiagnosi(self):
        import main
        codice = inspect.getsource(main._selftest_gui)
        assert "esito_1140 = _selftest_1140(win)" in codice
        assert codice.index("{esito_1130}") < codice.index("{esito_1140}") \
            < codice.index("{esito_licenze}")
        assert codice.index("esito_1140 = _selftest_1140(win)") < codice.index("win.close()")


# ======================================================================================
# Correzioni dopo la revisione della 1.14.0 (P1-P7)
# ======================================================================================
def _isin_della_segnalazione(indirizzo: str) -> str:
    titolo = parse_qs(urlsplit(indirizzo).query)["title"][0]
    (isin,) = re.findall(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b", titolo)
    return isin


def _due_guasti():
    """A (critico, iShares) e B (alto, Vanguard): entrambi guasti di una fonte automatica."""
    a = controllo.Avviso(controllo.Priorita.CRITICO, f"{ROTTO} X: dati non disponibili", "",
                         ROTTO, tipo="errore",
                         guasto=controllo.GuastoFonte(ISHARES, "HTTP 404"))
    b = controllo.Avviso(controllo.Priorita.ALTO, f"{SOSPETTO} Y: fonte non raggiunta", "",
                         SOSPETTO, tipo="non_raggiunta",
                         guasto=controllo.GuastoFonte("Vanguard", "Aggiornamento fallito. "
                                                                  "Dettaglio: HTTP 500"))
    return a, b


class TestP1SegnalaLAvvisoMostrato:
    """P1: «Segnala un problema» nella finestra degli avvisi segnala sempre l'avviso che si
    sta leggendo nel dettaglio, anche dopo un cambio del filtro «Mostra:» o una nuova
    analisi a finestra aperta (la riga 0 già selezionata non faceva ripartire il dettaglio:
    dettaglio di A, segnalazione di B)."""

    #: indici del filtro «Mostra:» (AvvisiDialog._FILTRI)
    CRITICI, ALTI, MEDI = 2, 3, 4

    def test_cambio_del_filtro(self, app, browser):
        a, b = _due_guasti()
        d = dialogs.AvvisiDialog()
        try:
            d.mostra([a, b], quando=datetime(2026, 12, 12, 10, 0))
            d.show()
            assert d.tabella.currentRow() == 0 and d._avviso_dettaglio is a
            d.filtro.setCurrentIndex(self.ALTI)               # resta solo B, sempre in riga 0
            assert d.righe_visibili == 1 and d._avviso_dettaglio is b
            assert SOSPETTO in d.dettaglio.toPlainText()
            assert ROTTO not in d.dettaglio.toPlainText()
            d.dettaglio.anchorClicked.emit(QUrl("segnala:0"))
            d.filtro.setCurrentIndex(self.CRITICI)            # resta solo A, in riga 0
            assert ROTTO in d.dettaglio.toPlainText() and d._avviso_dettaglio is a
            d.dettaglio.anchorClicked.emit(QUrl("segnala:0"))
        finally:
            d.close()
        assert [_isin_della_segnalazione(u) for u in browser.aperti] == [SOSPETTO, ROTTO]

    def test_nuova_analisi_a_finestra_aperta(self, app, browser):
        """mostra() ripetuto (MainWindow lo chiama dopo ogni analisi se la finestra è aperta)."""
        a, b = _due_guasti()
        d = dialogs.AvvisiDialog()
        try:
            d.mostra([a], quando=datetime(2026, 12, 12, 9, 0))
            d.show()
            d.mostra([b], quando=datetime(2026, 12, 12, 10, 0))
            assert d._avviso_dettaglio is b
            assert SOSPETTO in d.dettaglio.toPlainText()
            assert ROTTO not in d.dettaglio.toPlainText()
            d.dettaglio.anchorClicked.emit(QUrl("segnala:0"))
            d.mostra([a, b], quando=datetime(2026, 12, 12, 11, 0))
            assert d._avviso_dettaglio is a and ROTTO in d.dettaglio.toPlainText()
            d.dettaglio.anchorClicked.emit(QUrl("segnala:0"))
        finally:
            d.close()
        assert [_isin_della_segnalazione(u) for u in browser.aperti] == [SOSPETTO, ROTTO]

    def test_niente_se_il_dettaglio_non_e_un_guasto(self, app, browser):
        a, _b = _due_guasti()
        informativo = controllo.Avviso(controllo.Priorita.ALTO, f"{RETE}: dati vecchi", "",
                                       RETE, tipo="in_ritardo")
        d = dialogs.AvvisiDialog()
        try:
            d.mostra([a, informativo], quando=datetime(2026, 12, 12, 10, 0))
            d.show()
            d.filtro.setCurrentIndex(self.ALTI)               # in riga 0 l'avviso senza guasto
            assert d._avviso_dettaglio is informativo
            assert "segnala:" not in d.dettaglio.toHtml()
            d.dettaglio.anchorClicked.emit(QUrl("segnala:0"))  # collegamento rimasto: niente
            d.filtro.setCurrentIndex(self.MEDI)               # nessun avviso con il filtro
            assert d.righe_visibili == 0 and d._avviso_dettaglio is None
            d.dettaglio.anchorClicked.emit(QUrl("segnala:0"))
            d.mostra([], quando=datetime(2026, 12, 12, 11, 0))
            assert d._avviso_dettaglio is None
            d.dettaglio.anchorClicked.emit(QUrl("segnala:0"))
        finally:
            d.close()
        assert browser.aperti == []


class TestP2PercorsiEErroriDelPC:
    """P2: nella segnalazione pubblica nessun pezzo di un percorso con spazi (prima
    «C:\\Users\\utente Rossi\\...» lasciava «Rossi»); gli errori del PC e i prodotti senza
    composizione non sono guasti della fonte (niente collegamento)."""

    # nei percorsi dei profili («Users») il nome è «utente ...»: un nome di esempio che il
    # controllo prima di pubblicare non scambia per quello di una persona; lo spazio resta
    VIETATI = ("Mario", "Rossi", "utente", "personali", "nas", "Users", "AppData", "Dell",
               "Acqua", "Angelo", "documenti", "Desktop", "LOCALAPPDATA", "home", ".json",
               ".csv")

    @pytest.mark.parametrize("testo, atteso", [
        # fra virgolette (come li scrive Python in un errore): il testo dopo resta
        ("Accesso negato: " + repr("C:\\Users\\utente Rossi\\AppData\\Local\\x\\" + ROTTO)
         + " riprova", "Accesso negato: … riprova"),
        ("errore 'D:\\Dati personali\\Portafoglio di Mario\\a b.csv' fine", "errore … fine"),
        ("non raggiungibile: '\\\\nas\\Mario Rossi\\documenti' | HTTP 500",
         "non raggiungibile: … | HTTP 500"),
        ("\"C:\\Users\\utente D'Angelo\\x.csv\" | HTTP 404", "… | HTTP 404"),
        ("'%LOCALAPPDATA%\\Mario Rossi\\x' fine", "… fine"),
        ("'/home/utente rossi/x' e poi", "… e poi"),
        # senza virgolette: fino alla fine della riga o a «|»
        ("Errore: D:\\Dati personali\\Portafoglio di Mario\\cartella", "Errore: …"),
        ("\\\\nas\\Mario Rossi\\documenti", "…"),
        ("file C:\\Users\\utente Rossi\\Desktop\\portafoglio Mario.json", "file …"),
        ("D:\\Dati di Dell'Acqua\\x | HTTP 500", "… | HTTP 500"),
        ("C:/Users/utente Rossi/Desktop/x\nseconda riga", "… seconda riga"),
    ])
    def test_percorsi_con_spazi(self, testo, atteso):
        pulito = segnalazione.ripulisci(testo, ROTTO)
        assert pulito == atteso
        for pezzo in self.VIETATI:
            assert pezzo not in pulito, (testo, pulito)

    def test_l_errore_del_revisore_non_va_nella_segnalazione(self):
        """Il caso trovato dalla revisione: errore inatteso con un percorso fra virgolette."""
        messaggio = ("csv: errore inatteso [WinError 5] Accesso negato: "
                     + repr("C:\\Users\\utente Rossi\\AppData\\Local\\ETFPortfolioAnalyzer\\raw"
                            "\\ishares\\" + ROTTO))
        assert guasto_della_fonte(_rep(FetchStatus.FAILED, ISHARES, messaggio),
                                  Stato.ERRORE) is None
        # e anche se il testo finisse in una segnalazione, il percorso non ci sarebbe
        indirizzo = segnalazione.indirizzo_guasto(ISHARES, ROTTO, messaggio, date(2026, 12, 12))
        testo = parse_qs(urlsplit(indirizzo).query)["body"][0]
        for pezzo in self.VIETATI + ("C:", "\\"):
            assert pezzo not in testo, pezzo

    @pytest.mark.parametrize("provider, messaggio", [
        (ISHARES, "csv: errore inatteso KeyError('Weight (%)')"),
        (ISHARES, "csv: errore inatteso [WinError 5] Accesso negato: 'C:\\x'"),
        ("Vanguard", "Aggiornamento fallito. Ultimi dati disponibili: 01/12/2026. Dettaglio: "
                     "xlsx: errore inatteso [Errno 28] No space left on device"),
        ("Amundi ETF", "[WinError 32] Impossibile accedere al file"),
        ("Invesco", "Prodotto Invesco a sottostante fisico (ETC): l'emittente non pubblica un "
                    "elenco di titoli, solo la dichiarazione del metallo detenuto. Nessuna "
                    "composizione scaricabile."),
    ])
    def test_errori_del_pc_e_etc_non_sono_guasti(self, provider, messaggio):
        for status, stato in ((FetchStatus.FAILED, Stato.ERRORE),
                              (FetchStatus.CACHED_STALE, Stato.NON_RAGGIUNTA)):
            guasto = guasto_della_fonte(_rep(status, provider, messaggio), stato)
            assert guasto is None
            # quindi nessun collegamento «Segnala un problema» per l'avviso
            avviso = controllo.Avviso(controllo.Priorita.CRITICO, f"{ROTTO}: x", messaggio,
                                      ROTTO, tipo="errore", guasto=guasto)
            assert segnalazione.indirizzo_per_avviso(avviso, date(2026, 12, 12)) is None

    def test_il_messaggio_etc_e_quello_di_invesco(self):
        from app.providers.invesco import ETC_MESSAGE
        assert ETC_MESSAGE.startswith("Prodotto Invesco a sottostante fisico")
        assert "Prodotto Invesco a sottostante fisico" in controllo._NON_GUASTI
        # «errore inatteso» è la parola di app/providers/base.py
        sorgente = (RADICE / "app" / "providers" / "base.py").read_text(encoding="utf-8")
        assert "errore inatteso" in sorgente and "errore inatteso" in controllo._NON_GUASTI

    def test_un_guasto_vero_resta_un_guasto(self):
        for messaggio in ("Discovery fallita: HTTP 404", "HTTP 500",
                          "Nuovo dataset sospetto: pesi 12%"):
            assert guasto_della_fonte(_rep(FetchStatus.FAILED, ISHARES, messaggio),
                                      Stato.ERRORE) is not None


class TestP3FinestraAutomaticaSenzaFuoco:
    """P3: la finestra «Versione nuova disponibile» del controllo AUTOMATICO si mostra senza
    prendere il fuoco e il pulsante predefinito è «Non ora»: un Invio premuto mentre si
    scrive altrove non apre il browser. Dal menu resta com'era."""

    @pytest.fixture(autouse=True)
    def _fuori_dai_test(self, monkeypatch):
        monkeypatch.setattr(aggiornamenti, "in_prova", lambda: False)
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: False)
        SETTINGS.controlla_aggiornamenti = True

    def test_automatica(self, app, browser):
        from PySide6.QtTest import QTest
        c = _controllo(app, ClienteFinto(_risposta()))
        assert c.all_avvio()
        f = c.finestra_versione
        try:
            assert f.isVisible() and f.automatico
            assert f.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            # è la proprietà che il plugin di Windows legge per mostrarla senza attivarla
            assert f.windowHandle().property("_q_showWithoutActivating") is True
            assert f.defaultButton() is f.btn_non_ora and f.escapeButton() is f.btn_non_ora
            QTest.keyClick(f, Qt.Key.Key_Return)
            assert f.scelta == "non_ora" and browser.aperti == []
            assert aiuto_online.leggi(aggiornamenti.CHIAVE_SALTA_VERSIONE) == ""
        finally:
            f.close()

    def test_dal_menu_come_prima(self, app, browser):
        from PySide6.QtTest import QTest
        c = _controllo(app, ClienteFinto(_risposta()))
        assert c.dal_menu()
        f = c.finestra_versione
        try:
            assert not f.automatico
            assert not f.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            assert f.defaultButton() is f.btn_scarica and f.escapeButton() is f.btn_non_ora
            QTest.keyClick(f, Qt.Key.Key_Return)              # richiesta esplicita: si apre
            assert f.scelta == "scarica" and browser.aperti == [PAGINA]
        finally:
            f.close()


class TestP4AttesaBreve:
    """P4: il controllo della versione aspetta poco (ATTESA_MASSIMA secondi, nessun nuovo
    tentativo) anche per il robots.txt di api.github.com: una richiesta in corso non
    trattiene a lungo la chiusura del programma. Gli altri client: robots.txt a 20 s."""

    @pytest.fixture
    def rete(self, monkeypatch):
        """Sessione finta: annota (indirizzo, timeout); con ``muta`` l'API va in timeout."""
        import requests
        from app.networking import robots
        stato = SimpleNamespace(viste=[], muta=False)

        def finta(sessione, method, url, timeout=None, **_k):
            stato.viste.append((url, timeout))
            if url.endswith("/robots.txt"):
                return SimpleNamespace(status_code=404, headers={}, url=url, content=b"")
            if stato.muta and "api.github.com" in url:
                raise requests.exceptions.ReadTimeout("read timed out")
            return SimpleNamespace(status_code=200, url=url, content=_risposta(),
                                   headers={"Content-Type": "application/json"})
        monkeypatch.setattr(requests.Session, "request", finta)
        monkeypatch.setattr(SETTINGS, "rate_limit_per_host", 0.0)
        robots.CACHE.azzera()
        yield stato
        robots.CACHE.azzera()

    def test_robots_e_api_con_attesa_breve(self, rete):
        assert aggiornamenti.ATTESA_MASSIMA == 5
        assert aggiornamenti.chiedi_ultima_versione().versione == "99.1.0"
        assert rete.viste == [("https://api.github.com/robots.txt", 5),
                              (config.API_ULTIMA_VERSIONE, 5)]

    def test_nessun_nuovo_tentativo(self, rete):
        rete.muta = True
        with pytest.raises(HttpError):
            aggiornamenti.chiedi_ultima_versione()
        assert [u for u, _ in rete.viste].count(config.API_ULTIMA_VERSIONE) == 1

    def test_gli_altri_client_robots_a_20_secondi(self, rete):
        from app.networking import robots
        from app.networking.http import HttpClient
        assert config.Settings().http_timeout >= 20          # predefinito: 20 s come prima
        for timeout, atteso in ((None, min(20, SETTINGS.http_timeout)), (60, 20), (45, 20),
                                (20, 20), (5, 5)):
            rete.viste.clear()
            robots.CACHE.azzera()
            HttpClient(timeout=timeout).get("https://www.ishares.com/x")
            assert rete.viste[0] == ("https://www.ishares.com/robots.txt", atteso), timeout


class TestP5BrowserCheNonSiApre:
    """P5: se il browser non si apre il programma lo dice, con l'indirizzo selezionabile
    (lo stesso messaggio, già tradotto, della finestra dell'import manuale)."""

    class _SenzaBrowser:
        aperti: list[str] = []

        @classmethod
        def openUrl(cls, url):  # noqa: N802
            cls.aperti.append(bytes(url.toEncoded()).decode("ascii"))
            return False

    @pytest.fixture
    def senza_browser(self, monkeypatch):
        self._SenzaBrowser.aperti = []
        monkeypatch.setattr(aiuto_online, "QDesktopServices", self._SenzaBrowser)
        monkeypatch.setattr(aiuto_online, "messaggio_browser", None)
        yield self._SenzaBrowser
        try:
            if aiuto_online.messaggio_browser is not None:
                aiuto_online.messaggio_browser.close()
        except RuntimeError:                      # già distrutto con la finestra genitore
            pass

    @staticmethod
    def _controlla(m, indirizzo, genitore=None):
        from PySide6.QtWidgets import QLabel
        assert m is not None and m.isVisible() and not m.isModal()
        assert m.windowTitle() == i18n.tr("Browser non disponibile")
        assert m.text() == i18n.tr("Non è stato possibile aprire il browser. Indirizzo da "
                                   "aprire: {url}", url=indirizzo)
        assert m.textFormat() == Qt.TextFormat.PlainText
        flag = m.findChild(QLabel, "qt_msgbox_label").textInteractionFlags()
        assert flag & Qt.TextInteractionFlag.TextSelectableByMouse
        assert flag & Qt.TextInteractionFlag.TextSelectableByKeyboard
        if genitore is not None:
            assert m.parentWidget() is genitore

    def test_messaggio_con_l_indirizzo(self, app, senza_browser):
        genitore = QWidget()
        genitore.show()
        try:
            indirizzo = config.PAGINA_ULTIMA_VERSIONE
            assert aiuto_online.apri_nel_browser(indirizzo, genitore) is False
            self._controlla(aiuto_online.messaggio_browser, indirizzo, genitore)
        finally:
            genitore.close()

    def test_segnalazione_lunga(self, app, senza_browser):
        """L'indirizzo intero di una segnalazione (lungo) si può copiare dal messaggio."""
        avviso, _ = _due_guasti()
        indirizzo = segnalazione.indirizzo_per_avviso(avviso, date(2026, 12, 12))
        assert len(indirizzo) > 200
        assert aiuto_online.segnala_guasto(avviso, date(2026, 12, 12)) is False
        assert len(senza_browser.aperti) == 1
        self._controlla(aiuto_online.messaggio_browser, indirizzo)
        assert aiuto_online.segnala_problema() is False
        self._controlla(aiuto_online.messaggio_browser, segnalazione.indirizzo_segnalazione())

    def test_dalla_finestra_della_versione_nuova(self, app, senza_browser):
        """Il messaggio si appoggia alla finestra principale (quella della versione si chiude
        con il clic)."""
        genitore = QWidget()
        genitore.show()
        f = aiuto_online.FinestraVersioneNuova(aggiornamenti.UltimaVersione("99.1.0", PAGINA),
                                               genitore)
        try:
            f.show()
            f.btn_scarica.click()
            assert f.scelta == "scarica" and senza_browser.aperti == [PAGINA]
            self._controlla(aiuto_online.messaggio_browser, PAGINA, genitore)
        finally:
            f.close()
            genitore.close()

    def test_browser_che_si_apre_nessun_messaggio(self, app, browser, monkeypatch):
        monkeypatch.setattr(aiuto_online, "messaggio_browser", None)
        assert aiuto_online.apri_nel_browser(PAGINA) is True
        assert aiuto_online.messaggio_browser is None and browser.aperti == [PAGINA]
        assert aiuto_online.apri_nel_browser("") is False
        assert aiuto_online.messaggio_browser is None

    @pytest.mark.parametrize("lingua", LINGUE[1:])
    def test_tradotto(self, app, senza_browser, lingua):
        i18n.imposta_lingua(lingua)
        aiuto_online.apri_nel_browser(PAGINA)
        m = aiuto_online.messaggio_browser
        assert m.windowTitle() != "Browser non disponibile"
        assert PAGINA in m.text() and not m.text().startswith("Non è stato possibile")


class TestP6P7IndirizziEDocumentazione:
    def test_check_robots_usa_l_indirizzo_del_programma(self):
        """P6 (D1): tools/check_robots.py non riscrive a mano l'indirizzo dell'API."""
        import importlib.util
        percorso = RADICE / "tools" / "check_robots.py"
        spec = importlib.util.spec_from_file_location("check_robots_1140", percorso)
        modulo = importlib.util.module_from_spec(spec)
        scrive_pyc = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(modulo)
        finally:
            sys.dont_write_bytecode = scrive_pyc
        assert modulo._github() == [("github", "ultima versione del programma",
                                     config.API_ULTIMA_VERSIONE, True)]
        assert not any("github.com" in s.lower() or "fclbat" in s.lower()
                       for s in _costanti(percorso))

    def test_docstring_della_richiesta(self):
        """P7: prima della richiesta all'API il client legge il robots.txt di
        api.github.com: «una sola richiesta» non era vero."""
        testo = aggiornamenti.chiedi_ultima_versione.__doc__
        assert "una sola richiesta" not in testo
        assert "robots.txt di api.github.com" in testo
