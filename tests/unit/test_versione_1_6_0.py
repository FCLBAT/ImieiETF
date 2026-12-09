"""Test della 1.6.0: contributi, riconciliazione, concentrazione, sovrapposizione,
replica dichiarata, natura e qualita' dei dati, leva, catalogo SPDR, scheda ETF.

I valori attesi sono calcolati A MANO nei commenti (non ricavati dal codice
sotto test): il test fallisce se il programma e il calcolo indipendente non
coincidono.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from app.analytics.aggregation import UNCLASSIFIED, analyse
from app.analytics.normalization import normalize_country, normalize_sector
from app.models.core import (
    AssetType, BasketKind, ETFMetadata, FetchStatus, Holding, HoldingsSnapshot, Portfolio,
    PortfolioPosition, ReplicationMethod,
)

OGGI = date(2026, 11, 20)


def H(name, w, isin=None, ctry="United States", sect="Information Technology",
      at=AssetType.EQUITY, etf="E"):
    return Holding(etf_isin=etf, name=name, weight=w, security_isin=isin,
                   country_raw=ctry, country_normalized=normalize_country(ctry) if ctry else None,
                   sector_raw=sect, sector_normalized=normalize_sector(sect) if sect else None,
                   asset_type=at)


def S(etf, holdings, kind=BasketKind.PORTFOLIO, repl=ReplicationMethod.PHYSICAL,
      d=OGGI, status=FetchStatus.OK):
    return HoldingsSnapshot(etf_isin=etf, holdings=holdings, holdings_date=d,
                            basket_kind=kind, replication=repl, status=status)


# ===================================================== contributi (requisito 7)
class TestContributiObbligatorio(unittest.TestCase):
    """ETF A 40% con tecnologia 25%, ETF B 60% con tecnologia 10%.

    Calcolo a mano: 0,4 x 0,25 = 0,10 -> 10 punti; 0,6 x 0,10 = 0,06 -> 6 punti;
    totale 16%; quote 10/16 = 62,5% e 6/16 = 37,5%.
    """

    def test_formule_pure(self):
        from app.analytics.contributi import contributi_pp
        c, tot, q = contributi_pp({"A": 0.40, "B": 0.60}, {"A": 0.25, "B": 0.10})
        self.assertAlmostEqual(c["A"], 10.0, places=12)
        self.assertAlmostEqual(c["B"], 6.0, places=12)
        self.assertAlmostEqual(tot, 16.0, places=12)
        self.assertAlmostEqual(q["A"], 62.5, places=12)
        self.assertAlmostEqual(q["B"], 37.5, places=12)

    def test_dall_analisi_completa(self):
        """Stesso caso passando da portafoglio, posizioni e aggregazione reali."""
        from app.analytics.contributi import contributi_categoria
        pf = Portfolio([PortfolioPosition("A", 40_000.0), PortfolioPosition("B", 60_000.0)])
        snaps = {
            "A": S("A", [H("Tech A", 25.0, "US0000000001", sect="Information Technology",
                           etf="A"),
                         H("Banca A", 75.0, "US0000000002", sect="Financials", etf="A")]),
            "B": S("B", [H("Tech B", 10.0, "US0000000003", sect="Information Technology",
                           etf="B"),
                         H("Salute B", 90.0, "US0000000004", sect="Health Care", etf="B")]),
        }
        res = analyse(pf, snaps, today=OGGI)
        cat = contributi_categoria(res, "settori", "Information Technology")
        self.assertAlmostEqual(cat.totale_pp, 16.0, places=9)
        per = {r.isin: r for r in cat.righe}
        self.assertAlmostEqual(per["A"].peso_portafoglio, 40.0, places=9)
        self.assertAlmostEqual(per["A"].peso_nella_categoria, 25.0, places=9)
        self.assertAlmostEqual(per["A"].contributo_pp, 10.0, places=9)
        self.assertAlmostEqual(per["B"].contributo_pp, 6.0, places=9)
        self.assertAlmostEqual(per["A"].quota_categoria, 62.5, places=9)
        self.assertAlmostEqual(per["B"].quota_categoria, 37.5, places=9)
        # riconciliazione con la tabella Settori (stessa analisi)
        bucket = next(b for b in res.sectors if b.label == "Information Technology")
        self.assertAlmostEqual(bucket.pct_of(res.portfolio_value), cat.totale_pp, places=9)
        self.assertAlmostEqual(cat.somma_contributi_pp, cat.totale_pp, places=9)
        # l'ETF che contribuisce di piu' e' il primo
        self.assertEqual(cat.righe[0].isin, "A")


class TestContributiCasiLimite(unittest.TestCase):
    def test_denominatore_nullo(self):
        from app.analytics.contributi import contributi_pp
        c, tot, q = contributi_pp({"A": 0.5, "B": 0.5}, {"A": 0.0, "B": 0.0})
        self.assertEqual(tot, 0.0)
        self.assertIsNone(q["A"])
        self.assertIsNone(q["B"])

    def test_segni_opposti(self):
        # A: 0,5 x 0,2 = +10 punti; B: 0,5 x (-0,1) = -5 punti; totale 5;
        # quote 10/5 = 200%, -5/5 = -100%
        from app.analytics.contributi import contributi_pp
        c, tot, q = contributi_pp({"A": 0.5, "B": 0.5}, {"A": 0.2, "B": -0.1})
        self.assertAlmostEqual(tot, 5.0)
        self.assertAlmostEqual(q["A"], 200.0)
        self.assertAlmostEqual(q["B"], -100.0)

    def test_parte_non_scomponibile_dichiarata(self):
        """Un ETF sintetico (escluso) resta nel denominatore e viene detto."""
        from app.analytics.contributi import contributi_categoria
        pf = Portfolio([PortfolioPosition("F", 50_000.0), PortfolioPosition("X", 50_000.0)])
        snaps = {
            "F": S("F", [H("Apple", 100.0, "US0378331005", etf="F")]),
            "X": S("X", [H("Siemens", 100.0, "DE0007236101", ctry="Germany",
                           sect="Industrials", etf="X")],
                   kind=BasketKind.SUBSTITUTE_BASKET, repl=ReplicationMethod.SYNTHETIC),
        }
        res = analyse(pf, snaps, today=OGGI)
        cat = contributi_categoria(res, "paesi", "United States")
        # 50.000 x 100% / 100.000 = 50% (non 100%: il sintetico resta al denominatore)
        self.assertAlmostEqual(cat.totale_pp, 50.0)
        self.assertAlmostEqual(cat.non_scomponibile_pp, 50.0)
        self.assertTrue(any("non si possono scomporre" in n for n in cat.note))
        # il paniere sostitutivo (Germania) NON compare fra i paesi
        self.assertNotIn("Germany", [b.label for b in res.countries])


class TestRiconciliazione(unittest.TestCase):
    """Voci + righe speciali = valore totale del portafoglio, al centesimo."""

    def test_somma_al_totale(self):
        from app.analytics.contributi import (
            RIGA_LIQUIDITA, RIGA_NON_ELENCATA, RIGA_NON_SCOMPONIBILE, righe_riconciliazione,
        )
        pf = Portfolio([PortfolioPosition("A", 10_000.0), PortfolioPosition("B", 20_000.0),
                        PortfolioPosition("C", 5_000.0), PortfolioPosition("Z", 1_000.0)])
        snaps = {
            # somma pesi 99: 1% non elencato -> 100 euro
            "A": S("A", [H("Apple", 60.0, "US0378331005", etf="A"),
                         H("Senza paese", 37.0, "XX0000000001", ctry=None, sect=None, etf="A"),
                         H("Cash", 2.0, at=AssetType.CASH, ctry=None, sect=None, etf="A")]),
            # somma pesi 101: -1% non elencato -> -200 euro; future negativo
            "B": S("B", [H("Nestle", 102.0, "CH0038863350", ctry="Switzerland",
                           sect="Consumer Staples", etf="B"),
                         H("Future", -1.0, at=AssetType.FUTURE, ctry=None, sect=None, etf="B")]),
            "C": S("C", [H("Toyota", 100.0, "JP3633400001", ctry="Japan",
                           sect="Consumer Discretionary", etf="C")],
                   kind=BasketKind.SUBSTITUTE_BASKET, repl=ReplicationMethod.SYNTHETIC),
            # Z senza dati
        }
        res = analyse(pf, snaps, today=OGGI)
        speciali = dict(righe_riconciliazione(res))
        # liquidita': 2% di 10.000 = 200; future: -1% di 20.000 = -200 -> totale 0
        self.assertNotIn(RIGA_LIQUIDITA, speciali)
        self.assertAlmostEqual(sum(res.non_security_by_etf.values()), 0.0)
        self.assertAlmostEqual(res.non_security_by_etf["A"], 200.0)
        self.assertAlmostEqual(res.non_security_by_etf["B"], -200.0)
        # non elencato: A 10.000 x (100-99)% = 100; B 20.000 x (100-101)% = -200
        self.assertAlmostEqual(res.unlisted_by_etf["A"], 100.0)
        self.assertAlmostEqual(res.unlisted_by_etf["B"], -200.0)
        self.assertAlmostEqual(speciali[RIGA_NON_ELENCATA], -100.0)
        # non scomponibili: C 5.000 + Z 1.000
        self.assertAlmostEqual(speciali[RIGA_NON_SCOMPONIBILE], 6_000.0)
        totale = sum(b.exposure for b in res.countries) + sum(speciali.values())
        self.assertAlmostEqual(totale, 36_000.0, places=6)
        totale_s = sum(b.exposure for b in res.sectors) + sum(speciali.values())
        self.assertAlmostEqual(totale_s, 36_000.0, places=6)
        # "Non classificato" e' una voce distinta dalle righe speciali
        self.assertIn(UNCLASSIFIED, [b.label for b in res.countries])

    def test_etf_obbligazionario_e_misto(self):
        from app.analytics.contributi import RIGA_OBBLIGAZIONARIA, righe_riconciliazione
        pf = Portfolio([PortfolioPosition("O", 4_000.0), PortfolioPosition("M", 6_000.0)])
        snaps = {
            "O": S("O", [H("BTP 2030", 100.0, "IT0005000000", ctry="Italy", sect=None,
                           at=AssetType.BOND, etf="O")]),
            "M": S("M", [H("Apple", 50.0, "US0378331005", etf="M"),
                         H("Bund", 50.0, "DE0001102000", ctry="Germany", sect=None,
                           at=AssetType.BOND, etf="M")]),
        }
        res = analyse(pf, snaps, today=OGGI,
                      dichiarate={"O": "Fixed Income", "M": "Multi Asset"})
        speciali = dict(righe_riconciliazione(res))
        # obbligazioni: 4.000 (O) + 50% di 6.000 (M) = 7.000
        self.assertAlmostEqual(speciali[RIGA_OBBLIGAZIONARIA], 7_000.0)
        totale = sum(b.exposure for b in res.countries) + sum(speciali.values())
        self.assertAlmostEqual(totale, 10_000.0, places=6)


# ===================================================== sovrapposizione e concentrazione
class TestSovrapposizione(unittest.TestCase):
    def test_formula(self):
        # A = {X:50, Y:50}; B = {X:30, Z:70}: comune X, min(50,30) = 30
        from app.analytics.sovrapposizione import sovrapposizione_pesi
        q, n, a_in_b, b_in_a = sovrapposizione_pesi({"X": 50.0, "Y": 50.0},
                                                    {"X": 30.0, "Z": 70.0})
        self.assertAlmostEqual(q, 30.0)
        self.assertEqual(n, 1)
        self.assertAlmostEqual(a_in_b, 50.0)
        self.assertAlmostEqual(b_in_a, 30.0)

    def test_identici_e_disgiunti(self):
        from app.analytics.sovrapposizione import sovrapposizione_pesi
        self.assertAlmostEqual(sovrapposizione_pesi({"X": 60, "Y": 40}, {"X": 60, "Y": 40})[0],
                               100.0)
        self.assertEqual(sovrapposizione_pesi({"X": 100}, {"Y": 100})[0], 0.0)

    def test_dal_portafoglio_parziale_ed_esclusi(self):
        from app.analytics.sovrapposizione import calcola
        pf = Portfolio([PortfolioPosition("A", 1.0), PortfolioPosition("B", 1.0),
                        PortfolioPosition("X", 1.0)])
        snaps = {
            "A": S("A", [H("Apple", 50.0, "US0378331005", etf="A"),
                         H("Microsoft", 50.0, "US5949181045", etf="A")]),
            "B": S("B", [H("Apple", 30.0, "US0378331005", etf="B"),
                         H("Cash", 70.0, at=AssetType.CASH, ctry=None, sect=None, etf="B")]),
            "X": S("X", [H("Apple", 100.0, "US0378331005", etf="X")],
                   kind=BasketKind.SUBSTITUTE_BASKET, repl=ReplicationMethod.SYNTHETIC),
        }
        res = analyse(pf, snaps, today=OGGI)
        es = calcola(res)
        self.assertEqual(len(es.coppie), 1)
        s = es.coppie[0]
        self.assertAlmostEqual(s.quota, 30.0)
        self.assertTrue(s.parziale)          # B ha solo il 30% in societa'
        self.assertIn("X", es.esclusi)       # sintetico: non confrontato


class TestConcentrazione(unittest.TestCase):
    def test_quote_e_hhi(self):
        # voci 50, 30, 20 su un totale di 125 (25 non classificato)
        # prime 1: 50/125 = 40%; prime 5: 100/125 = 80%
        # HHI sul classificato: 0,5^2 + 0,3^2 + 0,2^2 = 0,38; numero equivalente 1/0,38
        from app.analytics.concentrazione import calcola
        c = calcola([("A", 30.0), ("B", 20.0), ("Non classificato", 25.0), ("C", 50.0)],
                    125.0, "aziende")
        self.assertEqual([v[0] for v in c.voci], ["C", "A", "B"])
        self.assertAlmostEqual(c.quote_prime[1], 40.0)
        self.assertAlmostEqual(c.quote_prime[5], 80.0)
        self.assertAlmostEqual(c.quote_prime_classificato[1], 50.0)
        self.assertAlmostEqual(c.hhi, 0.38)
        self.assertAlmostEqual(c.numero_equivalente, 1 / 0.38)
        self.assertAlmostEqual(c.copertura, 80.0)

    def test_negativi_senza_hhi(self):
        from app.analytics.concentrazione import calcola
        c = calcola([("A", 110.0), ("B", -10.0)], 100.0, "aziende")
        self.assertIsNone(c.hhi)


# ===================================================== replica dichiarata
class TestReplica(unittest.TestCase):
    def test_testi_reali_degli_emittenti(self):
        from app.analytics.replica import replica_da_testo as r
        P, S_, I, U = (ReplicationMethod.PHYSICAL, ReplicationMethod.SYNTHETIC,
                       ReplicationMethod.HYBRID, ReplicationMethod.UNKNOWN)
        casi = {
            "Fisico": P, "Sintetico": S_, "Physical": P, "Physical Replication": P,
            "Optimised": P, "Full Replication": P, "Direct(Physical)": P,
            "Indirect(Swap Based)": S_, "Synthetic": S_, "Swap-based": S_,
            "Hybrid": I, "physical and synthetic": I, "": U, None: U, "-": U,
            # derivati per la copertura NON rendono sintetico un fondo
            "Uses derivatives for currency hedging": U,
        }
        for testo, atteso in casi.items():
            self.assertEqual(r(testo), atteso, msg=repr(testo))

    def test_priorita_e_conflitto(self):
        from app.analytics.replica import determina_replica
        from app.emittente.profilo import ProfiloETF
        meta = ETFMetadata("IE00B4L5Y983", provider="iShares / BlackRock")
        prof = ProfiloETF("IE00B4L5Y983", replica="Fisico", metodo_replica="Physical Replication")
        rd = determina_replica(meta, prof)
        self.assertEqual(rd.metodo, ReplicationMethod.PHYSICAL)
        self.assertEqual(rd.fonte, "pagina di prodotto dell'emittente")
        self.assertEqual(rd.testo_fonte, "Fisico")
        meta.replication = ReplicationMethod.SYNTHETIC
        rd = determina_replica(meta, prof)
        self.assertEqual(rd.metodo, ReplicationMethod.SYNTHETIC)
        self.assertTrue(rd.in_conflitto)
        nd = determina_replica(ETFMetadata("IE00B4L5Y983"), None)
        self.assertEqual(nd.metodo, ReplicationMethod.UNKNOWN)
        self.assertIn("Non viene dedotto", nd.spiegazione)


class _HttpFinto:
    def __init__(self):
        from app.networking.http import RateLimiter
        self.limiter = RateLimiter(0.0)

    def request(self, *a, **k):
        from app.networking.http import HttpError
        raise HttpError("rete disabilitata nei test")

    get = post = request

    def close(self):
        pass


class TestReplicaDichiarataNelServizio(unittest.TestCase):
    """La pagina di prodotto dice 'Sintetico': l'ETF esce dalle aggregazioni."""

    def setUp(self):
        from app.database.store import Store
        from app.emittente.profilo import ProfiloETF
        from app.service import AppService
        self._tmp = tempfile.TemporaryDirectory()
        self.st = Store(Path(self._tmp.name) / "s.db")
        self.svc = AppService(store=self.st, http=_HttpFinto())
        for isin, struttura in (("IE00B4L5Y983", "Fisico"), ("IE00BMTX1Y45", "Sintetico")):
            self.st.save_metadata(ETFMetadata(isin=isin, name=f"ETF {isin}",
                                              provider="iShares / BlackRock", provider_key="1",
                                              asset_class="Equity",
                                              aggiornato_il=datetime.now()))
            sn = S(isin, [H("Apple", 60.0, "US0378331005", etf=isin),
                          H("Microsoft", 40.0, "US5949181045", etf=isin)],
                   repl=ReplicationMethod.UNKNOWN)
            sn.download_timestamp = datetime.now()
            self.st.save_snapshot(sn)
            self.st.save_profilo(ProfiloETF(isin=isin, emittente="iShares", replica=struttura))
        self.svc.set_portfolio(Portfolio([PortfolioPosition("IE00B4L5Y983", 1000.0),
                                          PortfolioPosition("IE00BMTX1Y45", 1000.0)]))
        self.svc.refresh_all(offline=True)
        self.svc.aggiorna_profili(offline=True)

    def tearDown(self):
        self.svc.close()
        self.st.close()
        self._tmp.cleanup()

    def test_esclusione_e_fonte(self):
        res = self.svc.analyse()
        per = {e.isin: e for e in res.etfs}
        self.assertTrue(per["IE00B4L5Y983"].lookthrough_reliable)
        self.assertEqual(per["IE00B4L5Y983"].replication, "physical")
        self.assertFalse(per["IE00BMTX1Y45"].lookthrough_reliable)
        self.assertAlmostEqual(res.analysed_value, 1000.0)
        scheda = self.svc.scheda_etf("IE00BMTX1Y45")
        self.assertEqual(scheda.replica.fonte, "pagina di prodotto dell'emittente")
        self.assertFalse(scheda.composizione_mostrata)
        self.assertEqual(len(scheda.posizioni_detenute), 2)       # consultabile a parte
        self.assertEqual(scheda.posizioni, [])                     # mai come esposizione
        self.assertTrue(any("sintetica" in a.lower() for a in scheda.avvertenze_replica))

    def test_contributi_e_qualita_dal_servizio(self):
        self.svc.analyse()
        cat = self.svc.contributi("paesi", "United States")
        self.assertEqual([r.isin for r in cat.righe], ["IE00B4L5Y983"])
        self.assertAlmostEqual(cat.totale_pp, 50.0)
        q = self.svc.qualita_per_etf()
        from app.analytics.composizione import LivelloQualita
        self.assertEqual(q["IE00BMTX1Y45"].livello, LivelloQualita.NON_DISPONIBILE)


