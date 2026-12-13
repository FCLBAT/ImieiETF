"""Versione 1.14.0: le istruzioni per l'autore e i testi dello Store.

La 1.14.0 aggiunge tre cose: l'avviso di versione nuova (solo nell'edizione di GitHub:
in quella dello Store gli aggiornamenti arrivano dallo Store), «Segnala un problema»
(menu Aiuto e collegamento accanto agli avvisi di guasto di una fonte) e la sentinella
settimanale su GitHub Actions. Qui si controlla che:

* le cinque schede dello Store abbiano le novità della 1.14.0 nella lingua giusta, con
  «Segnala un problema» e senza l'avviso di versione nuova, che nello Store non c'è,
  entro i limiti di Partner Center (in francese con gli spazi non separabili);
* i dati dell'invio e le note per chi certifica dicano che l'edizione dello Store non
  contatta GitHub da sola e che «Segnala un problema» apre soltanto il browser;
* la parte 4 della guida spieghi la sentinella (che cos'è, dove si vede, che cosa
  arriva, che cosa fare, come avviarla a mano, come riaccenderla dopo 60 giorni) e le
  segnalazioni fatte con «Segnala un problema», e la parte 1 nomini i due flussi;
* l'indice e la tabella delle condizioni d'uso parlino della sentinella e di GitHub,
  senza cambiare la decisione C sulle condizioni d'uso dei siti.

Le intestazioni si confrontano con la 1.14.0 come minimo: restano vere anche con le
versioni successive. Le novità della 1.14.0 si controllano finché le schede sono quelle
della 1.14.0; quando una versione successiva le riscrive, la prova si salta.

Queste istruzioni e i testi dello Store non fanno parte della copia pubblica del
progetto: senza, le prove si saltano.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import re
from pathlib import Path

import pytest

from app.config import APP_VERSION

RADICE = Path(__file__).resolve().parents[2]
DISTRIBUZIONE = RADICE / "distribuzione"
STORE = DISTRIBUZIONE / "store"
GUIDA = DISTRIBUZIONE / "guida"
INDICE = DISTRIBUZIONE / "FIRMA_E_STORE.md"
CONDIZIONI = DISTRIBUZIONE / "condizioni_d_uso_emittenti.md"
LINGUE = ("it", "en", "fr", "de", "es")
PARTI_DELLA_GUIDA = ("1_github.md", "2_microsoft_store.md", "3_signpath.md",
                     "4_dopo_la_pubblicazione.md")
VERSIONE = (1, 14, 0)
NB = " "                       # spazio non separabile del francese

#: testi esatti dell'interfaccia (decisioni comuni della 1.14.0, D5)
SEGNALA = {"it": "Segnala un problema", "en": "Report a problem",
           "fr": "Signaler un problème", "de": "Problem melden",
           "es": "Informar de un problema"}
MENU_AIUTO = {"it": "Aiuto", "en": "Help", "fr": "Aide", "de": "Hilfe", "es": "Ayuda"}
AVVISO_PUBBLICA = {
    "it": "Prima di inviare controlla il testo: la segnalazione è pubblica.",
    "en": "Check the text before sending: the report is public.",
    "fr": f"Vérifiez le texte avant d'envoyer{NB}: le signalement est public.",
    "de": "Prüfen Sie den Text vor dem Senden: Die Meldung ist öffentlich.",
    "es": "Revisa el texto antes de enviarlo: el informe es público.",
}
#: i testi dell'avviso di versione nuova (D5), che nell'edizione dello Store non c'è
AVVISO_VERSIONE = {
    "it": ("Controlla aggiornamenti", "Versione nuova disponibile",
           "Controlla una volta al giorno", "Apri la pagina di download",
           "Salta questa versione"),
    "en": ("Check for updates", "New version available", "Check once a day",
           "Open the download page", "Skip this version"),
    "fr": ("Rechercher des mises à jour", "Nouvelle version disponible",
           "Vérifier une fois par jour", "Ouvrir la page de téléchargement",
           "Ignorer cette version"),
    "de": ("Nach Updates suchen", "Neue Version verfügbar",
           "Einmal am Tag nach einer neuen Version", "Downloadseite öffnen",
           "Diese Version überspringen"),
    "es": ("Buscar actualizaciones", "Nueva versión disponible",
           "Comprobar una vez al día", "Abrir la página de descarga",
           "Omitir esta versión"),
}
#: la seconda novità: il controllo settimanale delle fonti, detto nella lingua della scheda
OGNI_SETTIMANA = {"it": "ogni settimana", "en": "every week", "fr": "chaque semaine",
                  "de": "jede Woche", "es": "cada semana"}
PAROLA_VERSIONE = {"it": "Versione", "en": "Version", "fr": "Version", "de": "Version",
                   "es": "Versión"}
EMITTENTI_AUTOMATICI = ("iShares", "Amundi", "SPDR", "HSBC", "Vanguard", "J.P. Morgan",
                        "Franklin Templeton", "VanEck", "Invesco")


# --------------------------------------------------------------------- aiuti
def _testo(percorso: Path) -> str:
    return percorso.read_text(encoding="utf-8")


def _piano(testo: str) -> str:
    """Il testo su una riga sola: le frasi si cercano anche se vanno a capo."""
    return re.sub(r"\s+", " ", testo)


def _versione(testo: str) -> tuple[int, ...]:
    return tuple(int(p) for p in testo.split("."))


def _store_o_salta() -> Path:
    if not STORE.is_dir():
        pytest.skip("distribuzione/store non c'è: i testi dello Store non fanno parte della "
                    "copia pubblica del progetto")
    return STORE


def _istruzioni_o_salta() -> None:
    if not INDICE.is_file() or not GUIDA.is_dir() or not CONDIZIONI.is_file():
        pytest.skip("le istruzioni per l'autore (distribuzione/FIRMA_E_STORE.md, "
                    "distribuzione/guida, distribuzione/condizioni_d_uso_emittenti.md) non "
                    "fanno parte della copia pubblica del progetto")


def _campi(testo: str) -> dict[str, str]:
    """I campi di una scheda: titolo «## ... (Nome del campo in Partner Center)» e,
    sotto, il testo da incollare in un riquadro ```text (come nelle prove precedenti)."""
    campi = {}
    for m in re.finditer(
            r"^## [^\n]*\(([^()\n]+)\)[^\n]*\n(?:(?!## )[^\n]*\n)*?```text\n([\s\S]*?)\n```",
            testo, flags=re.M):
        campi[m.group(1)] = m.group(2)
    return campi


def _sezione(testo: str, titolo: str) -> str:
    """Il testo di una sezione «### <numero> <titolo>», fino al titolo successivo."""
    m = re.search(rf"^### [\d.]+ {re.escape(titolo)}\n", testo, flags=re.M)
    assert m, f"sezione «{titolo}» non trovata"
    fine = re.compile(r"^#{2,3} ", re.M).search(testo, m.end())
    return testo[m.start():fine.start() if fine else len(testo)]


def _capitolo(testo: str, titolo: str) -> str:
    """Il testo di un capitolo «## ...» dell'indice, fino al capitolo successivo."""
    inizio = testo.index(titolo)
    fine = re.compile(r"^## ", re.M).search(testo, inizio + len(titolo))
    return testo[inizio:fine.start() if fine else len(testo)]


def _novita(lingua: str) -> tuple[tuple[int, ...], str]:
    """La versione scritta in testa a «What's new» e il testo del campo."""
    campo = _campi(_testo(_store_o_salta() / f"scheda_{lingua}.md"))[
        "What's new in this version"]
    prima_riga = campo.split("\n", 1)[0]
    m = re.fullmatch(rf"{PAROLA_VERSIONE[lingua]} (\d+\.\d+\.\d+)", prima_riga)
    assert m, (lingua, prima_riga)
    return _versione(m.group(1)), campo


# ------------------------------------------------------------------- lo Store
def test_la_versione_del_programma_e_almeno_la_1_14_0():
    assert _versione(APP_VERSION) >= VERSIONE


@pytest.mark.parametrize("lingua", LINGUE)
def test_intestazioni_delle_schede_dalla_1_14_0(lingua):
    testo = _testo(_store_o_salta() / f"scheda_{lingua}.md")
    m = re.search(r"^Testi della versione (\d+\.\d+\.\d+) ", testo, flags=re.M)
    assert m and _versione(m.group(1)) >= VERSIONE, lingua
    versione, _campo = _novita(lingua)
    assert versione >= VERSIONE
    # la scheda nomina anche la prova di questa versione
    assert "tests/unit/test_versione_1_14_0_store.py" in testo


@pytest.mark.parametrize("lingua", LINGUE)
def test_novita_della_1_14_0_nella_lingua_della_scheda(lingua):
    versione, campo = _novita(lingua)
    if versione > VERSIONE:
        pytest.skip("le novità sono già quelle di una versione successiva")
    assert versione == VERSIONE
    righe = campo.split("\n")
    assert len(righe) == 3 and all(r.startswith("- ") for r in righe[1:]), righe
    # «Segnala un problema»: menu Aiuto e collegamento negli avvisi, nella lingua giusta
    assert SEGNALA[lingua] in righe[1]
    assert MENU_AIUTO[lingua] in righe[1]
    assert AVVISO_PUBBLICA[lingua] in righe[1]
    assert "GitHub" in righe[1]                 # serve un account GitHub gratuito
    for altra in LINGUE:
        if altra != lingua:
            assert SEGNALA[altra] not in campo, (lingua, altra)
    # più affidabilità: il progetto controlla ogni settimana le fonti degli emittenti
    assert OGNI_SETTIMANA[lingua].lower() in righe[2].lower()
    # nell'edizione dello Store l'avviso di versione nuova non c'è: non se ne parla
    for testo_avviso in AVVISO_VERSIONE[lingua]:
        assert testo_avviso.lower() not in campo.lower(), (lingua, testo_avviso)
    # niente delle novità della 1.13.0
    assert "ImieiETF" not in campo


@pytest.mark.parametrize("lingua", LINGUE)
def test_novita_entro_i_limiti_di_partner_center(lingua):
    _versione_scheda, campo = _novita(lingua)
    assert 0 < len(campo) <= 1500, len(campo)
    assert not re.search(r"https?://|www\.|<[a-z/]", campo)
    if lingua == "fr":
        # spazio non separabile davanti a : ; ? ! e dentro « »
        assert not re.search(r" [:;?!»]|« ", campo)
        assert f"{NB}:" in campo and f"«{NB}" in campo and f"{NB}»" in campo


def test_dati_dell_invio_sull_edizione_dello_store():
    testo = _testo(_store_o_salta() / "dati_dell_invio.md")
    m = re.match(r"# [^\n]*\(versione (\d+\.\d+\.\d+)\)\n", testo)
    assert m and _versione(m.group(1)) >= VERSIONE
    piano = _piano(testo)
    for frase in ("Non contatta GitHub da sola",
                  "gli aggiornamenti arrivano dallo Store",
                  "«Aiuto» > «Segnala un problema…»",
                  "aprono soltanto il browser"):
        assert frase in piano, frase


def test_note_per_la_certificazione_sull_edizione_dello_store():
    testo = _testo(_store_o_salta() / "note_per_la_certificazione.md")
    m = re.search(r"versione (\d+\.\d+\.\d+)", _piano(testo))
    assert m and _versione(m.group(1)) >= VERSIONE
    note = _campi(testo)["Notes for certification"]
    assert len(note) <= 2000 - 60          # margine per il nome utente di GitHub e la data
    for frase in ("Never contacts GitHub by itself", "updates come from the Store",
                  'Help > "Report a problem…" only opens the browser'):
        assert frase in note, frase
    # le parti che le prove della 1.12.0 e della 1.13.0 chiedono restano
    for parola in ("runFullTrust", "robots.txt", "Add ETF", "Update data"):
        assert parola in note


# ------------------------------------------------------ le istruzioni per l'autore
def test_intestazioni_delle_istruzioni_dalla_1_14_0():
    _istruzioni_o_salta()
    for nome in PARTI_DELLA_GUIDA:
        prima_riga = _testo(GUIDA / nome).split("\n", 1)[0]
        m = re.search(r"\(versione (\d+\.\d+\.\d+)\)$", prima_riga)
        assert m and _versione(m.group(1)) >= VERSIONE, (nome, prima_riga)
    m = re.search(r"kit della versione (\d+\.\d+\.\d+)", _piano(_testo(INDICE)))
    assert m and _versione(m.group(1)) >= VERSIONE


def test_parte_4_la_sentinella_settimanale():
    _istruzioni_o_salta()
    sezione = _piano(_sezione(_testo(GUIDA / "4_dopo_la_pubblicazione.md"),
                              "La sentinella settimanale"))
    # che cos'è: ogni lunedì, 2 ETF per emittente automatico, sulle macchine di GitHub, gratis
    for frase in ("«Sentinella»", "lunedì", "2 ETF", "9 emittenti",
                  "sulle macchine di GitHub", "gratuita", "Non serve configurare nulla"):
        assert frase in sezione, frase
    for emittente in EMITTENTI_AUTOMATICI:
        assert emittente in sezione, emittente
    # dove si vede, che cosa arriva
    for frase in ("«Actions», poi a sinistra «Sentinella»", "riepilogo",
                  "«Sentinella: <emittente>»", "l'etichetta `sentinella`", "mail",
                  "perché segui il repository"):
        assert frase in sezione, frase
    # che cosa fare: all'assistente, non chiuderla a mano, falso allarme dagli Stati Uniti
    for frase in ("all'assistente", "Non chiudere la segnalazione a mano",
                  "Si chiude da sola", "Stati Uniti", "falso allarme", "«Close issue»"):
        assert frase in sezione, frase
    # la segnalazione ricorda il falso allarme; la corsa verde con un emittente guasto
    for frase in ("un promemoria: se nel programma, sul tuo PC, lo stesso ETF si aggiorna "
                  "senza problemi, può essere un falso allarme",
                  "la spunta dice che la prova è stata fatta ed è affidabile"):
        assert frase in sezione, frase
    # la corsa rossa: prova non affidabile, segnalazioni non toccate; due lunedì di fila
    # all'assistente
    for frase in ("«Se la corsa del lunedì è rossa»", "Se la corsa del lunedì è rossa",
                  "nessuna segnalazione è stata aperta, commentata o chiusa",
                  "Se succede due lunedì di fila", "passalo all'assistente"):
        assert frase in sezione, frase
    # come avviarla a mano: Run workflow dal ramo main, tre caselle, tempi
    for frase in ("«Run workflow»", "«Branch: main»", "tre caselle",
                  "senza la spunta è una prova veloce che non le tocca",
                  "GitHub la ferma comunque dopo due ore"):
        assert frase in sezione, frase
    # dopo 60 giorni senza attività GitHub la spegne: si riaccende con Enable workflow
    for frase in ("60 giorni", "«Enable workflow»"):
        assert frase in sezione, frase
    # nessun codice ISIN nelle istruzioni della sentinella
    assert not re.search(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b", sezione)


def test_parte_4_le_segnalazioni_fatte_con_segnala_un_problema():
    _istruzioni_o_salta()
    sezione = _sezione(_testo(GUIDA / "4_dopo_la_pubblicazione.md"),
                       "Le segnalazioni fatte con «Segnala un problema»")
    piano = _piano(sezione)
    for frase in ("«Aiuto» > «Segnala un problema…»",
                  "«<emittente> <ISIN>: problema con la fonte»",
                  "«Prima di inviare controlla il testo: la segnalazione è pubblica.»",
                  "account GitHub gratuito", "sezione 4.3", "all'assistente",
                  "Rispondi alla persona"):
        assert frase in piano, frase
    # due risposte pronte, in italiano e in inglese
    assert len(re.findall(r"^```text\n", sezione, flags=re.M)) == 2
    assert not re.search(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b", sezione)


def test_parte_4_come_l_edizione_di_github_avvisa_delle_versioni_nuove():
    _istruzioni_o_salta()
    testo = _testo(GUIDA / "4_dopo_la_pubblicazione.md")
    sezione = _piano(_sezione(testo, "Come stanno le cose"))
    for frase in ("«Controlla una volta al giorno se c'è una versione nuova»",
                  "«Aiuto» > «Controlla aggiornamenti…»",
                  "«In questa edizione gli aggiornamenti arrivano dal Microsoft Store.»",
                  "«Versione nuova disponibile»", "Modalità offline", "`PRIVACY.md`",
                  # una sola volta dopo l'apertura; la Modalità offline non resta salvata;
                  # il menu controlla anche con la casella spenta o in Modalità offline
                  "parte una sola volta, pochi secondi dopo l'apertura",
                  "che non resta salvata da una volta all'altra",
                  "anche con la casella spenta o in Modalità offline"):
        assert frase in sezione, frase
    # la frase di prima non è più vera
    assert "Il programma non controlla se esiste una versione nuova" not in _piano(testo)
    # l'avviso arriva alla prima apertura dopo la pubblicazione, non «entro un giorno»
    # (anche nei riquadri «Attenzione», che sono citazioni: senza i «>» a inizio riga)
    senza_citazioni = _piano(re.sub(r"(?m)^> ?", "", testo))
    assert "alla prima apertura del programma dopo la pubblicazione" in senza_citazioni
    assert "entro un giorno" not in senza_citazioni


def test_parte_1_i_due_flussi():
    _istruzioni_o_salta()
    piano = _piano(_testo(GUIDA / "1_github.md"))
    assert "le voci «Rilascio» e «Sentinella»" in piano
    assert "Non va avviata durante la pubblicazione" in piano
    assert "parte da sola il lunedì" in piano
    # quanto dura la corsa, e che può aprire segnalazioni
    assert ("può aprire segnalazioni «Sentinella: …» e dura da qualche minuto a circa "
            "mezz'ora, al massimo due ore") in piano


def test_indice_la_sentinella_dopo_la_pubblicazione_e_nei_costi():
    _istruzioni_o_salta()
    indice = _testo(INDICE)
    costi = _capitolo(indice, "## 6. Costi")
    riga = [r for r in costi.splitlines() if r.startswith("| La sentinella settimanale")]
    assert len(riga) == 1 and "| Zero" in riga[0] and "repository pubblici" in riga[0]
    ordine = _piano(_capitolo(indice, "## 5. L'ordine dei lavori"))
    assert "«Sentinella: <emittente>»" in ordine
    assert "`.github/workflows/sentinella.yml`" in indice


def test_la_decisione_c_resta():
    _istruzioni_o_salta()
    indice = _testo(INDICE)
    riga = [r for r in indice.splitlines()
            if r.startswith("| Le condizioni d'uso dei siti degli emittenti |")]
    assert len(riga) == 1 and "DECISA: C" in riga[0]
    capitolo = indice.index("### 2.11 Le condizioni d'uso dei siti degli emittenti")
    assert "**DECISA il 12/12/2026: C, accettare il rischio.**" in indice[capitolo:capitolo + 400]
    condizioni = _piano(_testo(CONDIZIONI))
    assert "L'autore ha scelto la C il 12/12/2026" in condizioni
    for scelta in ("**A. Prudente (la proposta).**", "**B. Intermedia.**",
                   "**C. Accettare il rischio.**"):
        assert scelta in condizioni, scelta


def test_condizioni_d_uso_github_e_sentinella():
    _istruzioni_o_salta()
    testo = _testo(CONDIZIONI)
    github = _piano(_sezione(testo, "GitHub, per l'avviso di versione nuova (dalla 1.14.0)"))
    for frase in ("api.github.com", "robots.txt", "RFC 9309", "nessun divieto",
                  "al massimo una volta al giorno", "Nessun ISIN",
                  # il controllo del menu parte anche con il controllo spento o offline
                  "anche con il controllo spento o in Modalità offline"):
        assert frase in github, frase
    sentinella = _piano(_sezione(testo, "La sentinella del progetto (dalla 1.14.0)"))
    for frase in ("una volta a settimana", "2 ETF", "9 emittenti automatici",
                  "circa 18 prove", "robots.txt rispettato", "sulle macchine di GitHub",
                  "decisione C"):
        assert frase in sentinella, frase
    tabella = _piano(_sezione(testo, "GitHub e la sentinella del progetto (dalla 1.14.0)"))
    assert "60 richieste all'ora" in tabella and "Basso" in tabella
    # robots.txt e API: due richieste al giorno al massimo; il robots.txt è stato letto
    # (il riquadro «Da verificare» è una citazione: senza i segni «>» a inizio riga)
    assert "due richieste al giorno al massimo (robots.txt, una volta per sessione, e API)" \
        in tabella
    riquadro = _piano(re.sub(r"(?m)^> ?", "", _sezione(
        testo, "GitHub e la sentinella del progetto (dalla 1.14.0)")))
    assert ("Il robots.txt di api.github.com è stato letto il 12/12/2026 "
            "(`docs/ROBOTS_REPORT.md`: 404, nessun divieto)") in riquadro


def test_nessun_dato_del_pc_nei_file_toccati():
    _istruzioni_o_salta()
    file = [INDICE, CONDIZIONI, *(GUIDA / nome for nome in PARTI_DELLA_GUIDA),
            *sorted(_store_o_salta().glob("*.md"))]
    for f in file:
        testo = _testo(f)
        assert not re.search(r"[A-Za-z]:\\Users\\", testo), f.name
        # ammessi solo gli indirizzi che non sono di una persona (come nel controllo del kit)
        assert not re.search(
            r"[\w.+-]+@(?!(?:signpath\.org|signpath\.io|users\.noreply\.github\.com"
            r"|example\.com|example\.org)\b)[\w-]+\.[\w.]+", testo), f.name
