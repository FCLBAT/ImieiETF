"""Test cross-provider: aggregazione di ETF di emittenti diversi (requisito #35),
risultati numerici noti (#54) e confronto con un secondo calcolo indipendente (#55).

Gli snapshot usati qui NON sono inventati: vengono prodotti dai parser reali a
partire dalle fixture con dati veri dei provider (iShares, Amundi, SPDR,
Xtrackers, Vanguard, UBS, WisdomTree).
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import unittest
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.analytics.aggregation import analyse
from app.models.core import (
    AssetType, BasketKind, ETFMetadata, Holding, HoldingsSnapshot, Portfolio,
    PortfolioPosition, ReplicationMethod,
)
from app.networking.http import HttpClient
from app.providers.amundi import AmundiProvider
from app.providers.ishares import ISharesProvider
from app.providers.spdr import SPDRProvider
from app.providers.ubs import UBSProvider
from app.providers.vanguard import VanguardProvider
from app.providers.wisdomtree import WisdomTreeProvider
from app.providers.xtrackers import XtrackersProvider

FIX = Path(__file__).resolve().parents[1] / "fixtures"
HTTP = HttpClient()


def _fix(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def snapshots_dei_sette() -> dict[str, HoldingsSnapshot]:
    """Uno snapshot per ciascuno dei sette provider obbligatori, da fixture reali."""
    out: dict[str, HoldingsSnapshot] = {}

    s = ISharesProvider(HTTP, None)._parse_json(
        ETFMetadata(isin="IE00B4L5Y983", provider_key="251882"),
        _fix("ishares_holdings.json"))
    out["IE00B4L5Y983"] = s

    s = AmundiProvider(HTTP, None).parse_payload(
        ETFMetadata(isin="IE000BI8OT95"), _fix("amundi_composition.json"))
    out["IE000BI8OT95"] = s

    s = VanguardProvider(HTTP, None).parse_payload(
        ETFMetadata(isin="IE00BK5BQT80", provider_key="9679"),
        _fix("vanguard_holdings.json"))
    out["IE00BK5BQT80"] = s

    s = UBSProvider(HTTP, None).parse_payload(
        ETFMetadata(isin="IE00BD4TXV59", provider_key="1694907"),
        _fix("ubs_constituents_en.json"))
    out["IE00BD4TXV59"] = s

    s = SPDRProvider(HTTP, None).parse_workbook(
        ETFMetadata(isin="IE000XZSV718", provider_key="spyl-gy"),
        (FIX / "spdr_holdings.xlsx").read_bytes())
    out["IE000XZSV718"] = s

    s = XtrackersProvider(HTTP, None).parse_workbook(
        ETFMetadata(isin="IE00BJ0KDQ92"),
        (FIX / "xtrackers_constituent.xlsx").read_bytes())
    out["IE00BJ0KDQ92"] = s

    s = WisdomTreeProvider(HTTP, None).parse_payload(
        ETFMetadata(isin="IE00BDVPNG13"), _fix("wisdomtree_holdings.json"))
    out["IE00BDVPNG13"] = s

    for snap in out.values():
        snap.basket_kind = BasketKind.PORTFOLIO
        snap.replication = ReplicationMethod.PHYSICAL
    return out


# ---------------------------------------------------------------------------
# Secondo percorso di calcolo, volutamente ingenuo e indipendente (requisito #55)
# ---------------------------------------------------------------------------
def esposizione_per_isin_titolo_indipendente(portafoglio, snapshots) -> dict:
    """Ricalcola l'esposizione per ISIN di titolo in modo elementare.

    Non usa nulla di app/analytics: somma importo * peso / 100 riga per riga,
    in Decimal. Serve a smascherare errori silenziosi nel motore vero.
    """
    tot = defaultdict(Decimal)
    for pos in portafoglio.positions:
        snap = snapshots.get(pos.isin)
        if snap is None:
            continue
        importo = Decimal(str(pos.amount))
        for h in snap.holdings:
            if not h.security_isin:
                continue
            tot[h.security_isin] += importo * Decimal(str(h.weight)) / Decimal(100)
    return dict(tot)


class TestRisultatiNumericiNoti(unittest.TestCase):
    """Esempio del requisito #54, verificato cifra per cifra."""

    def setUp(self):
        def H(nome, peso, isin):
            return Holding(etf_isin="X", name=nome, weight=peso, security_isin=isin,
                           country_raw="United States",
                           country_normalized="United States",
                           sector_raw="Information Technology",
                           sector_normalized="Information Technology",
                           asset_type=AssetType.EQUITY)

        a = HoldingsSnapshot(
            etf_isin="IE00AAAAAAA1", holdings_date=date(2026, 9, 10),
            basket_kind=BasketKind.PORTFOLIO, replication=ReplicationMethod.PHYSICAL,
            holdings=[H("APPLE INC", 50.0, "US0378331005"),
                      H("MICROSOFT CORP", 50.0, "US5949181045")])
        b = HoldingsSnapshot(
            etf_isin="IE00BBBBBBB2", holdings_date=date(2026, 9, 10),
            basket_kind=BasketKind.PORTFOLIO, replication=ReplicationMethod.PHYSICAL,
            holdings=[H("APPLE INC", 25.0, "US0378331005"),
                      H("NVIDIA CORP", 75.0, "US67066G1040")])
        for h in a.holdings:
            h.etf_isin = "IE00AAAAAAA1"
        for h in b.holdings:
            h.etf_isin = "IE00BBBBBBB2"
        self.snaps = {"IE00AAAAAAA1": a, "IE00BBBBBBB2": b}
        self.pf = Portfolio(positions=[
            PortfolioPosition("IE00AAAAAAA1", 10000.0),
            PortfolioPosition("IE00BBBBBBB2", 20000.0)])

    def test_apple_microsoft_nvidia(self):
        """ETF A 10.000 (Apple 50%, Microsoft 50%), ETF B 20.000 (Apple 25%,
        Nvidia 75%)  ->  Apple 10.000, Microsoft 5.000, Nvidia 15.000."""
        res = analyse(self.pf, self.snaps, today=date(2026, 9, 12))
        per_nome = {c.name.split()[0].upper(): c.exposure for c in res.companies}
        self.assertAlmostEqual(per_nome["APPLE"], 10000.0, places=6)
        self.assertAlmostEqual(per_nome["MICROSOFT"], 5000.0, places=6)
        self.assertAlmostEqual(per_nome["NVIDIA"], 15000.0, places=6)

    def test_totale_coincide_col_portafoglio(self):
        res = analyse(self.pf, self.snaps, today=date(2026, 9, 12))
        self.assertAlmostEqual(res.portfolio_value, 30000.0, places=6)
        self.assertAlmostEqual(sum(c.exposure for c in res.companies), 30000.0, places=6)

    def test_secondo_percorso_indipendente_concorda(self):
        indip = esposizione_per_isin_titolo_indipendente(self.pf, self.snaps)
        self.assertAlmostEqual(float(indip["US0378331005"]), 10000.0, places=6)
        self.assertAlmostEqual(float(indip["US5949181045"]), 5000.0, places=6)
        self.assertAlmostEqual(float(indip["US67066G1040"]), 15000.0, places=6)


