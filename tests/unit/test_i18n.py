"""Lingua dell'interfaccia (1.9.0): funzioni di traduzione, numeri, date, importi."""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
from datetime import date, datetime

import pytest

from app import i18n
from app.utils.formato import data, data_breve, data_ora, data_ora_breve, importo, numero, \
    percentuale
from app.utils.parsing import parse_importo


@pytest.fixture(autouse=True)
def _italiano_alla_fine():
    yield
    i18n.imposta_lingua("it")


def _finto(lingua: str, catalogo: dict[str, str]) -> None:
    """Lingua con un catalogo di prova (senza leggere i file veri)."""
    i18n.imposta_lingua("it")
    i18n._lingua = lingua
    i18n._catalogo = dict(catalogo)
    i18n._modelli = None
    i18n._memo.clear()


class TestFunzioni:
    def test_italiano_identita(self):
        i18n.imposta_lingua("it")
        assert i18n.tr("Aggiorna dati") == "Aggiorna dati"
        assert i18n.tr("{n} ETF letti", n=3) == "3 ETF letti"
        assert i18n.tr_testo("Stati Uniti") == "Stati Uniti"
        assert i18n.N_("Altri") == "Altri"

    def test_tr_con_valori_e_traduzione_difettosa(self):
        _finto("en", {"{n} ETF letti": "{n} ETFs read", "Peso {p}": "Weight {q}"})
        assert i18n.tr("{n} ETF letti", n=3) == "3 ETFs read"
        # segnaposto sbagliato nella traduzione: meglio l'italiano che un errore
        assert i18n.tr("Peso {p}", p="5%") == "Peso 5%"
        assert i18n.tr("Testo senza traduzione") == "Testo senza traduzione"

    def test_plurali(self):
        _finto("fr", {"{n} titolo": "{n} titre", "{n} titoli": "{n} titres"})
        assert i18n.trn(0, "{n} titolo", "{n} titoli") == "0 titre"
        assert i18n.trn(1, "{n} titolo", "{n} titoli") == "1 titre"
        assert i18n.trn(2, "{n} titolo", "{n} titoli") == "2 titres"
        _finto("en", {"{n} titolo": "{n} holding", "{n} titoli": "{n} holdings"})
        assert i18n.trn(0, "{n} titolo", "{n} titoli") == "0 holdings"
        assert i18n.trn(1, "{n} titolo", "{n} titoli") == "1 holding"

    def test_tr_testo_modelli_frasi_etichette(self):
        _finto("en", {
            "Stati Uniti": "United States", "Dati vecchi.": "Old data.",
            "{n} titoli con peso negativo ({peso})": "{n} holdings with a negative weight ({peso})",
            "Esposizione in {paese}": "Exposure to {paese}", "Paese:": "Country:",
            "Peso dei titoli": "Holdings weight", "Settore": "Sector"})
        assert i18n.tr_testo("3 titoli con peso negativo (-1,20%)") == \
            "3 holdings with a negative weight (-1.20%)"
        assert i18n.tr_testo("Esposizione in Stati Uniti") == "Exposure to United States"
        assert i18n.tr_testo("Dati vecchi. Peso dei titoli") == "Old data. Holdings weight"
        assert i18n.tr_testo("Dati vecchi.\nPeso dei titoli") == "Old data.\nHoldings weight"
        assert i18n.tr_testo("Paese: Stati Uniti") == "Country: United States"
        assert i18n.tr_testo("Settore: Stati Uniti") == "Sector: United States"
        assert i18n.tr_testo("Apple Inc. Common") == "Apple Inc. Common"
        assert i18n.tr_testo(None) == ""
        assert i18n.tr_testo("") == ""

    def test_tr_testo_punteggiatura_e_numeri_in_coda(self):
        _finto("fr", {"Dati vecchi": "Données anciennes", "Usa la cache.": "Utilise le cache.",
                      "Stati Uniti": "États-Unis", "Somma dei pesi {somma}": "Somme des poids {somma}"})
        assert i18n.tr_testo("Dati vecchi; Usa la cache") == "Données anciennes ; Utilise le cache"
        assert i18n.tr_testo("Stati Uniti 62,1%") == "États-Unis 62,1 %"
        assert i18n.tr_testo("Somma dei pesi 90.00%") == "Somme des poids 90,00 %"

    def test_tr_testo_messaggi_vecchi_con_apostrofo(self):
        _finto("en", {"Il dato è vecchio": "The data is old"})
        assert i18n.tr_testo("Il dato e' vecchio") == "The data is old"

    def test_normalizza_e_lingua_iniziale(self, monkeypatch):
        assert i18n.normalizza("fr_FR") == "fr"
        assert i18n.normalizza("de-CH") == "de"
        assert i18n.normalizza("pt-BR") is None
        monkeypatch.setattr(i18n, "lingua_salvata", lambda: "de")
        monkeypatch.setattr(i18n, "lingua_di_sistema", lambda: "fr")
        monkeypatch.setattr(i18n, "usava_versione_precedente", lambda: True)
        monkeypatch.setenv("ETFPA_LINGUA", "es")
        assert i18n.lingua_iniziale() == "es"
        monkeypatch.delenv("ETFPA_LINGUA")
        assert i18n.lingua_iniziale() == "de"
        monkeypatch.setattr(i18n, "lingua_salvata", lambda: None)
        # impostazioni di una versione precedente (solo italiano): si resta in italiano
        assert i18n.lingua_iniziale() == "it"
        monkeypatch.setattr(i18n, "usava_versione_precedente", lambda: False)
        assert i18n.lingua_iniziale() == "fr"
        monkeypatch.setattr(i18n, "lingua_di_sistema", lambda: None)
        assert i18n.lingua_iniziale() == "en"

    def test_primo_avvio_e_aggiornamento_da_una_versione_precedente(self, tmp_path, monkeypatch):
        """Impostazioni vere (file ini nella cartella dati): chi aggiorna dalla 1.8.0 resta in
        italiano anche con Windows in un'altra lingua; un utente nuovo parte nella lingua di
        Windows e la ritrova agli avvii successivi; ETFPA_LINGUA non si salva."""
        from app.gui.impostazioni import qsettings
        monkeypatch.delenv("ETFPA_LINGUA", raising=False)
        monkeypatch.setattr(i18n, "lingua_di_sistema", lambda: "de")
        # 1) versione precedente: c'erano già impostazioni, nessuna lingua
        monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path / "vecchio"))
        qs = qsettings()
        qs.setValue("finestra/geometria", b"x")
        qs.sync()
        assert i18n.inizializza() == "it"
        assert i18n.lingua_salvata() == "it"
        # 2) utente nuovo: lingua di Windows, salvata; poi altre impostazioni
        monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path / "nuovo"))
        assert i18n.inizializza() == "de"
        qs = qsettings()
        qs.setValue("finestra/geometria", b"x")
        qs.sync()
        assert i18n.inizializza() == "de"
        # 3) ETFPA_LINGUA vale per quell'avvio e non cambia la scelta salvata
        monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path / "prova"))
        monkeypatch.setenv("ETFPA_LINGUA", "es")
        assert i18n.inizializza() == "es"
        assert i18n.lingua_salvata() is None

    def test_trc_per_le_parole_con_piu_significati(self):
        i18n.imposta_lingua("it")
        assert i18n.trc("notizia", "Titolo") == "Titolo"
        _finto("en", {"Titolo": "Name", "notizia|Titolo": "Title"})
        assert i18n.tr("Titolo") == "Name"
        assert i18n.trc("notizia", "Titolo") == "Title"
        assert i18n.trc("altro", "Titolo") == "Name"          # senza contesto: la voce comune

    def test_plurale_con_le_forme_italiane_uguali(self):
        i18n.imposta_lingua("it")
        assert i18n.trn(3, "{n} ETF", "{n} ETF") == "3 ETF"
        _finto("en", {"{n} ETF": "{n} ETF", "plurale|{n} ETF": "{n} ETFs"})
        assert i18n.trn(1, "{n} ETF", "{n} ETF") == "1 ETF"
        assert i18n.trn(3, "{n} ETF", "{n} ETF") == "3 ETFs"

    def test_etichetta_in_minuscolo_dentro_una_frase(self):
        _finto("en", {"Fisica": "Physical", "Metodo ({replica}).": "Method ({replica})."})
        assert i18n.tr_testo("Metodo (fisica).") == "Method (physical)."
        assert i18n.minuscola_iniziale("ETF a swap") == "ETF a swap"
        _finto("de", {"Fisica": "Physisch"})
        assert i18n.tr_testo("fisica") == "Physisch"
        assert i18n.minuscola_iniziale("Trägerportfolio") == "Trägerportfolio"

    def test_lingua_non_valida_vuol_dire_italiano(self):
        assert i18n.imposta_lingua("xx") == "it"
        assert i18n.lingua() == "it"


