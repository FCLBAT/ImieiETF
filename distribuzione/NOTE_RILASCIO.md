## ImieiETF {VERSIONE}

*English below.*

ImieiETF è un programma gratuito e a codice aperto per Windows che guarda dentro i tuoi ETF UCITS: scrivi ISIN e importo di ogni ETF, il programma scarica le posizioni pubblicate dagli emittenti e mostra quanto possiedi davvero di ogni azienda, paese e settore, sommando tutti i tuoi ETF. Non dà consigli di investimento e non si collega a banche o broker. Il programma e la guida (tasto F1) sono in italiano, inglese, francese, tedesco e spagnolo.

### Novità della 1.14.0

- **Avviso di versione nuova.** Al massimo una volta al giorno il programma chiede a GitHub soltanto il numero dell'ultima versione e, se ce n'è una più recente, te lo dice con una finestra che ha il pulsante per aprire la pagina di download: non scarica e non installa nulla da solo. *Aiuto > Controlla aggiornamenti…* controlla subito; il controllo giornaliero si spegne in Impostazioni.
- **«Segnala un problema».** Dal menu Aiuto apre su GitHub una segnalazione nuova con il modulo del progetto; accanto agli avvisi che dicono che la fonte di un ETF non funziona, una segnalazione già compilata (versione, emittente, ISIN e testo dell'avviso, mai importi). La invii tu, dopo averla controllata: è pubblica, e serve un account GitHub gratuito.
- **Sentinella settimanale.** Ogni settimana un controllo automatico del progetto prova 2 ETF per ognuno dei nove emittenti con download automatico e apre una segnalazione se un emittente non funziona due volte di fila: un sito che cambia si scopre prima.
- **Nessun dato del PC nei file che condividi.** Le esportazioni CSV ed Excel e i portafogli salvati con le versioni precedenti potevano contenere il nome utente di Windows, dentro i percorsi dei file: ora ci sono solo i nomi dei file. Prima di condividerne uno vecchio, ricrealo.
- **Più sicurezza.** Un portafoglio ricevuto da altri si apre senza rischi, i testi che arrivano dai siti e dai file importati si mostrano sempre come semplice testo, ai siti non arriva mai una password salvata sul PC e due librerie con difetti di sicurezza noti sono state aggiornate. Conviene aggiornare.

### Quale file scaricare

| File | Per chi |
| --- | --- |
| `ImieiETF_Setup_{VERSIONE}.exe` | **Consigliato.** Installa il programma per il tuo utente di Windows (senza diritti di amministratore), con icona nel menu Start e disinstallazione da Impostazioni > App. |
| `ImieiETF.exe` | Versione portatile: un solo file, nessuna installazione. Ci mette qualche secondo in più ad aprirsi. |
| `LICENSE`, `THIRD_PARTY_NOTICES.txt` | Licenza del programma e avvisi sui componenti di altri autori: sono già dentro i due programmi, non serve scaricarli. |

Requisiti: Windows 10 o 11 a 64 bit. Per aggiornare, installa la versione nuova sopra la vecchia (versione portatile: sostituisci il file): portafoglio, dati e impostazioni restano. Il programma non si aggiorna da solo, ma dalla versione 1.14.0 avvisa quando ne esce una nuova (al massimo una volta al giorno; si spegne in Impostazioni); puoi anche usare **Watch > Custom > Releases** in alto nella pagina del progetto.

**Se avevi una versione con il nome di prima.** Fino alla versione 1.12.0 il programma si chiamava ETF Portfolio Analyzer. L'installatore toglie il vecchio `ETFPortfolioAnalyzer.exe` e le vecchie icone «ETF Portfolio Analyzer» (menu Start, guida, desktop) e crea quelle con il nome nuovo; se avevi l'icona sul desktop, ne ritrovi una che si chiama ImieiETF. Il programma resta nella cartella dove l'avevi installato, e portafogli, dati e impostazioni restano e si usano subito. Con la versione portatile scarica `ImieiETF.exe` e cancella pure il vecchio `ETFPortfolioAnalyzer.exe`: i dati sono gli stessi. Se avevi aggiunto il programma alla barra delle applicazioni, toglilo e aggiungilo di nuovo dal menu Start.

**Se Windows mostra un avviso.** Windows SmartScreen può mostrare un riquadro blu («PC protetto da Windows») per i programmi che non conosce ancora, soprattutto se non hanno la firma digitale: fai clic su **Ulteriori informazioni** e poi su **Esegui comunque**. Se i file di questa versione non hanno la firma digitale, lo dice la nota in fondo a questa pagina.

Le novità sono nel [CHANGELOG](https://github.com/{REPO}/blob/{TAG}/CHANGELOG.md) e all'inizio della guida del programma (tasto F1).

**Privacy e firma.** Importi e portafoglio restano sul tuo PC; ai siti degli emittenti il programma invia solo i codici ISIN, e a GitHub chiede solo il numero dell'ultima versione: [informativa sulla privacy](https://github.com/{REPO}/blob/{TAG}/PRIVACY.md) · [Code signing policy](https://github.com/{REPO}/blob/{TAG}/CODE_SIGNING_POLICY.md).

### Licenza e codice sorgente

ImieiETF è software libero a codice aperto con licenza MIT, senza alcuna garanzia ([testo della licenza](https://github.com/{REPO}/blob/{TAG}/LICENSE)). Il codice sorgente di questa versione è il file **Source code (zip)** qui sotto, fra gli *Assets*, ed è lo stesso del repository al tag `{TAG}`.

I programmi contengono anche componenti liberi di altri autori, ciascuno con la propria licenza; l'elenco completo, con gli avvisi, è in [THIRD_PARTY_NOTICES.txt](https://github.com/{REPO}/blob/{TAG}/THIRD_PARTY_NOTICES.txt) e nel programma (Aiuto > Informazioni sul programma > Licenze). In particolare:

- **Qt {QT} e Qt for Python (PySide6 {PYSIDE})**, GNU LGPL versione 3, versioni ufficiali non modificate. Codice sorgente di queste versioni: <https://download.qt.io/archive/qt/{QT_SERIE}/{QT}/single/> e <https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{PYSIDE}-src/>
- **certifi {CERTIFI}** (certificati delle autorità, Mozilla Public License 2.0): <https://github.com/certifi/python-certifi>

Se uno di questi indirizzi non funzionasse più, apri una segnalazione nella pagina del progetto e il codice sorgente verrà fornito.

---

### English

ImieiETF is a free, open-source program for Windows that looks inside your UCITS ETFs: you enter the ISIN and the amount of each ETF, the program downloads the holdings published by the issuers and shows how much you really hold in every company, country and sector, across all your ETFs together. It does not give investment advice and does not connect to banks or brokers. The program and its guide (key F1) are in English, Italian, French, German and Spanish.

**What's new in 1.14.0**

- **New version notice.** At most once a day the program asks GitHub only for the number of the latest version and, if there is a newer one, tells you in a window with a button that opens the download page: it never downloads or installs anything by itself. *Help > Check for updates…* checks straight away; the daily check can be switched off in Settings.
- **Report a problem.** From the Help menu it opens a new GitHub issue with the project's form; next to warnings saying that an ETF's source does not work, an issue already filled in (version, issuer, ISIN and text of the warning, never amounts). You send it yourself, after checking it: it is public, and a free GitHub account is needed.
- **Weekly sentinel.** Every week an automatic check of the project tries 2 ETFs of each of the nine issuers with automatic downloads and opens an issue if an issuer fails twice in a row, so a site that changes is found sooner.
- **No PC data in the files you share.** CSV and Excel exports and portfolios saved with earlier versions could contain your Windows user name, inside file paths: now they contain only the file names. Before sharing an old one, create it again.
- **Better security.** A portfolio received from someone else can be opened safely, text that comes from websites and imported files is always shown as plain text, websites never receive a password saved on your PC, and two libraries with known security flaws have been updated. Updating is recommended.

**Which file?**

| File | For whom |
| --- | --- |
| `ImieiETF_Setup_{VERSIONE}.exe` | **Recommended.** Installs the program for your Windows user (no administrator rights needed), with a Start menu icon and uninstall from Settings > Apps. |
| `ImieiETF.exe` | Portable version: a single file, nothing to install. It takes a few seconds longer to start. |
| `LICENSE`, `THIRD_PARTY_NOTICES.txt` | The licence of the program and the notices about components by other authors: they are already inside the two programs, you do not need to download them. |

Requirements: Windows 10 or 11, 64-bit. To update, install the new version over the old one (portable version: replace the file): your portfolio, data and settings are kept. The program does not update itself, but from version 1.14.0 it tells you when a new version is out (at most once a day; it can be switched off in Settings); you can also use **Watch > Custom > Releases** at the top of the project page.

**If you had a version with the old name.** Up to version 1.12.0 the program was called ETF Portfolio Analyzer. The installer removes the old `ETFPortfolioAnalyzer.exe` and the old "ETF Portfolio Analyzer" shortcuts (Start menu, guide, desktop) and creates the ones with the new name; if you had the desktop shortcut, you will find one called ImieiETF. The program stays in the folder where you had installed it, and your portfolios, data and settings are kept and used straight away. With the portable version, download `ImieiETF.exe` and feel free to delete the old `ETFPortfolioAnalyzer.exe`: the data are the same. If you had pinned the program to the taskbar, unpin it and pin it again from the Start menu.

**If Windows shows a warning.** Windows SmartScreen may show a blue notice ("Windows protected your PC") for programs it does not know yet, especially when they are not digitally signed: click **More info** and then **Run anyway**. If the files of this version are not digitally signed, the note at the bottom of this page says so.

What changed: [CHANGELOG](https://github.com/{REPO}/blob/{TAG}/CHANGELOG.md) (in Italian) and the "What's new" notes at the beginning of the program's guide (key F1).

**Privacy and signing.** Your amounts and your portfolio stay on your PC; the program sends the issuers' websites only ISIN codes, and asks GitHub only for the number of the latest version: [privacy policy](https://github.com/{REPO}/blob/{TAG}/PRIVACY.md) · [Code signing policy](https://github.com/{REPO}/blob/{TAG}/CODE_SIGNING_POLICY.md).

**Licence and source code.** ImieiETF is free and open-source software under the MIT License, without any warranty ([licence text](https://github.com/{REPO}/blob/{TAG}/LICENSE)). The source code of this version is the **Source code (zip)** file below, among the *Assets*, and is the same as the repository at tag `{TAG}`.

The programs also contain free components by other authors, each under its own licence; the full list, with the notices, is in [THIRD_PARTY_NOTICES.txt](https://github.com/{REPO}/blob/{TAG}/THIRD_PARTY_NOTICES.txt) and in the program (Help > About the program > Licences). In particular:

- **Qt {QT} and Qt for Python (PySide6 {PYSIDE})**, GNU LGPL version 3, unmodified official builds. Source code of these versions: <https://download.qt.io/archive/qt/{QT_SERIE}/{QT}/single/> and <https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{PYSIDE}-src/>
- **certifi {CERTIFI}** (CA certificates, Mozilla Public License 2.0): <https://github.com/certifi/python-certifi>

If one of these addresses stops working, open an issue on the project page and the source code will be provided.
