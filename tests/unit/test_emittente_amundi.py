"""Lettura del report mensile Amundi, su un documento vero.

Fixture: `tests/fixtures/amundi_report_mensile_LU0908500753_20260831.pdf`,
scaricato il 18/09/2026 da amundietf.it (2.029.997 byte). E' il file
originale dell'emittente, non una riduzione: i numeri qui sotto sono quelli
stampati nel PDF.

Il punto del test non e' solo che i numeri vengano letti, ma che venga letto
anche **a cosa si riferiscono**. Le due ripartizioni di questo documento
descrivono l'INDICE, non il portafoglio del fondo: confrontarle con le
posizioni reali come se fossero la stessa cosa e' l'errore che questo modulo
esiste per impedire.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import unittest
from datetime import date
from pathlib import Path

from app.emittente.factsheet_amundi import leggi
from app.emittente.modelli import RIF_INDICE

FIXTURE = (Path(__file__).resolve().parents[1] / "fixtures"
           / "amundi_report_mensile_LU0908500753_20260831.pdf")
URL = ("https://www.amundietf.it/pdfDocuments/monthly-factsheet/"
       "LU0908500753/ITA/ITA/RETAIL/ETF/20260831")


def _pdfminer_presente() -> bool:
    try:
        import pdfminer.high_level  # noqa: F401
        return True
    except ImportError:
        return False


@unittest.skipUnless(FIXTURE.exists(), "fixture PDF assente")
@unittest.skipUnless(_pdfminer_presente(), "pdfminer.six non installato")
class TestReportMensileAmundi(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.r = leggi(FIXTURE, "LU0908500753", URL)

    def test_il_documento_viene_letto(self):
        self.assertIsNotNone(self.r)
        self.assertEqual(self.r.documento, "Report mensile")
        self.assertEqual(self.r.fonte_url, URL)

    def test_la_data_e_quella_stampata_nel_documento(self):
        self.assertEqual(self.r.data, date(2026, 8, 31))

    def test_le_ripartizioni_sono_dell_indice_non_del_fondo(self):
        # Letto dalla legenda del grafico ("Indice"), non dedotto.
        self.assertEqual(self.r.riferimento, RIF_INDICE)
        self.assertFalse(self.r.confrontabile_col_fondo)

    def test_le_due_tabelle_sommano_a_cento(self):
        self.assertAlmostEqual(self.r.somma_paesi(), 100.00, places=2)
        self.assertAlmostEqual(self.r.somma_settori(), 100.00, places=2)

    def test_i_valori_sono_quelli_stampati(self):
        paesi = {v.etichetta_fonte: v.percentuale for v in self.r.paesi}
        self.assertEqual(paesi["Regno Unito"], 22.73)
        self.assertEqual(paesi["Francia"], 15.07)
        self.assertEqual(paesi["Svizzera"], 13.77)
        self.assertEqual(paesi["Germania"], 13.43)
        self.assertEqual(paesi["Austria"], 0.66)
        self.assertEqual(len(self.r.paesi), 16)

        settori = {v.etichetta_fonte: v.percentuale for v in self.r.settori}
        self.assertEqual(settori["Finanziari"], 26.16)
        self.assertEqual(settori["Industriale"], 19.23)
        self.assertEqual(settori["Immobiliare"], 1.06)
        self.assertEqual(len(self.r.settori), 11)

    def test_le_etichette_dell_asse_non_diventano_voci(self):
        """'0 %', '5 %', '10 %'... sono la scala del grafico, non paesi."""
        etichette = {v.etichetta_fonte for v in self.r.paesi} | \
                    {v.etichetta_fonte for v in self.r.settori}
        for scala in ("0 %", "5 %", "10 %", "15 %", "20 %", "25 %", "30 %"):
            self.assertNotIn(scala, etichette)
        self.assertNotIn("Indice", etichette)

    def test_i_primi_dieci_dell_indice_non_finiscono_nelle_ripartizioni(self):
        """Nella stessa pagina c'e' la tabella dei primi dieci titoli: non deve
        contaminare i due grafici, che stanno piu' in basso."""
        etichette = {v.etichetta_fonte for v in self.r.paesi} | \
                    {v.etichetta_fonte for v in self.r.settori}
        self.assertNotIn("ASML HOLDING NV", etichette)
        self.assertNotIn("Totale", etichette)


class TestFailClosed(unittest.TestCase):
    """Un file che non e' un report mensile deve dare None, non numeri finti."""

    def test_pdf_inesistente(self):
        self.assertIsNone(leggi(Path("non_esiste_12345.pdf"), "LU0000000000", "x"))
