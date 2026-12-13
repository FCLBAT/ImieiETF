# Come funziona il programma

Scritto il 19/09/2026; aggiornato alla 1.5.0 il 28/10/2026 e alla 1.6.0 il
22/11/2026. Descrive che cosa fa il programma passo per passo, da quali fonti prende i dati,
e che cosa è stato verificato realmente e come.

Il programma si chiama ImieiETF dalla 1.13.0; fino alla 1.12.0 si chiamava ETF Portfolio
Analyzer. `ETFPortfolioAnalyzer` resta il suo nome tecnico: cartella dei dati,
impostazioni e User-Agent (§ 2.20).

---

## 0. Che cosa cambia nella 1.6.0 (in sintesi)

**Cinque cose distinte.** Il programma tiene separati: A esposizione economica, B titoli
detenuti, C composizione dell'indice, D paniere sostitutivo, E collaterale
(`app/analytics/composizione.py`). La vista aggregata del portafoglio ha **una sola base,
dichiarata**: B degli ETF a replica fisica (o di titoli reali quando la replica non è
dichiarata), usata come A. D ed E si consultano nel dettaglio dell'ETF («Patrimonio
detenuto»); C, quando l'emittente la pubblica, è mostrata come approssimazione datata
(«Indice di riferimento»). Nessuna vista somma basi diverse.

**Replica con la fonte** (`app/analytics/replica.py`): catalogo/API (Amundi, Xtrackers,
UBS) → pagina del fondo (iShares «Struttura del prodotto», SPDR «Replication Method»,
Vanguard «Investment method») → altrimenti «non determinata». Mai dedotta dal nome; «ibrida»
solo se l'emittente lo scrive. Se la pagina dichiara «sintetico», il paniere viene
riclassificato e l'ETF esce dalle aggregazioni (`AppService._applica_replica_dichiarata`):
verificato sul vivo con iShares S&P 500 Swap (IE00BMTX1Y45).

**Contributi** (`app/analytics/contributi.py`): con w_i = importo_i / totale ed e_i,c = peso
della voce c nel fondo i, contributo = 100·w_i·e_i,c punti, voce = somma dei contributi, quota
= contributo / somma. I numeri vengono dalle stesse somme dell'aggregazione
(`countries_by_etf`, `sectors_by_etf`), quindi il dettaglio si riconcilia sempre con la riga.
Caso di prova obbligatorio (40%·25% + 60%·10% = 16%, quote 62,5% e 37,5%) in
`tests/unit/test_versione_1_6_0.py`.

**Riconciliazione al 100%.** Voci + «Liquidità e derivati» + «Quota non elencata nei file» +
«ETF non scomponibili» + «Parte obbligazionaria» = valore del portafoglio, al centesimo
(test e verifica sul vivo).

**Completamento indipendente dall'ordine.** Il paese o settore ripreso per ISIN da altri
emittenti viene ricalcolato da capo sull'anagrafica finale (`azzera_completamenti`): prima
una sessione online e la stessa riaperta dalla cache potevano differire di qualche euro.

**Catalogo e verifiche.** `app/catalogo/inventario.py` (inventario dei cataloghi ufficiali,
una riga per classe), `tools/verifica_catalogo.py` (posizioni scaricate e controllate
prodotto per prodotto), `tools/verifica_percorso_completo.py` (dall'inserimento alla
riapertura, con ricalcolo indipendente).

---

## 1. Che cosa fa, in una frase

Tu scrivi ISIN e importo. Il programma scarica dal **sito dell'emittente di
quell'ETF** l'elenco completo di ciò che il fondo possiede, lo traduce in
esposizione in euro, e somma tutto attraverso gli ETF del portafoglio: quanto
hai in Nestlé, quanto in Svizzera, quanto nel settore Sanità — **guardando
dentro** gli ETF, non fermandosi all'etichetta del fondo.

Non ci sono API a pagamento, non ci sono chiavi, non c'è alcun servizio
intermedio. Ogni numero viene dal file che l'emittente pubblica.

---

## 2. Il percorso di un ETF, dall'ISIN al grafico

### 2.1 Riconoscere l'emittente

Dall'ISIN il programma deve capire di chi è il fondo. Non lo indovina dal
prefisso: interroga i **cataloghi ufficiali** di ciascun emittente e cerca
l'ISIN lì dentro.

- iShares: il *product screener*, che restituisce per ogni prodotto l'ISIN,
  il `portfolioId` interno e l'indirizzo della pagina.
- Amundi: `getProductsData` con corpo vuoto restituisce l'intero universo dei
  prodotti.
- UBS: `allEtfFundsList` del segmento retail (fino alla 1.10.0; dalla 1.11.0 UBS non si
  interroga più, vedi §5).
- SPDR: il *fund finder*.
- Vanguard: i `portId` sono numeri sequenziali e vengono scanditi a blocchi.
- Xtrackers: dalla 1.11.0 le sitemap che DWS pubblica per i motori di ricerca
  (`etf.deutsche-am.com`, consentite dal robots.txt) — vedi §5.
- VanEck: risoluzione parziale, vedi `docs/LIMITAZIONI.md`. WisdomTree: dalla 1.11.0 non si
  interroga più.

Questi cataloghi vengono tenuti in cache locale e rinfrescati al massimo una
volta al giorno.

### 2.2 Scaricare le posizioni

Ogni emittente ha la propria strada, verificata una per una con richieste
reali. Qui il riassunto:

| Emittente | Da dove | Formato |
|---|---|---|
| iShares / BlackRock | `varnish-api` di ishares.com, componente `holdings.all` | JSON (e CSV di riserva) |
| Amundi (ex Lyxor) | `getProductsData` con blocco `composition` | JSON |
| Vanguard | GraphQL `borHoldings` su vanguard.co.uk | JSON |
| SPDR / State Street | file XLSX dalla *library-content* di ssga.com | XLSX |
| UBS | fino alla 1.10.0 GraphQL `getConstituentsExcel`; dalla 1.11.0 import manuale | JSON / file dell'utente |
| Xtrackers / DWS | file XLSX dei costituenti: dalla 1.11.0 lo scarica l'utente con il browser e il programma lo riconosce | XLSX |
| VanEck | file PCF | XLS |

Tre cose che sembrano dettagli e non lo sono:

**Il sito conta.** Un ETF iShares domiciliato in Germania non esiste sul sito
inglese: la stessa richiesta risponde HTTP 400. Il programma prova i siti su
cui il prodotto è davvero pubblicato (inglese, italiano, olandese) e usa per
ciascuno il locale corretto.

**L'unità dei pesi è dichiarata, non dedotta.** Per ogni emittente è scritto
nel codice se i pesi sono percentuali (`5.67` = 5,67 %) o frazioni
(`0.0567`), con accanto la misura che lo dimostra. Dedurlo dai dati —
«se sommano a 1 allora sono frazioni» — sembra ragionevole e ha prodotto un
errore di 100 volte su un file parziale: quella scorciatoia è stata rimossa.

**Il formato decimale conta.** Lo stesso endpoint UBS restituisce `5,67481`
con locale italiano e `5.67481` con locale inglese. Applicare il parser
sbagliato porta la somma dei pesi da 98,74 % a 9.874.280. Il programma
richiede sempre il locale inglese e usa un parser a punto decimale esplicito.

### 2.3 Controllare prima di usare

Ogni file scaricato passa da alcuni controlli che possono **fermare** il dato:

- la risposta contiene davvero l'ISIN richiesto (per iShares si confronta il
  `portfolioId` dichiarato nella pagina con quello richiesto: meglio nessun
  dato che le posizioni di un altro fondo);