class TestSoloLiquiditaSenzaNome(unittest.TestCase):
    """Caso reale (Amundi Lifecycle 2030, 18/11/2026): una sola riga CASH 100% senza nome."""

    def test_messaggio_preciso_e_dato_scartato(self):
        from app.data_quality.validation import validate_snapshot
        s = S("LU2872291948", [H(None, 100.0, None, ctry=None, sect=None, at=AssetType.CASH,
                                 etf="LU2872291948")])
        vr = validate_snapshot(s, today=OGGI, expected_isin="LU2872291948")
        self.assertFalse(vr.ok)
        self.assertIn("solo liquidità senza descrizione", vr.errors[0])
        # righe di titoli senza nome restano un sospetto errore di lettura
        s2 = S("X", [H(None, 50.0, "US0378331005", etf="X"), H(None, 50.0, "US5949181045", etf="X")])
        self.assertIn("parsing probabilmente errato", validate_snapshot(s2, today=OGGI).errors[0])


class TestCompletamentoIndipendenteDallOrdine(unittest.TestCase):
    """Una sola fonte dice Stati Uniti; poi altre due fonti dicono Irlanda.

    Con la regola del consenso (vince il valore con almeno due emittenti in testa)
    il risultato corretto con tutte le fonti e' Irlanda. Prima della 1.6.0 il
    valore preso dalla prima fonte restava: online Stati Uniti, riaprendo Irlanda.
    """

    def test_ultimo_passaggio_da_capo(self):
        from app.analytics.anagrafica import azzera_completamenti, completa
        from app.database.store import Store
        from app.models.core import DataOrigin

        def snap_di(etf, provider, paese):
            s = S(etf, [H("Linde", 100.0, "IE000S9YS762", ctry=paese, etf=etf)])
            s.provider = provider
            return s
        with tempfile.TemporaryDirectory() as t:
            st = Store(Path(t) / "s.db")
            st.registra_anagrafica(snap_di("E1", "Emittente A", "United States"))
            mio = S("U1", [H("Linde", 100.0, "IE000S9YS762", ctry=None, etf="U1")])
            mio.provider = "UBS ETF"
            completa(mio, st)
            self.assertEqual(mio.holdings[0].country_normalized, "United States")
            st.registra_anagrafica(snap_di("E2", "Emittente B", "Ireland"))
            st.registra_anagrafica(snap_di("E3", "Emittente C", "Ireland"))
            completa(mio, st)                       # senza azzerare: resta il vecchio valore
            self.assertEqual(mio.holdings[0].country_normalized, "United States")
            azzera_completamenti(mio)
            self.assertIsNone(mio.holdings[0].country_normalized)
            completa(mio, st)
            self.assertEqual(mio.holdings[0].country_normalized, "Ireland")
            self.assertEqual(mio.holdings[0].country_origin, DataOrigin.DERIVED)
            # come una riapertura: snapshot nuovo, una sola passata
            nuovo = S("U1", [H("Linde", 100.0, "IE000S9YS762", ctry=None, etf="U1")])
            nuovo.provider = "UBS ETF"
            completa(nuovo, st)
            self.assertEqual(nuovo.holdings[0].country_normalized, "Ireland")
            # una sola nota di completamento, non una per passata
            self.assertEqual(sum(1 for w in mio.warnings if "completati per ISIN" in w), 1)
            st.close()


