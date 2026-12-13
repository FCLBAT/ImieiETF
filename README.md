# ImieiETF

**English** · [Italiano](#italiano) · [Per chi sviluppa (developers)](#per-chi-sviluppa)

ImieiETF is a free, open-source program for Windows 10 and 11 (64-bit) that
looks *inside* your UCITS ETFs. You enter the ISIN and the amount of each ETF; the program
downloads the holdings published by each fund issuer and shows how much you really hold in
every company, country and sector, across all your ETFs together.

It is made for private investors who hold several ETFs and want to know what they own as a
whole: which companies appear in more than one fund, how concentrated the portfolio is,
what it costs each year. No account, no subscription, no advertising, no telemetry.

Until version 1.12.0 the program was called ETF Portfolio Analyzer; ETFPortfolioAnalyzer is still its technical name (data folder, settings, User-Agent).

![The main window, with the demonstration portfolio](resources/guida/img_en/finestra.png)

## Download and install

1. Open the **[latest release](../../releases/latest)** (or click **Releases** in the
   right-hand column of this page).
2. Under *Assets* download one of these two files:
   - `ImieiETF_Setup_<version>.exe` — recommended: it installs the program
     for your Windows user, without administrator rights;
   - `ImieiETF.exe` — portable version: a single file, nothing to install
     (it takes a few seconds longer to start).
3. Double-click the file. If Windows SmartScreen shows a blue notice ("Windows protected
   your PC"), click **More info** and then **Run anyway**: Windows shows it for programs
   it does not know yet. If the files of a release are not digitally signed, its page
   says so.

<!-- MICROSOFT STORE: when the Store listing is published, the line with its address goes
here, in place of this comment (and in the Italian section, at the same point). -->

To update, install the new version over the old one (portable version: replace the file).
Your portfolio, downloaded data and settings are kept. The program does not update itself,
but from version 1.14.0 it tells you when a new version is out: at most once a day it asks
GitHub for the number of the latest version and, if there is a newer one, shows a notice
with a button that opens the download page. *Help > Check for updates…* checks straight
away; the daily check can be switched off in *Settings*. You can also use
**Watch > Custom > Releases** at the top of this page (a GitHub account is needed).

**Languages.** The program and its built-in guide (key F1) are in English, Italian, French,
German and Spanish. From version 1.12.0 you choose the language when you install the
program or, with the portable version, the first time it starts (after an update from an
older version the program asks once); you can change it later in *Settings*.

## What it does

- Recognises each ETF from its ISIN and downloads the full list of holdings from the
  issuer's own website: iShares, Amundi, Vanguard, SPDR, HSBC, J.P. Morgan, Invesco,
  Franklin Templeton and VanEck. For Xtrackers, UBS, WisdomTree and Fidelity, whose sites
  do not allow automated downloads, you download the file with your browser and load it
  with **Manual import**.
- Adds up the holdings of all your ETFs: companies, countries, geographical areas,
  sectors, overlaps between funds, concentration; bond ETFs are analysed separately
  (issuers, maturities, ratings).
- Shows the date of every piece of data and where it comes from, and warns you when
  something is old, missing or cannot be analysed.
- Shows yearly costs (TER), lets you set target allocations, compare ETFs and simulate
  changes before you make them.
- Exports everything to Excel, CSV and a PDF report; imports your positions from a broker
  file.
- Tells you when a new version is out, and helps you report a problem: *Help > Report a
  problem…* opens a new public issue on GitHub with the project's form; the *Report a
  problem* link next to a warning about an issuer's source that does not work opens one
  already filled in with the version, the issuer, the ISIN and the text of the warning
  (never amounts). You check it and send it yourself, with a free GitHub account.

## What it does not do

- It does not give investment advice, does not place orders and does not connect to any
  bank or broker account. It describes what you hold: decisions are yours.
- It does not invent or estimate missing data. What an issuer does not publish stays
  "unclassified", with its share of the portfolio shown.
- Synthetic (swap-based) ETFs are listed but left out of the totals, because the published
  file is not what the fund is economically exposed to; the program says so.
- An ETF that holds another ETF is not opened a second time.
- The data are as recent as the issuer publishes them (for example, Vanguard publishes
  once a month).
- It is designed for portfolios of up to about 20 ETFs.

All the limits, in detail: [docs/LIMITAZIONI.md](docs/LIMITAZIONI.md) (in Italian).

## Privacy

Your amounts and your portfolio stay on your PC. To ask for public data the program
contacts the websites of the fund issuers (listed in the program under *Verified sources*),
the European Central Bank (exchange rates) and the news feeds listed in the window opened
by *ETF news* (*Sources...* button): it sends them only the ISIN code of the fund and its
technical name (`ETFPortfolioAnalyzer/<version>`), never amounts or the composition of your
portfolio (to find the issuer of an ETF, J.P. Morgan and Invesco may also receive the ISIN
of an ETF that is not theirs: see the privacy policy). As with any internet connection,
those sites see your IP address. The program reads each site's `robots.txt` before every
request and does not open what the site excludes. At most once a day it also asks GitHub
(`api.github.com`) for the number of the latest version: GitHub receives a normal request
(your IP address and the program's User-Agent) and nothing about your ETFs or your
portfolio; you can switch this off in *Settings*. *Report a problem* opens your browser on
GitHub and sends nothing by itself (the text already written reaches GitHub in the page
address, but becomes public only if you send it): you decide whether to send the report,
which is public. Full text: [privacy policy](PRIVACY.md).

## Licence

Copyright (c) 2026 the ImieiETF authors.

ImieiETF is free and open-source software under the MIT License, without any warranty.
You may use, copy, change, publish and distribute it, also in a modified form, as long as
every copy keeps the copyright notice and the licence text of the [LICENSE](LICENSE) file.
The program is provided "as is", with NO WARRANTY of any kind.

The downloadable programs also contain free components by other authors (Qt and PySide6
under the GNU LGPL version 3, Python and other libraries), each under its own licence:
notices, licence texts and where to find their source code are in
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt), in the [licenze](licenze) folder and in
the program itself (*Help > About the program > Licences*).

## Code signing policy

How the files on the Releases page are built and signed, and who approves each signature:
[Code signing policy](CODE_SIGNING_POLICY.md).

## How the program is developed

This program is developed with the help of an artificial intelligence (AI) assistant. Every version is tested by the author and by the automated tests before it is published.

## Not financial advice, and trademarks

The program is provided as is. It is not financial advice. The data come from the issuers'
websites and are subject to their terms of use: always check source and date before making
investment decisions.

ImieiETF is an independent project: it is not affiliated with, sponsored or
endorsed by any fund issuer, index provider or other company mentioned. The names of funds,
issuers and indices (iShares, Vanguard, Amundi, SPDR, Xtrackers, MSCI, FTSE, S&P and the
others) are trademarks of their owners and are used only to identify the products
analysed. GICS is a service mark of MSCI and S&P: the program groups the sectors declared
by the issuers into the 11 sectors of that classification and does not redistribute GICS
data. Qt is a trademark of The Qt Company Ltd; Windows and Microsoft Store are trademarks
of Microsoft.

## Problems, suggestions, contributions

Open an [issue](../../issues) on this page, or use *Help > Report a problem…* in the
program: please do **not** attach portfolios, exports or reports, because issues are
public.

For those who follow the project: every week an automatic check, the *sentinel* (GitHub
Actions), tries 2 ETFs of each of the nine issuers with automatic downloads, with the
program's own code and rules. If an issuer fails twice in a row, it opens an issue with
the label `sentinella`, and closes it when the issuer works again; if all the issuers fail
together, it opens nothing, because the problem is almost always the network of GitHub's
machine.

Pull requests are turned off: this repository is a copy of the project folder, so changes are never merged on GitHub. To propose a change, open an issue (you may attach a patch). Useful changes are brought into the project and published with the next version.

How to contribute: [CONTRIBUTING.md](CONTRIBUTING.md).
Security problems: [SECURITY.md](SECURITY.md) (a private report, never a public issue or
*Report a problem*). What changed in each version: [CHANGELOG.md](CHANGELOG.md).

---

## Italiano

ImieiETF è un programma gratuito e a codice aperto per Windows 10 e 11
(64 bit) che guarda *dentro* i tuoi ETF UCITS. Scrivi l'ISIN e l'importo di ogni ETF: il
programma scarica le posizioni pubblicate da ciascun emittente e mostra quanto possiedi
davvero di ogni azienda, paese e settore, sommando tutti i tuoi ETF.

È pensato per chi investe per conto proprio in più ETF e vuole sapere che cosa possiede
nell'insieme: quali aziende compaiono in più fondi, quanto è concentrato il portafoglio,
quanto costa ogni anno. Nessun account, nessun abbonamento, nessuna pubblicità, nessuna
telemetria.

Fino alla versione 1.12.0 il programma si chiamava ETF Portfolio Analyzer; ETFPortfolioAnalyzer resta il suo nome tecnico (cartella dei dati, impostazioni, User-Agent).

### Scaricare e installare

1. Apri l'**[ultima versione](../../releases/latest)** (oppure fai clic su **Releases**
   nella colonna a destra di questa pagina).
2. Sotto *Assets* scarica uno di questi due file:
   - `ImieiETF_Setup_<versione>.exe` — consigliato: installa il programma per
     il tuo utente di Windows, senza diritti di amministratore;
   - `ImieiETF.exe` — versione portatile: un solo file, niente da installare
     (ci mette qualche secondo in più ad aprirsi).
3. Fai doppio clic sul file. Se Windows SmartScreen mostra un avviso blu («PC protetto da
   Windows»), fai clic su **Ulteriori informazioni** e poi su **Esegui comunque**: Windows
   lo mostra per i programmi che non conosce ancora. Se i file di una versione non hanno
   la firma digitale, la sua pagina lo dice.

<!-- MICROSOFT STORE: quando la scheda dello Store sarà pubblicata, qui va la riga con il
suo indirizzo, al posto di questo commento (e nella parte inglese, nello stesso punto). -->

Per aggiornare, installa la versione nuova sopra la vecchia (versione portatile:
sostituisci il file). Portafoglio, dati scaricati e impostazioni restano. Il programma non
si aggiorna da solo, ma dalla versione 1.14.0 avvisa quando ne esce una nuova: al massimo
una volta al giorno chiede a GitHub il numero dell'ultima versione e, se ce n'è una più
recente, mostra un avviso con un pulsante che apre la pagina di download. *Aiuto >
Controlla aggiornamenti…* controlla subito; il controllo giornaliero si spegne in
*Impostazioni*. Puoi anche usare **Watch > Custom > Releases** in alto in questa pagina
(serve un account GitHub).

**Lingue.** Il programma e la sua guida (tasto F1) sono in italiano, inglese, francese,
tedesco e spagnolo. Dalla versione 1.12.0 la lingua si sceglie durante l'installazione
oppure, con la versione portatile, la prima volta che il programma si apre (dopo
l'aggiornamento da una versione precedente il programma la chiede una volta); si può
cambiare dopo in *Impostazioni*.

### Che cosa fa

- Riconosce ogni ETF dall'ISIN e scarica l'elenco completo delle posizioni dal sito del suo
  emittente: iShares, Amundi, Vanguard, SPDR, HSBC, J.P. Morgan, Invesco, Franklin
  Templeton e VanEck. Per Xtrackers, UBS, WisdomTree e Fidelity, i cui siti non consentono
  lo scaricamento automatico, scarichi tu il file con il browser e lo carichi con
  **Import manuale**.
- Somma le posizioni di tutti i tuoi ETF: aziende, paesi, aree geografiche, settori,
  sovrapposizioni fra i fondi, concentrazione; gli ETF obbligazionari sono analizzati a
  parte (emittenti, scadenze, rating).
- Mostra la data di ogni dato e da dove viene, e avvisa quando qualcosa è vecchio, manca o
  non si può analizzare.
- Mostra i costi annui (TER), permette di fissare un'allocazione obiettivo, confrontare
  ETF e simulare una modifica prima di farla.
- Esporta tutto in Excel, CSV e in un report PDF; importa le posizioni dal file del broker.
- Avvisa quando esce una versione nuova e aiuta a segnalare un problema: *Aiuto > Segnala
  un problema…* apre su GitHub una segnalazione pubblica nuova con il modulo del progetto;
  il collegamento «Segnala un problema» accanto a un avviso che dice che la fonte di un
  emittente non funziona ne apre una già compilata con la versione, l'emittente, l'ISIN e
  il testo dell'avviso (mai gli importi). La controlli e la invii tu, con un account
  GitHub gratuito.

### Che cosa non fa

- Non dà consigli di investimento, non invia ordini e non si collega a conti bancari o di
  broker. Descrive ciò che possiedi: le decisioni sono tue.
- Non inventa e non stima i dati mancanti. Ciò che un emittente non pubblica resta «non
  classificato», con la quota di portafoglio che rappresenta.
- Gli ETF sintetici (a swap) sono elencati ma restano fuori dai totali, perché il file
  pubblicato non è ciò a cui il fondo è esposto economicamente; il programma lo dice.
- Un ETF che contiene un altro ETF non viene aperto una seconda volta.
- I dati sono aggiornati quanto li pubblica l'emittente (Vanguard, per esempio, pubblica
  una volta al mese).
- È pensato per portafogli fino a circa 20 ETF.

Tutti i limiti, in dettaglio: [docs/LIMITAZIONI.md](docs/LIMITAZIONI.md).

### Privacy

Importi e portafoglio restano sul tuo PC. Per chiedere i dati pubblici il programma
contatta i siti degli emittenti (elencati nel programma in «Fonti verificate»), la Banca
Centrale Europea (cambi) e i feed di notizie elencati nella finestra che si apre con
«Notizie ETF» (pulsante «Fonti...»): invia loro solo il codice ISIN del fondo e il proprio
nome tecnico (`ETFPortfolioAnalyzer/<versione>`), mai gli importi né la composizione del
portafoglio (per trovare l'emittente di un ETF, J.P. Morgan e Invesco possono ricevere
anche l'ISIN di un ETF che non è loro: vedi l'informativa sulla privacy). Come per ogni
collegamento a internet, quei siti vedono il tuo indirizzo IP. Il programma legge il
`robots.txt` di ogni sito prima di ogni richiesta e non apre ciò che il sito esclude. Al
massimo una volta al giorno chiede anche a GitHub (`api.github.com`) il numero dell'ultima
versione: GitHub riceve una normale richiesta (il tuo indirizzo IP e lo User-Agent del
programma) e niente dei tuoi ETF o del tuo portafoglio; si spegne in *Impostazioni*.
«Segnala un problema» apre il browser su GitHub e da solo non invia nulla (il testo già
scritto arriva a GitHub nell'indirizzo della pagina, ma diventa pubblico solo se la
invii): sei tu a decidere se inviare la segnalazione, che è pubblica. Testo completo:
[informativa sulla privacy](PRIVACY.md).

### Licenza

Copyright (c) 2026 gli autori di ImieiETF.

ImieiETF è software libero a codice aperto con licenza MIT, senza alcuna garanzia.
Puoi usarlo, copiarlo, modificarlo, pubblicarlo e distribuirlo, anche in forma modificata,
a condizione che ogni copia conservi l'avviso di copyright e il testo della licenza del
file [LICENSE](LICENSE), che è in inglese.
Il programma è fornito «così com'è», SENZA ALCUNA GARANZIA.

I programmi da scaricare contengono anche componenti liberi di altri autori (Qt e PySide6
con licenza GNU LGPL versione 3, Python e altre librerie), ciascuno con la propria
licenza: avvisi, testi delle licenze e indirizzi del loro codice sorgente sono in
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt), nella cartella [licenze](licenze) e nel
programma (*Aiuto > Informazioni sul programma > Licenze*).

