"""Regole comuni a tutti i test.

Il repository pubblico non contiene tutti i file della cartella di lavoro: ``.gitignore``
tiene sul PC le copie dei documenti degli emittenti usate dai test (``tests/fixtures``),
i documenti di lavoro in ``docs`` e le istruzioni per l'autore. Dove quei file non ci
sono, i test che ne hanno bisogno vengono SALTATI, con il motivo scritto, invece di
risultare falliti.

La regola vale solo quando la cartella ``tests/fixtures`` non c'è: sul computer di
sviluppo, dove i file ci sono, un file mancante resta un errore come prima.
Un test è saltato solo se l'errore nomina un file che ``.gitignore`` esclude e che
manca davvero; ogni altro errore resta un errore. Le regole di ``.gitignore`` sono
lette con lo stesso codice che prepara la cartella da pubblicare
(``tools/prepara_repository.py``): così l'elenco dei file esclusi sta in un posto solo.
"""
from __future__ import annotations

import importlib.util
import os
import re
import sys
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parents[1]
FIXTURES = RADICE / "tests" / "fixtures"
MOTIVO = ("file non presenti nel repository pubblico (tests/fixtures e gli altri file "
          "esclusi da .gitignore): test saltato, non fallito")

_NOME_MODULO = "_prepara_repository_per_i_test"
# la cartella del progetto come compare nei messaggi (su Windows i nomi non
# distinguono le maiuscole)
_CARTELLA_DEL_PROGETTO = re.compile(
    re.escape(str(RADICE).replace("\\", "/").rstrip("/") + "/"),
    re.IGNORECASE if os.name == "nt" else 0)
# dove finisce un percorso scritto dentro un messaggio di errore
_FINE_PERCORSO = re.compile(r"""['"<>|*?:\r\n\t]""")


def _leggi_regole():
    """Le regole di .gitignore; None se non si possono leggere (nessun test saltato)."""
    try:
        modulo = sys.modules.get(_NOME_MODULO)
        if modulo is None:
            spec = importlib.util.spec_from_file_location(
                _NOME_MODULO, RADICE / "tools" / "prepara_repository.py")
            modulo = importlib.util.module_from_spec(spec)
            sys.modules[_NOME_MODULO] = modulo           # serve alle dataclass del modulo
            spec.loader.exec_module(modulo)
        return modulo.RegoleGitignore.da_file(RADICE / ".gitignore")
    except Exception:                                    # noqa: BLE001
        sys.modules.pop(_NOME_MODULO, None)
        return None


_REGOLE = _leggi_regole()


def file_degli_emittenti_presenti() -> bool:
    return FIXTURES.is_dir()


def _escluso(relativo: str) -> bool:
    """True se .gitignore esclude questo percorso, come file o come cartella."""
    return _REGOLE.esclude(relativo, False) or _REGOLE.esclude(relativo, True)


def _presente(relativo: str) -> bool:
    """True se il percorso c'è davvero nella cartella del progetto."""
    try:
        return (RADICE / relativo).exists()
    except (OSError, ValueError):                        # nome non valido: non c'è
        return False


def _e_un_file_escluso(testo: str) -> bool:
    """True se nel testo compare il percorso di un file tenuto fuori dal repository."""
    if _REGOLE is None:
        return False
    t = testo.replace("\\\\", "\\").replace("\\", "/")
    for inizio in _CARTELLA_DEL_PROGETTO.finditer(t):
        resto = t[inizio.end():]
        fine = _FINE_PERCORSO.search(resto)
        if fine:
            resto = resto[:fine.start()]
        # il percorso può essere seguito da altre parole del messaggio: si guardano
        # anche le forme accorciate a ogni spazio, e il test è saltato solo se sono
        # TUTTE escluse (così «docs/LIMITAZIONI.md non trovato» resta un errore).
        # Un file escluso ma presente sul disco (per esempio un .pyc lasciato in
        # tools/__pycache__) non manca: l'errore che lo nomina resta un errore.
        forme = {resto[:m.start()] for m in re.finditer(r"\s", resto)} | {resto}
        forme = {f.strip().rstrip(".,;)]}").rstrip("/") for f in forme}
        forme.discard("")
        if (forme and all(_escluso(f) for f in forme)
                and not any(_presente(f) for f in forme)):
            return True
    return False


def manca_un_file_degli_emittenti(errore: BaseException | None) -> bool:
    """True se l'errore (o la sua causa) nomina un file che .gitignore tiene fuori dal
    repository: i documenti degli emittenti e gli altri file che restano sul PC."""
    visti: set[int] = set()
    while errore is not None and id(errore) not in visti:
        visti.add(id(errore))
        nomi = [str(errore)]
        for campo in ("filename", "filename2"):
            valore = getattr(errore, campo, None)
            if valore:
                nomi.append(str(valore))
        if any(_e_un_file_escluso(n) for n in nomi):
            return True
        errore = errore.__cause__ or errore.__context__
    return False


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    esito = yield
    rapporto = esito.get_result()
    if (rapporto.outcome != "failed" or call.excinfo is None
            or file_degli_emittenti_presenti()):
        return
    if manca_un_file_degli_emittenti(call.excinfo.value):
        percorso, riga, _nome = item.location
        rapporto.outcome = "skipped"
        rapporto.longrepr = (str(percorso), (riga or 0) + 1, f"Skipped: {MOTIVO}")


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """Alcuni test tolgono ETFPA_DATA_DIR quando finiscono: la si rimette prima del test
    successivo (e prima del suo setUpClass), così nessun test ricade sui dati veri."""
    from tests import DATI_DI_PROVA
    if not os.environ.get("ETFPA_DATA_DIR"):
        os.environ["ETFPA_DATA_DIR"] = DATI_DI_PROVA