# ===================================================== natura e qualita' dei dati
class TestComposizioneEQualita(unittest.TestCase):
    def test_tipi(self):
        from app.analytics.composizione import TipoComposizione as T, tipo_composizione
        self.assertEqual(tipo_composizione(BasketKind.PORTFOLIO), T.TITOLI_DETENUTI)
        self.assertEqual(tipo_composizione(BasketKind.SUBSTITUTE_BASKET), T.PANIERE_SOSTITUTIVO)
        self.assertEqual(tipo_composizione(BasketKind.COLLATERAL), T.COLLATERALE)
        self.assertEqual(tipo_composizione(BasketKind.HYBRID_BASKET), T.COMPONENTE_PARZIALE)
        self.assertEqual(tipo_composizione(BasketKind.INDEX_CONSTITUENTS), T.BENCHMARK)
        self.assertEqual(tipo_composizione("valore ignoto"), T.NON_DETERMINATO)

    def test_disponibilita(self):
        from app.analytics.composizione import Disponibilita as D, disponibilita
        self.assertEqual(disponibilita(100, 99.99, BasketKind.PORTFOLIO)[0], D.COMPLETA)
        self.assertEqual(disponibilita(10, 60.0, BasketKind.PORTFOLIO)[0], D.PARZIALE)
        self.assertEqual(disponibilita(80, 100.0, BasketKind.SUBSTITUTE_BASKET)[0],
                         D.SOLO_DETENUTO)
        self.assertEqual(disponibilita(0, 0.0, None)[0], D.ASSENTE)

    def test_qualita_dal_piu_severo(self):
        from app.analytics.composizione import LivelloQualita as L, giudica_qualita as g
        base = dict(status=FetchStatus.OK, n_holdings=100, somma_pesi=100.0,
                    basket_kind=BasketKind.PORTFOLIO, livello_freschezza="ok")
        self.assertEqual(g(**base).livello, L.UFFICIALE_VERIFICATO)
        self.assertEqual(g(**{**base, "quota_ricostruita": 3.0}).livello, L.DERIVATO)
        self.assertEqual(g(**{**base, "somma_pesi": 70.0}).livello, L.PARZIALE)
        self.assertEqual(g(**{**base, "livello_freschezza": "problema"}).livello,
                         L.POTENZIALMENTE_OBSOLETO)
        self.assertEqual(g(**{**base, "status": FetchStatus.CACHED_STALE}).livello,
                         L.POTENZIALMENTE_OBSOLETO)
        self.assertEqual(g(**{**base, "basket_kind": BasketKind.SUBSTITUTE_BASKET}).livello,
                         L.NON_DISPONIBILE)
        self.assertEqual(g(**{**base, "status": FetchStatus.FAILED}).livello, L.NON_DISPONIBILE)


