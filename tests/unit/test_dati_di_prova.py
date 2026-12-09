"""I test non leggono e non scrivono mai i dati veri di chi li lancia.

La cartella dei dati e le impostazioni di prova si impostano in ``tests/__init__.py``,
prima di qualunque test; ``tests/conftest.py`` le rimette se un test le toglie. Senza,
i test con la finestra vera riscrivevano l'ultimo portafoglio in
``%LOCALAPPDATA%\\ETFPortfolioAnalyzer`` e le preferenze nel registro di Windows.
La cartella è sempre nuova, anche se ``ETFPA_DATA_DIR`` era già impostata (per esempio
per un secondo profilo), e ogni file di test importa ``tests`` per primo: così è
protetto anche quando lo si lancia da solo con unittest, senza «-t .».

I comandi che lanciano i test sul PC li lanciano tutti, con pytest, come il flusso di
GitHub, e non lasciano file di lavoro nella cartella del progetto.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import ast
import configparser
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

QUESTO = Path(__file__).resolve()
RADICE = QUESTO.parents[2]
#: i comandi che lanciano i test sul PC
COMANDI = ("build.bat", "COMPILA_SU_QUESTO_PC.bat", "ESEGUI_TUTTO.bat", "RIPROVA_PROVIDER.bat")
#: i moduli che, importati prima di tests, lavorerebbero sui dati veri
PROGRAMMA = ("app", "PySide6")


def _import_al_caricamento(nodi):
    """Gli import eseguiti quando il file si carica: non quelli dentro le funzioni."""
    for nodo in nodi:
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if isinstance(nodo, (ast.Import, ast.ImportFrom)):
            yield nodo
        else:
            yield from _import_al_caricamento(ast.iter_child_nodes(nodo))


def _moduli(nodo) -> list[str]:
    if isinstance(nodo, ast.Import):
        return [alias.name for alias in nodo.names]
    return [nodo.module or ""] if nodo.level == 0 else []


class TestDatiDiProva(unittest.TestCase):
    def test_cartella_dei_dati_di_prova(self):
        from app.config import APP_NAME, user_data_dir
        self.assertTrue(tests.DATI_DI_PROVA)
        self.assertTrue(os.environ.get("ETFPA_DATA_DIR"))
        self.assertEqual(user_data_dir(), Path(os.environ["ETFPA_DATA_DIR"]))
        if os.environ.get("LOCALAPPDATA"):
            self.assertNotEqual(user_data_dir(), Path(os.environ["LOCALAPPDATA"]) / APP_NAME)

    def test_ogni_file_di_test_importa_tests_per_primo(self):
        """«python -m unittest discover -s tests/unit -p <file>», senza «-t .», carica il
        file come modulo a sé, senza il pacchetto tests: la cartella di prova c'è solo se
        il file stesso importa tests, prima del programma e di PySide6."""
        file_di_test = (sorted((RADICE / "tests" / "unit").glob("test_*.py"))
                        + sorted((RADICE / "tests" / "integration").glob("test_*.py")))
        self.assertIn(QUESTO, file_di_test)
        colpevoli = []
        for f in file_di_test:
            nome = f"{f.parent.name}/{f.name}"
            albero = ast.parse(f.read_text(encoding="utf-8"), filename=nome)
            importati = sorted(
                (n for n in _import_al_caricamento(albero.body)
                 if not (isinstance(n, ast.ImportFrom) and n.module == "__future__")),
                key=lambda n: (n.lineno, n.col_offset))
            primo_tests = next((n for n in importati if isinstance(n, ast.Import)
                                and any(a.name == "tests" for a in n.names)), None)
            if primo_tests is None:
                colpevoli.append(f"{nome}: manca «import tests»")
                continue
            for n in importati:
                if n is primo_tests:
                    break
                if any(m.split(".")[0] in PROGRAMMA for m in _moduli(n)):
                    colpevoli.append(f"{nome}:{n.lineno}: importa {_moduli(n)} prima di tests")
                    break
        self.assertEqual(colpevoli, [])

    def test_un_valore_gia_impostato_viene_ignorato(self):
        """ETFPA_DATA_DIR può indicare un secondo profilo, o essere rimasta nella console
        dopo una prova a mano: i test non la usano. Lavorano sempre in una cartella nuova,
        che tolgono alla fine, e il profilo resta com'era."""
        with tempfile.TemporaryDirectory(prefix="etfpa_profilo_") as cartella:
            profilo = Path(cartella)
            portafoglio = profilo / "portfolios" / "ultimo_portafoglio.json"
            portafoglio.parent.mkdir()
            portafoglio.write_text('{"profilo": "da non toccare"}', encoding="utf-8")
            prima = sorted(p.relative_to(profilo).as_posix() for p in profilo.rglob("*"))
            esito = subprocess.run(
                [sys.executable, "-c",
                 "import tests, os; print(os.environ['ETFPA_DATA_DIR'])"],
                cwd=RADICE, capture_output=True, text=True, encoding="utf-8", timeout=120,
                env=dict(os.environ, ETFPA_DATA_DIR=str(profilo),
                         PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8"))
            self.assertEqual(esito.returncode, 0, esito.stderr)
            usata = esito.stdout.rstrip()
            self.assertTrue(usata)
            self.assertNotEqual(usata, str(profilo))
            self.assertNotIn(profilo, Path(usata).parents)
            self.assertFalse(Path(usata).exists())       # tolta alla fine dei test
            self.assertEqual(sorted(p.relative_to(profilo).as_posix()
                                    for p in profilo.rglob("*")), prima)
            self.assertEqual(portafoglio.read_text(encoding="utf-8"),
                             '{"profilo": "da non toccare"}')

    def test_nessun_test_toglie_la_cartella_di_prova_senza_rimetterla(self):
        """Ammesso solo il ripristino del valore di prima ("if vecchio is None") e la
        finta macchina dell'utente di test_versione_1_12_0_store, che rimette tutto da sé.
        Vietati anche «del os.environ[...]» e l'ambiente svuotato (clear), che non la
        rimettono."""
        colpevoli = []
        for f in sorted(QUESTO.parents[1].rglob("test_*.py")):
            if f == QUESTO:
                continue
            testo = f.read_text(encoding="utf-8")
            righe = testo.splitlines()
            for n, riga in enumerate(righe):
                if "environ.pop(" in riga and "ETFPA_DATA_DIR" in riga:
                    prima = righe[n - 1] if n else ""
                    if "is None" not in prima and "con_etfpa_data_dir" not in prima:
                        colpevoli.append(f"{f.name}:{n + 1}")
                elif re.search(r"\bdel\s+os\.environ\[", riga) and "ETFPA_DATA_DIR" in riga:
                    colpevoli.append(f"{f.name}:{n + 1}")
                elif "environ.clear()" in riga:
                    colpevoli.append(f"{f.name}:{n + 1}")
            for m in re.finditer(r"patch\.dict\(\s*(?:os\.)?environ\b[^)]*\bclear\s*=\s*True",
                                 testo):
                colpevoli.append(f"{f.name}:{testo.count(chr(10), 0, m.start()) + 1}")
        self.assertEqual(colpevoli, [])


class TestComandiDeiTest(unittest.TestCase):
    """build.bat, COMPILA_SU_QUESTO_PC.bat, ESEGUI_TUTTO.bat e RIPROVA_PROVIDER.bat."""

    def test_tutti_i_test_con_pytest_senza_file_di_lavoro_nel_progetto(self):
        """«unittest discover» non vede i test scritti per pytest: il PC diceva «superati»
        mentre su GitHub il passo dei test falliva. Senza PYTHONDONTWRITEBYTECODE un .pyc
        lasciato in distribuzione/ faceva fallire il lancio successivo."""
        for nome in COMANDI:
            with self.subTest(nome):
                dati = (RADICE / nome).read_bytes()
                testo = dati.decode("ascii")             # solo ASCII: vale in ogni console
                self.assertEqual(dati.count(b"\r\n"), dati.count(b"\n"))
                righe = [r.strip() for r in testo.splitlines()
                         if not r.strip().upper().startswith("REM")]
                lanci = [i for i, r in enumerate(righe) if " -m pytest tests\\unit " in r]
                self.assertEqual(len(lanci), 1)
                self.assertIn(" -p no:cacheprovider", righe[lanci[0]])
                self.assertNotIn("unittest discover", "\n".join(righe))
                variabile = righe.index('set "PYTHONDONTWRITEBYTECODE=1"')
                self.assertLess(variabile, lanci[0])

    def test_un_test_bloccato_lascia_il_suo_nome_nel_registro(self):
        """Un test fermo (per esempio su una finestra di messaggio che senza schermo
        nessuno chiude) scrive la pila delle chiamate e chiude la batteria con un errore,
        prima del limite di tempo del passo dei test su GitHub (un'ora). L'attesa è molte
        volte la durata del test più lento, anche su una macchina più lenta del PC."""
        ini = configparser.ConfigParser()
        ini.read(RADICE / "pytest.ini", encoding="utf-8")
        regole = ini["pytest"]
        self.assertTrue(300 <= float(regole["faulthandler_timeout"]) < 3600)
        self.assertEqual(regole["faulthandler_exit_on_timeout"].strip().lower(), "true")


if __name__ == "__main__":
    unittest.main()
