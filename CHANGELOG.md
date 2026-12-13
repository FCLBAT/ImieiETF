# Novità di ogni versione (changelog)

*This file is in Italian. Each release page on GitHub has a short description in English,
and the program's built-in guide (key F1) opens with a "What's new" note for each version,
in English, Italian, French, German and Spanish.*

Le versioni da scaricare sono nella pagina [Releases](../../releases). Le date sono
scritte come giorno/mese/anno. Le versioni fino alla 1.12.0 non sono state pubblicate su
GitHub: sono elencate per raccontare come è cresciuto il programma.

## 1.14.0 (12/12/2026): avviso di versione nuova, «Segnala un problema», sentinella settimanale

- **Avviso di versione nuova.** Una volta al giorno al massimo, dopo l'apertura della
  finestra principale e senza rallentarla, il programma chiede a GitHub soltanto il numero
  dell'ultima versione pubblicata. Se ce n'è una più recente compare la finestra
  «Versione nuova disponibile», con tre pulsanti: «Apri la pagina di download» (apre nel
  browser la pagina della versione nuova), «Non ora» e «Salta questa versione». Il
  programma non scarica e non installa nulla da solo: per aggiornare si installa la
  versione nuova sopra la vecchia, come sempre. Con il menu Aiuto > Controlla
  aggiornamenti… il controllo si fa subito, anche se oggi è già stato fatto, e la risposta
  compare sempre. A GitHub non arriva nulla del portafoglio: riceve una normale richiesta,
  come ogni sito (indirizzo IP e nome tecnico del programma), e nient'altro; i dettagli
  sono nell'[informativa sulla privacy](PRIVACY.md).
- **Il controllo si spegne in Impostazioni**, con la casella «Controlla una volta al
  giorno se c'è una versione nuova». Il controllo automatico parte una sola volta, pochi
  secondi dopo l'apertura, e non avviene se in quel momento è già stata scelta la Modalità
  offline (quello del menu sì, anche con la casella spenta), né nell'edizione del Microsoft
  Store, dove gli aggiornamenti arrivano dallo Store: lì la casella non c'è, e Aiuto >
  Controlla aggiornamenti… risponde «In questa edizione gli aggiornamenti arrivano dal
  Microsoft Store.» senza collegarsi a nulla.
- **«Segnala un problema».** La voce Aiuto > Segnala un problema… apre nel browser la
  pagina di una segnalazione nuova del progetto su GitHub, con il modello già pronto.
  Accanto agli avvisi che dicono che la fonte automatica di un ETF non funziona (download
  non riuscito per una risposta di errore del sito, file della fonte non leggibile o non
  valido; non i problemi di collegamento o gli errori che possono dipendere dal PC), e solo
  a quelli, c'è il collegamento «Segnala un problema»: apre una segnalazione con titolo e
  testo già scritti, brevi, nella lingua del programma, con la versione del programma,
  l'emittente, l'ISIN di quell'ETF, il testo dell'avviso e la data. Mai importi, altri
  ISIN, nomi di file o percorsi del PC. La segnalazione la invii tu, dopo averla
  controllata: è pubblica, come ricorda la frase in cima al testo (la vede solo chi
  scrive), e per inviarla serve un account GitHub gratuito.
- **Sentinella settimanale del progetto.** Ogni lunedì un controllo automatico su GitHub
  Actions prova 2 ETF per ognuno dei nove emittenti con download automatico (iShares,
  Amundi, SPDR, HSBC, Vanguard, J.P. Morgan, Franklin Templeton, VanEck, Invesco), un
  azionario e uno obbligazionario dove l'emittente ne ha, con lo stesso percorso del
  programma: riconoscimento dell'ISIN, download, lettura e controlli, con le stesse regole
  verso i siti (robots.txt, nome del programma, pause). Un emittente che non funziona
  viene riprovato dopo 15 minuti; se non funziona due volte di fila, la sentinella apre
  una segnalazione pubblica con l'etichetta `sentinella` (o aggiunge un commento a quella
  già aperta) e la chiude quando l'emittente torna a funzionare. Se invece non funziona
  nessun emittente, la prova non vale (quasi sempre è la rete della macchina di GitHub):
  la corsa finisce con un errore e le segnalazioni restano come sono. Così un sito che
  cambia si scopre anche prima che qualcuno lo segnali. La sentinella gira sui server di
  GitHub e non tocca i dati di nessun utente.