class TestLeva(unittest.TestCase):
    def test_nomi_ufficiali(self):
        from app.analytics.leva import leggi_leva
        casi = {
            "Amundi Nasdaq-100 Daily (2x) Leveraged UCITS ETF Acc": 2.0,
            "Amundi ShortDAX Daily (-1x) Inverse UCITS ETF Acc": -1.0,
            "Xtrackers ShortDAX x2 Daily Swap UCITS ETF 1C": -2.0,
            "Xtrackers S&P 500 2x Inverse Daily Swap UCITS ETF 1C": -2.0,
        }
        for nome, f in casi.items():
            lv = leggi_leva(nome)
            self.assertIsNotNone(lv, msg=nome)
            self.assertEqual(lv.fattore, f, msg=nome)
        for nome in ("iShares Core MSCI World UCITS ETF", "Xtrackers MSCI World Swap UCITS ETF 1C",
                     "Xtrackers Russell 2000 UCITS ETF 1C", "Amundi S&P 500 II UCITS ETF"):
            self.assertIsNone(leggi_leva(nome), msg=nome)
        inv = leggi_leva("Xtrackers ShortDAX Daily Swap UCITS ETF 1C")
        self.assertTrue(inv.inverso)
        self.assertIsNone(inv.fattore)


# ===================================================== catalogo SPDR (fonte cambiata)
class TestCatalogoSPDR(unittest.TestCase):
    def test_solo_sezioni_etf_ucits(self):
        from app.providers.spdr import righe_fund_finder
        dati = {"data": {"funds": {
            "uk-etfs": {"datas": [{"fundName": "State Street SPDR S&P 500 UCITS ETF",
                                   "fundFilter": "SPY5-GY", "fundTicker": "SPY5 GY^",
                                   "keywords": "x, IE00B6YX5C33, Equity",
                                   "fundUri": "/uk/en_gb/institutional/etfs/x",
                                   "primaryExchange": "Xetra", "ter": ["0,12%", 0.12]}]},
            "mf": {"datas": [{"fundName": "Fondo comune", "fundFilter": "GB00BDCLBJ73",
                              "keywords": "GB00BDCLBJ73"}]},
            "us-etfs": {"datas": [{"fundName": "SPDR Gold MiniShares", "fundFilter": "GLDM",
                                   "keywords": "US98149E3036"}]},
            "etfs": {"datas": [{"fundName": "ISIN errato", "fundFilter": "abc",
                                "keywords": "IE00B6YX5C34"}]},
        }}}
        righe = righe_fund_finder(dati)
        self.assertEqual([r["isin"] for r in righe], ["IE00B6YX5C33"])
        self.assertEqual(righe[0]["provider_key"], "spy5-gy")
        self.assertEqual(righe[0]["ticker"], "SPY5 GY")
        self.assertEqual(righe[0]["payload"]["primaryExchange"], "Xetra")

    def test_elenco_vuoto_non_silenzioso(self):
        from app.providers.spdr import righe_fund_finder
        self.assertEqual(righe_fund_finder({"data": {"funds": {}}}), [])
        self.assertEqual(righe_fund_finder({}), [])