- la somma dei pesi sta in un intervallo plausibile;
- la data del dato è dichiarata dalla fonte, e se manca viene detto;
- il paniere è il **portafoglio** e non un paniere di garanzia. Per un ETF
  sintetico ciò che viene pubblicato è spesso il collaterale, che non è
  l'esposizione economica: in quel caso l'ETF resta elencato ma viene
  **escluso** dalle somme, con il motivo scritto.

I pesi **non vengono mai normalizzati a 100** di nascosto. Se un file somma a
98,7 %, la differenza è liquidità o derivati non elencati e resta visibile.

### 2.4 Completare ciò che l'emittente non pubblica

Non tutti pubblicano le stesse colonne. Il file UBS contiene ISIN, valuta,
prezzo e peso, ma **non il paese e non il settore**: misurato il 19/09/2026,
il 100 % del peso di quattro ETF UBS restava senza geografia e senza settore.

Lo stesso titolo, però, compare nei file di **altri** emittenti, che quelle
colonne le pubblicano. Nestlé ha un solo ISIN, CH0038863350: se Amundi e SPDR
scrivono che è svizzera e del settore Consumer Staples, quel dato vale anche
quando a detenerla è un ETF UBS.

Le regole, strette di proposito (`app/analytics/anagrafica.py`):

1. **Solo per identificatore** — ISIN del titolo, o SEDOL quando l'ISIN manca
   (è il caso di Vanguard). Mai per nome: «SHELL PLC» e «SHELL PLC EUR»
   possono essere lo stesso titolo o due titoli diversi.
2. **Mai sovrascrivere** ciò che l'emittente dichiara.
3. **Serve l'accordo**: se tutte le fonti che conoscono quel titolo dicono la
   stessa cosa, basta una. Se discordano, il valore vincente deve venire da
   almeno **due** emittenti distinti e stare da solo in testa; altrimenti il
   campo resta vuoto. Uno stesso emittente vota una volta sola, anche se
   dichiara quel titolo in dieci fondi.
4. **Origine tracciata**: il campo viene marcato come *ricostruito*, l'ETF
   riceve una nota con i nomi delle fonti, e la scheda **Qualità dati** mostra
   quanto capitale ha il paese o il settore ricostruito invece che dichiarato.

Se dopo aver usato gli ETF del portafoglio restano righe scoperte, il
programma scarica tre **universi di riferimento** — Amundi FTSE All-World
GDP-Weighted, SPDR MSCI World, iShares Core MSCI World — che insieme coprono
i mercati sviluppati con tre emittenti indipendenti.

Quello che questo meccanismo **non** fa: non consulta fonti diverse dagli
emittenti già supportati; non usa il prefisso dell'ISIN come paese (dice dove
il titolo è emesso, non dove sta il rischio: Linde plc ha ISIN irlandese ed è
un'azienda americana); non riempie i titoli che nessun altro dichiara.

### 2.5 Aggregare

Ogni riga diventa esposizione in euro: `importo × peso ÷ 100`. Poi:

- **Aziende**: le righe si uniscono per società. L'identificatore preferito è
  l'ISIN del titolo, poi FIGI/SEDOL/CUSIP, poi ticker + borsa, e solo per
  ultimo il nome normalizzato. Le share class della stessa società si uniscono
  (Alphabet A e C in una riga), ma società diverse con nomi simili no: Banco
  Santander e Banco Bilbao restano separate, e così Heineken NV e Heineken
  Holding NV, che sono due società quotate distinte.
- **Paesi** e **Settori**: si somma per etichetta normalizzata. Le righe che
  non sono titoli (cassa, derivati) non entrano in nessuna etichetta ma
  **restano nel denominatore**: è la quota che vedi come differenza da 100.
- I settori seguono la tassonomia **GICS a 11 voci**. Le obbligazioni dentro
  ETF azionari (rare) non hanno un settore GICS e hanno una riga propria,
  invece di finire fra i «non classificati» come se fosse un buco. Gli ETF
  obbligazionari hanno la loro analisi (§ 2.6).

Le etichette mostrate sono in italiano, con i nomi che gli emittenti usano sui
loro siti italiani; la chiave interna resta in inglese, perché è quella che
tiene insieme fonti di lingue diverse.

### 2.6 ETF obbligazionari: una parte a sé (dalla 1.4.0)

Ogni ETF ha una **classe**: quella che l'emittente dichiara nei propri dati
(«Fixed Income», «Reddito fisso», «Equity», «Money Market», «Multi Asset»...).
Se l'emittente non la dichiara, la decide la composizione (almeno l'80 % di
azioni o di obbligazioni); altrimenti resta «non determinata». Se la
dichiarazione contraddice la composizione vale la dichiarazione e la scheda
Qualità dati lo segnala.

- Gli ETF **azionari** (e quelli di classe non determinata) entrano in
  Aziende, Paesi, Settori e Sovrapposizioni, come prima. Le coperture si
  calcolano sulla sola parte azionaria.
- Gli ETF **obbligazionari** e **monetari** formano la parte obbligazionaria,
  con domande diverse: a quale paese è stato prestato il denaro (paese
  dell'emittente, «Sovranazionale» per BEI, UE, Banca mondiale), a chi
  (titoli di Stato, enti pubblici e agenzie, covered, cartolarizzazioni,
  societarie finanziarie/industriali/utility), fino a quando (fasce di vita
  residua dalla data delle posizioni), in che valuta e con che rating (scale
  Moody's e S&P/Fitch unite in classi AAA ... CCC).
- Un ETF **misto** è diviso riga per riga: azioni da una parte, obbligazioni
  dall'altra, ciascuna con il proprio importo.

Che cosa pubblica ogni emittente per ogni obbligazione (verificato su file
reali del 26-28/10/2026):

| Emittente | Scadenza e cedola | Tipo di emittente | Rating |
|---|---|---|---|
| iShares | campi del file | classificazione BCLASS | no (si usa la ripartizione del fondo pubblicata nella pagina) |
| Vanguard | campi del file | tipo del titolo (FI.US_GOV, FI.CORP, FI.MBS...) | no |
| Amundi | **solo nel nome** del titolo (es. «FRANCE OAT 2.5% 25May30»): lette da lì e marcate | tipo del titolo | no |
| SPDR | campi del file | no | no |
| Xtrackers | no | tipo del titolo | sì |
| UBS | campi del file | no (nemmeno il paese) | no |

Ciò che manca si completa come paese e settore (§ 2.4): dallo **stesso
ISIN** pubblicato da un altro emittente, con la regola del consenso, solo con
dati che quell'emittente pubblica come campi propri (mai con dati a loro volta
ricostruiti o letti da un nome). Quando servono, il programma scarica le
posizioni di tre grandi ETF obbligazionari di riferimento (iShares Core Global
Aggregate, iShares J.P. Morgan $ EM Bond, iShares € High Yield Corp Bond), che
insieme coprono titoli di Stato, societari, emergenti e high yield.

**Duration e rendimento non si calcolano**: servono prezzi e flussi di cassa
che le fonti non pubblicano titolo per titolo. Si usano quelli **dichiarati**
dall'emittente per ogni ETF (pagina del fondo), pesati per l'importo, con la
fonte e la data. Vita residua e cedola media si calcolano invece dalle
scadenze e dalle cedole pubblicate, sempre con la copertura accanto.

### 2.7 La scheda del singolo ETF (dalla 1.4.0)

Doppio clic su un ETF (o *Dettaglio ETF*, Ctrl+D) apre descrizione e
composizione di quel solo fondo. La descrizione viene dalla pagina ufficiale
dell'emittente (obiettivo, indice, replica, TER, patrimonio, data di lancio,
proventi, duration, rendimento...) ed è conservata nel database con la data di
lettura: si rilegge con *Aggiorna dati* quando ha più di 20 ore. La
composizione è quella usata nell'analisi; si mostra solo per gli ETF a replica
fisica, perché il paniere di uno swap non descrive l'investimento reale.

