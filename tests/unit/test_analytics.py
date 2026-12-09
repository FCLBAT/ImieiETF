"""Test di normalizzazione, deduplicazione e aggregazione look-through."""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import unittest
from datetime import date

from app.analytics.aggregation import UNCLASSIFIED, analyse, company_weight
from app.analytics.dedup import (
    base_company_name, company_key, security_key, share_class_label,
)
from app.analytics.normalization import (
    GICS_SECTORS, country_iso2, normalize_country, normalize_sector,
)
from app.models.core import (
    AssetType, BasketKind, Holding, HoldingsSnapshot, Portfolio, PortfolioPosition,
    ReplicationMethod,
)


def H(name, w, isin=None, ctry="United States", sect="Information Technology",
      at=AssetType.EQUITY, tick=None, etf="E"):
    return Holding(etf_isin=etf, name=name, weight=w, security_isin=isin,
                   country_raw=ctry, country_normalized=normalize_country(ctry),
                   sector_raw=sect, sector_normalized=normalize_sector(sect),
                   asset_type=at, ticker=tick)


def snap(etf, holdings, d=date(2026, 9, 10), kind=BasketKind.PORTFOLIO,
         repl=ReplicationMethod.PHYSICAL):
    return HoldingsSnapshot(etf_isin=etf, holdings=holdings, holdings_date=d,
                            basket_kind=kind, replication=repl)


class TestNormalizzazioneGeografica(unittest.TestCase):
    def test_varianti_stati_uniti(self):
        for v in ["US", "USA", "U.S.", "United States", "united states of america",
                  "Stati Uniti"]:
            self.assertEqual(normalize_country(v), "United States", msg=v)
        self.assertEqual(country_iso2("United States"), "US")

    def test_giurisdizioni_non_fuse(self):
        self.assertEqual(normalize_country("Hong Kong"), "Hong Kong")
        self.assertEqual(normalize_country("China"), "China")
        self.assertEqual(normalize_country("Taiwan"), "Taiwan")
        self.assertNotEqual(normalize_country("Hong Kong"), normalize_country("China"))

    def test_valori_non_paese(self):
        for v in ["Cash and/or Derivatives", "-", "", "N/A", "Other", None]:
            self.assertIsNone(normalize_country(v), msg=repr(v))

    def test_lingue_diverse(self):
        self.assertEqual(normalize_country("Paesi Bassi"), "Netherlands")
        self.assertEqual(normalize_country("Deutschland"), "Germany")
        self.assertEqual(normalize_country("Giappone"), "Japan")


class TestNormalizzazioneSettoriale(unittest.TestCase):
    def test_sinonimi_tecnologia(self):
        for v in ["Information Technology", "Technology", "IT", "Info Tech",
                  "Semiconductors & Semiconductor Equipment", "Software"]:
            self.assertEqual(normalize_sector(v), "Information Technology", msg=v)

    def test_comunicazioni(self):
        for v in ["Communication", "Communication Services", "Telecommunications"]:
            self.assertEqual(normalize_sector(v), "Communication Services", msg=v)

    def test_settori_mancanti_non_inventati(self):
        for v in ["-", "", "N/A", "Cash", "Unknown", None]:
            self.assertIsNone(normalize_sector(v), msg=repr(v))

    def test_tassonomia_standard(self):
        self.assertEqual(len(GICS_SECTORS), 11)
        self.assertIn("Real Estate", GICS_SECTORS)


