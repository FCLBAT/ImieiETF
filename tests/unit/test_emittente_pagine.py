"""Lettura delle ripartizioni pubblicate da iShares, Vanguard e SPDR.

Fixture scaricate il 18 e il 19/09/2026 con lo stesso client HTTP del
programma: sono le pagine vere, non estratti ricostruiti. Restano sul PC di
chi sviluppa (tests/fixtures); il nome di ogni file contiene l'ISIN dell'ETF
della pagina, e i test lo leggono da lì.

  ishares_pagina_<ISIN>.html    1.007.277 byte  (pagina di prodotto iShares)
  vanguard_pagina_<ISIN>.html     493.925 byte  (pagina di prodotto Vanguard)
  spdr_pagina_<ISIN>.html                       (pagina di prodotto SPDR)

Cosa fissano questi test, oltre ai numeri: che venga letto **a cosa si
riferisce** la tabella (fondo o indice), **a che data**, e se l'elenco e'
**completo**. Sono le tre cose che, mancando, trasformano una differenza
spiegabile in un presunto errore del programma.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import unittest
from datetime import date
from pathlib import Path

from app.emittente.modelli import RIF_FONDO
from app.emittente.pagina_ishares import leggi as leggi_ishares
from app.emittente.pagina_vanguard import leggi as leggi_vanguard

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def _pagina(modello: str) -> tuple[Path, str]:
    """La pagina scaricata il cui nome corrisponde al modello, e l'ISIN scritto nel nome
    (ultimo pezzo dopo «_»). Dove la cartella tests/fixtures non c'è: un percorso che
    non esiste (i test sono saltati) e nessun ISIN."""
    trovate = sorted(FIX.glob(modello))
    if not trovate:
        return FIX / modello.replace("*", "ISIN"), ""
    return trovate[0], trovate[0].stem.rsplit("_", 1)[-1]


F_ISHARES, ISIN_ISHARES = _pagina("ishares_pagina_*.html")
F_VANGUARD, ISIN_VANGUARD = _pagina("vanguard_pagina_*.html")


def _testo(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


@unittest.skipUnless(F_ISHARES.exists(), "fixture iShares assente")
class TestRipartizioniIShares(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.r = leggi_ishares(_testo(F_ISHARES), ISIN_ISHARES, "https://www.ishares.com/x")

    def test_viene_letta_la_sezione(self):
        self.assertIsNotNone(self.r)
        self.assertIn("Ripartizioni per esposizione", self.r.documento)

    def test_si_riferisce_al_fondo_e_alla_data_delle_posizioni(self):
        # La serie del grafico si chiama "fund": letto, non dedotto.
        self.assertEqual(self.r.riferimento, RIF_FONDO)
        self.assertTrue(self.r.confrontabile_col_fondo)
        self.assertEqual(self.r.data, date(2026, 9, 17))

    def test_i_settori_sono_quelli_pubblicati(self):
        d = {v.etichetta_fonte: v.percentuale for v in self.r.settori}
        self.assertEqual(d["IT"], 38.32)
        self.assertEqual(d["Finanziari"], 11.93)
        self.assertEqual(d["Comunicazione"], 9.93)
        self.assertEqual(d["Salute"], 9.21)
        self.assertEqual(d["Immobili"], 1.76)
        self.assertAlmostEqual(self.r.somma_settori(), 100.00, places=2)
        self.assertTrue(self.r.completa)

    def test_la_liquidita_e_inclusa_nel_denominatore(self):
        """iShares NON normalizza sui soli titoli: la riga della liquidita' c'e'.

        Da qui discende che la colonna confrontabile del programma e' quella
        sul capitale intero, non quella sui soli titoli classificati.
        """
        d = {v.etichetta_fonte: v.percentuale for v in self.r.settori}
        self.assertEqual(d["Liquidità e/o derivati"], 0.30)

    def test_i_paesi_non_sono_pubblicati(self):
        """Su questa pagina iShares pubblica solo la scheda Settore."""
        self.assertEqual(self.r.paesi, [])


@unittest.skipUnless(F_VANGUARD.exists(), "fixture Vanguard assente")
class TestMarketAllocationVanguard(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.r = leggi_vanguard(_testo(F_VANGUARD), ISIN_VANGUARD,
                               "https://www.vanguard.co.uk/x")

    def test_viene_letta_la_colonna_fund_non_benchmark(self):
        self.assertIsNotNone(self.r)
        self.assertEqual(self.r.riferimento, RIF_FONDO)
        d = {v.etichetta_fonte: v.percentuale for v in self.r.paesi}
        # nella pagina: Stati Uniti Fund 61,68 % / Benchmark 61,71 %
        self.assertEqual(d["United States of America"], 61.68)
        self.assertEqual(d["Japan"], 6.00)
        self.assertEqual(d["Taiwan"], 3.31)

    def test_la_data_e_quella_dichiarata(self):
        self.assertEqual(self.r.data, date(2026, 8, 31))

    def test_l_elenco_e_dichiarato_parziale(self):
        """Vanguard rende nell'HTML solo i primi paesi: 15, somma 94,31 %.

        Una somma diversa da 100 qui non e' un errore di lettura, e il
        programma deve dirlo invece di far sembrare mancante un 5,69 %.
        """
        self.assertEqual(len(self.r.paesi), 15)
        self.assertAlmostEqual(self.r.somma_paesi(), 94.31, places=2)
        self.assertFalse(self.r.completa)
        self.assertTrue(any("parziale" in n.lower() for n in self.r.note))

    def test_i_settori_non_sono_leggibili(self):
        self.assertEqual(self.r.settori, [])
        self.assertTrue(any("settoriale" in n.lower() for n in self.r.note))


class TestFailClosedPagine(unittest.TestCase):

    def test_html_senza_sezione(self):
        self.assertIsNone(leggi_ishares("<html><body>niente</body></html>", "X", "u"))
        self.assertIsNone(leggi_vanguard("<html><body>niente</body></html>", "X", "u"))


F_SPDR, ISIN_SPDR = _pagina("spdr_pagina_*.html")


@unittest.skipUnless(F_SPDR.exists(), "fixture SPDR assente")
class TestRipartizioniSPDR(unittest.TestCase):
    """SPDR / State Street, pagina di prodotto di un ETF azionario del 19/09/2026.

    E' l'unico emittente che pubblica ENTRAMBE le ripartizioni, del fondo,
    alla stessa data delle posizioni e a piena precisione. Su questo ETF il
    programma riproduce i suoi numeri con scarto 0,0000 su tutte le voci:
    e' la prova piu' pulita che il calcolo del look-through e' giusto.
    """

    @classmethod
    def setUpClass(cls):
        from app.emittente.pagina_spdr import leggi
        cls.r = leggi(_testo(F_SPDR), ISIN_SPDR, "https://www.ssga.com/x")

    def test_viene_letto_il_fondo_non_l_indice(self):
        self.assertIsNotNone(self.r)
        self.assertEqual(self.r.riferimento, RIF_FONDO)   # etichetta "Fund ..."
        self.assertTrue(self.r.confrontabile_col_fondo)

    def test_la_data_e_quella_delle_posizioni(self):
        self.assertEqual(self.r.data, date(2026, 9, 17))

    def test_entrambe_le_ripartizioni_sommano_a_cento(self):
        self.assertAlmostEqual(self.r.somma_paesi(), 100.00, places=2)
        self.assertAlmostEqual(self.r.somma_settori(), 100.00, places=2)
        self.assertGreaterEqual(len(self.r.paesi), 20)
        self.assertEqual(len(self.r.settori), 11)

    def test_si_usa_la_precisione_piena_non_quella_arrotondata(self):
        """La tabella mostra 72,53 %; il JSON contiene 72,526819."""
        d = {v.etichetta_fonte: v.percentuale for v in self.r.paesi}
        self.assertAlmostEqual(d["United States"], 72.526819, places=6)
        self.assertNotEqual(d["United States"], 72.53)

    def test_i_settori_sono_quelli_pubblicati(self):
        d = {v.etichetta_fonte: v.percentuale for v in self.r.settori}
        self.assertAlmostEqual(d["Information Technology"], 30.4399, places=3)
        self.assertAlmostEqual(d["Financials"], 16.3156, places=3)

    def test_html_senza_i_campi_nascosti(self):
        from app.emittente.pagina_spdr import leggi
        self.assertIsNone(leggi("<html><body>niente</body></html>", "X", "u"))