- **Nessun dato del PC nei file che condividi.** Le esportazioni in CSV ed Excel e i file di
  «Salva portafoglio» potevano contenere percorsi interi, e con questi il nome dell'utente
  di Windows: ora contengono solo i nomi dei file. Quelli creati con le versioni
  precedenti possono contenerlo ancora: prima di condividerne uno, ricrealo.
- **Un portafoglio ricevuto da altri si apre senza rischi.** Un percorso scritto dentro il
  file non viene mai aperto (poteva portare Windows a collegarsi a un server scelto da chi
  lo aveva scritto) e la valuta deve essere una sigla di tre lettere. Un ETF importato a
  mano ritrova da solo il file importato su questo PC.
- **Più sicurezza.** I nomi delle società e degli ETF, i messaggi dei siti e i testi dei
  file importati si mostrano sempre come semplice testo: un file costruito apposta non può
  più far caricare un'immagine da un indirizzo di rete. Il programma non manda mai ai siti
  i nomi utente e le password che altri programmi tengono nel file `.netrc`, non passa mai
  da un indirizzo protetto (HTTPS) a uno non protetto e non legge i file Excel che, una
  volta aperti, diventerebbero enormi o che hanno parti che Excel non scrive. Dal testo di
  «Segnala un problema» si tolgono anche il nome dell'utente, del PC e del proxy e gli
  indirizzi di rete. Aggiornate due librerie con difetti di sicurezza noti: urllib3 2.8.0
  e certifi 2026.11.20. Conviene aggiornare.

## 1.13.0 (08/12/2026): nuovo nome ImieiETF, prima versione pubblica