class TestDeduplicazione(unittest.TestCase):
    def test_stessa_azienda_nomi_diversi(self):
        nomi = ["APPLE INC", "Apple Inc.", "APPLE", "Apple Inc", "Apple"]
        basi = {base_company_name(n) for n in nomi}
        self.assertEqual(len(basi), 1, basi)

    def test_congiunzione_appesa_dopo_il_suffisso_legale(self):
        """'JPMORGAN CHASE & CO' non deve diventare 'jpmorgan chase and'.

        Regressione: la rimozione di 'co' lasciava appesa la congiunzione, con
        due effetti - un nome storpiato a video e un confronto piu' fragile fra
        una fonte che scrive '& Co' e una che non lo scrive.
        """
        self.assertEqual(base_company_name("JPMORGAN CHASE & CO"), "jpmorgan chase")
        self.assertEqual(base_company_name("JPMorgan Chase"), "jpmorgan chase")
        self.assertEqual(base_company_name("THE COCA-COLA COMPANY"), "coca cola")

    def test_congiunzioni_interne_non_vengono_toccate(self):
        """Solo quelle in testa o in coda: 'Bank of America' resta intero."""
        self.assertEqual(base_company_name("BANK OF AMERICA CORP"), "bank of america")
        self.assertEqual(base_company_name("PROCTER & GAMBLE CO"), "procter and gamble")

    def test_share_class_riconosciute(self):
        self.assertEqual(share_class_label("ALPHABET CLASS A"), "A")
        self.assertEqual(share_class_label("Alphabet Inc. Class C"), "C")
        self.assertIsNone(share_class_label("APPLE INC"))

    def test_share_class_separate_a_livello_titolo(self):
        a = H("ALPHABET CLASS A", 1, "US02079K3059")
        c = H("ALPHABET CLASS C", 1, "US02079K1079")
        self.assertNotEqual(security_key(a), security_key(c))

    def test_share_class_unite_a_livello_societa(self):
        a = H("ALPHABET CLASS A", 1, "US02079K3059")
        c = H("ALPHABET CLASS C", 1, "US02079K1079")
        self.assertEqual(company_key(a), company_key(c))

    def test_societa_simili_non_unite(self):
        a = H("APPLE INC", 1, "US0378331005")
        b = H("APPLE HOSPITALITY REIT INC", 1, "US03784Y2000")
        self.assertNotEqual(company_key(a), company_key(b))

    def test_priorita_identificatori(self):
        self.assertEqual(security_key(H("X", 1, "US0378331005"))[0], "isin")
        h = Holding(etf_isin="E", name="X", weight=1, ticker="AAPL", exchange="NASDAQ")
        self.assertEqual(security_key(h)[0], "ticker_exchange")
        h2 = Holding(etf_isin="E", name="X", weight=1, ticker="AAPL",
                     country_normalized="United States")
        self.assertEqual(security_key(h2)[0], "ticker_country")
        h3 = Holding(etf_isin="E", name="Solo Nome SpA", weight=1)
        self.assertEqual(security_key(h3)[0], "name")


