@echo off
REM Riesegue SOLO i test offline e i test live sui provider (niente build).
REM Doppio clic. Output in _log_provider.txt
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
set LOG=%~dp0_log_provider.txt
echo Riprova provider del %DATE% %TIME% > "%LOG%"
echo.
echo  Test offline...
REM Tutti i test (pytest, come build.bat); niente file .pyc nella cartella del progetto
set "PYTHONDONTWRITEBYTECODE=1"
".venv\Scripts\python.exe" -m pytest tests\unit -q -p no:cacheprovider >> "%LOG%" 2>&1
echo  Test LIVE sui provider obbligatori (alcuni minuti)...
".venv\Scripts\python.exe" tools\live_check.py --per-provider 5 >> "%LOG%" 2>&1
echo.
echo  Fatto. Riepilogo:
echo.
".venv\Scripts\python.exe" -c "import io,sys; t=io.open(r'%LOG%',encoding='utf-8',errors='replace').read(); [print(l) for l in t.splitlines() if ('OK ' in l or 'FALLITO' in l or 'ANOMALIA' in l or 'BLOCCATO' in l or 'SOLO_IMPORT' in l or ' passed' in l or ' failed' in l or l.startswith(('FAILED ', 'ERROR ')) or 'per provider' in l or 'RELEASE' in l)]"
echo.
pause
