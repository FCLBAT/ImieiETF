"""Versione 1.13.0: il nome ImieiETF nei documenti pubblici e nel repository.

Dalla 1.13.0 il programma si chiama ImieiETF (fino alla 1.12.0 si chiamava ETF Portfolio
Analyzer); ETFPortfolioAnalyzer resta il suo nome tecnico: cartella dei dati,
impostazioni, User-Agent. Qui si controlla:

* il README: titolo e testo con ImieiETF, la riga sul nome tecnico in inglese e in
  italiano, il copyright con il nome nuovo, i file da scaricare con i nomi nuovi;
* il CHANGELOG: la voce 1.13.0 (in cima fino alla 1.14.0, poi sotto le voci delle
  versioni più recenti), «fino alla 1.12.0» nell'introduzione, la 1.12.0 senza «prima
  versione pubblica»;
* gli altri documenti pubblici (informativa sulla privacy, politica di firma, come
  contribuire, sicurezza, come funziona il programma): nome visibile, nomi dei file e
  nome tecnico spiegato dove compare lo User-Agent o la cartella dei dati;
* i file pubblicati: nessuna traccia del nome di prima del repository, nessun nome di
  file con il nome di prima del programma;
* PREPARA_REPOSITORY.bat (tools/prepara_repository.py): la cartella proposta è
  Documenti\\GitHub\\ImieiETF; la cartella della memoria e quella dei portafogli
  restano quelle del nome tecnico.

Nessuna rete; nessun file scritto nel progetto.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)

import importlib.util
import os
import re
import sys
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parents[2]

NOME = "ImieiETF"
#: il nome di prima del repository, composto a pezzi: anche questo file è pubblicato, e il
#: controllo qui sotto lo legge come tutti gli altri
NOME_VECCHIO_DEL_REPOSITORY = "etf-" + "portfolio-analyzer"
#: il nome tecnico (APP_NAME), che non cambia
NOME_TECNICO = "ETFPortfolioAnalyzer"

RIGA_NOME_TECNICO_EN = ("Until version 1.12.0 the program was called ETF Portfolio Analyzer; "
                        "ETFPortfolioAnalyzer is still its technical name (data folder, "
                        "settings, User-Agent).")
RIGA_NOME_TECNICO_IT = ("Fino alla versione 1.12.0 il programma si chiamava ETF Portfolio "
                        "Analyzer; ETFPortfolioAnalyzer resta il suo nome tecnico (cartella "
                        "dei dati, impostazioni, User-Agent).")
COPYRIGHT_EN = "Copyright (c) 2026 the ImieiETF authors"
COPYRIGHT_IT = "Copyright (c) 2026 gli autori di ImieiETF"
FRASE_IA_EN = ("This program is developed with the help of an artificial intelligence (AI) "
               "assistant. Every version is tested by the author and by the automated tests "
               "before it is published.")
FRASE_IA_IT = ("Questo programma è sviluppato con l'aiuto di un assistente di intelligenza "
               "artificiale (IA). Ogni versione è provata dall'autore e dai test automatici "
               "prima di essere pubblicata.")

DOCUMENTI_PUBBLICI = ["README.md", "CHANGELOG.md", "PRIVACY.md", "CODE_SIGNING_POLICY.md",
                      "SECURITY.md", "CONTRIBUTING.md", "docs/COME_FUNZIONA.md"]


def _carica(nome: str, relativo: str):
    """Carica uno strumento di ``tools`` (non è un pacchetto) come modulo."""
    modulo = sys.modules.get(nome)
    if modulo is None:
        spec = importlib.util.spec_from_file_location(nome, RADICE / relativo)
        modulo = importlib.util.module_from_spec(spec)
        sys.modules[nome] = modulo                       # serve alle dataclass del modulo
        prima = sys.dont_write_bytecode
        sys.dont_write_bytecode = True                   # nessun file .pyc nel progetto
        try:
            spec.loader.exec_module(modulo)
        except BaseException:
            sys.modules.pop(nome, None)
            raise
        finally:
            sys.dont_write_bytecode = prima
    return modulo


pr = _carica("_prepara_repository_1_13_0", "tools/prepara_repository.py")


def _leggi(relativo: str) -> str:
    return (RADICE / relativo).read_text(encoding="utf-8")


def _piano(testo: str) -> str:
    """Il testo senza badare agli a capo."""
    return " ".join(testo.split())


# ---------------------------------------------------------------------------
# Il nome nel programma: il punto da cui lo prendono gli strumenti
# ---------------------------------------------------------------------------

def test_il_nome_visibile_e_quello_tecnico_in_app_config():
    configurazione = _leggi("app/config.py")
    assert re.search(r'^NOME_PROGRAMMA = "ImieiETF"$', configurazione, re.M)
    assert re.search(r'^APP_NAME = "ETFPortfolioAnalyzer"$', configurazione, re.M)
    # dalla 1.13.0 in poi (la versione cresce: il nome resta)
    versione = re.search(r'^APP_VERSION = "(\d+)\.(\d+)\.(\d+)"$', configurazione, re.M)
    assert versione and tuple(map(int, versione.groups())) >= (1, 13, 0)
    # lo strumento di PREPARA_REPOSITORY.bat legge lo stesso nome, senza importare il
    # programma (lo usa nel riepilogo, per il «Summary» di GitHub Desktop)
    assert pr._nome_programma() == NOME


def test_il_nome_di_ripiego_dello_strumento(monkeypatch, tmp_path):
    """Senza app/config.py leggibile lo strumento usa comunque il nome nuovo."""
    monkeypatch.setattr(pr, "RADICE", tmp_path)
    assert pr._nome_programma() == NOME


# ---------------------------------------------------------------------------
# README
# ---------------------------------------------------------------------------

def test_readme_con_il_nome_nuovo():
    testo = _leggi("README.md")
    assert testo.startswith("# ImieiETF\n")
    italiano = testo.index("## Italiano")
    sviluppo = testo.index("## Per chi sviluppa")
    inglese_piano = _piano(testo[:italiano])
    italiano_piano = _piano(testo[italiano:sviluppo])
    for atteso in ("ImieiETF is a free, open-source program", RIGA_NOME_TECNICO_EN,
                   COPYRIGHT_EN, "ImieiETF is free and open-source software under the MIT "
                   "License, without any warranty.", "ImieiETF is an independent project",
                   "`ImieiETF_Setup_<version>.exe`", "`ImieiETF.exe`", FRASE_IA_EN):
        assert atteso in inglese_piano, atteso
    for atteso in ("ImieiETF è un programma gratuito", RIGA_NOME_TECNICO_IT, COPYRIGHT_IT,
                   "ImieiETF è software libero a codice aperto con licenza MIT, senza alcuna "
                   "garanzia.", "ImieiETF è un progetto indipendente",
                   "`ImieiETF_Setup_<versione>.exe`", "`ImieiETF.exe`", FRASE_IA_IT):
        assert atteso in italiano_piano, atteso
    # il nome di prima compare solo nelle due righe che lo raccontano
    assert _piano(testo).count("ETF Portfolio Analyzer") == 2
    # i file da scaricare e i comandi per chi sviluppa hanno il nome nuovo
    for vecchio in (NOME_TECNICO + ".exe", NOME_TECNICO + "_Setup", "the ETF Portfolio "
                    "Analyzer authors", "autori di ETF Portfolio Analyzer"):
        assert vecchio not in testo, vecchio
    sviluppo_piano = _piano(testo[sviluppo:])
    for atteso in (r"dist\ImieiETF.exe", r"dist\ImieiETF_Setup_<ver>.exe",
                   "`ImieiETF.exe --selftest-gui`", r"`%LOCALAPPDATA%\ETFPortfolioAnalyzer`"):
        assert atteso in sviluppo_piano, atteso
    # lo User-Agent resta il nome tecnico, e il README lo dice
    assert "technical name (`ETFPortfolioAnalyzer/<version>`)" in inglese_piano
    assert "nome tecnico (`ETFPortfolioAnalyzer/<versione>`)" in italiano_piano


# ---------------------------------------------------------------------------
# CHANGELOG
# ---------------------------------------------------------------------------

def _sezione(testo: str, versione: str) -> str:
    inizio = testo.index(f"\n## {versione} ")
    fine = testo.find("\n## ", inizio + 1)
    return testo[inizio:fine if fine > 0 else len(testo)]


def test_changelog_voce_1_13_0():
    testo = _leggi("CHANGELOG.md")
    titoli = re.findall(r"^## .*$", testo, re.M)
    voce_1_13_0 = "## 1.13.0 (08/12/2026): nuovo nome ImieiETF, prima versione pubblica"
    assert voce_1_13_0 in titoli
    posto = titoli.index(voce_1_13_0)
    assert titoli[posto + 1] == ("## 1.12.0 (07/12/2026): scelta della lingua all'avvio, "
                                 "licenza MIT")
    # in cima fino alla 1.14.0; sopra, dopo, solo le voci delle versioni più recenti, dalla
    # più recente
    sopra = []
    for titolo in titoli[:posto]:
        numeri = re.match(r"## (\d+)\.(\d+)\.(\d+) \(", titolo)
        assert numeri, titolo
        sopra.append(tuple(map(int, numeri.groups())))
    assert all(versione > (1, 13, 0) for versione in sopra), sopra
    assert sopra == sorted(sopra, reverse=True), sopra
    introduzione = _piano(testo[:testo.index("\n## ")])
    assert "Le versioni fino alla 1.12.0 non sono state pubblicate su GitHub" in introduzione
    assert "fino alla 1.11.0" not in introduzione
    # «prima versione pubblica» lo dice solo la 1.13.0
    voce = _sezione(testo, "1.13.0")
    resto = testo.replace(voce, "")
    assert not re.search(r"(?i)prima versione pubblica", resto)

    piano = _piano(voce)
    for atteso in (
            # il nome nuovo, quello di prima, i file nuovi
            "Il programma si chiama ImieiETF", "ETF Portfolio Analyzer",
            "`ImieiETF_Setup_<versione>.exe`", "`ImieiETF.exe`",
            "`ImieiETF_<versione>_x64.msix`", "Il repository su GitHub si chiama ImieiETF",
            # il nome tecnico che resta
            r"`%LOCALAPPDATA%\ETFPortfolioAnalyzer`", "User-Agent",
            # chi aggiorna: vecchio programma e vecchie icone tolti, dati che restano
            "`ETFPortfolioAnalyzer.exe`", "«ETF Portfolio Analyzer»", "desktop",
            "versione portatile", "si usano subito",
            # la frase sull'IA nella finestra Informazioni
            "Aiuto > Informazioni sul programma", FRASE_IA_IT):
        assert atteso in piano, atteso
    # nessun numero fisso di test; niente rimandi a codice interno o a cartelle di lavoro
    assert not re.search(r"\d+ (test|prove|passi)\b", piano)
    for vietato in ("app/", "tools/", "tests/unit", ".py`", "dist/", "dist\\", "CONSEGNA"):
        assert vietato not in voce, vietato


# ---------------------------------------------------------------------------
# Gli altri documenti pubblici
# ---------------------------------------------------------------------------

def test_gli_altri_documenti_pubblici_con_il_nome_nuovo():
    privacy = _leggi("PRIVACY.md")
    assert privacy.startswith("# Privacy policy — ImieiETF\n")
    privacy_piano = _piano(privacy)
    for atteso in ("ImieiETF is a free, non-commercial desktop program",
                   "ImieiETF è un programma gratuito e senza scopo di lucro",
                   "ETFPortfolioAnalyzer is the technical name of ImieiETF",
                   "ETFPortfolioAnalyzer è il nome tecnico di ImieiETF",
                   "the program's technical name as User-Agent (`ETFPortfolioAnalyzer/<version>`)",
                   "il nome tecnico del programma come User-Agent "
                   "(`ETFPortfolioAnalyzer/<versione>`)"):
        assert atteso in privacy_piano, atteso

    firma = _piano(_leggi("CODE_SIGNING_POLICY.md"))
    for atteso in ("release of ImieiETF published", "versione di ImieiETF pubblicata",
                   "`ImieiETF_Setup_<version>.exe` — the installer",
                   "`ImieiETF_Setup_<versione>.exe` — l'installatore",
                   "`ImieiETF.exe` — the portable program", "`ImieiETF.exe` — il programma"):
        assert atteso in firma, atteso

    contribuire = _piano(_leggi("CONTRIBUTING.md"))
    for atteso in ("Thank you for your interest in ImieiETF",
                   "Grazie dell'interesse per ImieiETF",
                   "ETFPortfolioAnalyzer is the technical name of ImieiETF",
                   "ETFPortfolioAnalyzer è il nome tecnico di ImieiETF"):
        assert atteso in contribuire, atteso
    sicurezza = _piano(_leggi("SECURITY.md"))
    assert "Download ImieiETF only from" in sicurezza
    assert "Scarica ImieiETF solo dalla pagina Releases" in sicurezza

    come_funziona = _piano(_leggi("docs/COME_FUNZIONA.md"))
    for atteso in ("Il programma si chiama ImieiETF dalla 1.13.0",
                   "### 2.20 Il nome ImieiETF (dalla 1.13.0)", "`ImieiETF.exe`",
                   "è il nome tecnico del programma, rimasto uguale"):
        assert atteso in come_funziona, atteso


@pytest.mark.parametrize("documento", DOCUMENTI_PUBBLICI)
def test_il_nome_si_scrive_sempre_allo_stesso_modo(documento):
    """Decisione N1: «ImieiETF», una parola sola; mai «I miei ETF» o altre grafie."""
    testo = _leggi(documento)
    for trovato in re.finditer(r"(?i)(?<![A-Za-z])i\s?miei\s?etf(?![A-Za-z])", testo):
        assert trovato.group(0) == NOME, (documento, trovato.group(0))
    # nessun file da scaricare con il nome di prima, nessun copyright con il nome di prima
    for vecchio in ("ETFPortfolioAnalyzer_Setup", "ETFPortfolioAnalyzer_1",
                    "the ETF Portfolio Analyzer authors", "autori di ETF Portfolio Analyzer"):
        assert vecchio not in testo, (documento, vecchio)


# ---------------------------------------------------------------------------
# I file pubblicati
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def pubblici() -> list[str]:
    return pr.elenca_file(RADICE, pr.RegoleGitignore.da_file(RADICE / ".gitignore"))


def test_nessun_file_pubblicato_con_il_nome_di_prima_del_repository(pubblici):
    """Dalla 1.13.0 il repository si chiama ImieiETF. Il nome di prima non compare in
    nessun file pubblicato, test compresi: un test che controlla che non ci sia lo compone
    a pezzi, come NOME_VECCHIO_DEL_REPOSITORY qui sopra."""
    trovati = []
    for nome in pubblici:
        if nome.lower().endswith((".png", ".ico", ".jpg", ".jpeg", ".gif")):
            continue
        testo = (RADICE / nome).read_bytes().decode("utf-8", errors="replace")
        if NOME_VECCHIO_DEL_REPOSITORY in testo.lower():
            trovati.append(nome)
    assert trovati == [], (
        f"il nome di prima del repository è ancora scritto in {trovati} (nei test va "
        "composto a pezzi)")


def test_nessun_file_pubblicato_si_chiama_con_il_nome_di_prima(pubblici):
    """I file del progetto hanno il nome nuovo (installer/ImieiETF.iss); il nome tecnico
    resta solo dentro i file, dove serve (cartella dei dati, registro, User-Agent)."""
    assert "installer/ImieiETF.iss" in pubblici
    for nome in pubblici:
        assert NOME_TECNICO.lower() not in nome.lower(), nome
        assert NOME_VECCHIO_DEL_REPOSITORY not in nome.lower(), nome


# ---------------------------------------------------------------------------
# PREPARA_REPOSITORY.bat
# ---------------------------------------------------------------------------

def test_prepara_repository_propone_github_imieietf(monkeypatch, tmp_path, capsys):
    assert pr.NOME_CONSIGLIATO == NOME
    documenti = tmp_path / "Documenti"
    monkeypatch.setattr(pr, "cartella_documenti", lambda: documenti)
    origine = tmp_path / "progetto"
    origine.mkdir()
    domande = []

    def rispondi(domanda):
        domande.append(domanda)
        return ""                                         # Invio: la proposta

    scelta = pr._chiedi_cartella(origine, rispondi)
    assert scelta == documenti / "GitHub" / "ImieiETF"
    assert len(domande) == 1
    assert f"Proposta: {documenti / 'GitHub' / 'ImieiETF'}" in capsys.readouterr().out
    assert not scelta.exists()                           # la proposta non crea nulla

    # anche i rifiuti propongono la cartella con il nome nuovo
    for sbagliata in (origine / "sotto", tmp_path):
        with pytest.raises(pr.Rifiuto) as rifiuto:
            pr.controlla_destinazione(origine, sbagliata)
        assert "Documenti\\GitHub\\ImieiETF." in str(rifiuto.value)
        assert NOME_VECCHIO_DEL_REPOSITORY not in str(rifiuto.value)


def test_prepara_repository_la_memoria_e_i_portafogli_restano_al_nome_tecnico(monkeypatch,
                                                                             tmp_path):
    """Decisione N5: la cartella della memoria e la cartella dei dati in cui si cercano i
    portafogli portano il nome tecnico, che non cambia."""
    locale = tmp_path / "locale"
    monkeypatch.delenv("ETFPA_MEMORIA_REPOSITORY", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(locale))
    assert pr.cartella_della_memoria() == locale / (NOME_TECNICO + "-repository")
    portafogli = locale / NOME_TECNICO / "portfolios"
    portafogli.mkdir(parents=True)
    trovate = [os.path.normcase(str(c)) for c in pr.cartelle_dei_portafogli(locale)]
    assert os.path.normcase(str(portafogli)) in trovate
    # nessuna cartella dei dati con il nome nuovo: i dati di chi aggiorna sono quelli
    assert not any(NOME.lower() in c.lower() for c in trovate)


def test_prepara_repository_bat_nomina_il_repository_nuovo():
    testo = (RADICE / "PREPARA_REPOSITORY.bat").read_bytes().decode("ascii")
    piano = _piano(testo.replace("REM ", ""))
    assert r"%LOCALAPPDATA%\ETFPortfolioAnalyzer-repository" in piano
    assert r"Documenti\GitHub\ImieiETF" in piano
    assert "nome tecnico di ImieiETF" in piano
    assert NOME_VECCHIO_DEL_REPOSITORY not in testo.lower()