class TestAggregazione(unittest.TestCase):
    def setUp(self):
        self.s1 = snap("IE00AAA", [
            H("APPLE INC", 5.0, "US0378331005", etf="IE00AAA"),
            H("ALPHABET CLASS A", 3.0, "US02079K3059", etf="IE00AAA"),
            H("ALPHABET CLASS C", 2.0, "US02079K1079", etf="IE00AAA"),
            H("TOYOTA MOTOR", 1.0, "JP3633400001", "Japan",
              "Consumer Discretionary", etf="IE00AAA"),
            H("USD CASH", 0.5, None, None, None, AssetType.CASH, etf="IE00AAA"),
            H("SENZA SETTORE", 1.0, "IT0000000009", "Italy", None, etf="IE00AAA"),
        ])
        self.s2 = snap("IE00BBB", [
            H("Apple Inc.", 3.0, None, "United States", "Information Technology",
              AssetType.EQUITY, "AAPL", etf="IE00BBB"),
            H("NVIDIA", 4.0, "US67066G1040", etf="IE00BBB"),
        ])
        self.pf = Portfolio(positions=[PortfolioPosition("IE00AAA", 20000),
                                       PortfolioPosition("IE00BBB", 30000)])

    def test_esposizione_per_azienda_somma_fra_etf(self):
        """ETF1 20.000 x 5% = 1.000 ; ETF2 30.000 x 3% = 900 ; totale 1.900."""
        res = analyse(self.pf, {"IE00AAA": self.s1, "IE00BBB": self.s2},
                      today=date(2026, 9, 12))
        apple = next(c for c in res.companies if c.name.lower().startswith("apple"))
        self.assertAlmostEqual(apple.exposure, 1900.0, places=6)
        self.assertEqual(apple.etf_count, 2)
        self.assertAlmostEqual(company_weight(res, apple.exposure), 3.8, places=6)

    def test_dettaglio_contributi_per_etf(self):
        res = analyse(self.pf, {"IE00AAA": self.s1, "IE00BBB": self.s2})
        apple = next(c for c in res.companies if c.name.lower().startswith("apple"))
        per_etf = {c.etf_isin: c.exposure for c in apple.contributions}
        self.assertAlmostEqual(per_etf["IE00AAA"], 1000.0, places=6)
        self.assertAlmostEqual(per_etf["IE00BBB"], 900.0, places=6)

    def test_share_class_consolidate_con_dettaglio(self):
        res = analyse(self.pf, {"IE00AAA": self.s1, "IE00BBB": self.s2})
        alpha = next(c for c in res.companies if "alphabet" in c.name.lower())
        self.assertAlmostEqual(alpha.exposure, 1000.0, places=6)
        self.assertEqual(len(alpha.securities), 2)
        self.assertEqual({s.share_class for s in alpha.securities}, {"A", "C"})

    def test_cassa_esclusa_dalle_aziende(self):
        res = analyse(self.pf, {"IE00AAA": self.s1, "IE00BBB": self.s2})
        self.assertAlmostEqual(res.non_security_exposure, 20000 * 0.005, places=6)
        self.assertFalse(any("CASH" in c.name.upper() for c in res.companies))

    def test_settore_mancante_non_normalizzato_a_zero(self):
        res = analyse(self.pf, {"IE00AAA": self.s1, "IE00BBB": self.s2})
        unc = next(b for b in res.sectors if b.label == UNCLASSIFIED)
        self.assertAlmostEqual(unc.exposure, 20000 * 0.01, places=6)
        self.assertLess(res.coverage_sector, res.coverage_company)

    def test_geografia_dalle_holdings(self):
        res = analyse(self.pf, {"IE00AAA": self.s1, "IE00BBB": self.s2})
        labels = {b.label for b in res.countries}
        self.assertIn("United States", labels)
        self.assertIn("Japan", labels)
        self.assertIn("Italy", labels)

    def test_etf_sintetico_escluso_con_avviso(self):
        s3 = snap("LU00CCC", [H("ASML", 50.0, "NL0010273215", "Netherlands",
                                etf="LU00CCC")],
                  kind=BasketKind.SUBSTITUTE_BASKET, repl=ReplicationMethod.SYNTHETIC)
        pf = Portfolio(positions=list(self.pf.positions) +
                       [PortfolioPosition("LU00CCC", 10000)])
        res = analyse(pf, {"IE00AAA": self.s1, "IE00BBB": self.s2, "LU00CCC": s3})
        self.assertAlmostEqual(res.excluded_value, 10000.0, places=6)
        self.assertFalse(any("asml" in c.name.lower() for c in res.companies))
        self.assertTrue(any("LU00CCC" in w for w in res.warnings))

    def test_etf_mancante_conta_come_escluso(self):
        res = analyse(self.pf, {"IE00AAA": self.s1})
        self.assertAlmostEqual(res.excluded_value, 30000.0, places=6)
        self.assertEqual(len(res.etfs), 2)

    def test_copertura_non_normalizzata_a_100(self):
        res = analyse(self.pf, {"IE00AAA": self.s1, "IE00BBB": self.s2})
        self.assertLess(res.coverage_company, 100.0)
        totale_paesi = sum(b.exposure for b in res.countries)
        self.assertAlmostEqual(totale_paesi, sum(c.exposure for c in res.companies),
                               places=6)

    def test_posizioni_negative(self):
        s = snap("IE00NEG", [H("LONG", 105.0, "US0378331005", etf="IE00NEG"),
                             H("SHORT", -5.0, "US67066G1040", etf="IE00NEG")])
        pf = Portfolio(positions=[PortfolioPosition("IE00NEG", 10000)])
        res = analyse(pf, {"IE00NEG": s})
        short = next(c for c in res.companies if c.exposure < 0)
        self.assertAlmostEqual(short.exposure, -500.0, places=6)


if __name__ == "__main__":
    unittest.main()


class TestTipiDiStrumentoDaiNomiReali(unittest.TestCase):
    """Nomi presi dai file veri degli emittenti, non inventati.

    REGRESSIONE DEL 16/09/2026: le azioni privilegiate ("-PFD") e le ricevute
    di deposito ("-ADR") non erano riconosciute come azioni e restavano di tipo
    ignoto. Misurato su due file Amundi di ETF azionari: 19 righe.
    """

    def test_azioni_privilegiate_e_adr_sono_azioni(self):
        from app.models.core import AssetType
        from app.utils.parsing import classify_asset_type
        for nome in ("VOLKSWAGEN AG-PFD", "PETROBRAS - PETROLEO BRAS-PFD",
                     "SAMSUNG ELECTRONICS - PFD NV", "HENKEL AG & CO KGAA VOR-PFD",
                     "SARTORIUS PFD", "CIA ENERGETICA MINAS GERAIS-ADR",
                     "GRUPO DE INV SURAMERICANA-PFD"):
            self.assertEqual(classify_asset_type(None, name=nome), AssetType.EQUITY, nome)

    def test_cassa_e_derivati_restano_tali(self):
        from app.models.core import AssetType
        from app.utils.parsing import classify_asset_type
        self.assertEqual(classify_asset_type("CRNY", name="Euro"), AssetType.UNKNOWN)
        self.assertEqual(classify_asset_type(None, name="EUR/DKK FWD 20260916"),
                         AssetType.FUTURE)
        self.assertEqual(classify_asset_type("Cash Collateral and Margins"),
                         AssetType.CASH)