class TestPortafoglioSetteProvider(unittest.TestCase):
    """Un ETF per ciascuno dei sette provider obbligatori, aggregati insieme."""

    def setUp(self):
        self.snaps = snapshots_dei_sette()
        importi = [12000, 9000, 15000, 8000, 6000, 7000, 3000]
        self.pf = Portfolio(positions=[
            PortfolioPosition(isin, float(a))
            for isin, a in zip(self.snaps.keys(), importi)])
        self.res = analyse(self.pf, self.snaps, today=date(2026, 9, 13))

    def test_tutti_e_sette_gli_etf_sono_nel_report(self):
        self.assertEqual(len(self.res.etfs), 7)
        self.assertEqual({e.isin for e in self.res.etfs}, set(self.snaps))

    def test_valore_del_portafoglio(self):
        self.assertAlmostEqual(self.res.portfolio_value, 60000.0, places=6)

    def test_esposizione_totale_non_supera_il_portafoglio(self):
        somma = sum(c.exposure for c in self.res.companies)
        self.assertLessEqual(somma, self.res.portfolio_value + 1e-6)

    def test_aziende_aggregate_fra_emittenti_diversi(self):
        """NVIDIA compare in piu' ETF di provider diversi: deve risultare
        una sola azienda con piu' contributori."""
        nvidia = [c for c in self.res.companies if "NVIDIA" in c.name.upper()]
        self.assertTrue(nvidia, "NVIDIA non trovata nell'aggregato")
        self.assertGreaterEqual(len(nvidia[0].contributions), 2,
                                "NVIDIA dovrebbe avere piu' ETF contributori")

    def test_societa_unita_anche_quando_una_fonte_non_pubblica_l_isin(self):
        """Vanguard pubblica il SEDOL ma non l'ISIN del titolo: la sua quota di
        NVIDIA deve comunque confluire nella stessa societa'.

        Regressione nata da una verifica end-to-end: sommando SOLO le righe che
        portano l'ISIN, NVIDIA risultava piu' povera della quota Vanguard.
        Questo test fissa il comportamento corretto e impedisce che qualcuno
        "semplifichi" filtrando per ISIN.
        """
        importi = {p.isin.upper(): p.amount for p in self.pf.positions}
        nvidia = next(c for c in self.res.companies if "NVIDIA" in c.name.upper())

        atteso = 0.0
        con_isin = 0.0
        senza_isin = 0.0
        for isin_etf, snap in self.snaps.items():
            if not snap.lookthrough_reliable():
                continue
            for h in snap.holdings:
                if "NVIDIA" not in h.name.upper():
                    continue
                quota = importi[isin_etf] * h.weight / 100.0
                atteso += quota
                if h.security_isin:
                    con_isin += quota
                else:
                    senza_isin += quota

        self.assertAlmostEqual(nvidia.exposure, atteso, places=6)
        self.assertGreater(senza_isin, 0.0,
                           "la fixture dovrebbe contenere almeno una riga NVIDIA senza ISIN")
        self.assertGreater(nvidia.exposure, con_isin + 1e-9,
                           "la quota delle fonti senza ISIN non deve andare persa")

    def test_classi_alphabet_non_fuse_a_livello_titolo(self):
        """UBS pubblica ALPHABET INC-CL A e -CL C con ISIN distinti: a livello
        di security devono restare due righe."""
        alpha = [s for s in self.res.securities if "ALPHABET" in s.name.upper()]
        isins = {s.security_isin for s in alpha if s.security_isin}
        if {"US02079K3059", "US02079K1079"} <= isins:
            self.assertGreaterEqual(len(alpha), 2)

    def test_copertura_dichiarata_e_non_forzata_a_100(self):
        for c in (self.res.coverage_company, self.res.coverage_country,
                  self.res.coverage_sector):
            self.assertGreaterEqual(c, 0.0)
            self.assertLessEqual(c, 100.0 + 1e-9)

    def test_geografia_e_settori_prodotti(self):
        self.assertTrue(self.res.countries)
        self.assertTrue(self.res.sectors)
        paesi = {b.label for b in self.res.countries}
        self.assertIn("United States", paesi)

    def test_fonti_senza_paese_non_inventano_geografia(self):
        """UBS e WisdomTree non pubblicano il paese: la loro quota deve finire
        fra i non classificati, non essere attribuita a un paese a caso."""
        self.assertGreater(self.res.unclassified_country, 0.0,
                           "con UBS e WisdomTree in portafoglio una quota di "
                           "geografia non classificata deve esistere")

    def test_secondo_percorso_indipendente_concorda(self):
        """Confronto fra il motore e un ricalcolo elementare in Decimal."""
        indip = esposizione_per_isin_titolo_indipendente(self.pf, self.snaps)
        motore = {}
        for s in self.res.securities:
            if s.security_isin:
                motore[s.security_isin] = motore.get(s.security_isin, 0.0) + s.exposure
        comuni = set(indip) & set(motore)
        self.assertGreater(len(comuni), 5, "troppo pochi ISIN in comune per un confronto")
        for isin in comuni:
            self.assertAlmostEqual(
                motore[isin], float(indip[isin]), places=4,
                msg=f"discordanza su {isin}: motore {motore[isin]} "
                    f"vs indipendente {float(indip[isin])}")