### 2.8 Sempre i dati più recenti (dalla 1.4.0)

- Ogni richiesta alle fonti dice `Cache-Control: no-cache` e `Pragma:
  no-cache`: nessun proxy o CDN può restituire una copia vecchia.
- I metadati dell'ETF (nome, classe, replica) si rileggono dall'emittente se
  hanno più di 24 ore; prima restavano quelli del primo download.
- Un ISIN che non compare nei cataloghi salvati fa riscaricare i cataloghi
  (se hanno almeno 6 ore, una volta per sessione): un ETF quotato da poco si
  trova subito.
- All'avvio il controllo automatico parte se l'ultimo controllo è di un altro
  giorno o ha più di 6 ore (prima: 24 ore), così al mattino si hanno le
  posizioni pubblicate nella notte.
- Le pagine lette due volte nello stesso aggiornamento (per esempio la pagina
  di un fondo per la descrizione e per le ripartizioni) si scaricano una
  volta sola, e la copia vale al massimo 30 minuti.

### 2.9 Due emittenti nuovi: HSBC e J.P. Morgan (dalla 1.5.0)

- **HSBC**: il catalogo degli ETF viene dall'API pubblica del sito
  (`/api/v1/nav/funds`, vista «Prices», 20 fondi per pagina) con un gettone
  anonimo che il sito stesso rilascia (`/api/v1/token/issue`, valido 30
  minuti). Le posizioni sono il file del link «Holdings» della pagina del
  fondo, in formato XLS o XLSX; quando il file non ha la colonna dei pesi, il
  peso si calcola dal valore di mercato di ogni riga e un avviso lo dice.
  Descrizione, TER (OCF) e P/E vengono dalle sezioni della pagina del fondo.
  Il `robots.txt` del sito chiede 2 secondi fra una richiesta e l'altra: il
  programma li rispetta.
- **J.P. Morgan**: un solo JSON ufficiale per ISIN (`product-data`), con
  tutte le posizioni del giorno (`dailyHoldingsAll`), NAV, TER, obiettivo e
  indice. Per le obbligazioni scadenza e cedola sono scritte nel nome del titolo
  («ARAB REPUBLIC 5.875% 02/16/31», mese/giorno/anno): il programma le legge da
  lì e lo dichiara.
- **Fidelity** non è automatizzato: il file completo delle posizioni esiste, ma
  il `robots.txt` dei siti Fidelity esclude proprio quei file
  (`Disallow: /*.xlsx*`) e gli elenchi JSON del sito non contengono gli ETF. Si
  usa l'Import manuale.

### 2.10 Costi, dimensione, stile e valutazione (dalla 1.5.0)

- **Costo**: TER (o OCF) dichiarato da ogni emittente nella pagina del fondo,
  o nel suo catalogo se lì manca; valori fuori da 0-5% si scartano. Costo annuo
  = somma di importo × TER; TER medio = costo annuo / importi con TER noto. Un
  ETF senza TER pubblicato resta fuori e si dichiara la quota coperta.
- **Dimensione e stile** delle aziende: dal nome dell'indice replicato, come lo
  dichiara l'emittente, secondo i regolamenti pubblici dei fornitori (MSCI
  standard = grandi e medie, IMI = tutte, Small Cap = piccole; S&P 500 = grandi;
  FTSE All-World = grandi e medie...). Nome senza segmento = non classificato.
- **P/E e P/B**: pubblicati dagli emittenti, con il loro tipo: storico (iShares,
  Vanguard), atteso (SPDR), dell'indice (Xtrackers), non indicato (HSBC). Il
  valore del portafoglio è la media armonica ponderata sugli euro, calcolata
  solo fra valori dello stesso tipo.

### 2.11 Aree, mercati e mappa (dalla 1.5.0)

Le aree e i mercati sono somme dei paesi delle posizioni (nessun dato nuovo).
I mercati seguono la classificazione MSCI in vigore a ottobre 2026 (23
sviluppati, 24 emergenti; gli altri «di frontiera e altri»). La mappa usa i
confini Natural Earth 1:110m (dominio pubblico), semplificati da
`tools/genera_mappa.py` in `resources/mappa/mondo.json` (174 paesi più 27 punti
per i paesi troppo piccoli da disegnare).

### 2.12 Obiettivi, variazioni e simulatore (dalla 1.5.0)

- **Obiettivi**: livelli tipi di investimento, aree (sulla parte azionaria) e
  singoli ETF; ogni livello somma a 100%. Scostamento = quota attuale − quota
  obiettivo; euro per tornare all'obiettivo = base × obiettivo − attuale. Un
  versamento si ripartisce prima sulle voci sotto obiettivo, in proporzione a
  quanto manca, poi secondo gli obiettivi. Solo descrittivo.
- **Variazioni**: a ogni analisi si salva una fotografia del giorno fatta di
  sole percentuali (120 giorni); la scheda confronta le ultime due giornate.
  Quando un emittente pubblica una composizione con una data nuova, prima di
  sostituirla si registra il confronto (titoli entrati e usciti, rotazione =
  metà della somma delle variazioni di peso, primi 10).
- **Simulatore**: analizza un portafoglio ipotetico con lo stesso motore; gli
  ETF che mancano si scaricano dalle stesse fonti. Il portafoglio vero non
  cambia finché non si preme *Applica*, che prima ne salva una copia.

### 2.13 Importi dalle quote e cambi BCE (dalla 1.5.0, facoltativo)

Per una posizione in quote: importo = quote × NAV ÷ cambio BCE (unità di valuta
per 1 euro). Il NAV viene dalla pagina dell'emittente con la sua data (Amundi
senza data, dichiarato); i cambi da
`https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml` e, quando
servono più giorni, `eurofxref-hist-90d.xml`. Si usa il cambio del giorno del
NAV o del giorno lavorativo precedente più vicino (al massimo 5 giorni); NAV con
più di 10 giorni o cambio mancante: nessun importo nuovo, resta l'ultimo, con un
avviso. Le quote e gli importi restano sul PC.

### 2.14 Importazione dal file del broker (dalla 1.5.0)

Il file (CSV, TXT, XLSX, XLS o tabella HTML salvata come .xls) si legge sul PC.
La riga delle intestazioni si cerca fra le prime 60; le colonne si riconoscono
per nome (sinonimi italiani e inglesi), con le intestazioni tipiche di Degiro,
Fineco e Directa. Il separatore decimale si deduce dai numeri del file (o si
sceglie); dalla 1.7.0 numeri come `1.500` o `104,520`, che si possono leggere
in due modi, non decidono da soli il formato e, se il file ha solo numeri
ambigui, il programma chiede di sceglierlo. Come controvalore si preferisce il
valore di mercato e non si usano mai le colonne del costo d'acquisto (prezzo
medio di carico, *book value*). Un ISIN vale solo se supera la cifra di controllo; una riga è
proposta come ETF se il nome lo dice (ETF, UCITS, nomi degli emittenti) o se
l'ISIN è nei cataloghi degli emittenti già scaricati.

### 2.15 Notizie ETF (dalla 1.7.0)

Le notizie vengono dai feed RSS/Atom pubblici di 9 fonti (15 dalla 1.10.0, vedi
2.18; 14 dalla 1.11.0, tolta LSEG Lipper Alpha il cui robots.txt esclude il feed) scelte una per una (`app/notizie/fonti.py`): stampa specializzata sugli ETF, riviste per i
professionisti del risparmio gestito, ricerca sui flussi e l'autorità europea
ESMA. Per le fonti che trattano anche altro, un filtro tiene solo le notizie
che parlano di ETF (o, per ESMA, di vigilanza su fondi e mercati). Ogni
collegamento deve stare sui domini della fonte; un documento che dichiara
entità XML è rifiutato. Prima di leggere un feed il programma legge il
`robots.txt` del sito (valido 24 ore) e ne rispetta divieti e `Crawl-delay`;
una fonte non si rilegge prima di 30 minuti (5 con «Aggiorna»), e all'apertura
della finestra l'aggiornamento parte da solo solo se l'ultimo ha più di 2 ore.
Titoli e sommari restano quelli pubblicati: il programma li pulisce dall'HTML
ma non li modifica né li riassume. L'archivio locale tiene 180 giorni di
notizie, al massimo 300 per fonte.