class TestObbligazioniSenzaSettore(unittest.TestCase):
    """Un titolo di Stato non ha un settore GICS: non e' un dato mancante.

    Su un ETF Amundi di titoli di Stato la fonte scrive "Government" e il
    100% del fondo finiva in "Non classificato", come se mancasse qualcosa.
    Ora ha una riga propria che dice come stanno le cose.
    """

    def test_riga_dedicata_alle_obbligazioni(self):
        from datetime import date
        from app.analytics.aggregation import BOND_NO_SECTOR, UNCLASSIFIED, analyse
        from app.models.core import (
            AssetType, BasketKind, Holding, HoldingsSnapshot, Portfolio,
            PortfolioPosition, ReplicationMethod,
        )
        hs = [Holding(etf_isin="LU0000000000", name="BTPS 3.85 09/30", weight=60.0,
                      asset_type=AssetType.BOND, sector_raw="Government"),
              Holding(etf_isin="LU0000000000", name="APPLE INC", weight=40.0,
                      asset_type=AssetType.EQUITY, sector_raw="Information Technology",
                      sector_normalized="Information Technology")]
        snap = HoldingsSnapshot(etf_isin="LU0000000000", holdings=hs,
                                holdings_date=date(2026, 9, 14),
                                basket_kind=BasketKind.PORTFOLIO,
                                replication=ReplicationMethod.PHYSICAL)
        pf = Portfolio(positions=[PortfolioPosition("LU0000000000", 1000.0)])
        # Dalla 1.4.0 un ETF che l'emittente dichiara AZIONARIO resta tutto nella
        # parte azionaria: le poche obbligazioni che contiene hanno la loro riga.
        res = analyse(pf, {"LU0000000000": snap}, today=date(2026, 9, 16),
                      dichiarate={"LU0000000000": "Equity"})
        etichette = {b.label: b.exposure for b in res.sectors}
        self.assertIn(BOND_NO_SECTOR, etichette)
        self.assertAlmostEqual(etichette[BOND_NO_SECTOR], 600.0, places=4)
        self.assertNotIn(UNCLASSIFIED, etichette)
        # la copertura settoriale resta onesta: le obbligazioni non sono "note"
        self.assertAlmostEqual(res.coverage_sector, 40.0, places=4)

    def test_etf_misto_diviso_fra_le_due_parti(self):
        """1.4.0: senza classe dichiarata, 60% obbligazioni + 40% azioni = ETF misto.

        Le azioni vanno nella parte azionaria, le obbligazioni in quella
        obbligazionaria; nessuna delle due finisce fra i settori GICS.
        """
        from datetime import date
        from app.analytics.aggregation import BOND_NO_SECTOR, analyse
        from app.models.core import (
            AssetType, BasketKind, Holding, HoldingsSnapshot, Portfolio,
            PortfolioPosition, ReplicationMethod,
        )
        hs = [Holding(etf_isin="LU0000000000", name="BTPS 3.85 09/30", weight=60.0,
                      asset_type=AssetType.BOND, sector_raw="Government",
                      country_normalized="Italy", bond_sector="government"),
              Holding(etf_isin="LU0000000000", name="APPLE INC", weight=40.0,
                      asset_type=AssetType.EQUITY, sector_raw="Information Technology",
                      sector_normalized="Information Technology")]
        snap = HoldingsSnapshot(etf_isin="LU0000000000", holdings=hs,
                                holdings_date=date(2026, 9, 14),
                                basket_kind=BasketKind.PORTFOLIO,
                                replication=ReplicationMethod.PHYSICAL)
        pf = Portfolio(positions=[PortfolioPosition("LU0000000000", 1000.0)])
        res = analyse(pf, {"LU0000000000": snap}, today=date(2026, 9, 16))
        self.assertEqual(res.etfs[0].classe, "misto")
        etichette = {b.label: b.exposure for b in res.sectors}
        self.assertEqual(etichette, {"Information Technology": 400.0})
        self.assertNotIn(BOND_NO_SECTOR, etichette)
        self.assertAlmostEqual(res.equity_value, 400.0)
        self.assertAlmostEqual(res.bond_value, 600.0)
        self.assertAlmostEqual(res.bond.esposizione_titoli, 600.0)
        self.assertEqual([(v.etichetta, v.esposizione) for v in res.bond.paesi],
                         [("Italy", 600.0)])
        # coperture azionarie sulla sola parte azionaria
        self.assertAlmostEqual(res.coverage_sector, 100.0, places=4)


