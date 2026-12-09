@echo off
REM Mostra la composizione di UN ETF come la vede il programma, nella stessa
REM forma in cui la pubblica l'emittente: percentuali dentro l'ETF e data del dato.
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
echo.
echo  Confronto di un singolo ETF con la pagina ufficiale dell'emittente.
echo.
set /p ISIN=  ISIN dell'ETF (es. IE00B4L5Y983):
if "%ISIN%"=="" goto :fine
echo.
set /p FORZA=  Riscaricare il dato anche se in cache? (s/n):
set OPT=
if /i "%FORZA%"=="s" set OPT=--forza
echo.
".venv\Scripts\python.exe" tools\confronta_etf.py %ISIN% %OPT%
:fine
echo.
pause
