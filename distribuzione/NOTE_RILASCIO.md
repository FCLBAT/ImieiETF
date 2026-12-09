## ImieiETF {VERSIONE}

*English below.*

ImieiETF è un programma gratuito e a codice aperto per Windows che guarda dentro i tuoi ETF UCITS: scrivi ISIN e importo di ogni ETF, il programma scarica le posizioni pubblicate dagli emittenti e mostra quanto possiedi davvero di ogni azienda, paese e settore, sommando tutti i tuoi ETF. Non dà consigli di investimento e non si collega a banche o broker. Il programma e la guida (tasto F1) sono in italiano, inglese, francese, tedesco e spagnolo.

### Quale file scaricare

| File | Per chi |
| --- | --- |
| `ImieiETF_Setup_{VERSIONE}.exe` | **Consigliato.** Installa il programma per il tuo utente di Windows (senza diritti di amministratore), con icona nel menu Start e disinstallazione da Impostazioni > App. |
| `ImieiETF.exe` | Versione portatile: un solo file, nessuna installazione. Ci mette qualche secondo in più ad aprirsi. |
| `LICENSE`, `THIRD_PARTY_NOTICES.txt` | Licenza del programma e avvisi sui componenti di altri autori: sono già dentro i due programmi, non serve scaricarli. |

Requisiti: Windows 10 o 11 a 64 bit. Per aggiornare, installa la versione nuova sopra la vecchia (versione portatile: sostituisci il file): portafoglio, dati e impostazioni restano. Il programma non si aggiorna da solo: per sapere quando esce una versione nuova usa **Watch > Custom > Releases** in alto nella pagina del progetto.

**Se avevi una versione con il nome di prima.** Fino alla versione 1.12.0 il programma si chiamava ETF Portfolio Analyzer. L'installatore toglie il vecchio `ETFPortfolioAnalyzer.exe` e le vecchie icone «ETF Portfolio Analyzer» (menu Start, guida, desktop) e crea quelle con il nome nuovo; se avevi l'icona sul desktop, ne ritrovi una che si chiama ImieiETF. Il programma resta nella cartella dove l'avevi installato, e portafogli, dati e impostazioni restano e si usano subito. Con la versione portatile scarica `ImieiETF.exe` e cancella pure il vecchio `ETFPortfolioAnalyzer.exe`: i dati sono gli stessi. Se avevi aggiunto il programma alla barra delle applicazioni, toglilo e aggiungilo di nuovo dal menu Start.

**Se Windows mostra un avviso.** Windows SmartScreen può mostrare un riquadro blu («PC protetto da Windows») per i programmi che non conosce ancora, soprattutto se non hanno la firma digitale: fai clic su **Ulteriori informazioni** e poi su **Esegui comunque**. Se i file di questa versione non hanno la firma digitale, lo dice la nota in fondo a questa pagina.