### 2.16 Notizie sul portafoglio, simulatore interrompibile, CSV internazionale (dalla 1.8.0)

**Quali notizie riguardano il portafoglio** (`app/notizie/portafoglio.py`). Per
ogni ETF in portafoglio il programma prepara tre «chiavi»: l'ISIN; il nome
distintivo del fondo, cioè il nome fino a «UCITS», «ETF» o alla prima
parentesi, purché abbia almeno 3 parole e 12 caratteri («iShares Core MSCI
World» sì, il generico «MSCI World» no, perché riguarda decine di fondi); il
ticker, solo se di 4-6 lettere o cifre, scritto in maiuscolo nella notizia e non una
parola comune (GOLD, CASH... sono esclusi). Una notizia che contiene una di
queste chiavi è di livello **ETF** (★, in giallo); una che cita solo
l'emittente di un ETF in portafoglio è di livello **emittente** (in azzurro).
Il confronto avviene sul PC: alle fonti non arriva nulla del portafoglio. Il
pulsante «Notizie ETF (N)» conta le notizie dei due livelli uscite dopo
l'ultima chiusura della finestra e negli ultimi 14 giorni. Dopo «Aggiorna
dati» le fonti si rileggono in sottofondo con le stesse regole della finestra
(al più ogni 2 ore, un solo lettore alla volta).

**Simulatore interrompibile.** La simulazione riceve un segnale di
interruzione: l'ETF in corso finisce, gli altri ETF nuovi non vengono
scaricati e il confronto si calcola con quello che c'è. Gli ETF rimasti senza
dati entrano nell'importo ma non nelle esposizioni e sono elencati nel
risultato.

**CSV internazionale.** Lo stesso contenuto, con la virgola come separatore e
il punto decimale. La scelta vale per l'esportazione e per i CSV del Catalogo
ETF; il file `LEGGIMI_export.txt` dice quale formato è stato usato.

### 2.17 Cinque lingue (dalla 1.9.0)

**Come è fatto** (`app/i18n`). Il programma è scritto in italiano e i testi
italiani nel codice sono la chiave delle traduzioni: `resources/i18n/en.json`,
`fr.json`, `de.json`, `es.json` contengono `{testo italiano: traduzione}`. In
italiano non si consulta nessun catalogo: il programma scrive esattamente i
testi di prima (i test lo verificano).

- Le finestre, il report PDF, il file Excel, i CSV e la riga di comando
  traducono i propri testi con `tr("...")` (con segnaposto con nome,
  `tr("{n} ETF letti", n=4)`) e `trn()` per singolare e plurale.
- Analisi, provider, controlli e servizio **non traducono**: producono testi
  in italiano, segnati con `N_()`, perché molti finiscono nel database
  (esiti dei download, avvisi di validazione, errori) e devono potersi leggere
  in qualunque lingua anche dopo un cambio. Le finestre e i file li traducono
  quando li mostrano con `tr_testo()`, che riconosce il testo intero, un
  modello con segnaposto (traducendo anche i valori: un paese, un settore) o
  le singole frasi. Anche le etichette dei dati (paesi, settori, categorie,
  rating, scadenze, aree) restano chiavi italiane e si traducono solo a schermo.
- Numeri, percentuali e date (`app/utils/formato.py`) seguono la lingua:
  1.234,56 / 28,44% / 06/12/2026 in italiano, 1,234.56 / 28.44% in inglese,
  28,44 % con lo spazio in francese, tedesco e spagnolo, 06.12.2026 in
  tedesco. Gli importi scritti dall'utente si leggono con la regola della
  lingua: in inglese "25,000" sono venticinquemila e "25.000" è il caso
  ambiguo, rifiutato; nelle altre lingue il contrario.
- La lingua si sceglie in Impostazioni (chiave `interfaccia/lingua`) e vale dal
  riavvio, che il programma propone subito. Senza scelta: la lingua
  dell'installatore, se no quella di Windows, se no l'inglese. La variabile
  `ETFPA_LINGUA` (prove automatiche) ha la precedenza. Dalla 1.12.0 la lingua si
  sceglie anche all'apertura del programma, e lì vale subito (§ 2.19).
- Guida: `resources/guida/guida.html` (italiano) e `guida_<lingua>.html`, con
  le schermate in `img` e `img_<lingua>`, generate dalla finestra vera con
  `tools/genera_immagini_guida.py` e il portafoglio dimostrativo.
- `tools/estrai_testi.py` estrae i testi da tradurre (`traduzioni/testi.json`)
  e con `--verifica` controlla i cataloghi: nessun testo mancante, stessi
  segnaposto, stessi tag HTML, stessi acceleratori. `tools/controlla_lingua.py`
  apre tutte le finestre e produce Excel e PDF in una lingua e segnala ogni
  testo rimasto in italiano. Entrambi girano nei test.

**Che cosa non si traduce.** Titoli e sommari delle notizie (sono quelli delle
fonti), nomi dei titoli e dei fondi, obiettivi d'investimento scaricati dagli
emittenti (si chiede la lingua del programma quando l'emittente la offre,
altrimenti l'inglese) e il registro tecnico del programma (resta in italiano).

### 2.18 Notizie in cinque lingue, ETF chiusi o fusi, notizie nel PDF (dalla 1.10.0)

**Fonti.** Alle 9 fonti in italiano e in inglese se ne aggiungono 6, scelte
con gli stessi criteri: L'Agefi e Allnews (francese), Institutional Money e
Börse Frankfurt (tedesco), FundsPeople España e Funds Society (spagnolo). Ogni
fonte riceve la richiesta con la propria lingua (`Accept-Language`) e con il
nome generico del programma. Il filtro delle fonti generaliste riconosce anche
le parole francesi, tedesche e spagnole che indicano gli ETF (trackers, fonds
indiciels, Indexfonds, fondos cotizados...). Institutional Money pubblica anche
contenuti a pagamento, dichiarati nel feed con la categoria «Advertorial»: sono
esclusi.

**ETF forse chiusi o fusi** (`app/analytics/chiusure.py`). Due segnali,
calcolati sul PC con i dati già salvati:

1. *Catalogo dell'emittente* (gravità Alto). Per sei emittenti (iShares,
   Amundi, Vanguard, SPDR, HSBC, Franklin Templeton) il programma legge il
   catalogo completo degli ETF, al più una volta al giorno durante «Aggiorna
   dati», e registra ogni lettura in cui è arrivato tutto il catalogo, con il
   numero di prodotti. Se un ETF del portafoglio c'era in una lettura
   precedente e manca nell'ultima lettura completa, di solito il fondo è stato
   chiuso, fuso o ritirato dalla vendita. Se l'ultima lettura ha meno dell'80%
   dei prodotti della precedente non si segnala nulla: il catalogo potrebbe
   essere arrivato a metà. Per gli altri emittenti, che non pubblicano un
   catalogo completo leggibile, vale solo il segnale delle notizie.
