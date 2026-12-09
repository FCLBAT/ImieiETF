# Privacy policy — ImieiETF

*English below · [Italiano](#informativa-sulla-privacy)*

ImieiETF is a free, non-commercial desktop program for Windows. It has no
user accounts, no advertising, no analytics and no telemetry. The author receives **no
data at all** from the people who use it.

## What stays on your computer

Everything you enter or import (portfolios, quantities, broker files, settings) is stored
only on your computer. In the versions downloaded from the project page (setup program
and portable program):

* data, cache, exports and logs: `%LOCALAPPDATA%\ETFPortfolioAnalyzer`
* interface preferences: the Windows registry key `HKCU\Software\ETFPortfolioAnalyzer`

ETFPortfolioAnalyzer is the technical name of ImieiETF (the name the program was born
with): it does not change, so after an update you find all your data and settings.

The interface preferences include the language you chose and whether the program should
ask for it every time it starts: like everything else, they never leave your computer.

The files you create yourself ("Save portfolio", the Excel/CSV export, the PDF report)
are written where you choose: the program only proposes a folder. The version installed
from the Microsoft Store keeps its files in a folder of its own: see
[Microsoft Store version](#microsoft-store-version).

Nothing is uploaded. When you uninstall the version installed with the setup program,
it asks whether to delete these data too.

## Which sites the program contacts, and what it sends

To show the composition of your ETFs the program downloads **public** information. It
sends only what is needed to ask for it: the **ISIN code** of the fund (never your
quantities, amounts or portfolio) and the program's technical name as User-Agent
(`ETFPortfolioAnalyzer/<version>`). Like any connection on the internet, the sites see
your IP address. To find out which issuer an ETF belongs to, J.P. Morgan (only for ISINs
that begin with IE or LU) and Invesco are asked about one ISIN at a time: they may
therefore also receive the ISIN of an ETF of another issuer (for example Franklin
Templeton, VanEck, UBS, WisdomTree or Fidelity) or of one that no issuer recognises. No
amounts are ever sent.

| Purpose | Sites |
| --- | --- |
| Fund data and holdings published by the issuers | iShares/BlackRock, Vanguard, Amundi, SPDR (State Street), Invesco, J.P. Morgan AM, Franklin Templeton, VanEck, HSBC and other issuers' public pages |
| Xtrackers catalogue (site maps published for search engines) | etf.deutsche-am.com |
| Exchange rates | European Central Bank (ecb.europa.eu) |
| News headlines | the public RSS feeds listed in the window opened by "ETF news" in the program, "Sources..." button (specialised press, ESMA, Börse Frankfurt…) |

The program reads each site's `robots.txt` and does not open pages the site excludes.
Xtrackers, UBS, WisdomTree and Fidelity are updated only from files that **you** download
from their sites ("Manual import").

## When the program connects

* when you press an update button or open a feature that needs fresh data;
* at start-up, if the last check was on another day or more than 6 hours ago. You can
  switch this off with the check box in the main window.

## Microsoft Store version

The version installed from the Microsoft Store collects nothing either, and contacts
the same sites in the same way. Only the place where it keeps its files is different:
it is the folder that Windows assigns to the app, separate from the data of the other
versions, which the Store version neither reads nor changes.

* data, cache and logs:
  `%LOCALAPPDATA%\Packages\<package family name>\LocalCache\ETFPortfolioAnalyzer`
  (in the program, the "Open downloaded files folder" button of the "Data sources" tab
  opens its `cache\raw` subfolder in File Explorer)
* interface preferences: the file `impostazioni.ini` in that folder, not the registry
* files you create yourself ("Save portfolio", exports, PDF reports): where you choose;
  the program proposes your Documents folder

Windows does not include that folder in its backup of app data. If your Documents folder
is synchronised with a cloud service (for example OneDrive), the files you save there
follow the rules of that service.

**Uninstalling.** When you uninstall the Store version, Windows deletes that folder
with everything in it (the portfolio kept by the program and its safety copies, cache,
preferences) without asking. The files you saved yourself, for example in Documents, are
not touched: to keep a portfolio, save it with "Save portfolio" before uninstalling.

Microsoft may collect installation and crash data for Store apps under its own privacy
statement; the program itself sends nothing.

## Contact

Questions and reports: the project's GitHub page ("Issues").

---

## Informativa sulla privacy

ImieiETF è un programma gratuito e senza scopo di lucro per Windows. Non
ha account, pubblicità, statistiche d'uso né telemetria. L'autore **non riceve alcun
dato** da chi lo usa.

### Cosa resta sul tuo computer

Tutto quello che inserisci o importi (portafogli, quantità, file del broker,
impostazioni) resta solo sul tuo computer. Nelle versioni scaricate dalla pagina del
progetto (programma di installazione e programma portatile):

* dati, cache, export e log: `%LOCALAPPDATA%\ETFPortfolioAnalyzer`
* preferenze dell'interfaccia: chiave di registro `HKCU\Software\ETFPortfolioAnalyzer`

ETFPortfolioAnalyzer è il nome tecnico di ImieiETF (il nome con cui è nato il programma):
non cambia, così chi aggiorna il programma ritrova tutti i suoi dati e le sue impostazioni.

Fra le preferenze dell'interfaccia ci sono la lingua che hai scelto e la scelta di
fartela chiedere a ogni avvio del programma: come tutto il resto, non escono dal tuo
computer.

I file che crei tu («Salva portafoglio», l'esportazione in Excel/CSV, il report PDF)
vengono scritti dove scegli tu: il programma propone soltanto una cartella. La versione
installata dal Microsoft Store tiene i suoi file in una cartella propria: vedi
[Versione del Microsoft Store](#versione-del-microsoft-store).

Non viene caricato niente. Quando disinstalli la versione installata con il programma
di installazione ti viene chiesto se cancellare anche questi dati.

### Quali siti contatta il programma e cosa invia

Per mostrare la composizione dei tuoi ETF il programma scarica informazioni
**pubbliche**. Invia solo quello che serve per chiederle: il **codice ISIN** del fondo
(mai quantità, importi o il tuo portafoglio) e il nome tecnico del programma come
User-Agent (`ETFPortfolioAnalyzer/<versione>`). Come per ogni collegamento a internet, i
siti vedono il tuo indirizzo IP. Per sapere di quale emittente è un ETF, a J.P. Morgan
(solo per gli ISIN che iniziano con IE o LU) e a Invesco si chiede un ISIN alla volta:
possono quindi ricevere anche l'ISIN di un ETF di un altro emittente (per esempio Franklin
Templeton, VanEck, UBS, WisdomTree o Fidelity) o di uno che nessun emittente riconosce. Gli
importi non vengono mai inviati.

| A cosa serve | Siti |
| --- | --- |
| Dati e posizioni dei fondi pubblicati dagli emittenti | pagine pubbliche di iShares/BlackRock, Vanguard, Amundi, SPDR (State Street), Invesco, J.P. Morgan AM, Franklin Templeton, VanEck, HSBC e altri emittenti |
| Catalogo Xtrackers (mappe del sito pubblicate per i motori di ricerca) | etf.deutsche-am.com |
| Cambi | Banca Centrale Europea (ecb.europa.eu) |
| Titoli delle notizie | i feed RSS pubblici elencati nella finestra che si apre con «Notizie ETF» nel programma, pulsante «Fonti...» (stampa specializzata, ESMA, Börse Frankfurt…) |

Il programma legge il `robots.txt` di ogni sito e non apre le pagine che il sito
esclude. Xtrackers, UBS, WisdomTree e Fidelity si aggiornano solo dai file che scarichi
**tu** dai loro siti («Import manuale»).

### Quando si collega

* quando premi un pulsante di aggiornamento o apri una funzione che ha bisogno di dati
  freschi;
* all'avvio, se l'ultimo controllo è di un altro giorno o ha più di 6 ore. Puoi
  disattivarlo nella finestra principale («All'avvio controlla le fonti…»).

### Versione del Microsoft Store

Nemmeno la versione installata dal Microsoft Store raccoglie dati, e contatta gli stessi
siti allo stesso modo. Cambia solo il posto in cui tiene i suoi file: è la cartella che
Windows assegna all'app, separata dai dati delle altre versioni, che la versione dello
Store non legge e non modifica.

* dati, cache e log:
  `%LOCALAPPDATA%\Packages\<nome di famiglia del pacchetto>\LocalCache\ETFPortfolioAnalyzer`
  (nel programma, il pulsante «Apri cartella file scaricati» della scheda «Fonti dati»
  ne apre la sottocartella `cache\raw` in Esplora file)
* preferenze dell'interfaccia: il file `impostazioni.ini` in quella cartella, non il
  registro
* file che crei tu («Salva portafoglio», esportazioni, report PDF): dove scegli tu; il
  programma propone la tua cartella Documenti

Windows non comprende quella cartella nel suo backup dei dati delle app. Se la tua
cartella Documenti è sincronizzata con un servizio in rete (per esempio OneDrive), i
file che salvi lì seguono le regole di quel servizio.

**Disinstallazione.** Quando disinstalli la versione dello Store, Windows cancella
quella cartella con tutto il contenuto (il portafoglio tenuto dal programma e le sue
copie di sicurezza, cache, preferenze) senza chiedere nulla. I file che hai salvato tu,
per esempio in Documenti, non vengono toccati: per conservare un portafoglio salvalo
con «Salva portafoglio» prima di disinstallare.

Microsoft può raccogliere dati di installazione e di errore delle app dello Store
secondo la propria informativa; il programma da solo non invia niente.

### Contatti

Domande e segnalazioni: la pagina GitHub del progetto («Issues»).