Le novità sono nel [CHANGELOG](https://github.com/{REPO}/blob/{TAG}/CHANGELOG.md) e all'inizio della guida del programma (tasto F1).

**Privacy e firma.** Importi e portafoglio restano sul tuo PC; ai siti degli emittenti il programma invia solo i codici ISIN: [informativa sulla privacy](https://github.com/{REPO}/blob/{TAG}/PRIVACY.md) · [Code signing policy](https://github.com/{REPO}/blob/{TAG}/CODE_SIGNING_POLICY.md).

### Licenza e codice sorgente

ImieiETF è software libero a codice aperto con licenza MIT, senza alcuna garanzia ([testo della licenza](https://github.com/{REPO}/blob/{TAG}/LICENSE)). Il codice sorgente di questa versione è il file **Source code (zip)** qui sotto, fra gli *Assets*, ed è lo stesso del repository al tag `{TAG}`.

I programmi contengono anche componenti liberi di altri autori, ciascuno con la propria licenza; l'elenco completo, con gli avvisi, è in [THIRD_PARTY_NOTICES.txt](https://github.com/{REPO}/blob/{TAG}/THIRD_PARTY_NOTICES.txt) e nel programma (Aiuto > Informazioni sul programma > Licenze). In particolare:

- **Qt {QT} e Qt for Python (PySide6 {PYSIDE})**, GNU LGPL versione 3, versioni ufficiali non modificate. Codice sorgente di queste versioni: <https://download.qt.io/archive/qt/{QT_SERIE}/{QT}/single/> e <https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{PYSIDE}-src/>
- **certifi {CERTIFI}** (certificati delle autorità, Mozilla Public License 2.0): <https://github.com/certifi/python-certifi>

Se uno di questi indirizzi non funzionasse più, apri una segnalazione nella pagina del progetto e il codice sorgente verrà fornito.

---

### English

ImieiETF is a free, open-source program for Windows that looks inside your UCITS ETFs: you enter the ISIN and the amount of each ETF, the program downloads the holdings published by the issuers and shows how much you really hold in every company, country and sector, across all your ETFs together. It does not give investment advice and does not connect to banks or brokers. The program and its guide (key F1) are in English, Italian, French, German and Spanish.

**Which file?**

| File | For whom |
| --- | --- |
| `ImieiETF_Setup_{VERSIONE}.exe` | **Recommended.** Installs the program for your Windows user (no administrator rights needed), with a Start menu icon and uninstall from Settings > Apps. |
| `ImieiETF.exe` | Portable version: a single file, nothing to install. It takes a few seconds longer to start. |
| `LICENSE`, `THIRD_PARTY_NOTICES.txt` | The licence of the program and the notices about components by other authors: they are already inside the two programs, you do not need to download them. |

Requirements: Windows 10 or 11, 64-bit. To update, install the new version over the old one (portable version: replace the file): your portfolio, data and settings are kept. The program does not update itself: to be told when a new version is out, use **Watch > Custom > Releases** at the top of the project page.

**If you had a version with the old name.** Up to version 1.12.0 the program was called ETF Portfolio Analyzer. The installer removes the old `ETFPortfolioAnalyzer.exe` and the old "ETF Portfolio Analyzer" shortcuts (Start menu, guide, desktop) and creates the ones with the new name; if you had the desktop shortcut, you will find one called ImieiETF. The program stays in the folder where you had installed it, and your portfolios, data and settings are kept and used straight away. With the portable version, download `ImieiETF.exe` and feel free to delete the old `ETFPortfolioAnalyzer.exe`: the data are the same. If you had pinned the program to the taskbar, unpin it and pin it again from the Start menu.

**If Windows shows a warning.** Windows SmartScreen may show a blue notice ("Windows protected your PC") for programs it does not know yet, especially when they are not digitally signed: click **More info** and then **Run anyway**. If the files of this version are not digitally signed, the note at the bottom of this page says so.

What changed: [CHANGELOG](https://github.com/{REPO}/blob/{TAG}/CHANGELOG.md) (in Italian) and the "What's new" notes at the beginning of the program's guide (key F1).

**Privacy and signing.** Your amounts and your portfolio stay on your PC; the program sends the issuers' websites only ISIN codes: [privacy policy](https://github.com/{REPO}/blob/{TAG}/PRIVACY.md) · [Code signing policy](https://github.com/{REPO}/blob/{TAG}/CODE_SIGNING_POLICY.md).

**Licence and source code.** ImieiETF is free and open-source software under the MIT License, without any warranty ([licence text](https://github.com/{REPO}/blob/{TAG}/LICENSE)). The source code of this version is the **Source code (zip)** file below, among the *Assets*, and is the same as the repository at tag `{TAG}`.

The programs also contain free components by other authors, each under its own licence; the full list, with the notices, is in [THIRD_PARTY_NOTICES.txt](https://github.com/{REPO}/blob/{TAG}/THIRD_PARTY_NOTICES.txt) and in the program (Help > About the program > Licences). In particular:

- **Qt {QT} and Qt for Python (PySide6 {PYSIDE})**, GNU LGPL version 3, unmodified official builds. Source code of these versions: <https://download.qt.io/archive/qt/{QT_SERIE}/{QT}/single/> and <https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{PYSIDE}-src/>
- **certifi {CERTIFI}** (CA certificates, Mozilla Public License 2.0): <https://github.com/certifi/python-certifi>

If one of these addresses stops working, open an issue on the project page and the source code will be provided.