### Firma del codice

Come sono creati e firmati i file della pagina Releases, e chi approva ogni firma:
[Code signing policy](CODE_SIGNING_POLICY.md).

### Come è sviluppato il programma

Questo programma è sviluppato con l'aiuto di un assistente di intelligenza artificiale (IA). Ogni versione è provata dall'autore e dai test automatici prima di essere pubblicata.

### Non è consulenza finanziaria; marchi

Il programma è fornito così com'è. Non costituisce consulenza finanziaria. I dati
provengono dai siti degli emittenti e sono soggetti alle loro condizioni d'uso: verifica
sempre fonte e data prima di prendere decisioni di investimento.

ImieiETF è un progetto indipendente: non è affiliato, sponsorizzato né
approvato dagli emittenti dei fondi, dai fornitori di indici o dalle altre società citate.
I nomi dei fondi, degli emittenti e degli indici (iShares, Vanguard, Amundi, SPDR,
Xtrackers, MSCI, FTSE, S&P e gli altri) sono marchi dei rispettivi titolari e compaiono
solo per indicare i prodotti analizzati. GICS è un marchio di servizio di MSCI e S&P: il
programma raggruppa i settori dichiarati dagli emittenti negli 11 settori di quella
classificazione e non ridistribuisce dati GICS. Qt è un marchio di The Qt Company Ltd;
Windows e Microsoft Store sono marchi di Microsoft.

