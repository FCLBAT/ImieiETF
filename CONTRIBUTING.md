# Contributing · Come contribuire

**English** · [Italiano](#italiano)

Thank you for your interest in ImieiETF. This is a small project kept in spare time:
answers may take a while.

## Reporting a problem or proposing an idea

Open an [issue](../../issues), or use *Help > Report a problem…* in the program (from
version 1.14.0), which opens the same page with this project's form. Next to a warning
about an issuer's source that does not work, the *Report a problem* link opens a new
issue already filled in with the version, the issuer, the ISIN of that ETF and the text
of the warning: check it before sending it. To send an issue you need a free GitHub account.

Issues with the label `sentinella` are opened by the weekly automatic check of the
project (the *sentinel*) when an issuer's site fails twice in a row: if you see the same
problem, add a comment there instead of opening a new issue.

Issues are public, so:

- do **not** attach your portfolio, exports, PDF reports or screenshots showing your
  amounts;
- do **not** attach the whole log file: it contains the ISIN codes of your ETFs and, in
  file paths, your Windows user name. Copy only the lines about the error and remove the
  user name;
- say which version you use (*Help > About the program*), whether it is the installed
  one, the portable one or the Microsoft Store edition, your Windows version, the
  language of the program and the ISIN of the ETF that shows the problem.

Security problems: do **not** use a public issue or *Report a problem*; send a private
report, as described in [SECURITY.md](SECURITY.md).

## How a change gets into the program

Pull requests are turned off: this repository is a copy of the project folder, so changes are never merged on GitHub. To propose a change, open an issue (you may attach a patch). Useful changes are brought into the project and published with the next version.

In practice:

1. open an [issue](../../issues) that describes the change and why it is useful;
2. if you have already written it, attach the patch to the issue (the output of
   `git diff` is fine), or add a link to the branch of your fork where the change is.

This program is developed with the help of an artificial intelligence (AI) assistant. Every version is tested by the author and by the automated tests before it is published.

## Rules for a change to the code

Comments, names and documents in the code are in Italian; issues are welcome in English
or Italian. How to run the program and the tests is explained in the
[README](README.md#per-chi-sviluppa). A proposed change must follow these rules:

1. **Tests.** `python -m pytest tests/unit` must pass. A change to the program needs a
   test. The tests never use the network, and they work in a temporary data folder of
   their own: they do not touch the portfolio or the settings of whoever runs them.
2. **Rules towards websites.** Every request goes through `app/networking/http.py`, which
   checks the site's `robots.txt` first and identifies itself as
   `ETFPortfolioAnalyzer/<version>`, the only User-Agent (ETFPortfolioAnalyzer is the
   technical name of ImieiETF, the name the program was born with). No workaround for
   logins, CAPTCHAs or anti-bot systems, no automated browsers. If a site excludes
   programs, that issuer uses manual import.
   These rules also apply to the scripts in `tools`.
3. **No issuer files in the repository.** Holdings files, factsheets and web pages
   downloaded from issuers belong to them: do not add them, not even as test data. Tests
   that need a file build a small invented one. The files in `tests/fixtures` stay on the
   developer's computer (`.gitignore`), and the tests that use them are skipped where they
   are missing.
4. **No invented data.** The program shows what issuers publish, with source and date; it
   never estimates what is missing.
5. **Five languages.** Every text the user sees is written in Italian inside `tr()` (or
   `N_()`), and translated in the four catalogs `resources/i18n/{en,fr,de,es}.json`; the
   guides in `resources/guida` are five. `python tools/estrai_testi.py --verifica` must
   say OK.
6. **No new dependencies** without discussing them in an issue first: each library ends up
   inside the downloadable program, with its licence.
7. **No personal traces.** No user names, computer names, personal folders, e-mail
   addresses or real portfolios in code, tests, documents or images.

## Licence of contributions

The program is free and open-source software under the MIT License, without any warranty
(text of the licence: [LICENSE](LICENSE)). By sending a contribution (code or a patch in an
issue, or a link to a branch) you agree that it is distributed under the same licence, and
you confirm that you have the right to contribute it.

---

## Italiano

Grazie dell'interesse per ImieiETF. È un progetto piccolo, seguito nel tempo libero: le
risposte possono farsi aspettare.

### Segnalare un problema o proporre un'idea

Apri una segnalazione ([Issues](../../issues)), oppure usa *Aiuto > Segnala un problema…*
nel programma (dalla versione 1.14.0), che apre la stessa pagina con il modulo di questo
progetto. Accanto a un avviso che dice che la fonte di un emittente non funziona, il
collegamento «Segnala un problema» apre una segnalazione nuova già compilata con la
versione, l'emittente, l'ISIN di quell'ETF e il testo dell'avviso: controllala prima di
inviarla. Per inviare una segnalazione serve un account GitHub gratuito.

Le segnalazioni con l'etichetta `sentinella` le apre il controllo automatico settimanale
del progetto (la *sentinella*) quando il sito di un emittente non funziona due volte di
fila: se vedi lo stesso problema, aggiungi lì un commento invece di aprire una
segnalazione nuova.

Le segnalazioni sono pubbliche, quindi:

- **non** allegare il tuo portafoglio, le esportazioni, i report PDF o immagini in cui si
  leggono i tuoi importi;
- **non** allegare tutto il file di registro: contiene i codici ISIN dei tuoi ETF e, nei
  percorsi dei file, il tuo nome utente di Windows. Copia solo le righe dell'errore e
  togli il nome utente;
- scrivi quale versione usi (*Aiuto > Informazioni sul programma*), se è quella
  installata, quella portatile o l'edizione del Microsoft Store, la versione di Windows,
  la lingua del programma e l'ISIN dell'ETF che mostra il problema.

Problemi di sicurezza: **non** usare una segnalazione pubblica né «Segnala un problema»;
invia una segnalazione privata, come descritto in [SECURITY.md](SECURITY.md).

### Come una modifica entra nel programma

Le pull request sono disattivate: questo repository è una copia della cartella del progetto, quindi le modifiche non vengono mai unite su GitHub. Per proporre una modifica apri una segnalazione (issue), allegando se vuoi una patch. Le modifiche utili vengono riportate nel progetto e pubblicate con la versione successiva.

In pratica:

1. apri una segnalazione ([Issues](../../issues)) che descriva la modifica e perché è
   utile;
2. se l'hai già scritta, allega alla segnalazione la patch (va bene ciò che stampa
   `git diff`), oppure il collegamento al ramo del tuo fork dove si trova la modifica.

Questo programma è sviluppato con l'aiuto di un assistente di intelligenza artificiale (IA). Ogni versione è provata dall'autore e dai test automatici prima di essere pubblicata.

### Regole per una modifica al codice

Commenti, nomi e documenti del codice sono in italiano; le segnalazioni vanno bene in
italiano o in inglese. Come avviare il programma e i test è spiegato nel
[README](README.md#per-chi-sviluppa). Una modifica proposta deve rispettare queste
regole:

1. **Test.** `python -m pytest tests/unit` deve passare. Una modifica al programma vuole
   un test. I test non usano mai la rete e lavorano in una cartella dati temporanea tutta
   loro: non toccano il portafoglio né le impostazioni di chi li lancia.
2. **Regole verso i siti.** Ogni richiesta passa da `app/networking/http.py`, che prima
   controlla il `robots.txt` del sito e si presenta come
   `ETFPortfolioAnalyzer/<versione>`, l'unico User-Agent (ETFPortfolioAnalyzer è il nome
   tecnico di ImieiETF, il nome con cui è nato il programma). Nessun aggiramento di
   accessi, CAPTCHA o sistemi anti-bot, nessun browser automatico. Se un sito esclude i
   programmi, per quell'emittente c'è l'import manuale.
   Le stesse regole valgono per gli strumenti in `tools`.
3. **Nessun file degli emittenti nel repository.** File delle posizioni, schede e pagine
   scaricate dagli emittenti sono loro: non aggiungerli, nemmeno come dati di prova. I
   test che hanno bisogno di un file ne costruiscono uno piccolo e inventato. I file di
   `tests/fixtures` restano sul computer di chi sviluppa (`.gitignore`), e i test che li
   usano vengono saltati dove mancano.
4. **Nessun dato inventato.** Il programma mostra ciò che gli emittenti pubblicano, con
   fonte e data; non stima mai ciò che manca.
5. **Cinque lingue.** Ogni testo che l'utente vede è scritto in italiano dentro `tr()` (o
   `N_()`) ed è tradotto nei quattro cataloghi `resources/i18n/{en,fr,de,es}.json`; le
   guide in `resources/guida` sono cinque. `python tools/estrai_testi.py --verifica` deve
   dire OK.
6. **Nessuna dipendenza nuova** senza averne parlato prima in una segnalazione: ogni
   libreria finisce dentro il programma da scaricare, con la sua licenza.
7. **Nessuna traccia personale.** Niente nomi utente, nomi di computer, cartelle
   personali, indirizzi di posta o portafogli veri nel codice, nei test, nei documenti o
   nelle immagini.

### Licenza dei contributi

Il programma è software libero a codice aperto con licenza MIT, senza alcuna garanzia
(testo della licenza: [LICENSE](LICENSE)). Inviando un contributo (codice o una patch in
una segnalazione, oppure il collegamento a un ramo) accetti che sia distribuito con la
stessa licenza e confermi di avere il diritto di contribuirlo.
