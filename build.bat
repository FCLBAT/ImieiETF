@echo off
REM ====================================================================
REM  ImieiETF - creazione dell'eseguibile Windows
REM  Fai doppio clic su questo file oppure eseguilo dal Prompt dei comandi.
REM
REM  Risultato:  dist\ImieiETF.exe                (portatile)
REM              dist\ImieiETF_Setup_<ver>.exe    (installatore,
REM              solo se e' installato Inno Setup 6, gratuito)
REM  L'EXE funziona anche su PC dove Python NON e' installato.
REM ====================================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo.
echo ================================================================
echo   ImieiETF - build Windows
echo ================================================================
echo.

REM ---- 1. Verifica Python -------------------------------------------
where python >nul 2>nul
if errorlevel 1 (
    echo [ERRORE] Python non trovato nel PATH.
    echo Installa Python 3.10 o superiore da https://www.python.org/downloads/
    echo Durante l'installazione spunta "Add Python to PATH".
    pause
    exit /b 1
)
for /f "tokens=2" %%v in ('python --version 2^>^&1') do set PYVER=%%v
echo [1/6] Python trovato: !PYVER!

REM ---- 2. Ambiente virtuale ----------------------------------------
if not exist ".venv\Scripts\python.exe" (
    echo [2/6] Creazione ambiente virtuale .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERRORE] Creazione dell'ambiente virtuale fallita.
        pause
        exit /b 1
    )
) else (
    echo [2/6] Ambiente virtuale gia' presente.
)
call .venv\Scripts\activate.bat

REM ---- 3. Dipendenze ------------------------------------------------
echo [3/6] Installazione dipendenze (puo' richiedere qualche minuto)...
python -m pip install --upgrade pip --quiet
python -m pip install -r requirements.txt -c requirements-versioni.txt --quiet
if errorlevel 1 (
    echo [ERRORE] Installazione delle dipendenze fallita.
    pause
    exit /b 1
)

REM ---- 4. Test ------------------------------------------------------
echo [4/6] Esecuzione dei test automatici (senza rete)...
REM Niente file .pyc (__pycache__) nella cartella del progetto, come sulle macchine di GitHub
set "PYTHONDONTWRITEBYTECODE=1"
python -m pytest tests\unit -q -p no:cacheprovider
if errorlevel 1 (
    echo.
    echo [ATTENZIONE] Alcuni test non sono passati.
    set /p CONT="Vuoi continuare comunque con la build? (s/n): "
    if /i not "!CONT!"=="s" exit /b 1
)

REM ---- 5. Pulizia ---------------------------------------------------
REM Windows blocca l'EXE mentre il programma e' aperto: senza questo controllo
REM rmdir fallisce in silenzio, PyInstaller si ferma con "Accesso negato" e in
REM dist resta l'eseguibile VECCHIO. Meglio fermarsi che consegnare il vecchio.
echo [5/6] Pulizia build precedenti...
tasklist /fi "IMAGENAME eq ImieiETF.exe" 2>nul | find /i "ImieiETF.exe" >nul
if not errorlevel 1 (
    echo [ERRORE] ImieiETF.exe e' in esecuzione.
    echo Chiudi il programma, anche se e' solo ridotto a icona, e rilancia questa build.
    pause
    exit /b 1
)
if exist build rmdir /s /q build
if exist "dist\ImieiETF.exe" del /f /q "dist\ImieiETF.exe" >nul 2>&1
if exist "dist\ImieiETF.exe" (
    echo [ERRORE] Il vecchio dist\ImieiETF.exe non si lascia cancellare.
    echo Chiudi tutto cio' che lo sta usando e rilancia.
    pause
    exit /b 1
)
if exist dist rmdir /s /q dist

REM ---- 6. PyInstaller ----------------------------------------------
echo [6/6] Creazione dell'eseguibile...
pyinstaller --clean --noconfirm build.spec
if errorlevel 1 (
    echo [ERRORE] La build e' fallita. Leggi i messaggi qui sopra.
    pause
    exit /b 1
)

echo.
if exist "dist\ImieiETF.exe" (
    echo ================================================================
    echo   BUILD COMPLETATA
    echo   File: %cd%\dist\ImieiETF.exe
    for %%A in ("dist\ImieiETF.exe") do echo   Dimensione: %%~zA byte
    echo ================================================================
    echo.
    echo Avvio di prova dell'eseguibile in modalita' testuale...
    dist\ImieiETF.exe --cli --providers
    if errorlevel 1 (
        echo [ATTENZIONE] L'eseguibile ha restituito un errore.
    ) else (
        echo [OK] L'eseguibile si avvia correttamente.
    )
) else (
    echo [ERRORE] dist\ImieiETF.exe non e' stato creato.
    pause
    exit /b 1
)

REM ---- 7. Versione a cartella e installatore (dalla 1.8.0) ---------
REM I file di lavoro stanno in %TEMP%\etfpa-build, fuori dal progetto.
echo.
echo Versione a cartella e installatore (serve Inno Setup 6)...
call tools\crea_installatore.bat "%cd%\.venv\Scripts\python.exe" "%TEMP%\etfpa-build"
echo.
pause
