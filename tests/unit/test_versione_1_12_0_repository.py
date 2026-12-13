"""Versione 1.12.0: il repository pubblico.

La cartella di lavoro non si pubblica così com'è: ``tools/prepara_repository.py``
(PREPARA_REPOSITORY.bat) ne copia in una cartella separata soltanto i file che
``.gitignore`` non esclude. Qui si controlla:

* ``.gitignore`` letto come lo legge git: gli esempi della documentazione di git
  (gitignore(5)) e le regole vere del progetto, comprese le cartelle di lavoro del
  flusso di rilascio;
* lo specchio: prima copia, aggiornamento, file tolti, ``.git`` e file ignorati mai
  toccati, modifiche fatte a mano messe da parte e mai cancellate, destinazioni
  rifiutate, simulazione che non scrive nulla; file già pubblicati e poi esclusi da
  ``.gitignore`` tolti e segnalati; copia scaricata da GitHub (Clone) aggiornata anche
  senza promemoria; copia interrotta a metà che lo dice e riprende;
* il controllo prima di pubblicare: nomi utente (anche uniti con il trattino basso),
  nomi di computer, percorsi di un profilo, indirizzi IP locali e indirizzi di posta
  (anche in LICENSE) fermano tutto, mostrando solo il testo trovato;
* il controllo dei portafogli salvati sul PC (in una LOCALAPPDATA e in una cartella dei
  dati finte, con ISIN di un paese che non esiste): un gruppo di ISIN o alcuni importi
  vicino agli ISIN fermano tutto, senza mostrare i valori; nessun falso allarme su un
  catalogo grande, sul portafoglio dimostrativo e sui portafogli piccoli;
* il nome utente di GitHub: nella copia, mai nel progetto, al posto del segnaposto;
  specchio confrontato con il contenuto dopo la sostituzione; niente pubblicazione
  senza nome utente; avviso e conferma se è uguale a un nome del PC; forma del nome;
* le domande di PREPARA_REPOSITORY.bat (``--chiedi``) e il file .bat stesso;
* i documenti pubblici (README, CHANGELOG, CONTRIBUTING, SECURITY, modelli delle
  segnalazioni, note di rilascio) e gli strumenti tolti o corretti.

Nessuna rete. Le cartelle di prova sono temporanee; i dati finti che somigliano a
dati personali sono composti a pezzi, così questo file non contiene nulla che il
controllo stesso rifiuterebbe.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)

import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

RADICE = Path(__file__).resolve().parents[2]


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


pr = _carica("_prepara_repository_in_prova", "tools/prepara_repository.py")
AMBIENTE_DEL_PC_VERO = pr.ambiente_del_pc                # le prove lo sostituiscono (vedi sotto)
CARTELLA_DOCUMENTI_VERA = pr.cartella_documenti          # idem
# il segnaposto del nome utente di GitHub, composto a pezzi: la copia da pubblicare lo
# sostituisce in ogni file di testo, e questo file deve restare uguale
SEGNAPOSTO = "TUO" + "_UTENTE"

REGOLE = pr.RegoleGitignore.da_file(RADICE / ".gitignore")
AMBIENTE_VUOTO = {"utenti": [], "computer": [], "profili": []}

# dati finti, composti a pezzi (vedi la nota in cima al file)
BARRA = chr(92)
CHIOCCIOLA = chr(64)
UTENTE_FINTO = "zorblatt"
COMPUTER_FINTO = "PCZORB" + "01"
PROFILO_FINTO = "C:" + BARRA + "Users" + BARRA + UTENTE_FINTO
AMBIENTE_FINTO = {"utenti": [UTENTE_FINTO], "computer": [COMPUTER_FINTO],
                  "profili": [PROFILO_FINTO]}
POSTA_FINTA = "qualcuno" + CHIOCCIOLA + "posta-di-prova.it"


@pytest.fixture(autouse=True)
def _niente_dal_pc_vero(tmp_path, monkeypatch):
    """Le prove non leggono e non scrivono nulla del PC: cartella e nome utente ricordati
    stanno in una cartella temporanea, la cartella proposta non è la cartella Documenti
    vera, il controllo non dipende dal nome di chi esegue i test e i portafogli salvati
    si cercano in una LOCALAPPDATA finta e in una cartella dei dati finta (ETFPA_DATA_DIR:
    quella di prova della batteria può contenere portafogli scritti da altri test),
    anche per PREPARA_REPOSITORY.bat eseguito davvero, che riceve questo ambiente."""
    monkeypatch.setenv("ETFPA_MEMORIA_REPOSITORY", str(tmp_path / "memoria"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata finta"))
    monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path / "dati finti"))
    monkeypatch.setattr(pr, "ambiente_del_pc", lambda: dict(AMBIENTE_VUOTO))
    monkeypatch.setattr(pr, "cartella_documenti", lambda: tmp_path / "Documenti di prova")


# ---------------------------------------------------------------------------
# .gitignore letto come lo legge git
# ---------------------------------------------------------------------------

ESEMPI_DI_GIT = [
    # (regole, percorso, è una cartella, escluso)
    ("hello.*", "hello.txt", False, True),
    ("hello.*", "sotto/hello.c", False, True),
    ("hello.*", "hello", False, False),
    ("/hello.*", "hello.c", False, True),
    ("/hello.*", "a/hello.java", False, False),
    ("foo/", "foo", True, True),
    ("foo/", "foo", False, False),
    ("foo/", "a/foo", True, True),
    ("foo/", "foo/x.txt", False, True),
    ("foo/", "a/foo/b/x.txt", False, True),
    ("doc/frotz/", "doc/frotz", True, True),
    ("doc/frotz/", "a/doc/frotz", True, False),
    ("frotz/", "frotz", True, True),
    ("frotz/", "a/frotz", True, True),
    ("foo/*", "foo/test.json", False, True),
    ("foo/*", "foo/bar", True, True),
    ("foo/*", "foo/bar/hello.c", False, True),           # perché foo/bar è esclusa
    ("**/foo", "foo", False, True),
    ("**/foo", "a/b/foo", False, True),
    ("**/foo/bar", "x/foo/bar", False, True),
    ("**/foo/bar", "x/foo/y/bar", False, False),
    ("abc/**", "abc/x", False, True),
    ("abc/**", "abc/x/y/z", False, True),
    ("abc/**", "abc", True, False),
    ("a/**/b", "a/b", False, True),
    ("a/**/b", "a/x/b", False, True),
    ("a/**/b", "a/x/y/b", False, True),
    ("a/**/b", "a/xb", False, False),
    ("*.[oa]", "lib.a", False, True),
    ("*.[oa]", "x/main.o", False, True),
    ("*.[oa]", "main.c", False, False),
    ("*.a\n!lib.a", "lib.a", False, False),
    ("*.a\n!lib.a", "x.a", False, True),
    # «exclude everything except directory foo/bar»
    ("/*\n!/foo\n/foo/*\n!/foo/bar", "x.txt", False, True),
    ("/*\n!/foo\n/foo/*\n!/foo/bar", "foo", True, False),
    ("/*\n!/foo\n/foo/*\n!/foo/bar", "foo/bar", True, False),
    ("/*\n!/foo\n/foo/*\n!/foo/bar", "foo/bar/dentro.txt", False, False),
    ("/*\n!/foo\n/foo/*\n!/foo/bar", "foo/altro.txt", False, True),
    # un file non si riammette se la sua cartella è esclusa
    ("build/\n!build/tieni.txt", "build/tieni.txt", False, True),
    ("\\#nota", "#nota", False, True),
    ("# commento\nx", "# commento", False, False),
    ("\\!importante", "!importante", False, True),
    ("vuoto   ", "vuoto", False, True),
    ("spazio\\ ", "spazio ", False, True),
    ("a?c", "abc", False, True),
    ("a?c", "a/c", False, False),
    ("a*c", "abbbc", False, True),
    ("a*c", "a/c", False, False),
    ("a**c", "axxc", False, True),
    ("a**c", "a/c", False, False),
    ("x/y", "x/y", False, True),
    ("x/y", "a/x/y", False, False),
    ("*.txt", "a/b/c.txt", False, True),
    ("[abc", "[abc", False, False),                      # modello non valido: nessun file
    ("file[[:digit:]].txt", "file7.txt", False, True),
    ("file[[:digit:]].txt", "filex.txt", False, False),
    ("[!a]x", "bx", False, True),
    ("[!a]x", "ax", False, False),
    ("[^a]x", "bx", False, True),
    ("a[/]b", "a/b", False, False),                      # una classe non vale mai la barra
    ("dir/", "DIR", True, False),
]


@pytest.mark.parametrize("regole, percorso, cartella, escluso", ESEMPI_DI_GIT)
def test_esempi_della_documentazione_di_git(regole, percorso, cartella, escluso):
    lette = pr.RegoleGitignore(regole, ignora_maiuscole=False)
    assert lette.esclude(percorso, cartella) is escluso


def test_la_regola_che_decide_e_l_ultima_che_corrisponde():
    lette = pr.RegoleGitignore("*.a\n!lib.a\nfoo/*\n", ignora_maiuscole=False)
    assert lette.regola_che_decide("lib.a").testo == "!lib.a"
    assert lette.regola_che_decide("x.a").numero == 1
    # foo/* non corrisponde a foo/bar/hello.c: quel file è escluso per la cartella
    assert lette.regola_che_decide("foo/bar/hello.c") is None
    assert lette.esclude("foo/bar/hello.c")
    assert lette.regola_che_decide("niente.txt") is None


def test_fine_riga_di_windows_bom_e_barre_rovesciate():
    lette = pr.RegoleGitignore("\ufeffdist/\r\n*.log\r\n", ignora_maiuscole=False)
    assert lette.esclude("dist", True)
    assert lette.esclude("dist" + BARRA + "programma.exe")
    assert lette.esclude("a/registro.log")
    assert not lette.esclude("LEGGIMI.md")
    assert lette.righe_sospette == []


def test_una_riga_che_comincia_con_uno_spazio_viene_segnalata():
    # è l'errore di chi toglie il "#" lasciando lo spazio: git non applica la regola
    lette = pr.RegoleGitignore(" dist/\n\tbuild/\n# commento\nvera/\n", ignora_maiuscole=False)
    assert lette.righe_sospette == [(1, " dist/"), (2, "\tbuild/")]
    assert not lette.esclude("dist", True)
    assert lette.esclude("vera", True)


def test_maiuscole_e_minuscole_come_git_su_windows():
    assert pr.RegoleGitignore("Dist/\n", ignora_maiuscole=True).esclude("DIST/x.exe")
    assert not pr.RegoleGitignore("Dist/\n", ignora_maiuscole=False).esclude("DIST/x.exe")
    assert pr.RegoleGitignore("x").ignora_maiuscole is (os.name == "nt")


# ---------------------------------------------------------------------------
# Le regole vere del progetto
# ---------------------------------------------------------------------------

def test_gitignore_del_progetto_e_scritto_bene():
    dati = (RADICE / ".gitignore").read_bytes()
    assert b"\r" not in dati and not dati.startswith(b"\xef\xbb\xbf")
    assert REGOLE.righe_sospette == []
    assert len(REGOLE.regole) >= 20
    # nessuna regola lasciata come commento, da «attivare a mano»: ciò che resta sul PC
    # è escluso da subito
    for riga in dati.decode("utf-8").splitlines():
        assert not re.match(r"#\s*!?/?[\w.*\-]+(/[\w.*\-]*)+\s*$", riga), riga


@pytest.mark.parametrize("percorso, cartella", [
    ("tests/fixtures", True),
    ("tests/fixtures/ishares_holdings.json", False),
    ("tests/fixtures/obb_ishares/pagina.html", False),
    ("docs/CONSEGNA_1_11_0.md", False),
    ("docs/LEGGIMI_1_11_0.txt", False),
    ("docs/AUDIT_2026-10-25.md", False),
    ("docs/INVENTARIO_ETF.csv", False),
    ("docs/sottocartella", True),
    ("docs/sottocartella/documento.pdf", False),
    ("dist", True),
    ("dist/ImieiETF.exe", False),
    ("build", True),
    ("distribuzione/FIRMA_E_STORE.md", False),
    ("distribuzione/condizioni_d_uso_emittenti.md", False),
    ("distribuzione/guida", True),
    ("distribuzione/guida/1_github.md", False),
    ("distribuzione/store/scheda_it.md", False),
    (".prepara_repository.json", False),
    ("app/__pycache__/config.cpython-312.pyc", False),
    ("tests/unit/__pycache__", True),
    (".venv", True),
    (".pytest_cache", True),
    ("cartella", True),
    ("msix", True),
    ("msix/ImieiETF_1.13.0_x64.msix", False),
    ("note_release.md", False),
    ("_log_ripartizioni.txt", False),
    ("registro.log", False),
    ("archivio.sqlite3", False),
])
def test_resta_sul_pc(percorso, cartella):
    assert REGOLE.esclude(percorso, cartella), percorso


@pytest.mark.parametrize("percorso", [
    "README.md", "LICENSE", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "PRIVACY.md",
    "CODE_SIGNING_POLICY.md", "THIRD_PARTY_NOTICES.txt", "licenze/LGPL-3.0.txt",
    ".gitignore", ".gitattributes", ".github/workflows/rilascio.yml",
    ".github/ISSUE_TEMPLATE/problema.md", "PREPARA_REPOSITORY.bat", "build.bat", "build.spec",
    "main.py", "app/config.py", "requirements.txt", "requirements-versioni.txt",
    "installer/ImieiETF.iss", "resources/guida/guida_en.html",
    "resources/i18n/en.json", "tests/conftest.py", "tests/unit/test_kit_distribuzione.py",
    "tools/prepara_repository.py",
    "docs/COME_FUNZIONA.md", "docs/LIMITAZIONI.md", "docs/ROBOTS_REPORT.md",
    "docs/RISULTATI_TEST.md",
    "distribuzione/NOTE_RILASCIO.md", "distribuzione/msix/AppxManifest.xml",
    "distribuzione/msix/crea_msix.ps1",
    "distribuzione/signpath/artifact-configuration-programmi.xml",
])
def test_va_nel_repository_pubblico(percorso):
    assert not REGOLE.esclude(percorso), percorso
    assert not REGOLE.esclude(percorso.rsplit("/", 1)[0], True), percorso


def test_le_cartelle_di_lavoro_del_flusso_di_rilascio_restano_fuori():
    """Ciò che il flusso crea sulle macchine di GitHub non deve mai entrare nel repository."""
    testo = (RADICE / ".github" / "workflows" / "rilascio.yml").read_text(encoding="utf-8")
    cartelle = set(re.findall(r"--(?:workpath|distpath) (\w+)", testo))
    cartelle |= set(re.findall(r"output-artifact-directory: '(\w+)'", testo))
    cartelle |= set(re.findall(r"Uscita\s*=\s*'(\w+)'", testo))
    for elenco in re.findall(r"New-Item -ItemType Directory -Force ([\w/, ]+?) \|", testo):
        cartelle |= {parte.strip().split("/")[0] for parte in elenco.split(",")}
    assert len(cartelle) >= 5, cartelle
    for nome in sorted(cartelle | {"dist"}):
        assert REGOLE.esclude(nome, True), nome
    for nome in re.findall(r"Set-Content (\w+\.md)", testo):
        assert REGOLE.esclude(nome), nome
    # ... ma il kit del pacchetto MSIX, che ha lo stesso nome, è nel repository
    assert not REGOLE.esclude("distribuzione/msix", True)


@pytest.fixture(scope="module")
def pubblici() -> list[str]:
    return pr.elenca_file(RADICE, REGOLE)


def test_elenco_dei_file_pubblici_del_progetto(pubblici):
    for atteso in ("README.md", "LICENSE", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md",
                   "PRIVACY.md", "CODE_SIGNING_POLICY.md", "THIRD_PARTY_NOTICES.txt",
                   ".gitignore", ".gitattributes", "PREPARA_REPOSITORY.bat", "main.py",
                   "app/config.py", "build.spec", "requirements.txt", "tests/conftest.py",
                   "tools/prepara_repository.py", ".github/workflows/rilascio.yml",
                   ".github/ISSUE_TEMPLATE/problema.md", ".github/ISSUE_TEMPLATE/proposta.md",
                   ".github/ISSUE_TEMPLATE/config.yml", "distribuzione/NOTE_RILASCIO.md",
                   "tests/unit/test_versione_1_12_0_repository.py"):
        assert atteso in pubblici, atteso
    for nome in pubblici:
        assert not nome.startswith(("tests/fixtures/", "dist/", "distribuzione/guida/",
                                    "distribuzione/store/", ".git/")), nome
        assert "__pycache__" not in nome and not nome.endswith((".pyc", ".exe", ".msix")), nome
        assert nome != pr.NOME_PROMEMORIA
    in_docs = {n for n in pubblici if n.startswith("docs/")}
    assert in_docs <= {"docs/COME_FUNZIONA.md", "docs/LIMITAZIONI.md",
                       "docs/ROBOTS_REPORT.md", "docs/RISULTATI_TEST.md"}
    assert {"docs/COME_FUNZIONA.md", "docs/LIMITAZIONI.md", "docs/ROBOTS_REPORT.md"} <= in_docs


def test_nessun_file_pubblico_supera_i_limiti_di_github(pubblici):
    grandi = [(n, (RADICE / n).stat().st_size) for n in pubblici
              if (RADICE / n).stat().st_size > pr.LIMITE_AVVISO]
    assert grandi == []


def test_nessuna_traccia_di_un_pc_nei_file_pubblici(pubblici):
    """Percorsi di profili utente, nomi di computer di serie, indirizzi IP locali e
    indirizzi di posta: controlli che non dipendono da chi esegue i test. Il nome
    utente e il nome del computer veri li controlla PREPARA_REPOSITORY.bat ogni volta."""
    ambiente = dict(AMBIENTE_VUOTO)
    try:
        ambiente["profili"] = [str(Path.home())]         # la cartella di chi esegue i test
    except RuntimeError:
        pass
    tracce = pr.cerca_tracce(RADICE, pubblici, ambiente)
    assert tracce == [], "\n".join(str(t) for t in tracce[:20])


def test_nessun_indirizzo_del_repository_scritto_a_mano(pubblici):
    """L'indirizzo del repository non è ancora noto: nei file c'è solo il segnaposto
    (che il flusso di rilascio sostituisce) o la variabile del flusso. Dalla 1.13.0 il
    repository si chiama ImieiETF (il nome di prima lo controlla
    test_versione_1_13_0_documenti.py)."""
    scritto = re.compile(r"github\.com/([A-Za-z0-9_.\-]+)/ImieiETF\b", re.IGNORECASE)
    for nome in pubblici:
        if nome.lower().endswith((".png", ".ico", ".jpg")):
            continue
        testo = (RADICE / nome).read_bytes().decode("utf-8", errors="replace")
        assert not scritto.search(testo), nome


# ---------------------------------------------------------------------------
# Lo specchio, su un progetto di prova
# ---------------------------------------------------------------------------

REGOLE_DI_PROVA = "\n".join([
    "# regole di prova",
    "__pycache__/",
    "*.log",
    "/riservato/",
    "/carte/*",
    "!/carte/pubblica.md",
    "/.prepara_repository.json",
    ""])

PUBBLICI_DI_PROVA = [".gitignore", "LEGGIMI.md", "app/config.py", "carte/pubblica.md",
                     "comandi/avvia.bat", "risorse/figura.bin"]


def _scrivi(cartella: Path, relativo: str, contenuto) -> Path:
    f = cartella / relativo
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(contenuto if isinstance(contenuto, bytes) else contenuto.encode("utf-8"))
    return f


def _tutti_i_file(cartella: Path) -> list[str]:
    return sorted(f.relative_to(cartella).as_posix() for f in cartella.rglob("*") if f.is_file())


@pytest.fixture
def progetto(tmp_path) -> Path:
    p = tmp_path / "progetto"
    _scrivi(p, ".gitignore", REGOLE_DI_PROVA)
    _scrivi(p, "app/config.py", 'APP_NAME = "Prova"\nAPP_VERSION = "9.8.7"\n')
    _scrivi(p, "LEGGIMI.md", "# Progetto di prova\n")
    _scrivi(p, "comandi/avvia.bat", b"@echo off\r\necho prova\r\n")
    _scrivi(p, "risorse/figura.bin", bytes(range(256)) * 4)
    _scrivi(p, "carte/pubblica.md", "pubblica\n")
    _scrivi(p, "carte/interna.md", "interna\n")
    _scrivi(p, "riservato/segreto.txt", "resta sul PC\n")
    _scrivi(p, "registro.log", "resta sul PC\n")
    _scrivi(p, "app/__pycache__/config.cpython-312.pyc", b"\0\1\2")
    return p


def _prepara(progetto: Path, destinazione: Path, **altro):
    altro.setdefault("ambiente", AMBIENTE_VUOTO)
    return pr.prepara(progetto, destinazione, **altro)


def test_prima_preparazione(progetto, tmp_path):
    destinazione = tmp_path / "pubblico"
    esito = _prepara(progetto, destinazione)

    assert esito.file == PUBBLICI_DI_PROVA and esito.nuovi == PUBBLICI_DI_PROVA
    assert esito.prima_volta and not esito.ha_git and not esito.simulazione
    assert esito.versione == "9.8.7"
    assert esito.byte == sum((progetto / r).stat().st_size for r in PUBBLICI_DI_PROVA)
    assert _tutti_i_file(destinazione) == sorted(PUBBLICI_DI_PROVA + [pr.NOME_PROMEMORIA])
    for relativo in PUBBLICI_DI_PROVA:                   # identici byte per byte
        assert (destinazione / relativo).read_bytes() == (progetto / relativo).read_bytes()
    assert (destinazione / "comandi/avvia.bat").read_bytes() == b"@echo off\r\necho prova\r\n"

    promemoria = json.loads((destinazione / pr.NOME_PROMEMORIA).read_text(encoding="utf-8"))
    assert promemoria["versione"] == "9.8.7"
    assert sorted(promemoria["file"]) == PUBBLICI_DI_PROVA

    testo = pr.testo_riepilogo(esito)
    assert "CARTELLA DEL REPOSITORY PRONTA" in testo
    assert "Prima preparazione: copiati 6 file." in testo
    # senza .git: i passi per creare il repository con GitHub Desktop
    for passo in ("Add local repository", "create a repository", "Create repository",
                  "distribuzione/guida/1_github.md"):
        assert passo in testo, passo
    assert "Commit to main" not in testo and "files to main" not in testo
    # decisione E2: il repository nasce privato, si controlla sul sito, poi diventa pubblico
    piano = " ".join(testo.split())
    assert "LASCIANDO la spunta su «Keep this code private»" in piano
    assert "nasce PRIVATO" in piano and "solo dopo rendi pubblico il repository" in piano


def test_la_simulazione_non_scrive_nulla(progetto, tmp_path):
    destinazione = tmp_path / "pubblico"
    esito = _prepara(progetto, destinazione, simula=True)
    assert not destinazione.exists()
    assert esito.simulazione and esito.nuovi == PUBBLICI_DI_PROVA
    testo = pr.testo_riepilogo(esito)
    assert "SIMULAZIONE: non è stato scritto nulla" in testo
    assert "verrebbero copiati 6 file" in testo and "rilancia senza --simula" in testo
    anteprima = pr.testo_riepilogo(esito, anteprima=True)
    assert "ANTEPRIMA" in anteprima and "rilancia senza --simula" not in anteprima


def test_aggiornamento_copia_toglie_e_non_tocca_git(progetto, tmp_path):
    destinazione = tmp_path / "pubblico"
    _prepara(progetto, destinazione, adesso=datetime(2026, 12, 1, 10, 0, 0))
    # ciò che appartiene a git e ciò che git ignora non è affare dello specchio
    _scrivi(destinazione, ".git/config", "[core]\n")
    _scrivi(destinazione, "appunti.log", "miei\n")
    _scrivi(destinazione, "riservato/copia.txt", "mia\n")
    # il progetto cambia: un file modificato, uno nuovo, uno tolto
    _scrivi(progetto, "LEGGIMI.md", "# Progetto di prova, cambiato\n")
    _scrivi(progetto, "nuovo/aggiunto.txt", "nuovo\n")
    (progetto / "comandi/avvia.bat").unlink()

    esito = _prepara(progetto, destinazione)

    assert esito.nuovi == ["nuovo/aggiunto.txt"]
    assert esito.cambiati == ["LEGGIMI.md"]
    assert esito.tolti == ["comandi/avvia.bat"]
    assert esito.uguali == 4 and esito.cambiamenti == 3
    assert not esito.prima_volta and esito.ha_git
    assert esito.messi_da_parte == [] and esito.cartella_messi_da_parte is None
    assert esito.ultima_preparazione == "il 01/12/2026 (versione 9.8.7)"

    assert (destinazione / "LEGGIMI.md").read_bytes() == (progetto / "LEGGIMI.md").read_bytes()
    assert (destinazione / "nuovo/aggiunto.txt").is_file()
    assert not (destinazione / "comandi").exists()       # anche la cartella rimasta vuota
    assert (destinazione / ".git/config").read_text(encoding="utf-8") == "[core]\n"
    assert (destinazione / "appunti.log").is_file()
    assert (destinazione / "riservato/copia.txt").is_file()
    assert not (tmp_path / "pubblico_file_messi_da_parte").exists()

    testo = pr.testo_riepilogo(esito)
    for atteso in ("dall'ultima preparazione, il 01/12/2026 (versione 9.8.7)",
                   "file nuovi: 1", "file cambiati: 1",
                   "file tolti (il progetto non li ha più): 1", "file rimasti uguali: 4",
                   # il nome visibile (dalla 1.13.0 ImieiETF) e la versione del progetto
                   "«Changes»", "ImieiETF 9.8.7",
                   # GitHub Desktop scrive sul pulsante quanti file cambiano
                   "«Commit 3 files to main»", "Push origin"):
        assert atteso in testo, atteso
    assert "create a repository" not in testo and "Commit to main" not in testo
    # decisione E3: prima la prova generale dal ramo principale, poi il tag
    piano = " ".join(testo.split())
    assert piano.index("PRIMA la prova generale") < piano.index("solo dopo il tag")
    assert "«Run workflow» dal ramo principale, senza tag e senza firma" in piano

    # con un solo file il pulsante dice «1 file»
    _scrivi(progetto, "LEGGIMI.md", "# di nuovo cambiato\n")
    esito = _prepara(progetto, destinazione)
    assert esito.cambiamenti == 1
    assert "«Commit 1 file to main»" in pr.testo_riepilogo(esito)


def test_seconda_preparazione_senza_differenze(progetto, tmp_path):
    destinazione = tmp_path / "pubblico"
    _prepara(progetto, destinazione)
    prima = {r: (destinazione / r).stat().st_mtime_ns for r in PUBBLICI_DI_PROVA}
    esito = _prepara(progetto, destinazione)
    assert esito.cambiamenti == 0 and esito.uguali == 6 and not esito.prima_volta
    assert prima == {r: (destinazione / r).stat().st_mtime_ns for r in PUBBLICI_DI_PROVA}
    assert "Nessuna differenza rispetto all'ultima preparazione" in pr.testo_riepilogo(esito)

    # con il repository già creato: «Changes» vuota vuol dire che si è finito; se invece
    # elenca dei file (una preparazione precedente non ancora inviata) si continua
    _scrivi(destinazione, ".git/HEAD", "ref: refs/heads/main\n")
    piano = " ".join(pr.testo_riepilogo(_prepara(progetto, destinazione)).split())
    assert "Se è vuota non c'è niente da inviare: hai finito. Se invece elenca dei file " \
           "(una preparazione precedente non ancora inviata), continua:" in piano
    assert piano.index("continua:") < piano.index("«Commit ... files to main»")


def test_le_modifiche_fatte_a_mano_sono_messe_da_parte_mai_cancellate(progetto, tmp_path):
    destinazione = tmp_path / "pubblico"
    _prepara(progetto, destinazione)
    _scrivi(destinazione, "LEGGIMI.md", "cambiato a mano nel repository\n")
    _scrivi(destinazione, "estraneo/mio.txt", "aggiunto a mano\n")
    adesso = datetime(2026, 12, 7, 9, 30, 15)
    da_parte = tmp_path / "pubblico_file_messi_da_parte" / "2026-12-07_093015"

    prova = _prepara(progetto, destinazione, simula=True, adesso=adesso)
    assert prova.messi_da_parte == ["LEGGIMI.md", "estraneo/mio.txt"]
    assert not da_parte.parent.exists()
    assert (destinazione / "LEGGIMI.md").read_text(encoding="utf-8").startswith("cambiato a mano")

    esito = _prepara(progetto, destinazione, adesso=adesso)
    assert esito.cambiati == ["LEGGIMI.md"] and esito.tolti == ["estraneo/mio.txt"]
    assert esito.messi_da_parte == ["LEGGIMI.md", "estraneo/mio.txt"]
    assert Path(esito.cartella_messi_da_parte) == da_parte
    assert (da_parte / "LEGGIMI.md").read_text(encoding="utf-8") == "cambiato a mano nel repository\n"
    assert (da_parte / "estraneo/mio.txt").read_text(encoding="utf-8") == "aggiunto a mano\n"
    assert (destinazione / "LEGGIMI.md").read_bytes() == (progetto / "LEGGIMI.md").read_bytes()
    assert not (destinazione / "estraneo").exists()
    testo = pr.testo_riepilogo(esito)
    assert "ATTENZIONE" in testo and "pubblico_file_messi_da_parte" in testo
    assert "rifalla nella cartella del" in testo


def test_file_di_sola_lettura_nella_destinazione(progetto, tmp_path):
    destinazione = tmp_path / "pubblico"
    _prepara(progetto, destinazione)
    for relativo in ("LEGGIMI.md", "comandi/avvia.bat"):
        os.chmod(destinazione / relativo, stat.S_IREAD)
    _scrivi(progetto, "LEGGIMI.md", "# cambiato\n")
    (progetto / "comandi/avvia.bat").unlink()
    esito = _prepara(progetto, destinazione)
    assert esito.cambiati == ["LEGGIMI.md"] and esito.tolti == ["comandi/avvia.bat"]
    assert (destinazione / "LEGGIMI.md").read_bytes() == b"# cambiato\n"
    assert not (destinazione / "comandi/avvia.bat").exists()


def test_una_cartella_con_file_che_non_vengono_dal_progetto_viene_rifiutata(progetto, tmp_path):
    destinazione = tmp_path / "documenti"
    _scrivi(destinazione, "lettere/lettera.txt", "non c'entra con il progetto\n")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione)
    assert rifiuto.value.codice == pr.ESITO_ESTRANEI
    assert "lettere/lettera.txt" in str(rifiuto.value)
    assert _tutti_i_file(destinazione) == ["lettere/lettera.txt"]


def test_un_repository_gia_esistente_senza_promemoria_viene_aggiornato(progetto, tmp_path):
    # per esempio la cartella scaricata da GitHub su un altro PC: solo file del progetto
    destinazione = tmp_path / "scaricato"
    _scrivi(destinazione, ".git/HEAD", "ref: refs/heads/main\n")
    _scrivi(destinazione, "LEGGIMI.md", "# versione precedente\n")
    esito = _prepara(progetto, destinazione, adesso=datetime(2026, 12, 7, 8, 0, 0))
    assert esito.prima_volta and esito.ha_git
    assert esito.cambiati == ["LEGGIMI.md"] and esito.messi_da_parte == ["LEGGIMI.md"]
    salvato = tmp_path / "scaricato_file_messi_da_parte" / "2026-12-07_080000" / "LEGGIMI.md"
    assert salvato.read_text(encoding="utf-8") == "# versione precedente\n"
    assert (destinazione / ".git/HEAD").is_file()


def test_una_copia_scaricata_da_github_si_aggiorna_anche_con_file_tolti(progetto, tmp_path):
    """Se cambi PC, o la cartella del repository va persa: Clone da GitHub, poi
    PREPARA_REPOSITORY.bat. Il promemoria non c'è (resta sul PC che l'ha scritto), e i
    file che la versione nuova ha tolto non vengono più dal progetto: si mettono da
    parte e si tolgono, senza rifiutare la cartella."""
    _scrivi(progetto, "tools/prepara_repository.py", "# lo strumento\n")
    destinazione = tmp_path / "clonato"
    _scrivi(destinazione, ".git/HEAD", "ref: refs/heads/main\n")
    _scrivi(destinazione, "tools/prepara_repository.py", "# lo strumento, versione precedente\n")
    _scrivi(destinazione, "LEGGIMI.md", "# versione precedente\n")
    _scrivi(destinazione, "tools/tolto.py", "# tolto nella versione nuova\n")
    esito = _prepara(progetto, destinazione, adesso=datetime(2026, 12, 7, 11, 0, 0))
    assert esito.prima_volta and esito.ha_git
    assert esito.tolti == ["tools/tolto.py"]
    assert esito.cambiati == ["LEGGIMI.md", "tools/prepara_repository.py"]
    # nulla va perso: senza promemoria tutto ciò che cambia o sparisce è messo da parte
    assert esito.messi_da_parte == ["LEGGIMI.md", "tools/prepara_repository.py",
                                    "tools/tolto.py"]
    da_parte = tmp_path / "clonato_file_messi_da_parte" / "2026-12-07_110000"
    assert (da_parte / "tools/tolto.py").read_text(encoding="utf-8") \
        == "# tolto nella versione nuova\n"
    assert not (destinazione / "tools/tolto.py").exists()
    assert (destinazione / "LEGGIMI.md").read_bytes() == (progetto / "LEGGIMI.md").read_bytes()
    assert (destinazione / ".git/HEAD").is_file()

    # una cartella di git che non è una copia di questo progetto resta rifiutata
    altra = tmp_path / "altro repository"
    _scrivi(altra, ".git/HEAD", "ref: refs/heads/main\n")
    _scrivi(altra, "lettere/lettera.txt", "non c'entra con il progetto\n")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, altra)
    assert rifiuto.value.codice == pr.ESITO_ESTRANEI
    assert _tutti_i_file(altra) == [".git/HEAD", "lettere/lettera.txt"]


def test_un_file_pubblicato_e_poi_escluso_viene_tolto_e_segnalato(progetto, tmp_path):
    """Un file già pubblicato che una versione successiva esclude con .gitignore: git lo
    terrebbe nel repository anche con la regola nuova (gitignore(5): «Files already
    tracked by Git are not affected»). Lo specchio lo toglie e il riepilogo lo dice:
    resta nella storia del repository su GitHub."""
    destinazione = tmp_path / "pubblico"
    _prepara(progetto, destinazione, adesso=datetime(2026, 12, 1, 10, 0, 0))
    _scrivi(destinazione, ".git/HEAD", "ref: refs/heads/main\n")
    _scrivi(destinazione, "appunti.log", "miei\n")          # scritto a mano, git lo ignora
    _scrivi(destinazione, "comandi/avvia.bat", "cambiato a mano\n")
    _scrivi(progetto, ".gitignore", REGOLE_DI_PROVA + "/risorse/\n/comandi/\n")
    adesso = datetime(2026, 12, 7, 12, 0, 0)

    prova = _prepara(progetto, destinazione, simula=True, adesso=adesso)
    assert prova.ora_esclusi == ["comandi/avvia.bat", "risorse/figura.bin"]
    assert (destinazione / "risorse/figura.bin").is_file()   # la simulazione non tocca nulla

    esito = _prepara(progetto, destinazione, adesso=adesso)
    assert esito.ora_esclusi == ["comandi/avvia.bat", "risorse/figura.bin"]
    assert esito.tolti == ["comandi/avvia.bat", "risorse/figura.bin"]
    assert esito.cambiati == [".gitignore"] and esito.nuovi == []
    assert esito.messi_da_parte == ["comandi/avvia.bat"]      # era stato cambiato a mano
    salvato = (tmp_path / "pubblico_file_messi_da_parte" / "2026-12-07_120000"
               / "comandi" / "avvia.bat")
    assert salvato.read_text(encoding="utf-8") == "cambiato a mano\n"
    assert not (destinazione / "risorse").exists() and not (destinazione / "comandi").exists()
    assert (destinazione / "appunti.log").read_text(encoding="utf-8") == "miei\n"
    assert (destinazione / ".git/HEAD").is_file()
    piano = " ".join(pr.testo_riepilogo(esito).split())
    assert ("ATTENZIONE: questi file erano pubblicati e ora .gitignore li esclude: sono tolti "
            "dalla cartella del repository, ma restano nella storia del repository su GitHub. "
            "Passa questo elenco all'assistente. - comandi/avvia.bat - risorse/figura.bin"
            ) in piano
    # la volta dopo non c'è più nulla da togliere
    esito = _prepara(progetto, destinazione)
    assert esito.ora_esclusi == [] and esito.cambiamenti == 0
    assert "ATTENZIONE: questi file erano pubblicati" not in pr.testo_riepilogo(esito)

    # il promemoria si può cambiare a mano: le sue voci non fanno mai togliere file fuori
    # dalla cartella del repository, nella cartella .git o il promemoria stesso
    fuori = _scrivi(tmp_path, "fuori.txt", "fuori\n")
    promemoria = json.loads((destinazione / pr.NOME_PROMEMORIA).read_text(encoding="utf-8"))
    voci = ["../fuori.txt", "risorse/../../fuori.txt", str(fuori), ".git/HEAD",
            ".GIT" + BARRA + "HEAD", pr.NOME_PROMEMORIA, ""]
    for voce in voci:
        assert not pr._voce_sicura(voce), voce
        promemoria["file"][voce] = "0" * 64
    (destinazione / pr.NOME_PROMEMORIA).write_text(json.dumps(promemoria), encoding="utf-8")
    esito = _prepara(progetto, destinazione)
    assert esito.ora_esclusi == [] and esito.tolti == [] and esito.messi_da_parte == []
    assert fuori.read_text(encoding="utf-8") == "fuori\n"
    assert (destinazione / ".git/HEAD").is_file()
    assert pr._voce_sicura("docs/nota.md") and pr._voce_sicura("LEGGIMI.md")


def test_una_copia_interrotta_a_meta_lo_dice_e_riprende(progetto, tmp_path, monkeypatch,
                                                        capsys):
    """Un file della cartella del repository aperto in un altro programma (un editor,
    OneDrive che sincronizza): la copia si ferma a metà, il messaggio lo dice, e
    rilanciando riprende da dove si era fermata."""
    destinazione = tmp_path / "pubblico"
    _prepara(progetto, destinazione)
    promemoria_prima = (destinazione / pr.NOME_PROMEMORIA).read_bytes()
    for relativo in ("LEGGIMI.md", "app/config.py", "carte/pubblica.md"):
        _scrivi(progetto, relativo,
                (progetto / relativo).read_text(encoding="utf-8") + "# versione 2\n")
    copia_vera = pr._copia

    def copia_con_un_file_aperto(sorgente, arrivo):
        if Path(arrivo) == Path(destinazione) / "app" / "config.py":
            raise PermissionError(13, "Permission denied", str(arrivo))
        copia_vera(sorgente, arrivo)

    monkeypatch.setattr(pr, "_copia", copia_con_un_file_aperto)
    atteso = ("La cartella del repository è stata aggiornata solo in parte: app/config.py "
              "è aperto in un altro programma o non si può scrivere. Chiudi quel programma "
              "(o aspetta che OneDrive finisca di sincronizzare), non fare commit in GitHub "
              "Desktop e rilancia PREPARA_REPOSITORY.bat: riprende da dove si è fermato. "
              "Dopo, la scheda «Changes» può elencare più file di quelli del riepilogo "
              "(anche quelli copiati adesso): è normale, fai il commit di tutti.")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione)
    assert rifiuto.value.codice == 1
    assert " ".join(str(rifiuto.value).split()) == atteso
    # una parte è già copiata; il promemoria è ancora quello di prima
    assert (destinazione / "LEGGIMI.md").read_bytes() == (progetto / "LEGGIMI.md").read_bytes()
    assert (destinazione / "carte/pubblica.md").read_bytes() \
        != (progetto / "carte/pubblica.md").read_bytes()
    assert (destinazione / pr.NOME_PROMEMORIA).read_bytes() == promemoria_prima
    # da riga di comando: «NON FATTO.», lo stesso messaggio e il codice 1
    assert pr.main([str(destinazione), "--origine", str(progetto)]) == 1
    assert "NON FATTO. " + atteso in " ".join(capsys.readouterr().err.split())

    # chiuso l'altro programma si rilancia: riprende da dove si era fermato, senza
    # mettere nulla da parte
    monkeypatch.setattr(pr, "_copia", copia_vera)
    esito = _prepara(progetto, destinazione)
    assert esito.cambiati == ["app/config.py", "carte/pubblica.md"]
    assert esito.messi_da_parte == [] and esito.uguali == len(PUBBLICI_DI_PROVA) - 2
    for relativo in PUBBLICI_DI_PROVA:
        assert (destinazione / relativo).read_bytes() == (progetto / relativo).read_bytes()


def test_l_avviso_dei_file_esclusi_non_si_perde_dopo_una_copia_interrotta(progetto, tmp_path,
                                                                          monkeypatch):
    """Un giro interrotto dopo aver già tolto un file pubblicato e ora escluso: il giro
    successivo deve ancora dire che quel file resta nella storia di GitHub (il promemoria
    è ancora quello di prima), e il giro dopo ancora non più."""
    destinazione = tmp_path / "pubblico"
    _prepara(progetto, destinazione)
    _scrivi(progetto, ".gitignore", REGOLE_DI_PROVA + "/comandi/\n")   # ora escluso
    (progetto / "risorse" / "figura.bin").unlink()                     # tolto dal progetto
    aperto = destinazione / "risorse" / "figura.bin"
    togli_vero = Path.unlink

    def togli_con_un_file_aperto(percorso, *argomenti, **opzioni):
        if Path(percorso) == aperto:
            raise PermissionError(13, "Permission denied", str(percorso))
        return togli_vero(percorso, *argomenti, **opzioni)

    monkeypatch.setattr(Path, "unlink", togli_con_un_file_aperto)
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione)
    assert rifiuto.value.codice == 1
    assert "aggiornata solo in parte: risorse/figura.bin" in " ".join(str(rifiuto.value).split())
    assert not (destinazione / "comandi" / "avvia.bat").exists()       # già tolto
    monkeypatch.setattr(Path, "unlink", togli_vero)

    esito = _prepara(progetto, destinazione)
    assert esito.ora_esclusi == ["comandi/avvia.bat"]
    assert esito.tolti == ["risorse/figura.bin"]
    piano = " ".join(pr.testo_riepilogo(esito).split())
    assert ("ATTENZIONE: questi file erano pubblicati e ora .gitignore li esclude: sono tolti "
            "dalla cartella del repository, ma restano nella storia del repository su GitHub. "
            "Passa questo elenco all'assistente. - comandi/avvia.bat") in piano
    assert not aperto.exists()

    esito = _prepara(progetto, destinazione)
    assert esito.ora_esclusi == [] and esito.cambiamenti == 0


def test_una_copia_non_identica_lo_dice_come_una_copia_interrotta(progetto, tmp_path,
                                                                    monkeypatch):
    """Una copia che non risulta identica all'originale arriva dopo che altri file sono
    già scritti: stesso messaggio «aggiornata solo in parte» (le istruzioni per chi
    pubblica parlano solo di questo caso)."""
    destinazione = tmp_path / "pubblico"
    _prepara(progetto, destinazione)
    _scrivi(progetto, "LEGGIMI.md", "# Progetto di prova\nversione 2\n")
    impronta_vera = pr._impronta

    def impronta_sbagliata(percorso):
        if Path(percorso) == destinazione / "LEGGIMI.md":
            return "0" * 64
        return impronta_vera(percorso)

    monkeypatch.setattr(pr, "_impronta", impronta_sbagliata)
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione)
    assert rifiuto.value.codice == 1
    assert str(rifiuto.value).startswith(
        "La cartella del repository è stata aggiornata solo in parte: LEGGIMI.md")


@pytest.mark.parametrize("quale", ["il progetto", "dentro il progetto", "sopra il progetto",
                                   "un file"])
def test_destinazioni_rifiutate(progetto, tmp_path, quale):
    destinazione = {"il progetto": progetto,
                    "dentro il progetto": progetto / "pubblico",
                    "sopra il progetto": tmp_path,
                    "un file": _scrivi(tmp_path, "altro/un_file.txt", "x\n")}[quale]
    prima = _tutti_i_file(tmp_path)
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione)
    assert rifiuto.value.codice == pr.ESITO_DESTINAZIONE
    assert _tutti_i_file(tmp_path) == prima


def test_senza_regole_valide_non_si_copia_nulla(progetto, tmp_path):
    destinazione = tmp_path / "pubblico"
    regole = progetto / ".gitignore"

    regole.write_text(REGOLE_DI_PROVA.replace("/riservato/", " /riservato/"), encoding="utf-8")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione)
    assert "spazio" in str(rifiuto.value) and "riga 4" in str(rifiuto.value)

    regole.write_text(REGOLE_DI_PROVA.replace("/.prepara_repository.json\n", ""),
                      encoding="utf-8")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione)
    assert pr.NOME_PROMEMORIA in str(rifiuto.value)

    regole.write_text("*\n", encoding="utf-8")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione)
    assert "nessun file" in str(rifiuto.value)

    regole.unlink()
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione)
    assert "Manca" in str(rifiuto.value)
    assert not destinazione.exists()


def test_file_oltre_i_limiti_di_github(progetto, tmp_path, monkeypatch):
    destinazione = tmp_path / "pubblico"
    _scrivi(progetto, "risorse/enorme.bin", b"x" * 2000)
    monkeypatch.setattr(pr, "LIMITE_AVVISO", 1500)       # al posto di 50 MiB
    esito = _prepara(progetto, destinazione, simula=True)
    assert esito.grandi == [("risorse/enorme.bin", 2000)]
    assert "oltre 50 MB" in pr.testo_riepilogo(esito)

    monkeypatch.setattr(pr, "LIMITE_RIFIUTO", 1800)      # al posto di 100 MiB
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione)
    assert rifiuto.value.codice == pr.ESITO_FILE_GRANDE
    assert "risorse/enorme.bin" in str(rifiuto.value)
    assert not destinazione.exists()


# ---------------------------------------------------------------------------
# Il controllo prima di pubblicare
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("contenuto, che_cosa, ambiente", [
    ("cartella " + PROFILO_FINTO + BARRA + "Desktop", "percorso di un profilo utente",
     AMBIENTE_VUOTO),
    ("cartella /" + "home/" + "qualcuno7" + "/progetto", "percorso di un profilo utente",
     AMBIENTE_VUOTO),
    ("compilato su DESKTOP" + "-" + "A1B2C3D", "nome di un computer", AMBIENTE_VUOTO),
    ("scrivi a " + POSTA_FINTA, "indirizzo di posta", AMBIENTE_VUOTO),
    ("server di casa 192" + ".168.1.23", "indirizzo IP di una rete locale", AMBIENTE_VUOTO),
    ("rete 10" + ".20.30.40 dell'ufficio", "indirizzo IP di una rete locale", AMBIENTE_VUOTO),
    ("scritto da " + UTENTE_FINTO.upper() + " ieri", "nome utente di Windows", AMBIENTE_FINTO),
    ("macchina " + COMPUTER_FINTO.lower(), "nome del computer", AMBIENTE_FINTO),
    ("c:/users/" + UTENTE_FINTO + "/appunti", "cartella del profilo utente di questo PC",
     AMBIENTE_FINTO),
])
def test_i_dati_di_un_pc_fermano_la_preparazione(progetto, tmp_path, contenuto, che_cosa,
                                                 ambiente):
    destinazione = tmp_path / "pubblico"
    _scrivi(progetto, "note/appunti.txt", "prima riga\n" + contenuto + "\n")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        pr.prepara(progetto, destinazione, ambiente=ambiente)
    assert rifiuto.value.codice == pr.ESITO_TRACCE
    assert "note/appunti.txt, riga 2: " + che_cosa in str(rifiuto.value)
    assert not destinazione.exists()                     # non è stato copiato nulla


def test_cio_che_non_e_un_dato_personale_passa(progetto):
    ammessi = "\n".join([
        "contatto pubblico: support" + CHIOCCIOLA + "signpath.io",
        "altro dominio della fondazione: support" + CHIOCCIOLA + "signpath.org",
        "esempio: nome" + CHIOCCIOLA + "example.com",
        "immagine icona@2x.png",
        "esempio di percorso: C:" + BARRA + "Users" + BARRA + "nome" + BARRA + "Documenti",
        "macchine di GitHub: /" + "home/" + "runner" + "/work",
        "versioni: 1.12.0.0, 10.0.17763.0, 10.0.0.0, 6.11.2",
        UTENTE_FINTO + "one e " + COMPUTER_FINTO + "9 sono altre parole",
        ""])
    _scrivi(progetto, "note/ammessi.txt", ammessi)
    # gli avvisi di licenza di altri autori si riproducono come sono, indirizzi compresi
    _scrivi(progetto, "licenze/avviso.txt", "Copyright (c) 2001 Autore <" + POSTA_FINTA + ">\n")
    _scrivi(progetto, "THIRD_PARTY_NOTICES.txt", "developed by Autore <" + POSTA_FINTA + ">\n")
    file = ["note/ammessi.txt", "licenze/avviso.txt", "THIRD_PARTY_NOTICES.txt"]
    assert pr.cerca_tracce(progetto, file, AMBIENTE_FINTO) == []

    # ... e anche dove un altro file li cita (il test che controlla che l'avviso ci sia)
    altra = "altro" + CHIOCCIOLA + "posta-di-prova.it"
    _scrivi(progetto, "LEGGIMI.md",
            "Autore <" + POSTA_FINTA.upper() + ">\nscrivi a " + altra + "\n")
    tracce = pr.cerca_tracce(progetto, file + ["LEGGIMI.md"], AMBIENTE_FINTO)
    assert [(t.file, t.riga, t.che_cosa, t.testo) for t in tracce] == [
        ("LEGGIMI.md", 2, "indirizzo di posta", altra)]
    # senza quegli avvisi fra i file da pubblicare, lo stesso indirizzo è una traccia
    tracce = pr.cerca_tracce(progetto, ["LEGGIMI.md"], AMBIENTE_FINTO)
    assert [(t.riga, t.testo) for t in tracce] == [(1, POSTA_FINTA.upper()), (2, altra)]


def test_tracce_nei_nomi_dei_file_e_nei_file_non_di_testo(progetto):
    _scrivi(progetto, "note/" + UTENTE_FINTO + ".txt", "niente\n")
    _scrivi(progetto, "risorse/dati.bin", b"\0\1\2" + UTENTE_FINTO.encode("ascii") + b"\0")
    _scrivi(progetto, "risorse/testo16.txt", ("fatto da " + UTENTE_FINTO).encode("utf-16-le"))
    file = ["note/" + UTENTE_FINTO + ".txt", "risorse/dati.bin", "risorse/testo16.txt"]
    tracce = pr.cerca_tracce(progetto, file, AMBIENTE_FINTO)
    assert {(t.file, t.riga, t.che_cosa) for t in tracce} == {
        ("note/" + UTENTE_FINTO + ".txt", -1, "nome utente di Windows"),
        ("risorse/dati.bin", 0, "nome utente di Windows"),
        ("risorse/testo16.txt", 0, "nome utente di Windows")}
    assert "nel nome del file" in str(tracce[0])
    assert "file non di testo" in str(tracce[1])

    # i metadati di un file di Office (autore, percorsi) stanno in un archivio compresso
    foglio = progetto / "risorse" / "foglio.xlsx"
    with zipfile.ZipFile(foglio, "w", zipfile.ZIP_DEFLATED) as archivio:
        archivio.writestr("xl/workbook.xml", "<workbook/>" * 50)
        archivio.writestr("docProps/core.xml",
                          "<creator>" + UTENTE_FINTO + "</creator><x>" + POSTA_FINTA + "</x>" * 50)
    assert UTENTE_FINTO.encode("ascii") not in foglio.read_bytes()
    tracce = pr.cerca_tracce(progetto, ["risorse/foglio.xlsx"], AMBIENTE_FINTO)
    assert [(t.riga, t.che_cosa, t.testo) for t in tracce] == [
        (0, "indirizzo di posta", POSTA_FINTA), (0, "nome utente di Windows", "")]

    # un nome di quattro lettere, in un file non di testo, si troverebbe anche per caso
    corto = {"utenti": ["zorb"], "computer": [], "profili": []}
    _scrivi(progetto, "risorse/corto.bin", b"\0\1zorb\2\0")
    _scrivi(progetto, "note/corto.txt", "fatto da zorb\n")
    tracce = pr.cerca_tracce(progetto, ["risorse/corto.bin", "note/corto.txt"], corto)
    assert [(t.file, t.riga) for t in tracce] == [("note/corto.txt", 1)]

    # il trattino basso separa le parole: è il separatore dei nomi dei file e degli
    # identificatori del progetto (appunti_<nome>.txt, backup_<computer>_log)
    unito = "note/appunti_" + UTENTE_FINTO + ".txt"
    _scrivi(progetto, unito, "niente\n")
    _scrivi(progetto, "note/uniti.txt", "autore_" + UTENTE_FINTO + "\nbackup_" + COMPUTER_FINTO
            + "_log\n" + UTENTE_FINTO + "one e " + COMPUTER_FINTO + "9 sono altre parole\n")
    tracce = pr.cerca_tracce(progetto, [unito, "note/uniti.txt"], AMBIENTE_FINTO)
    assert {(t.file, t.riga, t.che_cosa, t.testo) for t in tracce} == {
        (unito, -1, "nome utente di Windows", UTENTE_FINTO),
        ("note/uniti.txt", 1, "nome utente di Windows", UTENTE_FINTO),
        ("note/uniti.txt", 2, "nome del computer", COMPUTER_FINTO)}


def test_il_messaggio_dei_dati_del_pc_mostra_solo_il_testo_trovato(progetto, tmp_path):
    """Un'esportazione con ISIN, importo e percorso del profilo nella stessa riga: il
    messaggio mostra il nome, la cartella o il computer trovati, mai il resto della riga
    (che andrebbe sullo schermo e poi all'assistente)."""
    _salva_portafoglio("ultimo_portafoglio.json", PORTAFOGLIO_FINTO)
    destinazione = tmp_path / "pubblico"
    isin, importo = PORTAFOGLIO_FINTO[0]
    computer_di_serie = "DESKTOP" + "-" + "A1B2C3D"
    riga = (f"{isin};{importo:.2f};" + PROFILO_FINTO + BARRA + "Downloads" + BARRA
            + "posizioni.xlsx;" + computer_di_serie)
    _scrivi(progetto, "note/esportato.csv", "isin;importo;file;computer\n" + riga + "\n")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        pr.prepara(progetto, destinazione, ambiente=AMBIENTE_FINTO)
    assert rifiuto.value.codice == pr.ESITO_TRACCE
    messaggio = str(rifiuto.value)
    for che_cosa, testo in (("nome utente di Windows", UTENTE_FINTO),
                            ("cartella del profilo utente di questo PC",
                             "c:/users/" + UTENTE_FINTO),
                            ("percorso di un profilo utente", PROFILO_FINTO),
                            ("nome di un computer", computer_di_serie)):
        assert f"note/esportato.csv, riga 2: {che_cosa}: {testo}\n" in messaggio, che_cosa
    _nessun_valore(messaggio)
    assert "posizioni" not in messaggio and "Downloads" not in messaggio
    assert not destinazione.exists()

    # più righe così sono un portafoglio: il controllo dei portafogli viene prima e
    # ferma tutto con i soli conteggi, senza mostrare nemmeno il nome utente
    righe = [f"{i};{a:.2f};" + PROFILO_FINTO + BARRA + "posizioni.xlsx"
             for i, a in PORTAFOGLIO_FINTO[:5]]
    _scrivi(progetto, "note/esportato.csv", "\n".join(righe) + "\n")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        pr.prepara(progetto, destinazione, ambiente=AMBIENTE_FINTO)
    assert rifiuto.value.codice == pr.ESITO_PORTAFOGLIO
    _nessun_valore(str(rifiuto.value))
    assert UTENTE_FINTO not in str(rifiuto.value).lower()
    assert not destinazione.exists()


def test_la_licenza_del_progetto_non_e_un_avviso_di_altri_autori(progetto):
    """Dalla 1.12.0 LICENSE è la licenza MIT del progetto: un indirizzo scritto lì è di
    chi pubblica. Viene segnalato, e non diventa ammesso negli altri file."""
    assert not pr._e_un_avviso_di_terzi("LICENSE")
    assert pr._e_un_avviso_di_terzi("THIRD_PARTY_NOTICES.txt")
    assert pr._e_un_avviso_di_terzi("licenze/LGPL-3.0.txt")
    _scrivi(progetto, "LICENSE", "MIT License\n\nCopyright (c) 2026 Autore <" + POSTA_FINTA
            + ">\n")
    _scrivi(progetto, "README.md", "Contatti: " + POSTA_FINTA + "\n")
    tracce = pr.cerca_tracce(progetto, ["LICENSE", "README.md"], AMBIENTE_VUOTO)
    assert [(t.file, t.riga, t.che_cosa, t.testo) for t in tracce] == [
        ("LICENSE", 3, "indirizzo di posta", POSTA_FINTA),
        ("README.md", 1, "indirizzo di posta", POSTA_FINTA)]


def test_i_nomi_generici_non_sono_una_traccia(progetto):
    assert {"public", "default", "utente", "runneradmin"} <= pr.NOMI_GENERICI
    vero = AMBIENTE_DEL_PC_VERO()
    assert set(vero) == {"utenti", "computer", "profili"}
    assert all(isinstance(v, str) and v for elenco in vero.values() for v in elenco)
    # sulle macchine di GitHub l'utente si chiama runneradmin: né il nome né la sua
    # cartella sono dati di una persona
    generico = {"utenti": ["runneradmin"], "computer": [],
                "profili": ["C:" + BARRA + "Users" + BARRA + "runneradmin"]}
    _scrivi(progetto, "note/esempio.txt",
            "cartella C:" + BARRA + "Users" + BARRA + "runneradmin" + BARRA + "lavoro\n")
    assert pr.cerca_tracce(progetto, ["note/esempio.txt"], generico) == []


# ---------------------------------------------------------------------------
# Il controllo dei portafogli salvati su questo PC (LOCALAPPDATA finta)
# ---------------------------------------------------------------------------

def _isin_finto(n: int) -> str:
    """Un codice con la forma di un ISIN ma di un paese che non esiste («QQ»): nessun
    ETF vero, quindi nessun dato di nessuno."""
    return f"QQ{n:09d}{n % 10}"


# un portafoglio finto di sei ETF, con importi finti
PORTAFOGLIO_FINTO = [(_isin_finto(n), 1000.0 * n + 234.5) for n in range(1, 7)]
ISIN_FINTI = [i for i, _importo in PORTAFOGLIO_FINTO]


def _locale_finta() -> Path:
    return Path(os.environ["LOCALAPPDATA"])


def _salva_portafoglio(nome: str, posizioni, store: bool = False) -> Path:
    """Un portafoglio salvato come lo salva il programma, nella cartella dei dati della
    versione classica o dell'edizione del Microsoft Store (LOCALAPPDATA finta)."""
    base = _locale_finta()
    if store:
        # (nome breve: i percorsi di Windows hanno un limite di lunghezza)
        base = base / "Packages" / "P.Prova_1a2b" / "LocalCache"
    cartella = base / "ETFPortfolioAnalyzer" / "portfolios"
    cartella.mkdir(parents=True, exist_ok=True)
    f = cartella / nome
    f.write_text(json.dumps({"name": "Prova", "currency": "EUR", "positions": [
        {"isin": i, "amount": a, "label": None, "provider_hint": None, "manual_file": None}
        for i, a in posizioni]}, indent=2), encoding="utf-8")
    return f


def _nessun_valore(testo: str, posizioni=PORTAFOGLIO_FINTO) -> None:
    """Nel testo non c'è nessun ISIN e nessun importo del portafoglio, in nessuna forma."""
    for isin, importo in posizioni:
        assert isin not in testo and isin.lower() not in testo
        intero = int(importo)
        for forma in (str(intero), f"{intero:,}".replace(",", "."), f"{intero:,}",
                      str(importo), str(importo).replace(".", ",")):
            assert forma not in testo, forma


def test_un_gruppo_di_isin_di_un_portafoglio_salvato_ferma_tutto(progetto, tmp_path, capsys):
    _salva_portafoglio("ultimo_portafoglio.json", PORTAFOGLIO_FINTO)
    destinazione = tmp_path / "pubblico"
    # tre ISIN del portafoglio in un file: non bastano a riconoscerlo
    _scrivi(progetto, "note/esempio.md", "Esempi: " + ", ".join(ISIN_FINTI[:3]) + "\n")
    esito = _prepara(progetto, destinazione, simula=True)
    assert esito.portafogli_letti == 1 and esito.portafogli_confrontati == 1
    riepilogo = " ".join(pr.testo_riepilogo(esito).split())
    assert "Portafogli salvati su questo PC: 1 confrontato con i file da pubblicare, " \
           "nessun gruppo di loro ISIN o importi nei file." in riepilogo

    # quattro ISIN su sei del file (67%): è un gruppo riconoscibile
    _scrivi(progetto, "note/esempio.md",
            "Esempi:\n" + "\n".join(ISIN_FINTI[:4] + [_isin_finto(901), _isin_finto(902)]) + "\n")
    for simula in (True, False):
        with pytest.raises(pr.Rifiuto) as rifiuto:
            _prepara(progetto, destinazione, simula=simula)
        assert rifiuto.value.codice == pr.ESITO_PORTAFOGLIO == 9
        messaggio = str(rifiuto.value)
        piano = " ".join(messaggio.split())
        assert "note/esempio.md: 4 dei 6 ISIN del file sono di uno stesso portafoglio " \
               "salvato" in piano
        assert "Non è stato copiato nulla" in piano and "NON PUBBLICARE" in piano
        assert "all'assistente che ti prepara le versioni del programma" in piano
        _nessun_valore(messaggio)
    assert not destinazione.exists()

    # da riga di comando, anche con --simula: «NON FATTO.», codice 9, nessun valore
    for opzioni in ([], ["--simula"]):
        assert pr.main([str(destinazione), "--origine", str(progetto), *opzioni]) \
            == pr.ESITO_PORTAFOGLIO
        uscita = capsys.readouterr()
        assert "NON FATTO." in uscita.err and "note/esempio.md" in uscita.err
        _nessun_valore(uscita.out + uscita.err)
    assert not destinazione.exists()


def test_un_gruppo_in_un_file_che_non_e_un_catalogo_ferma_tutto(progetto, tmp_path):
    """Decisione F6: nessun file pubblico con più di 3 ISIN di un portafoglio, salvo i
    cataloghi con centinaia di ISIN. La quota del 20% vale solo per i file con almeno
    SOGLIA_CATALOGO ISIN distinti: in un test o in uno strumento lungo bastano 4 ISIN."""
    assert pr.SOGLIA_CATALOGO == 200
    _salva_portafoglio("ultimo_portafoglio.json", PORTAFOGLIO_FINTO)
    destinazione = tmp_path / "pubblico"
    # i sei ISIN del portafoglio fra 37 ISIN distinti (16%)
    altri = [_isin_finto(n) for n in range(1001, 1032)]
    _scrivi(progetto, "tests/elenco.py", "\n".join(ISIN_FINTI + altri) + "\n")
    for simula in (True, False):
        with pytest.raises(pr.Rifiuto) as rifiuto:
            _prepara(progetto, destinazione, simula=simula)
        assert rifiuto.value.codice == pr.ESITO_PORTAFOGLIO == 9
        assert "tests/elenco.py: 6 dei 37 ISIN del file sono di uno stesso portafoglio " \
               "salvato" in " ".join(str(rifiuto.value).split())
        _nessun_valore(str(rifiuto.value))
    assert not destinazione.exists()

    # il confine: da SOGLIA_CATALOGO ISIN distinti in su il file è un catalogo, e i sei
    # ISIN (meno del 20%) non bastano più; un quinto dei suoi ISIN invece sì
    impronta = [pr.ImprontaPortafoglio(ISIN_FINTI)]
    for quanti, segnalato in ((pr.SOGLIA_CATALOGO - 1, True), (pr.SOGLIA_CATALOGO, False)):
        altri = [_isin_finto(n) for n in range(2001, 2001 + quanti - len(ISIN_FINTI))]
        _scrivi(progetto, "dati/lungo.csv", "\n".join(ISIN_FINTI + altri) + "\n")
        trovati = pr.cerca_portafogli(progetto, ["dati/lungo.csv"], impronta)
        assert bool(trovati) is segnalato, quanti
        assert all(t.isin_nel_file == quanti for t in trovati)
    grande = [pr.ImprontaPortafoglio([_isin_finto(n) for n in range(2001, 2041)])]
    trovati = pr.cerca_portafogli(progetto, ["dati/lungo.csv"], grande)
    assert [(t.isin_del_portafoglio, t.isin_nel_file, t.gruppo) for t in trovati] == [
        (40, pr.SOGLIA_CATALOGO, True)]


def test_gli_importi_vicino_agli_isin_fermano_tutto(progetto, tmp_path):
    # l'edizione del Microsoft Store salva i dati dentro la cartella del pacchetto
    _salva_portafoglio("portafoglio.json", PORTAFOGLIO_FINTO, store=True)
    destinazione = tmp_path / "pubblico"
    # un solo ISIN, ma tre importi del portafoglio vicino, scritti in tre modi diversi
    righe = ["Prova del 2026:", ISIN_FINTI[0] + " 1.234,50 EUR", "secondo: 2234.5",
             "terzo: 3 234,50 €", "fine"]
    _scrivi(progetto, "tests/prova_importi.py", "\n".join(righe) + "\n")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione)
    assert rifiuto.value.codice == pr.ESITO_PORTAFOGLIO
    piano = " ".join(str(rifiuto.value).split())
    assert "tests/prova_importi.py: 3 importi di uno stesso portafoglio salvato, vicino ai " \
           "suoi ISIN" in piano
    assert "ISIN del file sono" not in piano             # un ISIN solo non è un gruppo
    _nessun_valore(str(rifiuto.value))
    assert not destinazione.exists()

    # due importi non bastano...
    _scrivi(progetto, "tests/prova_importi.py", "\n".join(righe[:3]) + "\n")
    assert _prepara(progetto, destinazione, simula=True).portafogli_confrontati == 1
    # ...e gli importi lontani dagli ISIN del portafoglio sono cifre qualunque
    lontano = [ISIN_FINTI[0]] + ["riga"] * 4 + ["1.234,50", "2234.5", "3 234,50"]
    _scrivi(progetto, "tests/prova_importi.py", "\n".join(lontano) + "\n")
    _prepara(progetto, destinazione, simula=True)
    # anche su una riga sola (un file compresso in una riga), oltre 500 caratteri
    _scrivi(progetto, "tests/prova_importi.py",
            ISIN_FINTI[0] + " x" * 300 + " 1234.50 2234.50 3234.50\n")
    _prepara(progetto, destinazione, simula=True)
    _scrivi(progetto, "tests/prova_importi.py",
            ISIN_FINTI[0] + " 1234.50 2234.50 3234.50" + " x" * 300 + "\n")
    with pytest.raises(pr.Rifiuto):
        _prepara(progetto, destinazione, simula=True)


