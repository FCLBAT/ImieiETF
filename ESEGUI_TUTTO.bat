@echo off
REM =====================================================================
REM  ImieiETF - verifica completa e creazione dell'eseguibile
REM
REM  Fai DOPPIO CLIC su questo file. Non devi digitare nulla.
REM
REM  Cosa fa, in ordine:
REM    1. trova Python
REM    2. crea l'ambiente virtuale .venv
REM    3. installa le dipendenze
REM    4. esegue i test automatici offline
REM    5. esegue i test LIVE sui provider obbligatori (serve internet)
REM    6. crea dist\ImieiETF.exe
REM    7. avvia l'eseguibile in modalita' testuale per verificarlo
REM
REM  Tutto l'output finisce in  _log_esecuzione.txt
REM =====================================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"
set LOG=%~dp0_log_esecuzione.txt
set PASSO=0

echo ===================================================== > "%LOG%"
echo ImieiETF - esecuzione del %DATE% %TIME% >> "%LOG%"
echo ===================================================== >> "%LOG%"

echo.
echo  ImieiETF - verifica completa e build
echo  Log: %LOG%
echo.

REM ---- 1. Python -------------------------------------------------------
set PY=
py -3 --version >nul 2>nul && set PY=py -3
if not defined PY ( python --version >nul 2>nul && set PY=python )
if not defined PY (
    echo [1/7] ERRORE: Python non trovato.
    echo [1/7] ERRORE: Python non trovato nel PATH. >> "%LOG%"
    echo.
    echo Installa Python 3.10 o superiore da https://www.python.org/downloads/
    echo ricordando di spuntare "Add Python to PATH", poi rilancia questo file.
    echo.
    pause
    exit /b 1
)
for /f "delims=" %%v in ('%PY% --version 2^>^&1') do set PYVER=%%v
echo [1/7] Python: !PYVER!
echo [1/7] Python: !PYVER! >> "%LOG%"

REM ---- 2. Ambiente virtuale -------------------------------------------
if not exist ".venv\Scripts\python.exe" (
    echo [2/7] Creazione ambiente virtuale...
    echo [2/7] Creazione ambiente virtuale >> "%LOG%"
    %PY% -m venv .venv >> "%LOG%" 2>&1
    if errorlevel 1 (
        echo [2/7] ERRORE nella creazione dell'ambiente virtuale. Vedi il log.
        pause
        exit /b 1
    )
) else (
    echo [2/7] Ambiente virtuale gia' presente.
    echo [2/7] Ambiente virtuale gia' presente >> "%LOG%"
)
set VPY=%~dp0.venv\Scripts\python.exe