- **Il programma si chiama ImieiETF.** Fino alla 1.12.0 si chiamava ETF Portfolio
  Analyzer. Il nome nuovo compare nelle finestre, nella guida, nell'installatore, nelle
  esportazioni, nella riga di comando e nei documenti, uguale in tutte le lingue. Cambiano
  anche i nomi dei file da scaricare: `ImieiETF_Setup_<versione>.exe` (l'installatore) e
  `ImieiETF.exe` (la versione portatile); il pacchetto per il Microsoft Store si chiama
  `ImieiETF_<versione>_x64.msix`. Il repository su GitHub si chiama ImieiETF.
- **Il nome tecnico resta ETFPortfolioAnalyzer.** È il nome con cui è nato il programma, e
  non cambia: con questo nome il programma tiene i suoi dati
  (`%LOCALAPPDATA%\ETFPortfolioAnalyzer`) e le sue impostazioni (nel registro di Windows) e
  si presenta ai siti (User-Agent). Così chi aggiorna non perde nulla, e i siti degli
  emittenti vedono arrivare lo stesso nome di prima.
- **Chi aggiorna da una versione precedente** non deve fare nulla di speciale.
  Con l'installatore: si installa la versione nuova sopra la vecchia, come sempre.
  L'installatore toglie il vecchio file `ETFPortfolioAnalyzer.exe` dalla cartella del
  programma e le vecchie icone «ETF Portfolio Analyzer» (menu Start, guida, desktop); chi
  aveva l'icona sul desktop ne trova una con il nome nuovo. Il programma resta nella
  cartella dov'era installato (le installazioni nuove vanno in una cartella ImieiETF).
  Con la versione portatile: si scarica `ImieiETF.exe` e si può cancellare il vecchio
  `ETFPortfolioAnalyzer.exe`. In tutti e due i casi portafogli, dati scaricati e
  impostazioni restano dove sono e si usano subito.
- **L'aiuto dell'intelligenza artificiale, detto anche nel programma.** La finestra Aiuto >
  Informazioni sul programma dice ora, nella lingua del programma, la stessa frase del
  README e della guida: «Questo programma è sviluppato con l'aiuto di un assistente di
  intelligenza artificiale (IA). Ogni versione è provata dall'autore e dai test automatici
  prima di essere pubblicata.»
- **Prima versione pubblica.** È la prima versione pubblicata su GitHub: le versioni
  precedenti, elencate qui sotto, non sono state pubblicate.

## 1.12.0 (07/12/2026): scelta della lingua all'avvio, licenza MIT

- **Scelta della lingua all'apertura.** Alla prima apertura del programma, e una volta
  sola dopo l'aggiornamento da una versione precedente, prima della finestra principale
  compare una piccola finestra con le cinque lingue: quella che il programma userebbe da
  solo è già selezionata, e la scelta vale subito, senza riavvio. Chi installa il
  programma per la prima volta con l'installatore ha già scelto la lingua lì e non se la
  vede chiedere di nuovo. La casella «Mostra questa scelta a ogni avvio» la fa ricomparire
  a ogni apertura; la stessa scelta si attiva e si disattiva in Impostazioni, con la
  casella «Mostra la scelta della lingua a ogni avvio». Chiudere la finestra senza
  confermare non cambia nulla: la lingua viene chiesta di nuovo all'apertura successiva.
- **Licenza MIT al posto della GPL.** Il programma è
  software libero a codice aperto con licenza MIT, senza alcuna garanzia,
  al posto della GNU GPL versione 3 preparata nella 1.11.0. Con la licenza MIT non serve
  più il permesso aggiuntivo per la libreria xlrd e per le librerie Microsoft Visual C++,
  ed è stato tolto. I componenti di altri autori
  restano con le loro licenze e i loro avvisi (Qt e PySide6 con la GNU LGPL versione 3,
  Python e le altre librerie). Il testo della GNU GPL versione 3 resta fra le licenze
  (`licenze/GPL-3.0.txt`) perché la LGPL di Qt e PySide6 lo richiama: non è la licenza
  del programma.
- **Licenze dentro il programma.** Aiuto > Informazioni sul programma > Licenze apre la
  finestra «Licenze»: la licenza del programma (licenza MIT) e quelle dei componenti di
  altri autori che contiene (Qt e PySide6, Python e le altre librerie), con gli indirizzi
  del loro codice sorgente. La finestra Informazioni ora dice anche, in breve, con quali
  licenze è distribuito il programma. Gli stessi testi sono dentro il programma, accanto
  al programma installato (file `LICENSE.txt`, `THIRD_PARTY_NOTICES.txt` e cartella
  `licenze`) e in questo repository.
- **Programma più leggero.** Tolti i caratteri tipografici con diritti riservati che una
  libreria dei report PDF portava con sé senza usarli, e le tabelle di caratteri che
  un'altra libreria non usa: il programma portatile pesa circa 8 MB in meno, e anche
  l'installatore è più piccolo.
- **Edizione per il Microsoft Store pronta.** Il programma riconosce da solo quando gira
  come app del Microsoft Store: in quel caso tiene dati e impostazioni in una cartella
  propria, separata da quella della versione classica (le impostazioni in un file, non
  nel registro di Windows), e le finestre di salvataggio di portafoglio, esportazioni e
  report propongono la cartella Documenti. La versione installata e quella portatile
  funzionano come prima.
- **Icona in tutte le finestre**: ogni finestra del programma mostra l'icona del
  programma nella barra del titolo.
- **Riavvio dopo il cambio di lingua.** Con la casella «Mostra la scelta della lingua a
  ogni avvio» la scelta non ricompare nel riavvio che il programma propone dopo un cambio
  di lingua in Impostazioni: la lingua è appena stata scelta. Nel programma portatile il
  riavvio parte ora come programma a sé: prima riusava la cartella temporanea del
  programma appena chiuso, che si cancella alla chiusura, e poteva non ripartire.
- **Lo stesso nome in tutte le finestre**: il nome del programma che le finestre mostrano
  è scritto in un solo punto del programma, quindi è uguale ovunque. Anche le
  esportazioni (prima riga del CSV, piè di pagina e proprietà dei file Excel e PDF) e la
  riga di comando mostrano ora il nome ETF Portfolio Analyzer, con gli spazi.
- **I test automatici non usano più i dati veri** di chi li lancia: lavorano sempre in
  una cartella dati di prova, senza toccare portafoglio, impostazioni e registro di
  Windows.
- **Codice pubblico e kit di pubblicazione rivisto.** Questo repository contiene il
  codice del programma e ciò che serve per compilarlo. I programmi da scaricare sono
  compilati da GitHub Actions a partire da questo codice, dopo i test automatici e con
  una prova dell'installatore (installa, avvia, disinstalla); ogni versione passa prima
  da una prova generale senza firma. Se i file di una versione non hanno la firma
  digitale, la sua pagina lo dice.
- **Come è sviluppato il programma.** Il README e [CONTRIBUTING.md](CONTRIBUTING.md) lo
  dicono: «Questo programma è sviluppato con l'aiuto di un assistente di intelligenza
  artificiale (IA). Ogni versione è provata dall'autore e dai test automatici prima di
  essere pubblicata.»
- **Proposte di modifica.** Le pull request sono disattivate: questo repository è una
  copia della cartella del progetto, quindi le modifiche non vengono mai unite su GitHub.
  Per proporre una modifica apri una segnalazione (issue), allegando se vuoi una patch. Le
  modifiche utili vengono riportate nel progetto e pubblicate con la versione successiva.
  I dettagli sono in [CONTRIBUTING.md](CONTRIBUTING.md).
- **Nessun portafoglio vero nei file pubblici.** Gli esempi della documentazione e dei
  test usano ETF molto diffusi o il portafoglio dimostrativo, mai gruppi di ETF presi da
  un portafoglio vero. Prima di copiare i file da pubblicare, `PREPARA_REPOSITORY.bat`
  li confronta anche con i portafogli salvati sul PC e si ferma se un file contiene un
  gruppo di ETF di uno di quei portafogli, o i suoi importi accanto ai suoi ISIN; nel
  messaggio non mostra mai quei dati.
- Tolti dal progetto gli strumenti di sviluppo che interrogavano direttamente i siti di
  emittenti che escludono i programmi (Xtrackers/DWS, UBS); la prova delle fonti non
  comprende più UBS e WisdomTree. Per quegli emittenti resta l'import manuale, come nel
  programma dalla 1.11.0.

## 1.11.0 (06/12/2026): robots.txt rispettato ovunque

- **robots.txt controllato prima di ogni richiesta**, secondo RFC 9309: valgono le regole
  del gruppo più specifico per il nome del programma, con `Allow`, `Disallow`, `*` e `$`;
  vince la regola più lunga. Se il robots.txt non esiste non c'è alcun divieto; se il sito
  risponde con un errore o la rete manca, per il momento non si chiede nulla. Una lettura
  vale 24 ore. Verifica di tutte le fonti: [docs/ROBOTS_REPORT.md](docs/ROBOTS_REPORT.md).
- **Xtrackers solo con l'import manuale**: il robots.txt di DWS esclude i file e l'API. Il
  programma riconosce gli ETF Xtrackers dal catalogo pubblico e non scarica più file né
  schede; il pulsante «Scarica dal sito dell'emittente» dell'Import manuale apre la pagina
  del file nel browser e il programma riconosce da solo il file scaricato nella cartella
  Download. TER, NAV e P/E di Xtrackers non si aggiornano più: restano i valori salvati.
- **UBS e WisdomTree non più interrogati**: UBS rifiuta i programmi che si presentano con
  il proprio nome, WisdomTree esclude dal robots.txt il percorso delle posizioni. Import
  manuale, con il motivo scritto nell'avviso. Dalla 1.11.0 il programma usa un solo
  User-Agent, il proprio nome, per tutti i siti.
- Tolta una fonte di notizie il cui robots.txt esclude i feed.
- Preparato ciò che serve per distribuire il programma gratis: compilazione su GitHub
  Actions, firma con SignPath Foundation, pacchetto per il Microsoft Store,
  [licenza](LICENSE), [informativa sulla privacy](PRIVACY.md),
  [regole di firma](CODE_SIGNING_POLICY.md).

## 1.10.0 (06/12/2026): notizie in cinque lingue, ETF chiusi o fusi, notizie nel PDF

- **Sei fonti di notizie nuove**, in francese, tedesco e spagnolo, verificate con gli
  stessi criteri delle altre.
- **Avviso «Chiusura o fusione»**: quando un ETF manca dall'ultima lettura completa del
  catalogo del suo emittente (gravità Alto), o quando una notizia degli ultimi 120 giorni
  cita l'ETF e parla di chiusura, liquidazione, delisting o fusione in una delle cinque
  lingue (gravità Medio). I modi di dire di borsa («prezzo di chiusura», «closes
  higher»...) non contano.
- **Appendice «Notizie sul portafoglio» nel report PDF**: le notizie che citano gli ETF
  (90 giorni, al massimo 30) e i loro emittenti (30 giorni, al massimo 20), con fonte,
  lingua e collegamento.

## 1.9.0 (06/12/2026): cinque lingue

- **Interfaccia in italiano, inglese, francese, tedesco e spagnolo.** La lingua si sceglie
  in Impostazioni («Lingua / Language»); chi aggiorna resta in italiano.
- **Numeri, date e importi** scritti e letti con le regole di ogni lingua (in inglese
  «25,000» sono venticinquemila).
- **Nomi tradotti**: fogli Excel, cartella dell'esportazione, report PDF, copie di
  sicurezza del portafoglio. I nomi dei file CSV e i titoli delle loro colonne restano
  uguali in tutte le lingue.
- **Guida in cinque lingue**, aperta nella lingua del programma; installatore in cinque
  lingue.

## 1.8.0 (06/12/2026): installatore, notizie sul portafoglio, CSV internazionale

- **Installatore** per utente, senza diritti di amministratore: icone nel menu Start per
  il programma e la guida, disinstallazione che chiede se cancellare i dati (la risposta
  predefinita è no). Il file unico portatile resta.
- Nome e versione nelle proprietà dei file del programma.
- **Notizie sul portafoglio in evidenza**: colonna «Portafoglio», righe colorate, filtro
  «Solo il mio portafoglio», lettura in sottofondo dopo «Aggiorna dati» (disattivabile).
- **Interrompi** anche nel simulatore; gli ETF non scaricati sono elencati nel risultato.
- **CSV internazionale**: virgola come separatore e punto decimale, da Impostazioni o
  dalla riga di comando.
- **Accenti veri** in tutti i testi dell'interfaccia.

## 1.7.0 (06/12/2026): notizie ETF, menu e tasti rapidi, esportazioni sicure

- **Notizie ETF**: i feed pubblici di fonti specializzate, letti rispettando robots.txt e
  i tempi chiesti da ogni sito; archivio locale di 180 giorni. Titoli e sommari non
  vengono modificati né riassunti.
- **Barra dei menu** e tasti rapidi per quasi tutte le azioni; Ctrl+Z annulla l'ultima
  rimozione; pulsante **Interrompi** (Esc) per fermare un aggiornamento lungo, con
  l'analisi immediata dei dati già scaricati.
- **Esportazioni sicure**: nei CSV e nei file Excel i testi che cominciano con `= + - @`
  non possono diventare formule.
- **Import dal broker**: avviso sui numeri ambigui (`1.500`); si usa il controvalore di
  mercato, mai il costo d'acquisto. **Import manuale**: righe di totale escluse.
- Correzioni di calcolo (rating, ETF «short duration», copertura degli ETF misti) e di
  robustezza (un ETF che fallisce non ferma gli altri).

## 1.6.0 (22/11/2026): dettaglio ETF, contributi, concentrazione, confronto, catalogo

- **Dettaglio del singolo ETF** in una finestra propria: identità, metodo di replica con
  la fonte, natura della composizione, qualità e date dei dati, anomalie, concentrazione,
  indice di riferimento.
- **Contributi**: un clic su un'azienda, un paese o un settore mostra quali ETF lo
  formano, con quota, fonte, data e qualità. Le tabelle Paesi e Settori sommano al 100%
  del portafoglio.
- Scheda **Concentrazione e sovrapposizioni**, **Confronta ETF**, **Catalogo ETF**,
  filtri nella tabella Portafoglio.
- Il metodo di replica dichiarato nella pagina del fondo vale per l'analisi (un ETF
  dichiarato «Swap» non entra più nei totali).