def test_nessun_falso_allarme_su_cataloghi_dimostrativo_e_portafogli_piccoli(progetto,
                                                                         tmp_path):
    destinazione = tmp_path / "pubblico"
    _salva_portafoglio("ultimo_portafoglio.json", PORTAFOGLIO_FINTO)
    # un catalogo grande (da SOGLIA_CATALOGO ISIN in su) contiene tutti gli ISIN del
    # portafoglio, ma sono una parte trascurabile dei suoi 500 (meno del 20%), con cifre
    # di ogni genere
    catalogo = ["isin;nome;ter;patrimonio"] + [
        f"{_isin_finto(n)};ETF {n};0,{n % 50:02d};{n * 1000 + 500},00" for n in range(1, 501)]
    _scrivi(progetto, "dati/catalogo.csv", "\n".join(catalogo) + "\n")
    assert _prepara(progetto, destinazione, simula=True).portafogli_confrontati == 1

    # il portafoglio dimostrativo è pubblico: un portafoglio salvato con gli stessi ISIN
    # non si confronta, e il file del dimostrativo non si controlla mai
    dimostrativo = [(_isin_finto(n), 5000.0 * n) for n in range(601, 606)]
    _scrivi(progetto, pr.PORTAFOGLIO_DIMOSTRATIVO, json.dumps({"positions": [
        {"isin": i, "amount": a} for i, a in dimostrativo]}, indent=2))
    _salva_portafoglio("dimostrativo caricato.json", [(i, 777.0) for i, _a in dimostrativo])
    _scrivi(progetto, "LEGGIMI.md", "Il portafoglio dimostrativo: "
            + ", ".join(i for i, _a in dimostrativo) + "\n")
    esito = _prepara(progetto, destinazione, simula=True)
    assert esito.portafogli_letti == 2 and esito.portafogli_confrontati == 1
    # nemmeno il dimostrativo con un ETF in più (o in meno): ha meno di 4 ETF suoi
    _salva_portafoglio("dimostrativo ampliato.json", dimostrativo + [(_isin_finto(700), 10.0)])
    _salva_portafoglio("dimostrativo ridotto.json", dimostrativo[:4])
    esito = _prepara(progetto, destinazione, simula=True)
    assert esito.portafogli_letti == 4 and esito.portafogli_confrontati == 1
    _scrivi(progetto, "LEGGIMI.md", "# Progetto di prova\n")

    # un portafoglio con almeno 4 ETF suoi si confronta con TUTTI i suoi ISIN, anche
    # quelli in comune con il dimostrativo: 2 suoi e 2 del dimostrativo in un file
    misto = [(_isin_finto(n), 100.0 * n) for n in (801, 802, 803, 804, 601, 602, 603)]
    _salva_portafoglio("misto.json", misto)
    _scrivi(progetto, "note/misto.md", "\n".join(i for i, _a in (misto[:2] + misto[4:6])) + "\n")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione, simula=True)
    assert rifiuto.value.codice == pr.ESITO_PORTAFOGLIO
    assert "note/misto.md: 4 dei 4 ISIN del file" in " ".join(str(rifiuto.value).split())
    _nessun_valore(str(rifiuto.value), misto)
    (progetto / "note/misto.md").unlink()
    # ...e un portafoglio vero con un ETF uguale a uno del dimostrativo: tre suoi ISIN e
    # quello in comune, in un file di sei ISIN, sono un gruppo
    condiviso = [(_isin_finto(n), 100.0 * n) for n in (811, 812, 813, 814, 815, 816, 601)]
    _salva_portafoglio("condiviso.json", condiviso)
    _scrivi(progetto, "note/condiviso.md", "\n".join(
        [i for i, _a in condiviso[:3]] + [condiviso[6][0], _isin_finto(901), _isin_finto(902)])
        + "\n")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione, simula=True)
    assert rifiuto.value.codice == pr.ESITO_PORTAFOGLIO
    assert "note/condiviso.md: 4 dei 6 ISIN del file" in " ".join(str(rifiuto.value).split())
    _nessun_valore(str(rifiuto.value), condiviso)
    (progetto / "note/condiviso.md").unlink()

    # un portafoglio di due ETF non si riconosce da un gruppo: non si confronta
    for nome in ("ultimo_portafoglio.json", "dimostrativo caricato.json",
                 "dimostrativo ampliato.json", "dimostrativo ridotto.json", "misto.json",
                 "condiviso.json"):
        (_locale_finta() / "ETFPortfolioAnalyzer" / "portfolios" / nome).unlink()
    piccolo = PORTAFOGLIO_FINTO[:2]
    _salva_portafoglio("piccolo.json", piccolo)
    _scrivi(progetto, "note/piccolo.md",
            "\n".join(f"{i} {a:.2f}".replace(".", ",") for i, a in piccolo) + "\n")
    esito = _prepara(progetto, destinazione)
    assert esito.portafogli_letti == 1 and esito.portafogli_confrontati == 0
    assert (destinazione / "note/piccolo.md").is_file()
    riepilogo = " ".join(pr.testo_riepilogo(esito).split())
    assert "Portafogli salvati su questo PC: nessuno da confrontare (non contano quelli " \
           "con meno di 4 ETF fuori dal portafoglio dimostrativo)." in riepilogo
    assert "nessuno trovato" not in riepilogo


