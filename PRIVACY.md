# Privacy policy — ImieiETF

*English below · [Italiano](#informativa-sulla-privacy)*

ImieiETF is a free, non-commercial desktop program for Windows. It has no
user accounts, no advertising, no analytics and no telemetry. The author receives **no
data at all** from the people who use it. Two features involve GitHub, the site that hosts
the project: the check for a new version and *Report a problem* (see
[GitHub: new versions and problem reports](#github-new-versions-and-problem-reports)).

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
are written where you choose: the program only proposes a folder. They contain the ISINs and
the amounts of your portfolio: share them only with people you trust. Since version 1.14.0
they contain no folder of your PC, only the names of the files. A CSV or Excel export, or a
saved portfolio, made with an earlier version may contain full paths, and with them your
Windows user name: before sharing one, create it again with the new version. The version installed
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
| Number of the latest version of the program, at most once a day (not in the Microsoft Store edition); no ISIN is sent | GitHub (api.github.com) |

The program reads each site's `robots.txt` and does not open pages the site excludes.
Xtrackers, UBS, WisdomTree and Fidelity are updated only from files that **you** download
from their sites ("Manual import").

## When the program connects

* when you press an update button or open a feature that needs fresh data;
* at start-up, if the last check was on another day or more than 6 hours ago. You can
  switch this off with the check box in the main window;
* a few seconds after the main window opens, at most once a day, to ask GitHub for the
  number of the latest version (not if by then you have already chosen offline mode, and
  not in the Microsoft Store edition; you can switch it off in *Settings*), and whenever you
  choose *Help > Check for updates…*.

## GitHub: new versions and problem reports

**Check for a new version.** At most once a day, after the main window opens, the
program asks GitHub (`api.github.com`) for the number of the latest published version
of ImieiETF; *Help > Check for updates…* asks straight away. It reads only the version
number and the address of its download page. GitHub receives a normal request, like any
other site: it sees your IP address and the program's User-Agent
(`ETFPortfolioAnalyzer/<version>`, which includes the version you use). It receives
nothing else: no ISIN, no amounts, no portfolio, no identifier of you or of your
computer. As with every site, the program first reads GitHub's `robots.txt`. GitHub
handles the request under its own privacy statement.

You can switch the check off in *Settings*: clear the box "Check once a day for a new
version". In offline mode the automatic check does not start (*Help > Check for updates…*
still checks, even in offline mode and with the box cleared, because you ask for it), and
the Microsoft Store edition never checks: there, updates come from the Microsoft Store.
The program never downloads or installs anything by itself: when there is a new version
it only tells you, and "Open the download page" opens that page in your browser.

**Report a problem.** *Help > Report a problem…*, and the *Report a problem* link next to
a warning about an automatic source that does not work, open your browser on the page of
a new issue of the project on GitHub. The program sends nothing by itself: **you**
decide whether to send the report, and to send it you need a GitHub account (free).
Issues are **public**: anyone can read them. From a warning, the page opens with a short
title and text already written, which contain the version of the program, the issuer,
the ISIN of that ETF, the text of the warning and the date: never amounts, other ISINs,
file names or paths of your PC. Check the text before sending it. When the page opens,
that text reaches GitHub as part of the page address; it becomes public only if you send
the report.

**The weekly sentinel.** For those who follow the project: once a week an automatic
check, the *sentinel*, runs for the project on GitHub's servers (GitHub Actions). It
tries two ETFs of each issuer with automatic downloads, chosen among those already written
in the project, to find out whether a site has changed, and if an issuer fails twice in a
row it opens a public issue. It has nothing to do with the program on your PC and does
not touch anyone's data.

## Microsoft Store version

The version installed from the Microsoft Store collects nothing either, and contacts
the same sites in the same way, except GitHub: it does not check for new versions,
because its updates come from the Microsoft Store. Only the place where it keeps its
files is different: it is the folder that Windows assigns to the app, separate from the
data of the other versions, which the Store version neither reads nor changes.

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

Questions and reports: the project's GitHub page ("Issues"), or *Help > Report a
problem…* in the program. Security problems go in a private report, not in a public
issue: see [SECURITY.md](SECURITY.md).

---

## Informativa sulla privacy

ImieiETF è un programma gratuito e senza scopo di lucro per Windows. Non
ha account, pubblicità, statistiche d'uso né telemetria. L'autore **non riceve alcun
dato** da chi lo usa. Due funzioni riguardano GitHub, il sito che ospita il progetto: il
controllo delle versioni nuove e «Segnala un problema» (vedi
[GitHub: versioni nuove e segnalazioni](#github-versioni-nuove-e-segnalazioni)).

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
vengono scritti dove scegli tu: il programma propone soltanto una cartella. Contengono gli
ISIN e gli importi del tuo portafoglio: dalli solo a persone di fiducia. Dalla versione
1.14.0 non contengono nessuna cartella del tuo PC, solo i nomi dei file. Un'esportazione
CSV o Excel, o un portafoglio salvato, fatti con una versione precedente possono contenere
percorsi interi, e con questi il tuo nome utente di Windows: prima di darne uno a qualcuno
ricrealo con la versione nuova. La versione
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
| Numero dell'ultima versione del programma, al massimo una volta al giorno (non nell'edizione del Microsoft Store); nessun ISIN viene inviato | GitHub (api.github.com) |

Il programma legge il `robots.txt` di ogni sito e non apre le pagine che il sito
esclude. Xtrackers, UBS, WisdomTree e Fidelity si aggiornano solo dai file che scarichi
**tu** dai loro siti («Import manuale»).

### Quando si collega

* quando premi un pulsante di aggiornamento o apri una funzione che ha bisogno di dati
  freschi;
* all'avvio, se l'ultimo controllo è di un altro giorno o ha più di 6 ore. Puoi
  disattivarlo nella finestra principale («All'avvio controlla le fonti…»);
* pochi secondi dopo l'apertura della finestra principale, al massimo una volta al giorno,
  per chiedere a GitHub il numero dell'ultima versione (non se in quel momento hai già
  scelto la Modalità offline, e non nell'edizione del Microsoft Store; si spegne in
  *Impostazioni*), e ogni volta che scegli *Aiuto > Controlla aggiornamenti…*.

### GitHub: versioni nuove e segnalazioni

**Controllo delle versioni nuove.** Al massimo una volta al giorno, dopo l'apertura della
finestra principale, il programma chiede a GitHub (`api.github.com`) il numero
dell'ultima versione pubblicata di ImieiETF; *Aiuto > Controlla aggiornamenti…* lo chiede
subito. Legge solo il numero della versione e l'indirizzo della sua pagina di download.
GitHub riceve una normale richiesta, come ogni altro sito: vede il tuo indirizzo IP e lo
User-Agent del programma (`ETFPortfolioAnalyzer/<versione>`, che contiene la versione che
usi). Non riceve nient'altro: nessun ISIN, nessun importo, nessun portafoglio, nessun
identificativo tuo o del tuo computer. Come per ogni sito, il programma legge prima il
`robots.txt` di GitHub. GitHub tratta la richiesta secondo la propria informativa sulla
privacy.

Il controllo si spegne in *Impostazioni*: togli il segno dalla casella «Controlla una
volta al giorno se c'è una versione nuova». In Modalità offline il controllo automatico
non parte (*Aiuto > Controlla aggiornamenti…* controlla comunque, anche in Modalità
offline e con la casella spenta, perché lo chiedi tu), e l'edizione del Microsoft Store
non controlla mai: lì gli aggiornamenti arrivano dal Microsoft Store. Il programma non
scarica e non installa mai nulla da solo: quando c'è una versione nuova si limita a
dirlo, e «Apri la pagina di download» apre quella pagina nel tuo browser.

**Segnala un problema.** *Aiuto > Segnala un problema…*, e il collegamento «Segnala un
problema» accanto a un avviso che dice che una fonte automatica non funziona, aprono nel
browser la pagina di una segnalazione nuova del progetto su GitHub. Il programma da solo
non invia nulla: sei **tu** a decidere se inviare la segnalazione, e per inviarla serve
un account GitHub (gratuito). Le segnalazioni sono **pubbliche**: chiunque può leggerle.
Da un avviso la pagina si apre con un titolo e un testo brevi già scritti, che
contengono la versione del programma, l'emittente, l'ISIN di quell'ETF, il testo
dell'avviso e la data: mai importi, altri ISIN, nomi di file o percorsi del tuo PC.
Controlla il testo prima di inviarlo. Quando la pagina si apre, quel testo arriva a
GitHub dentro l'indirizzo della pagina; diventa pubblico solo se invii la segnalazione.

**La sentinella settimanale.** Per chi segue il progetto: una volta alla settimana un
controllo automatico, la *sentinella*, gira per il progetto sui server di GitHub (GitHub
Actions). Prova due ETF per ogni emittente con download automatico, scelti fra quelli già
scritti nel progetto, per scoprire se un sito è cambiato, e se un emittente non funziona
due volte di fila apre una segnalazione pubblica. Non ha niente a che fare con il
programma sul tuo PC e non tocca i dati di nessuno.

### Versione del Microsoft Store

Nemmeno la versione installata dal Microsoft Store raccoglie dati, e contatta gli stessi
siti allo stesso modo, tranne GitHub: non controlla se ci sono versioni nuove, perché i
suoi aggiornamenti arrivano dal Microsoft Store. Cambia solo il posto in cui tiene i suoi
file: è la cartella che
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

Domande e segnalazioni: la pagina GitHub del progetto («Issues»), oppure *Aiuto > Segnala
un problema…* nel programma. I problemi di sicurezza vanno in una segnalazione privata,
non in una segnalazione pubblica: vedi [SECURITY.md](SECURITY.md).
