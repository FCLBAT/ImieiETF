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
echo.
echo ==========================================================
echo   VERIFICA DEL CONFRONTO CON I DATI DEGLI EMITTENTI
echo ==========================================================
echo.
echo Per ogni ETF scarica le posizioni E la ripartizione che
echo l'emittente pubblica, le allinea e stampa lo scarto.
echo Puo' richiedere qualche minuto.
echo.
".venv\Scripts\python.exe" tools\verifica_ripartizioni.py %* > "%~dp0_log_ripartizioni.txt" 2>&1
type "%~dp0_log_ripartizioni.txt"
echo.
echo Rapporto salvato in _log_ripartizioni.txt
pause
