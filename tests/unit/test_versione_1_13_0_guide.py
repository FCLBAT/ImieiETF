"""1.13.0: il programma si chiama ImieiETF, nelle cinque guide.

Prima si chiamava ETF Portfolio Analyzer. Le guide hanno il nome nuovo nel titolo e
nell'intestazione, i nomi nuovi dei file (ImieiETF.exe, ImieiETF_Setup_<versione>.exe) e
delle icone del menu Start, e nel riquadro delle novità la voce della 1.13.0 (in cima nella
1.13.0, dalla 1.14.0 sotto le voci delle versioni successive): il nome
nuovo, che cosa succede a chi aggiorna (con l'installatore o con la versione portatile) e la
frase sull'aiuto dell'intelligenza artificiale nella finestra Aiuto > Informazioni sul
programma. Il nome vecchio resta solo nella voce che lo racconta.

Il nome TECNICO non cambia (APP_NAME): la cartella dei dati resta
%LOCALAPPDATA%\\ETFPortfolioAnalyzer, e la guida spiega una volta che è il nome con cui il
programma è nato. Il vecchio ETFPortfolioAnalyzer.exe si nomina solo per dire che si può
cancellare.

I nomi dei menu vengono dai cataloghi delle traduzioni (resources/i18n/*.json), come nel
programma.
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

NOME = "ImieiETF"
NOME_VECCHIO = "ETF Portfolio Analyzer"
NOME_TECNICO = "ETFPortfolioAnalyzer"

#: titolo della pagina e intestazione: «<TITOLO> - ImieiETF» e «ImieiETF - <TITOLO>»
TITOLO = {"it": "Guida all'uso", "en": "User guide", "fr": "Guide d'utilisation",
          "de": "Benutzerhandbuch", "es": "Guía de uso"}
#: l'inizio di ogni voce del riquadro delle novità, seguito dal numero della versione
VOCE = {"it": "Novità della ", "en": "What's new in ", "fr": "Nouveautés de la version ",
        "de": "Neu in Version ", "es": "Novedades de la versión "}
#: la data della 1.13.0, scritta come nelle altre voci di ogni guida
DATA = {"it": "(08/12/2026).", "en": "(08/12/2026).", "fr": "(08/12/2026).",
        "de": "(08.12.2026).", "es": "(08/12/2026)."}
#: seconda parte del nome dell'icona della guida (installatore: {#AppNome} - {cm:NomeGuida})
NOME_GUIDA = {"it": "Guida", "en": "Guide", "fr": "Guide", "de": "Handbuch", "es": "Guía"}
#: «nome tecnico», la spiegazione del nome della cartella dei dati
TECNICO = {"it": "nome tecnico", "en": "technical name", "fr": "nom technique",
           "de": "technische", "es": "nombre técnico"}
#: «intelligenza artificiale», per riconoscere la frase sull'IA nelle altre parti
IA = {"it": "intelligenza artificiale", "en": "artificial intelligence",
      "fr": "intelligence artificielle", "de": "künstliche", "es": "inteligencia artificial"}
#: la frase sull'aiuto dell'intelligenza artificiale, parola per parola
FRASI_IA = {
    "it": "Questo programma è sviluppato con l'aiuto di un assistente di intelligenza "
          "artificiale (IA). Ogni versione è provata dall'autore e dai test automatici "
          "prima di essere pubblicata.",
    "en": "This program is developed with the help of an artificial intelligence (AI) "
          "assistant. Every version is tested by the author and by the automated tests "
          "before it is published.",
    "fr": "Ce programme est développé avec l'aide d'un assistant d'intelligence "
          "artificielle (IA). Chaque version est testée par l'auteur et par les tests "
          "automatiques avant d'être publiée.",
    "de": "Dieses Programm wird mithilfe eines Assistenten für künstliche Intelligenz (KI) "
          "entwickelt. Jede Version wird vor der Veröffentlichung vom Autor und durch die "
          "automatischen Tests geprüft.",
    "es": "Este programa se desarrolla con la ayuda de un asistente de inteligencia "
          "artificial (IA). Cada versión es probada por el autor y por las pruebas "
          "automáticas antes de publicarse.",
}


def _pagina(lingua: str) -> str:
    """La guida con le entità sciolte (i tag restano)."""
    nome = "guida.html" if lingua == "it" else f"guida_{lingua}.html"
    return html.unescape((GUIDE / nome).read_text(encoding="utf-8")).replace("\xa0", " ")


def _testo(pezzo: str) -> str:
    """Testo semplice: niente tag, spazi semplici."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", pezzo))