FIX = Path(__file__).resolve().parents[1] / "fixtures"


def _pesi_grezzi(nome_file):
    """Somma e numero dei pesi letti DIRETTAMENTE con openpyxl (calcolo indipendente)."""
    import io

    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO((FIX / nome_file).read_bytes()), read_only=True, data_only=True)
    righe = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    wb.close()
    i_int = next(i for i, r in enumerate(righe) if r and r[0] == "Name")
    i_peso = righe[i_int].index("Weight")
    pesi = []
    for r in righe[i_int + 1:]:
        try:
            pesi.append(float(r[i_peso]))
        except (TypeError, ValueError, IndexError):
            continue                          # celle vuote, "-", note in fondo
    return len(pesi), sum(pesi)


class TestSPDRSecondoLayout(unittest.TestCase):
    """File reali SPDR con intestazione "Name / Identifier / Weight" (scaricati il
    22/11/2026): fino alla 1.5.0 davano "riga di intestazione non trovata"."""

    def _leggi(self, isin, nome_file):
        from app.providers.spdr import SPDRProvider
        return SPDRProvider(None).parse_workbook(ETFMetadata(isin=isin),
                                                 (FIX / nome_file).read_bytes())

    def test_materie_prime_a_swap_titoli_detenuti(self):
        f = "spdr_materie_prime_swap_IE0004HE5624.xlsx"
        s = self._leggi("IE0004HE5624", f)
        n, somma = _pesi_grezzi(f)
        self.assertEqual(len(s.holdings), n)
        self.assertEqual(n, 44)
        # nessuna rinormalizzazione: la somma resta quella del file (106,65%)
        self.assertAlmostEqual(sum(h.weight for h in s.holdings), somma, places=6)
        self.assertAlmostEqual(somma, 106.6475, places=3)
        self.assertEqual(s.holdings_date, date(2026, 11, 19))
        tipi = {h.name: h.asset_type for h in s.holdings}
        self.assertEqual(tipi["TRS USD DJCI3MQT"], AssetType.SWAP)
        self.assertEqual(tipi["US DOLLAR"], AssetType.CASH)
        self.assertEqual(tipi["SWEDBANK AB 12/26 ZCP"], AssetType.BOND)
        # nessuna riga diventa "azione" (il file non ha azioni) e i codici CUSIP
        # (912797VU8) o interni non vengono presi per ISIN
        self.assertFalse(any(h.asset_type == AssetType.EQUITY for h in s.holdings))
        self.assertTrue(all(h.security_isin is None for h in s.holdings))
        usd = next(h for h in s.holdings if h.name == "US DOLLAR")
        self.assertAlmostEqual(usd.weight, -6.54196031, places=8)
        # con la replica sintetica dichiarata il file e' il paniere detenuto, non
        # l'esposizione alle materie prime: escluso dall'aggregazione
        from app.data_quality.validation import classify_basket
        tipo, _ = classify_basket(s, ReplicationMethod.SYNTHETIC)
        self.assertNotEqual(tipo, BasketKind.PORTFOLIO)

    def test_clo_obbligazioni_con_scadenza_e_cedola(self):
        f = "spdr_clo_IE000NAFAKL6.xlsx"
        s = self._leggi("IE000NAFAKL6", f)
        n, somma = _pesi_grezzi(f)
        self.assertEqual(len(s.holdings), n)
        self.assertEqual(n, 80)              # la riga "NET CASH" non ha peso: non entra
        self.assertAlmostEqual(sum(h.weight for h in s.holdings), somma, places=6)
        self.assertTrue(all(h.asset_type == AssetType.BOND for h in s.holdings))
        primo = s.holdings[0]
        self.assertEqual(primo.security_isin, "XS3168199589")
        self.assertAlmostEqual(primo.weight, 2.064971, places=6)
        self.assertEqual(s.holdings_date, date(2026, 11, 20))

    def test_isin_del_file_diverso_scartato(self):
        from app.providers.base import ProviderError
        with self.assertRaises(ProviderError):
            self._leggi("IE000M8NCUC9", "spdr_materie_prime_swap_IE0004HE5624.xlsx")


class TestHSBCFondoMonetario(unittest.TestCase):
    """File reale HSBC Sterling Liquidity Fund - UCITS ETF (scaricato il 22/11/2026)."""

    def test_pesi_frazione_convertiti_e_tipi(self):
        import io

        from openpyxl import load_workbook

        from app.providers.hsbc import HSBCProvider
        contenuto = (FIX / "hsbc_liquidita_IE000J4HXHK1.xlsx").read_bytes()
        # calcolo indipendente: righe fino alla prima senza "Asset Type"
        wb = load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True)
        righe = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
        wb.close()
        i = next(k for k, r in enumerate(righe) if r and r[0] == "Asset Type")
        j = righe[i].index("%")
        attese = []
        for r in righe[i + 1:]:
            if not r or not r[0]:
                break
            attese.append((str(r[0]), float(r[j])))
        s = HSBCProvider(None).parse(ETFMetadata(isin="IE000J4HXHK1"), contenuto)
        self.assertEqual(len(s.holdings), len(attese))
        self.assertEqual(len(attese), 236)       # poi totale e note legali, escluse
        self.assertAlmostEqual(sum(h.weight for h in s.holdings),
                               100.0 * sum(p for _, p in attese), places=9)
        self.assertAlmostEqual(sum(h.weight for h in s.holdings), 100.0, places=6)
        self.assertEqual(s.holdings_date, date(2026, 10, 30))
        for h, (tipo, _) in zip(s.holdings, attese):
            atteso = AssetType.CASH if tipo in ("Cash", "Deposit", "Repo") else AssetType.BOND
            self.assertEqual(h.asset_type, atteso, h.name)
        self.assertTrue(any("MENSILE" in w for w in s.warnings))


class _RispostaFinta:
    def __init__(self, contenuto):
        self.content = contenuto
        self.sha256 = "x"

    def looks_like_html(self):
        return False


class _HttpHSBC:
    """Risposte per classe: {pezzo dell'URL: contenuto}; le altre classi rispondono 404."""

    def __init__(self, contenuto_b, altre=None):
        from app.networking.http import RateLimiter
        self.limiter = RateLimiter(0.0)
        self.risposte = {"classeb": contenuto_b, **(altre or {})}
        self.chiesti = []

    def close(self):
        pass

    def get(self, url, **kw):
        from app.networking.http import HttpError
        self.chiesti.append(url)
        for pezzo, contenuto in self.risposte.items():
            if pezzo in url:
                return _RispostaFinta(contenuto)
        raise HttpError("HTTP 404", status=404, url=url)


