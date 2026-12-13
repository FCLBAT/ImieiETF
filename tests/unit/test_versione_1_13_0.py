"""Versione 1.13.0: il nome ImieiETF e la frase sull'aiuto dell'intelligenza artificiale.

* app/config.py: versione 1.13.0 o successiva (dalla 1.14.0 i controlli confrontano con
  APP_VERSION invece di fissare 1.13.0); il nome visibile (NOME_PROGRAMMA) è «ImieiETF»; il nome
  tecnico APP_NAME resta «ETFPortfolioAnalyzer», e con lui la cartella dei dati (anche
  quella dell'app del Microsoft Store) e lo User-Agent con cui il programma si presenta
  ai siti: chi aggiorna ritrova portafogli, dati e impostazioni;
* build.spec: l'eseguibile si chiama ImieiETF.exe, la versione a cartella
  dist_cartella/ImieiETF/ImieiETF.exe; il nome del prodotto resta letto da NOME_PROGRAMMA;
* riga di comando: l'aiuto scrive «ImieiETF --cli», il nome del file da lanciare;
* finestra Aiuto > Informazioni sul programma: la frase sull'aiuto dell'intelligenza
  artificiale dopo il paragrafo delle licenze e prima del rimando alla guida, in ognuna
  delle cinque lingue (testo costruito senza aprire la finestra) e nell'autodiagnosi
  di main.py (--selftest-gui);
* LICENSE e THIRD_PARTY_NOTICES.txt con il nome nuovo e l'indirizzo del repository.

Nessuna rete; le impostazioni stanno in una cartella temporanea (ETFPA_DATA_DIR).
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import ast
import contextlib
import importlib.util
import inspect
import io
import json
import os
import re
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from app import config, i18n  # noqa: E402
from app.config import APP_NAME, APP_VERSION, NOME_PROGRAMMA, SETTINGS  # noqa: E402
from app.gui import licenze_dialog, main_window  # noqa: E402

RADICE = Path(__file__).resolve().parents[2]
SPEC = RADICE / "build.spec"
AVVISI = RADICE / "THIRD_PARTY_NOTICES.txt"
LINGUE = ("it", "en", "fr", "de", "es")

#: la frase decisa per la finestra Informazioni (la stessa del README e delle guide)
FRASE_IA = ("Questo programma è sviluppato con l'aiuto di un assistente di intelligenza "
            "artificiale (IA). Ogni versione è provata dall'autore e dai test automatici "
            "prima di essere pubblicata.")
#: le sue traduzioni, alla lettera
FRASI_IA = {
    "it": FRASE_IA,
    "en": "This program is developed with the help of an artificial intelligence (AI) "
          "assistant. Every version is tested by the author and by the automated tests "
          "before it is published.",
    "fr": "Ce programme est développé avec l'aide d'un assistant d'intelligence "
          "artificielle (IA). Chaque version est testée par l'auteur et par les tests "
          "automatiques avant d'être publiée.",
    "de": "Dieses Programm wird mithilfe eines Assistenten für künstliche Intelligenz (KI) "
          "entwickelt. Jede Version wird vor der Veröffentlichung vom Autor und durch die "
          "automatischen Tests geprüft.",
    "es": "Este programa se desarrolla con la ayuda de un asistente de inteligencia "
          "artificial (IA). Cada versión es probada por el autor y por las pruebas "
          "automáticas antes de publicarse.",
}
#: nome di prova di una famiglia di pacchetti MSIX (identità d'esempio 12345Nome.ImieiETF)
FAMIGLIA = "12345Nome.ImieiETF_abcdefghjkmnp"


@pytest.fixture(autouse=True)
def _ambiente(tmp_path, monkeypatch):
    """Impostazioni in una cartella nuova e programma in italiano, prima e dopo."""
    monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path / "dati"))
    i18n.imposta_lingua("it")
    yield
    i18n.imposta_lingua("it")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _albero_spec() -> ast.Module:
    return ast.parse(SPEC.read_text(encoding="utf-8"))


def _valore_spec(nome: str):
    """Il valore letterale assegnato a `nome` nella build.spec."""
    for nodo in _albero_spec().body:
        if isinstance(nodo, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == nome for t in nodo.targets):
            return ast.literal_eval(nodo.value)
    raise AssertionError(f"build.spec non definisce {nome}")


def _argomento_name(funzione: str) -> ast.expr:
    """Il valore dato a name= nella chiamata `funzione(...)` della build.spec."""
    for nodo in ast.walk(_albero_spec()):
        if (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name)
                and nodo.func.id == funzione):
            for k in nodo.keywords:
                if k.arg == "name":
                    return k.value
    raise AssertionError(f"build.spec: {funzione}(name=...) non trovato")


# ------------------------------------------------------------------ versione e nomi
class TestVersioneENome:
    def test_versione(self):
        # dalla 1.14.0: la 1.13.0 o una successiva (confronto numerico)
        assert re.fullmatch(r"\d+\.\d+\.\d+", APP_VERSION)
        assert tuple(int(x) for x in APP_VERSION.split(".")) >= (1, 13, 0)

    def test_nome_visibile(self):
        """Una parola sola, uguale in tutte le lingue: è un nome proprio."""
        assert NOME_PROGRAMMA == "ImieiETF"
        assert NOME_PROGRAMMA != APP_NAME
        for lingua in LINGUE:
            i18n.imposta_lingua(lingua)
            titolo, testo = main_window.testo_informazioni()
            assert "ImieiETF" in titolo and testo.startswith(f"<h3>ImieiETF {APP_VERSION}</h3>")
            assert "I miei ETF" not in titolo + testo

    def test_nome_tecnico_invariato(self):
        assert APP_NAME == "ETFPortfolioAnalyzer"

    def test_cartella_dei_dati_invariata(self, tmp_path, monkeypatch):
        """Programma classico e app dello Store: la cartella dei dati ha il nome tecnico di
        sempre, così chi aggiorna ritrova portafogli, dati e impostazioni."""
        monkeypatch.delenv("ETFPA_DATA_DIR")
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: False)
        assert config.user_data_dir() == tmp_path / "ETFPortfolioAnalyzer"
        monkeypatch.setattr(config, "in_pacchetto_msix", lambda: True)
        monkeypatch.setattr(config, "nome_famiglia_pacchetto", lambda: FAMIGLIA)
        assert config.user_data_dir() == (tmp_path / "Packages" / FAMIGLIA / "LocalCache"
                                          / "ETFPortfolioAnalyzer")
        assert not any(tmp_path.iterdir())                # calcolata, non creata

    def test_user_agent_con_il_nome_tecnico(self):
        """Il nome con cui il programma si presenta ai siti non cambia: i siti degli
        emittenti e il robots.txt lo conoscono così."""
        from app.networking import robots
        agente = SETTINGS.user_agent
        assert agente.startswith(f"ETFPortfolioAnalyzer/{APP_VERSION}")
        assert agente == (f"ETFPortfolioAnalyzer/{APP_VERSION} (portfolio look-through tool; "
                          "contact: local user)")
        assert NOME_PROGRAMMA not in agente
        assert robots._token(agente) == robots.NOME_AGENTE


# ------------------------------------------------------------------------ build.spec
class TestBuildSpec:
    def test_nome_dell_eseguibile_e_della_cartella(self):
        assert _valore_spec("NOME_ESEGUIBILE") == "ImieiETF"
        # file unico (dist/ImieiETF.exe) e versione a cartella (<distpath>/ImieiETF/)
        for funzione in ("dict", "COLLECT"):
            valore = _argomento_name(funzione)
            assert isinstance(valore, ast.Name) and valore.id == "NOME_ESEGUIBILE", funzione
        spec = SPEC.read_text(encoding="utf-8")
        assert "_OPZIONI_EXE = dict(\n    name=NOME_ESEGUIBILE," in spec.replace("\r\n", "\n")
        for scritto in ("dist/ImieiETF.exe", "dist_cartella/ImieiETF/ImieiETF.exe",
                        "installer/ImieiETF.iss"):
            assert scritto in spec, scritto

    def test_il_nome_vecchio_solo_nella_storia(self):
        spec = SPEC.read_text(encoding="utf-8")
        assert "ETF Portfolio Analyzer" not in spec
        righe = [r for r in spec.splitlines() if "ETFPortfolioAnalyzer" in r]
        assert len(righe) == 1 and "si chiamava ETFPortfolioAnalyzer.exe" in righe[0], righe
        # il nome del prodotto resta letto da NOME_PROGRAMMA in app/config.py
        assert "re.search(r'^NOME_PROGRAMMA" in spec
        assert 'StringStruct("ProductName", nome)' in spec

    def test_proprieta_del_file(self):
        """I dati di versione di Windows (Proprietà > Dettagli), calcolati come nella build:
        nome del prodotto ImieiETF, file originale ImieiETF.exe, versione del programma
        (APP_VERSION: 1.13.0 o successiva)."""
        versioninfo = pytest.importorskip("PyInstaller.utils.win32.versioninfo")
        corpo = [n for n in _albero_spec().body
                 if (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name)
                                                       and t.id == "NOME_ESEGUIBILE"
                                                       for t in n.targets))
                 or (isinstance(n, ast.FunctionDef) and n.name == "_versione_windows")]
        assert len(corpo) == 2
        spazio = {"ROOT": RADICE}
        exec(compile(ast.Module(body=corpo, type_ignores=[]), "build.spec", "exec"), spazio)
        info = spazio["_versione_windows"]()
        assert isinstance(info, versioninfo.VSVersionInfo)
        voci = {s.name: s.val for tabella in info.kids[0].kids for s in tabella.kids}
        assert voci["ProductName"] == voci["CompanyName"] == NOME_PROGRAMMA == "ImieiETF"
        assert voci["InternalName"] == "ImieiETF"
        assert voci["OriginalFilename"] == "ImieiETF.exe"
        assert voci["FileVersion"] == voci["ProductVersion"] == APP_VERSION
        assert voci["FileDescription"].startswith("ImieiETF - ")
        assert not any("ETFPortfolioAnalyzer" in v or "ETF Portfolio Analyzer" in v
                       for v in voci.values())


# ------------------------------------------------------------------ riga di comando
class TestRigaDiComando:
    def test_aiuto_con_il_nome_del_file(self):
        from app import cli
        uscita = io.StringIO()
        with contextlib.redirect_stdout(uscita), pytest.raises(SystemExit) as fine:
            cli.run(["--help"])
        assert fine.value.code == 0
        prima = uscita.getvalue().splitlines()[0]
        assert "ImieiETF --cli" in prima and "ETFPortfolioAnalyzer" not in prima
        # è proprio il nome del file che la build produce
        assert f"{_valore_spec('NOME_ESEGUIBILE')} --cli" in prima


# -------------------------------------------------- finestra Informazioni sul programma
class TestFinestraInformazioni:
    @pytest.mark.parametrize("lingua", LINGUE)
    def test_frase_sull_intelligenza_artificiale(self, lingua):
        """La frase c'è, tradotta alla lettera, dopo il paragrafo delle licenze e prima del
        rimando alla guida (tasto F1)."""
        i18n.imposta_lingua(lingua)
        frase = FRASI_IA[lingua]
        assert main_window.frase_assistente_ia() == frase
        titolo, testo = main_window.testo_informazioni()
        assert f"<p>{frase}</p>" in testo
        assert (testo.index(licenze_dialog.avviso_licenze()) < testo.index(frase)
                < testo.index(i18n.tr("Guida completa: tasto F1.")))
        assert testo.count(frase) == 1
        # nome visibile, mai quello tecnico
        assert titolo == i18n.tr("Informazioni su {app}", app="ImieiETF")
        assert APP_NAME not in titolo + testo
        assert i18n.lingua() == lingua

    def test_la_finestra_mostra_quel_testo(self, monkeypatch):
        """MainWindow.on_informazioni passa il testo di testo_informazioni() alla finestra
        con il pulsante «Licenze» (qui sostituita: nessuna finestra modale)."""
        chiesti = []
        monkeypatch.setattr(licenze_dialog, "mostra_informazioni",
                            lambda *argomenti: chiesti.append(argomenti))
        genitore = object()
        main_window.MainWindow.on_informazioni(genitore)
        (padre, titolo, testo), = chiesti
        assert padre is genitore
        atteso_titolo, atteso_testo = main_window.testo_informazioni()
        assert titolo == atteso_titolo
        # lo stesso testo, a parte la riga della build (la sua data si legge dai file)
        assert testo.split("</p>", 1)[1] == atteso_testo.split("</p>", 1)[1]
        assert f"<p>{FRASE_IA}</p>" in testo

    def test_finestra_vera_senza_aprirla(self, app):
        i18n.imposta_lingua("de")
        box, pulsante = licenze_dialog.finestra_informazioni(None,
                                                             *main_window.testo_informazioni())
        try:
            assert FRASI_IA["de"] in box.text()
            assert box.windowTitle() == i18n.tr("Informazioni su {app}", app="ImieiETF")
            assert pulsante.text() == i18n.tr("Licenze")
        finally:
            box.deleteLater()

    @pytest.mark.parametrize("lingua", ("en", "fr", "de", "es"))
    def test_cataloghi(self, lingua):
        catalogo = json.loads((RADICE / "resources" / "i18n" / f"{lingua}.json")
                              .read_text(encoding="utf-8"))
        assert catalogo[FRASE_IA] == FRASI_IA[lingua]
        # le chiavi restano in ordine, come le scrive chi aggiorna i cataloghi
        assert list(catalogo) == sorted(catalogo)

    def test_fra_i_testi_da_tradurre(self):
        strumento = RADICE / "tools" / "estrai_testi.py"
        if not strumento.is_file():
            pytest.skip("tools/estrai_testi.py non presente in questo albero")
        spec = importlib.util.spec_from_file_location("estrai_testi_1130", strumento)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        testi, errori = modulo.estrai()
        assert not [e for e in errori if "main_window.py" in e or "main.py" in e]
        assert any(posto.startswith("app/gui/main_window.py:") for posto in testi[FRASE_IA])
        for lingua in ("en", "fr", "de", "es"):
            assert not modulo.problemi_traduzione(FRASE_IA, FRASI_IA[lingua]), lingua


# ---------------------------------------------------------------------- autodiagnosi
class TestAutodiagnosi:
    """main.py --selftest-gui, parte 1.13.0 (_selftest_1130)."""

    def test_selftest_1130(self, app):
        import main
        i18n.imposta_lingua("fr")
        esito = main._selftest_1130()
        assert esito.startswith("1.13.0: nome ImieiETF, nome tecnico ETFPortfolioAnalyzer")
        assert esito.endswith("nella finestra Informazioni in 5 lingue")
        assert i18n.lingua() == "fr"                     # la lingua in uso non cambia

    def test_si_accorge_della_frase_non_tradotta(self, monkeypatch):
        import main
        vero = i18n._carica
        monkeypatch.setattr(i18n, "_carica", lambda codice: {
            k: v for k, v in vero(codice).items() if k != FRASE_IA})
        with pytest.raises(RuntimeError, match="non tradotta"):
            main._selftest_1130()
        assert i18n.lingua() == "it"

    def test_si_accorge_della_frase_mancante(self, monkeypatch):
        import main
        vero = main_window.testo_informazioni

        def senza_frase():
            titolo, testo = vero()
            return titolo, testo.replace(f"<p>{main_window.frase_assistente_ia()}</p>", "")
        monkeypatch.setattr(main_window, "testo_informazioni", senza_frase)
        with pytest.raises(RuntimeError, match="assente o fuori posto"):
            main._selftest_1130()
        assert i18n.lingua() == "it"

    def test_nell_eseguibile_controlla_il_nome_nelle_proprieta(self, monkeypatch):
        import main
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        letti = []

        def proprieta(percorso, voce):
            letti.append(voce)
            return NOME_PROGRAMMA
        monkeypatch.setattr(main, "_testo_file_windows", proprieta)
        assert ", anche nelle proprietà del file" in main._selftest_1130()
        assert letti == ["ProductName"]
        monkeypatch.setattr(main, "_testo_file_windows", lambda percorso, voce: "Altro nome")
        with pytest.raises(RuntimeError, match="proprietà dell'eseguibile"):
            main._selftest_1130()

    @pytest.mark.skipif(sys.platform != "win32", reason="proprietà dei file di Windows")
    def test_legge_le_proprieta_di_un_file(self, tmp_path):
        import main
        prodotto = main._testo_file_windows(sys.executable, "ProductName")
        assert isinstance(prodotto, str) and prodotto.strip() and "\0" not in prodotto
        assert main._testo_file_windows(sys.executable, "VoceCheNonEsiste") is None
        testo = tmp_path / "nessuna_proprieta.txt"
        testo.write_text("x", encoding="utf-8")
        assert main._testo_file_windows(str(testo), "ProductName") is None

    def test_nell_elenco_dell_autodiagnosi(self):
        import main
        codice = inspect.getsource(main._selftest_gui)
        assert "esito_1130 = _selftest_1130()" in codice
        assert codice.index("{esito_1120}") < codice.index("{esito_1130}") \
            < codice.index("{esito_licenze}")
        # lo User-Agent resta controllato con il nome tecnico (parte 1.11.0)
        assert 'agente.startswith("ETFPortfolioAnalyzer/")' in inspect.getsource(
            main._selftest_1110)


# --------------------------------------------------------------- licenza e avvisi
class TestLicenzaEAvvisi:
    def test_copyright(self):
        testo = (RADICE / "LICENSE").read_text(encoding="ascii")
        righe = testo.splitlines()
        assert righe[0] == "MIT License"
        assert righe[2] == "Copyright (c) 2026 the ImieiETF authors"
        assert testo.count("Copyright") == 1
        assert "ETF Portfolio Analyzer" not in testo

    def test_avvisi_con_il_nome_e_il_repository(self):
        avvisi = AVVISI.read_text(encoding="utf-8")
        righe = avvisi.splitlines()
        assert righe[0] == "ImieiETF - third-party notices / avvisi sui componenti di terzi"
        assert ("ImieiETF is free and open-source software under the MIT License "
                "(file LICENSE), without any warranty.") in righe
        assert "In italiano: ImieiETF è software libero a codice aperto con licenza MIT" in avvisi
        # il segnaposto che il flusso di rilascio sostituisce, o l'indirizzo vero: il
        # repository si chiama ImieiETF
        sorgente = [r for r in righe if r.startswith("Source code: ")]
        assert len(sorgente) == 1
        assert re.fullmatch(r"Source code: https://github\.com/(<utente>|[A-Za-z0-9]"
                            r"[A-Za-z0-9-]*)/ImieiETF", sorgente[0]), sorgente[0]
        if "<utente>" in avvisi:
            assert "Source code: https://github.com/<utente>/ImieiETF" in righe
        for vecchio in ("ETF Portfolio Analyzer", "ETFPortfolioAnalyzer",
                        "etf-" + "portfolio-analyzer"):
            assert vecchio not in avvisi, vecchio
