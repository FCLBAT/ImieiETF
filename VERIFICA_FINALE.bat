@echo off
chcp 65001 > nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo.
    echo  Ambiente di sviluppo assente ^(cartella .venv^).
    echo  Si crea da solo con un doppio clic su ESEGUI_TUTTO.bat ^(serve internet, alcuni minuti^).
    echo.
    pause
    exit /b 1
)
REM Senza argomenti gli strumenti usano gli ETF del portafoglio dimostrativo
REM (tools\portafoglio_dimostrativo.json), mai un portafoglio vero; si possono
REM indicare altri ISIN dopo il nome del file: VERIFICA_FINALE.bat ISIN1 ISIN2
set L=%~dp0_log_verifica_finale.txt
echo VERIFICA FINALE %date% %time% > "%L%"
echo. >> "%L%"
echo ==== 1. COPERTURA DEI DATI, ETF PER ETF ==== >> "%L%"
".venv\Scripts\python.exe" tools\diag_qualita.py %* >> "%L%" 2>&1
echo. >> "%L%"
echo ==== 2. VALIDAZIONE ALLA CIECA DEL COMPLETAMENTO ==== >> "%L%"
".venv\Scripts\python.exe" tools\verifica_anagrafica.py %* >> "%L%" 2>&1
echo. >> "%L%"
echo ==== 3. CONFRONTO CON I DATI PUBBLICATI DAGLI EMITTENTI ==== >> "%L%"
".venv\Scripts\python.exe" tools\verifica_ripartizioni.py %* >> "%L%" 2>&1
echo. >> "%L%"
echo ==== FINE %time% ==== >> "%L%"
type "%L%"