class TestHSBCClasseSenzaFile(unittest.TestCase):
    def _servizio(self, nome_fondo, altre=None, contenuto_b=None):
        from app.database.store import Store
        from app.providers.hsbc import HSBCProvider
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        st = Store(Path(self._tmp.name) / "s.db")
        self.addCleanup(st.close)
        st.save_provider_index("hsbc", [
            {"isin": "CLASSEA", "name": f"{nome_fondo} - UNLISTED S2CGBP",
             "payload": {"fondo": nome_fondo, "classe": "UNLISTED S2CGBP"}},
            {"isin": "CLASSEB", "name": f"{nome_fondo} - USD",
             "payload": {"fondo": nome_fondo, "classe": "USD"}},
            {"isin": "ALTROFONDO", "name": "Altro fondo - USD",
             "payload": {"fondo": "Altro fondo", "classe": "USD"}}])
        http = _HttpHSBC(contenuto_b or (FIX / "hsbc_holdings_IE00B4X9L533.xls").read_bytes(),
                         altre)
        return HSBCProvider(http, st), http

    def test_link_della_classe_con_il_file_di_un_altro_fondo(self):
        # caso reale del 22/11/2026: il link di IE000Z4OYPZ6 (MSCI China A) da' il
        # file di "HSBC MSCI China UCITS ETF". Qui: la classe A del fondo Global
        # Sukuk riceve il file di MSCI World -> scartato, si usa la classe B.
        sukuk = (FIX / "hsbc_holdings_IE0000LWQBF2.xlsx").read_bytes()
        mondo = (FIX / "hsbc_holdings_IE00B4X9L533.xls").read_bytes()
        p, _ = self._servizio("HSBC Global Funds ICAV - Global Sukuk UCITS ETF",
                              altre={"classea": mondo}, contenuto_b=sukuk)
        s = p.get_holdings(ETFMetadata(isin="CLASSEA"))
        self.assertEqual(s.status, FetchStatus.OK)
        self.assertIn("classeb", s.source_url)
        self.assertTrue(any("incoerenza della fonte" in w for w in s.warnings))
        self.assertFalse(any("Apple" in h.name for h in s.holdings))

    def test_classe_senza_file_ricordata_nella_sessione(self):
        p, http = self._servizio("HSBC MSCI WORLD UCITS ETF")
        p.get_holdings(ETFMetadata(isin="CLASSEA"))
        http.chiesti.clear()
        # un'altra classe dello stesso fondo non riprova il link 404 di CLASSEA
        cands = p.discover_holdings_source(ETFMetadata(isin="CLASSEB"))
        self.assertEqual(len(cands), 1)
        self.assertFalse(any("classea" in c.url for c in cands))

    def test_usa_il_file_del_fondo_da_un_altra_classe(self):
        p, http = self._servizio("HSBC MSCI WORLD UCITS ETF")
        s = p.get_holdings(ETFMetadata(isin="CLASSEA"))
        self.assertEqual(s.status, FetchStatus.OK)
        self.assertGreater(len(s.holdings), 1000)
        self.assertEqual(s.etf_isin, "CLASSEA")
        self.assertIn("classeb", s.source_url)
        self.assertTrue(any("classe CLASSEA" in w and "CLASSEB" in w for w in s.warnings))
        # mai un fondo diverso
        self.assertFalse(any("altrofondo" in u for u in http.chiesti))

    def test_confronto_dei_nomi_misurati(self):
        from app.providers.hsbc import HSBCProvider as P
        # stesso fondo: maiuscole diverse; parola facoltativa "Climate" (misurato)
        self.assertTrue(P.stesso_fondo("HSBC MSCI WORLD UCITS ETF", "HSBC MSCI World UCITS ETF"))
        self.assertTrue(P.stesso_fondo(
            "HSBC FTSE EPRA NAREIT DEVELOPED CLIMATE PARIS ALIGNED UCITS ETF",
            "HSBC FTSE EPRA NAREIT Developed Paris Aligned UCITS ETF"))
        # nome della societa' ombrello davanti, solo nel file (misurato)
        self.assertTrue(P.stesso_fondo(
            "HSBC MSCI WORLD CLIMATE PARIS ALIGNED UCITS ETF",
            "HSBC ETFs PLC - HSBC MSCI World Climate Paris Aligned UCITS ETF"))
        self.assertTrue(P.stesso_fondo("HSBC Global Funds ICAV - Global Sukuk UCITS ETF",
                                       "HSBC Global Funds ICAV - Global Sukuk UCITS ETF"))
        self.assertFalse(P.stesso_fondo("HSBC Global Funds ICAV - Global Sukuk UCITS ETF",
                                        "HSBC Global Funds ICAV - Global Corporate Bond UCITS ETF"))
        # fondi diversi: basta una lettera (casi reali del 22/11/2026)
        self.assertFalse(P.stesso_fondo("HSBC MSCI CHINA A UCITS ETF", "HSBC MSCI China UCITS ETF"))
        self.assertFalse(P.stesso_fondo("HSBC MSCI CHINA UCITS ETF", "HSBC MSCI CHINA A UCITS ETF"))
        # il file non scrive il nome: nessuna smentita
        self.assertTrue(P.stesso_fondo("HSBC MSCI WORLD UCITS ETF", None))

    def test_file_di_un_altro_fondo_scartato(self):
        p, _ = self._servizio("HSBC MSCI EMERGING MARKETS UCITS ETF")
        s = p.get_holdings(ETFMetadata(isin="CLASSEA"))
        self.assertEqual(s.status, FetchStatus.FAILED)
        self.assertIn("riguarda il fondo", s.message)


class TestDatiSalvatiDaUnFileDiAltroFondo(unittest.TestCase):
    """I dati salvati da un link poi smentito (file di un altro fondo) non sopravvivono,
    neppure se piu' recenti dei dati corretti."""

    def test_sostituiti_anche_se_piu_recenti(self):
        from app.database.store import Store
        from app.providers.hsbc import HOLDINGS_URL
        from app.providers.resolver import Resolver
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        st = Store(Path(tmp.name) / "s.db")
        self.addCleanup(st.close)
        fondo = "HSBC Global Funds ICAV - Global Sukuk UCITS ETF"
        classe, altra = "IE00039NAAD5", "IE0000LWQBF2"   # due classi reali del fondo
        st.save_provider_index("hsbc", [
            {"isin": classe, "name": f"{fondo} - S1SHGBP", "payload": {"fondo": fondo}},
            {"isin": altra, "name": f"{fondo} - SQ", "payload": {"fondo": fondo}}])
        # dati salvati in passato dal link della classe: un altro fondo, ma piu' recenti
        url_classe = HOLDINGS_URL.format(isin=classe.lower())
        vecchi = S(classe, [H("Apple Inc", 60.0, "US0378331005", etf=classe),
                            H("Microsoft", 40.0, "US5949181045", etf=classe)],
                   d=date(2026, 11, 17))
        vecchi.source_url = url_classe
        vecchi.provider = "HSBC Asset Management"
        vecchi.download_timestamp = datetime(2026, 11, 17, 9, 0)
        st.save_snapshot(vecchi)
        http = _HttpHSBC(b"", altre={
            classe.lower(): (FIX / "hsbc_holdings_IE00B4X9L533.xls").read_bytes(),
            altra.lower(): (FIX / "hsbc_holdings_IE0000LWQBF2.xlsx").read_bytes()})
        http.risposte.pop("classeb")
        r = Resolver(http=http, store=st)
        meta = ETFMetadata(isin=classe, name=f"{fondo} - S1SHGBP",
                           provider="HSBC Asset Management", provider_key=classe)
        r.resolve = lambda isin, hint=None, use_cache=True: meta
        esito = r.refresh(PortfolioPosition(classe, 1000.0), today=OGGI)
        self.assertEqual(esito.status, FetchStatus.OK, esito.message)
        self.assertFalse(esito.used_cache)
        self.assertEqual(esito.snapshot.holdings_date, date(2026, 10, 27))
        self.assertTrue(any("altro fondo" in w for w in esito.snapshot.warnings))
        salvato = st.latest_snapshot(classe)
        self.assertFalse(any("Apple" in h.name for h in salvato.holdings))
        self.assertIn(altra.lower(), salvato.source_url)


