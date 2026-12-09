"""Unita' dei pesi: conversione dichiarata, mai dedotta (requisito #40).

REGRESSIONE DOCUMENTATA
-----------------------
Bug trovato il 2026-09-13 durante lo sviluppo.

Sintomo: con la fixture WisdomTree (4 righe, somma 0,112) i pesi restavano
frazioni: AMD risultava pesare 0,0507% invece di 5,07%. Su un portafoglio
l'esposizione a quell'ETF sarebbe stata sottostimata di 100 volte.

Causa: la conversione frazione -> percentuale era decisa da un'euristica sui
DATI (`weights_are_fractions`: converte solo se la somma e' vicina a 1). Su un
file parziale, troncato, o su un ETF le cui righe non sommano a 100%,
l'euristica risponde "sono gia' percentuali" e non converte nulla.

Correzione: ogni provider DICHIARA l'unita' della propria fonte
(`WeightUnit.FRACTION` / `WeightUnit.PERCENT`, valore verificato su dati reali)
e `apply_weight_unit` converte in modo deterministico, indipendente dai dati.
La plausibilita' viene controllata dopo e produce un avviso, mai una riscalatura
silenziosa. L'euristica resta solo per l'import manuale, dove l'unita' e'
davvero ignota.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import unittest
from pathlib import Path

from app.models.core import ETFMetadata
from app.networking.http import HttpClient
from app.providers.amundi import WEIGHT_UNIT as AMUNDI_UNIT, AmundiProvider
from app.providers.ishares import ISharesProvider
from app.providers.ubs import UBSProvider
from app.providers.vanguard import VanguardProvider
from app.providers.wisdomtree import WEIGHT_UNIT as WT_UNIT, WisdomTreeProvider
from app.utils.parsing import WeightUnit, apply_weight_unit, weights_are_fractions

FIX = Path(__file__).resolve().parents[1] / "fixtures"


class TestConversioneDichiarata(unittest.TestCase):
    def test_frazione_convertita(self):
        out, notes = apply_weight_unit([0.0506966, 0.03957], WeightUnit.FRACTION)
        self.assertAlmostEqual(out[0], 5.06966, places=5)
        self.assertEqual(notes, [])

    def test_percentuale_invariata(self):
        out, notes = apply_weight_unit([5.53211, 4.2], WeightUnit.PERCENT)
        self.assertAlmostEqual(out[0], 5.53211, places=5)
        self.assertEqual(notes, [])

    def test_none_conservati(self):
        out, _ = apply_weight_unit([0.01, None, 0.02], WeightUnit.FRACTION)
        self.assertIsNone(out[1])

    def test_conversione_non_dipende_dalla_somma(self):
        """Due righe sole (somma 0,09) devono comunque essere convertite."""
        out, _ = apply_weight_unit([0.05, 0.04], WeightUnit.FRACTION)
        self.assertAlmostEqual(out[0], 5.0, places=6)

    def test_anomalia_segnalata_ma_non_corretta(self):
        """Se la conversione produce valori impossibili si avvisa, non si
        riscala di nascosto."""
        out, notes = apply_weight_unit([5.53, 4.2], WeightUnit.FRACTION)
        self.assertAlmostEqual(out[0], 553.0, places=6)   # valore NON corretto
        self.assertTrue(notes)
        self.assertIn("Anomalia", notes[0])

    def test_unita_ignota_usa_euristica_e_avvisa(self):
        out, notes = apply_weight_unit([0.5, 0.3, 0.2], WeightUnit.UNKNOWN)
        self.assertAlmostEqual(out[0], 50.0, places=6)
        self.assertTrue(any("non dichiarata" in n for n in notes))

    def test_euristica_e_fragile_su_dati_parziali(self):
        """Documenta perche' l'euristica non basta: e' il bug che abbiamo avuto."""
        self.assertFalse(weights_are_fractions([0.0506966, 0.03957]))  # somma 0,09
        self.assertTrue(weights_are_fractions([0.5, 0.3, 0.2]))        # somma 1,0


class TestRegressioneWisdomTree(unittest.TestCase):
    """Il bug originale, bloccato per sempre."""

    def test_pesi_wisdomtree_in_percentuale(self):
        p = WisdomTreeProvider(HttpClient(), None)
        text = (FIX / "wisdomtree_holdings.json").read_text(encoding="utf-8")
        s = p.parse_payload(ETFMetadata(isin="IE00BDVPNG13"), text)
        amd = next(h for h in s.holdings if "Advanced Micro" in h.name)
        self.assertAlmostEqual(amd.weight, 5.06966, places=5)
        self.assertGreater(s.sum_weights, 1.0,
                           "somma < 1%: i pesi sono rimasti frazioni")

    def test_unita_dichiarata(self):
        self.assertIs(WT_UNIT, WeightUnit.FRACTION)


