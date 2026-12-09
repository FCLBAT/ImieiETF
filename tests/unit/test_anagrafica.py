"""Completamento incrociato: regole e casi limite.

Il caso reale da cui nasce: il file UBS pubblica ISIN, valuta, prezzo e peso,
ma non paese ne' settore. Misurato il 19/09/2026 su quattro ETF UBS (fra cui
IE00BD4TXV59 e IE0003B4BV34): il 100 % del peso restava senza geografia e
senza settore. Dopo il completamento: 0,00 %.

Questi test fissano le regole che rendono il completamento accettabile —
mai sovrascrivere, mai indovinare, e nel dubbio lasciare vuoto — perche' e'
proprio quando una regola del genere si allenta che il programma comincia a
inventare senza che nessuno se ne accorga.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import tempfile
import unittest
from datetime import date
from pathlib import Path

from app.analytics.anagrafica import _consenso, completa
from app.database.store import Store
from app.models.core import (
    AssetType, BasketKind, DataOrigin, Holding, HoldingsSnapshot, ReplicationMethod,
)


def _snap(etf_isin, provider, righe):
    """righe: (nome, peso, isin_titolo, paese, settore, tipo, sedol)"""
    hs = []
    for nome, peso, isin_t, paese, settore, tipo, sedol in righe:
        hs.append(Holding(etf_isin=etf_isin, name=nome, weight=peso,
                          security_isin=isin_t, sedol=sedol,
                          country_normalized=paese, sector_normalized=settore,
                          asset_type=tipo or AssetType.UNKNOWN,
                          country_origin=(DataOrigin.PROVIDER if paese
                                          else DataOrigin.MISSING),
                          sector_origin=(DataOrigin.PROVIDER if settore
                                         else DataOrigin.MISSING)))
    s = HoldingsSnapshot(etf_isin=etf_isin, holdings=hs, holdings_date=date(2026, 9, 16),
                         basket_kind=BasketKind.PORTFOLIO,
                         replication=ReplicationMethod.PHYSICAL)
    s.provider = provider
    return s


class TestConsenso(unittest.TestCase):
    """La regola di decisione, isolata."""

    def test_una_sola_voce_senza_dissenso_basta(self):
        self.assertEqual(_consenso([("Amundi", "Italy")])[0], "Italy")

    def test_due_contro_uno_vince_la_maggioranza(self):
        # Caso reale: Linde plc, "Ireland" per Xtrackers (domicilio),
        # "United States" per SPDR e iShares (paese di rischio).
        v, conflitto = _consenso([("SPDR", "United States"),
                                  ("iShares", "United States"),
                                  ("Xtrackers", "Ireland")])
        self.assertEqual(v, "United States")
        self.assertTrue(conflitto)

    def test_uno_contro_uno_non_si_sceglie(self):
        self.assertIsNone(_consenso([("A", "Italy"), ("B", "France")])[0])

    def test_uno_solo_in_testa_fra_tre_non_e_una_prova(self):
        self.assertIsNone(_consenso([("A", "Italy"), ("B", "France"),
                                     ("C", "Spain")])[0])

    def test_lo_stesso_emittente_non_vota_due_volte(self):
        """Chi pubblica cento fondi non deve decidere da solo."""
        v, _ = _consenso([("Amundi", "France"), ("Amundi", "France"),
                          ("Amundi", "France"), ("SPDR", "Italy"),
                          ("iShares", "Italy")])
        self.assertEqual(v, "Italy")


class TestCompletamento(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self._tmp.name) / "prova.db")
        # due emittenti che dichiarano tutto
        self.store.registra_anagrafica(_snap("FONTE1", "Amundi ETF", [
            ("NESTLE SA-REG", 5.0, "CH0038863350", "Switzerland",
             "Consumer Staples", AssetType.EQUITY, "7123870"),
            ("ROCHE HOLDING", 4.0, "CH1499059983", "Switzerland",
             "Health Care", AssetType.EQUITY, "BMXVQ73"),
        ]))
        self.store.registra_anagrafica(_snap("FONTE2", "SPDR / State Street", [
            ("NESTLE SA", 5.0, "CH0038863350", "Switzerland",
             "Consumer Staples", AssetType.EQUITY, "7123870"),
        ]))

    def tearDown(self):
        self.store.close()
        self._tmp.cleanup()

    def test_completa_i_campi_vuoti(self):
        ubs = _snap("IE00BD4TXV59", "UBS ETF", [
            ("NESTLE SA-REG", 12.4, "CH0038863350", None, None, None, None),
        ])
        esito = completa(ubs, self.store)
        h = ubs.holdings[0]
        self.assertEqual(h.country_normalized, "Switzerland")
        self.assertEqual(h.sector_normalized, "Consumer Staples")
        self.assertEqual(h.asset_type, AssetType.EQUITY)
        self.assertEqual(esito.paese_completato, 1)
        self.assertAlmostEqual(esito.peso_paese, 12.4, places=6)

    def test_marca_l_origine_come_derivata(self):
        """Chi legge deve poter distinguere un dato dichiarato da uno ricostruito."""
        ubs = _snap("IE00BD4TXV59", "UBS ETF", [
            ("NESTLE SA-REG", 12.4, "CH0038863350", None, None, None, None)])
        completa(ubs, self.store)
        self.assertEqual(ubs.holdings[0].country_origin, DataOrigin.DERIVED)
        self.assertEqual(ubs.holdings[0].sector_origin, DataOrigin.DERIVED)

    def test_scrive_una_nota_con_le_fonti(self):
        ubs = _snap("IE00BD4TXV59", "UBS ETF", [
            ("NESTLE SA-REG", 12.4, "CH0038863350", None, None, None, None)])
        completa(ubs, self.store)
        nota = " ".join(ubs.warnings)
        self.assertIn("Amundi", nota)
        self.assertIn("completat", nota.lower())

    def test_non_sovrascrive_mai_il_dato_dell_emittente(self):
        """Anche se due altre fonti dicono diversamente, vince chi pubblica."""
        altro = _snap("XXX", "Xtrackers / DWS", [
            ("NESTLE", 1.0, "CH0038863350", "Ireland", "Industrials",
             AssetType.EQUITY, None)])
        completa(altro, self.store)
        self.assertEqual(altro.holdings[0].country_normalized, "Ireland")
        self.assertEqual(altro.holdings[0].sector_normalized, "Industrials")

    def test_titolo_sconosciuto_resta_vuoto(self):
        ubs = _snap("IE00BD4TXV59", "UBS ETF", [
            ("TITOLO MAI VISTO", 1.0, "XX0000000001", None, None, None, None)])
        esito = completa(ubs, self.store)
        self.assertIsNone(ubs.holdings[0].country_normalized)
        self.assertEqual(esito.paese_completato, 0)

    def test_niente_abbinamento_per_nome(self):
        """Stesso nome, ISIN diverso: non si abbina."""
        ubs = _snap("IE00BD4TXV59", "UBS ETF", [
            ("NESTLE SA-REG", 1.0, "XX9999999999", None, None, None, None)])
        completa(ubs, self.store)
        self.assertIsNone(ubs.holdings[0].country_normalized)

    def test_riga_senza_identificatore_resta_vuota(self):
        ubs = _snap("IE00BD4TXV59", "UBS ETF", [
            ("CASSA", 1.0, None, None, None, None, None)])
        esito = completa(ubs, self.store)
        self.assertEqual(esito.paese_completato, 0)

    def test_abbinamento_per_sedol_quando_manca_l_isin(self):
        """Vanguard pubblica il SEDOL e non l'ISIN del titolo."""
        vg = _snap("IE00BKX55S42", "Vanguard", [
            ("Nestle SA", 2.0, None, None, None, None, "7123870")])
        completa(vg, self.store)
        self.assertEqual(vg.holdings[0].country_normalized, "Switzerland")

    def test_non_si_completa_con_se_stessi(self):
        """Un ETF non prende il dato da un altro ETF dello stesso emittente.

        Se Amundi non ha dichiarato il paese in questo file, non lo ha
        dichiarato: prenderlo da un suo altro fondo maschererebbe un buco
        della fonte facendolo sembrare un dato pubblicato.
        """
        amundi = _snap("IE000BI8OT95", "Amundi ETF", [
            ("NESTLE SA-REG", 1.0, "CH0038863350", None, None, None, None)])
        completa(amundi, self.store)
        # SPDR lo dichiara, quindi il completamento avviene comunque, ma con
        # la voce di Amundi esclusa dal conteggio
        self.assertEqual(amundi.holdings[0].country_normalized, "Switzerland")
        self.assertNotIn("Amundi", " ".join(amundi.warnings))

    def test_conflitto_irrisolvibile_lascia_vuoto(self):
        self.store.registra_anagrafica(_snap("FONTE3", "iShares / BlackRock", [
            ("ROCHE", 1.0, "CH1499059983", "Ireland", "Industrials",
             AssetType.EQUITY, None)]))
        ubs = _snap("IE00BD4TXV59", "UBS ETF", [
            ("ROCHE HLDG PC PRP", 1.0, "CH1499059983", None, None, None, None)])
        esito = completa(ubs, self.store)
        self.assertIsNone(ubs.holdings[0].country_normalized)
        self.assertGreaterEqual(esito.conflitti, 1)


