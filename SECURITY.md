# Security · Sicurezza

**English** · [Italiano](#italiano)

## Supported versions

Only the latest version on the [Releases](../../releases/latest) page receives
corrections. The program does not update itself: if you use an older version, install the
latest one first and check whether the problem is still there.

## Reporting a security problem

Please do **not** describe a security problem in a public issue.

1. Open the **Security** tab of this repository and choose **Report a vulnerability**:
   the report stays private between you and the maintainer.
2. If that button is not there, open an [issue](../../issues) that says only that you
   have a security problem to report, without any detail: you will be told how to
   continue in private.

Useful information: the version of the program, where you downloaded it from, the steps
to reproduce the problem and what an attacker could obtain. Never send your portfolio or
your data.

This is a volunteer project: there is no guaranteed answer time and no reward programme.

## What the program does, in short

- It keeps portfolio, downloaded data and settings on your PC, in your Windows user
  profile. It has no account and no server of its own.
- It connects only to public websites: the fund issuers listed in the program under
  "Verified sources", the European Central Bank and the news feeds listed in the window
  opened by "ETF news" ("Sources..." button). To the issuers it sends only fund ISIN
  codes: see the [privacy policy](PRIVACY.md).
- It reads files downloaded from those sites and files you choose (broker exports,
  holdings files). A file built on purpose to crash or mislead the program is a problem
  worth reporting.

## Is my download genuine?

Download ImieiETF only from this repository's Releases page. As for a Microsoft Store
edition: if and when there is one, it will be linked from the [README](README.md), and
only that link leads to the real one. How the files are built
and signed is described in the [Code signing policy](CODE_SIGNING_POLICY.md). If you
think a file published here is malicious or was not built from this source code, report
it as described above.

---

## Italiano

### Versioni seguite

Riceve correzioni solo l'ultima versione della pagina [Releases](../../releases/latest).
Il programma non si aggiorna da solo: se usi una versione più vecchia, installa prima
l'ultima e controlla se il problema c'è ancora.

### Segnalare un problema di sicurezza

**Non** descrivere un problema di sicurezza in una segnalazione pubblica.

1. Apri la scheda **Security** di questo repository e scegli **Report a vulnerability**:
   la segnalazione resta privata fra te e il maintainer.
2. Se quel pulsante non c'è, apri una segnalazione ([Issues](../../issues)) che dica solo
   che hai un problema di sicurezza da segnalare, senza alcun dettaglio: ti verrà detto
   come proseguire in privato.

Informazioni utili: la versione del programma, da dove l'hai scaricato, i passi per
riprodurre il problema e che cosa potrebbe ottenere un malintenzionato. Non inviare mai
il tuo portafoglio o i tuoi dati.

È un progetto di volontariato: non ci sono tempi di risposta garantiti né ricompense.

### Che cosa fa il programma, in breve

- Tiene portafoglio, dati scaricati e impostazioni sul tuo PC, nel tuo profilo utente di
  Windows. Non ha account né server propri.
- Si collega solo a siti pubblici: gli emittenti elencati nel programma in
  «Fonti verificate», la Banca Centrale Europea e i feed di notizie elencati nella finestra
  che si apre con «Notizie ETF» (pulsante «Fonti...»). Agli emittenti invia solo i codici
  ISIN dei fondi: vedi l'[informativa sulla privacy](PRIVACY.md).
- Legge i file scaricati da quei siti e i file che scegli tu (esportazioni del broker,
  file delle posizioni). Un file costruito apposta per far cadere o ingannare il
  programma è un problema che vale la pena segnalare.

### Il file che ho scaricato è autentico?

Scarica ImieiETF solo dalla pagina Releases di questo repository. Quanto a
un'edizione per il Microsoft Store: se e quando esisterà, sarà collegata dal
[README](README.md), e solo quel collegamento porta a quella vera. Come sono creati e
firmati i file è scritto nella [Code signing policy](CODE_SIGNING_POLICY.md). Se pensi che
un file pubblicato qui sia dannoso o non provenga da questo codice, segnalalo come
descritto sopra.