def test_nessuna_lettura_se_la_cartella_dei_dati_non_c_e(progetto, tmp_path, monkeypatch):
    locale = _locale_finta()
    letti: list[str] = []
    originale = Path.read_bytes

    def read_bytes_che_annota(percorso):
        letti.append(str(percorso))
        return originale(percorso)

    monkeypatch.setattr(Path, "read_bytes", read_bytes_che_annota)
    assert pr.cartelle_dei_portafogli() == []
    assert pr.leggi_portafogli_salvati() == ([], 0)
    esito = _prepara(progetto, tmp_path / "pubblico", simula=True)
    assert esito.portafogli_letti == 0 and esito.portafogli_confrontati == 0
    assert not any(str(locale) in f for f in letti)
    assert not locale.exists()                           # nessuna cartella creata
    # il riepilogo non fa credere che il portafoglio sia stato controllato
    riepilogo = " ".join(pr.testo_riepilogo(esito).split())
    assert "Portafogli salvati su questo PC: nessuno trovato, quindi nessun confronto. Se il " \
           "tuo portafoglio è salvato su un altro PC, prepara la cartella da quel PC." \
           in riepilogo
    assert "nessuno da confrontare" not in riepilogo
    # una cartella dei dati senza portafogli, o con file che non lo sono
    (locale / "ETFPortfolioAnalyzer" / "portfolios").mkdir(parents=True)
    (locale / "ETFPortfolioAnalyzer" / "portfolios" / "rotto.json").write_text("{", "utf-8")
    (locale / "ETFPortfolioAnalyzer" / "portfolios" / "altro.json").write_text("[1, 2]", "utf-8")
    (locale / "ETFPortfolioAnalyzer" / "portfolios" / "note.txt").write_text("x", "utf-8")
    assert pr.leggi_portafogli_salvati() == ([], 1)
    # senza LOCALAPPDATA non si cerca da nessuna parte
    monkeypatch.delenv("LOCALAPPDATA")
    assert pr.cartelle_dei_portafogli() == [] and pr.leggi_portafogli_salvati() == ([], 0)