class TestDatoRicostruitoContato(unittest.TestCase):
    """L'esposizione ricostruita va contata a parte e mostrata.

    Un dato preso da un altro emittente e' pubblicato, ma non da chi gestisce
    l'ETF: chi legge deve poterlo sapere, e per saperlo serve un numero.
    """

    def test_l_analisi_separa_il_ricostruito_dal_dichiarato(self):
        from app.analytics.aggregation import analyse
        from app.models.core import Portfolio, PortfolioPosition

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = Store(Path(tmp.name) / "p.db")
        self.addCleanup(store.close)
        store.registra_anagrafica(_snap("FONTE", "Amundi ETF", [
            ("NESTLE SA-REG", 1.0, "CH0038863350", "Switzerland",
             "Consumer Staples", AssetType.EQUITY, None)]))

        ubs = _snap("IE00BD4TXV59", "UBS ETF", [
            ("NESTLE SA-REG", 40.0, "CH0038863350", None, None, None, None),
            ("ROCHE", 60.0, "CH1499059983", "Switzerland", "Health Care",
             AssetType.EQUITY, None)])
        completa(ubs, store)

        pf = Portfolio(positions=[PortfolioPosition("IE00BD4TXV59", 1000.0)])
        res = analyse(pf, {"IE00BD4TXV59": ubs}, today=date(2026, 9, 19))
        # 40% di 1000 EUR ricostruito, 60% dichiarato
        self.assertAlmostEqual(res.derived_country_exposure, 400.0, places=4)
        self.assertAlmostEqual(res.derived_sector_exposure, 400.0, places=4)
        # e la geografia e' comunque completa
        self.assertAlmostEqual(res.coverage_country, 100.0, places=4)

    def test_senza_ricostruzioni_i_contatori_sono_a_zero(self):
        from app.analytics.aggregation import analyse
        from app.models.core import Portfolio, PortfolioPosition
        snap = _snap("X", "Amundi ETF", [
            ("A", 100.0, "CH0038863350", "Switzerland", "Health Care",
             AssetType.EQUITY, None)])
        pf = Portfolio(positions=[PortfolioPosition("X", 500.0)])
        res = analyse(pf, {"X": snap}, today=date(2026, 9, 19))
        self.assertEqual(res.derived_country_exposure, 0.0)
        self.assertEqual(res.derived_sector_exposure, 0.0)