class TestFormati:
    @pytest.mark.parametrize("lingua, n, p, d, dob", [
        ("it", "1.234,50", "28,44%", "06/12/2026", "06/12 14:05"),
        ("en", "1,234.50", "28.44%", "06/12/2026", "06/12 14:05"),
        ("fr", "1 234,50", "28,44 %", "06/12/2026", "06/12 14:05"),
        ("de", "1.234,50", "28,44 %", "06.12.2026", "06.12. 14:05"),
        ("es", "1.234,50", "28,44 %", "06/12/2026", "06/12 14:05"),
    ])
    def test_numeri_e_date(self, lingua, n, p, d, dob):
        _finto(lingua, {"x": "y"})
        assert numero(1234.5) == n
        assert percentuale(28.441) == p
        assert importo(1234.5) == n + " EUR"
        assert data(date(2026, 12, 6)) == d
        assert data_ora(datetime(2026, 12, 6, 14, 5)) == d + " 14:05"
        assert data_ora_breve(datetime(2026, 12, 6, 14, 5)) == dob
        assert data_breve(date(2026, 12, 6)) == dob.split()[0]
        assert data(None, "n.d.") == "n.d."
        assert numero(-0.001) == "0,00".replace(",", "." if lingua == "en" else ",")

    def test_importi_in_italiano(self):
        i18n.imposta_lingua("it")
        assert parse_importo("25.000") == (25000.0, None)
        assert parse_importo("1,234.56") == (1234.56, None)
        assert parse_importo("25,5") == (25.5, None)
        v, err = parse_importo("25,000")
        assert v is None and "25.000 euro o 25 euro?" in err

    def test_importi_in_inglese(self):
        _finto("en", {"x": "y"})
        assert parse_importo("25,000") == (25000.0, None)
        assert parse_importo("25,000.50") == (25000.5, None)
        assert parse_importo("1.234,56") == (1234.56, None)
        assert parse_importo("25.5") == (25.5, None)
        assert parse_importo("1.234.567") == (1234567.0, None)
        v, err = parse_importo("25.000")
        assert v is None and "25,000 euro o 25 euro?" in err

    def test_importi_in_francese_con_spazi(self):
        _finto("fr", {"x": "y"})
        assert parse_importo("25 000,50") == (25000.5, None)
        assert parse_importo("25 000") == (25000.0, None)