class TestRegressioneAmundi(unittest.TestCase):
    def test_pesi_amundi_in_percentuale_su_fixture_parziale(self):
        p = AmundiProvider(HttpClient(), None)
        text = (FIX / "amundi_composition.json").read_text(encoding="utf-8")
        s = p.parse_payload(ETFMetadata(isin="IE000BI8OT95"), text)
        self.assertGreater(max(h.weight for h in s.holdings), 1.0)
        self.assertLess(max(h.weight for h in s.holdings), 100.0)

    def test_unita_dichiarata(self):
        self.assertIs(AMUNDI_UNIT, WeightUnit.FRACTION)


class TestCoerenzaFraProvider(unittest.TestCase):
    """Lo stesso titolo, nello stesso giorno, deve pesare in modo confrontabile
    fra fonti diverse: e' il controllo che smaschera un fattore 100."""

    def test_nvidia_ordine_di_grandezza_coerente(self):
        pesi = {}

        ish = ISharesProvider(HttpClient(), None)
        s = ish._parse_json(ETFMetadata(isin="IE00B4L5Y983", provider_key="251882"),
                            (FIX / "ishares_holdings.json").read_text(encoding="utf-8"))
        pesi["iShares"] = next(h.weight for h in s.holdings if "NVIDIA" in h.name.upper())

        ubs = UBSProvider(HttpClient(), None)
        s = ubs.parse_payload(ETFMetadata(isin="IE00BD4TXV59", provider_key="1694907"),
                              (FIX / "ubs_constituents_en.json").read_text(encoding="utf-8"))
        pesi["UBS"] = next(h.weight for h in s.holdings if "NVIDIA" in h.name.upper())

        vg = VanguardProvider(HttpClient(), None)
        s = vg.parse_payload(ETFMetadata(isin="IE00BK5BQT80", provider_key="9679"),
                             (FIX / "vanguard_holdings.json").read_text(encoding="utf-8"))
        pesi["Vanguard"] = next(h.weight for h in s.holdings if "NVIDIA" in h.name.upper())

        wt = WisdomTreeProvider(HttpClient(), None)
        s = wt.parse_payload(ETFMetadata(isin="IE00BDVPNG13"),
                             (FIX / "wisdomtree_holdings.json").read_text(encoding="utf-8"))
        pesi["WisdomTree"] = next(h.weight for h in s.holdings if "NVIDIA" in h.name.upper())

        # Sono ETF diversi, quindi i pesi differiscono; ma tutti devono stare
        # nello stesso ordine di grandezza percentuale (unita' di misura!).
        for nome, w in pesi.items():
            self.assertGreater(w, 0.5, f"{nome}: peso {w} troppo basso, "
                                       f"probabile frazione non convertita")
            self.assertLess(w, 25.0, f"{nome}: peso {w} troppo alto, "
                                     f"probabile percentuale moltiplicata per 100")
        massimo, minimo = max(pesi.values()), min(pesi.values())
        self.assertLess(massimo / minimo, 20.0,
                        f"scarto eccessivo fra le fonti: {pesi}")