class TestPesoOltreCento(unittest.TestCase):
    def test_liquidita_compensata_e_avviso_non_errore(self):
        # caso reale HSBC IE0008BU0XC3 (19/11/2026), cifre arrotondate
        from app.data_quality.validation import validate_snapshot
        s = S("X", [H("EUR CAPITAL CASH", 297.75, None, ctry=None, sect=None,
                      at=AssetType.CASH, etf="X"),
                    H("EUR OUTSTANDING REDEMPTIONS", -297.56, None, ctry=None, sect=None,
                      at=AssetType.CASH, etf="X"),
                    H("France OAT 4.5% 2041", 99.81, "FR0010773192", ctry="France", sect=None,
                      at=AssetType.BOND, etf="X")])
        vr = validate_snapshot(s, today=OGGI)
        self.assertTrue(vr.ok, vr.errors)
        self.assertTrue(any("compensata" in w for w in vr.warnings))

    def test_indice_via_derivato_resta_errore(self):
        # caso reale iShares US Large Cap Max Buffer Mar (IE000INTB8Q8)
        from app.data_quality.validation import validate_snapshot
        s = S("X", [H("S&P 500 TOTAL RETURN INDEX 500", 105.66, None, etf="X"),
                    H("MAR27 SPX C @ 7010", -5.66, None, at=AssetType.DERIVATIVE, etf="X")])
        vr = validate_snapshot(s, today=OGGI)
        self.assertFalse(vr.ok)
        self.assertIn("S&P 500 TOTAL RETURN INDEX", vr.errors[0])


class TestRigaIndiceNonEUnTitolo(unittest.TestCase):
    """Caso reale iShares S&P 500 Swap IE0001OGLP52 (22/11/2026): replica non dichiarata
    dalla pagina, riga "S&P 500 TOTAL RETURN INDEX 500" 99,98% senza ISIN, tipo Equity."""

    def _snap(self):
        return S("IE0001OGLP52", [
            H("S&P 500 TOTAL RETURN INDEX 500", 99.98, None, ctry=None, sect=None,
              etf="IE0001OGLP52"),
            H("ADVANCED MICRO DEVICES", 4.225, "US0079031078", etf="IE0001OGLP52"),
            H("ADVANCED MICRO DEVICES", -4.225, "US0079031078", etf="IE0001OGLP52"),
            H("USD CASH", 0.02, None, ctry=None, sect=None, at=AssetType.CASH,
              etf="IE0001OGLP52")], repl=ReplicationMethod.UNKNOWN)

    def test_escluso_dalle_aggregazioni_e_riga_come_swap(self):
        from app.data_quality.validation import classify_basket
        s = self._snap()
        tipo, note = classify_basket(s, ReplicationMethod.UNKNOWN)
        self.assertNotEqual(tipo, BasketKind.PORTFOLIO)
        self.assertEqual(s.holdings[0].asset_type, AssetType.SWAP)
        self.assertTrue(any("tramite un derivato" in n for n in note))
        # nel portafoglio: l'indice non diventa un'azienda e l'ETF non e' scomposto
        s.basket_kind = tipo
        res = analyse(Portfolio([PortfolioPosition("IE0001OGLP52", 1000.0)]),
                      {"IE0001OGLP52": s}, today=OGGI)
        self.assertFalse(any("INDEX" in c.name for c in res.companies))
        self.assertAlmostEqual(res.analysed_value, 0.0)

    def test_etf_fisico_con_future_non_toccato(self):
        from app.data_quality.validation import classify_basket
        s = S("X", [H("Apple", 60.0, "US0378331005", etf="X"),
                    H("Microsoft", 39.0, "US5949181045", etf="X"),
                    H("S&P500 EMINI INDEX DEC 26", 1.0, None, ctry=None, sect=None,
                      at=AssetType.FUTURE, etf="X")])
        tipo, _ = classify_basket(s, ReplicationMethod.UNKNOWN)
        self.assertEqual(tipo, BasketKind.PORTFOLIO)
        self.assertEqual(s.holdings[2].asset_type, AssetType.FUTURE)


class TestCatalogoUBSConNomi(unittest.TestCase):
    def test_nome_della_classe_dal_catalogo(self):
        from app.providers.ubs import UBSProvider
        # forma della risposta misurata il 22/11/2026
        dati = {"allEtfFundsList": {"etfFundList": [
            {"isin": "IE00BYYLVH00", "cat": ["commodities"], "sty": [None],
             "shareClassName": "UBS BBG Commodity CMCI SF UCITS ETF USD acc"},
            {"isin": "ie00byylvj24", "cat": [], "sty": None, "shareClassName": ""}]}}
        righe = UBSProvider.righe_catalogo(dati)
        self.assertEqual(righe[0]["name"], "UBS BBG Commodity CMCI SF UCITS ETF USD acc")
        self.assertEqual(righe[0]["category"], "commodities")
        self.assertEqual(righe[1]["isin"], "IE00BYYLVJ24")
        self.assertIsNone(righe[1]["name"])

    def test_commissione_forfettaria_usata_come_costo_dichiarandolo(self):
        # due classi del catalogo UBS: una con "flatFee": "0.20%", una senza
        from app.analytics.costi import calcola_costi
        from app.analytics.scheda_etf import _dati_chiave
        from app.emittente.profilo import UBS_FONTE_TER, ProfiloETF, da_catalogo_ubs
        from app.providers.ubs import UBSProvider
        righe = UBSProvider.righe_catalogo({"allEtfFundsList": {"etfFundList": [
            {"isin": "LU0446734104", "flatFee": "0.20%"},
            {"isin": "LU0446734369", "flatFee": None}]}})
        self.assertAlmostEqual(righe[0]["flat_fee"], 0.20)
        self.assertIsNone(righe[1]["flat_fee"])
        prof = da_catalogo_ubs({"category": "equities", "flat_fee": 0.20}, "LU0446734104",
                               "fisica")
        self.assertAlmostEqual(prof.ter, 0.20)
        self.assertEqual(prof.fonte_ter, UBS_FONTE_TER)
        # salvato e riletto dal database: la fonte resta
        prof2 = ProfiloETF.from_json(prof.to_json())
        self.assertEqual(prof2.fonte_ter, UBS_FONTE_TER)
        # costi: 10.000,00 x 0,20% = 20,00 EUR l'anno, con la fonte dichiarata;
        # l'ETF senza TER resta senza costo e fuori dalla copertura
        c = calcola_costi(Portfolio([PortfolioPosition("LU0446734104", 10000.00),
                                     PortfolioPosition("IE00B4WXJJ64", 5000.00)]),
                          {"LU0446734104": prof})
        voce = next(v for v in c.voci if v.isin == "LU0446734104")
        self.assertAlmostEqual(voce.costo_annuo, 20.0)
        self.assertIn("flat fee", voce.fonte)
        self.assertAlmostEqual(c.copertura, 100.0 * 10000.00 / (10000.00 + 5000.00))
        # scheda di dettaglio: il valore dice che cos'e'
        dati = dict(_dati_chiave(prof, None))
        self.assertIn("flat fee", dati["Costi correnti (TER)"])
        # profilo vecchio (senza il campo): resta "pagina del prodotto"
        vecchio = ProfiloETF.from_json('{"isin": "IE00B4L5Y983", "ter": 0.2}')
        self.assertIsNone(vecchio.fonte_ter)