- Dalla verifica sull'intero catalogo: controllo del nome del fondo in ogni file
  scaricato; ETC, ETN ed ETP fuori dal perimetro del programma.

## 1.5.0 (28/10/2026): costi, obiettivi, variazioni, simulatore, import dal broker, mappa

- **Costo del portafoglio**: TER dichiarato da ogni emittente, TER medio ponderato ed euro
  l'anno. Un TER non pubblicato resta fuori, e la quota coperta è dichiarata.
- **Importi dalle quote** (facoltativo): importo = quote × NAV ufficiale dell'emittente ÷
  cambio di riferimento della BCE. Mai stime: con un NAV vecchio o senza cambio l'importo
  non si aggiorna, e compare un avviso.
- **Allocazione obiettivo**: scostamenti, euro per tornare all'obiettivo, ripartizione di
  un nuovo versamento senza vendere. Solo descrittivo.
- **Variazioni**: che cosa è cambiato nel portafoglio e nella composizione di ogni ETF
  (titoli entrati e usciti).
- **Simulatore**: aggiungi, togli o cambia ETF e confronta il risultato con il portafoglio
  di oggi, senza modificarlo.
- **Importa dal broker** (CSV, XLSX, XLS, tabelle HTML); importo e quote modificabili con
  un doppio clic; casella di ricerca.
