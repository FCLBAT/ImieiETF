"""Test di ImieiETF.

Prima di qualunque test: cartella dati e impostazioni DI PROVA (ETFPA_DATA_DIR), sempre
nuova: un valore già impostato (per esempio un profilo) viene ignorato. Senza,
i test che non la impostano da soli leggono e scrivono i dati veri di chi li lancia
(la cartella ETFPortfolioAnalyzer in %LOCALAPPDATA% e, per le impostazioni, il registro
di Windows). Vale con pytest e con "python -m unittest" (anche senza «-t .»: ogni file
di test importa questo pacchetto per primo).
"""
import atexit
import os
import shutil
import tempfile

os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp(prefix="etfpa_test_")
atexit.register(shutil.rmtree, os.environ["ETFPA_DATA_DIR"], ignore_errors=True)
#: cartella dati di prova della sessione (tests/conftest.py la rimette se un test la toglie)
DATI_DI_PROVA = os.environ["ETFPA_DATA_DIR"]