def _menu_informazioni(lingua: str) -> str:
    """«Aiuto > Informazioni sul programma» nella lingua della guida, dai cataloghi."""
    menu, voce = "&Aiuto", "Informazioni sul programma"
    if lingua != "it":
        catalogo = json.loads((RADICE / "resources" / "i18n" / f"{lingua}.json")
                              .read_text(encoding="utf-8"))
        menu, voce = catalogo[menu], catalogo[voce]
    return f"{menu.replace('&', '')} > {voce}"


def _riquadro_novita(pagina: str) -> tuple[int, int]:
    """Inizio e fine del riquadro delle novità, in cima alla guida."""
    i = pagina.index('<td class="box" bgcolor="#ecfdf5">')
    return i, pagina.index("</td>", i)


def _voce(pagina: str, lingua: str, versione: str) -> tuple[int, int]:
    """Inizio e fine della voce di una versione nel riquadro delle novità."""
    inizio, fine = _riquadro_novita(pagina)
    i = pagina.index(VOCE[lingua] + versione + " ", inizio)
    assert i < fine, versione
    dopo = pagina.find("<b>" + VOCE[lingua], i + 10)
    return i, (dopo if 0 < dopo < fine else fine)


def _capitolo(pagina: str, ancora: str) -> str:
    i = pagina.index(f'<h2 id="{ancora}">')
    return pagina[i:pagina.index("<h2 ", i + 10)]


def _paragrafi(pezzo: str, tag: str = "p") -> list[str]:
    return re.findall(rf"<{tag}\b.*?</{tag}>", pezzo, re.S)


@pytest.mark.parametrize("lingua", LINGUE)
def test_nome_nuovo_nel_titolo_e_nell_intestazione(lingua):
    pagina = _pagina(lingua)
    assert re.search(r"<title>([^<]+)</title>", pagina).group(1) == f"{TITOLO[lingua]} - {NOME}"
    assert re.search(r"<h1>([^<]+)</h1>", pagina).group(1) == f"{NOME} - {TITOLO[lingua]}"
    # un nome proprio: sempre attaccato, mai tradotto né scritto «I miei ETF»
    for x in re.finditer(r"(?i)\bi ?miei ?etf", _testo(pagina)):
        assert x.group(0) == NOME, x.group(0)


@pytest.mark.parametrize("lingua", LINGUE)
def test_nome_vecchio_solo_nella_novita_che_lo_racconta(lingua):
    pagina = _pagina(lingua)
    inizio, fine = _voce(pagina, lingua, "1.13.0")
    trovati = [x.start() for x in re.finditer(re.escape(NOME_VECCHIO), pagina)]
    assert len(trovati) == 1 and inizio < trovati[0] < fine, trovati
    assert "etf-" + "portfolio-analyzer" not in pagina.lower()
    assert "ETF Portfolio Analyzer -" not in pagina            # le icone di prima


@pytest.mark.parametrize("lingua", LINGUE)
def test_novita_della_1_13_0(lingua):
    from app.config import APP_VERSION
    pagina = _pagina(lingua)
    inizio, fine = _riquadro_novita(pagina)
    versioni = re.findall(re.escape(VOCE[lingua]) + r"(\d+\.\d+\.\d+)", pagina[inizio:fine])
    numeri = [tuple(int(n) for n in v.split(".")) for v in versioni]
    assert numeri == sorted(numeri, reverse=True), versioni        # dalla più recente
    assert versioni.index("1.13.0") + 1 == versioni.index("1.12.0"), versioni
    # in cima nella 1.13.0; dalla 1.14.0 sopra ci sono solo le voci delle versioni successive,
    # fino a quella in corso
    attuale = tuple(int(n) for n in APP_VERSION.split("."))
    assert all((1, 13, 0) < n <= attuale for n in numeri[:versioni.index("1.13.0")]), versioni
    if APP_VERSION == "1.13.0":
        assert versioni[0] == "1.13.0", versioni                     # in cima
    i, j = _voce(pagina, lingua, "1.13.0")
    voce = pagina[i:j]
    assert voce.startswith(f"{VOCE[lingua]}1.13.0 {DATA[lingua]}"), voce[:80]
    testo = _testo(voce)
    for atteso in (f"<b>{NOME}</b>", 'href="#installazione"', 'href="#licenze"'):
        assert atteso in voce, atteso
    for atteso in (NOME_VECCHIO, f"{NOME}.exe", f"{NOME_TECNICO}.exe",
                   _menu_informazioni(lingua), IA[lingua]):
        assert atteso in testo, atteso