### Problemi, proposte, contributi

Apri una segnalazione ([Issues](../../issues)) in questa pagina, oppure usa *Aiuto >
Segnala un problema…* nel programma: **non** allegare portafogli, esportazioni o report,
perché le segnalazioni sono pubbliche.

Per chi segue il progetto: ogni settimana un controllo automatico, la *sentinella*
(GitHub Actions), prova 2 ETF per ognuno dei nove emittenti con download automatico, con
il codice e le regole del programma. Se un emittente non funziona due volte di fila, apre
una segnalazione con l'etichetta `sentinella`, e la chiude quando l'emittente torna a
funzionare; se non funziona nessun emittente, non apre nulla, perché quasi sempre è un
problema di rete della macchina di GitHub.

Le pull request sono disattivate: questo repository è una copia della cartella del progetto, quindi le modifiche non vengono mai unite su GitHub. Per proporre una modifica apri una segnalazione (issue), allegando se vuoi una patch. Le modifiche utili vengono riportate nel progetto e pubblicate con la versione successiva.

Come contribuire: [CONTRIBUTING.md](CONTRIBUTING.md). Problemi di sicurezza: [SECURITY.md](SECURITY.md)
(una segnalazione privata, mai una segnalazione pubblica né «Segnala un problema»). Che
cosa è cambiato in ogni versione: [CHANGELOG.md](CHANGELOG.md).