class TestPerimetroETC(unittest.TestCase):
    def test_etc_fuori_perimetro_anche_se_irlandese(self):
        from app.catalogo.inventario import VoceCatalogo
        etc = VoceCatalogo(emittente="iShares / BlackRock", isin="IE00B4ND3602",
                           nome="iShares Physical Gold ETC", domicilio="Ireland")
        self.assertTrue(etc.perimetro.startswith("fuori perimetro (ETC/ETN"))
        etf = VoceCatalogo(emittente="iShares / BlackRock", isin="IE00B4L5Y983",
                           nome="iShares Core MSCI World UCITS ETF", domicilio="Ireland")
        self.assertEqual(etf.perimetro, "UCITS (SEE)")
        # catalogo senza domicilio: dedotto dal prefisso ISIN, e dichiarato tale
        senza = VoceCatalogo(emittente="HSBC Asset Management", isin="IE00B4X9L533",
                             nome="HSBC MSCI WORLD UCITS ETF - USD")
        self.assertEqual(senza.perimetro, "UCITS (SEE, domicilio dedotto dal prefisso ISIN)")
        etc_de = VoceCatalogo(emittente="Xtrackers / DWS", isin="DE000A2T0VU5",
                              nome="xtrackers ie physical gold etc securities")
        self.assertTrue(etc_de.perimetro.startswith("fuori perimetro (ETC/ETN"))
        hk = VoceCatalogo(emittente="Amundi ETF", isin="HK0000286804", nome="Amundi HK",
                          domicilio="Hong Kong SAR China")
        self.assertTrue(hk.perimetro.startswith("fuori perimetro (domicilio"))


# ===================================================== scheda ETF e confronto
def _scheda(isin, holdings, kind=BasketKind.PORTFOLIO, repl=ReplicationMethod.PHYSICAL,
            nome="ETF", somma=None, importo=1000.0):
    from app.analytics.scheda_etf import costruisci_scheda
    sn = S(isin, holdings, kind=kind, repl=repl)
    sn.download_timestamp = datetime(2026, 11, 20, 9, 30)
    meta = ETFMetadata(isin, name=nome, provider="iShares / BlackRock", ticker="TCK",
                       share_class="Acc", currency="USD", domicile="Irlanda",
                       asset_class="Equity", replication=repl)
    return costruisci_scheda(isin, importo=importo, snap=sn, meta=meta, oggi=OGGI,
                             controllo={"last_ok": datetime(2026, 11, 20, 10, 0),
                                        "last_attempt": datetime(2026, 11, 20, 10, 0),
                                        "last_status": "ok", "last_error": None},
                             valore_portafoglio=4000.0, mercato="Xetra")


class TestSchedaETF(unittest.TestCase):
    def test_fisico_completo(self):
        s = _scheda("IE00B4L5Y983", [H("Apple", 60.0, "US0378331005"),
                                     H("Siemens", 40.0, "DE0007236101", ctry="Germany",
                                       sect="Industrials")])
        self.assertTrue(s.composizione_mostrata)
        self.assertEqual(len(s.posizioni), 2)
        self.assertEqual(s.posizioni_detenute, [])
        self.assertEqual((s.ticker, s.classe_quota, s.mercato), ("TCK", "Acc", "Xetra"))
        self.assertAlmostEqual(s.peso_portafoglio, 25.0)
        self.assertEqual(s.ultimo_controllo, datetime(2026, 11, 20, 10, 0))
        self.assertEqual(s.data_download, datetime(2026, 11, 20, 9, 30))
        from app.analytics.composizione import Disponibilita, TipoComposizione
        self.assertEqual(s.tipo_composizione, TipoComposizione.TITOLI_DETENUTI)
        self.assertEqual(s.disponibilita, Disponibilita.COMPLETA)
        self.assertEqual(s.replica.metodo, ReplicationMethod.PHYSICAL)
        self.assertEqual({v.etichetta: round(v.peso, 6) for v in s.paesi},
                         {"Stati Uniti": 60.0, "Germania": 40.0})

    def test_sintetico_separato(self):
        s = _scheda("LU0274211480", [H("Toyota", 100.0, "JP3633400001", ctry="Japan")],
                    kind=BasketKind.SUBSTITUTE_BASKET, repl=ReplicationMethod.SYNTHETIC,
                    nome="Xtrackers MSCI World Swap UCITS ETF 1C")
        self.assertFalse(s.composizione_mostrata)
        self.assertEqual(s.posizioni, [])
        self.assertEqual(len(s.posizioni_detenute), 1)
        self.assertEqual([v.etichetta for v in s.paesi_detenuti], ["Giappone"])
        self.assertEqual(s.paesi, [])
        self.assertTrue(s.avvertenze_replica)

    def test_anomalie_dette(self):
        s = _scheda("IE00B4L5Y983", [H("Apple", 92.0, "US0378331005"),
                                     H("Short", -2.0, "US5949181045")])
        testo = " ".join(s.anomalie)
        self.assertIn("Somma dei pesi 90.00%", testo)
        self.assertIn("peso negativo", testo)

    def test_confronto_basi_diverse(self):
        from app.analytics.confronto_etf import confronta
        a = _scheda("IE00B4L5Y983", [H("Apple", 100.0, "US0378331005")])
        b = _scheda("LU0274211480", [H("Toyota", 100.0, "JP3633400001", ctry="Japan")],
                    kind=BasketKind.SUBSTITUTE_BASKET, repl=ReplicationMethod.SYNTHETIC)
        c = confronta(["IE00B4L5Y983", "LU0274211480"],
                      {"IE00B4L5Y983": a, "LU0274211480": b})
        self.assertEqual([x.confrontabile for x in c.etf], [True, False])
        self.assertTrue(any("Basi diverse" in n for n in c.note))
        paesi = dict(c.paesi)
        self.assertEqual(paesi["Stati Uniti"], [100.0, None])
        self.assertNotIn("Giappone", paesi)       # il paniere sostitutivo non si confronta


if __name__ == "__main__":
    unittest.main()