@pytest.mark.parametrize("lingua", LINGUE)
def test_file_e_icone_con_il_nome_nuovo(lingua):
    from app.config import APP_VERSION
    pagina = _pagina(lingua)
    testo = _testo(pagina)
    assert f"{NOME}.exe" in testo
    assert f"{NOME} - {NOME_GUIDA[lingua]}" in testo                # icona della guida
    assert f"%LOCALAPPDATA%\\Programs\\{NOME}" in testo
    assert f"Programs\\{NOME_VECCHIO}" not in testo
    # gli installatori nominati fuori dal riquadro delle novità sono quelli di questa versione
    inizio, fine = _riquadro_novita(pagina)
    fuori = pagina[:inizio] + pagina[fine:]
    assert set(re.findall(rf"{NOME}_Setup_([\d.]+)\.exe", fuori)) == {APP_VERSION}
    assert f"{NOME_TECNICO}_Setup_" not in fuori
    # il nome dell'icona della guida è quello che le dà l'installatore
    iss = (RADICE / "installer" / f"{NOME}.iss").read_text(encoding="utf-8-sig")
    assert f"{lingua}.NomeGuida={NOME_GUIDA[lingua]}" in iss
    assert "{#AppNome} - {cm:NomeGuida}" in iss


@pytest.mark.parametrize("lingua", LINGUE)
def test_cartella_dei_dati_con_il_nome_tecnico(lingua):
    from app.config import APP_NAME
    assert APP_NAME == NOME_TECNICO                                  # non cambia mai
    pagina = _pagina(lingua)
    testo = _testo(pagina)
    for percorso in (f"%LOCALAPPDATA%\\{NOME_TECNICO}", f"LocalCache\\{NOME_TECNICO}",
                     f"HKEY_CURRENT_USER\\Software\\{NOME_TECNICO}"):
        assert percorso in testo, percorso
    # la prima volta che il capitolo 42 nomina la cartella dice che è il nome tecnico
    prima = next(_testo(v) for v in _paragrafi(_capitolo(pagina, "dati"), "li")
                 if f"%LOCALAPPDATA%\\{NOME_TECNICO}" in v)
    assert NOME in prima and TECNICO[lingua] in prima, prima
    # il nome tecnico compare solo così: cartelle e chiave del registro, il vecchio .exe
    # nella novità della 1.13.0 e nel paragrafo sul nome nuovo, l'installatore 1.8.0
    nuova = _voce(pagina, lingua, "1.13.0")
    vecchia = _voce(pagina, lingua, "1.8.0")
    for x in re.finditer(NOME_TECNICO, pagina):
        if pagina[x.start() - 1] == "\\":
            continue
        dopo = pagina[x.end():x.end() + 20]
        if dopo.startswith("_Setup_1.8.0.exe"):
            assert vecchia[0] < x.start() < vecchia[1]
            continue
        assert dopo.startswith(".exe"), pagina[x.start() - 40:x.end() + 20]
        if nuova[0] < x.start() < nuova[1]:
            continue
        paragrafo = pagina[pagina.rindex("<p>", 0, x.start()):pagina.index("</p>", x.end())]
        assert "1.13.0" in paragrafo and f"{NOME}.exe" in paragrafo, paragrafo


@pytest.mark.parametrize("lingua", LINGUE)
def test_chi_aggiorna_dalla_versione_precedente(lingua):
    from app.config import APP_VERSION
    pagina = _pagina(lingua)
    capitolo = _capitolo(pagina, "installazione")
    testo = _testo(capitolo)
    legge = re.findall(r"(\d+\.\d+\.\d+) (?:legge gli stessi|reads the same|lit les mêmes|"
                       r"liest dieselben|lee los mismos) ", testo)
    assert legge == [APP_VERSION]
    assert re.search(rf"(?:Versione|Version|Versión) {re.escape(APP_VERSION)}\.",
                     _testo(pagina))
    # il paragrafo sul nome nuovo: icone, vecchio .exe, cartella dei dati
    paragrafo = next(p for p in _paragrafi(capitolo) if "1.13.0" in p and NOME_TECNICO in p)
    assert 'href="#dati"' in paragrafo
    for atteso in (NOME, f"{NOME}.exe", f"{NOME_TECNICO}.exe", TECNICO[lingua]):
        assert atteso in _testo(paragrafo), atteso
    # il portatile si sostituisce con il file dal nome nuovo
    assert f"{NOME}.exe" in testo


@pytest.mark.parametrize("lingua", LINGUE)
def test_frase_sull_ia_anche_nella_finestra_informazioni(lingua):
    pagina = _pagina(lingua)
    menu = _menu_informazioni(lingua)
    i = pagina.index('<h3 id="licenze">')
    sezione = pagina[i:pagina.index("<h2 ", i)]
    paragrafo = next(_testo(p) for p in _paragrafi(sezione) if FRASI_IA[lingua] in _testo(p))
    assert menu in paragrafo and "1.13.0" in paragrafo, paragrafo
    # la finestra principale: la voce del menu Aiuto dice che cosa mostra la finestra
    voce = next(_testo(v) for v in _paragrafi(_capitolo(pagina, "finestra"), "li")
                if menu in _testo(v))
    assert IA[lingua] in voce, voce