class TestOmonimieStoxx600(unittest.TestCase):
    """Regressione: nomi reali di LU0908500753 (Amundi Core Stoxx Europe 600).

    La diagnostica di tools/confronta_etf.py raggruppava per PRIMA PAROLA e
    quindi dichiarava unite societa' che il programma tiene giustamente
    separate (Banco Santander con Banco Bilbao, le quattro "Deutsche", le
    quattro "L'..."). Questo test fissa il comportamento corretto: societa'
    diverse che iniziano con la stessa parola NON condividono la chiave.
    """

    def _h(self, nome: str, isin: str):
        from app.models.core import AssetType, Holding
        return Holding(etf_isin="LU0908500753", name=nome, weight=1.0,
                       security_isin=isin, asset_type=AssetType.EQUITY)

    def test_societa_diverse_con_stessa_prima_parola_restano_separate(self):
        from app.analytics.dedup import company_key
        gruppi = [
            [("BANCO SANTANDER SA MADRID", "ES0113900J37"),
             ("BANCO BILBAO VIZCAYA ARGENTA", "ES0113211835")],
            [("DEUTSCHE BANK AG-REGISTERED", "DE0005140008"),
             ("DEUTSCHE POST AG-REG", "DE0005552004"),
             ("DEUTSCHE BOERSE AG", "DE0005810055"),
             ("DEUTSCHE TELEKOM AG-REG", "DE0005557508")],
            [("AIR LIQUIDE SA", "FR0000120073"),
             ("AIRBUS SE", "NL0000235190")],
            [("SWISS RE AG", "CH0126881561"),
             ("SWISSCOM AG-REG", "CH0008742519"),
             ("SWISS LIFE HOLDING AG-REG", "CH0014852781")],
        ]
        for nomi in gruppi:
            chiavi = {company_key(self._h(n, i)) for n, i in nomi}
            self.assertEqual(len(chiavi), len(nomi),
                             f"chiavi accorpate per errore: {nomi} -> {chiavi}")

    def test_share_class_della_stessa_societa_restano_unite(self):
        from app.analytics.dedup import company_key
        # Controprova: rendere piu' severa la separazione non deve rompere
        # l'unione legittima delle share class della stessa societa'.
        a = self._h("ALPHABET INC-CL A", "US02079K3059")
        c = self._h("ALPHABET INC-CL C", "US02079K1079")
        self.assertEqual(company_key(a), company_key(c))


