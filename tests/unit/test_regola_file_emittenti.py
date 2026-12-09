"""La regola di ``tests/conftest.py``: dove mancano i file che ``.gitignore`` tiene fuori
dal repository pubblico, i test che ne hanno bisogno si saltano; tutti gli altri errori
restano errori.

Serve al repository pubblico, che non contiene ``tests/fixtures`` (documenti degli
emittenti, non del programma), i documenti di lavoro in ``docs`` e le istruzioni per
l'autore. Dalla 1.12.0 l'elenco dei file esclusi è letto da ``.gitignore``.

Gli esempi di file «mancanti» sono nomi che non esistono nemmeno sul PC: un file escluso
ma presente sul disco non manca, e l'errore che lo nomina resta un errore.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import unittest
from pathlib import Path
from unittest import mock

from tests.conftest import (FIXTURES, MOTIVO, RADICE, _presente,
                            file_degli_emittenti_presenti, manca_un_file_degli_emittenti)


def _non_trovato(percorso) -> FileNotFoundError:
    return FileNotFoundError(2, "No such file or directory", str(percorso))


class TestRegolaFileEmittenti(unittest.TestCase):
    def test_file_in_tests_fixtures(self):
        self.assertTrue(manca_un_file_degli_emittenti(
            _non_trovato(FIXTURES / "inesistente_holdings.json")))
        self.assertTrue(manca_un_file_degli_emittenti(
            _non_trovato(FIXTURES / "sottocartella" / "file.xlsx")))

    def test_la_cartella_stessa(self):
        # sul PC la cartella c'è: si prova come nel repository pubblico, dove manca
        with mock.patch("tests.conftest._presente", return_value=False):
            self.assertTrue(manca_un_file_degli_emittenti(_non_trovato(FIXTURES)))

    def test_barre_e_maiuscole_diverse(self):
        testo = str(FIXTURES / "ubs.csv").replace("\\", "/")
        self.assertTrue(manca_un_file_degli_emittenti(_non_trovato(testo)))
        if os.name == "nt":                      # su Windows i nomi non distinguono le maiuscole
            self.assertTrue(manca_un_file_degli_emittenti(_non_trovato(testo.upper())))

    def test_documenti_degli_emittenti_in_docs(self):
        docs = RADICE / "docs"
        self.assertTrue(manca_un_file_degli_emittenti(
            _non_trovato(docs / "_factsheet_esempio.pdf")))
        self.assertTrue(manca_un_file_degli_emittenti(
            _non_trovato(docs / "_raw_esempio.json")))

    def test_documenti_di_lavoro_e_istruzioni_per_l_autore(self):
        # dalla 1.12.0 restano sul PC anche questi (.gitignore); nomi che non esistono
        for percorso in (RADICE / "docs" / "CONSEGNA_0_0_0.md",
                         RADICE / "docs" / "LEGGIMI_0_0_0.txt",
                         RADICE / "docs" / "INVENTARIO_INESISTENTE.csv",
                         RADICE / "docs" / "sottocartella" / "rapporto.md",
                         RADICE / "distribuzione" / "guida" / "0_inesistente.md",
                         RADICE / "distribuzione" / "store" / "descrizione.md",
                         RADICE / "dist" / "0.0.0" / "ImieiETF.exe"):
            self.assertTrue(manca_un_file_degli_emittenti(_non_trovato(percorso)),
                            percorso)
        # .gitignore li nomina uno per uno e sul PC ci sono: si prova come nel
        # repository pubblico, dove mancano
        with mock.patch("tests.conftest._presente", return_value=False):
            for percorso in (RADICE / "distribuzione" / "FIRMA_E_STORE.md",
                             RADICE / "distribuzione" / "condizioni_d_uso_emittenti.md",
                             RADICE / "distribuzione" / "guida"):
                self.assertTrue(manca_un_file_degli_emittenti(_non_trovato(percorso)),
                                percorso)

    def test_i_documenti_pubblici_restano_errori(self):
        # i quattro documenti che .gitignore riammette devono esserci sempre
        for nome in ("COME_FUNZIONA.md", "LIMITAZIONI.md", "ROBOTS_REPORT.md",
                     "RISULTATI_TEST.md"):
            percorso = RADICE / "docs" / nome
            self.assertFalse(manca_un_file_degli_emittenti(_non_trovato(percorso)), nome)
            # anche quando il percorso è scritto in mezzo a un messaggio
            for testo in (f"File non leggibile: {percorso}", f"{percorso} non trovato",
                          f"manca {percorso}."):
                self.assertFalse(manca_un_file_degli_emittenti(ValueError(testo)), testo)

    def test_gli_altri_file_restano_errori(self):
        for percorso in (RADICE / "docs",
                         RADICE / "resources" / "guida" / "guida.html",
                         RADICE / "resources" / "i18n" / "en.json",
                         RADICE / "tests" / "unit" / "fixtures_finte.json",
                         RADICE / "distribuzione" / "NOTE_RILASCIO.md",
                         RADICE / "distribuzione" / "msix" / "AppxManifest.xml",
                         RADICE / "README.md",
                         RADICE / "tools" / "prepara_repository.py",
                         RADICE.parent / "tests" / "fixtures" / "fuori_dal_progetto.json",
                         Path("fixtures") / "ishares_holdings.json"):
            self.assertFalse(manca_un_file_degli_emittenti(_non_trovato(percorso)),
                             percorso)

    def test_gli_altri_errori_restano_errori(self):
        for errore in (AssertionError("3 != 4"), ValueError("peso non valido"),
                       AttributeError("'NoneType' object has no attribute 'win'"),
                       FileNotFoundError("senza nome di file"), None):
            self.assertFalse(manca_un_file_degli_emittenti(errore), errore)

    def test_percorso_scritto_solo_nel_messaggio(self):
        errore = ValueError(f"File non leggibile: {FIXTURES / 'vanguard.xlsx'}")
        self.assertTrue(manca_un_file_degli_emittenti(errore))
        errore = AssertionError(f"{RADICE / 'docs' / 'CONSEGNA_0_0_0.md'} non trovato")
        self.assertTrue(manca_un_file_degli_emittenti(errore))

    def test_un_file_escluso_ma_presente_resta_un_errore(self):
        """Un .pyc lasciato in tools/__pycache__ è escluso da .gitignore ma c'è: il test
        che lo scopre deve fallire, non risultare saltato come un file degli emittenti.
        La presenza è simulata, per non scrivere nella cartella del progetto."""
        pyc = (RADICE / "tools" / "__pycache__" / "x.pyc").as_posix()
        errore = AssertionError(f"assert [WindowsPath('{pyc}')] == []")
        with mock.patch("tests.conftest._presente", return_value=True):
            self.assertFalse(manca_un_file_degli_emittenti(errore))
        with mock.patch("tests.conftest._presente", return_value=False):
            self.assertTrue(manca_un_file_degli_emittenti(errore))
        # senza simulare: saltato solo dove il file manca davvero (repository pubblico)
        for percorso in (FIXTURES, RADICE / "distribuzione" / "FIRMA_E_STORE.md"):
            self.assertEqual(manca_un_file_degli_emittenti(_non_trovato(percorso)),
                             not percorso.exists(), percorso)

    def test_presenza_letta_dalla_cartella_del_progetto(self):
        self.assertTrue(_presente("README.md"))
        self.assertTrue(_presente("tests/conftest.py"))
        self.assertFalse(_presente("tests/fixtures/inesistente_holdings.json"))
        self.assertFalse(_presente("docs/CONSEGNA_0_0_0.md"))

    def test_errore_avvolto_in_un_altro(self):
        try:
            try:
                raise _non_trovato(FIXTURES / "spdr.xlsx")
            except FileNotFoundError as causa:
                raise RuntimeError("lettura non riuscita") from causa
        except RuntimeError as errore:
            self.assertTrue(manca_un_file_degli_emittenti(errore))
        try:
            try:
                raise _non_trovato(FIXTURES / "spdr.xlsx")
            except FileNotFoundError:
                raise KeyError("ticker")
        except KeyError as errore:
            self.assertTrue(manca_un_file_degli_emittenti(errore))

    def test_catena_che_torna_su_se_stessa(self):
        a, b = ValueError("a"), ValueError("b")
        a.__cause__, b.__cause__ = b, a
        self.assertFalse(manca_un_file_degli_emittenti(a))

    def test_il_motivo_dice_cosa_e_successo(self):
        self.assertIn("tests/fixtures", MOTIVO)
        self.assertIn(".gitignore", MOTIVO)
        self.assertIn("saltato", MOTIVO)

    def test_presenza_dei_file_letta_dal_disco(self):
        self.assertEqual(file_degli_emittenti_presenti(), FIXTURES.is_dir())

    def test_il_flusso_non_esclude_piu_file_di_test_a_mano(self):
        # la scelta dei test da saltare sta in un posto solo (tests/conftest.py)
        flusso = (RADICE / ".github" / "workflows" / "rilascio.yml").read_text(
            encoding="utf-8")
        self.assertIn("python -m pytest tests/unit", flusso)
        self.assertNotIn("--ignore", flusso)


if __name__ == "__main__":
    unittest.main()
