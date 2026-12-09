"""Allineamento fra i numeri del programma e quelli pubblicati dall'emittente.

I tre allineamenti che questo modulo deve garantire, e che questi test
fissano con numeri noti:

  1. stesso insieme di ETF (un ETF senza dato pubblicato esce da entrambe le
     colonne, non solo da una);
  2. stesso denominatore (percentuali sull'importo degli ETF confrontati);
  3. stesso oggetto (una tabella che descrive l'INDICE non entra nel
     confronto: e' un'altra grandezza, non uno scarto del programma).
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import unittest
from datetime import date

from app.analytics.confronto_emittente import costruisci, esposizioni_per_etf
from app.emittente.modelli import (
    RIF_FONDO, RIF_INDICE, RipartizionePubblicata, VocePubblicata,
)
from app.models.core import (
    AssetType, BasketKind, Holding, HoldingsSnapshot, Portfolio, PortfolioPosition,
    ReplicationMethod,
)


def _rip(isin, riferimento, paesi, completa=True):
    """paesi: lista di (etichetta, percentuale). Un'etichetta non riconoscibile
    come paese (per esempio "Liquidita' e/o derivati") dice che l'emittente
    conta sul fondo intero."""
    return RipartizionePubblicata(
        etf_isin=isin, documento="prova", fonte_url="https://esempio",
        data=date(2026, 9, 16), riferimento=riferimento,
        paesi=[VocePubblicata(etichetta_fonte=n, percentuale=p) for n, p in paesi],
        settori=[], completa=completa)


def _snap(isin, righe):
    hs = [Holding(etf_isin=isin, name=n, weight=w, asset_type=AssetType.EQUITY,
                  country_normalized=c) for n, w, c in righe]
    return HoldingsSnapshot(etf_isin=isin, holdings=hs, holdings_date=date(2026, 9, 16),
                            basket_kind=BasketKind.PORTFOLIO,
                            replication=ReplicationMethod.PHYSICAL)


class TestAllineamento(unittest.TestCase):

    def setUp(self):
        self.isin = "LU0908500753"
        self.pf = Portfolio(positions=[PortfolioPosition(self.isin, 10_000.0)])
        self.snap = _snap(self.isin, [("A", 60.0, "France"), ("B", 39.5, "Germany")])
        self.esp = esposizioni_per_etf(self.pf, {self.isin: self.snap})

    def test_differenza_zero_quando_i_numeri_coincidono(self):
        # L'emittente elenca anche la quota non investita: conta sul fondo
        # intero, come fa iShares con la riga "Liquidita' e/o derivati".
        rip = _rip(self.isin, RIF_FONDO,
                   [("France", 60.0), ("Germany", 39.5), ("Liquidità", 0.5)])
        c = costruisci("paesi", {self.isin: 10_000.0}, self.esp["paesi"],
                       {self.isin: rip})
        self.assertTrue(c.disponibile)
        self.assertAlmostEqual(c.copertura, 100.0, places=6)
        d = {v.etichetta: v for v in c.voci}
        self.assertAlmostEqual(d["France"].programma, 60.0, places=6)
        self.assertAlmostEqual(d["France"].emittente, 60.0, places=6)
        self.assertAlmostEqual(d["France"].differenza, 0.0, places=6)
        self.assertTrue(d["France"].concorde)
        self.assertAlmostEqual(c.scarto_massimo, 0.0, places=6)

    def test_se_l_emittente_conta_il_fondo_intero_compare_la_quota_non_investita(self):
        """iShares elenca "Liquidita' e/o derivati": il denominatore e' il fondo.

        Allora anche il programma deve mostrare quella riga, altrimenti le due
        colonne sommerebbero a numeri diversi e ogni voce risulterebbe spostata.
        """
        from app.analytics.confronto_emittente import NON_CLASSIFICATA
        c = costruisci("paesi", {self.isin: 10_000.0}, self.esp["paesi"],
                       {self.isin: _rip(self.isin, RIF_FONDO,
                                        [("France", 60.0), ("Germany", 39.5),
                                         ("Liquidità", 0.5)])})
        d = {v.etichetta: v for v in c.voci}
        self.assertIn(NON_CLASSIFICATA, d)
        self.assertAlmostEqual(d[NON_CLASSIFICATA].programma, 0.5, places=6)
        self.assertAlmostEqual(d[NON_CLASSIFICATA].emittente, 0.5, places=6)
        self.assertAlmostEqual(sum(v.programma for v in c.voci), 100.0, places=6)

    def test_se_l_emittente_normalizza_sui_titoli_il_programma_lo_segue(self):
        """Vanguard e SPDR elencano solo titoli e sommano 100.

        Il programma, che sul fondo intero arriva a 99,5 %, va riportato sulla
        stessa base: altrimenti ogni voce risulterebbe piu' bassa in
        proporzione e sembrerebbe uno scarto. E' esattamente l'effetto
        misurato su un ETF Vanguard prima della correzione.
        """
        # l'emittente pubblica gia' normalizzato: 60 e 39,5 su 99,5
        c = costruisci("paesi", {self.isin: 10_000.0}, self.esp["paesi"],
                       {self.isin: _rip(self.isin, RIF_FONDO,
                                        [("France", 100.0 * 60.0 / 99.5),
                                         ("Germany", 100.0 * 39.5 / 99.5)])})
        d = {v.etichetta: v for v in c.voci}
        self.assertAlmostEqual(d["France"].programma, 100.0 * 60.0 / 99.5, places=6)
        self.assertAlmostEqual(d["France"].differenza, 0.0, places=9)
        self.assertAlmostEqual(sum(v.programma for v in c.voci), 100.0, places=6)
        self.assertTrue(any("stessa base" in n for n in c.note))

    def test_una_ripartizione_dell_indice_non_entra_nel_confronto(self):
        rip = _rip(self.isin, RIF_INDICE, [("France", 61.0), ("Germany", 39.0)])
        c = costruisci("paesi", {self.isin: 10_000.0}, self.esp["paesi"],
                       {self.isin: rip})
        self.assertFalse(c.disponibile)
        self.assertEqual(c.voci, [])
        self.assertEqual(c.copertura, 0.0)

    def test_un_etf_senza_dato_esce_da_entrambe_le_colonne(self):
        altro = "IE00B4L5Y983"
        pf = Portfolio(positions=[PortfolioPosition(self.isin, 10_000.0),
                                  PortfolioPosition(altro, 30_000.0)])
        snaps = {self.isin: self.snap,
                 altro: _snap(altro, [("C", 100.0, "United States")])}
        esp = esposizioni_per_etf(pf, snaps)
        c = costruisci("paesi", {self.isin: 10_000.0, altro: 30_000.0}, esp["paesi"],
                       {self.isin: _rip(self.isin, RIF_FONDO,
                                        [("France", 60.0), ("Germany", 39.5),
                                         ("Liquidità", 0.5)]),
                        altro: None})
        self.assertTrue(c.disponibile)
        self.assertAlmostEqual(c.copertura, 25.0, places=6)   # 10.000 su 40.000
        etichette = {v.etichetta for v in c.voci}
        self.assertNotIn("United States", etichette,
                         "l'ETF senza dato pubblicato non deve comparire in nessuna "
                         "delle due colonne")
        d = {v.etichetta: v for v in c.voci}
        self.assertAlmostEqual(d["France"].programma, 60.0, places=6)

    def test_elenco_parziale_dichiarato(self):
        rip = _rip(self.isin, RIF_FONDO, [("France", 60.0)], completa=False)
        c = costruisci("paesi", {self.isin: 10_000.0}, self.esp["paesi"],
                       {self.isin: rip})
        self.assertTrue(c.disponibile)
        self.assertFalse(c.completo)

    def test_uno_scarto_vero_viene_misurato(self):
        rip = _rip(self.isin, RIF_FONDO,
                   [("France", 61.2), ("Germany", 38.3), ("Liquidità", 0.5)])
        c = costruisci("paesi", {self.isin: 10_000.0}, self.esp["paesi"],
                       {self.isin: rip})
        d = {v.etichetta: v for v in c.voci}
        self.assertAlmostEqual(d["France"].differenza, 1.2, places=6)
        self.assertAlmostEqual(d["Germany"].differenza, -1.2, places=6)
        self.assertFalse(d["France"].concorde)
        self.assertAlmostEqual(c.scarto_massimo, 1.2, places=6)


class TestNienteDaConfrontare(unittest.TestCase):

    def test_nessuna_ripartizione(self):
        isin = "LU0908500753"
        pf = Portfolio(positions=[PortfolioPosition(isin, 1000.0)])
        snap = _snap(isin, [("A", 100.0, "Italy")])
        esp = esposizioni_per_etf(pf, {isin: snap})
        c = costruisci("settori", {isin: 1000.0}, esp["settori"], {isin: None})
        self.assertFalse(c.disponibile)
        self.assertEqual(c.scarto_massimo, 0.0)