def test_anche_la_cartella_dei_dati_scelta_con_etfpa_data_dir(progetto, tmp_path, monkeypatch):
    """Nel programma ETFPA_DATA_DIR ha la precedenza sulla cartella dei dati solita: anche
    lì si cercano i portafogli salvati, per primi, e la stessa cartella si legge una
    volta sola."""
    scelta = Path(os.environ["ETFPA_DATA_DIR"])
    assert scelta == tmp_path / "dati finti"             # mai quella della batteria
    (scelta / "portfolios").mkdir(parents=True)
    (scelta / "portfolios" / "mio.json").write_text(json.dumps({"positions": [
        {"isin": i, "amount": a} for i, a in PORTAFOGLIO_FINTO]}), encoding="utf-8")
    _salva_portafoglio("classico.json", PORTAFOGLIO_FINTO[:2])
    classica = _locale_finta() / "ETFPortfolioAnalyzer" / "portfolios"
    assert pr.cartelle_dei_portafogli() == [scelta / "portfolios", classica]
    esito = _prepara(progetto, tmp_path / "pubblico", simula=True)
    assert esito.portafogli_letti == 2 and esito.portafogli_confrontati == 1
    _scrivi(progetto, "note/esempio.md", "\n".join(ISIN_FINTI[:4]) + "\n")
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, tmp_path / "pubblico", simula=True)
    assert rifiuto.value.codice == pr.ESITO_PORTAFOGLIO
    # ETFPA_DATA_DIR uguale alla cartella classica: letta una volta sola
    monkeypatch.setenv("ETFPA_DATA_DIR", str(_locale_finta() / "ETFPortfolioAnalyzer"))
    assert pr.cartelle_dei_portafogli() == [classica]
    assert pr.leggi_portafogli_salvati()[1] == 1