2. *Notizie* (gravità Medio, `app/notizie/chiusure.py`). Una notizia degli
   ultimi 120 giorni cita l'ETF con le stesse chiavi delle notizie sul
   portafoglio (ISIN, nome distintivo, ticker) e, nella stessa frase o nel
   titolo, usa una parola di chiusura, liquidazione, cancellazione dalla
   quotazione o fusione in una delle cinque lingue. Prima di cercare si tolgono
   i modi di dire di borsa con le stesse parole («prezzo di chiusura», «chiude
   in rialzo», «closing price», «cours de clôture», «Schlusskurs», «al
   cierre», «merger arbitrage»...); «chiude», «closes», «ferme», «cierra»
   contano solo se seguiti, entro poche parole, da ETF, fondi o comparti e non
   da una parola d'andamento («in rialzo», «higher», «en positivo»).

Il programma riconosce le parole, non il significato: l'avviso dice che cosa ha
visto e dove controllare.

**Appendice del report PDF.** Dopo le fonti, le notizie dell'archivio locale
che citano un ETF del portafoglio (ultimi 90 giorni, al massimo 30) o il suo
emittente (ultimi 30 giorni, al massimo 20), con data, fonte e lingua, titolo
con il collegamento all'articolo e il segno «chiusura o fusione?». Se le
notizie non sono mai state lette, l'appendice non c'è.

### 2.19 Lingua all'apertura, licenze, app del Microsoft Store (dalla 1.12.0)

