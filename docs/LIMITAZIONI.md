# Limitazioni reali del programma

Questo documento esiste perché un software che analizza soldi deve dire cosa
**non** sa fare. Ogni voce qui sotto è stata osservata, non ipotizzata.

---

## 1. WisdomTree: import manuale, per due motivi indipendenti

**Primo — la fonte chiede di non essere interrogata.**
`https://www.wisdomtree.com/robots.txt` contiene, per `User-agent: *`,
`Disallow: /api`, e l'endpoint delle holdings è proprio
`/api/fund-holdings/{classID}`. Come per Xtrackers, non è una barriera tecnica:
è una richiesta esplicita del gestore del sito.

**Secondo — c'è anche una barriera tecnica.**
Dal 13/09/2026 il dominio risponde HTTP 403 con la verifica anti-bot Cloudflare
("Just a moment…") a qualsiasi client HTTP, con ogni User-Agent provato. È un
controllo che richiede l'esecuzione di JavaScript.

I due segnali dicono la stessa cosa, e il programma li rispetta entrambi: per
gli ETF WisdomTree si usa l'**import manuale** del file holdings. Il codice del
provider resta completo e testato — se un giorno WisdomTree offrisse una via
esplicitamente consentita, sarebbe pronto — ma non viene tentato alcun
aggiramento.

Dettaglio delle misurazioni: `docs/ROBOTS_REPORT.md`.

---

## 2. I dati Vanguard sono mensili

L'endpoint ufficiale Vanguard pubblica holdings con `effectiveDate` a fine mese:
al 13/09/2026 il dato più recente era del **31/07/2026**, cioè 44 giorni prima.

Il programma mostra la data reale e segnala l'anzianità. **Non** presenta quel
dato come aggiornato a oggi. Se in portafoglio ci sono ETF Vanguard insieme a
ETF con dati giornalieri, l'analisi mescola fotografie scattate in momenti
diversi: è inevitabile con le fonti pubbliche, ed è dichiarato nella schermata
degli ETF e nell'export.

---

## 3. Alcune fonti non pubblicano tutto