def test_le_impronte_restano_in_memoria_e_non_si_mostrano():
    dati = {"positions": [{"isin": i.lower() + " ", "amount": a} for i, a in PORTAFOGLIO_FINTO]
            + [{"isin": "non è un ISIN", "amount": 5.0}, {"isin": ISIN_FINTI[0], "amount": 3.0},
               "riga sbagliata"]}
    impronta = pr.impronta_del_portafoglio(dati)
    assert impronta.isin == frozenset(ISIN_FINTI)
    # importi in centesimi; quelli sotto i 10 euro non contano
    assert impronta.importi == frozenset(round(a * 100) for _i, a in PORTAFOGLIO_FINTO)
    assert repr(impronta) == "ImprontaPortafoglio(6 ETF, 6 importi)"
    _nessun_valore(repr(impronta) + str(impronta))
    assert pr.impronta_del_portafoglio({"name": "x"}) is None
    assert pr.impronta_del_portafoglio([1, 2]) is None
    # i modi in cui si scrive un importo
    for scritto, centesimi in (("1234", 123400), ("1234.5", 123450), ("1234,50", 123450),
                               ("1.234", 123400), ("1.234,50", 123450), ("1,234.50", 123450),
                               ("1 234,50", 123450), ("1'234.50", 123450),
                               ("1.234.567,89", 123456789)):
        assert list(pr._importi_nel_testo(f"importo: {scritto} EUR", frozenset({centesimi}))) \
            == [(9, centesimi)], scritto
    # le cifre dentro numeri più lunghi o con più decimali non sono importi
    for testo in ("12345.678", "x1234.50", "1234.50.1", "v1.234,50", "ID12345000"):
        assert list(pr._importi_nel_testo(testo, frozenset({123450, 123400}))) == [], testo


# ---------------------------------------------------------------------------
# Il nome utente di GitHub: nella copia al posto del segnaposto, mai nel progetto
# ---------------------------------------------------------------------------

# un documento con il segnaposto, con BOM e fine riga di Windows: la copia deve
# cambiare soltanto il segnaposto
POLITICA = "POLITICA.md"
TESTO_POLITICA = ("﻿# Ruoli\r\n\r\n* [" + SEGNAPOSTO + "](https://github.com/" + SEGNAPOSTO
                  + "), unico maintainer.\r\n").encode("utf-8")


def _con_il_nome(nome: str) -> bytes:
    return TESTO_POLITICA.replace(SEGNAPOSTO.encode("ascii"), nome.encode("ascii"))


@pytest.fixture
def progetto_con_segnaposto(progetto) -> Path:
    _scrivi(progetto, POLITICA, TESTO_POLITICA)
    return progetto


def test_il_segnaposto_e_scritto_a_pezzi_dove_serve():
    assert pr.SEGNAPOSTO_UTENTE == SEGNAPOSTO
    # lo strumento e questo test non contengono il segnaposto per intero: nella copia
    # pubblicata, dove ogni segnaposto diventa il nome utente, restano identici
    for relativo in ("tools/prepara_repository.py", "tests/unit/" + Path(__file__).name,
                     "tests/unit/test_kit_distribuzione.py"):
        assert SEGNAPOSTO.encode("ascii") not in (RADICE / relativo).read_bytes(), relativo


def test_il_segnaposto_compare_solo_nella_politica_di_firma(pubblici):
    """Nel progetto il segnaposto c'è (e resta) solo in CODE_SIGNING_POLICY.md; nella
    copia pubblicata non c'è più da nessuna parte."""
    assert set(pr.file_con_segnaposto(RADICE, pubblici)) <= {"CODE_SIGNING_POLICY.md"}


@pytest.mark.parametrize("nome, valido", [
    ("esempio-utente", True), ("a", True), ("A1b2", True), ("x" * 39, True),
    ("x" * 40, False), ("", False), ("-esempio", False), ("esempio-", False),
    ("doppio--trattino", False), ("con_trattino_basso", False), ("con spazio", False),
    ("àccento", False), ("punto.nome", False), (SEGNAPOSTO, False), (None, False),
])
def test_forma_del_nome_utente(nome, valido):
    assert pr.nome_utente_valido(nome) is valido


def test_il_nome_utente_si_puo_scrivere_come_viene():
    for scritto in ("esempio-utente", "  @esempio-utente ", '"esempio-utente"',
                    "https://github.com/esempio-utente", "github.com/esempio-utente/"):
        assert pr.pulisci_nome_utente(scritto) == "esempio-utente", scritto


def test_il_nome_utente_va_nella_copia_e_mai_nel_progetto(progetto_con_segnaposto, tmp_path):
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "pubblico"
    esito = _prepara(progetto, destinazione, utente="esempio-utente")

    assert esito.con_segnaposto == [POLITICA] and esito.utente_github == "esempio-utente"
    assert (destinazione / POLITICA).read_bytes() == _con_il_nome("esempio-utente")
    assert (progetto / POLITICA).read_bytes() == TESTO_POLITICA         # il progetto non cambia
    # tutto il resto è copiato byte per byte
    for relativo in PUBBLICI_DI_PROVA:
        assert (destinazione / relativo).read_bytes() == (progetto / relativo).read_bytes()
    # il promemoria ricorda il contenuto scritto, cioè quello con il nome utente
    promemoria = json.loads((destinazione / pr.NOME_PROMEMORIA).read_text(encoding="utf-8"))
    assert promemoria["utente_github"] == "esempio-utente"
    assert promemoria["con_il_nome_utente"] == [POLITICA]
    assert promemoria["file"][POLITICA] == hashlib.sha256(_con_il_nome("esempio-utente")).hexdigest()

    testo = " ".join(pr.testo_riepilogo(esito).split())
    assert "Nome utente di GitHub: esempio-utente. È scritto al posto di " + SEGNAPOSTO in testo
    assert "solo nella cartella del repository, non nel progetto, in: " + POLITICA in testo


def test_lo_specchio_confronta_il_contenuto_dopo_la_sostituzione(progetto_con_segnaposto,
                                                                 tmp_path):
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "pubblico"
    _prepara(progetto, destinazione, utente="esempio-utente")
    prima = (destinazione / POLITICA).stat().st_mtime_ns
    esito = _prepara(progetto, destinazione, utente="esempio-utente")
    # il file con il nome utente è già giusto: non è «cambiato» né «cambiato a mano»
    assert esito.cambiamenti == 0 and esito.messi_da_parte == []
    assert esito.uguali == len(PUBBLICI_DI_PROVA) + 1
    assert (destinazione / POLITICA).stat().st_mtime_ns == prima


def test_un_file_gia_giusto_non_viene_messo_da_parte(progetto_con_segnaposto, tmp_path):
    # per esempio il repository scaricato su un altro PC: il file ha già il nome utente
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "scaricato"
    _scrivi(destinazione, ".git/HEAD", "ref: refs/heads/main\n")
    _scrivi(destinazione, POLITICA, _con_il_nome("esempio-utente"))
    esito = _prepara(progetto, destinazione, utente="esempio-utente")
    assert POLITICA not in esito.cambiati and esito.messi_da_parte == []


def test_una_modifica_a_mano_della_copia_viene_messa_da_parte(progetto_con_segnaposto,
                                                              tmp_path):
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "pubblico"
    _prepara(progetto, destinazione, utente="esempio-utente")
    _scrivi(destinazione, POLITICA, "riscritto a mano nel repository\n")
    adesso = datetime(2026, 12, 7, 18, 0, 0)

    prova = _prepara(progetto, destinazione, utente="esempio-utente", simula=True,
                     adesso=adesso)
    assert prova.cambiati == [POLITICA] and prova.messi_da_parte == [POLITICA]
    assert "Verrebbe scritto al posto di" in pr.testo_riepilogo(prova)
    assert (destinazione / POLITICA).read_bytes() == b"riscritto a mano nel repository\n"

    esito = _prepara(progetto, destinazione, utente="esempio-utente", adesso=adesso)
    assert esito.messi_da_parte == [POLITICA]
    salvato = tmp_path / "pubblico_file_messi_da_parte" / "2026-12-07_180000" / POLITICA
    assert salvato.read_bytes() == b"riscritto a mano nel repository\n"
    assert (destinazione / POLITICA).read_bytes() == _con_il_nome("esempio-utente")