---

## Per chi sviluppa

*Developer notes are in Italian. In short: Python 3.10 or later,
`pip install -r requirements.txt`, `python main.py`; tests with
`python -m pytest tests/unit`.*

Documenti: [come funziona il programma](docs/COME_FUNZIONA.md) (da dove viene ogni numero
e che cosa è stato verificato), [limiti](docs/LIMITAZIONI.md),
[verifica dei robots.txt delle fonti](docs/ROBOTS_REPORT.md),
[risultati dei test automatici](docs/RISULTATI_TEST.md).

### Requisiti e avvio dal codice

Python 3.10 o superiore (le versioni pubblicate sono compilate con la 3.12 e con le
versioni delle librerie fissate in `requirements-versioni.txt`).

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt -c requirements-versioni.txt
python main.py
```

Le volte successive basta riattivare l'ambiente (`.venv\Scripts\activate`) e lanciare
`python main.py` dalla cartella del progetto: non c'è un comando da avviare con un doppio
clic, perché chi vuole solo usare il programma scarica quello pronto dalla pagina
Releases. Su Linux e macOS il codice si avvia allo stesso modo
(`source .venv/bin/activate`), ma i programmi pubblicati sono solo per Windows, ed è su
Windows che il programma viene provato.

Il programma tiene i suoi dati fuori dalla cartella del codice, in
`%LOCALAPPDATA%\ETFPortfolioAnalyzer` (`database`, `cache\raw`, `logs`, `exports`,
`portfolios`): ETFPortfolioAnalyzer è il nome tecnico del programma (`APP_NAME` in
`app/config.py`) e non cambia, mentre il nome che le finestre mostrano, ImieiETF, è
`NOME_PROGRAMMA` nello stesso file. Sempre lì, `REPOSITORY_GITHUB` è il progetto su GitHub
a cui il programma chiede l'ultima versione e su cui apre le segnalazioni: chi fa una
copia derivata del progetto cambia quella riga. La variabile d'ambiente `ETFPA_DATA_DIR`
sceglie un'altra cartella, e con quella anche le impostazioni vanno in un file lì dentro invece
che nel registro di Windows:
usala quando provi il programma a mano, per non toccare i tuoi dati. Il programma
compilato per il Microsoft Store riconosce da solo di essere dentro il pacchetto e usa una
cartella propria, descritta nell'[informativa sulla privacy](PRIVACY.md).

### Riga di comando

```bash
python main.py --cli --help