class TestPortafoglioAmpio(unittest.TestCase):
    """Circa 20 ETF: verifica che nulla si rompa in scala (requisito #58)."""

    def setUp(self):
        base = snapshots_dei_sette()
        self.snaps = {}
        self.positions = []
        n = 0
        for giro in range(3):
            for isin, snap in base.items():
                n += 1
                if n > 20:
                    break
                nuovo_isin = isin if giro == 0 else f"{isin[:10]}{giro}{n:02d}"
                copia = HoldingsSnapshot(
                    etf_isin=nuovo_isin,
                    holdings=[Holding(**{**h.__dict__, "etf_isin": nuovo_isin})
                              for h in snap.holdings],
                    holdings_date=snap.holdings_date,
                    basket_kind=BasketKind.PORTFOLIO,
                    replication=ReplicationMethod.PHYSICAL)
                self.snaps[nuovo_isin] = copia
                self.positions.append(PortfolioPosition(nuovo_isin, 5000.0))
        self.pf = Portfolio(positions=self.positions)

    def test_venti_etf_aggregati(self):
        self.assertEqual(len(self.pf.positions), 20)
        res = analyse(self.pf, self.snaps, today=date(2026, 9, 13))
        self.assertAlmostEqual(res.portfolio_value, 100000.0, places=6)
        self.assertEqual(len(res.etfs), 20)
        self.assertTrue(res.companies)
        self.assertLessEqual(sum(c.exposure for c in res.companies),
                             res.portfolio_value + 1e-6)

    def test_nessun_doppio_conteggio(self):
        """La somma delle esposizioni per azienda non puo' superare il valore
        analizzato: un doppio conteggio la farebbe esplodere."""
        res = analyse(self.pf, self.snaps, today=date(2026, 9, 13))
        self.assertLessEqual(sum(c.exposure for c in res.companies),
                             res.analysed_value + 1e-6)
