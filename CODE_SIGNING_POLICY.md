# Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org)

*English below · [Italiano](#politica-di-firma-del-codice)*

> **Status: not yet in effect.** SignPath Foundation has not accepted this project yet:
> the project intends to apply, or its application is under review. Until it is
> accepted, the files on the Releases page are **not signed**, and the line above names
> the service this project is applying for, not one it already receives. Each release
> page says whether its files are signed.

## What is signed

Starting with the first release signed through SignPath Foundation, these files of every
release of ImieiETF published on this repository's **Releases** page:

* `ImieiETF_Setup_<version>.exe` — the installer;
* `ImieiETF.exe` — the portable program, and the program file of the same
  name that the installer copies to your PC.

Releases published before that one are not signed. The notes of each release say whether
its files are signed.

The files are built from this repository's source code by GitHub Actions
(`.github/workflows/rilascio.yml`) on GitHub-hosted machines, and are signed only after
a manual approval. Files obtained elsewhere, or built by third parties, are not covered
by this policy.

## What is not signed

* The uninstaller (`unins000.exe`) that the installer creates on your PC during
  installation.
* The third-party components inside the installer and the portable program (Python, Qt
  and the other libraries listed in `THIRD_PARTY_NOTICES.txt`): they are included as
  published by their authors and are not signed by this project.
* The other files of a release: `LICENSE`, `THIRD_PARTY_NOTICES.txt` and the source code
  archives that GitHub adds.
* A Microsoft Store version, when there is one, is signed by Microsoft, not through
  SignPath.

## Team roles

* **Committers and reviewers:** [FCLBAT](https://github.com/FCLBAT), the author,
  owner and only maintainer of this repository, and the only person who can change it.
  Changes proposed by other people get into the project only through the author.
* **Approvers:** [FCLBAT](https://github.com/FCLBAT). Each request to sign a
  release is approved by hand, after checking that it comes from a tagged release of
  this repository. Test signatures, made with SignPath's test certificate, are never
  published on the Releases page.

Pull requests are turned off: this repository is a copy of the project folder, so changes are never merged on GitHub. To propose a change, open an issue (you may attach a patch). Useful changes are brought into the project and published with the next version.

This program is developed with the help of an artificial intelligence (AI) assistant. Every version is tested by the author and by the automated tests before it is published.

All team members use multi-factor authentication for GitHub and SignPath.

## Privacy policy

This program does not send personal data to the author or to anyone else. It connects
only to the public websites it needs (fund issuers, the European Central Bank and the
news feeds you can see in the program) and sends them only fund ISIN codes. At most once
a day it also asks GitHub for the number of the latest version, sending no data; this can
be turned off in Settings and does not happen in the Microsoft Store edition. Details:
[PRIVACY.md](PRIVACY.md).

## Reporting a problem

If you think a signed file is malicious or was not built from this repository, report it
to the maintainer as described in [SECURITY.md](SECURITY.md), or write to SignPath
(support@signpath.io) with a short report and the evidence.

---

## Politica di firma del codice

Firma del codice gratuita offerta da [SignPath.io](https://about.signpath.io), certificato
di [SignPath Foundation](https://signpath.org).

> **Stato: non ancora in vigore.** SignPath Foundation non ha ancora accettato questo
> progetto: il progetto intende fare domanda, oppure la domanda è in esame. Fino
> all'accettazione i file della pagina Releases **non sono firmati**, e la riga qui sopra
> indica il servizio che il progetto chiede, non uno che riceve già. La pagina di ogni
> versione dice se i suoi file sono firmati.

### Che cosa viene firmato

A partire dalla prima versione firmata con SignPath Foundation, questi file di ogni
versione di ImieiETF pubblicata nella pagina **Releases** di questo
repository:

* `ImieiETF_Setup_<versione>.exe` — l'installatore;
* `ImieiETF.exe` — il programma portatile e il file di programma con lo
  stesso nome che l'installatore copia nel PC.

Le versioni pubblicate prima di quella non sono firmate. Le note di ogni versione dicono
se i suoi file sono firmati.

I file sono creati dal codice di questo repository con GitHub Actions
(`.github/workflows/rilascio.yml`) su macchine di GitHub, e sono firmati solo dopo
un'approvazione manuale. I file presi altrove o compilati da altri non rientrano in
questa politica.

### Che cosa non viene firmato

* Il programma di disinstallazione (`unins000.exe`) che l'installatore crea nel PC
  durante l'installazione.
* I componenti di altri autori contenuti nell'installatore e nel programma portatile
  (Python, Qt e le altre librerie elencate in `THIRD_PARTY_NOTICES.txt`): sono inclusi
  come li pubblicano i loro autori e non sono firmati da questo progetto.
* Gli altri file di una versione: `LICENSE`, `THIRD_PARTY_NOTICES.txt` e gli archivi del
  codice sorgente aggiunti da GitHub.
* Una versione per il Microsoft Store, quando ci sarà, è firmata da Microsoft, non
  tramite SignPath.

### Ruoli

* **Chi modifica il repository e accoglie i contributi** (*Committers and reviewers*):
  [FCLBAT](https://github.com/FCLBAT), l'autore, proprietario e unico maintainer
  di questo repository, e l'unica persona che può modificarlo. Le modifiche proposte da
  altri entrano nel progetto solo attraverso l'autore.
* **Chi approva le firme** (*Approvers*): [FCLBAT](https://github.com/FCLBAT).
  Ogni richiesta di firma di una versione è approvata a mano, dopo aver controllato che
  venga da una versione con tag di questo repository. Le firme di prova, fatte con il
  certificato di prova di SignPath, non vengono mai pubblicate nella pagina Releases.

Le pull request sono disattivate: questo repository è una copia della cartella del progetto, quindi le modifiche non vengono mai unite su GitHub. Per proporre una modifica apri una segnalazione (issue), allegando se vuoi una patch. Le modifiche utili vengono riportate nel progetto e pubblicate con la versione successiva.

Questo programma è sviluppato con l'aiuto di un assistente di intelligenza artificiale (IA). Ogni versione è provata dall'autore e dai test automatici prima di essere pubblicata.

Tutti usano l'autenticazione a più fattori su GitHub e su SignPath.

### Privacy

Il programma non invia dati personali all'autore né ad altri. Si collega solo ai siti
pubblici che gli servono (emittenti dei fondi, Banca Centrale Europea e feed di notizie
visibili nel programma) e invia loro solo i codici ISIN dei fondi. Al massimo una volta
al giorno chiede anche a GitHub il numero dell'ultima versione, senza inviare dati; si
spegne nelle Impostazioni e non avviene nell'edizione del Microsoft Store. Dettagli:
[PRIVACY.md](PRIVACY.md).

### Segnalare un problema

Se pensi che un file firmato sia dannoso o non provenga da questo repository, segnalalo
al maintainer come descritto in [SECURITY.md](SECURITY.md), oppure scrivi a SignPath
(support@signpath.io) con una breve descrizione e le prove.