class TestUnitaDichiarataAncheSuXLSX(unittest.TestCase):
    """SPDR, Xtrackers e VanEck: chiusura della stessa falla sugli altri tre.

    Fino al 13/09/2026 questi tre parser usavano ancora l'euristica sui dati.
    Su un file parziale - una sola riga, o un file troncato la cui somma cade
    fra 0,5 e 1,5 - l'euristica avrebbe moltiplicato i pesi per 100: una
    posizione dell'1% sarebbe diventata il 100% del fondo.
    """

    @staticmethod
    def _xlsx(rows, sheet_name="holdings") -> bytes:
        import io
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = sheet_name
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def test_spdr_dichiara_percentuale(self):
        from app.providers.spdr import WEIGHT_UNIT as SPDR_UNIT
        self.assertIs(SPDR_UNIT, WeightUnit.PERCENT)

    def test_xtrackers_dichiara_frazione(self):
        """Verificato sul file vero: 1268 righe che sommano 1,000000.

        REGRESSIONE DEL 13/09/2026: l'unita' era stata dichiarata PERCENT
        fidandosi della fixture in repo, che conteneva valori gia' riscalati
        (5,53 invece di 0,0552723895). Il test live l'ha smascherata subito -
        la somma dei pesi dell'ETF risultava 1,0% invece di 100%. La fixture e'
        stata sostituita con il file reale. Morale: l'unita' si verifica sul
        file della fonte, non su un file di comodo.
        """
        from app.providers.xtrackers import WEIGHT_UNIT as XT_UNIT
        self.assertIs(XT_UNIT, WeightUnit.FRACTION)

    def test_vaneck_dichiara_ignota_e_lo_scrive(self):
        """Del PCF VanEck non sappiamo la scala: si deduce, ma lo si dice."""
        from app.providers.vaneck import WEIGHT_UNIT as VE_UNIT
        self.assertIs(VE_UNIT, WeightUnit.UNKNOWN)
        _, notes = apply_weight_unit([0.05, 0.04], WeightUnit.UNKNOWN)
        self.assertTrue(notes, "l'unita' dedotta deve produrre un avviso")

    def test_spdr_file_parziale_non_viene_riscalato(self):
        from app.models.core import ETFMetadata
        from app.providers.spdr import SPDRProvider
        data = self._xlsx([
            ["Fund Name:", "ETF di prova"],
            ["ISIN:", "IE000XZSV718"],
            ["Holdings As Of:", "10-Sep-2026"],
            [],
            ["ISIN", "SEDOL", "Security Name", "Currency", "Number of Shares",
             "Percent of Fund", "Trade Country Name", "Local Price",
             "Sector Classification", "Industry Classification", "Base Market Value"],
            ["US67066G1040", "2379504", "NVIDIA Corporation", "USD", 10, 1.0,
             "United States", 218.36, "Information Technology", "Semiconductors", 2183],
        ])
        snap = SPDRProvider(HttpClient(), None).parse_workbook(
            ETFMetadata(isin="IE000XZSV718"), data)
        self.assertAlmostEqual(snap.holdings[0].weight, 1.0, places=6)

    def test_xtrackers_riga_singola_convertita_comunque(self):
        """Una riga sola, peso 0,05: deve diventare 5%, non restare 0,05.

        E' il caso che l'euristica sbagliava al contrario: con una somma
        lontana da 1 avrebbe lasciato le frazioni come percentuali.
        """
        from app.models.core import ETFMetadata
        from app.providers.xtrackers import XtrackersProvider
        data = self._xlsx([
            [],
            [None, "Name", "ISIN", "Country", "Currency", "Exchange",
             "Type of Security", "Rating", "Primary Listing",
             "Industry Classification", "Weighting"],
            [1, "NVIDIA", "US67066G1040", "United States", "USD", "NASDAQ",
             None, None, "Yes", "Information Technology", 0.05],
        ], sheet_name="2026-09-12")
        snap = XtrackersProvider(HttpClient(), None).parse_workbook(
            ETFMetadata(isin="IE00BJ0KDQ92"), data)
        self.assertAlmostEqual(snap.holdings[0].weight, 5.0, places=6)

    def test_i_file_reali_restano_invariati(self):
        """La correzione non deve cambiare i numeri gia' verificati."""
        from app.models.core import ETFMetadata
        from app.providers.spdr import SPDRProvider
        from app.providers.xtrackers import XtrackersProvider
        s = SPDRProvider(HttpClient(), None).parse_workbook(
            ETFMetadata(isin="IE000XZSV718"),
            (FIX / "spdr_holdings.xlsx").read_bytes())
        self.assertAlmostEqual(s.holdings[0].weight, 7.5, places=4)
        self.assertAlmostEqual(s.sum_weights, 19.3, places=4)
        x = XtrackersProvider(HttpClient(), None).parse_workbook(
            ETFMetadata(isin="IE00BJ0KDQ92"),
            (FIX / "xtrackers_constituent.xlsx").read_bytes())
        self.assertEqual(x.n_holdings, 1268)
        self.assertAlmostEqual(x.holdings[0].weight, 5.527239, places=5)
        self.assertAlmostEqual(x.sum_weights, 100.0, places=4)


class TestAllarmeSullaSommaDeiPesi(unittest.TestCase):
    """Il test live deve accorgersi di un errore di scala, non dire "OK".

    Il 13/09/2026 un'unita' dichiarata male ha prodotto un ETF la cui somma
    pesi era 1,0% invece di 100%: `tools/live_check.py` lo classificava OK
    perche' il controllo aveva solo un limite superiore. Ora ha anche quello
    inferiore.
    """

    def test_somma_normale_accettata(self):
        from tools.live_check import somma_plausibile
        for s in (100.0, 99.9999, 98.7428, 99.443):
            self.assertTrue(somma_plausibile(s), s)

    def test_errore_di_scala_riconosciuto(self):
        from tools.live_check import somma_plausibile
        for s in (1.0, 0.9999, 5.0, 0.0):        # frazioni lette come percentuali
            self.assertFalse(somma_plausibile(s), s)
        for s in (1000.0, 9999.0):               # percentuali moltiplicate per 100
            self.assertFalse(somma_plausibile(s), s)