def test_cambiare_il_nome_utente_aggiorna_la_copia(progetto_con_segnaposto, tmp_path):
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "pubblico"
    _prepara(progetto, destinazione, utente="primo-nome")
    esito = _prepara(progetto, destinazione, utente="secondo-nome")
    # il file era stato scritto dallo strumento: si aggiorna, nulla da mettere da parte
    assert esito.cambiati == [POLITICA] and esito.messi_da_parte == []
    assert (destinazione / POLITICA).read_bytes() == _con_il_nome("secondo-nome")


def test_senza_nome_utente_non_si_pubblica_nulla(progetto_con_segnaposto, tmp_path, capsys):
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "pubblico"
    for simula in (False, True):
        with pytest.raises(pr.Rifiuto) as rifiuto:
            _prepara(progetto, destinazione, simula=simula)
        assert rifiuto.value.codice == pr.ESITO_UTENTE == 7
        messaggio = str(rifiuto.value)
        assert SEGNAPOSTO in messaggio and POLITICA in messaggio
        assert "PREPARA_REPOSITORY.bat" in messaggio and "--utente" in messaggio
        assert "Non è stato copiato nulla" in messaggio
        # la frase citata dalle guide per chi pubblica sta tutta su una riga
        assert any("il nome utente non è stato indicato" in riga
                   for riga in messaggio.splitlines())
    assert not destinazione.exists()

    # da riga di comando, senza --utente
    assert pr.main([str(destinazione), "--origine", str(progetto)]) == pr.ESITO_UTENTE
    assert "NON FATTO." in capsys.readouterr().err
    assert not destinazione.exists()
    # un nome scritto male è rifiutato allo stesso modo, prima di guardare i file
    assert pr.main([str(destinazione), "--utente", "doppio--trattino",
                    "--origine", str(progetto)]) == pr.ESITO_UTENTE
    assert "non è un nome utente di GitHub valido" in capsys.readouterr().err
    with pytest.raises(pr.Rifiuto) as rifiuto:
        _prepara(progetto, destinazione, utente="-sbagliato")
    assert rifiuto.value.codice == pr.ESITO_UTENTE
    assert not destinazione.exists()
    # senza segnaposto nei file il nome utente non serve
    (progetto / POLITICA).unlink()
    assert _prepara(progetto, destinazione).con_segnaposto == []


@pytest.mark.parametrize("nome, quale", [(UTENTE_FINTO.upper(), "utenti"),
                                         (COMPUTER_FINTO.lower(), "computer")])
def test_nome_utente_uguale_a_un_nome_del_pc(progetto_con_segnaposto, tmp_path, capsys,
                                             monkeypatch, nome, quale):
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "pubblico"
    assert pr.nome_uguale_al_pc(nome, AMBIENTE_FINTO) == quale
    assert pr.nome_uguale_al_pc("altro-nome", AMBIENTE_FINTO) == ""

    with pytest.raises(pr.Rifiuto) as rifiuto:
        pr.prepara(progetto, destinazione, ambiente=AMBIENTE_FINTO, utente=nome)
    assert rifiuto.value.codice == pr.ESITO_NOME_DEL_PC == 8
    messaggio = str(rifiuto.value)
    assert "è uguale al nome" in messaggio and "--conferma-nome-uguale" in messaggio
    assert "Non è un errore" in messaggio
    assert not destinazione.exists()

    # confermato: si pubblica. Il controllo dei dati personali guarda i file del progetto
    # (con il segnaposto), quindi non scambia il nome scelto per un dato del PC
    esito = pr.prepara(progetto, destinazione, ambiente=AMBIENTE_FINTO, utente=nome,
                       nome_uguale_confermato=True)
    assert esito.nome_uguale_al_pc == quale
    assert (destinazione / POLITICA).read_bytes() == _con_il_nome(nome)
    assert "lo hai confermato tu" in pr.testo_riepilogo(esito)

    # da riga di comando: rifiuto con il motivo, oppure l'opzione esplicita
    monkeypatch.setattr(pr, "ambiente_del_pc", lambda: dict(AMBIENTE_FINTO))
    altra = tmp_path / "altra"
    assert pr.main([str(altra), "--utente", nome, "--origine", str(progetto)]) \
        == pr.ESITO_NOME_DEL_PC
    assert "--conferma-nome-uguale" in capsys.readouterr().err
    assert not altra.exists()
    assert pr.main([str(altra), "--utente", nome, "--conferma-nome-uguale",
                    "--origine", str(progetto)]) == 0
    assert (altra / POLITICA).read_bytes() == _con_il_nome(nome)


# ---------------------------------------------------------------------------
# Le domande di PREPARA_REPOSITORY.bat (--chiedi)
# ---------------------------------------------------------------------------

class _Risposte:
    """Al posto della tastiera: risponde in ordine e ricorda le domande ricevute."""

    def __init__(self, *risposte: str):
        self.risposte = list(risposte)
        self.domande: list[str] = []

    def __call__(self, domanda: str = "") -> str:
        self.domande.append(domanda)
        if not self.risposte:
            raise EOFError
        return self.risposte.pop(0)


def _chiedi(progetto: Path, risposte: _Risposte, *opzioni: str) -> int:
    return pr.main(["--chiedi", "--origine", str(progetto), *opzioni], risposte)


def test_chiedi_la_prima_volta_chiede_la_cartella_e_la_conferma(progetto, tmp_path, capsys):
    destinazione = tmp_path / "scelta"
    risposte = _Risposte(f'  "{destinazione}"  ', "s")
    assert _chiedi(progetto, risposte) == 0
    assert len(risposte.domande) == 2 and "Procedo con la copia?" in risposte.domande[1]
    assert _tutti_i_file(destinazione) == sorted(PUBBLICI_DI_PROVA + [pr.NOME_PROMEMORIA])
    assert pr.leggi_cartella_ricordata() == destinazione
    uscita = capsys.readouterr().out
    assert "FUORI dalla cartella del progetto" in uscita
    assert uscita.index("ANTEPRIMA") < uscita.index("CARTELLA DEL REPOSITORY PRONTA")


def test_chiedi_le_volte_successive(progetto, tmp_path, capsys):
    destinazione = tmp_path / "scelta"
    assert _chiedi(progetto, _Risposte(str(destinazione), "sì")) == 0
    capsys.readouterr()

    # niente di cambiato: nessuna domanda
    nessuna = _Risposte()
    assert _chiedi(progetto, nessuna) == 0
    assert nessuna.domande == []
    uscita = capsys.readouterr().out
    assert "CARTELLA DEL REPOSITORY PRONTA" in uscita and "Nessuna differenza" in uscita
    assert "--cambia-cartella" in uscita

    # un cambiamento, e la risposta è no: non si scrive nulla
    _scrivi(progetto, "LEGGIMI.md", "# cambiato\n")
    assert _chiedi(progetto, _Risposte("n")) == pr.ESITO_ANNULLATO
    assert (destinazione / "LEGGIMI.md").read_bytes() == b"# Progetto di prova\n"
    assert "Non è stato scritto nulla" in capsys.readouterr().out

    assert _chiedi(progetto, _Risposte("S")) == 0
    assert (destinazione / "LEGGIMI.md").read_bytes() == b"# cambiato\n"


def test_chiedi_una_scelta_annullata_non_viene_ricordata(progetto, tmp_path):
    destinazione = tmp_path / "scelta"
    assert _chiedi(progetto, _Risposte(str(destinazione), "no")) == pr.ESITO_ANNULLATO
    assert not destinazione.exists()
    assert pr.leggi_cartella_ricordata() is None


def test_chiedi_con_simula_non_scrive_e_non_ricorda(progetto, tmp_path, capsys):
    destinazione = tmp_path / "scelta"
    assert _chiedi(progetto, _Risposte(str(destinazione)), "--simula") == 0
    assert not destinazione.exists()
    assert pr.leggi_cartella_ricordata() is None
    assert not (tmp_path / "memoria").exists()
    assert "SIMULAZIONE: non è stato scritto nulla" in capsys.readouterr().out


def test_chiedi_rifiuta_una_cartella_dentro_il_progetto_e_richiede(progetto, tmp_path, capsys):
    destinazione = tmp_path / "scelta"
    risposte = _Risposte(str(progetto), str(progetto / "pubblico"), str(destinazione), "s")
    assert _chiedi(progetto, risposte) == 0
    assert len(risposte.domande) == 4
    assert "non può essere la cartella del progetto" in capsys.readouterr().out
    assert not (progetto / "pubblico").exists()
    assert pr.leggi_cartella_ricordata() == destinazione


def test_chiedi_se_la_cartella_ricordata_non_c_e_piu(progetto, tmp_path, capsys):
    sparita = tmp_path / "spostata_altrove"
    pr.ricorda_cartella(sparita)
    # Invio = la proposta, che è la cartella usata l'ultima volta
    assert _chiedi(progetto, _Risposte("", "s")) == 0
    assert "non c'è più" in capsys.readouterr().out
    assert (sparita / "LEGGIMI.md").is_file()


def test_chiedi_cambia_cartella(progetto, tmp_path):
    prima, seconda = tmp_path / "prima", tmp_path / "seconda"
    assert _chiedi(progetto, _Risposte(str(prima), "s")) == 0
    assert _chiedi(progetto, _Risposte(str(seconda), "s"), "--cambia-cartella") == 0
    assert (seconda / "LEGGIMI.md").is_file()
    assert pr.leggi_cartella_ricordata() == seconda


def test_chiedi_senza_risposta_dalla_tastiera(progetto, tmp_path, capsys):
    assert _chiedi(progetto, _Risposte()) == 1
    assert "NON FATTO" in capsys.readouterr().err
    assert pr.leggi_cartella_ricordata() is None


def test_riga_di_comando_senza_domande(progetto, tmp_path, capsys):
    destinazione = tmp_path / "pubblico"
    assert pr.main(["--elenco", "--origine", str(progetto)]) == 0
    assert capsys.readouterr().out.split() == PUBBLICI_DI_PROVA

    assert pr.main([str(destinazione), "--simula", "--origine", str(progetto)]) == 0
    assert not destinazione.exists()
    assert pr.main([str(destinazione), "--origine", str(progetto)]) == 0
    assert (destinazione / "LEGGIMI.md").is_file()
    assert not (tmp_path / "memoria").exists()           # senza --chiedi non ricorda nulla
    capsys.readouterr()

    # i rifiuti: messaggio su stderr e codice di uscita che dice il motivo
    assert pr.main([str(progetto / "pubblico"), "--origine", str(progetto)]) \
        == pr.ESITO_DESTINAZIONE
    assert "NON FATTO" in capsys.readouterr().err
    _scrivi(progetto, "note/appunti.txt", "scrivi a " + POSTA_FINTA + "\n")
    assert pr.main([str(tmp_path / "altro"), "--origine", str(progetto)]) == pr.ESITO_TRACCE
    errore = capsys.readouterr().err
    assert "NON FATTO" in errore and "note/appunti.txt, riga 1" in errore
    assert not (tmp_path / "altro").exists()


def test_la_cartella_ricordata_sta_fuori_dal_progetto(monkeypatch, tmp_path):
    monkeypatch.delenv("ETFPA_MEMORIA_REPOSITORY")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "locale"))
    assert pr.cartella_della_memoria() == tmp_path / "locale" / "ETFPortfolioAnalyzer-repository"
    assert pr.leggi_cartella_ricordata() is None
    assert pr.leggi_utente_ricordato() is None
    pr.ricorda_utente("esempio-utente")
    assert (tmp_path / "locale" / "ETFPortfolioAnalyzer-repository" / "utente_github.txt") \
        .read_text(encoding="utf-8") == "esempio-utente\n"


def test_la_cartella_proposta_e_la_cartella_documenti_vera(progetto, tmp_path, capsys,
                                                         monkeypatch):
    # Windows indica la cartella Documenti anche quando è stata spostata (OneDrive)
    if os.name == "nt":
        da_windows = pr._documenti_da_windows()
        assert da_windows is not None and da_windows.is_absolute()
        assert CARTELLA_DOCUMENTI_VERA() == da_windows
    monkeypatch.setattr(pr, "_documenti_da_windows", lambda: None)
    assert CARTELLA_DOCUMENTI_VERA() == Path.home() / "Documents"   # il ripiego

    spostata = tmp_path / "OneDrive" / "Documenti spostati"
    monkeypatch.setattr(pr, "cartella_documenti", lambda: spostata)
    assert _chiedi(progetto, _Risposte("", "s")) == 0               # Invio = la proposta
    attesa = spostata / "GitHub" / pr.NOME_CONSIGLIATO
    assert (attesa / "LEGGIMI.md").is_file()
    assert pr.leggi_cartella_ricordata() == attesa
    assert f"Proposta: {attesa}" in capsys.readouterr().out         # il percorso completo


def test_chiedi_il_nome_utente_la_prima_volta_e_poi_ricordarlo(progetto_con_segnaposto,
                                                                tmp_path, capsys):
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "scelta"
    # cartella, poi nome utente (con la @ davanti, come lo si vede sul sito), poi conferma
    risposte = _Risposte(str(destinazione), "@esempio-utente", "s")
    assert _chiedi(progetto, risposte) == 0
    assert risposte.domande[1].strip() == "Nome utente di GitHub:"
    assert (destinazione / POLITICA).read_bytes() == _con_il_nome("esempio-utente")
    assert pr.leggi_utente_ricordato() == "esempio-utente"
    uscita = capsys.readouterr().out
    assert uscita.index("Il tuo nome utente di GitHub") < uscita.index("ANTEPRIMA")
    assert "Verrebbe scritto al posto di " + SEGNAPOSTO in uscita

    # le volte successive non lo chiede più, e lo dice
    nessuna = _Risposte()
    assert _chiedi(progetto, nessuna) == 0 and nessuna.domande == []
    uscita = capsys.readouterr().out
    assert "Nome utente di GitHub: esempio-utente" in uscita and "--cambia-utente" in uscita


def test_chiedi_un_nome_utente_scritto_male_viene_richiesto(progetto_con_segnaposto,
                                                            tmp_path, capsys):
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "scelta"
    risposte = _Risposte(str(destinazione), "", "-sbagliato", "nome con spazi",
                         "https://github.com/esempio-utente", "s")
    assert _chiedi(progetto, risposte) == 0
    assert len(risposte.domande) == 6
    uscita = capsys.readouterr().out
    assert "Serve il nome utente di GitHub" in uscita
    assert uscita.count("non è un nome utente di GitHub valido") == 2
    assert "da 1 a 39 caratteri" in uscita
    assert pr.leggi_utente_ricordato() == "esempio-utente"


def test_chiedi_un_nome_utente_uguale_al_pc_chiede_conferma(progetto_con_segnaposto, tmp_path,
                                                            capsys, monkeypatch):
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "scelta"
    monkeypatch.setattr(pr, "ambiente_del_pc", lambda: dict(AMBIENTE_FINTO))
    # prima risponde di no e ne sceglie un altro...
    risposte = _Risposte(str(destinazione), UTENTE_FINTO.capitalize(), "n", "altro-nome", "s")
    assert _chiedi(progetto, risposte) == 0
    assert "Usi lo stesso" in risposte.domande[2]
    uscita = capsys.readouterr().out
    assert "ATTENZIONE: «" + UTENTE_FINTO.capitalize() + "» è uguale al nome dell'account di " \
        "Windows" in uscita
    assert (destinazione / POLITICA).read_bytes() == _con_il_nome("altro-nome")

    # ...poi lo cambia e conferma: è una sua scelta, non un rifiuto
    risposte = _Risposte(UTENTE_FINTO, "s", "s")
    assert _chiedi(progetto, risposte, "--cambia-utente") == 0
    assert len(risposte.domande) == 3
    assert "Premi Invio per tenere «altro-nome»" in risposte.domande[0]
    assert (destinazione / POLITICA).read_bytes() == _con_il_nome(UTENTE_FINTO)
    assert pr.leggi_utente_ricordato() == UTENTE_FINTO
    assert "lo hai confermato tu" in capsys.readouterr().out
    # ricordato dopo la conferma: le volte successive non lo richiede
    assert _chiedi(progetto, _Risposte()) == 0


def test_chiedi_cambia_utente_e_utente_da_riga_di_comando(progetto_con_segnaposto, tmp_path):
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "scelta"
    assert _chiedi(progetto, _Risposte(str(destinazione), "primo-nome", "s")) == 0
    # --cambia-utente: Invio tiene il nome di prima
    risposte = _Risposte("")
    assert _chiedi(progetto, risposte, "--cambia-utente") == 0
    assert pr.leggi_utente_ricordato() == "primo-nome"
    # --utente NOME: nessuna domanda sul nome, che viene usato e ricordato
    risposte = _Risposte("s")
    assert _chiedi(progetto, risposte, "--utente", "secondo-nome") == 0
    assert len(risposte.domande) == 1 and "Procedo" in risposte.domande[0]
    assert (destinazione / POLITICA).read_bytes() == _con_il_nome("secondo-nome")
    assert pr.leggi_utente_ricordato() == "secondo-nome"