# fonti verificate
python main.py --cli --providers

# analisi completa con esportazione
python main.py --cli --add IE000BI8OT95=25000 --add IE00B6YX5C33=15000 \
               --analyse --export-dir ./export

# report PDF; CSV in formato internazionale (virgola e punto decimale)
python main.py --cli --load pf.json --analyse --pdf report.pdf
python main.py --cli --load pf.json --analyse --export-dir ./export --csv-formato int

# import manuale di un file delle posizioni
python main.py --cli --add IE00B3YCGJ38=12000 \
               --manual IE00B3YCGJ38=./posizioni.csv --analyse

# salva, ricarica, lavora senza rete
python main.py --cli --add IE000BI8OT95=25000 --save pf.json
python main.py --cli --load pf.json --offline --analyse

# dove sono i dati
python main.py --cli --data-dir
```

### Test

```bash
# test automatici, senza rete
python -m pytest tests/unit
```

I test non usano la rete e non leggono e non scrivono i dati veri di chi li lancia: prima
di ogni test `tests/__init__.py` e `tests/conftest.py` impostano `ETFPA_DATA_DIR` su una
cartella temporanea, quindi portafoglio, impostazioni e registro di Windows restano come
sono.

I test leggono file veri degli emittenti, che stanno in `tests/fixtures` sul computer di
chi sviluppa e **non** in questo repository: sono documenti degli emittenti, non del
programma. Dove mancano, `pytest` salta i test che ne hanno bisogno, con il motivo
scritto, invece di farli fallire: la regola sta in `tests/conftest.py` e vale per
qualunque file che `.gitignore` esclude. Quanti test passano e quanti sono saltati nei due
casi è scritto in [docs/RISULTATI_TEST.md](docs/RISULTATI_TEST.md).

I test di `tests/integration` interrogano le fonti vere e partono solo con la variabile
`ETFPA_LIVE=1`: usano la rete e i siti degli emittenti, quindi vanno eseguiti di rado.

### Compilare i programmi per Windows

Su un PC Windows, dalla cartella del progetto:

```bat
build.bat
```

Lo script crea l'ambiente, installa le dipendenze, esegue i test, compila con PyInstaller
e prova l'eseguibile; poi (`tools\crea_installatore.bat`) compila la versione a cartella e,
se è installato [Inno Setup 6](https://jrsoftware.org/isinfo.php) (gratuito), crea
l'installatore:

```
dist\ImieiETF.exe                  versione portatile (un solo file)
dist\ImieiETF_Setup_<ver>.exe      installatore (solo con Inno Setup 6)
```

Se il percorso della cartella è troppo lungo per l'ambiente Python (limite di 260
caratteri di Windows) usa `COMPILA_SU_QUESTO_PC.bat`, che tiene l'ambiente in
`%LOCALAPPDATA%\etfpa-venv`. `ImieiETF.exe --selftest-gui` costruisce la
finestra vera senza mostrarla e prova guida, notizie, esportazione Excel e PDF.

PyInstaller non compila da un sistema all'altro: i programmi per Windows si compilano su
Windows. Le versioni pubblicate sono compilate da GitHub Actions
(`.github/workflows/rilascio.yml`): test, programmi, installatore, firma (quando è
configurata), bozza della release e pacchetto per il Microsoft Store.

### Che cosa c'è in questo repository, e che cosa no

`.gitignore` è l'unica fonte delle regole su ciò che non si pubblica: i file di lavoro, le
copie dei documenti degli emittenti usate dai test (`tests/fixtures`), i documenti di
lavoro in `docs` (restano pubblici solo i quattro collegati qui sopra) e le istruzioni
personali di chi pubblica il programma. `PREPARA_REPOSITORY.bat`
(`tools/prepara_repository.py`) copia in una cartella separata soltanto i file non
esclusi, dopo aver controllato che non contengano nomi utente, nomi di computer, percorsi
personali o indirizzi di posta: è quella la cartella che viene pubblicata. Nella copia, e
solo lì, scrive il nome utente di GitHub di chi pubblica al posto del segnaposto che
`CODE_SIGNING_POLICY.md` ha nella cartella di lavoro. `.gitattributes` vieta ogni
conversione dei fine riga, così i file arrivano identici a quelli provati.

```
main.py                  avvio (finestra, oppure --cli)
app/
  config.py              percorsi, soglie, impostazioni
  service.py             il lavoro del programma, comune a finestra e riga di comando
  cli.py                 riga di comando
  models/                modelli dei dati
  networking/            client HTTP (pause, nuovi tentativi) e controllo dei robots.txt
  database/              archivio locale SQLite e file scaricati
  providers/             un modulo per emittente, registro e scelta dell'emittente dall'ISIN
  analytics/             somma delle posizioni, paesi e settori, obbligazioni, costi, obiettivi...
  data_quality/          controlli sui dati scaricati
  emittente/             profilo dell'ETF, ripartizioni pubblicate, report mensili
  catalogo/              catalogo degli ETF degli emittenti
  importazione/          file del broker
  notizie/               fonti, lettura dei feed, archivio
  exporters/             CSV, Excel, report PDF
  gui/                   finestre
  i18n/                  lingua dell'interfaccia: tr(), N_(), trn(), tr_testo()
  utils/                 numeri, date, lettura dei file Excel
