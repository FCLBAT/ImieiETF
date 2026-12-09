@echo off
REM ====================================================================
REM  Ricompila ImieiETF quando la cartella del progetto ha
REM  un percorso troppo lungo per contenere l'ambiente Python (limite di 260
REM  caratteri di Windows). L'ambiente sta in %LOCALAPPDATA%\etfpa-venv e i
REM  file di lavoro della compilazione in %TEMP%\etfpa-build: percorsi brevi,
REM  validi su qualunque PC. Al primo avvio l'ambiente si crea da solo, con
REM  le versioni di requirements-versioni.txt.
REM  Risultato:
REM    dist\ImieiETF.exe                 versione portatile
REM    dist\ImieiETF_Setup_<ver>.exe     installatore (serve Inno
REM                                      Setup 6, gratuito)
REM ====================================================================
setlocal
cd /d "%~dp0"
set "VENV=%LOCALAPPDATA%\etfpa-venv"
set "LAVORO=%TEMP%\etfpa-build"

if not exist "%VENV%\Scripts\python.exe" (
  where python >nul 2>nul
  if errorlevel 1 (
    echo [ERRORE] Python non trovato nel PATH. Installa Python 3.12 da https://www.python.org/downloads/
    pause
    exit /b 1
  )
  echo [0/3] Creazione dell'ambiente Python in "%VENV%" ...
  python -m venv "%VENV%"
  if errorlevel 1 (
    echo [ERRORE] Creazione dell'ambiente Python non riuscita.
    pause
    exit /b 1
  )
  "%VENV%\Scripts\python.exe" -m pip install --upgrade pip --quiet
  "%VENV%\Scripts\python.exe" -m pip install -r requirements.txt -c requirements-versioni.txt --quiet
  if errorlevel 1 (
    echo [ERRORE] Installazione delle dipendenze non riuscita.
    pause
    exit /b 1
  )
)

tasklist /fi "IMAGENAME eq ImieiETF.exe" 2>nul | find /i "ImieiETF.exe" >nul
if not errorlevel 1 (
  echo [ERRORE] ImieiETF.exe e' aperto: chiudilo e rilancia.
  pause
  exit /b 1
)

echo [1/3] Test automatici...
REM Niente file .pyc (__pycache__) nella cartella del progetto, come sulle macchine di GitHub
set "PYTHONDONTWRITEBYTECODE=1"
"%VENV%\Scripts\python.exe" -m pytest tests\unit -q -p no:cacheprovider
if errorlevel 1 (
  echo [ATTENZIONE] Alcuni test non sono passati: compilazione annullata.
  pause
  exit /b 1
)

echo [2/3] Compilazione della versione portatile...
"%VENV%\Scripts\python.exe" -m PyInstaller --clean --noconfirm --workpath "%LAVORO%" build.spec
if not exist "dist\ImieiETF.exe" (
  echo [ERRORE] eseguibile non creato
  pause
  exit /b 1
)
echo FATTO: dist\ImieiETF.exe
echo Prova dell'interfaccia dell'eseguibile, senza finestra...
dist\ImieiETF.exe --selftest-gui > "%LAVORO%\selftest.txt" 2>&1
type "%LAVORO%\selftest.txt"

echo [3/3] Versione a cartella e installatore...
call tools\crea_installatore.bat "%VENV%\Scripts\python.exe" "%LAVORO%"
pause
