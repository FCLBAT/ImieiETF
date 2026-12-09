"""Versione 1.13.0: il nome ImieiETF nelle istruzioni per chi pubblica e nello Store.

Dalla 1.13.0 il programma si chiama ImieiETF. Le cinque schede dello Store hanno lo
stesso nome del prodotto (è un nome proprio: non si traduce), la stessa riga di
copyright e l'indirizzo della licenza nel repository ImieiETF. Nelle istruzioni per
l'autore (distribuzione/FIRMA_E_STORE.md e distribuzione/guida/) il nome è deciso,
non ci sono più passi che aspettano o sostituiscono il nome, c'è una volta sola il
consiglio del controllo gratuito del nome, e il nome tecnico «ETFPortfolioAnalyzer»
compare solo dove serve (cartella dei dati, file vecchi da togliere), spiegato.

Queste istruzioni e i testi dello Store non fanno parte della copia pubblica del
progetto: senza, le prove si saltano.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import re
from pathlib import Path

import pytest

from app.config import APP_VERSION, NOME_PROGRAMMA

RADICE = Path(__file__).resolve().parents[2]
DISTRIBUZIONE = RADICE / "distribuzione"
STORE = DISTRIBUZIONE / "store"
GUIDA = DISTRIBUZIONE / "guida"
INDICE = DISTRIBUZIONE / "FIRMA_E_STORE.md"
LINGUE = ("it", "en", "fr", "de", "es")
NOME = "ImieiETF"
PARTI_DELLA_GUIDA = ("1_github.md", "2_microsoft_store.md", "3_signpath.md",
                     "4_dopo_la_pubblicazione.md")


def _testo(percorso: Path) -> str:
    return percorso.read_text(encoding="utf-8")


def _store_o_salta() -> Path:
    if not STORE.is_dir():
        pytest.skip("distribuzione/store non c'è: i testi dello Store non fanno parte della "
                    "copia pubblica del progetto")
    return STORE


def _istruzioni_o_salta() -> list[Path]:
    """L'indice e le quattro parti della guida per chi pubblica."""
    if not INDICE.is_file() or not GUIDA.is_dir():
        pytest.skip("distribuzione/FIRMA_E_STORE.md o distribuzione/guida non ci sono: le "
                    "istruzioni per l'autore non fanno parte della copia pubblica del progetto")
    return [INDICE] + [GUIDA / nome for nome in PARTI_DELLA_GUIDA]


def _campi(testo: str) -> dict[str, str]:
    """I campi di una scheda: titolo «## ... (Nome del campo in Partner Center)» e,
    sotto, il testo da incollare in un riquadro ```text (come nella prova della 1.12.0)."""
    campi = {}
    for m in re.finditer(
            r"^## [^\n]*\(([^()\n]+)\)[^\n]*\n(?:(?!## )[^\n]*\n)*?```text\n([\s\S]*?)\n```",
            testo, flags=re.M):
        campi[m.group(1)] = m.group(2)
    return campi


def _capitolo(testo: str, titolo: str) -> str:
    """Il testo di un capitolo «### ...» dell'indice, fino al titolo successivo."""
    inizio = testo.index(titolo)
    fine = re.compile(r"^#{2,3} ", re.M).search(testo, inizio + len(titolo))
    return testo[inizio:fine.start() if fine else len(testo)]


# ------------------------------------------------------------------- lo Store
def test_il_nome_del_programma_e_quello_del_codice():
    assert NOME_PROGRAMMA == NOME