resources/               icona, guide nelle cinque lingue, traduzioni (i18n/*.json), mappa
traduzioni/testi.json    elenco dei testi da tradurre (lo scrive tools/estrai_testi.py)
tests/unit/              test automatici senza rete
tests/integration/       test sulle fonti vere (ETFPA_LIVE=1)
tools/                   strumenti di sviluppo e di verifica
installer/               installatore (Inno Setup, cinque lingue)
distribuzione/           firma SignPath, pacchetto MSIX per il Microsoft Store, note di rilascio
.github/                 flussi di rilascio e della sentinella, modelli per le segnalazioni
LICENSE, THIRD_PARTY_NOTICES.txt, licenze/   licenza del programma e dei componenti di altri
```

### Gli emittenti

| Emittente | Posizioni | Nota |
|---|---|---|
| iShares, Amundi, SPDR, HSBC, J.P. Morgan, Invesco, Franklin Templeton, VanEck | automatiche | dal sito dell'emittente |
| Vanguard | automatiche | l'emittente pubblica una volta al mese |
| Xtrackers / DWS | **import manuale** | ETF riconosciuto dalle sitemap; il robots.txt di DWS esclude file e API, quindi il file si scarica con il browser e il programma lo riconosce da solo |
| UBS | **import manuale** | il sito rifiuta i programmi che si presentano con il proprio nome |
| WisdomTree | **import manuale** | verifica anti-bot, e il robots.txt esclude il percorso delle posizioni |
| Fidelity | **import manuale** | il robots.txt esclude i file delle posizioni |

Ogni emittente è un modulo isolato di `app/providers` con la stessa interfaccia:

```python
class ETFProvider:
    resolve_etf(isin, hint)          # l'ISIN appartiene a questo emittente?
    discover_holdings_source(meta)   # elenco delle fonti: la principale, poi le altre
    fetch_and_parse(meta, cand)      # scarica e interpreta una fonte
    get_holdings(meta)               # prova le fonti in ordine
```

`get_holdings` non solleva mai eccezioni: restituisce sempre un risultato, se serve con
stato `failed` e il messaggio di errore. Un emittente che non risponde non ferma il
programma né l'aggiornamento degli altri ETF, e il programma lo dice. Gli indirizzi con
identificativi interni non sono scritti a mano: si ricavano dai cataloghi degli emittenti
e si tengono in memoria per 24 ore.

Ordine delle fonti: file ufficiale delle posizioni (CSV, XLS, XLSX); JSON ufficiale;
indirizzo pubblico usato dal sito ufficiale; tabella nella pagina ufficiale; import
manuale.

**Regole verso i siti**, valide anche per gli strumenti di sviluppo: ogni richiesta passa
da `app/networking/http.py`, che legge il `robots.txt` del sito prima di ogni richiesta
(`app/networking/robots.py`, RFC 9309) e non chiede ciò che è escluso; un solo User-Agent,
il nome tecnico del programma (`ETFPortfolioAnalyzer/<versione>`); nessun aggiramento di
accessi, CAPTCHA o sistemi anti-bot; nessun browser automatico. Dove un sito esclude i
programmi, l'emittente passa all'import manuale.

**ETF sintetici.** Per un ETF a replica sintetica il file pubblicato è il paniere
sostitutivo o il collaterale, non l'esposizione economica. Il programma legge il metodo di
replica dichiarato dall'emittente; senza dichiarazione controlla se swap, derivati e
collaterale pesano più del 20% del file; gli ETF il cui paniere non è il portafoglio
economico restano elencati ma fuori dalle somme, e viene detto.

**Aziende contate una volta sola.** L'identificatore di un titolo è, nell'ordine: ISIN,
altro codice globale (FIGI, SEDOL, CUSIP), ticker e mercato, ticker e paese, nome. I titoli
GOOGL e GOOG restano distinti, la società è una sola (Alphabet). Due società con lo stesso
nome in paesi diversi non vengono mai unite.

### Traduzioni

Ogni testo che l'utente vede è scritto in italiano nel codice, dentro `tr()` (o `N_()` nei
moduli che non mostrano nulla), ed è tradotto nei quattro cataloghi
`resources/i18n/{en,fr,de,es}.json`; le guide sono cinque file in `resources/guida`.
`python tools/estrai_testi.py --verifica` controlla che non manchi nulla;
`python tools/controlla_lingua.py <lingua>` apre le finestre vere e segnala i testi rimasti
in italiano.

### Verifiche sulle fonti vere

Questi comandi usano la rete e i siti degli emittenti (sempre attraverso il client del
programma, quindi con le sue regole): servono a chi sviluppa, di rado. Chiedono l'ambiente
`.venv`, che `ESEGUI_TUTTO.bat` crea da solo; i rapporti che scrivono in `docs` restano sul
computer.

| Comando | Che cosa fa |
|---|---|
| `ESEGUI_TUTTO.bat` | dipendenze, test senza rete, controllo dei robots.txt, prova delle fonti dei provider obbligatori, rapporti, compilazione |
| `RIPROVA_PROVIDER.bat` | solo i test e la prova delle fonti |
| `VERIFICA_END_TO_END.bat` | il programma intero su un portafoglio di prova con ETF reali, con i numeri ricalcolati da un secondo procedimento indipendente; poi i tempi con 20 ETF |
| `VERIFICA_FINALE.bat`, `VERIFICA_RIPARTIZIONI.bat` | confronto con le ripartizioni pubblicate dagli emittenti |
| `CONFRONTA_ETF.bat` | un ETF: le posizioni come le pubblica l'emittente |

### La sentinella settimanale

Il flusso `.github/workflows/sentinella.yml` («Sentinella») gira su GitHub Actions una volta
alla settimana, il lunedì (GitHub può farlo partire in ritardo, anche di qualche ora), e
quando lo si avvia a mano (*Actions > Sentinella > Run workflow*). Lancia
`tools/sentinella.py`, che per ognuno dei nove emittenti automatici prova 2 ETF (un
azionario e uno obbligazionario dove l'emittente ne ha), scelti fra quelli già scritti nel
progetto, con la catena vera del programma (ISIN, emittente, download, lettura, controlli)
e con il suo client HTTP (robots.txt, User-Agent, pause). Un emittente che non funziona
viene riprovato una volta dopo 15 minuti, nella stessa corsa: è guasto solo se non
funziona due volte di fila. Il rapporto, in JSON e in Markdown, compare anche nel
riepilogo della corsa. Per ogni emittente guasto il flusso apre una segnalazione con
l'etichetta `sentinella` e il titolo «Sentinella: » seguito dal nome dell'emittente, o
aggiunge un commento a quella già aperta; quando l'emittente torna a funzionare la
commenta e la chiude. Le segnalazioni ricordano che, se nel programma sul PC lo stesso ETF
si aggiorna senza problemi, può essere un falso allarme dovuto ai server di GitHub. Il
flusso ha solo i permessi `contents: read` e `issues: write`, e non tocca i dati di nessun
utente.

Se la prova non è affidabile (un errore della sentinella stessa, oppure tutti gli emittenti
provati guasti insieme, quasi sempre per la rete della macchina di GitHub) lo strumento
esce con il codice 1: la corsa diventa rossa, GitHub manda la mail della corsa fallita e
nessuna segnalazione viene aperta, commentata o chiusa. Con una prova affidabile la corsa
resta verde anche se un emittente è guasto: lo dicono il riepilogo e le segnalazioni. Di
solito la corsa dura pochi minuti, fino a circa mezz'ora se un emittente va riprovato; il
tempo massimo è di 2 ore (105 minuti per il passo della prova). La corsa a mano ha tre
caselle: `emittenti` (vuota: tutti e nove), `attesa_minuti` (da 0 a 30) e `segnalazioni`
(con la spunta, il valore predefinito, tocca le segnalazioni come la corsa del lunedì;
senza, è una prova veloce che non le tocca).

GitHub spegne i flussi programmati di un repository pubblico dopo 60 giorni senza
attività: per riattivare la sentinella, *Actions > Sentinella > Enable workflow*.

### Se un sito cambia

Il programma si ferma in modo controllato per quell'ETF, mostra gli ultimi dati validi con
la loro data e continua con gli altri. Il registro `logs\app.log` nella cartella dei dati
riporta emittente, indirizzo, risposta del sito, lettore usato, data dei dati, numero di
righe, avvisi ed errori; i file originali scaricati restano in `cache\raw`. Dalla 1.14.0
accanto all'avviso c'è il collegamento «Segnala un problema», e la sentinella settimanale
se ne accorge da sola per gli ETF che prova.