- **Aree geografiche, mercati sviluppati ed emergenti, mappa del mondo**; fattori
  (dimensione delle aziende e stile dal nome dell'indice; P/E e P/B pubblicati).
- **Emittenti nuovi**: HSBC e J.P. Morgan. Fidelity: import manuale, perché il robots.txt
  esclude il file delle posizioni.
- **Guida riscritta da capo**: 37 capitoli, con la tabella di tutti gli avvisi, che cosa
  pubblica ogni emittente e che cosa il programma non fa; ricerca nella guida (Ctrl+F).

## 1.4.0 (28/10/2026): ETF obbligazionari, scheda del singolo ETF, dati sempre aggiornati

- **Scheda del singolo ETF**: descrizione dell'investimento dalla pagina ufficiale
  dell'emittente e composizione completa.
- **ETF obbligazionari separati dagli azionari**: scheda **Obbligazioni** con paese e tipo
  di emittente, fasce di vita residua, rating, valute, duration e rendimento dichiarati,
  sempre con la copertura. Un ETF misto è diviso riga per riga.
- **Sempre i dati più recenti**: controllo all'avvio se l'ultimo è di un altro giorno o ha
  più di 6 ore.
- Esportazioni e report PDF con la parte obbligazionaria; oltre 100 paesi in più
  riconosciuti.

## 1.3.3 (26/10/2026): report mensili Amundi nel nuovo formato

- Letti i report mensili Amundi nel formato nuovo (dal report del 30/09/2026).
- Corretti: grafici con due serie, ETF settoriali o di un solo paese, una voce «Altro» che
  non esisteva, ricevute di deposito (ADR/GDR) contate come liquidità.
- Se un report non si legge i calcoli non cambiano: si fanno sempre dalle posizioni
  scaricate dall'emittente.
- Verifica su 85 report reali: letture identiche a quelle di un secondo lettore
  indipendente, 85 su 85.

## 1.3.2 (26/10/2026): tabella più comoda, pulizia automatica, privacy

- **Tabella Portafoglio** ridimensionabile.
- **Pulizia automatica** all'avvio e dopo ogni aggiornamento: resta solo l'ultima versione
  dei dati di ogni ETF; i dati degli ETF usciti dal portafoglio da 30 giorni si cancellano.
- **Privacy**: la cartella del programma e l'eseguibile non contengono importi né
  portafogli; le immagini della guida usano un portafoglio dimostrativo.
- **Più leggero**: eseguibile da 72 a 47 MB.

## 1.3.1 (25/10/2026): «Rimuovi tutti» e rimozione di più ETF insieme

- **Rimuovi tutti** svuota il portafoglio dopo una domanda di conferma e ne salva prima
  una copia, da riaprire con «Carica portafoglio».
- **Rimuovi** toglie anche più ETF insieme.

## 1.3.0 (25/10/2026): Excel con grafici e report PDF

- **Esporta in CSV e XLSX**: una cartella con la data, un file Excel (riepilogo con
  grafici, tabelle con filtri, sovrapposizioni fra ETF, posizioni in euro, fonti) e i CSV.
- **Produci report PDF**: stato dei dati, numeri principali, composizione, paesi, settori,
  società, sovrapposizioni, avvisi e fonti.
- Nuova misura di **sovrapposizione fra ETF**, coppia per coppia.

## 1.2.1 (25/10/2026): avvisi cliccabili e guida all'uso

- **Riquadro Avvisi cliccabile**: elenco degli avvisi con spiegazione, gravità e «cosa
  fare».
- **Guida all'uso** dentro il programma (pulsante «Guida» o tasto F1), con le immagini
  della finestra vera.
- Numeri in formato italiano in tutta la finestra.

## 1.2 (25/10/2026): centro di controllo

- **Dashboard come centro di controllo**: semaforo generale, stato dei dati ETF per ETF
  (data del dato, ultimo controllo, cadenza di pubblicazione), avvisi ordinati per
  gravità, grafici.
- **All'avvio** riapre l'ultimo portafoglio, mostra subito i dati salvati e, se l'ultimo
  controllo è vecchio, aggiorna da solo (disattivabile).
- I dati mensili di Vanguard non risultano più «vecchi» quando sono l'ultima
  pubblicazione.

## 1.1: aggiornamento dei dati degli indici MSCI

- La scheda **Dati ufficiali** controlla le nuove pubblicazioni ogni 24 ore con il
  programma aperto. Nessun abbonamento e nessuna chiave: si leggono le schede pubbliche
  degli indici (11 settori, primi 10 titoli e paesi pubblicati, con la copertura
  dichiarata). Le composizioni restano datate: un controllo giornaliero non significa che
  MSCI pubblichi pesi nuovi ogni giorno.
