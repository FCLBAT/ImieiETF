"""Test del provider Vanguard sulla fixture con dati reali (portId 9679).

La fixture contiene valori catturati realmente il 2026-09-13 dall'endpoint
GraphQL ufficiale; le righe sono state ridotte da 1500 a 12 senza modificarne
i valori.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import unittest
from datetime import date
from pathlib import Path

from app.models.core import AssetType, DataOrigin, ETFMetadata
from app.networking.http import HttpClient
from app.providers.base import ProviderError
from app.providers.vanguard import CONSUMER_ID, VanguardProvider

FIX = Path(__file__).resolve().parents[1] / "fixtures"
ISIN = "IE00BK5BQT80"


class TestVanguardParser(unittest.TestCase):
    def setUp(self):
        self.p = VanguardProvider(HttpClient(), None)
        self.meta = ETFMetadata(isin=ISIN, provider_key="9679")
        self.text = (FIX / "vanguard_holdings.json").read_text(encoding="utf-8")

    def test_parsing_di_base(self):
        s = self.p.parse_payload(self.meta, self.text)
        self.assertEqual(s.n_holdings, 12)
        self.assertEqual(s.holdings_date, date(2026, 7, 31))
        h = s.holdings[0]
        self.assertEqual(h.name, "NVIDIA Corp")
        self.assertEqual(h.ticker, "NVDA")
        self.assertEqual(h.sedol, "2379504")
        self.assertEqual(h.asset_type, AssetType.EQUITY)
        self.assertEqual(h.country_normalized, "United States")

    def test_peso_e_gia_percentuale_nessun_fattore_100(self):
        """marketValuePercentage e' gia' in percentuale: 4.443 = 4,443%.

        Regressione contro l'errore da 100x: se qualcuno moltiplicasse per 100
        NVIDIA peserebbe il 444% del fondo.
        """
        s = self.p.parse_payload(self.meta, self.text)
        self.assertAlmostEqual(s.holdings[0].weight, 4.443, places=5)
        self.assertLess(max(h.weight for h in s.holdings), 100.0)
        # le 12 righe sono un estratto: la somma deve essere plausibile ma < 100
        self.assertTrue(0 < s.sum_weights < 100)

    def test_vanguard_non_pubblica_isin_dei_titoli(self):
        """Limite reale della fonte: nessun ISIN di titolo, mai inventato."""
        s = self.p.parse_payload(self.meta, self.text)
        self.assertTrue(all(h.security_isin is None for h in s.holdings))
        self.assertTrue(all(h.sedol for h in s.holdings))
        self.assertTrue(any("SEDOL" in w for w in s.warnings))

    def test_due_classi_alphabet_restano_separate(self):
        """GOOGL e GOOG hanno lo stesso issuerName ma SEDOL diversi.

        Il parser NON deve fonderle: sono strumenti distinti (requisito #5).
        """
        s = self.p.parse_payload(self.meta, self.text)
        alpha = [h for h in s.holdings if h.name == "Alphabet Inc"]
        self.assertEqual(len(alpha), 2)
        self.assertEqual({h.sedol for h in alpha}, {"BYVY8G0", "BYY88Y7"})
        self.assertEqual({h.ticker for h in alpha}, {"GOOGL", "GOOG"})

    def test_si_usa_la_colonna_GICS_quando_c_e(self):
        """Il programma aggrega su GICS e Vanguard pubblica entrambe le colonne.

        REGRESSIONE DEL 16/09/2026: prima si seguiva la dichiarazione del fondo
        ("ICB Sectors") e si leggeva la colonna ICB, che contiene sottosettori
        ("Technology Hardware & Equipment", "Personal Goods", "Oil, Gas &
        Coal"). Su IE00BK5BQY34 il **40% del fondo** finiva in "non
        classificato". La colonna GICS e' gia' la tassonomia di destinazione.
        """
        s = self.p.parse_payload(self.meta, self.text)
        nvidia = s.holdings[0]
        self.assertEqual(nvidia.sector_raw, "Information Technology")
        self.assertEqual(nvidia.sector_normalized, "Information Technology")
        self.assertEqual(nvidia.sector_origin, DataOrigin.NORMALIZED)
        # nessuna riga azionaria deve restare senza settore
        senza = [h for h in s.holdings if not h.sector_normalized]
        self.assertEqual(senza, [], f"righe senza settore: {[h.name for h in senza]}")

    def test_tipi_di_strumento_dichiarati_da_vanguard(self):
        """I future su indice non sono azioni, e la valuta non e' un titolo.

        REGRESSIONE DEL 16/09/2026: 'DE.IND' (future STOXX EUROPE 600) e 'CRNY'
        (Euro) venivano classificati "ignoto" e quindi trattati come titoli:
        finivano nell'elenco delle aziende e nel paese dell'exchange (Germania,
        perche' Eurex). Su IE00BK5BQY34 gonfiavano la Germania di 0,36 punti.
        """
        from app.models.core import AssetType
        from app.providers.vanguard import SECURITY_TYPES
        self.assertIs(SECURITY_TYPES["EQ.STOCK"], AssetType.EQUITY)
        self.assertIs(SECURITY_TYPES["EQ.REIT"], AssetType.EQUITY)
        self.assertIs(SECURITY_TYPES["EQ.PREF"], AssetType.EQUITY)
        self.assertIs(SECURITY_TYPES["DE.IND"], AssetType.FUTURE)
        self.assertIs(SECURITY_TYPES["CRNY"], AssetType.CASH)
        for tipo in (AssetType.FUTURE, AssetType.CASH):
            self.assertIn(tipo, {AssetType.FUTURE, AssetType.CASH})

    def test_paesi_normalizzati_da_iso2(self):
        s = self.p.parse_payload(self.meta, self.text)
        by_ticker = {h.ticker: h for h in s.holdings}
        self.assertEqual(by_ticker["2330"].country_normalized, "Taiwan")
        self.assertEqual(by_ticker["005930"].country_normalized, "South Korea")
        self.assertEqual(by_ticker["ASML"].country_normalized, "Netherlands")
        self.assertEqual(by_ticker["HSBA"].country_normalized, "United Kingdom")

    def test_discrepanza_conteggio_segnalata(self):
        """La fonte dichiara 4285 holdings, la fixture ne ha 12: va segnalato."""
        s = self.p.parse_payload(self.meta, self.text)
        self.assertTrue(any("4285" in w for w in s.warnings))

    def test_json_non_valido(self):
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.meta, "<html>errore</html>")

    def test_struttura_inattesa(self):
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.meta, json.dumps({"data": {"funds": []}}))

    def test_errori_graphql_propagati(self):
        payload = json.dumps({"errors": [{"message": "x-consumer-id must be provided"}]})
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.meta, payload)

    def test_holdings_vuote_sollevano(self):
        payload = json.dumps({"data": {"funds": [],
                                       "borHoldings": [{"holdings": {"items": []}}]}})
        with self.assertRaises(ProviderError):
            self.p.parse_payload(self.meta, payload)

    def test_consumer_id_dichiarato(self):
        """Senza X-Consumer-ID l'endpoint risponde 400: il valore non va perso."""
        self.assertEqual(CONSUMER_ID, "uk2")


class TestFileEuropeoReale(unittest.TestCase):
    """Righe vere del fondo europeo, con i casi che hanno prodotto i difetti.

    Fixture: 12 righe catturate il 16/09/2026 da IE00BK5BQY34 (portId 9682),
    valori non ritoccati. Coprono azioni, REIT, azioni di risparmio, future su
    indice, valuta e la doppia riga Roche.
    """

    ISIN = "IE00BK5BQY34"

    def setUp(self):
        from app.providers.vanguard import VanguardProvider
        self.p = VanguardProvider(HttpClient(), None)
        self.meta = ETFMetadata(isin=self.ISIN, provider_key="9682")
        self.snap = self.p.parse_payload(
            self.meta, (FIX / "vanguard_holdings_europe.json").read_text(encoding="utf-8"))

    def _riga(self, nome: str, indice: int = 0):
        righe = [h for h in self.snap.holdings if h.name.startswith(nome)]
        self.assertTrue(righe, f"riga {nome!r} assente")
        return righe[indice]

    def test_pesi_identici_al_file_dell_emittente(self):
        """Il dato pubblicato da Vanguard e quello letto devono coincidere."""
        self.assertAlmostEqual(self._riga("ASML").weight, 5.62252, places=5)
        self.assertAlmostEqual(self._riga("Roche", 0).weight, 2.65472, places=5)
        self.assertAlmostEqual(self._riga("Siemens AG").weight, 2.10339, places=5)

    def test_future_su_indice_non_sono_titoli(self):
        fut = self._riga("STOXX EUROPE 600")
        self.assertEqual(fut.asset_type, AssetType.FUTURE)
        self.assertFalse(fut.is_security())

    def test_valuta_classificata_come_cassa(self):
        euro = self._riga("Euro")
        self.assertEqual(euro.asset_type, AssetType.CASH)
        self.assertFalse(euro.is_security())

    def test_reit_e_azioni_di_risparmio_restano_azioni(self):
        self.assertEqual(self._riga("Unibail").asset_type, AssetType.EQUITY)
        self.assertEqual(self._riga("VOLKSWAGEN").asset_type, AssetType.EQUITY)

    def test_settori_gics_su_tutte_le_righe_azionarie(self):
        senza = [h.name for h in self.snap.holdings
                 if h.is_security() and not h.sector_normalized]
        self.assertEqual(senza, [], f"righe azionarie senza settore: {senza}")
        self.assertEqual(self._riga("ASML").sector_normalized, "Information Technology")
        # Henkel: GICS dice Consumer Staples, ICB dice Chemicals. Si usa GICS.
        self.assertEqual(self._riga("HENKEL").sector_raw, "Consumer Staples")

    def test_le_due_righe_roche_restano_due_titoli_distinti(self):
        """Sedol diversi: certificato di partecipazione e azione al portatore."""
        roche = [h for h in self.snap.holdings if h.name.startswith("Roche")]
        self.assertEqual(len(roche), 2)
        self.assertNotEqual(roche[0].sedol, roche[1].sedol)

    def test_i_future_non_finiscono_nel_paese_dell_exchange(self):
        """I future STOXX sono quotati a Eurex e Vanguard li marca 'DE': se
        entrassero nel look-through gonfierebbero la Germania di 0,36 punti."""
        from datetime import date as _date
        from app.analytics.aggregation import analyse
        from app.models.core import Portfolio, PortfolioPosition
        from app.data_quality.validation import classify_basket
        from app.models.core import ReplicationMethod
        # nel flusso reale la classificazione del paniere avviene dopo il parse
        self.snap.basket_kind, _ = classify_basket(self.snap, ReplicationMethod.UNKNOWN)
        pf = Portfolio(positions=[PortfolioPosition(self.ISIN, 10_000.0)])
        res = analyse(pf, {self.ISIN: self.snap}, today=_date(2026, 9, 16))
        germania = next((b.exposure for b in res.countries if b.label == "Germany"), 0.0)
        atteso = 10_000.0 * (2.10339 + 0.16160 + 0.11775) / 100.0
        self.assertAlmostEqual(germania, atteso, places=4)
        nomi = {c.name.upper() for c in res.companies}
        self.assertFalse([n for n in nomi if "STOXX" in n],
                         "un future su indice non e' un'azienda")