**Scelta della lingua all'apertura** (`app/gui/lingua_dialog.py`; le decisioni in
`app/i18n`). Prima della finestra principale compare una piccola finestra con le cinque
lingue, già selezionata quella che il programma userebbe da solo; la conferma la rende
subito la lingua del programma, senza riavvio. Compare se `interfaccia/lingua_chiesta`
manca o è falso (primo avvio, primo avvio dopo l'aggiornamento) oppure se
`interfaccia/chiedi_lingua_all_avvio` è vero (casella «Mostra questa scelta a ogni
avvio», ripetuta in Impostazioni). La conferma salva la lingua e le due impostazioni;
chiusa con la X o con Esc la finestra non salva nulla e ricompare all'avvio dopo. Non
compare con `ETFPA_LINGUA` né nel riavvio proposto dopo un cambio di lingua in
Impostazioni: il programma passa al nuovo avvio la variabile `ETFPA_RIAVVIO_LINGUA`, che
vale solo per quell'avvio. A un utente nuovo l'installatore scrive la lingua scelta
durante l'installazione e `lingua_chiesta`: chi installa non viene interrogato due volte.
Dalla stessa versione l'icona del programma vale per tutte le sue finestre.

**Licenze** (`app/gui/licenze_dialog.py`). *Aiuto > Informazioni sul programma* dice con
quali licenze si distribuisce il programma (licenza MIT; Qt e PySide6 con la GNU
LGPL versione 3) e ha il pulsante «Licenze»: a sinistra l'elenco dei documenti, a destra
il testo, nella lingua originale. I documenti sono `LICENSE`, `THIRD_PARTY_NOTICES.txt` e
la cartella `licenze`; nel programma compilato `build.spec` aggiunge i file di licenza di
ogni libreria inclusa e interrompe la compilazione se ne manca uno.

**App del Microsoft Store** (`app/config.py`, `in_pacchetto_msix`). Il programma
compilato chiede a Windows se gira dentro un pacchetto MSIX (`GetCurrentPackageFullName`,
nessun file segnale). Solo in quel caso: dati, cache e log in
`%LOCALAPPDATA%\Packages\<nome di famiglia del pacchetto>\LocalCache\ETFPortfolioAnalyzer`,
separati da quelli della versione classica e fuori dai backup di Windows; impostazioni
nel file `impostazioni.ini` di quella cartella invece che nel registro di Windows; le
finestre «Salva» propongono la cartella Documenti, perché Windows cancella la cartella
del pacchetto quando l'app viene disinstallata. `ETFPA_DATA_DIR` ha sempre la
precedenza; fuori dal pacchetto non cambia nulla.

### 2.20 Il nome ImieiETF (dalla 1.13.0)

**Due nomi.** Il nome che si vede, ImieiETF, è scritto in un solo punto:
`NOME_PROGRAMMA` in `app/config.py`. Da lì lo prendono le finestre, la finestra *Aiuto >
Informazioni sul programma*, le esportazioni e la riga di comando; uguale in tutte le
lingue, perché è un nome proprio. Il nome tecnico, `APP_NAME = "ETFPortfolioAnalyzer"`,
è quello con cui il programma è nato e non cambia: decide la cartella dei dati
(`%LOCALAPPDATA%\ETFPortfolioAnalyzer`, e `LocalCache\ETFPortfolioAnalyzer` nel pacchetto
del Microsoft Store), la chiave delle impostazioni nel registro di Windows e lo User-Agent
con cui il programma si presenta ai siti (§ 5). Così chi aggiorna dalla 1.12.0 o da una
versione precedente ritrova subito portafogli, dati e impostazioni, e i siti vedono
arrivare lo stesso nome di prima.

**I file.** Il programma è `ImieiETF.exe`, l'installatore
`ImieiETF_Setup_<versione>.exe`, il pacchetto per lo Store
`ImieiETF_<versione>_x64.msix`. L'installatore, sopra un'installazione precedente, toglie
il vecchio `ETFPortfolioAnalyzer.exe` e le vecchie icone «ETF Portfolio Analyzer» e lascia
il programma nella cartella in cui era installato.

**L'aiuto dell'IA.** Dalla stessa versione la finestra *Informazioni sul programma* dice,
nella lingua del programma, la frase del README: il programma è sviluppato con l'aiuto di
un assistente di intelligenza artificiale (IA), e ogni versione è provata dall'autore e
dai test automatici prima di essere pubblicata.

### 2.21 Avviso di versione nuova, «Segnala un problema» e sentinella (dalla 1.14.0)

**L'indirizzo del progetto** è scritto in un solo punto: `REPOSITORY_GITHUB` in
`app/config.py` (oggi `FCLBAT/ImieiETF`). Da lì vengono la pagina del progetto,
l'indirizzo dell'API per l'ultima versione e quello di una segnalazione nuova (§ 6); chi
fa una copia derivata del progetto cambia quella riga.

**Avviso di versione nuova.** Al massimo una volta al giorno, dopo l'apertura della
finestra principale, il programma chiede a GitHub l'ultima versione pubblicata
(`releases/latest` dell'API, § 6). La richiesta gira in sottofondo, come gli altri lavori
(`QThreadPool`), quindi la finestra non aspetta, e passa dal client HTTP del programma
(`app/networking/http.py`): stesso User-Agent e `robots.txt` letto prima (quello di
`api.github.com` non esiste, quindi per la RFC 9309 non c'è alcun divieto). Della
risposta si leggono solo `tag_name` (per esempio «v1.14.0») e `html_url`. Le versioni si
confrontano come numeri, parte per parte (la 1.14.0 è più recente della 1.9.0); un
`tag_name` che non è un numero di versione valido non dà alcun avviso.

Se la versione pubblicata è più recente di quella in uso e non è quella saltata, compare
la finestra «Versione nuova disponibile», con il numero delle due versioni («È
disponibile ImieiETF … Stai usando la versione …»). La finestra non blocca il resto del
programma e ha tre pulsanti:

- «Apri la pagina di download» apre nel browser `html_url`, solo se è una pagina del
  progetto (l'indirizzo comincia con `https://github.com/`, `REPOSITORY_GITHUB` e `/`);
  altrimenti apre la pagina dell'ultima versione del progetto;
- «Non ora» chiude la finestra: l'avviso torna alla prima apertura del programma in un altro
  giorno;
- «Salta questa versione»: il controllo automatico non la propone più (*Aiuto > Controlla
  aggiornamenti…* la mostra comunque); una versione ancora più recente sì.

Il programma non scarica e non installa nulla: l'aggiornamento resta quello di sempre
(installatore sopra la versione vecchia, o il file portatile sostituito).

Le impostazioni stanno con le altre (registro di Windows, o `impostazioni.ini` con
`ETFPA_DATA_DIR` e nell'edizione dello Store): `aggiornamenti/controlla` (predefinito:
sì), `aggiornamenti/ultimo_controllo` (la data dell'ultimo controllo automatico, annotata
quando parte, anche se poi non riesce: al massimo un tentativo al giorno; il controllo dal
menu non la cambia) e `aggiornamenti/salta_versione`. In Impostazioni la casella
«Controlla una volta al giorno se c'è una versione nuova» ha la nota «Il programma chiede
a GitHub solo il numero dell'ultima versione: non invia nessun dato.».

**Quando non parte il controllo automatico:** con la casella spenta; se il programma è
già in Modalità offline nel momento in cui il controllo dovrebbe partire (una sola volta
per sessione, pochi secondi dopo l'apertura della finestra, `RITARDO_ALL_AVVIO`): la
Modalità offline non è un'impostazione salvata, la sceglie chi usa il programma, e
all'apertura non è attiva; nell'edizione del Microsoft Store (`in_pacchetto_msix()`,
§ 2.19), dove gli aggiornamenti arrivano dallo Store: lì la casella non c'è e *Aiuto >
Controlla aggiornamenti…* risponde «In questa edizione gli aggiornamenti arrivano dal
Microsoft Store.» senza alcuna richiesta in rete; durante l'autodiagnosi
(`--selftest-gui`) e i test automatici, che non usano la rete.

*Aiuto > Controlla aggiornamenti…* controlla subito, anche se oggi il controllo è già
stato fatto, e risponde sempre: con la finestra della versione nuova, con «Stai già
usando l'ultima versione (…).» oppure con «Non è stato possibile controllare se c'è una
versione nuova. Riprova più tardi.». Il controllo del menu non guarda la casella né la
Modalità offline: parte anche con la casella spenta e in Modalità offline, perché lo
chiede chi usa il programma (`ControlloAggiornamenti.dal_menu` in
`app/gui/aiuto_online.py`).

**«Segnala un problema».** *Aiuto > Segnala un problema…* apre nel browser la pagina di
una segnalazione nuova del progetto con il modello «Problem / Problema» del repository
(`issues/new?template=problema.md`). Nel riquadro «Avvisi, dal più grave» della Dashboard
e nella finestra degli avvisi, accanto agli avvisi che indicano un guasto di una fonte
automatica (download non riuscito, file della fonte non leggibile o non valido, fonte che
risponde con un errore), e solo a quelli, c'è il collegamento «Segnala un problema». Non
c'è per gli emittenti con il solo import manuale, per gli ISIN senza fonte automatica,
per i dati soltanto vecchi, per le chiusure e fusioni, per gli avvisi informativi, dopo la
Modalità offline, per gli errori del programma o del PC (errore imprevisto o inatteso,
permessi, disco), per i prodotti senza una composizione da scaricare (ETC Invesco a
sottostante fisico) e per i problemi di collegamento che possono dipendere dal PC (errore
di rete, fonte troppo lenta, robots.txt non raggiungibile: `_COLLEGAMENTO` in
`app/analytics/controllo.py`; le altre esclusioni sono in `_NON_GUASTI`).

Il collegamento apre la pagina `issues/new` del progetto con titolo e testo già scritti,
brevi, nella lingua del programma:

- titolo: l'emittente e l'ISIN seguiti da «: problema con la fonte»;
- testo: in cima, fra i segni di commento `<!-- -->` (la vede chi scrive, nella pagina
  pubblicata non compare), la frase «Prima di inviare controlla il testo: la segnalazione è
  pubblica.»; poi la versione del programma, l'emittente, l'ISIN, il testo dell'avviso e la
  data.

Mai importi, altri ISIN, nomi di file o percorsi del PC. L'indirizzo è costruito con
`urllib.parse` e resta di lunghezza contenuta. Il programma non invia nulla: apre solo il
browser. La segnalazione la invia chi la vede, dopo averla controllata, con un account
GitHub gratuito, ed è pubblica. Il testo precompilato viaggia nell'indirizzo della
pagina: GitHub lo riceve quando la pagina si apre, ma diventa pubblico solo se la
segnalazione viene inviata.

**Sentinella settimanale** (`tools/sentinella.py` e il flusso
`.github/workflows/sentinella.yml`, nome «Sentinella»). Gira su GitHub Actions una volta
alla settimana, il lunedì, e quando la si avvia a mano. Per ognuno dei nove emittenti
automatici (iShares, Amundi, SPDR, HSBC, Vanguard, J.P. Morgan, Franklin Templeton, VanEck,
Invesco) prova 2 ETF: uno azionario e uno obbligazionario dove l'emittente ne ha,
altrimenti due azionari di tipo diverso. Gli ISIN sono scelti fra quelli già presenti nel
progetto 1.13.0 (portafoglio dimostrativo e inventario dei cataloghi; per J.P. Morgan,
Franklin Templeton, VanEck e Invesco, che lì non ci sono, quelli già provati da
`tools/verifica_end_to_end.py` e dai test), preferendo gli ETF più diffusi
dell'emittente: nessun ISIN nuovo. La catena è quella vera del programma, come nella prova
delle fonti (`tools/live_check.py`): l'ISIN riconosciuto dal suo emittente, download,
lettura, controlli, con il client HTTP del programma (robots.txt, User-Agent, pause). Un
emittente che fallisce viene riprovato una volta dopo 15 minuti (opzione dello
strumento), nella stessa corsa: è «guasto» solo se fallisce due volte di fila, così un
errore di rete passeggero non apre segnalazioni. Il rapporto, in JSON e in Markdown,
compare anche nel riepilogo della corsa (`$GITHUB_STEP_SUMMARY`) e non contiene dati
personali.

Per ogni emittente guasto il flusso cerca una segnalazione aperta con l'etichetta
`sentinella` e il titolo «Sentinella: » seguito dal nome dell'emittente: se c'è aggiunge
un commento, altrimenti la apre (e crea l'etichetta se manca). Per ogni emittente tornato
a funzionare che ha una segnalazione aperta, la commenta e la chiude. Mai più di una
segnalazione aperta per emittente. Il testo è in italiano, con l'esito, l'ISIN provato,
l'errore e il collegamento alla corsa, e ricorda che, se nel programma sul PC lo stesso
ETF si aggiorna senza problemi, può essere un falso allarme: i siti a volte bloccano i
server di GitHub. Il flusso ha solo i permessi `contents: read` e `issues: write`, gira
sui server di GitHub e non tocca i dati di nessun utente.

**Prova non affidabile.** Se la sentinella stessa ha un errore, oppure se tutti gli
emittenti provati (quando sono almeno tre) risultano guasti insieme, quasi sempre per la
rete della macchina di GitHub e non per i siti, lo strumento esce con il codice 1: il
passo della prova diventa rosso, GitHub manda la mail della corsa fallita, il passo delle
segnalazioni non parte e nessuna segnalazione viene aperta, commentata o chiusa; il
riepilogo dice perché. Quando la prova è affidabile la corsa resta verde anche con uno o
più emittenti guasti: lo dicono il riepilogo e le segnalazioni.

**Tempi e corsa a mano.** Di solito la corsa dura pochi minuti, fino a circa mezz'ora se
un emittente va riprovato dopo 15 minuti; il flusso ha un tempo massimo di 2 ore (105
minuti per il passo della prova). GitHub può far partire la corsa del lunedì in ritardo,
anche di qualche ora. La corsa a mano (*Actions > Sentinella > Run workflow*) ha tre
caselle: `emittenti` (solo alcuni; vuota: tutti e nove), `attesa_minuti` (l'attesa prima
del nuovo tentativo, da 0 a 30) e `segnalazioni` (con la spunta, il valore predefinito,
apre, commenta e chiude le segnalazioni come la corsa del lunedì; senza la spunta è una
prova veloce che non le tocca).

GitHub spegne i flussi programmati di un repository pubblico dopo 60 giorni senza
attività: la sentinella si riattiva da *Actions > Sentinella > Enable workflow*.

**Che cosa la sentinella non vede.** Prova 2 ETF per emittente: un guasto che riguarda
solo fondi diversi dai due provati, o un tipo di fondo che non prova, lo scopre chi lo usa,
che può segnalarlo con «Segnala un problema». Non prova nemmeno la scelta dell'emittente a
partire dall'ISIN: chiama direttamente l'emittente atteso, quindi un guasto in quel passo
del programma non lo vede. Gli emittenti con il solo import manuale non li prova.

---

## 3. Le colonne di confronto con l'emittente

Nelle schede Paesi e Settori ci sono tre colonne — **Emittente**, **Programma
(stessi ETF)**, **Differenza** — e sotto la tabella una riga che dice su quale
quota di capitale il confronto è fatto, a che data, e qual è lo scarto
massimo.

Prima di sottrarre, il programma allinea tre cose:

1. **Stesso insieme di ETF.** Un ETF per cui l'emittente non pubblica nulla
   esce da *entrambe* le colonne.
2. **Stesso denominatore**, letto dai dati e non assunto: se nella tabella
   dell'emittente compare una voce che non è un paese o un settore — la riga
   «Liquidità e/o derivati» di iShares — allora sta contando sul fondo intero
   e il programma mostra a sua volta la quota non classificata; se quella riga
   non c'è (Vanguard, SPDR), l'emittente normalizza sui titoli che elenca e il
   programma viene riportato sulla stessa base.
3. **Stesso oggetto.** Una tabella che descrive l'**indice** non entra nel
   confronto.

Che cosa pubblica ciascun emittente, verificato il 18 e 19/09/2026:

| Emittente | Cosa pubblica | Si riferisce a | Paesi | Settori |
|---|---|---|---|---|
| SPDR / State Street | pagina di prodotto (JSON interno alla pagina) | **fondo** | sì, 23 voci | sì, 11 voci |
| iShares | pagina di prodotto, siti IT e NL | **fondo** | no | sì, 12 voci |
| Vanguard | pagina di prodotto | **fondo** | sì, 16 voci | no |
| Amundi | report mensile PDF | **indice** | sì | sì |
| UBS, Xtrackers, VanEck | nulla di leggibile | — | — | — |

Due avvertenze che nascono da misure, non da opinioni:

**Il report mensile Amundi descrive l'indice, non il fondo.** I due grafici
stanno sotto il titolo «Dati dell'indice» e hanno legenda «Indice»; il
programma legge quella legenda e per questo non li mette a confronto. Che
siano due cose diverse lo dimostra Amundi stessa: nello stesso PDF i «Primi
dieci titoli dell'indice» danno ASML al 4,28 %, mentre la pagina di prodotto
dà ASML al 4,09 % nel fondo.

**Come si legge il report mensile Amundi (dalla 1.3.3).** Dal report del
30/09/2026 Amundi produce i PDF con un altro programma e tutto il testo sta in
un «Form XObject»: il lettore lo cerca anche lì. Ogni etichetta viene appaiata
alla cifra alla sua destra **nello stesso grafico** (i due grafici sono
affiancati: prima una voce vuota come «Altro» poteva prendere la cifra del
grafico accanto). Per gli ETF ESG/PAB il grafico ha due serie, «Indice» e
«Indice tradizionale»: si usa «Indice». Una tabella è accettata se ha almeno 5
voci e somma fra 95 e 105, oppure, con meno voci (ETF di un solo paese o
settore), se somma fra 99,5 e 100,5; altrimenti non viene mostrata. Verifica
su 85 report reali dei due formati: letture identiche a quelle di un secondo
lettore scritto da capo su poppler.

**UBS, Xtrackers e VanEck sono stati cercati fino in fondo.** Della GraphQL
UBS sono stati sondati diciotto nomi di query plausibili: nessuno esiste, e
l'introspezione è disattivata. Le pagine di prodotto dei tre arrivano come
guscio vuoto che il browser riempie da solo — quella Xtrackers pesa 2.337 byte
e non contiene le parole «Sector», «Country» né «Weight». Il programma non
esegue JavaScript.

---

## 4. Che cosa è stato verificato, e come

### 4.1 Il confronto con i dati degli emittenti

Per ogni emittente che pubblica una ripartizione del **fondo**, il programma
la scarica e la confronta voce per voce con il proprio calcolo. La tolleranza
non è una costante scelta a mano: viene dai **decimali con cui la fonte
pubblica**, più il rumore dell'aritmetica in virgola mobile.

Misure su un ETF azionario per ciascuno dei tre emittenti:

| Emittente | Voci confrontate | Scarto massimo | Tolleranza |
|---|---|---|---|
| SPDR | 23 paesi + 11 settori | **0,000004** | 0,0000105 |
| iShares | 12 settori | **0,0049** | 0,0050 |
| Vanguard | 16 paesi | **0,0046** | 0,0050 |

Su SPDR, che pubblica sei decimali, il programma riproduce **tutte e 34 le
voci** con uno scarto di quattro milionesimi di punto — cioè il rumore del
calcolo. Su iShares e Vanguard, che pubblicano due decimali, lo scarto
massimo è sotto la soglia dell'arrotondamento.

Si esegue con `VERIFICA_RIPARTIZIONI.bat`.

### 4.2 Il completamento incrociato, provato alla cieca

Il metodo: si prende un ETF di cui l'emittente **pubblica** paese e settore,
si nasconde quello che ha dichiarato, si lascia che il programma lo
ricostruisca dai file di altri emittenti, e si confronta con l'originale.

Risultato su sei ETF di quattro emittenti:

| | Ricostruzioni | Identiche | Definizione diversa | **Errori** |
|---|---|---|---|---|
| Paese | 1.162 | 1.155 (99,398 %) | 7 | **0** |
| Settore | 1.162 | 1.144 (98,451 %) | 18 | **0** |

Le 25 differenze non sono sviste: sono **definizioni diverse fra emittenti**,
presenti nei loro stessi file. Xtrackers scrive «Irlanda» per Linde plc (dove
la società è domiciliata) mentre SPDR, iShares e Amundi scrivono «Stati
Uniti» (dove sta il rischio); Xtrackers mette Alphabet e Meta in Information
Technology mentre gli altri seguono il GICS e le mettono in Communication
Services. In ogni caso il valore dell'emittente è dichiarato da qualcun altro
nell'anagrafica: **zero ricostruzioni inventate**.

Si esegue con `.venv\Scripts\python.exe tools\verifica_anagrafica.py`.

### 4.3 Copertura dei dati, prima e dopo

| Emittente | ETF misurati | Senza paese, prima | dopo | Senza settore, prima | dopo |
|---|---|---|---|---|---|
| UBS | 4 | 100,00 % in ciascuno | **0,00 %** in tre, **0,02 %** nel quarto | 100,00 % in ciascuno | **0,00 %** in tutti e quattro |
| Xtrackers | 1 | 0,00 % | 0,00 % | 5,46 % | **0,54 %** |

Le righe UBS con tipo di strumento sconosciuto (fino al 100 % del peso) sono
scese a **zero**.

### 4.4 Test automatici

I test automatici (quanti sono e l'esito dell'ultima esecuzione, anche senza i file degli
emittenti: [RISULTATI_TEST.md](RISULTATI_TEST.md); fra questi `test_guida_completa.py`, che
confronta la guida con il codice) girano senza rete, su file veri degli emittenti tenuti
come fixture sul computer di chi sviluppa (non sono nel repository pubblico; dalla 1.5.0
anche J.P. Morgan, HSBC e i cambi BCE; il PDF Amundi da 2.029.997 byte, la pagina iShares
da 1.007.279, la pagina SPDR da 218.007, la pagina Vanguard da 493.821, il file Xtrackers
da 93.650). Una fixture costruita dall'output del parser invece che dal file
scaricato ha già causato un errore di scala di 100 volte: da allora le
fixture sono i file originali.

`ESEGUI_TUTTO.bat` esegue in sequenza: test offline, controllo del
`robots.txt` di tutte le fonti, test live sui provider obbligatori, costruzione
dell'eseguibile e avvio di prova sia a riga di comando sia con l'interfaccia.

---

## 5. Regole che il programma si dà

**Non inventare.** Un dato mancante resta mancante, dichiarato, con la quota
di portafoglio che rappresenta. Nessuna stima, nessuna interpolazione.

**Fermarsi nel dubbio.** Meglio nessun dato che il dato sbagliato: se la
pagina scaricata non dimostra di essere quella del fondo richiesto, viene
scartata.

**Rispettare il `robots.txt`.** Dalla 1.11.0 il client HTTP
(`app/networking/robots.py`) legge il `robots.txt` di ogni sito prima di ogni
richiesta, secondo la RFC 9309, e non chiede gli indirizzi esclusi. Per questo
Xtrackers è passato all'import manuale: `etf.dws.com/robots.txt` esclude sia il
percorso dei costituenti (`/etfdata/`) sia le schede JSON (`/api/`). Fino alla
1.10.0 il programma scaricava comunque i file degli ETF in portafoglio, uno alla
volta: non è più così. Il riconoscimento degli ETF Xtrackers usa le sitemap,
che il robots.txt consente.

**Presentarsi con il proprio nome.** Ogni richiesta porta lo User-Agent
`ETFPortfolioAnalyzer/<versione>`: è il nome tecnico del programma, rimasto uguale anche
con il nome ImieiETF della 1.13.0 (§ 2.20). Fino alla 1.10.0 le richieste a UBS usavano
l'identificativo generico della libreria HTTP, perché UBS rifiuta quelle che
portano il nome del programma; presentarsi in un altro modo per superare un
rifiuto non è corretto verso il sito, quindi dalla 1.11.0 UBS non si interroga
più.

**Chiedere solo ciò che serve.** Agli emittenti arriva l'ISIN del fondo, mai importi o
portafoglio. Dalla 1.14.0 il programma si collega anche a GitHub, da solo al massimo una
volta al giorno e quando lo si chiede dal menu Aiuto, per il solo numero dell'ultima
versione (§ 2.21): la richiesta passa dallo stesso
client, con lo stesso User-Agent e il controllo del `robots.txt`, e non porta con sé
nessun dato. «Segnala un problema» invece non si collega: apre il browser.

**Niente aggiramento di protezioni.** Dove una fonte respinge i client
automatici, l'ETF va in import manuale e viene detto.

**Dire da dove viene ogni numero.** Ogni ETF ha nella scheda *Fonti dati*
l'indirizzo esatto, il metodo, la data del dato e la sua età.

---

## 6. Gli indirizzi, per intero

```
iShares    https://www.ishares.com/varnish-api/blk-product-screener-server/
             api/v1/product-screener/product-data            (catalogo)
           https://www.ishares.com/varnish-api/uk-retail01-product-data/
             product-data/api/v2/get-product-data            (posizioni)
           https://www.ishares.com/<sito>/prodotti/<portfolioId>/x
             ?siteEntryPassthrough=true                      (ripartizioni)

Amundi     https://www.amundietf.nl/mapi/ProductAPI/getProductsData
                                                  (catalogo e posizioni)
           https://www.amundietf.it/pdfDocuments/monthly-factsheet/...
                                                  (report mensile, indice)

Vanguard   https://www.vanguard.co.uk/gpx/graphql            (posizioni)
           https://www.vanguard.co.uk/professional/product/etf/.../<portId>/x
                                                             (ripartizioni)

SPDR       https://www.ssga.com/bin/v1/ssmp/fund/fundfinder  (catalogo)
           https://www.ssga.com/library-content/products/fund-data/etfs/emea/
                                                             (posizioni)
           https://www.ssga.com/uk/en_gb/intermediary/etfs/<slug>
                                                             (ripartizioni)

UBS        (fino alla 1.10.0; dalla 1.11.0 import manuale)
           https://www.ubs.com/app/HA4/api/api/token-service/get-token
           https://www.ubs.com/app/HA4/api/graphql/          (posizioni)

Xtrackers  https://etf.deutsche-am.com/{it-it,de-de,en-gb}/sitemap.xml
                                                  (catalogo, dalla 1.11.0)
           https://etf.dws.com/etfdata/export/GBR/ENG/excel/product/
             constituent/<ISIN>/      (posizioni: dalla 1.11.0 solo dal
                                       browser dell'utente, robots.txt)

VanEck     https://www.vaneck.com/<paese>/<lingua>/<classe>-etf/<ticker>-pcf-xls/

HSBC       https://www.assetmanagement.hsbc.co.uk/api/v1/token/issue (gettone)
           https://www.assetmanagement.hsbc.co.uk/api/v1/nav/funds    (catalogo, NAV)
           https://www.assetmanagement.hsbc.co.uk/api/v1/detail/presentation
           https://www.assetmanagement.hsbc.co.uk/api/v1/detail/list  (descrizione)
           https://www.assetmanagement.hsbc.co.uk/api/v1/download/document/
             <isin>/gb/en/holdings                                    (posizioni)

J.P. Morgan https://am.jpmorgan.com/FundsMarketingHandler/product-data
             ?cusip=<ISIN>&country=gb&role=adv&language=en    (tutto: posizioni,
                                                               NAV, TER, obiettivo)

BCE        https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml
           https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml

GitHub     https://api.github.com/repos/FCLBAT/ImieiETF/releases/latest
                            (numero dell'ultima versione, dalla 1.14.0; il progetto
                             è REPOSITORY_GITHUB in app/config.py)
           pagina issues/new del progetto     (segnalazione nuova: solo aperta
                                               nel browser, mai scaricata)
```

---

## 7. Dove guardare quando un numero non torna

1. **Scheda Fonti dati** — che indirizzo è stato usato, con che data. La prima
   causa di differenza con un sito è che i due dati sono di giorni diversi.
2. **Scheda Qualità dati** — quanto è stato ricostruito e da chi, quali ETF
   hanno avvisi, quanta cassa c'è.
3. **Colonne di confronto** in Paesi e Settori — il numero dell'emittente
   accanto al tuo, già allineato.
4. `CONFRONTA_ETF.bat` — un solo ETF, le sue posizioni come le pubblica
   l'emittente, e l'elenco dei motivi per cui un numero può differire.
5. `VERIFICA_RIPARTIZIONI.bat` — il confronto automatico su tutti gli
   emittenti, voce per voce.

---

## 8. Quello che il programma non fa

- Non fa look-through di secondo livello: un ETF che contiene un altro ETF
  viene fermato al primo livello e lo dichiara.
- Non converte valute nelle esposizioni: sono nella valuta del portafoglio,
  come l'emittente le pubblica. L'unica conversione (dalla 1.5.0, facoltativa)
  è quella del NAV in euro con il cambio ufficiale BCE, per gli importi indicati
  in quote.
- Non dà consigli di investimento, non ordina, non valuta.
- Non esegue JavaScript: quello che un sito costruisce solo nel browser resta
  fuori portata, e viene detto invece che approssimato.
- Non si aggiorna da solo: dalla 1.14.0 avvisa quando c'è una versione nuova e, se lo si
  chiede, apre la pagina di download nel browser (§ 2.21).

I limiti in dettaglio, con le misure che li accompagnano, sono in
`docs/LIMITAZIONI.md`.