def test_chiedi_nome_utente_non_ricordato_se_annullato_o_simulato(progetto_con_segnaposto,
                                                                   tmp_path):
    progetto, destinazione = progetto_con_segnaposto, tmp_path / "scelta"
    assert _chiedi(progetto, _Risposte(str(destinazione), "esempio-utente", "no")) \
        == pr.ESITO_ANNULLATO
    assert pr.leggi_utente_ricordato() is None and not destinazione.exists()
    assert _chiedi(progetto, _Risposte(str(destinazione), "esempio-utente"), "--simula") == 0
    assert pr.leggi_utente_ricordato() is None and not destinazione.exists()
    # un nome ricordato ma scritto male (file cambiato a mano) non vale: si richiede
    pr.ricorda_utente("nome sbagliato")
    assert pr.leggi_utente_ricordato() is None


# ---------------------------------------------------------------------------
# I file del repository: .gitattributes, PREPARA_REPOSITORY.bat
# ---------------------------------------------------------------------------

def test_gitattributes_vieta_la_conversione_dei_fine_riga():
    dati = (RADICE / ".gitattributes").read_bytes()
    assert b"\r" not in dati and not dati.startswith(b"\xef\xbb\xbf")
    regole = [r for r in dati.decode("utf-8").splitlines() if r.strip() and not r.startswith("#")]
    assert regole == ["* -text"]


def test_prepara_repository_bat():
    dati = (RADICE / "PREPARA_REPOSITORY.bat").read_bytes()
    dati.decode("ascii")                                 # solo ASCII: vale in ogni console
    assert b"\n" in dati and dati.count(b"\r\n") == dati.count(b"\n")
    testo = dati.decode("ascii")
    assert testo.startswith("@echo off")
    for atteso in ('cd /d "%~dp0"', 'set "PYTHONDONTWRITEBYTECODE=1"',
                   "tools\\prepara_repository.py --chiedi %*", "https://www.python.org/downloads/",
                   "py -3", "pause", "exit /b %ESITO%",
                   # le opzioni e i codici di uscita sono spiegati a chi apre il file
                   "--cambia-cartella", "--cambia-utente", "--utente NOME", "utente_github.txt",
                   "7 nome utente di GitHub", "8 nome utente di GitHub uguale",
                   "dati dei portafogli salvati su questo PC",
                   "9 dati di un portafoglio salvato su questo PC"):
        assert atteso in " ".join(testo.replace("REM ", "").split()), atteso
    assert not re.search(r"[A-Za-z]:\\", testo)          # nessun percorso di un PC
    # i codici di uscita scritti nel .bat sono quelli dello strumento
    for nome in ("ESITO_DESTINAZIONE", "ESITO_TRACCE", "ESITO_ESTRANEI", "ESITO_FILE_GRANDE",
                 "ESITO_ANNULLATO", "ESITO_UTENTE", "ESITO_NOME_DEL_PC", "ESITO_PORTAFOGLIO"):
        assert f" {getattr(pr, nome)} " in testo.replace(";", " "), nome


@pytest.mark.skipif(sys.platform != "win32", reason="i file .bat si eseguono solo su Windows")
def test_prepara_repository_bat_eseguito_davvero(progetto, tmp_path):
    destinazione = tmp_path / "pubblico"
    destinazione.mkdir()
    pr.ricorda_cartella(destinazione)                    # come dopo una prima preparazione
    _scrivi(progetto, POLITICA, TESTO_POLITICA)          # un file con il segnaposto
    ambiente = dict(os.environ, ETFPA_PYTHON=sys.executable,
                    ETFPA_MEMORIA_REPOSITORY=str(tmp_path / "memoria"))
    bat = RADICE / "PREPARA_REPOSITORY.bat"
    compilati = sorted(RADICE.glob("tools/__pycache__/*"))
    comando = (f'cmd /c ""{bat}" --simula --utente esempio-utente '
               f'--origine "{progetto}""')
    esito = subprocess.run(comando, env=ambiente, cwd=str(tmp_path), stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=300)
    uscita = esito.stdout.decode("utf-8", errors="replace")
    assert esito.returncode == 0, uscita + esito.stderr.decode("utf-8", errors="replace")
    assert "SIMULAZIONE: non è stato scritto nulla" in uscita
    assert "verrebbero copiati 7 file" in uscita
    assert "Nome utente di GitHub: esempio-utente. Verrebbe scritto" in uscita
    assert _tutti_i_file(destinazione) == []
    assert pr.leggi_utente_ricordato() is None           # la simulazione non ricorda nulla
    # il comando non lascia file di lavoro di Python nel progetto
    assert sorted(RADICE.glob("tools/__pycache__/*")) == compilati


# ---------------------------------------------------------------------------
# I documenti pubblici
# ---------------------------------------------------------------------------

def _leggi(relativo: str) -> str:
    return (RADICE / relativo).read_text(encoding="utf-8")


def _ancore(testo: str) -> set[str]:
    """Le ancore che GitHub crea per i titoli di un documento Markdown."""
    ancore = set()
    for riga in testo.splitlines():
        titolo = re.match(r"#{1,6}\s+(.*)", riga)
        if titolo:
            pulito = re.sub(r"[^\w\- ]", "", titolo.group(1).strip().lower())
            ancore.add(pulito.replace(" ", "-"))
    return ancore


DOCUMENTI = ["README.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md",
             "docs/COME_FUNZIONA.md", "docs/LIMITAZIONI.md", "docs/ROBOTS_REPORT.md"]

# decisione F2 (l'aiuto dell'intelligenza artificiale) e F3 (pull request spente): le
# frasi esatte che i documenti pubblici usano, senza parafrasi
FRASE_IA_EN = ("This program is developed with the help of an artificial intelligence (AI) "
               "assistant. Every version is tested by the author and by the automated tests "
               "before it is published.")
FRASE_IA_IT = ("Questo programma è sviluppato con l'aiuto di un assistente di intelligenza "
               "artificiale (IA). Ogni versione è provata dall'autore e dai test automatici "
               "prima di essere pubblicata.")
FRASE_PR_EN = ("Pull requests are turned off: this repository is a copy of the project folder, "
               "so changes are never merged on GitHub. To propose a change, open an issue (you "
               "may attach a patch). Useful changes are brought into the project and published "
               "with the next version.")
FRASE_PR_IT = ("Le pull request sono disattivate: questo repository è una copia della cartella "
               "del progetto, quindi le modifiche non vengono mai unite su GitHub. Per proporre "
               "una modifica apri una segnalazione (issue), allegando se vuoi una patch. Le "
               "modifiche utili vengono riportate nel progetto e pubblicate con la versione "
               "successiva.")


@pytest.mark.parametrize("documento", DOCUMENTI)
def test_i_collegamenti_dei_documenti_pubblici_portano_a_file_pubblici(documento):
    testo = _leggi(documento)
    for collegamento in re.findall(r"\]\(([^)\s]+)\)", testo):
        if collegamento.startswith(("http://", "https://", "../../")):
            continue                                     # web, e pagine di GitHub (Releases, Issues)
        percorso, _, ancora = collegamento.partition("#")
        bersaglio = RADICE / documento
        if percorso:
            bersaglio = Path(os.path.normpath((RADICE / documento).parent / percorso))
            relativo = bersaglio.relative_to(RADICE).as_posix()
            assert bersaglio.exists(), f"{documento}: {collegamento} non esiste"
            assert not REGOLE.esclude(relativo, bersaglio.is_dir()), \
                f"{documento}: {collegamento} non è nel repository pubblico"
        if ancora and bersaglio.suffix == ".md":
            assert ancora in _ancore(bersaglio.read_text(encoding="utf-8")), \
                f"{documento}: manca il titolo per {collegamento}"
    # anche i file soltanto nominati: dei documenti in docs sono pubblici solo quattro
    for nominato in re.findall(r"docs/[A-Za-z0-9_\-]+\.(?:md|txt|csv|json|pdf)", testo):
        assert not REGOLE.esclude(nominato), f"{documento} nomina {nominato}, che resta sul PC"
    for vietato in ("FIRMA_E_STORE", "distribuzione/guida", "distribuzione/store",
                    "CONSEGNA_", "AVVIA_PROGRAMMA"):
        assert vietato not in testo, f"{documento}: {vietato}"


def test_readme_pagina_iniziale_pubblica():
    testo = _leggi("README.md")
    # prima l'inglese, poi l'italiano, poi chi sviluppa
    inglese = testo.index("## Download and install")
    italiano = testo.index("## Italiano")
    sviluppo = testo.index("## Per chi sviluppa")
    assert inglese < italiano < sviluppo
    for atteso in ("(LICENSE)", "(PRIVACY.md)", "(CODE_SIGNING_POLICY.md)",
                   "(THIRD_PARTY_NOTICES.txt)", "(CHANGELOG.md)", "(CONTRIBUTING.md)",
                   "(SECURITY.md)", "(../../releases/latest)", "(docs/LIMITAZIONI.md)"):
        assert atteso in testo, atteso
    for parte, attesi in (                               # senza badare agli a capo
            (testo[:italiano], ("What it does not do", "Privacy", "Licence",
                                "[Code signing policy](CODE_SIGNING_POLICY.md)",
                                "English, Italian, French, German and Spanish",
                                "It is not financial advice", "trademarks",
                                "not affiliated", "NO WARRANTY", "SmartScreen",
                                "does not update itself")),
            (testo[italiano:sviluppo], ("Che cosa non fa", "Privacy", "Licenza",
                                        "[Code signing policy](CODE_SIGNING_POLICY.md)",
                                        "italiano, inglese, francese, tedesco e spagnolo",
                                        "Non costituisce consulenza", "marchi",
                                        "non è affiliato", "SENZA ALCUNA GARANZIA",
                                        "SmartScreen", "non si aggiorna da solo"))):
        parte = " ".join(parte.split())
        for atteso in attesi:
            assert atteso in parte, atteso
    # decisione F1: licenza MIT, con la formula breve nelle due lingue; il permesso
    # aggiuntivo per xlrd, che serviva solo con la GPL, non c'è più
    inglese_piano, italiano_piano = (" ".join(testo[:italiano].split()),
                                     " ".join(testo[italiano:sviluppo].split()))
    assert ("free and open-source software under the MIT License, without any warranty"
            in inglese_piano)
    assert ("software libero a codice aperto con licenza MIT, senza alcuna garanzia"
            in italiano_piano)
    # dalla 1.13.0 con il nome ImieiETF
    assert "Copyright (c) 2026 the ImieiETF authors" in inglese_piano
    assert "Copyright (c) 2026 gli autori di ImieiETF" in italiano_piano
    # (Qt e PySide6 restano con la GNU LGPL: «GNU LGPL» non contiene «GNU GPL»)
    for vietato in ("Additional permission", "section 7", "articolo 7", "GNU GPL version 3",
                    "GNU GPL versione 3", "GPL-3.0-or-later"):
        assert vietato not in testo, vietato
    # decisioni F2 e F3: le frasi esatte, nelle due lingue
    assert FRASE_IA_EN in inglese_piano and FRASE_IA_IT in italiano_piano
    assert FRASE_PR_EN in inglese_piano and FRASE_PR_IT in italiano_piano
    # la cronaca delle versioni sta in CHANGELOG.md
    assert not re.search(r"^## Versione \d", testo, re.MULTILINE)
    # niente promesse non vere: nessuna frase dice che i file sono firmati
    assert not re.search(r"(are|is) (digitally )?signed\b(?! only)", testo[:italiano])
    assert "releases/latest" in testo[italiano:sviluppo]
    # il pulsante delle licenze con il suo nome vero, nelle due lingue
    assert "*Help > About the program > Licences*" in inglese_piano
    assert "Licenses" not in testo
    assert "*Aiuto > Informazioni sul programma > Licenze*" in testo[italiano:sviluppo]


def test_readme_il_posto_per_la_scheda_dello_store():
    """L'edizione del Microsoft Store non esiste ancora: il README non la nomina come
    disponibile, ma ha un punto preciso, commentato, dove andrà la riga con il suo
    indirizzo (una per lingua, nel capitolo sullo scaricamento)."""
    testo = _leggi("README.md")
    italiano, sviluppo = testo.index("## Italiano"), testo.index("## Per chi sviluppa")
    segno = "<!-- MICROSOFT STORE:"
    if "apps.microsoft.com" in testo:                    # la riga è stata scritta
        assert testo.count("apps.microsoft.com") >= 2
        return
    assert testo.count(segno) == 2
    inglese, italiano_ = testo.index(segno), testo.rindex(segno)
    assert testo.index("## Download and install") < inglese < testo.index("To update")
    assert testo.index("### Scaricare e installare") < italiano_ < testo.index("Per aggiornare")
    assert italiano < italiano_ < sviluppo
    for pezzo in (testo[:italiano], testo[italiano:sviluppo]):
        fuori_dai_commenti = re.sub(r"<!--.*?-->", "", pezzo, flags=re.DOTALL)
        assert not re.search(r"(?i)available (on|in|from) the Microsoft Store|"
                             r"disponibile (sul|nel) Microsoft Store", fuori_dai_commenti)


def test_readme_per_chi_sviluppa_nomina_solo_cio_che_esiste():
    testo = _leggi("README.md")
    sviluppo = testo[testo.index("## Per chi sviluppa"):]
    for nome in sorted(set(re.findall(r"`((?:tools|tests|app|docs|installer|resources)"
                                      r"/[A-Za-z0-9_./\-]+?\.(?:py|bat|iss|json|md|html))`",
                                      sviluppo))):
        assert (RADICE / nome).exists(), nome
        assert not REGOLE.esclude(nome), nome
    for nome in sorted(set(re.findall(r"`([A-Z_]+\.bat)`", sviluppo))):
        assert (RADICE / nome).is_file(), nome
    for atteso in ("PREPARA_REPOSITORY.bat", ".gitignore", ".gitattributes", "tests/fixtures",
                   "python -m pytest tests/unit", "ETFPA_DATA_DIR", "provider obbligatori",
                   "requirements-versioni.txt", "python main.py", "tests/__init__.py",
                   "non leggono e non scrivono i dati veri"):
        assert atteso in " ".join(sviluppo.split()), atteso
    assert "sette provider" not in testo
    # il segnaposto non è scritto per intero: nella copia pubblicata diventerebbe il nome
    assert SEGNAPOSTO not in testo


def test_changelog():
    testo = _leggi("CHANGELOG.md")
    versioni = re.findall(r"^## (\d+\.\d+(?:\.\d+)?)", testo, re.MULTILINE)
    # (le voci dalla 1.13.0 in su le controllano i test delle loro versioni, per esempio
    # test_versione_1_13_0_documenti.py)
    assert "1.13.0" in versioni
    posto = versioni.index("1.13.0")
    assert versioni[posto:] == ["1.13.0", "1.12.0", "1.11.0", "1.10.0", "1.9.0", "1.8.0",
                                "1.7.0", "1.6.0", "1.5.0", "1.4.0", "1.3.3", "1.3.2", "1.3.1",
                                "1.3.0", "1.2.1", "1.2", "1.1"]
    # sopra la 1.13.0 solo versioni più recenti, dalla più recente
    sopra = [tuple(int(n) for n in v.split(".")) for v in versioni[:posto]]
    assert all(v > (1, 13, 0) for v in sopra) and sopra == sorted(sopra, reverse=True), sopra
    novita = " ".join(testo[testo.index("## 1.12.0"):testo.index("## 1.11.0")].split())
    for atteso in (
            # scelta della lingua all'apertura, e la casella in Impostazioni
            "Scelta della lingua", "«Mostra questa scelta a ogni avvio»",
            "«Mostra la scelta della lingua a ogni avvio»",
            # licenze dentro il programma; la licenza MIT al posto della GPL (decisione F1)
            "Aiuto > Informazioni sul programma > Licenze", "licenza MIT",
            # più leggero, edizione dello Store, icona, test, kit
            "circa 8 MB in meno", "Microsoft Store", "Documenti", "icona del programma",
            "dati veri", "prova generale"):
        assert atteso in novita, atteso
    # nessun numero fisso di test o di passi del flusso
    assert not re.search(r"\d+ (test|prove|passi)\b", novita)
    # ripulito: niente rimandi a documenti di lavoro, a cartelle del PC, a codice interno
    for vietato in ("docs/CONSEGNA", "docs/AUDIT", "Resoconto completo", "app/", "tools/",
                    "tests/unit", ".py`", "dist/", "dist" + BARRA, "AVVIA_PROGRAMMA"):
        assert vietato not in testo, vietato


def test_risultati_dei_test_della_versione_da_pubblicare():
    """docs/RISULTATI_TEST.md è pubblico (il README lo cita): deve essere quello della
    versione da pubblicare, senza test falliti e senza la licenza di prima."""
    testo = " ".join(_leggi("docs/RISULTATI_TEST.md").split())
    configurazione = _leggi("app/config.py")
    versione = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', configurazione, re.MULTILINE).group(1)
    # il nome visibile, quello che tools/riepilogo_test.py scrive (dalla 1.13.0 ImieiETF)
    nome = re.search(r'^NOME_PROGRAMMA\s*=\s*"([^"]+)"', configurazione, re.MULTILINE).group(1)
    assert f"{nome} {versione}" in testo
    assert re.search(r"\*\*Totale: \d+ test - superati \d+, falliti 0,", testo)
    assert "## Test falliti - nessuno" in testo
    for vietato in ("licenza GPL", "GPL-3.0", "ETFPortfolioAnalyzer "):
        assert vietato not in testo, vietato
    assert b"\r\n" not in (RADICE / "docs" / "RISULTATI_TEST.md").read_bytes()


