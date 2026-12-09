@echo off
REM ====================================================================
REM  Versione "a cartella" e installatore di ImieiETF
REM
REM  Lo chiamano build.bat e COMPILA_SU_QUESTO_PC.bat DOPO aver creato
REM  dist\ImieiETF.exe (versione portatile a file unico):
REM     tools\crea_installatore.bat "<python.exe>" "<cartella di lavoro>"
REM
REM  1. compila la versione a cartella (si avvia piu' in fretta perche' non
REM     si scompatta a ogni avvio) in <lavoro>\cartella\ImieiETF
REM     e la prova senza finestra (--selftest-gui);
REM  2. con Inno Setup 6 (gratuito, https://jrsoftware.org/isinfo.php) e
REM     installer\ImieiETF.iss crea dist\ImieiETF_Setup_<versione>.exe.
REM     Senza Inno Setup questo passo si salta. Dalla 1.12.0 subito dopo
REM     toglie gli spazi con cui Inno Setup riempie nome e versione
REM     dell'installatore (tools\taglia_versione_installatore.py).
REM ====================================================================
setlocal
cd /d "%~dp0.."
set "PY=%~1"
set "LAVORO=%~2"
if not defined PY set "PY=python"
if not defined LAVORO set "LAVORO=%TEMP%\etfpa-build"
set "CARTELLA=%LAVORO%\cartella\ImieiETF"

set "VER="
for /f "tokens=2 delims==" %%v in ('findstr /b /c:"APP_VERSION" app\config.py') do set "VER=%%v"
if not defined VER (
  echo [ERRORE] Versione non trovata in app\config.py
  exit /b 1
)
set "VER=%VER: =%"
set "VER=%VER:"=%"

echo.
echo [Installatore 1/2] Versione a cartella %VER%...
set "ETFPA_BUILD_CARTELLA=1"
"%PY%" -m PyInstaller --clean --noconfirm --log-level WARN --workpath "%LAVORO%\lavoro_cartella" --distpath "%LAVORO%\cartella" build.spec
set "ETFPA_BUILD_CARTELLA="
if not exist "%CARTELLA%\ImieiETF.exe" (
  echo [ERRORE] Versione a cartella non creata.
  exit /b 1
)
"%CARTELLA%\ImieiETF.exe" --selftest-gui > "%LAVORO%\selftest_cartella.txt" 2>&1
if errorlevel 1 (
  type "%LAVORO%\selftest_cartella.txt"
  echo [ERRORE] La prova della versione a cartella non e' riuscita.
  exit /b 1
)
echo   OK: la versione a cartella si avvia e supera la prova.

set "ISCC="
for /f "delims=" %%i in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%i"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC (
  echo [Installatore 2/2] Inno Setup 6 non trovato: installatore non creato.
  echo                    Per crearlo installa Inno Setup 6 da https://jrsoftware.org/isdl.php
  echo                    e rilancia. L'eseguibile portatile e' comunque pronto.
  exit /b 0
)
echo [Installatore 2/2] Installatore con Inno Setup...
if exist "dist\ImieiETF_Setup_%VER%.exe" del /f /q "dist\ImieiETF_Setup_%VER%.exe"
"%ISCC%" /Q "/DAppVer=%VER%" "/DSorgente=%CARTELLA%" "/DUscita=%CD%\dist" installer\ImieiETF.iss
if not exist "dist\ImieiETF_Setup_%VER%.exe" (
  echo [ERRORE] Installatore non creato: leggi i messaggi qui sopra.
  exit /b 1
)
REM  Inno Setup scrive nome e versione dell'installatore (quelli che si leggono
REM  nelle Proprieta' del file, scheda Dettagli) seguiti da spazi di
REM  riempimento: qui si accorciano dove finiscono davvero,
REM  cosi' l'installatore creato su questo PC e' uguale a quello pubblicato.
if exist "tools\taglia_versione_installatore.py" (
  "%PY%" tools\taglia_versione_installatore.py "dist\ImieiETF_Setup_%VER%.exe" --nome "ImieiETF" --versione %VER%
  if errorlevel 1 (
    echo [ERRORE] Nome o versione dell'installatore non corretti: leggi i messaggi qui sopra.
    exit /b 1
  )
)
echo   FATTO: dist\ImieiETF_Setup_%VER%.exe
exit /b 0