@pytest.mark.parametrize("lingua", LINGUE)
def test_le_cinque_schede_hanno_il_nome_imieietf(lingua):
    testo = _testo(_store_o_salta() / f"scheda_{lingua}.md")
    campi = _campi(testo)
    # nome del prodotto uguale in tutte le lingue: è un nome proprio, non si traduce
    assert campi["Product name"] == NOME
    assert campi["Copyright and trademark info"].startswith(
        f"Copyright (c) 2026 the {NOME} authors")
    assert campi["Additional license terms"] == \
        f"https://github.com/<utente>/{NOME}/blob/main/LICENSE"
    # la descrizione presenta il programma con il suo nome
    assert re.search(rf"^{NOME} ", campi["Description"], flags=re.M)
    # le novità e l'intestazione sono quelle della versione del programma
    prima_riga = campi["What's new in this version"].split("\n", 1)[0]
    assert prima_riga in {f"Versione {APP_VERSION}", f"Version {APP_VERSION}",
                          f"Versión {APP_VERSION}"}, prima_riga
    assert f"Testi della versione {APP_VERSION} " in testo
    # i passi che aspettavano un nome ancora da scegliere non ci sono più
    unito = re.sub(r"\s+", " ", testo)
    assert "nome di lavoro" not in unito
    assert "scegli un nome diverso" not in unito


def test_nei_testi_dello_store_nessun_nome_vecchio():
    file = sorted(_store_o_salta().glob("*.md"))
    assert len(file) == len(LINGUE) + 2
    for f in file:
        testo = _testo(f)
        for vecchio in ("ETF Portfolio Analyzer", "ETFPortfolioAnalyzer",
                        "etf-" + "portfolio-analyzer", "I miei ETF"):
            assert vecchio not in testo, (f.name, vecchio)


def test_dati_dell_invio_e_note_con_il_nome_nuovo():
    store = _store_o_salta()
    dati = _testo(store / "dati_dell_invio.md")
    assert f"`{NOME}_<versione>_x64.msix`" in dati
    assert f"`{NOME}_{APP_VERSION}_x64.msix`" in dati
    assert f"{NOME} is released under the MIT License:" in dati
    assert f"Copyright (c) 2026 the {NOME} authors" in dati
    for pagina in ("blob/main/PRIVACY.md", "issues"):
        assert f"https://github.com/<utente>/{NOME}/{pagina}" in dati
    note = _testo(store / "note_per_la_certificazione.md")
    campi = _campi(note)
    for campo in ("Notes for certification", "Restricted capabilities",
                  "Reply to certification"):
        assert campi[campo].startswith(NOME) or f" {NOME} " in campi[campo], campo
    assert f"https://github.com/<utente>/{NOME}" in campi["Notes for certification"]
    assert len(campi["Notes for certification"]) <= 2000 - 60


# ------------------------------------------------------ le istruzioni per l'autore
def test_nelle_istruzioni_nessun_indirizzo_o_file_con_il_nome_vecchio():
    for f in _istruzioni_o_salta():
        testo = _testo(f)
        assert "etf-" + "portfolio-analyzer" not in testo, f.name
        assert "I miei ETF" not in testo, f.name
        # file, pacchetti, identità e cartelle prendono il nome nuovo
        for vecchio in ("ETFPortfolioAnalyzer_", "Prova.ETFPortfolioAnalyzer",
                        "Nome.ETFPortfolioAnalyzer", "ETFPortfolioAnalyzer.iss",
                        "ETFPortfolioAnalyzer.lnk", "dist_cartella/ETFPortfolioAnalyzer",
                        "GitHub\\ETFPortfolioAnalyzer"):
            assert vecchio not in testo, (f.name, vecchio)
        # «ETFPortfolioAnalyzer-» solo per la memoria di PREPARA_REPOSITORY.bat
        assert not re.search(r"ETFPortfolioAnalyzer-(?!repository)", testo), f.name


def test_il_nome_tecnico_compare_solo_spiegato():
    """«ETFPortfolioAnalyzer» resta il nome tecnico (cartella dei dati, registro, memoria
    di PREPARA_REPOSITORY.bat) e il nome del vecchio eseguibile da togliere: ogni file
    che lo scrive spiega che è il nome tecnico di ImieiETF, oppure parla del file vecchio."""
    for f in _istruzioni_o_salta():
        unito = re.sub(r"\s+", " ", _testo(f))
        if "ETFPortfolioAnalyzer" in unito:
            assert "nome tecnico" in unito, f.name
        for m in re.finditer(r"ETFPortfolioAnalyzer\.exe", unito):
            assert "vecchio" in unito[max(0, m.start() - 30):m.start()], (
                f.name, unito[max(0, m.start() - 60):m.end()])
        # il nome con gli spazi compare solo fra virgolette, come nome di prima
        for m in re.finditer(r"(.)ETF Portfolio Analyzer(.)", unito):
            assert m.group(1) == "«" and m.group(2) == "»", (f.name, m.group(0))