def test_contributing_security_e_modelli_delle_segnalazioni():
    contribuire = _leggi("CONTRIBUTING.md")
    for atteso in ("robots.txt", "app/networking/http.py", "tests/fixtures", "(LICENSE)",
                   "python -m pytest tests/unit", "tools/estrai_testi.py --verifica",
                   "Issues are public", "Le segnalazioni sono pubbliche"):
        assert atteso in contribuire, atteso
    sicurezza = _leggi("SECURITY.md")
    for atteso in ("Report a vulnerability", "(PRIVACY.md)", "(CODE_SIGNING_POLICY.md)",
                   "../../releases/latest"):
        assert atteso in sicurezza, atteso

    modelli = RADICE / ".github" / "ISSUE_TEMPLATE"
    for nome in ("problema.md", "proposta.md"):
        testo = (modelli / nome).read_text(encoding="utf-8")
        intestazione = re.match(r"---\n(.*?)\n---\n", testo, re.DOTALL)
        assert intestazione, nome
        campi = dict(re.findall(r'^(\w+): *"?(.*?)"?$', intestazione.group(1), re.MULTILINE))
        assert campi.get("name") and campi.get("about"), nome
        # chi segnala deve leggere, prima di scrivere, che la pagina è pubblica
        assert "PUBLIC" in testo and "PUBBLICHE" in testo, nome
    assert "blank_issues_enabled: true" in (modelli / "config.yml").read_text(encoding="utf-8")
    for nome in ("CONTRIBUTING.md", "SECURITY.md", ".github/ISSUE_TEMPLATE/problema.md",
                 ".github/ISSUE_TEMPLATE/proposta.md"):
        assert CHIOCCIOLA not in _leggi(nome), nome      # nessun indirizzo di posta

    # il modello chiede ciò che CONTRIBUTING dice di scrivere, edizione dello Store compresa
    problema = _leggi(".github/ISSUE_TEMPLATE/problema.md")
    assert "Installed, portable or Microsoft Store · Installata, portatile o Microsoft Store:" \
        in problema
    piano = " ".join(contribuire.split())
    for inglese, italiano in (("Help > About the program", "Aiuto > Informazioni sul programma"),
                              ("Microsoft Store edition", "edizione del Microsoft Store"),
                              ("Windows version", "versione di Windows"),
                              ("language of the program", "lingua del programma"),
                              ("ISIN", "ISIN")):
        assert inglese in piano and italiano in piano, inglese
        assert inglese.split()[0].lower() in problema.lower(), inglese
    # SECURITY.md non promette ciò che non c'è: l'edizione dello Store «se e quando»
    sicurezza_piano = " ".join(sicurezza.split())
    assert "is announced in the README" not in sicurezza_piano
    assert "if and when there is one, it will be linked from the [README](README.md)" \
        in sicurezza_piano
    assert "se e quando esisterà, sarà collegata dal [README](README.md)" in sicurezza_piano


def test_proposte_di_altri_e_chi_prova_il_codice():
    """Decisioni F2 e F3 (prima E8 ed E9): il repository è uno specchio della cartella del
    progetto, quindi le pull request sono spente e non si uniscono mai su GitHub; il
    programma è sviluppato con l'aiuto di un assistente di intelligenza artificiale e
    nessun documento dice che il codice è riletto riga per riga: si dice che cosa accade
    davvero. Le frasi sono quelle esatte decise dall'autore, nelle due lingue."""
    contribuire = " ".join(_leggi("CONTRIBUTING.md").split())
    politica = " ".join(_leggi("CODE_SIGNING_POLICY.md").split())
    for testo in (contribuire, politica, " ".join(_leggi("README.md").split())):
        for frase in (FRASE_IA_EN, FRASE_IA_IT, FRASE_PR_EN, FRASE_PR_IT):
            assert frase in testo, frase
        # la frase di prima («provata dal maintainer») non c'è più
        assert "tested by the maintainer" not in testo
        assert "provata dal maintainer" not in testo
    for nome in ("README.md", "CONTRIBUTING.md", "CODE_SIGNING_POLICY.md", "SECURITY.md",
                 "distribuzione/NOTE_RILASCIO.md", ".github/ISSUE_TEMPLATE/proposta.md"):
        testo = " ".join(_leggi(nome).split())
        for vietato in (r"reviewed (by the maintainer )?before (it is|they are) merged",
                        r"(is|are) reviewed by the maintainer", r"line by line",
                        r"riga per riga", r"rivist[ae] dal maintainer", r"reviewed and merged"):
            assert not re.search(vietato, testo, re.IGNORECASE), (nome, vietato)
    # come proporre una modifica: una segnalazione, con le righe cambiate o un ramo
    assert "git diff" in contribuire and "(../../issues)" in contribuire
    assert "pull request" in contribuire.lower()


SEGNAPOSTO_DEL_FLUSSO = {"VERSIONE", "REPO", "TAG", "QT_SERIE", "QT", "PYSIDE", "CERTIFI"}


def test_note_di_rilascio_segnaposto_esatti():
    """Il passo «Note di rilascio» del flusso sostituisce esattamente questi sette
    segnaposto e si ferma se ne trova un altro in maiuscolo: le note usano tutti e sette
    e nessun altro (nemmeno con cifre, o con le doppie graffe dei modelli MSIX)."""
    testo = _leggi("distribuzione/NOTE_RILASCIO.md")
    assert set(re.findall(r"\{([A-Z_]+)\}", testo)) == SEGNAPOSTO_DEL_FLUSSO
    assert set(re.findall(r"\{([A-Z0-9_]+)\}", testo)) == SEGNAPOSTO_DEL_FLUSSO
    assert "{{" not in testo and "}}" not in testo
    # nessuna forma simile che sfuggirebbe al controllo del flusso
    assert not re.findall(r"\{[^{}\s]*[a-z][^{}\s]*\}", testo)
    assert not re.findall(r"<[A-Z][A-Z_]+>", testo)
    assert SEGNAPOSTO not in testo


def test_note_di_rilascio():
    testo = _leggi("distribuzione/NOTE_RILASCIO.md")
    usati = set(re.findall(r"\{([A-Z_]+)\}", testo))
    assert usati == SEGNAPOSTO_DEL_FLUSSO
    flusso = _leggi(".github/workflows/rilascio.yml")
    for nome in usati:                                   # il flusso li sostituisce tutti
        assert ".Replace('{" + nome + "}'" in flusso, nome
    # i file collegati esistono e sono nel repository pubblico
    collegati = set(re.findall(r"/blob/\{TAG\}/([A-Za-z0-9_./\-]+)", testo))
    assert {"LICENSE", "THIRD_PARTY_NOTICES.txt", "PRIVACY.md", "CODE_SIGNING_POLICY.md",
            "CHANGELOG.md"} <= collegati
    for nome in collegati:
        assert (RADICE / nome).is_file() and not REGOLE.esclude(nome), nome
    # che cos'è il programma, nelle due lingue; licenza e sorgenti, anche di Qt e PySide6
    inglese = testo.index("### English")
    for parte, licenza in (
            (testo[:inglese],
             "software libero a codice aperto con licenza MIT, senza alcuna garanzia"),
            (testo[inglese:],
             "free and open-source software under the MIT License, without any warranty")):
        for atteso in ("ImieiETF", "UCITS", "SmartScreen",
                       "Code signing policy](https://github.com/{REPO}/blob/{TAG}/"
                       "CODE_SIGNING_POLICY.md)", licenza,
                       "Source code (zip)", "Watch > Custom > Releases",
                       "https://download.qt.io/archive/qt/{QT_SERIE}/{QT}/single/",
                       "PySide6-{PYSIDE}-src", "certifi {CERTIFI}"):
            assert atteso in " ".join(parte.split()), atteso
        # decisione F1: la licenza del programma non è più la GPL (Qt e PySide6 sì, la LGPL)
        assert "GNU General Public License" not in parte and "GNU GPL" not in parte
    # se i file sono firmati lo aggiunge il flusso, in fondo: qui non lo si afferma
    assert "signpath" not in testo.lower()
    assert CHIOCCIOLA not in testo and not re.search(r"[A-Za-z]:\\", testo)
    # gli indirizzi dei sorgenti sono gli stessi degli avvisi che accompagnano il programma
    avvisi = _leggi("THIRD_PARTY_NOTICES.txt")
    assert "https://download.qt.io/archive/qt/" in avvisi
    assert "https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-" in avvisi


# ---------------------------------------------------------------------------
# Strumenti tolti dal progetto e strumenti corretti
# ---------------------------------------------------------------------------

STRUMENTI_TOLTI = [
    "tools/_probe2.py", "tools/_probe3.py", "tools/_probe4.py", "tools/_probe5.py",
    "tools/_probe6.py", "tools/_probe7.py", "tools/_probe_spdr.py", "tools/_probe_ubs.py",
    "tools/inspect_xtrackers.py", "tools/verify_xtrackers_live.py", "tools/verify_msci_live.py",
    "tools/fetch_dws_resource.py", "tools/inspect_msci.py", "tools/aggiorna_fixture_xtrackers.py",
    "AGGIORNA_FIXTURE.bat", "AVVIA_PROGRAMMA.bat",
    # scaricava una volta sola (settembre 2026) i documenti degli emittenti di tests/fixtures
    "tools/scarica_fixture_emittenti.py",
]

# gli strumenti di verifica e il .bat che li avvia: senza ISIN sulla riga di comando
# lavorano sul portafoglio dimostrativo, quindi non hanno elenchi di ISIN scritti a mano
STRUMENTI_DI_VERIFICA = ["tools/diag_qualita.py", "tools/verifica_anagrafica.py",
                         "tools/verifica_ripartizioni.py"]


def test_gli_strumenti_tolti_non_ci_sono_e_nessuno_li_nomina(pubblici):
    for relativo in STRUMENTI_TOLTI:
        assert not (RADICE / relativo).exists(), relativo
    nomi = [relativo.rsplit("/", 1)[-1] for relativo in STRUMENTI_TOLTI]
    questo = "tests/unit/" + Path(__file__).name
    for nome in pubblici:
        if nome == questo or not nome.lower().endswith(
                (".py", ".md", ".bat", ".txt", ".yml", ".html", ".iss", ".spec", ".ps1")):
            continue
        testo = (RADICE / nome).read_bytes().decode("utf-8", errors="replace")
        for tolto in nomi:
            assert tolto not in testo, f"{nome} nomina ancora {tolto}"


def test_gli_strumenti_di_verifica_usano_il_portafoglio_dimostrativo():
    """Decisione F6: nessun elenco di ISIN scritto a mano negli strumenti di verifica (un
    gruppo di ISIN può dire di chi è un portafoglio). Senza argomenti usano gli ETF del
    portafoglio dimostrativo, pubblico per scelta; VERIFICA_FINALE.bat passa loro gli
    ISIN che riceve, e nessun altro."""
    isin = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}[A-Z0-9]{9}[0-9](?![A-Za-z0-9])")
    dimostrativo = [p["isin"] for p in json.loads(
        (RADICE / pr.PORTAFOGLIO_DIMOSTRATIVO).read_text(encoding="utf-8"))["positions"]]
    assert len(dimostrativo) >= 5
    for relativo in STRUMENTI_DI_VERIFICA + ["VERIFICA_FINALE.bat"]:
        testo = (RADICE / relativo).read_text(encoding="utf-8")
        assert isin.findall(testo) == [], relativo
        assert "portafoglio_dimostrativo.json" in testo, relativo
    bat = (RADICE / "VERIFICA_FINALE.bat").read_bytes()
    assert bat.count(b"\r\n") == bat.count(b"\n")
    for relativo in STRUMENTI_DI_VERIFICA:
        strumento = relativo.split("/")[-1]
        assert f"tools\\{strumento} %* >>".encode("ascii") in bat, strumento
        # gli ETF che lo strumento sceglie, senza avviarlo (userebbe la rete)
        modulo = _carica("_" + strumento[:-3] + "_in_prova", relativo)
        assert modulo.isin_predefiniti() == dimostrativo, relativo
        assert "or isin_predefiniti()" in (RADICE / relativo).read_text(encoding="utf-8")


def test_la_prova_delle_fonti_non_interroga_le_fonti_solo_manuali():
    live_check = _carica("_live_check_in_prova", "tools/live_check.py")
    from app.models.core import FetchStatus
    from app.providers.registry import MANDATORY_PROVIDER_KEYS, PROVIDER_CLASSES

    assert "ubs" not in live_check.SEEDS and "wisdomtree" not in live_check.SEEDS
    assert set(live_check.SEEDS) <= set(MANDATORY_PROVIDER_KEYS)
    manuali = {c.key for c in PROVIDER_CLASSES if getattr(c, "solo_import_manuale", False)}
    assert "xtrackers" in manuali

    etf = SimpleNamespace(name="ETF di prova", replication=SimpleNamespace(value="physical"))

    class Manuale:
        key = "xtrackers"
        solo_import_manuale = True
        scaricamenti = 0

        def resolve_etf(self, isin):
            return etf

        def get_holdings(self, meta):
            Manuale.scaricamenti += 1
            raise AssertionError("una fonte solo manuale non si interroga")

    esito = live_check.check_one(Manuale(), "IE00BJ0KDQ92")
    assert esito["esito"] == "SOLO_IMPORT_MANUALE" and Manuale.scaricamenti == 0
    assert esito["nome"] == "ETF di prova" and "import manuale" in esito["note"]

    class Automatico:
        key = "amundi"

        def resolve_etf(self, isin):
            return etf

        def get_holdings(self, meta):
            return SimpleNamespace(
                status=FetchStatus.OK, source_url="https://example.com/posizioni.csv",
                method="csv", n_holdings=3, sum_weights=99.5, holdings_date=None,
                basket_kind=SimpleNamespace(value="fisico"), warnings=[], holdings=[],
                message="")

    assert live_check.check_one(Automatico(), "LU0908500753")["esito"] == "OK"

    risultati = [
        {"provider": "xtrackers", "isin": "A", "esito": "SOLO_IMPORT_MANUALE"},
        {"provider": "xtrackers", "isin": "B", "esito": "NON_RICONOSCIUTO"},
        {"provider": "xtrackers", "isin": "C", "esito": "OK"},     # non è il suo esito buono
        {"provider": "amundi", "isin": "D", "esito": "OK"},
        {"provider": "amundi", "isin": "E", "esito": "SOLO_IMPORT_MANUALE"},
        {"provider": "spdr", "isin": "F", "esito": "FALLITO"},
    ]
    assert live_check.esiti_buoni_per_provider(risultati) == {
        "xtrackers": 1, "amundi": 1, "spdr": 0}
    rapporto = live_check.render_report(risultati[:1] + risultati[3:4])
    assert "Nessuna anomalia." in rapporto and "SOLO_IMPORT_MANUALE" in rapporto


def test_il_rapporto_finale_distingue_le_fonti_solo_manuali():
    rapporto = _carica("_report_finale_in_prova", "tools/report_finale.py")
    stato = rapporto.stato_del_provider
    assert stato([{"esito": "OK"}, {"esito": "FALLITO"}]) == "SUPPORTATO"
    assert stato([{"esito": "SOLO_IMPORT_MANUALE"}]) == "SOLO IMPORT MANUALE (ETF riconosciuti)"
    assert stato([{"esito": "BLOCCATO_ANTIBOT"}]) == "BLOCCATO DALLA FONTE (anti-bot)"
    assert stato([{"esito": "FALLITO"}]) == "NON FUNZIONANTE"
    assert stato([]) == "NON FUNZIONANTE"


def test_i_comandi_di_verifica_parlano_di_cio_che_fanno():
    riprova = (RADICE / "RIPROVA_PROVIDER.bat").read_bytes()
    assert b"SOLO_IMPORT" in riprova and b"sette provider" not in riprova
    assert riprova.count(b"\r\n") == riprova.count(b"\n")
    verifica = (RADICE / "VERIFICA_END_TO_END.bat").read_bytes()
    assert b"portafoglio di prova" in verifica and b"portafoglio reale" not in verifica
    assert verifica.count(b"\r\n") == verifica.count(b"\n")
    for relativo in ("tools/live_check.py", "tools/verifica_end_to_end.py",
                     "tools/misura_20_etf.py"):
        testo = _leggi(relativo)
        assert "sette provider" not in testo and "macchina dell'utente" not in testo, relativo
    # il rapporto che lo strumento scrive parla di un portafoglio di prova, come il .bat
    # (frasi spezzate su più righe: si cercano i pezzi che stanno su una riga sola)
    e2e = _leggi("tools/verifica_end_to_end.py")
    assert "reale e poi ricontrolla" not in e2e
    assert "di prova (ETF reali, importi di prova) e poi ricontrolla" in e2e
    assert "portafoglio vero" not in e2e
