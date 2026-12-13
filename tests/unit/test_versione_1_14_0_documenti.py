"""Versione 1.14.0: avviso di versione nuova, «Segnala un problema» e sentinella nei
documenti pubblici.

Dalla 1.14.0 il programma chiede a GitHub, al massimo una volta al giorno, il numero
dell'ultima versione; il menu Aiuto e gli avvisi di guasto di una fonte aprono una
segnalazione pubblica su GitHub; una sentinella settimanale su GitHub Actions prova 2 ETF
per emittente automatico. Qui si controlla:

* il CHANGELOG: la voce 1.14.0 sopra la 1.13.0 (in cima finché non ne arriva una più
  recente), con le tre novità e i testi esatti dell'interfaccia;
* l'informativa sulla privacy, in inglese e in italiano: api.github.com nell'elenco dei
  siti, che cosa riceve GitHub e che cosa no, come spegnere il controllo, l'edizione del
  Microsoft Store esclusa, la segnalazione pubblica che parte solo da chi la invia, la
  sentinella che non tocca i dati di nessuno;
* README, CONTRIBUTING, SECURITY, come funziona il programma, limiti e note di rilascio
  con le tre novità; le frasi sull'IA identiche; i problemi di sicurezza sempre con la
  segnalazione privata;
* i testi dell'interfaccia scritti come nel programma (con «…», non con tre punti);
  nessun numero fisso di test.

Nessuna rete; nessun file scritto nel progetto.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)

import re
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parents[2]

VOCE_1_14_0 = ("## 1.14.0 (12/12/2026): avviso di versione nuova, «Segnala un problema», "
               "sentinella settimanale")
VOCE_1_13_0 = "## 1.13.0 (08/12/2026): nuovo nome ImieiETF, prima versione pubblica"

#: i nove emittenti con download automatico, che la sentinella prova
EMITTENTI_AUTOMATICI = ("iShares", "Amundi", "SPDR", "HSBC", "Vanguard", "J.P. Morgan",
                        "Franklin Templeton", "VanEck", "Invesco")

#: testi dell'interfaccia (decisione D5), come li scrive il programma
MENU_AGGIORNAMENTI = {"it": "Aiuto > Controlla aggiornamenti…",
                      "en": "Help > Check for updates…"}
MENU_SEGNALA = {"it": "Aiuto > Segnala un problema…", "en": "Help > Report a problem…"}
CASELLA = {"it": "Controlla una volta al giorno se c'è una versione nuova",
           "en": "Check once a day for a new version"}
NOTA_CASELLA_IT = ("Il programma chiede a GitHub solo il numero dell'ultima versione: non "
                   "invia nessun dato.")
STORE_IT = "In questa edizione gli aggiornamenti arrivano dal Microsoft Store."
AVVISO_SEGNALAZIONE_IT = "Prima di inviare controlla il testo: la segnalazione è pubblica."

FRASE_IA_EN = ("This program is developed with the help of an artificial intelligence (AI) "
               "assistant. Every version is tested by the author and by the automated tests "
               "before it is published.")
FRASE_IA_IT = ("Questo programma è sviluppato con l'aiuto di un assistente di intelligenza "
               "artificiale (IA). Ogni versione è provata dall'autore e dai test automatici "
               "prima di essere pubblicata.")

#: i segnaposto che il passo «Note di rilascio» di .github/workflows/rilascio.yml sostituisce
SEGNAPOSTO_DEL_FLUSSO = {"VERSIONE", "REPO", "TAG", "QT_SERIE", "QT", "PYSIDE", "CERTIFI"}

#: i documenti pubblici toccati dalla 1.14.0
DOCUMENTI = ["README.md", "CHANGELOG.md", "PRIVACY.md", "CONTRIBUTING.md", "SECURITY.md",
             "docs/COME_FUNZIONA.md", "docs/LIMITAZIONI.md", "distribuzione/NOTE_RILASCIO.md"]


def _leggi(relativo: str) -> str:
    return (RADICE / relativo).read_text(encoding="utf-8")


def _piano(testo: str) -> str:
    """Il testo senza badare agli a capo."""
    return " ".join(testo.split())


def _versione(testo: str) -> tuple[int, ...]:
    return tuple(int(n) for n in testo.split("."))


def _tra(testo: str, inizio: str, fine: str | None = None) -> str:
    """Il pezzo di testo da ``inizio`` (compreso) a ``fine`` (escluso), o fino in fondo."""
    da = testo.index(inizio)
    a = testo.index(fine, da + len(inizio)) if fine else len(testo)
    return testo[da:a]


def _ancore(testo: str) -> set[str]:
    """Le ancore che GitHub crea per i titoli di un documento Markdown."""
    ancore = set()
    for riga in testo.splitlines():
        titolo = re.match(r"#{1,6}\s+(.*)", riga)
        if titolo:
            pulito = re.sub(r"[^\w\- ]", "", titolo.group(1).strip().lower())
            ancore.add(pulito.replace(" ", "-"))
    return ancore


def _senza_numeri_di_test(testo: str) -> None:
    assert not re.search(r"\d+ (test|prove|passi)\b", testo), testo


# ---------------------------------------------------------------------------
# CHANGELOG
# ---------------------------------------------------------------------------

def test_changelog_voce_1_14_0_in_cima():
    testo = _leggi("CHANGELOG.md")
    titoli = re.findall(r"^## .*$", testo, re.M)
    assert VOCE_1_14_0 in titoli
    posto = titoli.index(VOCE_1_14_0)
    assert titoli[posto + 1] == VOCE_1_13_0              # la 1.13.0 resta com'era
    # in cima: sopra la 1.14.0 possono stare solo versioni più recenti, dalla più recente
    versioni = re.findall(r"^## (\d+\.\d+(?:\.\d+)?)\b", testo, re.M)
    assert len(versioni) == len(titoli)                  # ogni voce ha il suo numero
    sopra = [_versione(v) for v in versioni[:posto]]
    assert all(v > (1, 14, 0) for v in sopra) and sopra == sorted(sopra, reverse=True), sopra
    # la versione del programma ha la sua voce (dalla 1.13.0 in poi)
    configurazione = _leggi("app/config.py")
    versione = re.search(r'^APP_VERSION = "([0-9.]+)"$', configurazione, re.M).group(1)
    assert versione in versioni
    assert _versione(versioni[0]) >= _versione(versione)


def test_changelog_voce_1_14_0_con_le_tre_novita():
    testo = _leggi("CHANGELOG.md")
    voce = _tra(testo, VOCE_1_14_0, "\n## ")
    piano = _piano(voce)
    for atteso in (
            # avviso di versione nuova: una volta al giorno, solo il numero, mai da solo
            "Una volta al giorno al massimo",
            "chiede a GitHub soltanto il numero dell'ultima versione pubblicata",
            "«Versione nuova disponibile»", "«Apri la pagina di download»", "«Non ora»",
            "«Salta questa versione»", "non scarica e non installa nulla da solo",
            MENU_AGGIORNAMENTI["it"], "[informativa sulla privacy](PRIVACY.md)",
            # si spegne in Impostazioni; non in Modalità offline né nell'edizione dello Store
            "Il controllo si spegne in Impostazioni", f"«{CASELLA['it']}»", "Modalità offline",
            "nell'edizione del Microsoft Store", f"«{STORE_IT}»",
            # «Segnala un problema»: menu, collegamento accanto ai guasti, pubblica, account
            MENU_SEGNALA["it"], "il collegamento «Segnala un problema»", "e solo a quelli",
            "la versione del programma, l'emittente, l'ISIN di quell'ETF, il testo "
            "dell'avviso e la data", "Mai importi, altri ISIN, nomi di file o percorsi del PC",
            "è pubblica", "serve un account GitHub gratuito",
            # la frase sulla segnalazione pubblica è in cima al testo, fra i commenti
            "come ricorda la frase in cima al testo (la vede solo chi scrive)",
            # il controllo automatico: una volta sola dopo l'apertura; quello del menu sempre
            "parte una sola volta, pochi secondi dopo l'apertura",
            "(quello del menu sì, anche con la casella spenta)",
            # il collegamento: non per i problemi che possono dipendere dal PC
            "non i problemi di collegamento o gli errori che possono dipendere dal PC",
            # sentinella: 2 ETF per emittente automatico, guasto dopo due errori di fila
            "Sentinella settimanale del progetto", "GitHub Actions",
            "prova 2 ETF per ognuno dei nove emittenti con download automatico",
            "riprovato dopo 15 minuti", "due volte di fila", "`sentinella`",
            "le segnalazioni restano come sono",
            "non tocca i dati di nessun utente", *EMITTENTI_AUTOMATICI):
        assert atteso in piano, atteso
    # la frase non sta «in fondo» al testo della segnalazione
    assert "in fondo al testo" not in piano
    # «prima versione pubblica» resta della 1.13.0
    assert not re.search(r"(?i)prima versione pubblica", voce)
    # nessun numero fisso di test; niente rimandi a codice interno o a cartelle di lavoro
    _senza_numeri_di_test(piano)
    for vietato in ("app/", "tools/", "tests/unit", ".py`", "dist/", "dist\\", "CONSEGNA"):
        assert vietato not in voce, vietato


# ---------------------------------------------------------------------------
# Informativa sulla privacy
# ---------------------------------------------------------------------------

def _privacy() -> tuple[str, str, str]:
    testo = _leggi("PRIVACY.md")
    italiano = testo.index("## Informativa sulla privacy")
    return testo, testo[:italiano], testo[italiano:]


def test_privacy_elenca_github_fra_i_siti_contattati():
    _, inglese, italiano = _privacy()
    assert ("| Number of the latest version of the program, at most once a day (not in the "
            "Microsoft Store edition); no ISIN is sent | GitHub (api.github.com) |") in inglese
    assert ("| Numero dell'ultima versione del programma, al massimo una volta al giorno (non "
            "nell'edizione del Microsoft Store); nessun ISIN viene inviato | GitHub "
            "(api.github.com) |") in italiano
    # e fra i momenti in cui il programma si collega
    quando_en = _piano(_tra(inglese, "## When the program connects", "\n## "))
    assert "once a day, to ask GitHub for the number of the latest version" in quando_en
    assert MENU_AGGIORNAMENTI["en"] in quando_en
    # la Modalità offline non è uno stato salvato: conta se è già scelta in quel momento
    assert "not if by then you have already chosen offline mode" in quando_en
    quando_it = _piano(_tra(italiano, "### Quando si collega", "\n### "))
    assert "una volta al giorno, per chiedere a GitHub il numero dell'ultima versione" \
        in quando_it
    assert MENU_AGGIORNAMENTI["it"] in quando_it
    assert "non se in quel momento hai già scelto la Modalità offline" in quando_it


def test_privacy_che_cosa_riceve_github_e_come_spegnerlo():
    testo, inglese, italiano = _privacy()
    inglese, italiano = _piano(inglese), _piano(italiano)
    for atteso in (
            "asks GitHub (`api.github.com`) for the number of the latest published version",
            # che cosa riceve, e che cosa no
            "GitHub receives a normal request", "it sees your IP address and the program's "
            "User-Agent (`ETFPortfolioAnalyzer/<version>`",
            "It receives nothing else: no ISIN, no amounts, no portfolio, no identifier of "
            "you or of your computer.",
            # come spegnerlo; Modalità offline ed edizione dello Store
            f'clear the box "{CASELLA["en"]}"',
            "In offline mode the automatic check does not start",
            # il controllo del menu parte anche in Modalità offline e con la casella spenta
            f"*{MENU_AGGIORNAMENTI['en']}* still checks, even in offline mode and with the box "
            "cleared, because you ask for it",
            "the Microsoft Store edition never checks: there, updates come from the "
            "Microsoft Store", "except GitHub: it does not check for new versions",
            "never downloads or installs anything by itself"):
        assert atteso in inglese, atteso
    for atteso in (
            "chiede a GitHub (`api.github.com`) il numero dell'ultima versione pubblicata",
            "GitHub riceve una normale richiesta", "vede il tuo indirizzo IP e lo User-Agent "
            "del programma (`ETFPortfolioAnalyzer/<versione>`",
            "Non riceve nient'altro: nessun ISIN, nessun importo, nessun portafoglio, nessun "
            "identificativo tuo o del tuo computer.",
            f"togli il segno dalla casella «{CASELLA['it']}»",
            "In Modalità offline il controllo automatico non parte",
            f"*{MENU_AGGIORNAMENTI['it']}* controlla comunque, anche in Modalità offline e con "
            "la casella spenta, perché lo chiedi tu",
            "l'edizione del Microsoft Store non controlla mai: lì gli aggiornamenti arrivano "
            "dal Microsoft Store", "tranne GitHub: non controlla se ci sono versioni nuove",
            "non scarica e non installa mai nulla da solo"):
        assert atteso in italiano, atteso
    # il collegamento al paragrafo nuovo porta a un titolo che esiste, nelle due lingue
    ancore = _ancore(testo)
    for ancora in ("github-new-versions-and-problem-reports",
                   "github-versioni-nuove-e-segnalazioni"):
        assert f"(#{ancora})" in testo and ancora in ancore, ancora


def test_privacy_segnalazione_pubblica_e_sentinella():
    _, inglese, italiano = _privacy()
    inglese, italiano = _piano(inglese), _piano(italiano)
    for atteso in (
            MENU_SEGNALA["en"], "The program sends nothing by itself",
            "you need a GitHub account (free)", "Issues are **public**",
            "the version of the program, the issuer, the ISIN of that ETF, the text of the "
            "warning and the date: never amounts, other ISINs, file names or paths of your PC",
            "Check the text before sending it.", "it becomes public only if you send the report",
            # la sentinella gira sui server di GitHub e non tocca i dati di nessuno
            "runs for the project on GitHub's servers (GitHub Actions)",
            "does not touch anyone's data",
            # problemi di sicurezza: segnalazione privata
            "Security problems go in a private report, not in a public issue"):
        assert atteso in inglese, atteso
    for atteso in (
            MENU_SEGNALA["it"], "Il programma da solo non invia nulla",
            "serve un account GitHub (gratuito)", "Le segnalazioni sono **pubbliche**",
            "la versione del programma, l'emittente, l'ISIN di quell'ETF, il testo "
            "dell'avviso e la data: mai importi, altri ISIN, nomi di file o percorsi del tuo PC",
            "Controlla il testo prima di inviarlo.",
            "diventa pubblico solo se invii la segnalazione",
            "gira per il progetto sui server di GitHub (GitHub Actions)",
            "non tocca i dati di nessuno",
            "I problemi di sicurezza vanno in una segnalazione privata, non in una "
            "segnalazione pubblica"):
        assert atteso in italiano, atteso


# ---------------------------------------------------------------------------
# README
# ---------------------------------------------------------------------------

def test_readme_con_le_tre_novita():
    testo = _leggi("README.md")
    italiano = testo.index("## Italiano")
    sviluppo = testo.index("## Per chi sviluppa")
    inglese_piano = _piano(testo[:italiano])
    italiano_piano = _piano(testo[italiano:sviluppo])
    sviluppo_piano = _piano(testo[sviluppo:])
    for atteso in (
            # non si aggiorna da solo, ma avvisa; Watch resta
            "The program does not update itself, but from version 1.14.0 it tells you when a "
            "new version is out", MENU_AGGIORNAMENTI["en"], "switched off in *Settings*",
            "Watch > Custom > Releases",
            # «Segnala un problema»: il menu apre il modulo vuoto, il collegamento uno già
            # compilato
            MENU_SEGNALA["en"], "opens a new public issue on GitHub with the project's form",
            "the *Report a problem* link", "opens one already filled in", "never amounts",
            "free GitHub account",
            # privacy
            "(`api.github.com`) for the number of the latest version",
            "GitHub receives a normal request", "sends nothing by itself",
            "(the text already written reaches GitHub in the page address, but becomes "
            "public only if you send it)",
            # sentinella, per chi segue il progetto
            "the *sentinel* (GitHub Actions), tries 2 ETFs of each of the nine issuers",
            "twice in a row", "`sentinella`",
            # sicurezza: segnalazione privata
            "a private report, never a public issue or *Report a problem*"):
        assert atteso in inglese_piano, atteso
    for atteso in (
            "Il programma non si aggiorna da solo, ma dalla versione 1.14.0 avvisa quando ne "
            "esce una nuova", MENU_AGGIORNAMENTI["it"], "si spegne in *Impostazioni*",
            "Watch > Custom > Releases",
            MENU_SEGNALA["it"], "apre su GitHub una segnalazione pubblica nuova con il modulo "
            "del progetto", "il collegamento «Segnala un problema»",
            "ne apre una già compilata", "mai gli importi",
            "account GitHub gratuito",
            "(`api.github.com`) il numero dell'ultima versione",
            "GitHub riceve una normale richiesta", "da solo non invia nulla",
            "(il testo già scritto arriva a GitHub nell'indirizzo della pagina, ma diventa "
            "pubblico solo se la invii)",
            "la *sentinella* (GitHub Actions), prova 2 ETF per ognuno dei nove emittenti",
            "due volte di fila", "`sentinella`",
            "una segnalazione privata, mai una segnalazione pubblica né «Segnala un problema»"):
        assert atteso in italiano_piano, atteso
    for atteso in ("### La sentinella settimanale", "`.github/workflows/sentinella.yml`",
                   "`tools/sentinella.py`", "prova 2 ETF", "dopo 15 minuti",
                   "due volte di fila", "`contents: read`", "`issues: write`",
                   "*Actions > Sentinella > Enable workflow*", "`REPOSITORY_GITHUB`",
                   "chi fa una copia derivata del progetto cambia quella riga",
                   # prova non affidabile: corsa rossa, segnalazioni non toccate
                   "Se la prova non è affidabile", "la corsa diventa rossa",
                   "nessuna segnalazione viene aperta, commentata o chiusa",
                   "la corsa resta verde anche se un emittente è guasto",
                   "può essere un falso allarme",
                   # tempi e corsa a mano con tre caselle
                   "il tempo massimo è di 2 ore", "`emittenti`", "`attesa_minuti`",
                   "`segnalazioni`", "in ritardo, anche di qualche ora"):
        assert atteso in sviluppo_piano, atteso
    # le frasi sull'IA identiche, una volta per lingua
    assert inglese_piano.count(FRASE_IA_EN) == 1
    assert italiano_piano.count(FRASE_IA_IT) == 1


# ---------------------------------------------------------------------------
# CONTRIBUTING e SECURITY
# ---------------------------------------------------------------------------

def test_contributing_segnala_un_problema_e_sicurezza_in_privato():
    testo = _leggi("CONTRIBUTING.md")
    italiano = testo.index("## Italiano")
    inglese_piano, italiano_piano = _piano(testo[:italiano]), _piano(testo[italiano:])
    for atteso in (MENU_SEGNALA["en"], "the *Report a problem* link opens a new issue",
                   "free GitHub account", "label `sentinella`", "Issues are public",
                   "do **not** use a public issue or *Report a problem*; send a private "
                   "report, as described in [SECURITY.md](SECURITY.md)"):
        assert atteso in inglese_piano, atteso
    for atteso in (MENU_SEGNALA["it"], "il collegamento «Segnala un problema» apre una "
                   "segnalazione nuova", "account GitHub gratuito", "l'etichetta `sentinella`",
                   "Le segnalazioni sono pubbliche",
                   "**non** usare una segnalazione pubblica né «Segnala un problema»; invia "
                   "una segnalazione privata, come descritto in [SECURITY.md](SECURITY.md)"):
        assert atteso in italiano_piano, atteso


def test_security_segnalazione_privata_e_versione_nuova():
    testo = _leggi("SECURITY.md")
    italiano = testo.index("## Italiano")
    inglese_piano, italiano_piano = _piano(testo[:italiano]), _piano(testo[italiano:])
    for atteso in ("Report a vulnerability", "nor with *Report a problem* in the program: "
                   "it opens a public issue too", "The program does not update itself",
                   MENU_AGGIORNAMENTI["en"], "GitHub, to read the number of the latest version",
                   "only a page of this project on GitHub"):
        assert atteso in inglese_piano, atteso
    for atteso in ("Report a vulnerability", "e nemmeno con «Segnala un problema» nel "
                   "programma: anche quello apre una segnalazione pubblica",
                   "Il programma non si aggiorna da solo", MENU_AGGIORNAMENTI["it"],
                   "GitHub, per leggere il numero dell'ultima versione",
                   "solo una pagina di questo progetto su GitHub"):
        assert atteso in italiano_piano, atteso


# ---------------------------------------------------------------------------
# Come funziona il programma, limiti
# ---------------------------------------------------------------------------

TITOLO_2_21 = ("### 2.21 Avviso di versione nuova, «Segnala un problema» e sentinella "
               "(dalla 1.14.0)")


def test_come_funziona_paragrafo_2_21():
    testo = _leggi("docs/COME_FUNZIONA.md")
    assert TITOLO_2_21 in testo.splitlines()
    # dopo il 2.20, prima del capitolo 3
    assert testo.index("### 2.20 Il nome ImieiETF") < testo.index(TITOLO_2_21) \
        < testo.index("## 3. Le colonne di confronto")
    paragrafo = _piano(_tra(testo, TITOLO_2_21, "\n---"))
    for atteso in (
            # l'indirizzo in un solo punto
            "`REPOSITORY_GITHUB`", "`FCLBAT/ImieiETF`",
            # avviso di versione nuova (D2): come funziona
            "Al massimo una volta al giorno", "`QThreadPool`", "`app/networking/http.py`",
            "RFC 9309", "`tag_name`", "`html_url`", "si confrontano come numeri",
            "non dà alcun avviso", "«Versione nuova disponibile»",
            "«Apri la pagina di download»", "«Non ora»", "«Salta questa versione»",
            "`aggiornamenti/controlla`", "`aggiornamenti/ultimo_controllo`",
            "`aggiornamenti/salta_versione`", f"«{CASELLA['it']}»", f"«{NOTA_CASELLA_IT}»",
            # i pulsanti: «Non ora» e «Salta questa versione» valgono per il controllo
            # automatico; la data si annota quando parte, il menu non la cambia
            "l'avviso torna alla prima apertura del programma in un altro giorno",
            "il controllo automatico non la propone più",
            "annotata quando parte, anche se poi non riesce",
            "il controllo dal menu non la cambia",
            # quando non parte il controllo automatico (la Modalità offline non è salvata)
            "Quando non parte il controllo automatico:", "con la casella spenta",
            "in Modalità offline", "`RITARDO_ALL_AVVIO`",
            "la Modalità offline non è un'impostazione salvata",
            "`in_pacchetto_msix()`", f"«{STORE_IT}»", "senza alcuna richiesta in rete",
            "`--selftest-gui`", "i test automatici, che non usano la rete",
            # il controllo a mano, con la risposta sempre visibile, anche offline
            MENU_AGGIORNAMENTI["it"], "anche se oggi il controllo è già stato fatto",
            "«Stai già usando l'ultima versione (",
            "«Non è stato possibile controllare se c'è una versione nuova. Riprova più "
            "tardi.»", "Il controllo del menu non guarda la casella né la Modalità offline",
            "`ControlloAggiornamenti.dal_menu`",
            # «Segnala un problema» (D3): che cosa contiene la segnalazione precompilata
            MENU_SEGNALA["it"], "`issues/new?template=problema.md`",
            "«Avvisi, dal più grave»", "e solo a quelli", "per i dati soltanto vecchi",
            "per gli errori del programma o del PC", "`_COLLEGAMENTO`", "`_NON_GUASTI`",
            "«: problema con la fonte»",
            "in cima, fra i segni di commento `<!-- -->`",
            "la versione del programma, l'emittente, l'ISIN, il testo dell'avviso e la data",
            f"«{AVVISO_SEGNALAZIONE_IT}»",
            "Mai importi, altri ISIN, nomi di file o percorsi del PC", "`urllib.parse`",
            "Il programma non invia nulla", "account GitHub gratuito",
            # sentinella (D4)
            "`tools/sentinella.py`", "`.github/workflows/sentinella.yml`",
            "prova 2 ETF", "nessun ISIN nuovo", "`tools/live_check.py`",
            "`tools/verifica_end_to_end.py`",
            "dopo 15 minuti", "due volte di fila", "`$GITHUB_STEP_SUMMARY`",
            "l'etichetta `sentinella`", "«Sentinella: »",
            "Mai più di una segnalazione aperta per emittente", "`contents: read`",
            "`issues: write`", "non tocca i dati di nessun utente", "60 giorni",
            "*Actions > Sentinella > Enable workflow*", "può essere un falso allarme",
            # prova non affidabile, tempi e corsa a mano
            "Prova non affidabile.", "nessuna segnalazione viene aperta, commentata o chiusa",
            "la corsa resta verde anche con uno o più emittenti guasti",
            "tempo massimo di 2 ore", "in ritardo, anche di qualche ora", "tre caselle",
            "`segnalazioni`",
            "un guasto che riguarda solo fondi diversi dai due provati",
            "Non prova nemmeno la scelta dell'emittente", *EMITTENTI_AUTOMATICI):
        assert atteso in paragrafo, atteso
    # la frase sulla segnalazione pubblica non sta «in fondo»
    assert "in fondo, la frase" not in paragrafo
    _senza_numeri_di_test(paragrafo)


def test_come_funziona_connessioni_e_indirizzi():
    testo = _leggi("docs/COME_FUNZIONA.md")
    regole = _piano(_tra(testo, "## 5. Regole che il programma si dà", "\n## 6."))
    assert "Dalla 1.14.0 il programma si collega anche a GitHub" in regole
    assert "«Segnala un problema» invece non si collega: apre il browser." in regole
    indirizzi = _tra(testo, "## 6. Gli indirizzi, per intero", "\n## 7.")
    trovato = re.search(r"https://api\.github\.com/repos/([^/\s]+/ImieiETF)/releases/latest",
                        indirizzi)
    assert trovato, "manca l'indirizzo dell'API di GitHub"
    assert trovato.group(1) == "FCLBAT/ImieiETF"             # decisione D1
    # e, quando c'è, coincide con quello del programma (app/config.py)
    nel_programma = re.search(r'^REPOSITORY_GITHUB = "([^"]+)"', _leggi("app/config.py"), re.M)
    if nel_programma:
        assert nel_programma.group(1) == trovato.group(1)
    assert "pagina issues/new del progetto" in indirizzi
    non_fa = _piano(_tra(testo, "## 8. Quello che il programma non fa"))
    assert "Non si aggiorna da solo: dalla 1.14.0 avvisa quando c'è una versione nuova" \
        in non_fa


def test_limitazioni_avvisa_ma_non_si_aggiorna_e_sentinella_con_2_etf():
    testo = _leggi("docs/LIMITAZIONI.md")
    titolo = "## 21-quater. Versioni nuove, «Segnala un problema» e sentinella (dalla 1.14.0)"
    assert titolo in testo.splitlines()
    assert testo.index("## 21-ter.") < testo.index(titolo) < testo.index("## 22.")
    sezione = _piano(_tra(testo, titolo, "\n## "))
    for atteso in ("Il programma avvisa, ma non si aggiorna da solo.",
                   "scaricare e installare la versione nuova resta da fare a mano",
                   MENU_AGGIORNAMENTI["it"], "Nell'edizione del Microsoft Store il programma "
                   "non controlla", "richiede un account GitHub", "pubblica",
                   # il controllo del menu parte anche con la casella spenta e offline
                   "il controllo automatico non parte",
                   "invece controlla lo stesso, perché lo chiedi tu",
                   "La sentinella prova 2 ETF per emittente.",
                   "un guasto di quei fondi lo scopre chi li usa",
                   "fino a sette giorni", "Xtrackers, UBS, WisdomTree, Fidelity",
                   # prova non affidabile: corsa rossa, nessuna segnalazione toccata
                   "la corsa finisce in rosso",
                   "non apre, non commenta e non chiude segnalazioni",
                   "60 giorni senza attività"):
        assert atteso in sezione, atteso
    _senza_numeri_di_test(sezione)
    # anche fra le cose non verificate: le prove simulano GitHub e i siti
    non_verificato = _piano(_tra(testo, "## 22. Cosa NON è stato verificato"))
    assert "simulano le risposte di GitHub e dei siti degli emittenti" in non_verificato
    # i fini riga del documento restano quelli di Windows
    assert b"\r\n" in (RADICE / "docs" / "LIMITAZIONI.md").read_bytes()
    assert re.search(rb"(?<!\r)\n", (RADICE / "docs" / "LIMITAZIONI.md").read_bytes()) is None


# ---------------------------------------------------------------------------
# Note di rilascio
# ---------------------------------------------------------------------------

def test_note_di_rilascio_con_le_novita_e_gli_stessi_segnaposto():
    testo = _leggi("distribuzione/NOTE_RILASCIO.md")
    # il flusso di rilascio sostituisce esattamente questi segnaposto, e si ferma se ne
    # trova un altro: le novità non ne aggiungono
    assert set(re.findall(r"\{([A-Z0-9_]+)\}", testo)) == SEGNAPOSTO_DEL_FLUSSO
    assert not re.findall(r"\{[^{}\s]*[a-z][^{}\s]*\}", testo)
    assert testo.count("\n### English\n") == 1
    italiano, inglese = testo.split("\n### English\n")
    italiano_piano, inglese_piano = _piano(italiano), _piano(inglese)
    novita_it = _piano(_tra(italiano, "### Novità della 1.14.0", "\n### "))
    for atteso in ("**Avviso di versione nuova.**", "chiede a GitHub soltanto il numero "
                   "dell'ultima versione", "non scarica e non installa nulla da solo",
                   MENU_AGGIORNAMENTI["it"], "si spegne in Impostazioni",
                   "**«Segnala un problema».**", "Dal menu Aiuto apre su GitHub una "
                   "segnalazione nuova con il modulo del progetto",
                   "una segnalazione già compilata", "mai importi", "è pubblica",
                   "serve un account GitHub gratuito", "**Sentinella settimanale.**",
                   "prova 2 ETF per ognuno dei nove emittenti", "due volte di fila"):
        assert atteso in novita_it, atteso
    novita_en = _piano(_tra(inglese, "**What's new in 1.14.0**", "**Which file?**"))
    for atteso in ("**New version notice.**", "asks GitHub only for the number of the "
                   "latest version", "never downloads or installs anything by itself",
                   MENU_AGGIORNAMENTI["en"], "switched off in Settings",
                   "**Report a problem.**", "From the Help menu it opens a new GitHub issue "
                   "with the project's form", "an issue already filled in", "never amounts",
                   "it is public",
                   "a free GitHub account is needed", "**Weekly sentinel.**",
                   "tries 2 ETFs of each of the nine issuers", "twice in a row"):
        assert atteso in novita_en, atteso
    # chi aggiorna: il programma avvisa, e Watch resta
    assert "Il programma non si aggiorna da solo, ma dalla versione 1.14.0 avvisa" \
        in italiano_piano
    assert "The program does not update itself, but from version 1.14.0 it tells you" \
        in inglese_piano
    for parte in (italiano_piano, inglese_piano):
        assert "Watch > Custom > Releases" in parte
    assert "a GitHub chiede solo il numero dell'ultima versione" in italiano_piano
    assert "asks GitHub only for the number of the latest version" in inglese_piano
    for parte in (novita_it, novita_en):
        _senza_numeri_di_test(parte)


# ---------------------------------------------------------------------------
# Testi dell'interfaccia scritti come nel programma
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("documento", DOCUMENTI)
def test_i_testi_dell_interfaccia_come_nel_programma(documento):
    """Le voci del menu Aiuto finiscono con «…» (un solo carattere), come nel programma;
    il collegamento negli avvisi non ha i puntini; la casella e la nota hanno il testo
    intero."""
    piano = _piano(_leggi(documento))
    for voce in ("Controlla aggiornamenti", "Check for updates"):
        for trovato in re.finditer(re.escape(voce) + r"(.{0,3})", piano):
            assert trovato.group(1).startswith("…"), (documento, trovato.group(0))
    for voce in ("Segnala un problema", "Report a problem"):
        assert voce + "..." not in piano, (documento, voce)
        # la voce del menu (con i puntini) sta sempre dopo «Aiuto >» o «Help >»
        for trovato in re.finditer(re.escape(voce) + "…", piano):
            prima = piano[max(0, trovato.start() - 8):trovato.start()]
            assert prima.endswith(("Aiuto > ", "Help > ", "*Aiuto > ", "*Help > ")), \
                (documento, prima + trovato.group(0))
    for inizio, intero in (("Controlla una volta al giorno", CASELLA["it"]),
                           ("Check once a day", CASELLA["en"]),
                           ("Il programma chiede a GitHub solo", NOTA_CASELLA_IT)):
        assert piano.count(inizio) == piano.count(intero), (documento, intero)
