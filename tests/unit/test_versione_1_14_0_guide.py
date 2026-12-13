"""1.14.0: avviso di versione nuova, «Segnala un problema» e sentinella, nelle cinque guide.

Ogni guida ha l'intestazione della 1.14.0 e, in cima al riquadro delle novità, la voce della
1.14.0 (sopra quella della 1.13.0). Descrive, con i testi esatti del programma (decisione D5,
uguali ai cataloghi resources/i18n/*.json):

- le due voci nuove del menu Aiuto, «Controlla aggiornamenti…» e «Segnala un problema…»;
- la casella delle Impostazioni «Controlla una volta al giorno se c'è una versione nuova», con la
  sua nota, e che nell'edizione del Microsoft Store non c'è;
- nel capitolo 2 il paragrafo «Versione nuova»: la finestra «Versione nuova disponibile» con i
  suoi tre pulsanti, che il programma non installa nulla da solo, come si aggiorna e come si
  spegne il controllo;
- nel capitolo degli avvisi il collegamento «Segnala un problema» accanto ai guasti delle fonti
  automatiche: che cosa apre, che la segnalazione è pubblica e va controllata, che serve un
  account GitHub, la segnalazione privata per la sicurezza, gli ultimi dati e l'import manuale;
- nel capitolo sulla privacy la richiesta a GitHub: una volta al giorno al massimo, solo il numero
  dell'ultima versione, nessun dato, non nell'edizione del Microsoft Store, e non se pochi secondi
  dopo l'apertura è già stata scelta la Modalità offline (che non è un'impostazione salvata).
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import html
import json
import re
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parents[2]
GUIDE = RADICE / "resources" / "guida"
LINGUE = ("it", "en", "fr", "de", "es")
VERSIONE = "1.14.0"

#: «Versione 1.14.0.» in testa a ogni guida
INTESTAZIONE = {"it": "Versione", "en": "Version", "fr": "Version", "de": "Version",
                "es": "Versión"}
#: l'inizio di ogni voce del riquadro delle novità, seguito dal numero della versione
VOCE = {"it": "Novità della ", "en": "What's new in ", "fr": "Nouveautés de la version ",
        "de": "Neu in Version ", "es": "Novedades de la versión "}
#: la data della 1.14.0, scritta come nelle altre voci di ogni guida
DATA = {"it": "(12/12/2026).", "en": "(12/12/2026).", "fr": "(12/12/2026).",
        "de": "(12.12.2026).", "es": "(12/12/2026)."}
#: la sentinella settimanale del progetto, nella voce della 1.14.0
SENTINELLA = {"it": "sentinella", "en": "sentinel", "fr": "sentinelle", "de": "Wächter",
              "es": "centinela"}
#: il titolo del paragrafo del capitolo 2
PARAGRAFO = {"it": "Versione nuova.", "en": "New version.", "fr": "Nouvelle version.",
             "de": "Neue Version.", "es": "Nueva versión."}
#: il programma non scarica e non installa nulla da solo
NIENTE_DA_SOLO = {"it": "non scarica e non installa nulla",
                  "en": "does not download or install anything",
                  "fr": "ne télécharge et n'installe rien",
                  "de": "lädt nichts selbst herunter und installiert nichts",
                  "es": "no descarga ni instala nada"}
#: la segnalazione è pubblica (in grassetto nella guida)
PUBBLICA = {"it": "pubblica", "en": "public", "fr": "public", "de": "öffentlich",
            "es": "público"}
#: serve un account GitHub
ACCOUNT = {"it": "account GitHub", "en": "GitHub account", "fr": "compte GitHub",
           "de": "GitHub-Konto", "es": "cuenta de GitHub"}
#: una volta al giorno al massimo (capitolo della privacy)
AL_GIORNO = {"it": "Una volta al giorno al massimo", "en": "At most once a day",
             "fr": "Une fois par jour au maximum", "de": "Höchstens einmal am Tag",
             "es": "Una vez al día como máximo"}
#: il controllo automatico parte una sola volta, poco dopo l'apertura: la Modalità offline
#: conta solo se è già scelta in quel momento (non è un'impostazione salvata)
UNA_VOLTA = {"it": "Il controllo automatico parte una sola volta",
             "en": "The automatic check runs only once",
             "fr": "La vérification automatique ne se fait qu'une fois",
             "de": "Die automatische Prüfung läuft nur einmal",
             "es": "La comprobación automática se hace una sola vez"}
SECONDI = {"it": "pochi secondi dopo l'apertura", "en": "a few seconds after the program opens",
           "fr": "quelques secondes après l'ouverture", "de": "wenige Sekunden nach dem Öffnen",
           "es": "unos segundos después de abrir el programa"}

#: D5: i testi esatti dell'interfaccia; la chiave è il testo italiano (come nei cataloghi)
TESTI = {
    "aggiornamenti": {"it": "Controlla aggiornamenti…", "en": "Check for updates…",
                      "fr": "Rechercher des mises à jour…", "de": "Nach Updates suchen…",
                      "es": "Buscar actualizaciones…"},
    "segnala": {"it": "Segnala un problema…", "en": "Report a problem…",
                "fr": "Signaler un problème…", "de": "Problem melden…",
                "es": "Informar de un problema…"},
    "collegamento": {"it": "Segnala un problema", "en": "Report a problem",
                     "fr": "Signaler un problème", "de": "Problem melden",
                     "es": "Informar de un problema"},
    "casella": {"it": "Controlla una volta al giorno se c'è una versione nuova",
                "en": "Check once a day for a new version",
                "fr": "Vérifier une fois par jour s'il existe une nouvelle version",
                "de": "Einmal am Tag nach einer neuen Version suchen",
                "es": "Comprobar una vez al día si hay una versión nueva"},
    "nota": {"it": "Il programma chiede a GitHub solo il numero dell'ultima versione: non invia "
                   "nessun dato.",
             "en": "The program only asks GitHub for the number of the latest version: it sends "
                   "no data.",
             "fr": "Le programme demande seulement à GitHub le numéro de la dernière version : "
                   "il n'envoie aucune donnée.",
             "de": "Das Programm fragt GitHub nur nach der Nummer der neuesten Version: Es "
                   "sendet keine Daten.",
             "es": "El programa solo pregunta a GitHub el número de la última versión: no envía "
                   "ningún dato."},
    "titolo": {"it": "Versione nuova disponibile", "en": "New version available",
               "fr": "Nouvelle version disponible", "de": "Neue Version verfügbar",
               "es": "Nueva versión disponible"},
    "apri": {"it": "Apri la pagina di download", "en": "Open the download page",
             "fr": "Ouvrir la page de téléchargement", "de": "Downloadseite öffnen",
             "es": "Abrir la página de descarga"},
    "non_ora": {"it": "Non ora", "en": "Not now", "fr": "Plus tard", "de": "Nicht jetzt",
                "es": "Ahora no"},
    "salta": {"it": "Salta questa versione", "en": "Skip this version",
              "fr": "Ignorer cette version", "de": "Diese Version überspringen",
              "es": "Omitir esta versión"},
    "gia": {"it": "Stai già usando l'ultima versione ({attuale}).",
            "en": "You are already using the latest version ({attuale}).",
            "fr": "Vous utilisez déjà la dernière version ({attuale}).",
            "de": "Sie verwenden bereits die neueste Version ({attuale}).",
            "es": "Ya estás usando la última versión ({attuale})."},
    "errore": {"it": "Non è stato possibile controllare se c'è una versione nuova. Riprova più "
                     "tardi.",
               "en": "It was not possible to check for a new version. Try again later.",
               "fr": "Impossible de vérifier s'il existe une nouvelle version. Réessayez plus "
                     "tard.",
               "de": "Es konnte nicht geprüft werden, ob eine neue Version verfügbar ist. "
                     "Versuchen Sie es später erneut.",
               "es": "No se ha podido comprobar si hay una versión nueva. Inténtalo más tarde."},
    "store": {"it": "In questa edizione gli aggiornamenti arrivano dal Microsoft Store.",
              "en": "In this edition, updates come from the Microsoft Store.",
              "fr": "Dans cette édition, les mises à jour arrivent par le Microsoft Store.",
              "de": "In dieser Ausgabe kommen Updates über den Microsoft Store.",
              "es": "En esta edición, las actualizaciones llegan desde Microsoft Store."},
    "avviso": {"it": "Prima di inviare controlla il testo: la segnalazione è pubblica.",
               "en": "Check the text before sending: the report is public.",
               "fr": "Vérifiez le texte avant d'envoyer : le signalement est public.",
               "de": "Prüfen Sie den Text vor dem Senden: Die Meldung ist öffentlich.",
               "es": "Revisa el texto antes de enviarlo: el informe es público."},
}


def _spazi(t: str) -> str:
    """Spazi semplici: lo spazio non separabile del francese conta come uno spazio."""
    return re.sub(r"\s+", " ", t.replace("\xa0", " "))


def _pagina(lingua: str) -> str:
    """La guida con le entità sciolte (i tag restano) e gli spazi semplici."""
    nome = "guida.html" if lingua == "it" else f"guida_{lingua}.html"
    return _spazi(html.unescape((GUIDE / nome).read_text(encoding="utf-8")))


def _testo(pezzo: str) -> str:
    """Testo semplice: niente tag, spazi semplici."""
    return _spazi(re.sub(r"<[^>]+>", " ", pezzo)).replace(" .", ".").replace(" ,", ",")


def _t(chiave: str, lingua: str) -> str:
    return _spazi(TESTI[chiave][lingua])


def _catalogo(lingua: str) -> dict:
    return json.loads((RADICE / "resources" / "i18n" / f"{lingua}.json")
                      .read_text(encoding="utf-8"))


def _tradotto(testo: str, lingua: str) -> str:
    """Un testo del programma già presente nei cataloghi, nella lingua della guida."""
    return testo if lingua == "it" else _catalogo(lingua)[testo]


def _menu(chiave: str, lingua: str) -> str:
    """«Aiuto > <voce>» nella lingua della guida."""
    return f"{_tradotto('&Aiuto', lingua).replace('&', '')} > {_t(chiave, lingua)}"


def _numero(versione: str) -> tuple[int, ...]:
    return tuple(int(n) for n in versione.split("."))


def _riquadro_novita(pagina: str) -> str:
    i = pagina.index('<td class="box" bgcolor="#ecfdf5">')
    return pagina[i:pagina.index("</td>", i)]


def _capitolo(pagina: str, ancora: str) -> str:
    i = pagina.index(f'<h2 id="{ancora}">')
    return pagina[i:pagina.index("<h2 ", i + 10)]


def _paragrafi(pezzo: str, tag: str = "p") -> list[str]:
    return re.findall(rf"<{tag}\b.*?</{tag}>", pezzo, re.S)


@pytest.mark.parametrize("lingua", LINGUE)
def test_intestazione_della_1_14_0(lingua):
    pagina = _pagina(lingua)
    assert f'<p class="sotto">{INTESTAZIONE[lingua]} {VERSIONE}. ' in pagina


@pytest.mark.parametrize("lingua", LINGUE)
def test_novita_della_1_14_0_in_cima(lingua):
    from app.config import APP_VERSION
    riquadro = _riquadro_novita(_pagina(lingua))
    versioni = re.findall(re.escape(VOCE[lingua]) + r"(\d+\.\d+\.\d+)", riquadro)
    numeri = [_numero(v) for v in versioni]
    assert numeri == sorted(numeri, reverse=True), versioni          # dalla più recente
    assert versioni.index(VERSIONE) + 1 == versioni.index("1.13.0"), versioni
    if _numero(APP_VERSION) <= _numero(VERSIONE):
        assert versioni[0] == VERSIONE, versioni                      # in cima
    i = riquadro.index(f"<b>{VOCE[lingua]}{VERSIONE} ")
    voce = riquadro[i:riquadro.index(f"<b>{VOCE[lingua]}1.13.0 ")]
    assert voce.startswith(f"<b>{VOCE[lingua]}{VERSIONE} {DATA[lingua]}</b>"), voce[:80]
    testo = _testo(voce)
    for atteso in (_t("titolo", lingua), _menu("aggiornamenti", lingua),
                   _menu("segnala", lingua), _t("collegamento", lingua), "GitHub",
                   SENTINELLA[lingua], _tradotto("Impostazioni", lingua)):
        assert atteso in testo, atteso
    for atteso in ('href="#installazione"', 'href="#avvisi"'):
        assert atteso in voce, atteso


@pytest.mark.parametrize("lingua", LINGUE)
def test_le_due_voci_nuove_del_menu_aiuto(lingua):
    pagina = _pagina(lingua)
    informazioni = f"{_tradotto('&Aiuto', lingua).replace('&', '')} > " \
                   f"{_tradotto('Informazioni sul programma', lingua)}"
    # la finestra principale: la voce della barra dei menu
    voce = next(v for v in _paragrafi(_capitolo(pagina, "finestra"), "li")
                if informazioni in _testo(v))
    testo = _testo(voce)
    for chiave in ("aggiornamenti", "segnala"):
        assert _menu(chiave, lingua) in testo, chiave
    assert 'href="#installazione"' in voce and 'href="#faq"' in voce
    # i pulsanti della barra: le voci del menu Aiuto, elencate
    elenco = next(_testo(p) for p in _paragrafi(_capitolo(pagina, "barra"))
                  if "<i>" + _tradotto("&Aiuto", lingua).replace("&", "") + "</i>" in p)
    for chiave in ("aggiornamenti", "segnala"):
        assert _t(chiave, lingua).rstrip("…").lower() in elenco.lower(), chiave
    # la domanda frequente «Qualcosa non funziona»: la voce del menu e il collegamento
    faq = _testo(_capitolo(pagina, "faq"))
    assert _menu("segnala", lingua) in faq and _t("collegamento", lingua) in faq


@pytest.mark.parametrize("lingua", LINGUE)
def test_casella_delle_impostazioni(lingua):
    capitolo = _capitolo(_pagina(lingua), "impostazioni")
    riga = next(r for r in _paragrafi(capitolo, "tr")
                if r.startswith(f"<tr><td>{_t('casella', lingua)}</td>"))
    testo = _testo(riga)
    for atteso in (_t("nota", lingua), _t("titolo", lingua), _menu("aggiornamenti", lingua),
                   "Microsoft Store"):
        assert atteso in testo, atteso
    assert 'href="#installazione"' in riga


@pytest.mark.parametrize("lingua", LINGUE)
def test_paragrafo_versione_nuova_con_i_tre_pulsanti(lingua):
    capitolo = _capitolo(_pagina(lingua), "installazione")
    i = capitolo.index(f"<p><b>{PARAGRAFO[lingua]}</b>")
    parte = capitolo[i:capitolo.index("<p><b>", i + 10)]
    primo, elenco, dopo = parte.partition("<ul>")[0], *parte.partition("<ul>")[2].split("</ul>")
    assert f"<b>{_t('titolo', lingua)}</b>" in primo and "GitHub" in primo
    pulsanti = [re.match(r"<li><b>([^<]+)</b>", v).group(1) for v in _paragrafi(elenco, "li")]
    assert pulsanti == [_t("apri", lingua), _t("non_ora", lingua), _t("salta", lingua)]
    testo = _testo(dopo)
    gia = _t("gia", lingua).split(" ({attuale})")[0]
    for atteso in (NIENTE_DA_SOLO[lingua], "ImieiETF.exe", _menu("aggiornamenti", lingua), gia,
                   _t("errore", lingua), _tradotto("Modalità offline", lingua),
                   _t("casella", lingua), "Microsoft Store", _t("store", lingua),
                   f"{UNA_VOLTA[lingua]}, {SECONDI[lingua]}"):
        assert atteso in testo, atteso
    for atteso in ('href="#impostazioni"', 'href="#dati"'):
        assert atteso in dopo, atteso
    # dopo i pulsanti un solo paragrafo: come si aggiorna, il controllo subito, come si spegne
    assert len(_paragrafi(dopo)) == 1


@pytest.mark.parametrize("lingua", LINGUE)
def test_segnala_un_problema_accanto_ai_guasti_delle_fonti(lingua):
    capitolo = _capitolo(_pagina(lingua), "avvisi")
    # la sezione dopo la tabella di tutti gli avvisi, fino al titolo seguente
    i = capitolo.index(f"<b>{_t('collegamento', lingua)}</b>")
    inizio = capitolo.rindex("<h3>", 0, i)
    sezione = capitolo[inizio:capitolo.index("<h3>", i)]
    testo = _testo(sezione)
    assert f"<b>{PUBBLICA[lingua]}</b>" in sezione
    # dove compare il collegamento (Dashboard e finestra degli avvisi) e quando non c'è
    for atteso in (_tradotto("Avvisi, dal più grave", lingua),
                   _tradotto("Modalità offline", lingua)):
        assert atteso in testo, atteso
    for atteso in (_t("avviso", lingua), "GitHub", ACCOUNT[lingua], "ISIN", "Security",
                   "Report a vulnerability", _menu("segnala", lingua)):
        assert atteso in testo, atteso
    for atteso in ('href="#import"', 'href="#faq"'):
        assert atteso in sezione, atteso
    # e dal capitolo 9, dove la guida dice che cosa succede se una fonte non funziona
    ripiego = _capitolo(_pagina(lingua), "aggiornare")
    paragrafo = next(p for p in _paragrafi(ripiego)
                     if f"<b>{_t('collegamento', lingua)}</b>" in p)
    assert 'href="#avvisi"' in paragrafo


@pytest.mark.parametrize("lingua", LINGUE)
def test_richiesta_a_github_nel_capitolo_della_privacy(lingua):
    pagina = _pagina(lingua)
    voce = next(v for v in _paragrafi(_capitolo(pagina, "dati"), "li")
                if "<b>GitHub</b>" in v)
    testo = _testo(voce)
    for atteso in (AL_GIORNO[lingua], "ISIN", _tradotto("Modalità offline", lingua),
                   SECONDI[lingua], "Microsoft Store", _t("collegamento", lingua)):
        assert atteso in testo, atteso
    assert 'href="#installazione"' in voce
    # il nome tecnico del programma resta solo nei nomi di file e cartelle
    assert "ETFPortfolioAnalyzer/" not in pagina
    # e fra le cose che il programma fa da solo
    automatico = _capitolo(pagina, "automatico")
    assert any(PARAGRAFO[lingua].rstrip(".") in _testo(v) and 'href="#installazione"' in v
               for v in _paragrafi(automatico, "li"))


@pytest.mark.parametrize("lingua", LINGUE[1:])
def test_testi_della_guida_uguali_ai_cataloghi(lingua):
    """I testi D5 delle guide sono quelli che il programma mostra (resources/i18n)."""
    catalogo = _catalogo(lingua)
    mancanti = [TESTI[k]["it"] for k in TESTI if TESTI[k]["it"] not in catalogo]
    assert not mancanti, mancanti
    for chiave, testi in TESTI.items():
        assert _spazi(catalogo[testi["it"]]) == _spazi(testi[lingua]), chiave
