@echo off
REM Verifica end-to-end: usa il programma intero su un portafoglio di prova
REM (ETF reali, importi di prova) e ricontrolla i numeri con un secondo
REM calcolo indipendente.
REM Poi misura le prestazioni sul portafoglio massimo dichiarato (20 ETF).
REM Doppio clic. Rapporti in docs\VERIFICA_END_TO_END.md e docs\PRESTAZIONI.md
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo.
    echo  Ambiente di sviluppo assente ^(cartella .venv^).
    echo  Si crea da solo con un doppio clic su ESEGUI_TUTTO.bat ^(serve internet, alcuni minuti^).
    echo.
    pause
    exit /b 1
)
set LOG=%~dp0_log_verifica.txt
echo Verifica end-to-end del %DATE% %TIME% > "%LOG%"
echo.
echo  [1/2] Analisi di un portafoglio di prova con ETF reali (alcuni minuti)...
".venv\Scripts\python.exe" tools\verifica_end_to_end.py >> "%LOG%" 2>&1
set RC=%ERRORLEVEL%
echo  [2/2] Misura delle prestazioni con 20 ETF...
echo ==================== PRESTAZIONI 20 ETF ==================== >> "%LOG%"
".venv\Scripts\python.exe" tools\misura_20_etf.py >> "%LOG%" 2>&1
echo.
echo  Riepilogo:
echo.
".venv\Scripts\python.exe" -c "import io; t=io.open(r'%LOG%',encoding='utf-8',errors='replace').read(); [print(l) for l in t.splitlines() if ('  OK   ' in l or 'FALLITO' in l or 'Rapporto' in l or ' s' == l[-2:] or 'Portafoglio di prova' in l)]"
echo.
if "%RC%"=="0" (echo  ESITO: tutti i controlli superati.) else (echo  ESITO: almeno un controllo NON superato - vedi il log.)
echo.
pause
