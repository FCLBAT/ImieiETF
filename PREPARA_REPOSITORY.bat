@echo off
REM ====================================================================
REM  Prepara la cartella da pubblicare su GitHub (il repository pubblico
REM  di ImieiETF). Doppio clic.
REM
REM  La cartella di lavoro NON si pubblica cosi' com'e': contiene anche file
REM  che devono restare sul PC. Questo comando copia in una cartella
REM  SEPARATA, scelta la prima volta, soltanto i file che .gitignore non
REM  esclude: e' quella la cartella da aprire con GitHub Desktop. Le volte
REM  successive la aggiorna (copia i file nuovi o cambiati, toglie quelli
REM  che il progetto non ha piu') senza toccare cio' che appartiene a git.
REM  Prima di copiare controlla che nei file non ci siano il nome utente di
REM  Windows, il nome del computer, percorsi del PC o indirizzi di posta, ne'
REM  dati dei portafogli salvati su questo PC dal programma: li legge soltanto,
REM  senza modificarli, e se un file ne contiene un gruppo di ISIN o alcuni
REM  importi si ferma e dice quale file, senza mai scrivere ISIN o importi.
REM  La prima volta chiede anche il nome utente di GitHub: nella copia, e
REM  mai nella cartella del progetto, lo scrive al posto del segnaposto di
REM  CODE_SIGNING_POLICY.md. Mostra sempre che cosa sta per fare e chiede
REM  conferma.
REM
REM    PREPARA_REPOSITORY.bat                    prepara o aggiorna
REM    PREPARA_REPOSITORY.bat --simula           mostra soltanto che cosa cambierebbe
REM    PREPARA_REPOSITORY.bat --cambia-cartella  sceglie un'altra cartella
REM    PREPARA_REPOSITORY.bat --cambia-utente    cambia il nome utente di GitHub
REM    PREPARA_REPOSITORY.bat --utente NOME      usa questo nome utente di GitHub
REM
REM  Cartella e nome utente sono ricordati fuori dal progetto, nella cartella
REM    %LOCALAPPDATA%\ETFPortfolioAnalyzer-repository
REM  (file cartella_del_repository.txt e utente_github.txt). ETFPortfolioAnalyzer
REM  e' il nome tecnico di ImieiETF e non cambia: la cartella resta quella.
REM  La prima volta propone la cartella Documenti\GitHub\ImieiETF.
REM
REM  Codici di uscita: 0 fatto; 1 errore o risposta mancante; 2 cartella o
REM  .gitignore non validi; 3 dati del PC nei file; 4 cartella con file
REM  estranei; 5 file oltre 100 MB; 6 annullato; 7 nome utente di GitHub
REM  mancante o scritto male; 8 nome utente di GitHub uguale al nome
REM  dell'account di Windows o del computer, non confermato; 9 dati di un
REM  portafoglio salvato su questo PC nei file da pubblicare (non pubblicare:
REM  passa il messaggio all'assistente).
REM  Serve Python (va bene quello gia' usato per compilare il programma).
REM ====================================================================
setlocal
cd /d "%~dp0"
REM niente cartelle __pycache__ nel progetto; testi con gli accenti corretti
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"

set "PY="
if defined ETFPA_PYTHON set "PY="%ETFPA_PYTHON%""
REM si prova davvero ad avviarlo: il nome "python" puo' essere solo il
REM collegamento al Microsoft Store, che non e' Python
if not defined PY (
  py -3 -c "import sys" >nul 2>nul
  if not errorlevel 1 set "PY=py -3"
)
if not defined PY (
  python -c "import sys" >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo.
  echo [ERRORE] Python non trovato su questo PC.
  echo.
  echo   Installa Python 3.12 da https://www.python.org/downloads/
  echo   ^(nella prima finestra dell'installazione metti la spunta su
  echo   "Add python.exe to PATH"^), poi rilancia PREPARA_REPOSITORY.bat.
  echo.
  pause
  exit /b 1
)

%PY% -B tools\prepara_repository.py --chiedi %*
set "ESITO=%errorlevel%"
echo.
pause
exit /b %ESITO%