| Provider | ISIN del titolo | Paese | Settore |
|---|---|---|---|
| Amundi | sì | sì | sì |
| iShares (JSON) | sì | sì | sì |
| iShares (CSV, fonte secondaria) | **no** | sì | sì |
| Vanguard | **no** (c'è il SEDOL) | sì | sì |
| UBS | sì | **no** | **no** |
| SPDR | sì | sì | sì |
| Xtrackers | sì | sì | sì |
| WisdomTree | **no** (c'è il FIGI) | **no** | sì |

Dove un dato manca, **manca**: non viene stimato, dedotto da un ETF simile, né
copiato da un'altra fonte senza dirlo. La quota di portafoglio interessata
finisce nella riga *non classificato* ed è visibile nella copertura.

Conseguenza pratica: un portafoglio con molti ETF UBS avrà una copertura
geografica e settoriale bassa. Non è un errore del programma, è ciò che UBS
pubblica.

---

## 4. Gli ETF sintetici non hanno look-through economico

Per un ETF a replica sintetica il file pubblicato è il **paniere sostitutivo**
o il **collaterale**: non è l'esposizione economica all'indice. Esempio reale
misurato: `LU1681043599` (Amundi MSCI World Swap) pubblica **88** posizioni,
che non sono l'MSCI World.

Il programma legge il metodo di replica dichiarato dall'emittente, classifica
il paniere e **esclude l'ETF dalle aggregazioni**, dicendolo. Non finge di
sapere cosa c'è dentro lo swap.

---

## 5. La somma dei pesi non viene forzata a 100 %

Le holdings pubblicate spesso non sommano a 100: liquidità non elencata,
derivati, arrotondamenti, posizioni non pubblicate. Esempi misurati: UBS
`IE00BD4TXV59` somma **98,74 %**; Amundi swap **99,443 %**; iShares
`IE00BKM4GZ66` **99,9998 %** (verifica del catalogo del 22/11/2026).

Il programma registra peso dichiarato, peso classificato e differenza, e la
mostra come copertura. Non normalizza, perché normalizzare significherebbe
spalmare su titoli noti una quota che sta altrove.

---

## 6. Il catalogo di un emittente non è l'elenco dei suoi ETF

Gli indici pubblicati dai provider contengono anche fondi comuni, share class
non quotate e, nel caso SPDR, ISIN estratti da campi di testo libero. Un ISIN
presente nell'indice non garantisce che esista un file holdings.

Il programma si protegge verificando che il file scaricato **appartenga davvero
all'ETF richiesto** (ISIN dichiarato dentro il file, nome del fondo, chiave di
prodotto) e **rifiutando** i dati in caso di mismatch: è più grave analizzare
l'ETF sbagliato che non analizzarlo.

---

## 7. Cosa succede se un sito cambia

Gli endpoint usati sono quelli che i siti ufficiali usano per sé stessi. Non
sono contratti pubblici: possono cambiare senza preavviso. È già successo due
volte durante lo sviluppo:

- l'endpoint `.ajax` di iShares, documentatissimo in rete, **non esiste più**;
- WisdomTree ha attivato la verifica anti-bot fra il 12 e il 13 settembre 2026.

Quando succede, il programma **non si rompe**: quel provider fallisce, gli altri
ETF continuano a funzionare, viene mostrato l'ultimo dato in cache con la sua
data e il motivo del fallimento. I test live (`tools/live_check.py`) servono
proprio a rilevare questi cambiamenti. Dalla 1.14.0 li cerca anche, ogni settimana, la
sentinella del progetto su GitHub (§21-quater), e accanto all'avviso di guasto di una
fonte c'è il collegamento «Segnala un problema».

---

## 8. Il secondo livello di look-through

Se un ETF contiene altri ETF o fondi, la loro composizione interna non viene
espansa automaticamente in tutti i casi. Le posizioni in fondi sono classificate
come tali e contate nella copertura, non attribuite ad aziende.

---

## 9. Valute

Gli importi sono in euro come li inserisci. I pesi delle holdings sono
percentuali del fondo, quindi la conversione valutaria non entra nel calcolo
dell'esposizione relativa. Il valore in euro di una singola azienda è
`importo investito × peso`: è corretto come quota del tuo investimento, e non
pretende di essere il controvalore di mercato della posizione sottostante.

---

## 10. Xtrackers, UBS e WisdomTree: solo import manuale (dalla 1.11.0)

Dalla 1.11.0 il client HTTP legge il `robots.txt` di ogni sito **prima di ogni
richiesta** e non chiede gli indirizzi esclusi (`app/networking/robots.py`). Se
domani un emittente aggiunge un divieto, il programma lo rispetta senza
aggiornamenti: quell'ETF passa all'import manuale e l'avviso lo dice.

**Xtrackers / DWS.** `https://etf.dws.com/robots.txt` contiene, per
`User-agent: *`, `Disallow: /etfdata/*` (il percorso del file dei costituenti) e
`Disallow: /api/` (le schede JSON con replica, TER, NAV e P/E). Fino alla 1.10.0
il programma scaricava il file degli ETF in portafoglio, uno alla volta, ritenendo
sufficiente che il recupero partisse dall'utente; dalla 1.11.0 non lo fa più.
Che cosa resta e che cosa si perde:

- **riconoscimento automatico**: gli ETF Xtrackers si riconoscono dalle sitemap
  pubblicate da DWS per i motori di ricerca (`etf.deutsche-am.com`, consentite),
  lette al più una volta al giorno; dopo un errore non si riprova prima di un'ora;
- **posizioni**: con l'*Import manuale*. Il pulsante «Scarica dal sito
  dell'emittente» fa scaricare al browser il file delle posizioni (lo stesso del
  link «Download full securities list» della pagina dell'ETF): a scaricarlo è la
  persona, con il proprio browser, non il programma. Il programma tiene d'occhio
  la cartella Download e riconosce da solo il file appena scaricato (nome con
  l'ISIN giusto, formato DWS). Un file di un altro ETF viene rifiutato;
- **replica**: quella dichiarata nel file, altrimenti dal nome del fondo («Swap» =
  sintetica); un ETF su un indice globale senza replica dichiarata resta fuori dal
  look-through, come prima;
- **data**: quella di esportazione scritta nel file, con un avviso (DWS non
  dichiara la data della composizione nel file);
- **TER, NAV e P/E**: non si aggiornano più; restano gli ultimi valori salvati
  dalle versioni precedenti, con la loro data;
- **Dati ufficiali**: le ripartizioni dell'indice pubblicate da DWS non si
  aggiornano più; restano quelle salvate. I comandi automatici della scheda si
  nascondono, perché nessun emittente supportato le pubblica più in modo
  consentito.

**UBS.** Il sito risponde 403 a ogni richiesta che porta il nome del programma
(verificato il 06/12/2026 su API e pagine pubbliche). Fino alla 1.10.0 il
programma usava per UBS l'identificativo generico della libreria HTTP: dalla
1.11.0 si presenta sempre con il proprio nome e non interroga più UBS. Posizioni con l'import manuale del file
scaricato dalla pagina dell'ETF.

**WisdomTree.** Vedi il §1: robots.txt e verifica anti-bot. Dalla 1.11.0 il
programma non tenta più nemmeno la risoluzione dell'ISIN.

Per tutti e tre l'avviso dell'ETF spiega il motivo e che cosa fare. La situazione
di tutte le fonti è verificabile in qualsiasi momento con `tools/check_robots.py`,
che produce `docs/ROBOTS_REPORT.md`.

---

## 11. iShares: il locale segue il sito, e i siti coperti sono tre

Fino al 13/09/2026 le holdings iShares venivano sempre chieste con
`locale=en_GB` e `targetSite=ishares-uk`. Per un prodotto pubblicato solo sul
sito italiano quella combinazione risponde **HTTP 400**, e l'ETF risultava non
aggiornabile: `DE0002635299` (*iShares STOXX Europe Select Dividend 30 UCITS
ETF (DE)*) era l'unico fallimento iShares dei test live.

**Corretto.** Misure fatte sul campo su quel prodotto (portfolioId 251971):

| locale | targetSite | esito |
|---|---|---|
| `en_GB` | `ishares-uk` | 400 — "No product data available" |
| `it_IT` | `ishares-it` | **200 — 53 posizioni, somma 99,99997 %, dati al 10/09/2026** |
| `en_GB` | `ishares-it` | 400 — decide il **locale**, non il targetSite |
| ramo `it-retail01` / `de-retail01` | — | 503: quei rami non esistono |

Ora il programma costruisce l'indirizzo con il locale del sito su cui l'indice
ha trovato il prodotto, e prova gli altri locale come ripiego. Nell'esecuzione
del 13/09/2026 iShares è passato a **5 ETF su 5**.

### Quanti ETF restano fuori: misurato, non supposto

| Sito | Prodotti pubblicati | ISIN che non compaiono altrove |
|---|---:|---:|
| `ishares-uk` (Regno Unito) | 1413 | — |
| `ishares-it` (Italia) | 778 | unione UK+IT: **1422 ISIN distinti** |
| `ishares-nl` (Paesi Bassi) | 1204 | **43** (16 azionari, 26 obbligazionari, 1 altro) |
| `ishares-ch` (Svizzera) | 1010 | 180, **ma** il campione controllato sono *fondi indicizzati*, non ETF, e non pubblicano holdings |

I 43 olandesi sono ETF veri: `DE000A0F5UG3` risponde con 97 posizioni e somma
100 % chiedendo `locale=nl_NL` (con `it_IT` o `en_GB` risponde 400). Il sito
olandese è quindi stato **aggiunto all'indice**, e le etichette olandesi
(*Financiële waarden*, *Nutsbedrijven*, *Verenigde Staten*, *Aandelen*…) sono
mappate sulla stessa tassonomia delle inglesi e delle italiane: senza quella
mappatura quegli ETF sarebbero risultati senza settore e senza paese.

Il sito svizzero **non** viene interrogato: aggiungerebbe voci che non sono ETF
e che non hanno un file holdings. È una scelta scritta nel codice e protetta da
un test, non una dimenticanza.

Resta un limite: i nomi provati per i siti di Germania, Francia e Spagna
rispondono **HTTP 500**. Non ho trovato la combinazione giusta e non la scrivo a
caso: se esistono ETF pubblicati solo lì, per quelli resta l'import manuale.

E resta la regola generale: con un locale diverso dall'inglese i testi arrivano
tradotti e il CSV di riserva cambia perfino il separatore decimale. Le etichette
realmente osservate sono mappate; una mai vista finisce in *non classificato* —
non viene indovinata.

---

## 12. Consolidamento delle società: dove passa il confine

La scheda **Aziende** unisce le share class della stessa società (Alphabet A e
C in una riga); la vista **per singolo titolo** le tiene divise. Per decidere
se due righe sono la stessa società il programma confronta il nome privato dei
suffissi legali (`SA`, `PLC`, `AG`, `holding`, `group`, …) insieme al paese di
emissione dell'ISIN.

Togliere `holding` e `group` serve a far coincidere fonti che scrivono «ASML
Holding NV» con fonti che scrivono «ASML NV». Ma esistono coppie in cui quella
parola distingue due società quotate davvero diverse: **Heineken NV**
(NL0000009165) e **Heineken Holding NV** (NL0000008977) sono il caso trovato
su un ETF azionario europeo che le contiene entrambe. Dal 18/09/2026 le due righe vengono separate quando — e solo
quando — ogni variante del nome ha un proprio ISIN titolo e nessun ISIN
compare sotto entrambe le varianti. Senza questa prova le righe restano unite:
in caso di dubbio si preferisce una riga in più unita che due società
scambiate per una.

**Limite che resta.** Se una fonte non pubblica l'ISIN del titolo, quella
prova non è disponibile e due società con nomi che differiscono solo per
`holding`/`group` continuerebbero a essere unite. Nessuna delle fonti
attualmente supportate è in questa condizione per le azioni, ma la regola va
ricontrollata se se ne aggiunge una.

**Cosa il programma non fa, di proposito:** non unisce società diverse con
nomi simili solo perché le prime parole coincidono. `BANCO SANTANDER` e
`BANCO BILBAO VIZCAYA`, le quattro `DEUTSCHE` (Bank, Post, Börse, Telekom),
`AIR LIQUIDE` e `AIRBUS` restano righe distinte. Un test di regressione
(`TestOmonimieStoxx600`) lo fissa con i nomi reali dello Stoxx Europe 600.

## 13. Il confronto con il dato pubblicato dall'emittente

Le schede Paesi e Settori hanno tre colonne di confronto — **Emittente**,
**Programma (stessi ETF)**, **Differenza** — e sotto la tabella una riga che
dice su quale quota di capitale il confronto è fatto, a che data e con quale
scarto massimo. Le tre colonne sono paragonabili **fra loro**, non con le due
percentuali di sinistra, che sono sull'intero portafoglio.

Cosa pubblica ciascun emittente, misurato il 18/09/2026:

| Emittente | Cosa pubblica | Si riferisce a | Data | Paesi | Settori | Scarto misurato |
|---|---|---|---|---|---|---|
| SPDR / State Street | pagina di prodotto (JSON interno) | **fondo** | stessa delle posizioni | sì (23 voci) | sì (11 voci) | **0,000004** su 34 voci |
| iShares | pagina di prodotto (siti IT e NL) | **fondo** | stessa delle posizioni | no | sì (12 voci) | **0,0049** (pubblica 2 decimali) |
| Vanguard | pagina di prodotto | **fondo** | stessa delle posizioni | sì (16 voci) | no | **0,0046** (pubblica 2 decimali) |
| Amundi | report mensile PDF | **indice** | fine mese | sì | sì | non confrontabile per costruzione |
| UBS | nulla di leggibile | — | — | — | — | — |
| Xtrackers | API della pagina DWS (fino alla 1.10.0; dalla 1.11.0 esclusa dal robots.txt, restano i dati salvati) | fondo fisico oppure indice per swap/ibridi | dichiarata per ogni sezione | sì, se pubblicati | sì, se pubblicati | indice tenuto separato |
| VanEck | nulla di leggibile | — | — | — | — | — |

Le tre righe con uno scarto misurato sono tutte **entro la precisione con cui
l'emittente stampa**: iShares e Vanguard pubblicano due decimali, quindi
l'arrotondamento vale fino a 0,005; SPDR espone sei decimali e lì lo scarto
residuo (quattro milionesimi di punto) è il rumore dell'aritmetica in virgola
mobile su 1.241 righe. La tolleranza non è una costante scelta a mano: il
programma la calcola dai decimali che la fonte pubblica.

**Limiti che restano.**

- Amundi pubblica la ripartizione dell'**indice**, non del fondo: il programma
  la legge, la etichetta e **non** la mette a confronto. Un confronto fra il
  portafoglio effettivo del fondo e l'indice mostrerebbe uno scarto che non è un errore.
  Per gli ETF obbligazionari il report non ha i grafici per paese e settore
  (solo «Ripartizione del portafoglio»): nessuna tabella ufficiale. Se in un
  report una sola delle due tabelle non supera il controllo, si mostra l'altra
  con una nota (verificato il 26/10/2026: 3 report su 85).
- Vanguard rende nel proprio HTML solo i primi 15 paesi (somma 94,31 %): le
  voci presenti sono esatte, l'elenco no, e il programma lo dichiara.
- iShares non pubblica la ripartizione geografica; Vanguard non pubblica
  quella settoriale in forma leggibile senza eseguire JavaScript, cosa che il
  programma non fa.
- UBS e VanEck non pubblicano ripartizioni leggibili, e la
  ricerca è stata fatta fino in fondo: della GraphQL UBS sono stati sondati
  diciotto nomi di query (nessuno esiste, l'introspezione è disattivata); le
  loro pagine di prodotto arrivano come guscio vuoto che il browser riempie da solo.
- Xtrackers: la verifica del 19/09/2026 ha individuato l'API pubblica usata
  dalla pagina JavaScript. Per LU2903252349 la composizione detenuta è al
  17/09/2026, mentre i grafici dell'indice sono al 30/06/2026 e parziali.
  Non è disponibile da queste fonti un look-through completo della componente
  sintetica. Dalla 1.11.0
  quell'API non si interroga più (robots.txt di DWS, §10): restano le
  ripartizioni salvate.
- Quando il portafoglio contiene ETF di emittenti diversi, il confronto viene
  fatto **solo** sugli ETF che hanno un dato pubblicato, e la quota di
  capitale coperta è scritta. Con copertura bassa il confronto dice poco.

## 14. ETF obbligazionari: che cosa manca (dalla 1.4.0)

- **Rating**: tra gli emittenti supportati solo Xtrackers lo pubblica per ogni
  titolo. Per gli ETF iShares si usa la ripartizione per rating **del fondo**
  pubblicata nella pagina (distribuita sulle obbligazioni in proporzione, e
  detto); per gli altri il rating resta «non pubblicato» salvo completamento
  dallo stesso ISIN.
- **Duration e rendimento a scadenza** sono quelli dichiarati dall'emittente
  per l'ETF, non ricalcolati: il programma non ha prezzi e flussi di cassa dei
  singoli titoli. Dove l'emittente non li pubblica (UBS, Xtrackers su alcune
  pagine) la media vale sugli altri ETF e la copertura lo dice.
- **Amundi** scrive scadenza e cedola solo nel nome del titolo: si leggono solo
  nella forma completa «2.5% 25May30»; nomi con il solo anno (es. «BTP 2030»)
  restano senza scadenza. Su un ETF Amundi societario la scadenza si trova
  quindi soprattutto dallo stesso ISIN in altri emittenti.
- **iShares** restituisce al massimo 20.000 righe: per i fondi più grandi
  (Global Aggregate) mancano le posizioni più piccole, e un avviso lo dice con
  la somma dei pesi mancanti.
- **Vanguard** non pubblica l'ISIN dei titoli: le obbligazioni si uniscono per
  SEDOL e il completamento incrociato funziona meno.
- Le fasce di scadenza usano la **scadenza finale**: per le obbligazioni
  richiamabili o ammortizzabili la vita effettiva può essere più breve.

## 15. Fidelity: import manuale per scelta del sito (dalla 1.5.0)

Il file completo delle posizioni degli ETF Fidelity (`FullFundHoldings.xlsx`)
esiste, ma il `robots.txt` dei siti Fidelity lo esclude in modo esplicito per i
programmi automatici (`Disallow: /*.xlsx*`). Gli elenchi JSON pubblici del sito,
provati il 28/10/2026, non contengono gli ETF. Il programma rispetta il
`robots.txt`: per gli ETF Fidelity si usa l'Import manuale con il file scaricato
dal sito. La riga è in *Fonti verificate* come «non automatizzabile».

## 16. HSBC e J.P. Morgan: che cosa sapere (dalla 1.5.0)

- **HSBC**: alcuni file delle posizioni non hanno la colonna dei pesi. Il peso si
  calcola allora dal valore di mercato di ogni riga sul totale del file, e un
  avviso lo dice; la data è quella scritta nel file. Il sito chiede 2 secondi fra
  due richieste (`Crawl-delay: 2`), quindi un portafoglio con molti ETF HSBC si
  aggiorna più lentamente. Il P/E pubblicato non dice se è storico o atteso: è
  mostrato come «non indicato dall'emittente» e non si mescola con gli altri.
- **J.P. Morgan**: gli ETF obbligazionari non hanno un campo con la scadenza;
  la scadenza e la cedola si leggono dal nome del titolo («5.875% 02/16/31») e
  ciò che non segue quella forma resta senza scadenza. Un ISIN di un altro
  emittente fa rispondere al sito con un errore: il programma lo tratta come
  «non è un ETF J.P. Morgan» e passa oltre, e se lo ricorda per 30 giorni.
  Per alcuni ISIN di altri emittenti il sito non risponde affatto (misurato il
  29/10/2026 su un ETF WisdomTree): la domanda attende al massimo 15 secondi, non
  si ripete nella stessa sessione e, se il sito tace anche in una sessione
  successiva, quell'ISIN non si chiede più per un giorno.
- Per tutti e due il programma non legge tabelle di ripartizione pubblicate:
  nella scheda *Dati ufficiali* compaiono nell'elenco degli ETF senza tabella
  (l'analisi usa comunque le posizioni).

## 17. Importi dalle quote (dalla 1.5.0, facoltativo)

- **UBS, VanEck, WisdomTree** e gli ETF importati a mano non hanno un NAV
  leggibile dal programma: per questi l'importo dalle quote non si calcola e
  resta quello scritto in euro (avviso *Importo dalle quote*).
- **Amundi** pubblica il NAV senza la data a cui si riferisce: il programma lo
  usa e scrive nel calcolo che la data non è dichiarata.
- Il NAV è il valore ufficiale di fine giornata: può differire di poco dal
  prezzo di borsa e dal controvalore del broker. Il cambio è quello di
  riferimento BCE (circa le 16 di Francoforte), non quello applicato dal broker.
- Nessuna stima: NAV con più di 10 giorni o senza cambio BCE entro 5 giorni
  dalla sua data = importo non aggiornato, dichiarato.

## 18. Dimensione, stile e valutazione (dalla 1.5.0)

- Dimensione e stile vengono dal **nome dell'indice**, non dalla
  capitalizzazione delle singole aziende (che le fonti non pubblicano per
  riga in modo uniforme). Un indice «standard» MSCI contiene grandi e medie
  aziende per regolamento, ma non dice quanto pesano le une e le altre.
- P/E e P/B sono quelli pubblicati: tipi diversi (storico, atteso, dell'indice)
  non si confrontano e non si sommano. Per Amundi, UBS, J.P. Morgan e VanEck il
  programma non legge P/E e P/B; dove la pagina di un fondo non li riporta, quel
  fondo resta fuori dalla media e la copertura lo dice.

## 19. Import dal file del broker (dalla 1.5.0)

- Il riconoscimento delle colonne è provato con file costruiti secondo le
  intestazioni pubbliche di Degiro, Fineco e Directa e con formati generici
  (CSV con virgola o punto decimale, XLSX, XLS, tabella HTML salvata come .xls),
  **non** con esportazioni reali di conti: se un broker usa nomi diversi, le
  colonne si scelgono a mano nella finestra.
- Una riga senza ISIN valido non si importa (i file di alcuni broker hanno solo
  il ticker).
- «È un ETF?» si decide dal nome e dai cataloghi già scaricati: un ETF di un
  emittente non supportato con un nome senza «ETF» va spuntato a mano.

## 20. Pagine dei fondi e indirizzi delle fonti (dalla guida del 29/10/2026)

- *Apri la pagina dell'emittente* (dettaglio dell'ETF) apre una pagina web vera solo
  quando il programma ne conosce l'indirizzo: iShares, SPDR e HSBC (dal catalogo),
  Vanguard (dalla pagina letta per la descrizione). Per Amundi, Xtrackers, UBS,
  J.P. Morgan e VanEck le fonti sono servizi dati (API, GraphQL, JSON, file PCF):
  il pulsante è disattivato e il tooltip invita a cercare l'ISIN sul sito.
  L'indirizzo della pagina non viene costruito "a indovinare".
- Nella scheda *Fonti dati* l'indirizzo copiato è quello da cui il programma legge
  le posizioni: per Amundi, UBS e Vanguard è un servizio che risponde solo a
  richieste del programma (POST, intestazioni dedicate) e nel browser non mostra
  nulla di utile.

## 21. Dalla 1.6.0: catalogo, replica dichiarata, contributi

- **Catalogo SPDR cambiato dal sito (misurato il 22/11/2026).** Il fund finder
  con il profilo `intermediary` del sito inglese, l'unico usato fino alla 1.5.0,
  risponde «success» con un elenco **vuoto**: un ETF SPDR non ancora in cache non
  veniva più riconosciuto. Ora si usano il profilo `institutional` inglese e
  `intermediary` italiano, solo nelle sezioni ETF UCITS (`uk-etfs`, `etfs`): 179
  ETF; fondi comuni, monetari ed ETF statunitensi dello stesso catalogo sono
  esclusi. Se SSGA cambiasse di nuovo, il programma lo scrive nel registro
  invece di tacere.
- **Replica dichiarata.** Viene dal catalogo (Amundi) o dalla pagina del fondo
  (iShares, SPDR, Vanguard); per Xtrackers dal file importato a mano (§10); fino
  alla 1.10.0 anche dal catalogo di Xtrackers e di UBS. HSBC e J.P. Morgan non la
  pubblicano in forma leggibile: per i loro ETF è «non determinata» e il file è
  usato come portafoglio solo se fatto di titoli reali e coerente con l'indice.
  «Ibrida» solo se l'emittente lo scrive.
- **Catalogo ETF: iShares.** Il catalogo iShares non contiene il metodo di
  replica. Si leggono le pagine dei soli prodotti con «Swap» nel nome ufficiale
  (gli unici candidati a una replica non fisica); gli altri restano «non
  dichiarata nel catalogo» finché non sono in portafoglio (lì la pagina si legge
  comunque per il profilo).
- **Catalogo ETF: Xtrackers.** Elenco dalla sitemap del sito italiano DWS, che il
  `robots.txt` consente; il nome viene dall'indirizzo della pagina e la replica
  sintetica solo dal nome («Swap»). Fino alla 1.10.0 identità e strategia venivano
  dalla scheda JSON (`/api/pdp/...`): dalla 1.11.0 non si legge più, perché il
  `robots.txt` di DWS esclude `/api/` (§10). I file dei costituenti (`/etfdata/`,
  esclusi) non si scaricano per il catalogo: per gli ETF Xtrackers la verifica delle posizioni
  sull'intero catalogo **non è eseguita**, per scelta.
- **«Non più nel catalogo»** non distingue chiusura, fusione e ritiro dalla
  distribuzione: il programma non lo indovina.
- **Indice come approssimazione.** Per sintetici e ibridi la ripartizione
  dell'indice (report mensile Amundi, scheda DWS) è mostrata nel dettaglio con
  data e fonte, ma **non** entra nelle aggregazioni: il portafoglio ha una sola
  base (titoli detenuti degli ETF fisici), dichiarata. Non c'è una vista
  aggregata alternativa che sommi gli indici dei sintetici.
- **Leva e inverso** si leggono dal nome ufficiale; un nome con «short» senza
  numero dà un inverso con fattore non indicato. Sono tutti sintetici negli
  emittenti supportati, quindi esclusi dalle aggregazioni.
- **File SPDR in seconda forma (misurato il 22/11/2026).** Gli ETF SPDR su
  materie prime a swap (3 classi dello stesso fondo) e su CLO (3) pubblicano le
  colonne Name / Identifier / Weight invece di ISIN / Security Name / Percent of
  Fund. Ora sono lette. Negli ETF a swap «Identifier» è un codice CUSIP o
  interno, non un ISIN: le righe (buoni del Tesoro, carta commerciale, fondo
  monetario, liquidità a garanzia, lo swap) non si completano per ISIN; la
  somma dei pesi pubblicata è 106,65% (una riga «US DOLLAR» a -6,54%) e resta
  com'è, con l'avviso. Una riga di deposito a termine (0,6%) resta «non
  classificata».
- **HSBC: file per classe mancanti (misurato il 22/11/2026).** Il file
  «Holdings» è del fondo (identico per tutte le classi che lo hanno), ma per 49
  classi di 18 fondi il link risponde 404. Il programma usa il file di un'altra
  classe dello stesso fondo del catalogo ufficiale (fino a 3 tentativi), solo se
  il nome del fondo nel file coincide, e lo dichiara nelle note. L'eventuale
  copertura del cambio della classe non compare nel file. Due ETF HSBC con una
  sola classe (HSBC World UCITS ETF USD Acc, HSBC MSCI China Robotics) non hanno
  un file pubblicato: restano senza posizioni.
- **HSBC: ETF monetari.** Per Euro e Sterling Liquidity Fund il file è il
  prospetto **mensile** dell'intero fondo monetario (la classe ETF è una sua
  classe), con i pesi come frazione: convertiti in percentuale dopo aver
  controllato che sommino a 1. Depositi, conti e pronti contro termine sono
  liquidità; carta commerciale, certificati di deposito, buoni del Tesoro e
  obbligazioni sono titoli di debito a breve, con la scadenza legale.
- **Una riga oltre il 100%.** Resta un errore che scarta i dati (per esempio gli
  ETF iShares «Buffer», che hanno una riga «S&P 500 TOTAL RETURN INDEX» al
  105,66%: esposizione all'indice tramite derivato, non un titolo), tranne
  quando la riga è di liquidità compensata da altra liquidità (HSBC
  IE0008BU0XC3: liquidità 297,75% e riscatti da pagare -297,56%), che diventa un
  avviso con la liquidità netta.
- **Riga di un indice al posto dei titoli.** Nei file iShares degli ETF a swap
  l'esposizione all'indice compare come una riga senza ISIN («S&P 500 TOTAL
  RETURN INDEX 500», «MSCI USA INDEX») di tipo azione. Una riga così (senza
  ISIN, «INDEX» nel nome, almeno il 20%) è trattata come swap e l'ETF esce
  dalle aggregazioni anche se la replica non è dichiarata. Una riga di indice
  sotto il 20% resta com'è (nessun ETF fisico misurato ne ha di più grandi).
- **ETC, ETN ed ETP** (oro, argento, platino, carbonio, bitcoin...) sono nei cataloghi degli
  emittenti e quindi nell'inventario (e si possono inserire nel portafoglio,
  dove restano con il loro importo fra gli ETF non scomponibili, senza
  tentativi di download), ma sono marcati fuori perimetro: sono
  titoli di debito, non fondi UCITS, e non hanno un elenco di posizioni.
- **Peso di portafoglio** = importo della tabella Portafoglio / totale. Il
  programma non conosce il costo storico: se si scrive il prezzo pagato invece
  del valore attuale, i pesi sono quelli dell'allocazione inserita. Non c'è
  conversione valutaria degli importi (sono in euro); con le quote, il NAV è
  convertito con il cambio BCE (capitolo 7 della guida).

## 21-bis. ETF chiusi o fusi e notizie (dalla 1.10.0)

- **Il segnale dal catalogo vale per sei emittenti**: iShares, Amundi, Vanguard, SPDR, HSBC e
  Franklin Templeton, i soli di cui il programma legge il catalogo completo. Per UBS,
  Xtrackers, J.P. Morgan, Invesco, VanEck, WisdomTree e Fidelity resta solo il segnale delle
  notizie. Il catalogo letto è quello pubblicato sui siti dell'emittente che il programma
  consulta, non quello di ogni paese: un ETF ritirato dalla vendita può sparirne senza essere
  chiuso, e l'avviso indica anche questa possibilità.
- **Il segnale delle notizie riconosce parole, non il significato.** Una notizia che cita
  l'ETF e, nella stessa frase o nel titolo, parla di chiusura o fusione di un ALTRO fondo
  produce un avviso (gravità Medio) da verificare; una chiusura annunciata solo dall'emittente
  ai detentori, senza articoli di stampa nelle 15 fonti, non produce avvisi. Il programma non
  legge gli avvisi ufficiali ai detentori.
- **Le notizie restano nella lingua della fonte**: il programma non traduce titoli e sommari.
- **L'appendice del report PDF** mostra le notizie dell'archivio locale, cioè quelle lette
  dall'ultima lettura delle fonti all'indietro (180 giorni al massimo): se le fonti non si
  leggono da tempo, l'appendice lo dice con la data dell'ultima lettura.

## 21-ter. PDF, lingua, licenze, app del Microsoft Store (dalla 1.12.0)

- **PDF con caratteri cinesi, giapponesi o coreani.** Dalla 1.12.0 il programma
  compilato non contiene più le tabelle di pdfminer per quelle scritture (circa 7,5 MB):
  un PDF che le usa si legge lo stesso, ma perde quei caratteri. I documenti degli
  emittenti che il programma legge (report mensili Amundi) non le usano:
  verificato il 25/10/2026 su 21 PDF reali e il 07/12/2026 sui PDF dei test, con letture
  identiche con e senza le tabelle.
- **Lingua.** Il cambio di lingua da Impostazioni vale dal riavvio, che il programma
  propone; solo la scelta all'apertura vale subito. Chi aggiorna da una versione dalla
  1.9.0 alla 1.11.0 vede la scelta una volta anche se aveva già scelto la lingua in
  Impostazioni: dalle impostazioni salvate non si distingue una lingua scelta da una
  presa da Windows. Con `ETFPA_LINGUA` la finestra non compare mai.
- **Licenze.** I testi delle licenze restano nella lingua in cui i loro autori li hanno
  scritti (quasi sempre l'inglese). Avviato dai sorgenti, il programma mostra solo i
  documenti del progetto: le licenze delle singole librerie le aggiunge la compilazione.
- **App del Microsoft Store.** Dati e impostazioni sono separati da quelli della
  versione scaricata dalla pagina del progetto: per portare un portafoglio dall'una
  all'altra servono «Salva portafoglio» e «Carica portafoglio». Disinstallando l'app,
  Windows cancella la sua cartella dei dati senza chiedere, compreso il portafoglio
  salvato automaticamente: i file salvati altrove (per esempio in Documenti) restano.

## 21-quater. Versioni nuove, «Segnala un problema» e sentinella (dalla 1.14.0)

- **Il programma avvisa, ma non si aggiorna da solo.** Al massimo una volta al giorno,
  pochi secondi dopo l'apertura, chiede a GitHub il numero dell'ultima versione e, se ce
  n'è una più recente, lo dice e offre di aprire la pagina di download: scaricare e
  installare la versione nuova resta da fare a mano, come prima. Senza rete o se GitHub non
  risponde l'avviso non arriva (il controllo automatico ci riprova in un altro giorno), e
  *Aiuto > Controlla aggiornamenti…* dice che non è stato possibile controllare. Con la
  casella spenta in Impostazioni, o se in quel momento è già stata scelta la Modalità
  offline, il controllo automatico non parte; *Aiuto > Controlla aggiornamenti…* invece
  controlla lo stesso, perché lo chiedi tu. GitHub accetta un numero limitato di
  richieste anonime all'ora dallo stesso indirizzo IP: dietro una rete condivisa da molti
  (per esempio quella di un ufficio) il controllo può non riuscire. Nell'edizione del
  Microsoft Store il programma non controlla: gli aggiornamenti arrivano dallo Store.
- **«Segnala un problema» richiede un account GitHub** (gratuito), e la segnalazione è
  pubblica. Il collegamento compare solo accanto agli avvisi di guasto di una fonte
  automatica: per un dato che sembra sbagliato ma è stato scaricato senza errori, o per un
  emittente con il solo import manuale, si usa *Aiuto > Segnala un problema…* e si
  descrive il problema a mano. Il testo già scritto è nella lingua del programma.
- **La sentinella prova 2 ETF per emittente.** Scopre i guasti che riguardano tutto un
  emittente (il sito cambia indirizzo o formato, risponde con un errore, il `robots.txt`
  aggiunge un divieto), non quelli che riguardano solo fondi diversi dai due provati o un
  tipo di fondo che non prova: un guasto di quei fondi lo scopre chi li usa, e può
  segnalarlo con «Segnala un problema». Non prova la scelta dell'emittente a partire
  dall'ISIN: chiama direttamente l'emittente atteso. Gira una volta alla settimana, quindi
  un guasto può restare senza segnalazione automatica fino a sette giorni (di più se la
  corsa di quella settimana non è affidabile, qui sotto); un errore che passa entro la
  seconda prova, 15 minuti dopo la prima, non apre segnalazioni. Non prova gli emittenti
  con il solo import manuale (Xtrackers, UBS, WisdomTree, Fidelity).
- **La sentinella gira dai server di GitHub**, che possono ricevere dai siti risposte
  diverse da quelle che riceve un PC di casa (un sito può limitare le richieste che
  arrivano dai centri dati): un «guasto» segnalato dalla sentinella va ricontrollato dal
  programma su un PC prima di correggere il codice, e le sue segnalazioni lo ricordano. Se
  la prova non è affidabile (un errore della sentinella stessa, oppure tutti gli emittenti
  guasti insieme, quasi sempre per la rete della macchina di GitHub) la corsa finisce in
  rosso e non apre, non commenta e non chiude segnalazioni: quella settimana anche i
  guasti veri restano senza segnalazione automatica. GitHub può far partire la corsa del
  lunedì in ritardo, anche di qualche ora. GitHub spegne i flussi programmati di un
  repository pubblico dopo 60 giorni senza attività: da allora la sentinella non gira
  finché l'autore non la riattiva.

## 22. Cosa NON è stato verificato

- Invesco, Franklin Templeton e VanEck (dal solo ISIN) sono supportati dal
  28/11/2026.
  Per questi tre emittenti NON sono stati scritti il profilo dell'ETF (TER,
  indice, patrimonio), la ripartizione pubblicata e la voce nel Catalogo ETF:
  funzionano download, analisi ed export.
- Il comportamento su risoluzioni schermo diverse da quelle provate e con
  scaling Windows diverso dal 100 % non è stato misurato direttamente.
- App del Microsoft Store: le prove automatiche del comportamento dentro il pacchetto
  (cartella dei dati, impostazioni, finestre «Salva») usano funzioni di Windows
  simulate; la prova del programma avviato come app in pacchetto si fa a mano, sul PC,
  prima dell'invio allo Store.
- Avviso di versione nuova, «Segnala un problema» e sentinella (dalla 1.14.0): le prove
  automatiche non usano la rete e simulano le risposte di GitHub e dei siti degli
  emittenti. La sentinella vera gira solo su GitHub, dopo la pubblicazione.