REM ---- 3. Dipendenze ---------------------------------------------------
echo [3/7] Installazione dipendenze (puo' richiedere alcuni minuti)...
echo ---- [3/7] pip install ---- >> "%LOG%"
"%VPY%" -m pip install --upgrade pip >> "%LOG%" 2>&1
"%VPY%" -m pip install -r requirements.txt -c requirements-versioni.txt >> "%LOG%" 2>&1
if errorlevel 1 (
    echo [3/7] ERRORE nell'installazione delle dipendenze. Vedi il log.
    echo [3/7] ERRORE pip >> "%LOG%"
    pause
    exit /b 1
)
"%VPY%" -m pip list >> "%LOG%" 2>&1
echo [3/7] Dipendenze installate.

REM ---- 4. Test offline -------------------------------------------------
echo [4/7] Test automatici offline...
echo. >> "%LOG%"
echo ==================== [4/7] TEST OFFLINE ==================== >> "%LOG%"
REM Tutti i test, come build.bat e il flusso di GitHub: "unittest discover" non vede
REM quelli scritti per pytest. Niente file .pyc (__pycache__) nella cartella del progetto.
set "PYTHONDONTWRITEBYTECODE=1"
"%VPY%" -m pytest tests\unit -q -p no:cacheprovider >> "%LOG%" 2>&1
if errorlevel 1 (
    echo [4/7] ATTENZIONE: alcuni test offline sono falliti. Vedi il log.
    echo [4/7] ESITO: FALLITI >> "%LOG%"
    set TESTKO=1
) else (
    echo [4/7] Test offline superati.
    echo [4/7] ESITO: TUTTI SUPERATI >> "%LOG%"
)

REM ---- 4b. robots.txt delle fonti --------------------------------------
echo [4b/7] Verifica del robots.txt delle fonti...
echo. >> "%LOG%"
echo ==================== [4b/7] ROBOTS.TXT ==================== >> "%LOG%"
"%VPY%" tools\check_robots.py >> "%LOG%" 2>&1

REM ---- 5. Test live sui provider ---------------------------------------
echo [5/7] Test LIVE sui provider obbligatori (serve internet, alcuni minuti)...
echo. >> "%LOG%"
echo ==================== [5/7] TEST LIVE ==================== >> "%LOG%"
"%VPY%" tools\live_check.py --per-provider 5 >> "%LOG%" 2>&1
if errorlevel 1 (
    echo [5/7] ATTENZIONE: almeno un provider obbligatorio non funziona.
    echo [5/7] ESITO: RELEASE BLOCKER >> "%LOG%"
) else (
    echo [5/7] Tutti i provider obbligatori hanno restituito dati.
    echo [5/7] ESITO: OK >> "%LOG%"
)

REM ---- 5b. Report finale dei test --------------------------------------
echo [5b/7] Generazione del report finale dei test...
echo. >> "%LOG%"
echo ==================== [5b/7] REPORT FINALE ==================== >> "%LOG%"
"%VPY%" tools\report_finale.py >> "%LOG%" 2>&1

REM ---- 6. Build --------------------------------------------------------
echo [6/7] Creazione dell'eseguibile...
echo. >> "%LOG%"
echo ==================== [6/7] BUILD ==================== >> "%LOG%"
REM FAIL CLOSED. Se il programma e' aperto, Windows tiene bloccato
REM dist\ImieiETF.exe: rmdir non lo cancella, PyInstaller si ferma con
REM "Accesso negato" e il file VECCHIO resta al suo posto. Fino al 18/09/2026 qui si
REM controllava solo "il file esiste?": esisteva, era quello di prima, e lo script
REM dichiarava la build riuscita misurandone la dimensione. Ora ogni passaggio e'
REM verificato e al primo dubbio la build si ferma.
tasklist /fi "IMAGENAME eq ImieiETF.exe" 2>nul | find /i "ImieiETF.exe" >nul
if not errorlevel 1 (
    echo [6/7] ERRORE: ImieiETF.exe e' in esecuzione: chiudi il programma e rilancia.
    echo [6/7] ERRORE: EXE in esecuzione, build annullata >> "%LOG%"
    goto :FINE
)
if exist build rmdir /s /q build
if exist "dist\ImieiETF.exe" del /f /q "dist\ImieiETF.exe" >nul 2>&1
if exist "dist\ImieiETF.exe" (
    echo [6/7] ERRORE: il vecchio dist\ImieiETF.exe non si lascia cancellare.
    echo         Chiudi il programma, anche se e' solo ridotto a icona, e rilancia.
    echo [6/7] ERRORE: EXE vecchio bloccato, build annullata >> "%LOG%"
    goto :FINE
)
if exist dist rmdir /s /q dist
"%VPY%" -m PyInstaller --clean --noconfirm build.spec >> "%LOG%" 2>&1
set RC_BUILD=!ERRORLEVEL!
if not "!RC_BUILD!"=="0" (
    echo [6/7] ERRORE: PyInstaller ha restituito !RC_BUILD!. Vedi il log.
    echo [6/7] ERRORE: PyInstaller rc=!RC_BUILD! >> "%LOG%"
    goto :FINE
)
if exist "dist\ImieiETF.exe" (
    for %%A in ("dist\ImieiETF.exe") do set EXESIZE=%%~zA
    echo [6/7] EXE creato: dist\ImieiETF.exe  (!EXESIZE! byte^)
    echo [6/7] EXE creato, !EXESIZE! byte >> "%LOG%"
) else (
    echo [6/7] ERRORE: l'eseguibile non e' stato creato. Vedi il log.
    echo [6/7] ERRORE: EXE assente >> "%LOG%"
    goto :FINE
)

REM ---- 6b. Report finale rigenerato con l'EXE presente -----------------
"%VPY%" tools\report_finale.py >> "%LOG%" 2>&1

REM ---- 7. Avvio di prova dell'EXE --------------------------------------
echo [7/7] Avvio di prova dell'eseguibile...
echo. >> "%LOG%"
echo ==================== [7/7] AVVIO EXE ==================== >> "%LOG%"
dist\ImieiETF.exe --cli --providers >> "%LOG%" 2>&1
set RC_CLI=%ERRORLEVEL%
REM Prova anche l'INTERFACCIA: apre la finestra vera in modalita' offscreen e la
REM chiude subito. Provare solo --cli verificava il motore e NON la GUI, e il
REM 14/09/2026 ha lasciato passare un eseguibile che la finestra non la apriva.
echo. >> "%LOG%"
dist\ImieiETF.exe --selftest-gui >> "%LOG%" 2>&1
set RC_GUI=%ERRORLEVEL%
if not "%RC_CLI%"=="0" (
    echo [7/7] ATTENZIONE: la modalita' a riga di comando ha restituito un errore. Vedi il log.
    echo [7/7] ESITO: ERRORE (cli^) >> "%LOG%"
) else if not "%RC_GUI%"=="0" (
    echo [7/7] ATTENZIONE: l'eseguibile NON apre l'interfaccia grafica. Vedi il log.
    echo [7/7] ESITO: ERRORE (gui^) >> "%LOG%"
) else (
    echo [7/7] L'eseguibile si avvia: riga di comando e interfaccia grafica.
    echo [7/7] ESITO: OK >> "%LOG%"
)

:FINE
echo. >> "%LOG%"
echo ==================== FINE %DATE% %TIME% ==================== >> "%LOG%"
echo.
echo =====================================================
echo  Fatto. Il resoconto completo e' in:
echo  %LOG%
echo =====================================================
echo.
pause