class TestOmonimieStrutturali(unittest.TestCase):
    """Regressione con numeri noti: Heineken NV e Heineken Holding NV.

    Trovato su LU0908500753 (Amundi Core Stoxx Europe 600, dato del
    16/09/2026): il file dell'emittente contiene HEINEKEN NV allo 0,1490% e
    HEINEKEN HOLDING NV allo 0,0573%. Sono due societa' quotate distinte
    (NL0000009165 e NL0000008977) e l'emittente le elenca separate; il
    programma le univa in una riga sola da 0,2063% perche' 'holding' veniva
    rimosso come suffisso legale.
    """

    def _snap(self):
        from app.models.core import (
            AssetType, BasketKind, Holding, HoldingsSnapshot, ReplicationMethod,
        )
        hs = [
            Holding(etf_isin="LU0908500753", name="HEINEKEN NV", weight=0.1490,
                    security_isin="NL0000009165", asset_type=AssetType.EQUITY,
                    country_normalized="Netherlands",
                    sector_normalized="Consumer Staples"),
            Holding(etf_isin="LU0908500753", name="HEINEKEN HOLDING NV", weight=0.0573,
                    security_isin="NL0000008977", asset_type=AssetType.EQUITY,
                    country_normalized="Netherlands",
                    sector_normalized="Consumer Staples"),
            Holding(etf_isin="LU0908500753", name="ASML HOLDING NV", weight=4.0860,
                    security_isin="NL0010273215", asset_type=AssetType.EQUITY,
                    country_normalized="Netherlands",
                    sector_normalized="Information Technology"),
        ]
        return HoldingsSnapshot(etf_isin="LU0908500753", holdings=hs,
                                holdings_date=date(2026, 9, 16),
                                basket_kind=BasketKind.PORTFOLIO,
                                replication=ReplicationMethod.PHYSICAL)

    def test_le_due_heineken_restano_due_righe(self):
        from app.models.core import Portfolio, PortfolioPosition
        pf = Portfolio(positions=[PortfolioPosition("LU0908500753", 100_000.0)])
        res = analyse(pf, {"LU0908500753": self._snap()}, today=date(2026, 9, 18))
        per_nome = {c.name: c.exposure for c in res.companies}
        self.assertIn("Heineken", per_nome)
        self.assertIn("Heineken Holding", per_nome)
        self.assertAlmostEqual(per_nome["Heineken"], 149.0, places=4)
        self.assertAlmostEqual(per_nome["Heineken Holding"], 57.3, places=4)
        # e ASML, che 'holding' ce l'ha nel nome ufficiale senza omonimi, resta una
        self.assertAlmostEqual(per_nome["Asml"], 4086.0, places=4)

    def test_niente_ambiguita_niente_disambiguazione(self):
        """Senza omonimi la chiave resta quella normale: nessuna frammentazione
        fra fonti che scrivono 'ASML Holding NV' e fonti che scrivono 'ASML NV'."""
        from app.analytics.dedup import company_key, resolve_company_keys
        from app.models.core import AssetType, Holding
        a = Holding(etf_isin="A", name="ASML HOLDING NV", weight=1.0,
                    security_isin="NL0010273215", asset_type=AssetType.EQUITY)
        b = Holding(etf_isin="B", name="ASML NV", weight=1.0,
                    security_isin="NL0010273215", asset_type=AssetType.EQUITY)
        m = resolve_company_keys([a, b])
        self.assertEqual(m[id(a)], m[id(b)])
        self.assertEqual(m[id(a)], company_key(a))


class TestEtichetteItaliane(unittest.TestCase):
    """Le etichette mostrate devono essere quelle che usa l'emittente italiano.

    Il nome canonico interno resta in inglese (e' la chiave di riconciliazione
    fra fonti); solo la visualizzazione e' tradotta. Confrontare a schermo
    "Utilities" con "Servizi" del report Amundi costringeva a tradurre a mente.
    """

    def test_tutti_i_settori_gics_hanno_un_nome_italiano(self):
        from app.analytics.normalization import GICS_SECTORS, SETTORI_IT, settore_it
        for g in GICS_SECTORS:
            self.assertIn(g, SETTORI_IT, f"settore senza traduzione: {g}")
            self.assertTrue(settore_it(g))

    def test_tutti_i_paesi_canonici_hanno_un_nome_italiano(self):
        from app.analytics.normalization import (
            _COUNTRY_LOOKUP, PAESI_IT, paese_it,
        )
        for c in sorted(set(_COUNTRY_LOOKUP.values())):
            self.assertIn(c, PAESI_IT, f"paese senza traduzione: {c}")
            self.assertTrue(paese_it(c))

    def test_nomi_come_li_scrive_amundi(self):
        from app.analytics.normalization import paese_it, settore_it
        self.assertEqual(paese_it("United Kingdom"), "Regno Unito")
        self.assertEqual(paese_it("Netherlands"), "Paesi Bassi")
        self.assertEqual(paese_it("Switzerland"), "Svizzera")
        self.assertEqual(settore_it("Health Care"), "Sanità")
        self.assertEqual(settore_it("Utilities"), "Servizi di pubblica utilità")
        self.assertEqual(settore_it("Information Technology"),
                         "Tecnologia dell'informazione")

    def test_etichetta_sconosciuta_resta_invariata(self):
        from app.analytics.aggregation import BOND_NO_SECTOR, UNCLASSIFIED
        from app.analytics.normalization import paese_it, settore_it
        # Le righe speciali del programma non sono paesi/settori e non vanno tradotte
        self.assertEqual(paese_it(UNCLASSIFIED), UNCLASSIFIED)
        self.assertEqual(settore_it(BOND_NO_SECTOR), BOND_NO_SECTOR)
        self.assertEqual(paese_it(None), "")
