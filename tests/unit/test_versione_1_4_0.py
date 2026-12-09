"""Versione 1.4.0: ETF obbligazionari, scheda del singolo ETF, dati sempre aggiornati.

I file in tests/fixtures/obb_* sono file REALI scaricati dagli emittenti il
26-28/10/2026 (quelli grandi ridotti alle prime righe, senza modificarle).
Nessun test usa la rete.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import re
import sqlite3
import tempfile
import unittest
import warnings
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from app.analytics.aggregation import analyse
from app.analytics.classe import classe_dichiarata, classifica
from app.analytics.normalization import (
    SOVRANAZIONALE, anni_alla_scadenza, categoria_obbligazionaria_it, fascia_scadenza,
    is_sovranazionale, normalize_bond_sector, normalize_country, normalize_rating, paese_it,
)
from app.analytics.obbligazioni import SENZA_RATING, analizza
from app.analytics.scheda_etf import costruisci_scheda
from app.models.core import (
    AssetType, BasketKind, ClasseETF, DataOrigin, ETFMetadata, Holding, HoldingsSnapshot,
    Portfolio, PortfolioPosition, ReplicationMethod,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures"
OGGI = date(2026, 10, 28)


def _isin_del_file(prefisso: str, estensione: str, ripiego: str) -> str:
    """L'ISIN scritto nel nome del file reale ``<prefisso><ISIN><estensione>`` di
    tests/fixtures, dove i file ci sono. Altrimenti (repository pubblico) ``ripiego``,
    un altro ETF vero dello stesso emittente e dello stesso tipo: i test che leggono il
    file sono saltati, gli altri usano solo il codice."""
    for f in sorted(FIX.glob(prefisso + "*" + estensione)):
        codice = f.name[len(prefisso):-len(estensione)]
        if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", codice):
            return codice
    return ripiego


#: un ETF a scadenza di iShares (titoli di Stato USA) e un ETF a scadenza di titoli di
#: Stato dell'area euro di Amundi: quelli dei file reali
ISIN_OBB_ISHARES = _isin_del_file("obb_ishares_", ".json", "IE00004FVB93")
ISIN_OBB_AMUNDI = _isin_del_file("obb_amundi_", ".json", "LU1287023185")


def _bond_weight(snap, condizione) -> float:
    b = [h for h in snap.holdings if h.asset_type == AssetType.BOND]
    tot = sum(h.weight for h in b)
    return 100.0 * sum(h.weight for h in b if condizione(h)) / tot if tot else 0.0


# ------------------------------------------------------------ file reali
def snap_ishares():
    from app.providers.ishares import ISharesProvider
    return ISharesProvider(None)._parse_json(
        ETFMetadata(isin=ISIN_OBB_ISHARES),
        (FIX / f"obb_ishares_{ISIN_OBB_ISHARES}.json").read_text(encoding="utf-8-sig"))


def pagina_obb_ishares() -> str:
    return (FIX / f"obb_ishares_pagina_{ISIN_OBB_ISHARES}.html").read_text(encoding="utf-8")


def snap_amundi():
    from app.providers.amundi import AmundiProvider
    return AmundiProvider(None).parse_payload(
        ETFMetadata(isin=ISIN_OBB_AMUNDI),
        (FIX / f"obb_amundi_{ISIN_OBB_AMUNDI}.json").read_text(encoding="utf-8"))


def snap_vanguard(isin="IE00BH04GL39"):
    from app.providers.vanguard import VanguardProvider
    d = json.loads((FIX / f"obb_vanguard_{isin}.json").read_text(encoding="utf-8"))
    return VanguardProvider(None)._build_snapshot(ETFMetadata(isin=isin), d["items"], {}, None)


def snap_spdr():
    from app.providers.spdr import SPDRProvider
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return SPDRProvider(None).parse_workbook(
            ETFMetadata(isin="IE00B6YX5F63"), (FIX / "obb_spdr_IE00B6YX5F63.xlsx").read_bytes())


def snap_xtrackers():
    from app.providers.xtrackers import XtrackersProvider
    p = XtrackersProvider.__new__(XtrackersProvider)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return p.parse_workbook(ETFMetadata(isin="LU0290355717"),
                                (FIX / "obb_xtrackers_LU0290355717.xlsx").read_bytes())


def snap_ubs():
    from app.providers.ubs import UBSProvider
    p = UBSProvider.__new__(UBSProvider)
    return p.parse_payload(ETFMetadata(isin="LU1324516050"),
                           (FIX / "obb_ubs_LU1324516050.json").read_text(encoding="utf-8"))


def _pronto(snap, *, data=OGGI):
    """Snapshot come lo salva il programma per un ETF a replica fisica."""
    snap.holdings_date = snap.holdings_date or data
    snap.download_timestamp = datetime(2026, 10, 28, 9)
    snap.basket_kind = BasketKind.PORTFOLIO
    snap.replication = ReplicationMethod.PHYSICAL
    return snap


class TestLetturaObbligazioniDaFileReali(unittest.TestCase):
    def test_ishares_scadenza_cedola_categoria_per_ogni_obbligazione(self):
        s = snap_ishares()
        bond = [h for h in s.holdings if h.asset_type == AssetType.BOND]
        self.assertGreater(len(bond), 20)
        self.assertEqual(_bond_weight(s, lambda h: h.maturity is not None), 100.0)
        self.assertEqual(_bond_weight(s, lambda h: h.coupon is not None), 100.0)
        self.assertEqual({h.bond_sector for h in bond}, {"government"})
        self.assertEqual({h.country_normalized for h in bond}, {"United States"})
        for h in bond:
            self.assertEqual(h.maturity_origin, DataOrigin.PROVIDER)
            self.assertEqual(h.maturity.year, 2029)          # ETF a scadenza 2029
            self.assertGreaterEqual(h.coupon, 0.0)
            self.assertLess(h.coupon, 20.0)                   # percentuale, non frazione

    def test_amundi_scadenza_letta_dal_nome_e_marcata(self):
        s = snap_amundi()
        bond = [h for h in s.holdings if h.asset_type == AssetType.BOND]
        con = [h for h in bond if h.maturity is not None]
        self.assertGreater(len(con), len(bond) / 2)
        for h in con:
            # letta da un testo della fonte: NORMALIZED, non "da altri emittenti"
            self.assertEqual(h.maturity_origin, DataOrigin.NORMALIZED)
            self.assertIsNotNone(h.coupon)
        self.assertTrue(any("dal nome del titolo" in w for w in s.warnings))
        self.assertEqual({h.bond_sector for h in bond}, {"government"})

    def test_amundi_nome_senza_data_completa_non_inventa(self):
        from app.providers.amundi import scadenza_cedola_dal_nome
        self.assertEqual(scadenza_cedola_dal_nome("FRANCE OAT 2.5% 25May30"),
                         (date(2030, 5, 25), 2.5))
        self.assertEqual(scadenza_cedola_dal_nome("BTP 2030"), (None, None))
        self.assertEqual(scadenza_cedola_dal_nome("ITALY BTP 3.5%"), (None, None))
        self.assertEqual(scadenza_cedola_dal_nome(None), (None, None))

    def test_vanguard_righe_fi_sono_obbligazioni(self):
        s = snap_vanguard()
        tipi = {h.asset_type for h in s.holdings}
        self.assertIn(AssetType.BOND, tipi)
        self.assertNotIn(AssetType.UNKNOWN, tipi)
        bond = [h for h in s.holdings if h.asset_type == AssetType.BOND]
        self.assertTrue(all(h.maturity and h.coupon is not None for h in bond))
        self.assertEqual({h.bond_sector for h in bond}, {"government"})
        # le righe di cambio a pronti (CT.SPOT) non sono titoli
        spot = [h for h in s.holdings if "spot" in (h.name or "").lower()
                or h.asset_type == AssetType.FUTURE]
        self.assertTrue(all(not h.is_security() for h in spot))

    def test_vanguard_aggregato_categorie_e_sovranazionali(self):
        s = snap_vanguard("IE00BG47KH54")
        bond = [h for h in s.holdings if h.asset_type == AssetType.BOND]
        cat = {h.bond_sector for h in bond}
        self.assertIn("securitized", cat)                  # FI.MBS / FI.ABS
        self.assertIn("government_related", cat)           # FI.MUNI
        self.assertIn("government", cat)
        snat = [h for h in bond if (h.country_raw or "").upper() == "SNAT"]
        self.assertTrue(snat)
        for h in snat:                                     # BEI, Banca mondiale...
            self.assertIsNone(h.country_normalized)
            self.assertTrue(is_sovranazionale(h.country_raw))
        self.assertNotIn(AssetType.UNKNOWN, {h.asset_type for h in s.holdings})

    def test_spdr_obbligazioni_con_scadenza(self):
        s = snap_spdr()
        bond = [h for h in s.holdings if h.asset_type == AssetType.BOND]
        self.assertGreater(len(bond), 50)
        self.assertEqual(_bond_weight(s, lambda h: h.maturity is not None), 100.0)
        self.assertEqual(_bond_weight(s, lambda h: h.country_normalized is not None), 100.0)
        self.assertTrue(all(h.security_isin for h in bond))
        self.assertTrue(all(h.sedol != "-" for h in bond))

    def test_xtrackers_rating_e_categoria(self):
        s = snap_xtrackers()
        self.assertGreater(_bond_weight(s, lambda h: h.rating), 70.0)
        self.assertGreater(_bond_weight(s, lambda h: h.bond_sector == "government"), 70.0)
        for h in s.holdings:
            if h.rating:
                self.assertIsNotNone(normalize_rating(h.rating), h.rating)

    def test_ubs_scadenza_e_cedola(self):
        s = snap_ubs()
        bond = [h for h in s.holdings if h.asset_type == AssetType.BOND]
        self.assertEqual(len(bond), 40)
        self.assertTrue(all(h.maturity and h.coupon is not None for h in bond))
        self.assertTrue(all(h.country_normalized is None for h in bond))   # UBS non lo pubblica


class TestNormalizzazioneObbligazioni(unittest.TestCase):
    def test_rating_due_scale(self):
        casi = {"Aaa": "AAA", "Aa2": "AA", "A1": "A", "Baa3": "BBB", "Ba1": "BB", "B2": "B",
                "Caa1": "CCC e inferiori", "AAA": "AAA", "AA-": "AA", "BBB+": "BBB",
                "BB": "BB", "CCC": "CCC e inferiori", "A": "A", "B": "B"}
        for grezzo, atteso in casi.items():
            self.assertEqual(normalize_rating(grezzo), atteso, grezzo)
        for vuoto in ("NR", "", "-", "WR", None, "Not Rated", "xyz"):
            self.assertIsNone(normalize_rating(vuoto), vuoto)

    def test_categorie_dalle_etichette_degli_emittenti(self):
        self.assertEqual(normalize_bond_sector("Treasury"), "government")
        self.assertEqual(normalize_bond_sector("Banking"), "corporate_financial")
        self.assertEqual(normalize_bond_sector("Owned No Guarantee"), "government_related")
        self.assertEqual(normalize_bond_sector(None, tipo="FI.MBS"), "securitized")
        self.assertEqual(normalize_bond_sector("Sovereign", tipo="FI.NONUS_GOV", paese_raw="SNAT"),
                         "supranational")
        self.assertIsNone(normalize_bond_sector(None))
        self.assertEqual(categoria_obbligazionaria_it(None), "Non classificato")

    def test_fasce_di_scadenza(self):
        self.assertEqual(fascia_scadenza(anni_alla_scadenza(date(2027, 3, 1), OGGI)),
                         "Entro 1 anno")
        self.assertEqual(fascia_scadenza(3.0), "3-5 anni")
        self.assertEqual(fascia_scadenza(40), "Oltre 30 anni")
        self.assertEqual(fascia_scadenza(-0.1), "Entro 1 anno")
        self.assertEqual(fascia_scadenza(None), "Scadenza non disponibile")

    def test_paesi_degli_emittenti_di_obbligazioni(self):
        casi = {"Slovak Republic": "Slovakia", "Croatia (Hrvatska)": "Croatia",
                "Kazakhstan": "Kazakhstan", "British Virgin Islands": "British Virgin Islands",
                "Côte d'Ivoire": "Ivory Coast", "Namibia": "Namibia"}
        for grezzo, atteso in casi.items():
            self.assertEqual(normalize_country(grezzo), atteso, grezzo)
        for non_paese in ("SNAT", "and", "NA"):
            self.assertIsNone(normalize_country(non_paese), non_paese)
        self.assertEqual(paese_it(SOVRANAZIONALE), "Sovranazionale")
        self.assertEqual(paese_it("Slovakia"), "Slovacchia")


class TestClasseETF(unittest.TestCase):
    def test_classe_dichiarata(self):
        self.assertIs(classe_dichiarata("Fixed Income"), ClasseETF.OBBLIGAZIONARIO)
        self.assertIs(classe_dichiarata("Reddito Fisso"), ClasseETF.OBBLIGAZIONARIO)
        self.assertIs(classe_dichiarata("Obbligazionario"), ClasseETF.OBBLIGAZIONARIO)
        self.assertIs(classe_dichiarata("Azioni"), ClasseETF.AZIONARIO)
        self.assertIs(classe_dichiarata("Equity"), ClasseETF.AZIONARIO)
        self.assertIs(classe_dichiarata("Money Market"), ClasseETF.MONETARIO)
        self.assertIs(classe_dichiarata("Multi Asset"), ClasseETF.MISTO)
        self.assertIsNone(classe_dichiarata(None))
        self.assertIsNone(classe_dichiarata("xyz"))

    def test_senza_dichiarazione_decide_la_composizione(self):
        e = classifica(None, snap_ishares())
        self.assertIs(e.classe, ClasseETF.OBBLIGAZIONARIO)
        self.assertIn("composizione", e.fonte.lower())

    def test_dichiarazione_contraddetta_genera_avviso(self):
        e = classifica("Equity", snap_ishares())
        self.assertIs(e.classe, ClasseETF.AZIONARIO)            # vale quanto dichiarato
        self.assertTrue(e.avviso)

    def test_parti(self):
        self.assertEqual(ClasseETF.OBBLIGAZIONARIO.parte, "obbligazioni")
        self.assertEqual(ClasseETF.MONETARIO.parte, "obbligazioni")
        self.assertEqual(ClasseETF.MISTO.parte, "righe")
        self.assertEqual(ClasseETF.AZIONARIO.parte, "azioni")


def _equity_snap(isin="IE00B4L5Y983"):
    return _pronto(HoldingsSnapshot(etf_isin=isin, holdings=[
        Holding(etf_isin=isin, name="Apple", weight=60.0, security_isin="US0378331005",
                country_normalized="United States", sector_normalized="Information Technology",
                asset_type=AssetType.EQUITY),
        Holding(etf_isin=isin, name="Nestle", weight=40.0, security_isin="CH0038863350",
                country_normalized="Switzerland", sector_normalized="Consumer Staples",
                asset_type=AssetType.EQUITY)]))


class TestAnalisiPortafoglioMisto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snaps = {"IE00B4L5Y983": _equity_snap(),
                     ISIN_OBB_ISHARES: _pronto(snap_ishares()),
                     "IE00B6YX5F63": _pronto(snap_spdr())}
        cls.pf = Portfolio([PortfolioPosition("IE00B4L5Y983", 6000.0),
                            PortfolioPosition(ISIN_OBB_ISHARES, 3000.0),
                            PortfolioPosition("IE00B6YX5F63", 1000.0)])
        cls.dich = {"IE00B4L5Y983": "Equity", ISIN_OBB_ISHARES: "Fixed Income",
                    "IE00B6YX5F63": "Fixed Income"}
        cls.res = analyse(cls.pf, cls.snaps, today=OGGI, dichiarate=cls.dich,
                          metriche_obbligazionarie={
                              ISIN_OBB_ISHARES: {"duration": 2.45, "rendimento": 4.79,
                                                 "fonte": "iShares", "data": OGGI},
                              "IE00B6YX5F63": {"duration": 1.82, "rendimento": 3.32,
                                               "fonte": "SPDR", "data": OGGI}})

    def test_le_due_parti_sommano_al_portafoglio(self):
        r = self.res
        self.assertAlmostEqual(r.equity_value, 6000.0)
        self.assertAlmostEqual(r.bond_value, 4000.0)
        self.assertAlmostEqual(r.equity_value + r.bond_value, r.portfolio_value)

    def test_paesi_e_settori_solo_parte_azionaria(self):
        r = self.res
        self.assertAlmostEqual(sum(b.exposure for b in r.countries), 6000.0, places=6)
        etichette = {b.label for b in r.countries}
        self.assertEqual(etichette, {"United States", "Switzerland"})
        self.assertNotIn("Obbligazioni (settore non applicabile)", {b.label for b in r.sectors})
        self.assertAlmostEqual(r.pct_azionaria(3600.0), 60.0)

    def test_parte_obbligazionaria(self):
        b = self.res.bond
        self.assertTrue(b.presente)
        self.assertAlmostEqual(b.valore, 4000.0)
        self.assertAlmostEqual(b.valore_analizzato, 4000.0)
        tot = b.esposizione_titoli + b.esposizione_non_titoli + b.esposizione_altro
        self.assertAlmostEqual(tot, 4000.0 * 0.999, delta=40.0)   # pesi reali ~100%
        paesi = {v.etichetta for v in b.paesi}
        self.assertIn("United States", paesi)
        self.assertTrue(paesi & {"Germany", "France", "Italy"})
        self.assertAlmostEqual(sum(v.esposizione for v in b.paesi), b.esposizione_titoli,
                               places=6)
        self.assertAlmostEqual(sum(v.esposizione for v in b.scadenze), b.esposizione_titoli,
                               places=6)
        self.assertAlmostEqual(b.copertura_vita, 100.0, places=6)
        # duration DICHIARATA, pesata per l'importo: (2.45*3000 + 1.82*1000) / 4000
        self.assertAlmostEqual(b.duration_media, (2.45 * 3000 + 1.82 * 1000) / 4000, places=6)
        self.assertAlmostEqual(b.rendimento_medio, (4.79 * 3000 + 3.32 * 1000) / 4000, places=6)
        self.assertEqual({e.isin for e in b.etf}, {ISIN_OBB_ISHARES, "IE00B6YX5F63"})

    def test_rating_dalla_pagina_se_le_posizioni_non_lo_hanno(self):
        snap = _pronto(snap_ishares())
        voci = [{"isin": ISIN_OBB_ISHARES, "nome": "x", "importo": 1000.0, "snap": snap,
                 "incluso": True}]
        senza = analizza(voci, oggi=OGGI)
        self.assertEqual([v.etichetta for v in senza.rating], [SENZA_RATING])
        con = analizza(voci, oggi=OGGI, rating_pubblicati={ISIN_OBB_ISHARES: [("AA", 99.73)]})
        self.assertEqual([v.etichetta for v in con.rating], ["AA"])
        self.assertAlmostEqual(con.rating[0].esposizione, con.esposizione_titoli, places=6)
        self.assertTrue(con.note)                    # dice da dove viene il rating

    def test_etf_escluso_non_scomposto(self):
        voci = [{"isin": "LU0000000001", "nome": "sintetico", "importo": 500.0, "snap": None,
                 "incluso": False}]
        a = analizza(voci, oggi=OGGI)
        self.assertAlmostEqual(a.valore_escluso, 500.0)
        self.assertEqual(a.esposizione_titoli, 0.0)

    def test_etf_misto_diviso_per_righe(self):
        isin = "IE00MISTO001"
        snap = _pronto(HoldingsSnapshot(etf_isin=isin, holdings=[
            Holding(etf_isin=isin, name="Apple", weight=60.0, security_isin="US0378331005",
                    country_normalized="United States", sector_normalized="Information Technology",
                    asset_type=AssetType.EQUITY),
            Holding(etf_isin=isin, name="BTP 2030", weight=40.0, security_isin="IT0005000001",
                    country_normalized="Italy", asset_type=AssetType.BOND,
                    maturity=date(2030, 1, 1), bond_sector="government")]))
        pf = Portfolio([PortfolioPosition(isin, 1000.0)])
        r = analyse(pf, {isin: snap}, today=OGGI, dichiarate={isin: "Multi Asset"})
        self.assertAlmostEqual(r.equity_value, 600.0)
        self.assertAlmostEqual(r.bond_value, 400.0)
        self.assertEqual([v.etichetta for v in r.bond.paesi], ["Italy"])
        # la parte obbligazionaria vale la sola quota in obbligazioni, non l'intero ETF
        self.assertAlmostEqual(r.bond.valore, 400.0)
        self.assertAlmostEqual(r.bond.valore_analizzato, 400.0)
        self.assertAlmostEqual(r.bond.esposizione_titoli, 400.0)
        self.assertAlmostEqual(r.bond.etf[0].importo, 400.0)
        self.assertAlmostEqual(r.bond.etf[0].quota_titoli, 100.0)
        self.assertAlmostEqual(r.equity_value + r.bond.valore, r.portfolio_value)


class TestSchedaETF(unittest.TestCase):
    def test_scheda_obbligazionaria_con_profilo(self):
        from app.emittente.profilo import da_pagina_ishares
        url = "https://www.ishares.com/it/investitore-privato/it/prodotti/1/x"
        prof = da_pagina_ishares(pagina_obb_ishares(), ISIN_OBB_ISHARES, url)
        meta = ETFMetadata(isin=ISIN_OBB_ISHARES, name="iShares iBonds Term $ Treasury",
                           provider="iShares / BlackRock", asset_class="Fixed Income",
                           replication=ReplicationMethod.PHYSICAL)
        s = costruisci_scheda(ISIN_OBB_ISHARES, importo=2000.0,
                              snap=_pronto(snap_ishares()), meta=meta, profilo=prof, oggi=OGGI)
        self.assertTrue(s.obbligazionario)
        self.assertTrue(s.composizione_mostrata)
        self.assertEqual(s.lingua_obiettivo, "it")
        self.assertTrue(s.obiettivo)
        self.assertTrue(s.sintesi)
        etichette = dict(s.dati_chiave)
        self.assertIn("TER", " ".join(etichette))
        self.assertTrue(s.scadenze)
        self.assertEqual(s.rating[0].etichetta, "AA")          # dalla pagina del fondo
        self.assertTrue(s.rating_da_pagina)
        self.assertAlmostEqual(sum(p.valore for p in s.posizioni), 2000.0 * s.somma_pesi / 100,
                               places=4)

    def test_scheda_azionaria(self):
        meta = ETFMetadata(isin="IE00B4L5Y983", name="Azionario", asset_class="Equity",
                           replication=ReplicationMethod.PHYSICAL)
        s = costruisci_scheda("IE00B4L5Y983", importo=1000.0, snap=_equity_snap(), meta=meta,
                              oggi=OGGI)
        self.assertFalse(s.obbligazionario)
        self.assertEqual([v.etichetta for v in s.paesi][:1], ["Stati Uniti"])
        self.assertAlmostEqual(s.paesi[0].valore, 600.0)
        self.assertTrue(s.settori)

    def test_sintetico_non_mostra_la_composizione(self):
        snap = _equity_snap("LU0000000001")
        snap.basket_kind = BasketKind.SUBSTITUTE_BASKET
        snap.replication = ReplicationMethod.SYNTHETIC
        meta = ETFMetadata(isin="LU0000000001", name="Swap", asset_class="Equity",
                           replication=ReplicationMethod.SYNTHETIC)
        s = costruisci_scheda("LU0000000001", importo=1000.0, snap=snap, meta=meta, oggi=OGGI)
        self.assertFalse(s.composizione_mostrata)
        self.assertTrue(s.motivo_non_mostrata)
        self.assertEqual(s.posizioni, [])

    def test_senza_dati_non_si_rompe(self):
        s = costruisci_scheda("IE00B4L5Y983", importo=1000.0, oggi=OGGI)
        self.assertFalse(s.composizione_mostrata)


class TestProfiloEmittente(unittest.TestCase):
    def test_ishares_pagina_reale(self):
        from app.emittente.profilo import da_pagina_ishares
        p = da_pagina_ishares(pagina_obb_ishares(), ISIN_OBB_ISHARES,
                              "https://www.ishares.com/it/x")
        self.assertEqual(p.ter, 0.1)
        self.assertEqual(p.duration, 2.45)
        self.assertEqual(p.rendimento, 4.79)
        self.assertEqual(p.replica, "Fisico")
        self.assertEqual(p.rating_fondo, [("AA", 99.73)])
        self.assertIn("2029", p.indice)
        self.assertEqual(p.data_metriche, date(2026, 10, 27))

    def test_spdr_pagina_reale(self):
        from app.emittente.profilo import da_pagina_spdr
        p = da_pagina_spdr((FIX / "obb_spdr_pagina_IE00B6YX5F63.html").read_text(
            encoding="utf-8"), "IE00B6YX5F63", "https://www.ssga.com/x")
        self.assertEqual(p.ter, 0.15)
        self.assertEqual(p.duration, 1.82)
        self.assertEqual(p.rendimento, 3.32)
        self.assertIn("Euro 1-3 Year", p.indice)

    def test_amundi_obiettivo_in_italiano(self):
        from app.emittente.profilo import da_amundi
        d = json.loads((FIX / "obb_amundi_profilo.json").read_text(encoding="utf-8"))
        p = da_amundi(d["products"][0]["characteristics"], "LU1931975152", "https://x")
        self.assertEqual(p.lingua_obiettivo, "it")
        self.assertEqual(p.ter, 0.05)
        self.assertEqual(p.classe, "Fixed Income")

    def test_json_andata_e_ritorno(self):
        from app.emittente.profilo import ProfiloETF, da_pagina_ishares
        p = da_pagina_ishares(pagina_obb_ishares(), ISIN_OBB_ISHARES,
                              "https://www.ishares.com/it/x")
        q = ProfiloETF.from_json(p.to_json())
        self.assertEqual(q, p)

    def test_ripartizioni_obbligazionarie_della_pagina(self):
        from app.emittente.pagina_ishares import ripartizioni_obbligazionarie
        rating, scadenze, quando = ripartizioni_obbligazionarie(pagina_obb_ishares())
        self.assertEqual(rating, [("AA", 99.73)])
        self.assertAlmostEqual(sum(p for _, p in scadenze), 99.72, places=2)
        self.assertEqual(quando, date(2026, 10, 27))


class TestDatiSempreAggiornati(unittest.TestCase):
    def test_richieste_senza_cache_intermedie(self):
        from app.networking.http import HttpClient
        h = HttpClient()
        try:
            intest = h.session.headers
            self.assertEqual(intest.get("Cache-Control"), "no-cache")
            self.assertEqual(intest.get("Pragma"), "no-cache")
        finally:
            close = getattr(h, "close", None)
            if close:
                close()

    def _resolver(self, cached):
        from app.providers.resolver import Resolver
        r = Resolver.__new__(Resolver)
        r.store = mock.Mock()
        r.store.get_metadata.return_value = cached
        prov = mock.Mock()
        prov.display_name = cached.provider if cached else "iShares / BlackRock"
        prov.key = "ishares"
        r.providers = [prov]
        r.last_resolve_blocked = []
        return r, prov

    def test_metadati_recenti_non_si_rileggono(self):
        cached = ETFMetadata(isin="IE00B4L5Y983", provider="iShares / BlackRock",
                             provider_key="x", name="Vecchio")
        cached.aggiornato_il = datetime.now() - timedelta(hours=2)
        r, prov = self._resolver(cached)
        self.assertIs(r.resolve("IE00B4L5Y983"), cached)
        prov.resolve_etf.assert_not_called()

    def test_metadati_vecchi_si_rileggono_e_tengono_i_campi_mancanti(self):
        cached = ETFMetadata(isin="IE00B4L5Y983", provider="iShares / BlackRock",
                             provider_key="x", name="Vecchio", asset_class="Equity")
        cached.aggiornato_il = datetime.now() - timedelta(hours=30)
        r, prov = self._resolver(cached)
        prov.resolve_etf.return_value = ETFMetadata(isin="IE00B4L5Y983", provider_key="x",
                                                    name="Nuovo nome")
        nuovo = r.resolve("IE00B4L5Y983")
        self.assertEqual(nuovo.name, "Nuovo nome")
        self.assertEqual(nuovo.asset_class, "Equity")       # non perso
        r.store.save_metadata.assert_called_once()

    def test_fonte_che_non_risponde_tiene_i_metadati_salvati(self):
        cached = ETFMetadata(isin="IE00B4L5Y983", provider="iShares / BlackRock",
                             provider_key="x", name="Vecchio")
        cached.aggiornato_il = None
        r, prov = self._resolver(cached)
        prov.resolve_etf.side_effect = RuntimeError("offline")
        self.assertIs(r.resolve("IE00B4L5Y983"), cached)

    def test_isin_sconosciuto_riscarica_i_cataloghi_una_volta(self):
        r, prov = self._resolver(None)
        isin = "IE00BK5BQT80"
        prov.resolve_etf.side_effect = [None, ETFMetadata(isin=isin, provider_key="k")]
        r.store.provider_index_age_hours.return_value = 12.0
        meta = r.resolve(isin)
        self.assertIsNotNone(meta)
        prov._ensure_index.assert_called_once_with(force=True)
        # una seconda richiesta nella stessa sessione non riscarica di nuovo
        prov.resolve_etf.side_effect = None
        prov.resolve_etf.return_value = None
        r.store.get_metadata.return_value = None
        self.assertIsNone(r.resolve(isin))
        prov._ensure_index.assert_called_once()

    def test_catalogo_recente_non_si_riscarica(self):
        r, prov = self._resolver(None)
        prov.resolve_etf.return_value = None
        r.store.provider_index_age_hours.return_value = 1.0
        self.assertIsNone(r.resolve("IE00BK5BQT80"))
        prov.resolve_etf.assert_called()
        prov._ensure_index.assert_not_called()

    def test_controllo_all_avvio(self):
        from app.service import AppService
        s = AppService.__new__(AppService)
        ora = datetime(2026, 10, 28, 15, 0)
        for ultimo, atteso in ((None, True), (datetime(2026, 10, 27, 23, 0), True),
                               (datetime(2026, 10, 28, 8, 0), True),
                               (datetime(2026, 10, 28, 12, 0), False)):
            with mock.patch.object(AppService, "last_online_check", return_value=ultimo):
                self.assertEqual(s.serve_controllo_online(ora), atteso, ultimo)


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "p.db"

    def tearDown(self):
        self._tmp.cleanup()

    def test_campi_obbligazioni_salvati_e_riletti(self):
        from app.database.store import Store
        # prima il file dell'emittente, poi il database: se il file manca (repository
        # pubblico senza tests/fixtures) non resta un database aperto da chiudere
        snap = _pronto(snap_ishares())
        st = Store(self.path)
        snap.provider = "iShares / BlackRock"
        st.save_snapshot(snap)
        letto = st.latest_snapshot(ISIN_OBB_ISHARES)
        a = [h for h in snap.holdings if h.asset_type == AssetType.BOND]
        b = [h for h in letto.holdings if h.asset_type == AssetType.BOND]
        self.assertEqual(len(a), len(b))
        for x, y in zip(a, b):
            self.assertEqual((x.maturity, x.coupon, x.bond_sector, x.maturity_origin),
                             (y.maturity, y.coupon, y.bond_sector, y.maturity_origin))
        st.close()

    def test_database_precedente_riceve_le_colonne(self):
        from app.database.store import Store
        st = Store(self.path)
        st.close()
        c = sqlite3.connect(self.path)
        for col in ("maturity", "coupon", "rating", "bond_sector"):
            c.execute(f"ALTER TABLE holding DROP COLUMN {col}")
        c.commit()
        c.close()
        st = Store(self.path)
        colonne = {r[1] for r in st.conn.execute("PRAGMA table_info(holding)")}
        self.assertTrue({"maturity", "coupon", "rating", "bond_sector"} <= colonne)
        st.close()

    def test_profilo_salvato_con_eta(self):
        from app.database.store import Store
        from app.emittente.profilo import ProfiloETF
        st = Store(self.path)
        p = ProfiloETF(isin=ISIN_OBB_ISHARES, emittente="iShares", ter=0.1, duration=2.45)
        st.save_profilo(p)
        self.assertEqual(st.get_profilo(ISIN_OBB_ISHARES), p)
        self.assertLess(st.profilo_eta_ore(ISIN_OBB_ISHARES), 0.1)
        self.assertIsNone(st.get_profilo("IE00B4L5Y983"))
        st.close()

    def test_anagrafica_non_registra_dati_ricostruiti(self):
        from app.database.store import Store
        st = Store(self.path)
        isin = "IE00TEST0001"
        h1 = Holding(etf_isin=isin, name="Bund", weight=50.0, security_isin="DE0001102580",
                     country_normalized="Germany", asset_type=AssetType.BOND,
                     maturity=date(2032, 2, 15), coupon=0.0, bond_sector="government",
                     maturity_origin=DataOrigin.PROVIDER, bond_sector_origin=DataOrigin.PROVIDER)
        h2 = Holding(etf_isin=isin, name="OAT", weight=50.0, security_isin="FR0013508470",
                     country_normalized="France", asset_type=AssetType.BOND,
                     maturity=date(2030, 11, 25), bond_sector="government",
                     maturity_origin=DataOrigin.DERIVED, bond_sector_origin=DataOrigin.DERIVED)
        st.registra_anagrafica(HoldingsSnapshot(etf_isin=isin, holdings=[h1, h2]))
        dati = st.anagrafica_per_isin(["DE0001102580", "FR0013508470"])
        self.assertEqual(dati["DE0001102580"][0]["maturity"], "2032-02-15")
        oat = dati.get("FR0013508470") or [{}]
        self.assertIsNone(oat[0].get("maturity"))
        self.assertIsNone(oat[0].get("bond_sector"))
        st.close()


class TestExportConObbligazioni(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = TestAnalisiPortafoglioMisto
        t.setUpClass()
        cls.res, cls.snaps = t.res, t.snaps
        from app.analytics.controllo import riepiloga
        from app.exporters.dati_report import costruisci_dati
        cls.dati = costruisci_dati(cls.res, ctl=riepiloga(cls.res, today=OGGI),
                                   nome_portafoglio="Prova misto")
        cls.dir = Path(tempfile.mkdtemp())

    def test_dati_report(self):
        d = self.dati
        self.assertTrue(d.ha_obbligazioni)
        self.assertAlmostEqual(d.valore_azionario, 6000.0)
        testo = " ".join(d.sintesi())
        self.assertIn("Parte obbligazionaria", testo)
        self.assertIn("parte azionaria", testo)
        self.assertIn("duration media", testo)
        self.assertEqual({e.classe for e in d.etf}, {"Azionario", "Obbligazionario"})
        paesi = d.righe_obbligazioni("paesi")
        self.assertIn("Stati Uniti", [x.voce for x in paesi])
        self.assertAlmostEqual(sum(x.pct_obbligazioni for x in paesi), 100.0, places=6)
        self.assertAlmostEqual(d.paesi[0].pct_parte, 60.0)
        self.assertTrue(d.cifre_obbligazioni())

    def test_excel(self):
        from openpyxl import load_workbook
        from app.exporters.excel_export import export_excel
        p = export_excel(self.res, self.snaps, self.dir / "m.xlsx", dati=self.dati)
        wb = load_workbook(p)
        self.assertIn("Obbligazioni", wb.sheetnames)
        self.assertIn("Titoli obbligazionari", wb.sheetnames)
        ws = wb["Obbligazioni"]
        self.assertGreaterEqual(len(ws._charts), 4)
        nomi = set(ws.tables)
        self.assertTrue({"ObbPaesi", "ObbTipoEmittente", "ObbScadenze", "ObbRating", "ObbValute",
                         "ETFObbligazionari"} <= nomi)
        port = wb["Portafoglio"]
        self.assertEqual(port.cell(4, 15).value, "Nome breve")      # usato dal grafico
        self.assertEqual(port.cell(4, 16).value, "Tipo di ETF")
        valori = {port.cell(r, 16).value for r in range(5, 8)}
        self.assertEqual(valori, {"Azionario", "Obbligazionario"})
        self.assertEqual(wb["Paesi"].cell(4, 8).value, "% della parte azionaria")
        titoli = wb["Titoli obbligazionari"]
        self.assertGreater(titoli.max_row, 100)
        # nessun nome di tabella ripetuto (Excel rifiuterebbe il file)
        tutte = [n for w in wb.worksheets for n in w.tables]
        self.assertEqual(len(tutte), len(set(tutte)))

    def test_excel_senza_obbligazioni_invariato(self):
        from openpyxl import load_workbook
        from app.exporters.excel_export import export_excel
        pf = Portfolio([PortfolioPosition("IE00B4L5Y983", 1000.0)])
        snaps = {"IE00B4L5Y983": _equity_snap()}
        res = analyse(pf, snaps, today=OGGI, dichiarate={"IE00B4L5Y983": "Equity"})
        wb = load_workbook(export_excel(res, snaps, self.dir / "e.xlsx"))
        self.assertNotIn("Obbligazioni", wb.sheetnames)
        self.assertIsNone(wb["Paesi"].cell(4, 8).value)

    def test_csv(self):
        from app.exporters.csv_export import CSV_OBBLIGAZIONI, export_all
        out = self.dir / "csv"
        paths = export_all(self.res, self.snaps, out)
        nomi = {p.name for p in paths}
        self.assertTrue(set(CSV_OBBLIGAZIONI) <= nomi)
        righe = (out / "bond_breakdown.csv").read_text(encoding="utf-8-sig").splitlines()
        self.assertTrue(righe[0].startswith("dimension;label"))
        self.assertTrue(any(r.startswith("country;United States;Stati Uniti") for r in righe))
        etf = (out / "etfs.csv").read_text(encoding="utf-8-sig")
        self.assertIn("obbligazionario", etf)
        self.assertIn("MATURITY", (out / "holdings.csv").read_text(encoding="utf-8-sig")
                      .splitlines()[0])

    def test_pdf(self):
        try:
            import pdfminer.high_level as pm
            import reportlab  # noqa: F401
        except Exception:                                      # pragma: no cover
            self.skipTest("ReportLab o pdfminer non installati")
        from app.exporters.pdf_report import genera_report_pdf
        p = genera_report_pdf(self.dati, self.dir / "r.pdf")
        testo = " ".join(pm.extract_text(str(p)).split())
        for parte in ("4. Obbligazioni", "5. Le società", "6. Sovrapposizioni fra ETF",
                      "7. Stato dei dati e avvisi", "8. Fonti e note", "Parte obbligazionaria",
                      "Duration media", "Vita residua", "Tipo di emittente"):
            self.assertIn(parte, testo)


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------- interfaccia
try:
    import os as _os
    _os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QT = True
except Exception:                                      # pragma: no cover
    QT = False


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestInterfaccia140(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.gui.main_window import MainWindow
        from app.service import AppService
        cls.app = QApplication.instance() or QApplication([])
        t = TestAnalisiPortafoglioMisto
        t.setUpClass()
        svc = AppService.__new__(AppService)          # senza database ne' rete
        svc.portfolio, svc.snapshots, svc.reports = t.pf, t.snaps, {}
        svc.last_result = t.res
        cls.svc, cls.res, cls.snaps = svc, t.res, t.snaps
        cls.win = MainWindow(svc)
        cls.win._on_analysed(t.res)

    @classmethod
    def tearDownClass(cls):
        cls.win._busy = False
        cls.win.close()

    def test_scheda_obbligazioni_riempita(self):
        titoli = [self.win.tabs.tabText(i) for i in range(self.win.tabs.count())]
        self.assertIn("Obbligazioni", titoli)
        self.assertEqual(self.win.bond_etf_model.rowCount(), 2)
        _g, modello, _v, _n = self.win.bond_views["paesi"]
        self.assertGreater(modello.rowCount(), 3)
        self.assertGreater(self.win.bond_sec_model.rowCount(), 100)
        self.assertIn("Parte obbligazionaria", self.win.bond_head.text())

    def test_riquadri_delle_due_parti(self):
        self.assertIn("60,0%", self.win.cards["parte_az"].value.text())
        self.assertIn("40,0%", self.win.cards["parte_obb"].value.text())

    def test_colonna_tipo_nel_portafoglio(self):
        m = self.win.pf_model
        tipi = {m.object_at(i)[10] for i in range(m.rowCount())}
        self.assertEqual(tipi, {"Azionario", "Obbligazionario"})

    def test_finestra_dettaglio_obbligazionario_e_azionario(self):
        from app.gui.scheda_etf_dialog import ETFDetailDialog
        meta = ETFMetadata(isin=ISIN_OBB_ISHARES, name="iShares 2029", asset_class="Fixed Income",
                           replication=ReplicationMethod.PHYSICAL)
        s = costruisci_scheda(ISIN_OBB_ISHARES, importo=3000.0, snap=self.snaps[ISIN_OBB_ISHARES],
                              meta=meta, oggi=OGGI)
        d = ETFDetailDialog(s, "EUR", self.win)
        schede = [d.schede.tabText(i) for i in range(d.schede.count())]
        # dalla 1.6.0 in fondo c'e' sempre "Fonti e qualità"
        self.assertEqual(schede, ["Descrizione", "Titoli", "Paesi", "Tipo di emittente",
                                  "Scadenze", "Rating", "Valute", "Fonti e qualità"])
        d.close()
        meta = ETFMetadata(isin="IE00B4L5Y983", name="Azionario", asset_class="Equity",
                           replication=ReplicationMethod.PHYSICAL)
        s = costruisci_scheda("IE00B4L5Y983", importo=6000.0, snap=self.snaps["IE00B4L5Y983"],
                              meta=meta, oggi=OGGI)
        d = ETFDetailDialog(s, "EUR", self.win)
        schede = [d.schede.tabText(i) for i in range(d.schede.count())]
        self.assertEqual(schede, ["Descrizione", "Posizioni", "Paesi", "Settori",
                                  "Concentrazione", "Fonti e qualità"])
        d.close()

    def test_qualita_dati_con_parte_obbligazionaria(self):
        testo = self.win.quality.toPlainText()
        self.assertIn("Copertura della parte obbligazionaria", testo)
        self.assertIn("Obbligazionario", testo)

    def test_doppio_clic_sulla_riga_apre_il_dettaglio(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        vista = self.win.pf_view
        self.win.resize(1440, 900)
        self.win.show()
        self.app.processEvents()
        chiamate = []
        with mock.patch.object(self.win, "on_dettaglio_etf",
                               side_effect=lambda isin=None: chiamate.append(isin)):
            indice = self.win._indice_vista_pf(1, 1)
            centro = vista.visualRect(indice).center()
            # come il mouse vero: pressione, rilascio, doppio clic (Qt emette
            # doubleClicked solo se la pressione era sulla stessa riga)
            QTest.mouseClick(vista.viewport(), Qt.MouseButton.LeftButton, pos=centro)
            QTest.mouseDClick(vista.viewport(), Qt.MouseButton.LeftButton, pos=centro)
        self.assertEqual(chiamate, [self.win.pf_model.object_at(1)[0]])