def test_nell_indice_il_nome_e_deciso():
    istruzioni = _istruzioni_o_salta()
    indice = _testo(INDICE)
    riga = [r for r in indice.splitlines() if r.startswith("| Il nome del programma |")]
    assert len(riga) == 1
    assert "DECISA" in riga[0] and f"«{NOME}»" in riga[0]
    assert "DA DECIDERE" not in riga[0]
    riepilogo = [r for r in indice.splitlines() if r.startswith("| Nome del programma |")]
    assert len(riepilogo) == 1 and "DECISA" in riepilogo[0] and NOME in riepilogo[0]
    repository = [r for r in indice.splitlines() if r.startswith("| Nome del repository |")]
    assert len(repository) == 1 and f"`{NOME}`" in repository[0]
    capitolo = _capitolo(indice, "### 2.2 Il nome del programma")
    assert capitolo.split("\n\n")[1].startswith(f"**DECISA: «{NOME}».**")
    # niente più passi che aspettano o sostituiscono il nome
    for f in istruzioni:
        testo = re.sub(r"\s+", " ", _testo(f))
        for passo in ("il nome definitivo è", "Se scegli un nome diverso",
                      "hai scelto un nome diverso", "Con il nome di lavoro",
                      "con un nome nuovo te lo indica"):
            assert passo not in testo, (f.name, passo)
    # «nome di lavoro» solo nella frase dell'indice che racconta il nome di prima
    unito = re.sub(r"\s+", " ", indice)
    assert unito.count("nome di lavoro") == 1
    assert "il nome di lavoro usato fino alla versione 1.12.0" in unito
    for f in istruzioni[1:]:
        assert "nome di lavoro" not in re.sub(r"\s+", " ", _testo(f)), f.name


def test_il_consiglio_del_controllo_gratuito_del_nome_c_e_una_volta():
    istruzioni = _istruzioni_o_salta()
    indice = _testo(INDICE)
    # una volta sola in tutte le istruzioni, nel capitolo del nome
    assert sum(_testo(f).count("tmdn.org/tmview") for f in istruzioni) == 1
    capitolo = _capitolo(indice, "### 2.2 Il nome del programma")
    unito = re.sub(r"\s+", " ", capitolo)
    assert "https://www.tmdn.org/tmview" in unito
    for parola in ("TMview", "UIBM", "GitHub", "Microsoft Store", f"«{NOME}»",
                   "assistente", "a pagamento"):
        assert parola in unito, parola
    # gratuito: nessuna consulenza da pagare
    assert "non servono consulenze a pagamento" in unito


def test_intestazioni_con_la_versione_del_programma():
    istruzioni = _istruzioni_o_salta()
    for f in istruzioni[1:]:
        prima_riga = _testo(f).split("\n", 1)[0]
        assert prima_riga.endswith(f"(versione {APP_VERSION})"), (f.name, prima_riga)
    assert f"kit della versione {APP_VERSION}" in re.sub(r"\s+", " ", _testo(INDICE))
    for nome in ("dati_dell_invio.md", "note_per_la_certificazione.md"):
        testo = re.sub(r"\s+", " ", _testo(_store_o_salta() / nome))
        assert f"versione {APP_VERSION}" in testo, nome


def test_cartella_e_repository_con_il_nome_nuovo():
    _istruzioni_o_salta()
    github = _testo(GUIDA / "1_github.md")
    assert f"GitHub\\{NOME}" in github
    assert f"https://github.com/<utente>/{NOME}" in github
    assert f"{NOME}_file_messi_da_parte" in github
    store = _testo(GUIDA / "2_microsoft_store.md")
    assert f"12345Nome.{NOME}" in store
    assert f"{NOME}_{APP_VERSION}_x64.msix" in store
    assert f"{NOME}_Setup_{APP_VERSION}.exe" in store
