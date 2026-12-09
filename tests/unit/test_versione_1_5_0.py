"""Versione 1.5.0: costi, quote x NAV, aree e mappa, obiettivi, variazioni,
simulatore, import dal broker, fattori, nuovi emittenti (J.P. Morgan, HSBC).

I file in tests/fixtures/jpm_*, hsbc_* e bce_* sono file REALI scaricati il
28/10/2026 dalle fonti ufficiali (J.P. Morgan, HSBC, Banca Centrale Europea).
Nessun test usa la rete.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import csv
import json
import os
import tempfile
import unittest
import warnings
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from app.analytics.aggregation import analyse
from app.models.core import (
    AssetType, BasketKind, ETFMetadata, FetchStatus, Holding, HoldingsSnapshot, Portfolio,
    PortfolioPosition, ReplicationMethod, ValutazioneQuote,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures"
OGGI = date(2026, 10, 28)


def _snap(isin, righe, data=OGGI):
    s = HoldingsSnapshot(etf_isin=isin, holdings_date=data, download_timestamp=datetime(2026, 10, 28, 9),
                         basket_kind=BasketKind.PORTFOLIO, replication=ReplicationMethod.PHYSICAL,
                         provider="Prova", status=FetchStatus.OK)
    for nome, peso, sid, paese, settore in righe:
        s.holdings.append(Holding(etf_isin=isin, name=nome, weight=peso, security_isin=sid,
                                  country_normalized=paese, sector_normalized=settore,
                                  asset_type=AssetType.EQUITY))
    return s


TITOLI_A = [("Apple", 30.0, "US0378331005", "United States", "Information Technology"),
            ("Microsoft", 25.0, "US5949181045", "United States", "Information Technology"),
            ("Nestle", 15.0, "CH0038863350", "Switzerland", "Consumer Staples"),
            ("Toyota", 15.0, "JP3633400001", "Japan", "Consumer Discretionary"),
            ("TSMC", 15.0, "TW0002330008", "Taiwan", "Information Technology")]
TITOLI_B = [("Apple", 20.0, "US0378331005", "United States", "Information Technology"),
            ("ASML", 30.0, "NL0010273215", "Netherlands", "Information Technology"),
            ("Nestle", 20.0, "CH0038863350", "Switzerland", "Consumer Staples"),
            ("Samsung", 30.0, "KR7005930003", "South Korea", "Information Technology")]


# ================================================================ modello
class TestModello(unittest.TestCase):
    def test_quote_e_obiettivi_nel_file_del_portafoglio(self):
        v = ValutazioneQuote(nav=104.5, valuta="USD", data_nav=OGGI, cambio=1.1133,
                             data_cambio=OGGI, fonte_nav="https://x", calcolato_il=datetime(2026, 10, 28, 9))
        p = Portfolio([PortfolioPosition("IE00B4L5Y983", 9386.0, quote=100.0, valutazione=v),
                       PortfolioPosition("IE00B5BMR087", 5000.0)],
                      obiettivi={"tipi": {"azioni": 100.0}})
        d = json.loads(json.dumps(p.to_dict()))
        q = Portfolio.from_dict(d)
        self.assertEqual(q.positions[0].quote, 100.0)
        self.assertEqual(q.positions[0].valutazione.nav, 104.5)
        self.assertEqual(q.positions[0].valutazione.data_cambio, OGGI)
        self.assertIsNone(q.positions[1].quote)
        self.assertNotIn("quote", d["positions"][1])        # file invariato senza quote
        self.assertEqual(q.obiettivi, {"tipi": {"azioni": 100.0}})

    def test_file_delle_versioni_precedenti(self):
        q = Portfolio.from_dict({"name": "x", "positions": [{"isin": "ie00b4l5y983",
                                                             "amount": 100}]})
        self.assertEqual(q.positions[0].isin, "IE00B4L5Y983")
        self.assertIsNone(q.positions[0].quote)
        self.assertEqual(q.obiettivi, {})

    def test_quote_non_valide(self):
        with self.assertRaises(ValueError):
            PortfolioPosition("IE00B4L5Y983", 0.0, quote=-1.0)
        q = Portfolio.from_dict({"positions": [{"isin": "IE00B4L5Y983", "amount": 1,
                                                "quote": "abc", "valutazione": {"nav": -3}}]})
        self.assertIsNone(q.positions[0].quote)
        self.assertIsNone(q.positions[0].valutazione)


# ================================================================ costi
class TestCosti(unittest.TestCase):
    def test_ter_medio_ponderato_e_copertura(self):
        from app.analytics.costi import calcola_costi, frase_costi
        from app.emittente.profilo import ProfiloETF
        pf = Portfolio([PortfolioPosition("A0", 30000.0), PortfolioPosition("B0", 10000.0),
                        PortfolioPosition("C0", 10000.0)])
        profili = {"A0": ProfiloETF(isin="A0", ter=0.20)}
        meta = {"B0": ETFMetadata(isin="B0", ter=0.07, name="B"),
                "C0": ETFMetadata(isin="C0", ter=None, name="C")}
        c = calcola_costi(pf, profili, meta)
        self.assertAlmostEqual(c.costo_annuo, 30000 * 0.002 + 10000 * 0.0007)
        self.assertAlmostEqual(c.ter_medio, 100 * c.costo_annuo / 40000)
        self.assertAlmostEqual(c.copertura, 80.0)
        self.assertEqual([v.isin for v in c.mancanti], ["C0"])
        self.assertIn("80,0%", frase_costi(c))
        self.assertEqual(next(v for v in c.voci if v.isin == "A0").fonte,
                         "pagina del prodotto dell'emittente")

    def test_ter_assurdi_scartati(self):
        from app.analytics.costi import calcola_costi
        pf = Portfolio([PortfolioPosition("A0", 100.0)])
        c = calcola_costi(pf, {}, {"A0": ETFMetadata(isin="A0", ter=12.0)})
        self.assertIsNone(c.ter_medio)


# ================================================================ fattori
class TestFattori(unittest.TestCase):
    def test_dimensione_e_stile_dal_nome_dell_indice(self):
        from app.analytics.fattori import (
            GRANDI, GRANDI_MEDIE, PICCOLE, TUTTE, dimensione_da_indice, esg_da_indice,
            stile_da_indice,
        )
        casi = {"MSCI World Index": GRANDI_MEDIE, "MSCI World Small Cap": PICCOLE,
                "MSCI ACWI IMI": TUTTE, "S&P 500": GRANDI, "FTSE All-World": GRANDI_MEDIE,
                "FTSE Global All Cap Index": TUTTE, "Russell 2000": PICCOLE,
                "Solactive GBS Developed Markets Large & Mid Cap USD": GRANDI_MEDIE}
        for nome, atteso in casi.items():
            self.assertEqual(dimensione_da_indice(nome), atteso, nome)
        self.assertEqual(dimensione_da_indice("Bloomberg Euro Aggregate"), "Non classificato")
        self.assertEqual(stile_da_indice("MSCI World Value Factor"), "Value")
        self.assertEqual(stile_da_indice(None), "Non classificato")       # nessuna ipotesi
        self.assertEqual(stile_da_indice("MSCI World"), "Mercato (pesi per capitalizzazione)")
        self.assertEqual(stile_da_indice("MSCI World Minimum Volatility"), "Bassa volatilità")
        self.assertEqual(stile_da_indice("MSCI World Information Technology"),
                         "Settoriale o tematico")
        self.assertTrue(esg_da_indice("MSCI World ESG Screened"))
        self.assertFalse(esg_da_indice("MSCI World"))

    def test_pe_media_armonica_senza_mescolare_i_tipi(self):
        from app.analytics.fattori import analizza_fattori
        from app.emittente.profilo import TIPO_PE_ATTESO, TIPO_PE_STORICO, ProfiloETF
        prof = {"A": ProfiloETF(isin="A", indice="MSCI World", pe=20.0, pb=3.0,
                                tipo_pe=TIPO_PE_STORICO),
                "B": ProfiloETF(isin="B", indice="MSCI USA", pe=30.0, tipo_pe=TIPO_PE_STORICO),
                "C": ProfiloETF(isin="C", indice="MSCI Europe", pe=15.0, tipo_pe=TIPO_PE_ATTESO)}
        f = analizza_fattori({"A": 6000.0, "B": 3000.0, "C": 1000.0}, prof)
        storico = next(v for v in f.valutazioni if v.tipo == TIPO_PE_STORICO)
        self.assertAlmostEqual(storico.pe, 9000 / (6000 / 20 + 3000 / 30))
        self.assertAlmostEqual(storico.pb, 3.0)
        self.assertAlmostEqual(f.copertura(storico.valore_coperto_pe), 90.0)
        atteso = next(v for v in f.valutazioni if v.tipo == TIPO_PE_ATTESO)
        self.assertAlmostEqual(atteso.pe, 15.0)
        self.assertAlmostEqual(sum(d.valore for d in f.dimensioni), 10000.0)


# ================================================================ aree
class TestAree(unittest.TestCase):
    def test_ogni_paese_ha_un_area_e_un_mercato(self):
        from app.analytics.aree import NON_CLASSIFICATO, area_di, mercato_di
        from app.analytics.normalization import _ISO2
        for paese in _ISO2:
            self.assertNotEqual(area_di(paese), NON_CLASSIFICATO, paese)
            self.assertIsNotNone(mercato_di(paese), paese)

    def test_classificazione_msci(self):
        from app.analytics.aree import EMERGENTI, SVILUPPATI, _EMERGENTI, _SVILUPPATI, mercato_di
        self.assertEqual(len(_SVILUPPATI), 23)
        self.assertEqual(len(_EMERGENTI), 24)
        self.assertEqual(mercato_di("Greece"), EMERGENTI)
        self.assertEqual(mercato_di("South Korea"), EMERGENTI)
        self.assertEqual(mercato_di("Israel"), SVILUPPATI)

    def test_raggruppamento_conserva_il_totale(self):
        from app.analytics.aree import GIAPPONE, NORD_AMERICA, raggruppa
        voci = [("United States", 600.0), ("Japan", 100.0), ("Canada", 50.0),
                ("Non classificato", 25.0), ("Supranational", 5.0)]
        g = raggruppa(voci)
        self.assertAlmostEqual(sum(v.esposizione for v in g), 780.0)
        self.assertEqual(g[0].etichetta, NORD_AMERICA)
        self.assertAlmostEqual(g[0].esposizione, 650.0)
        self.assertIn(GIAPPONE, [v.etichetta for v in g])
        self.assertEqual(g[-1].etichetta, "Non classificato")

    def test_dati_della_mappa(self):
        from app.analytics.normalization import _ISO2
        d = json.loads((Path(__file__).resolve().parents[2] / "resources" / "mappa" /
                        "mondo.json").read_text(encoding="utf-8"))
        presenti = set(d["paesi"]) | set(d["punti"])
        mancanti = [p for p, iso in _ISO2.items() if iso not in presenti]
        self.assertEqual(mancanti, [])
        self.assertIn("Natural Earth", d["fonte"])


# ================================================================ obiettivi
class TestObiettivi(unittest.TestCase):
    def test_scostamenti_e_versamento(self):
        from app.analytics.obiettivi import confronta, ripartisci_versamento
        e = confronta({"tipi": {"azioni": 70, "obbligazioni": 30}, "etf": {"A": 50, "B": 50},
                       "tolleranza": 5},
                      valori_tipi={"azioni": 80000, "obbligazioni": 20000, "altro": 0},
                      valori_aree={}, base_aree=80000,
                      valori_etf={"A": 70000, "B": 30000}, nomi_etf={}, versamento=10000)
        tipi = e.confronto("tipi")
        az = next(v for v in tipi.voci if v.chiave == "azioni")
        self.assertAlmostEqual(az.scostamento, 10.0)
        self.assertAlmostEqual(az.euro_per_obiettivo, -10000.0)
        self.assertTrue(az.fuori_tolleranza(5))
        self.assertAlmostEqual(sum(tipi.versamento.values()), 10000.0)
        self.assertAlmostEqual(tipi.versamento["obbligazioni"], 10000.0)
        self.assertEqual(len(e.fuori), 4)
        r = ripartisci_versamento({"a": 100, "b": 0}, {"a": 50, "b": 50}, 1000)
        self.assertAlmostEqual(r["a"] + r["b"], 1000)
        self.assertAlmostEqual(r["a"], 450)

    def test_validazione(self):
        from app.analytics.obiettivi import problemi, pulisci
        ob = pulisci({"tipi": {"azioni": "70", "obbligazioni": 20, "x": -3}, "aree": "no",
                      "tolleranza": 99})
        self.assertEqual(ob, {"tipi": {"azioni": 70.0, "obbligazioni": 20.0}})
        self.assertTrue(problemi(ob))
        self.assertEqual(problemi({"tipi": {"azioni": 70, "obbligazioni": 30}}), [])


# ================================================================ variazioni
class TestVariazioni(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "v.db"

    def tearDown(self):
        self._tmp.cleanup()

    def test_confronto_fra_composizioni(self):
        from app.analytics.variazioni import confronta_composizioni
        prima = _snap("IE00B4L5Y983", TITOLI_A, OGGI - timedelta(days=1))
        dopo = _snap("IE00B4L5Y983", TITOLI_B)
        v = confronta_composizioni(prima, dopo, n_primi=3)
        self.assertEqual((v.n_prima, v.n_dopo), (5, 4))
        self.assertEqual(v.entrati, 2)             # ASML, Samsung
        self.assertEqual(v.usciti, 3)              # Microsoft, Toyota, TSMC
        self.assertEqual({m.nome for m in v.entrate_primi}, {"ASML", "Samsung"})
        tot = sum(abs(m.differenza) for m in v.maggiori)
        self.assertAlmostEqual(v.rotazione, tot / 2)
        d = json.loads(json.dumps(v.to_dict()))
        from app.analytics.variazioni import VariazioneETF
        self.assertEqual(VariazioneETF.from_dict(d).entrati, 2)

    def test_registrata_solo_con_una_data_nuova(self):
        from app.database.store import Store
        st = Store(self.path)
        st.save_snapshot(_snap("IE00B4L5Y983", TITOLI_A, OGGI - timedelta(days=1)))
        st.save_snapshot(_snap("IE00B4L5Y983", TITOLI_A, OGGI - timedelta(days=1)))
        self.assertEqual(st.variazioni_etf("IE00B4L5Y983"), [])
        st.save_snapshot(_snap("IE00B4L5Y983", TITOLI_B))
        v = st.variazioni_etf("IE00B4L5Y983")
        self.assertEqual(len(v), 1)
        self.assertEqual(v[0].data_dopo, OGGI)
        # resta un solo snapshot (quello nuovo), come prima della 1.5.0
        self.assertEqual(st.snapshot_dates("IE00B4L5Y983"), [OGGI.isoformat()])
        st.elimina_etf("IE00B4L5Y983")
        self.assertEqual(st.variazioni_etf("IE00B4L5Y983"), [])
        st.close()

    def test_fotografie_solo_percentuali(self):
        from app.analytics.variazioni import confronta_fotografie, fotografia
        from app.database.store import Store
        pf1 = Portfolio([PortfolioPosition("IE00B4L5Y983", 7000.0),
                         PortfolioPosition("IE00B5BMR087", 3000.0)])
        snaps = {"IE00B4L5Y983": _snap("IE00B4L5Y983", TITOLI_A),
                 "IE00B5BMR087": _snap("IE00B5BMR087", TITOLI_B)}
        r1 = analyse(pf1, snaps, today=OGGI)
        f1 = fotografia(r1, pf1, giorno=OGGI - timedelta(days=1))
        testo = json.dumps(f1)
        self.assertNotIn("7000", testo)            # nessun importo in euro
        pf2 = Portfolio([PortfolioPosition("IE00B4L5Y983", 5000.0),
                         PortfolioPosition("IE00B5BMR087", 5000.0)])
        f2 = fotografia(analyse(pf2, snaps, today=OGGI), pf2, giorno=OGGI)
        st = Store(self.path)
        st.salva_fotografia(f1)
        st.salva_fotografia(f2)
        foto = st.fotografie()
        self.assertEqual([f["giorno"] for f in foto], [OGGI.isoformat(),
                                                        (OGGI - timedelta(days=1)).isoformat()])
        v = confronta_fotografie(foto[1], foto[0])
        self.assertTrue(v.portafoglio_cambiato)
        self.assertEqual({round(d.dopo) for d in v.pesi_etf}, {50})
        self.assertTrue(any(d.etichetta == "Japan" and d.diff < 0 for d in v.paesi))
        st.close()


# ================================================================ quote x NAV
class TestValutazioneQuote(unittest.TestCase):
    def setUp(self):
        from app.database.store import Store
        self._tmp = tempfile.TemporaryDirectory()
        self.st = Store(Path(self._tmp.name) / "c.db")

    def tearDown(self):
        self.st.close()
        self._tmp.cleanup()

    def test_cambi_bce_reali(self):
        from app.analytics.valutazione import leggi_xml_bce
        storico = leggi_xml_bce((FIX / "bce_eurofxref_90d.xml").read_bytes())
        self.assertGreater(len(storico), 55)
        giorno = leggi_xml_bce((FIX / "bce_eurofxref_giorno.xml").read_bytes())
        self.assertEqual(len(giorno), 1)
        tassi = next(iter(storico.values()))
        self.assertIn("USD", tassi)
        self.assertTrue(0.5 < tassi["USD"] < 2.0)
        self.assertEqual(leggi_xml_bce(b"<html>no</html>"), {})

    def test_cambio_del_giorno_o_precedente(self):
        self.st.salva_cambi({date(2026, 10, 23): {"USD": 1.10}, date(2026, 10, 26): {"USD": 1.12}})
        self.assertEqual(self.st.cambio("USD", date(2026, 10, 25)), (1.10, date(2026, 10, 23)))
        self.assertEqual(self.st.cambio("USD", date(2026, 10, 26)), (1.12, date(2026, 10, 26)))
        self.assertIsNone(self.st.cambio("JPY", date(2026, 10, 26)))
        self.assertEqual(self.st.ultimo_giorno_cambi(), date(2026, 10, 26))

    def test_importo_da_quote_e_nav(self):
        from app.analytics.valutazione import valuta_posizione
        from app.emittente.profilo import ProfiloETF
        self.st.salva_cambi({date(2026, 10, 27): {"USD": 1.1133}})
        p = ProfiloETF(isin="X", emittente="iShares", nav=104.52, valuta_nav="USD",
                       data_nav=date(2026, 10, 27), fonte_nav="https://x")
        e = valuta_posizione("X", 100.0, p, self.st, oggi=OGGI)
        self.assertAlmostEqual(e.importo, round(100 * 104.52 / 1.1133, 2))
        self.assertEqual(e.valutazione.data_cambio, date(2026, 10, 27))
        p_eur = ProfiloETF(isin="Y", nav=50.0, valuta_nav="EUR", data_nav=date(2026, 10, 27))
        self.assertAlmostEqual(valuta_posizione("Y", 10, p_eur, self.st, oggi=OGGI).importo, 500.0)

    def test_nessuna_stima_senza_nav_o_cambio(self):
        from app.analytics.valutazione import valuta_posizione
        from app.emittente.profilo import ProfiloETF
        e = valuta_posizione("Z", 10, ProfiloETF(isin="Z", emittente="UBS ETF"), self.st, oggi=OGGI)
        self.assertIsNone(e.importo)
        self.assertIn("UBS ETF", e.messaggio)
        p = ProfiloETF(isin="W", nav=10.0, valuta_nav="GBP", data_nav=date(2026, 10, 27))
        self.assertIsNone(valuta_posizione("W", 10, p, self.st, oggi=OGGI).importo)
        vecchio = ProfiloETF(isin="V", nav=10.0, valuta_nav="EUR", data_nav=date(2026, 9, 1))
        self.assertIsNone(valuta_posizione("V", 10, vecchio, self.st, oggi=OGGI).importo)

    def test_nav_senza_data_dichiarato(self):
        from app.analytics.valutazione import valuta_posizione
        from app.emittente.profilo import ProfiloETF
        p = ProfiloETF(isin="A", emittente="Amundi ETF", nav=16.5149, valuta_nav="EUR")
        e = valuta_posizione("A", 100, p, self.st, oggi=OGGI)
        self.assertAlmostEqual(e.importo, 1651.49)
        self.assertIn("non indica la data", e.messaggio)


# ================================================================ profili: NAV, P/E, TER
def _pagina(modello: str) -> tuple[str, str]:
    """Il testo della pagina di prodotto scaricata (tests/fixtures) il cui nome corrisponde
    al modello, e l'ISIN scritto nel nome del file (ultimo pezzo dopo «_»). Dove i file
    non ci sono l'errore nomina il file mancante, e il test è saltato."""
    trovate = sorted(FIX.glob(modello))
    percorso = trovate[0] if trovate else FIX / modello.replace("*", "ISIN")
    return percorso.read_text(encoding="utf-8"), percorso.stem.rsplit("_", 1)[-1]


class TestProfiliEmittenti(unittest.TestCase):
    def test_ishares(self):
        from app.emittente.profilo import TIPO_PE_STORICO, da_pagina_ishares
        h, isin = _pagina("ishares_pagina_*.html")
        p = da_pagina_ishares(h, isin, "https://www.ishares.com/it/investitore-privato/it/x")
        self.assertEqual((p.nav, p.valuta_nav, p.data_nav), (823.73, "USD", date(2026, 9, 17)))
        self.assertEqual((p.pe, p.pb, p.tipo_pe), (29.86, 5.6, TIPO_PE_STORICO))

    def test_vanguard(self):
        from app.emittente.profilo import da_pagina_vanguard
        h, isin = _pagina("vanguard_pagina_*.html")
        p = da_pagina_vanguard(h, isin, "u")
        self.assertEqual((p.nav, p.valuta_nav, p.data_nav), (192.08, "USD", date(2026, 9, 17)))
        self.assertEqual((p.ter, p.pe, p.pb), (0.14, 21.0, 3.6))
        self.assertEqual(p.data_valutazioni, date(2026, 8, 31))

    def test_spdr(self):
        from app.emittente.profilo import TIPO_PE_ATTESO, da_pagina_spdr
        h, isin = _pagina("spdr_pagina_*.html")
        p = da_pagina_spdr(h, isin, "u")
        self.assertEqual((p.nav, p.valuta_nav, p.data_nav), (53.46, "USD", date(2026, 9, 17)))
        self.assertEqual((p.pe, p.pb, p.tipo_pe), (19.42, 3.96, TIPO_PE_ATTESO))

    def test_xtrackers(self):
        from app.emittente.profilo import TIPO_PE_INDICE, da_scheda_xtrackers
        d = json.loads((FIX / "xtrackers_physical_metadata.json").read_text(encoding="utf-8"))
        p = da_scheda_xtrackers(d, "IE00BJ0KDQ92", "u")
        # il NAV nella valuta della classe, non la conversione in sterline
        self.assertEqual((p.nav, p.valuta_nav, p.data_nav), (159.98, "USD", date(2026, 9, 17)))
        self.assertEqual((p.pe, p.tipo_pe, p.base_pe), (19.43, TIPO_PE_INDICE, "indice"))

    def test_amundi_nav_senza_data(self):
        from app.emittente.profilo import ProfiloETF, da_amundi
        d = json.loads((FIX / "obb_amundi_profilo.json").read_text(encoding="utf-8"))
        pr = d["products"][0]
        p = da_amundi(pr["characteristics"], pr["productId"], "u")
        self.assertIsNotNone(p.nav)
        self.assertIsNone(p.data_nav)
        self.assertEqual(ProfiloETF.from_json(p.to_json()).nav, p.nav)


# ================================================================ J.P. Morgan
class TestJPMorgan(unittest.TestCase):
    def _fd(self, isin):
        return json.loads((FIX / f"jpm_product_data_{isin}.json").read_text(
            encoding="utf-8"))["fundData"]

    def test_posizioni_azionarie(self):
        from app.providers.jpmorgan import JPMorganProvider
        s = JPMorganProvider(None).parse(ETFMetadata(isin="IE00BF4G7076"), self._fd("IE00BF4G7076"))
        self.assertEqual(s.n_holdings, 255)
        self.assertAlmostEqual(s.sum_weights, 100.0, places=3)
        self.assertEqual(s.holdings_date, date(2026, 10, 27))
        self.assertEqual(s.basket_kind, BasketKind.PORTFOLIO)
        apple = next(h for h in s.holdings if h.security_isin == "US0378331005")
        self.assertEqual((apple.country_normalized, apple.asset_type), ("United States",
                                                                        AssetType.EQUITY))
        self.assertTrue(s.lookthrough_reliable())

    def test_posizioni_obbligazionarie_scadenza_dal_nome(self):
        from app.models.core import DataOrigin
        from app.providers.jpmorgan import JPMorganProvider, scadenza_cedola_dal_nome
        s = JPMorganProvider(None).parse(ETFMetadata(isin="IE00BDFC6G93"), self._fd("IE00BDFC6G93"))
        b = [h for h in s.holdings if h.asset_type == AssetType.BOND]
        self.assertEqual(len(b), 295)
        egitto = b[0]
        self.assertEqual((egitto.maturity, egitto.coupon), (date(2031, 2, 16), 5.875))
        self.assertEqual(egitto.maturity_origin, DataOrigin.NORMALIZED)
        self.assertEqual(egitto.bond_sector, "government")
        self.assertEqual(scadenza_cedola_dal_nome("X 5.75% 09/30/49"), (date(2049, 9, 30), 5.75))
        self.assertEqual(scadenza_cedola_dal_nome("JPMORGAN FRN"), (None, None))

    def test_profilo_nav_ter_obiettivo(self):
        from app.providers.jpmorgan import JPMorganProvider
        pr = JPMorganProvider(None)
        pr._dati["IE00BF4G7076"] = (1e18, self._fd("IE00BF4G7076"))
        p = pr.profilo(ETFMetadata(isin="IE00BF4G7076"))
        self.assertEqual((p.ter, p.nav, p.valuta_nav, p.data_nav),
                         (0.2, 76.6081, "USD", date(2026, 10, 27)))
        self.assertIn("S&P", p.indice)
        self.assertTrue(p.obiettivo.startswith("The Sub-Fund aims"))

    def test_isin_di_altri_emittenti(self):
        from app.networking.http import HttpError
        from app.providers.jpmorgan import JPMorganProvider
        http = mock.Mock()
        http.get.side_effect = HttpError("HTTP 500", status=500)
        self.assertIsNone(JPMorganProvider(http).resolve_etf("IE00B4L5Y983"))
        self.assertIsNone(JPMorganProvider(http).resolve_etf("US0378331005"))   # non IE/LU

    def test_sonda_breve_e_risposta_negativa_ricordata(self):
        """Un ISIN di un altro emittente non interroga il sito a ogni aggiornamento;
        un timeout non e' una risposta e si riprova solo dopo qualche ora."""
        from app.networking.http import HttpError
        from app.providers.jpmorgan import TIMEOUT_SONDA, JPMorganProvider
        with tempfile.TemporaryDirectory() as t:
            store = mock.Mock()
            store.path = Path(t) / "etfpa.sqlite3"
            http = mock.Mock()
            http.get.side_effect = HttpError("HTTP 500", status=500)
            self.assertIsNone(JPMorganProvider(http, store).resolve_etf("IE00BZ56SW52"))
            self.assertEqual(http.get.call_args.kwargs["timeout"], TIMEOUT_SONDA)
            self.assertEqual(http.get.call_args.kwargs["retries"], 0)
            # nuova sessione (nuovo provider): la risposta e' ricordata nel file
            self.assertIsNone(JPMorganProvider(http, store).resolve_etf("IE00BZ56SW52"))
            self.assertEqual(http.get.call_count, 1)
            self.assertTrue((Path(t) / "jpmorgan_non_etf.json").exists())
            # timeout: errore propagato, poi niente nuove richieste in questa sessione
            http.get.side_effect = HttpError("Errore di rete: Read timed out")
            pr = JPMorganProvider(http, store)
            with self.assertRaises(HttpError):
                pr.resolve_etf("LU0274208692")
            self.assertIsNone(pr.resolve_etf("LU0274208692"))
            self.assertEqual(http.get.call_count, 2)
            # ...una nuova sessione riprova (un solo timeout non basta per saltarlo)
            with self.assertRaises(HttpError):
                JPMorganProvider(http, store).resolve_etf("LU0274208692")
            self.assertEqual(http.get.call_count, 3)
            # due timeout in due sessioni: per un giorno l'ISIN non si chiede piu'
            self.assertIsNone(JPMorganProvider(http, store).resolve_etf("LU0274208692"))
            self.assertEqual(http.get.call_count, 3)
            # un timeout seguito da una risposta valida: il ricordo del timeout si cancella
            pr = JPMorganProvider(http, store)
            pr._ricorda_timeout("IE00BF4G7076")
            self.assertIn("IE00BF4G7076", pr._esclusi())
            http.get.side_effect = None
            http.get.return_value = mock.Mock(text=json.dumps({"fundData": self._fd("IE00BF4G7076")}))
            self.assertIsNotNone(pr.dati_prodotto("IE00BF4G7076", sonda=True))
            self.assertNotIn("IE00BF4G7076", pr._esclusi())


# ================================================================ HSBC
class TestHSBC(unittest.TestCase):
    def test_catalogo_completo_solo_etf_e_ricostruito_se_vecchio(self):
        from app.database.store import Store
        from app.providers.hsbc import HSBCProvider, VERSIONE_CATALOGO
        pagina = json.loads((FIX / "hsbc_elenco_etf_p1.json").read_text(encoding="utf-8"))
        oeic = json.loads(json.dumps(pagina["funds"][0]))
        oeic["name"] = "FTSE All-World Index Fund"
        for c in oeic["shareClasses"]:
            c["isin"] = "GB00BMJJJF91"
        risposta = dict(pagina, funds=pagina["funds"] + [oeic], paging={"totalPages": 1})
        with tempfile.TemporaryDirectory() as t:
            st = Store(Path(t) / "s.db")
            p = HSBCProvider(mock.Mock(), st)
            chiamate = []
            p._api = lambda percorso, comp, corpo: (chiamate.append(corpo), risposta)[1]
            # catalogo salvato da una versione precedente (senza versione): si rifa' subito
            st.save_provider_index("hsbc", [{"isin": "IE00BKY58G26", "payload": {}}])
            p._ensure_index()
            self.assertEqual(len(chiamate), 1)
            self.assertEqual(chiamate[0]["appliedFilters"], [])      # elenco completo
            self.assertIsNone(st.lookup_provider_index("GB00BMJJJF91", "hsbc"))   # non ETF
            r = st.lookup_provider_index("IE00BKY58G26", "hsbc")
            self.assertEqual(r["payload"]["versione_catalogo"], VERSIONE_CATALOGO)
            p._ensure_index()                                   # recente e attuale: niente rete
            self.assertEqual(len(chiamate), 1)
            st.close()

    def test_file_xls_azionario(self):
        from app.providers.hsbc import HSBCProvider
        p = HSBCProvider.__new__(HSBCProvider)
        s = HSBCProvider.parse(p, ETFMetadata(isin="IE00B4X9L533", asset_class="Equity"),
                               (FIX / "hsbc_holdings_IE00B4X9L533.xls").read_bytes())
        self.assertEqual(s.n_holdings, 1311)
        self.assertAlmostEqual(s.sum_weights, 100.0001, places=3)
        self.assertEqual(s.holdings_date, date(2026, 10, 23))
        az = [h for h in s.holdings if h.asset_type == AssetType.EQUITY]
        self.assertGreater(len(az), 1200)
        self.assertTrue(all(h.country_normalized for h in az if h.security_isin))
        cassa = next(h for h in s.holdings if h.name == "Capital Cash Ctrl")
        self.assertEqual(cassa.asset_type, AssetType.CASH)

    def test_file_xlsx_senza_pesi(self):
        from app.providers.hsbc import HSBCProvider
        p = HSBCProvider.__new__(HSBCProvider)
        s = HSBCProvider.parse(p, ETFMetadata(isin="IE0000LWQBF2", asset_class="Fixed Income"),
                               (FIX / "hsbc_holdings_IE0000LWQBF2.xlsx").read_bytes())
        self.assertAlmostEqual(s.sum_weights, 100.0, places=6)
        self.assertTrue(any("calcolati" in w for w in s.warnings))
        self.assertEqual(s.holdings_date, date(2026, 10, 27))
        b = [h for h in s.holdings if h.asset_type == AssetType.BOND]
        self.assertEqual(len(b), 168)
        self.assertEqual(b[0].maturity, date(2035, 5, 6))
        self.assertEqual(b[0].coupon, 4.75)
        self.assertNotIn(AssetType.UNKNOWN, {h.asset_type for h in s.holdings})

    def test_catalogo_degli_etf(self):
        from app.providers.hsbc import HSBCProvider
        d = json.loads((FIX / "hsbc_elenco_etf_p1.json").read_text(encoding="utf-8"))
        righe = HSBCProvider.righe_elenco(d)
        self.assertGreater(len(righe), 30)
        r = next(x for x in righe if x["isin"] == "IE00BKY58G26")
        self.assertEqual((r["payload"]["nav"], r["payload"]["valuta_nav"], r["payload"]["data_nav"]),
                         (28.02, "USD", "2026-10-27"))
        euro = next(x for x in righe if x["isin"] == "IE00B4K6B022")
        self.assertEqual(euro["payload"]["valuta_nav"], "EUR")

    def test_profilo_dalle_api(self):
        from app.database.store import Store
        from app.providers.hsbc import HSBCProvider
        cart = FIX / "hsbc_liste_IE00B4X9L533"
        pres = json.loads((FIX / "hsbc_presentazione_IE00B4X9L533.json").read_text(encoding="utf-8"))
        pagina = (FIX / "hsbc_pagina_IE00B4X9L533.html").read_text(encoding="utf-8")
        # le sezioni nell'ordine in cui il programma le chiede (quello della pagina)
        ordine = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(
            cart.glob("*.json"), key=lambda f: int(f.stem.rsplit("_", 1)[1]))]
        risposte = iter(ordine)

        def api(percorso, componente, corpo):
            if percorso.endswith("/presentation"):
                return pres
            return next(risposte)

        with tempfile.TemporaryDirectory() as t:
            st = Store(Path(t) / "h.db")
            righe = []
            for n in (1, 3):
                righe += HSBCProvider.righe_elenco(json.loads(
                    (FIX / f"hsbc_elenco_etf_p{n}.json").read_text(encoding="utf-8")))
            st.save_provider_index("hsbc", righe)
            p = HSBCProvider(mock.Mock(), st)
            risposta = mock.Mock(text=pagina)
            with mock.patch.object(p, "pagina", return_value=risposta), \
                    mock.patch.object(p, "_api", side_effect=api), \
                    mock.patch.object(p, "_ensure_index"):
                prof = p.profilo(ETFMetadata(isin="IE00B4X9L533", name="HSBC MSCI World"))
            st.close()
        self.assertEqual(prof.ter, 0.15)
        self.assertEqual(prof.indice, "MSCI World Net")
        self.assertEqual(prof.pe, 22.52)
        self.assertEqual(prof.data_valutazioni, date(2026, 9, 30))
        self.assertTrue(prof.obiettivo.startswith("The Fund aims to track"))
        self.assertEqual(prof.classe, "Equity")
        self.assertEqual((prof.nav, prof.valuta_nav, prof.data_nav),
                         (49.51, "USD", date(2026, 10, 27)))


# ================================================================ broker
class TestImportBroker(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _leggi(self, nome, testo, **kw):
        from app.importazione.broker import (
            estrai_righe, leggi_file, proponi_mappatura, trova_intestazione, unisci_doppioni,
        )
        p = self.dir / nome
        if isinstance(testo, bytes):
            p.write_bytes(testo)
        else:
            p.write_text(testo, encoding=kw.pop("encoding", "utf-8"))
        righe, formato = leggi_file(p)
        h = trova_intestazione(righe)
        m = proponi_mappatura(righe[h])
        r, dec = estrai_righe(righe, h, m, **kw)
        return unisci_doppioni(r), dec, formato, righe[h]

    def test_degiro_italiano(self):
        from app.importazione.broker import broker_riconosciuto
        r, dec, fmt, intest = self._leggi("Portfolio.csv",
            'Prodotto,Ticker/ISIN,Quantità,Chiusura,Valore locale,,Valore in EUR\n'
            'CASH & CASH FUND (EUR),,,,EUR,"12,34","12,34"\n'
            'ISHARES CORE MSCI WORLD UCITS ETF,IE00B4L5Y983,120,"104,52",EUR,"12542,40","12542,40"\n'
            'APPLE INC,US0378331005,10,"230,10",USD,"2301,00","2066,72"\n')
        self.assertEqual(dec, ",")
        self.assertEqual(broker_riconosciuto(intest), "Degiro")
        etf = next(x for x in r if x.isin == "IE00B4L5Y983")
        self.assertEqual((etf.quantita, etf.valore, etf.etf_probabile), (120.0, 12542.4, True))
        apple = next(x for x in r if x.isin == "US0378331005")
        self.assertFalse(apple.etf_probabile)
        self.assertFalse(next(x for x in r if not x.isin).importabile)

    def test_fineco_con_righe_sopra_e_migliaia(self):
        r, dec, _f, intest = self._leggi("fineco.csv",
            "Portafoglio titoli al 28/10/2026\n;\n"
            "Titolo;ISIN;Simbolo;Mercato;Quantità;P.zo medio di carico;Valore di carico;"
            "P.zo di mercato;Valore di mercato €;Var%\n"
            "ISHARES CORE MSCI WORLD;IE00B4L5Y983;SWDA;ETFplus;1.200;85,10;102.120,00;104,52;"
            "125.424,00;22,82\n"
            "X MSCI WORLD 1C;IE00BJ0KDQ92;XDWD;ETFplus;50;100,00;5.000,00;120,30;6.015,00;20,30\n"
            "ISHARES CORE MSCI WORLD;IE00B4L5Y983;SWDA;ETFplus;10;85,10;851,00;104,52;1.045,20;1\n",
            encoding="cp1252")
        self.assertEqual(dec, ",")
        a = next(x for x in r if x.isin == "IE00B4L5Y983")
        self.assertEqual((a.quantita, a.valore), (1210.0, 126469.2))     # due righe sommate
        self.assertIn("più righe nel file: sommate", a.note)
        x = next(x for x in r if x.isin == "IE00BJ0KDQ92")
        self.assertTrue(x.etf_probabile)

    def test_numeri_inglesi_e_isin_non_valido(self):
        r, dec, _f, _i = self._leggi("directa.csv",
            "Ticker,Description,ISIN,Quantity,Market value\n"
            "VWCE,Vanguard FTSE All-World UCITS ETF,IE00BK5BQT80,35,\"4,623.50\"\n"
            "XXX,Fondo errato,IE00BK5BQT81,3,\"1,000.00\"\n")
        self.assertEqual(dec, ".")
        self.assertEqual(r[0].valore, 4623.5)
        self.assertIsNone(next(x for x in r if x.nome == "Fondo errato").isin)

    def test_tabella_html_salvata_come_xls_e_xlsx(self):
        r, _d, fmt, _i = self._leggi("export.xls",
            "<html><table><tr><th>Strumento</th><th>Codice ISIN</th><th>Qta</th>"
            "<th>Controvalore</th></tr><tr><td>SPDR S&amp;P 500</td><td>IE00B6YX5C33</td>"
            "<td>5</td><td>2.500,00</td></tr></table></html>")
        self.assertEqual(fmt, "html")
        self.assertEqual((r[0].isin, r[0].quantita, r[0].valore), ("IE00B6YX5C33", 5.0, 2500.0))
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(["Elenco posizioni"])
        ws.append(["Nome", "ISIN", "Quantità", "Valore di mercato"])
        ws.append(["AMUNDI MSCI WORLD", "IE000BI8OT95", 12.5, 2299.61])
        wb.save(self.dir / "b.xlsx")
        r, _d, fmt, _i = self._leggi("b2.xlsx", (self.dir / "b.xlsx").read_bytes())
        self.assertEqual(fmt, "xlsx")
        self.assertEqual((r[0].quantita, r[0].valore), (12.5, 2299.61))


# ================================================================ servizio
class _HttpFinto:
    """Nessuna rete: ogni richiesta fallisce come un sito irraggiungibile."""

    def __init__(self):
        from app.networking.http import RateLimiter
        self.limiter = RateLimiter(0.0)

    def request(self, *a, **k):
        from app.networking.http import HttpError
        raise HttpError("rete disabilitata nei test")

    get = post = request

    def close(self):
        pass


class TestServizio150(unittest.TestCase):
    def setUp(self):
        from app.database.store import Store
        from app.emittente.profilo import TIPO_PE_STORICO, ProfiloETF
        from app.service import AppService
        self._tmp = tempfile.TemporaryDirectory()
        self.st = Store(Path(self._tmp.name) / "s.db")
        self.svc = AppService(store=self.st, http=_HttpFinto())
        for isin, titoli, nome, ter, indice in (
                ("IE00B4L5Y983", TITOLI_A, "iShares Core MSCI World", 0.20, "MSCI World"),
                ("IE00B5BMR087", TITOLI_B, "iShares Core S&P 500", 0.07, "S&P 500")):
            self.st.save_metadata(ETFMetadata(isin=isin, name=nome, provider="iShares / BlackRock",
                                              provider_key=isin, asset_class="Equity", ter=ter,
                                              aggiornato_il=datetime.now()))
            self.st.save_snapshot(_snap(isin, titoli))
            self.st.save_profilo(ProfiloETF(isin=isin, emittente="iShares", ter=ter, indice=indice,
                                            pe=20.0, tipo_pe=TIPO_PE_STORICO, nav=100.0,
                                            valuta_nav="EUR", data_nav=date.today()))
        self.svc.set_portfolio(Portfolio([PortfolioPosition("IE00B4L5Y983", 6000.0),
                                          PortfolioPosition("IE00B5BMR087", 4000.0)]))
        self.svc.refresh_all(offline=True)

    def tearDown(self):
        self.svc.close()
        self.st.close()
        self._tmp.cleanup()

    def test_costi_fattori_aree(self):
        self.svc.analyse()
        c = self.svc.costi()
        self.assertAlmostEqual(c.costo_annuo, 6000 * 0.002 + 4000 * 0.0007)
        f = self.svc.fattori()
        self.assertEqual({d.etichetta for d in f.dimensioni},
                         {"Grandi e medie aziende", "Grandi aziende"})
        aree = self.svc.aree()
        self.assertAlmostEqual(sum(a.esposizione for a in aree), 10000.0, places=6)
        self.assertEqual(self.svc.aree_resto(), [])

    def test_aree_sommano_al_cento_e_obiettivi_sul_paese_noto(self):
        """Un ETF senza dati non ha paese: riga a parte nelle aree, fuori dagli obiettivi."""
        self.svc.add_position("IE00BZ56SW52", 2000.0)
        res = self.svc.analyse()
        resto = dict(self.svc.aree_resto())
        self.assertAlmostEqual(resto["ETF non analizzati (esclusi o senza dati)"], 2000.0)
        somma = sum(a.esposizione for a in self.svc.aree()) + sum(resto.values())
        self.assertAlmostEqual(somma, res.equity_base, places=6)
        self.svc.imposta_obiettivi({"aree": {"Nord America": 60, "Europa": 40}})
        c = self.svc.esito_obiettivi().confronto("aree")
        self.assertAlmostEqual(sum(v.pct_attuale for v in c.voci), 100.0, places=6)
        self.assertTrue(any("non è attribuito a nessuna area" in n for n in c.note))

    def test_obiettivi_salvati_e_confrontati(self):
        self.svc.analyse()
        self.assertTrue(self.svc.imposta_obiettivi({"etf": {"IE00B4L5Y983": 50}}))
        self.assertEqual(self.svc.imposta_obiettivi({"etf": {"IE00B4L5Y983": 50,
                                                             "IE00B5BMR087": 50}}), [])
        e = self.svc.esito_obiettivi(2000.0)
        c = e.confronto("etf")
        self.assertAlmostEqual(c.versamento["IE00B5BMR087"], 2000.0)
        p = Path(self._tmp.name) / "pf.json"
        self.svc.save_portfolio(p)
        self.assertIn("obiettivi", json.loads(p.read_text(encoding="utf-8")))

    def test_quote_valutate_dal_nav(self):
        self.svc.imposta_quote("IE00B4L5Y983", 70.0)
        esiti = self.svc.aggiorna_valutazioni(offline=True)
        self.assertEqual(len(esiti), 1)
        pos = self.svc.portfolio.positions[0]
        self.assertAlmostEqual(pos.amount, 7000.0)
        self.assertEqual(pos.valutazione.valuta, "EUR")
        self.svc.imposta_importo("IE00B4L5Y983", 6500.0)
        self.assertIsNone(pos.quote)
        self.assertAlmostEqual(pos.amount, 6500.0)

    def test_avviso_se_l_importo_dalle_quote_non_si_calcola(self):
        from app.emittente.profilo import ProfiloETF
        # nessun avviso con il NAV disponibile
        self.svc.imposta_quote("IE00B4L5Y983", 70.0)
        self.svc.aggiorna_valutazioni(offline=True)
        self.assertEqual(self.svc.quote_da_segnalare(), [])
        # emittente senza NAV (come UBS): nuovo ETF in quote con importo 0
        self.st.save_profilo(ProfiloETF(isin="IE00B5BMR087", emittente="UBS", ter=0.07))
        getattr(self.svc, "profili", {}).pop("IE00B5BMR087", None)   # riletto dal database
        self.svc.imposta_quote("IE00B5BMR087", 30.0)
        self.svc.portfolio.positions[1].amount = 0.0
        self.svc.aggiorna_valutazioni(offline=True)
        voci = self.svc.quote_da_segnalare()
        self.assertEqual([v["isin"] for v in voci], ["IE00B5BMR087"])
        self.assertIn("NAV", voci[0]["messaggio"])
        riep = self.svc.controllo()
        avviso = next(a for a in riep.avvisi if a.categoria == "Importo dalle quote")
        self.assertEqual(avviso.isin, "IE00B5BMR087")
        self.assertIn("vale 0", avviso.dettaglio)
        self.assertIn("Importo", avviso.azione)
        # l'importo scritto a mano toglie l'avviso
        self.svc.imposta_importo("IE00B5BMR087", 4000.0)
        self.assertEqual(self.svc.quote_da_segnalare(), [])
        # NAV vecchio: l'importo resta quello calcolato l'ultima volta, con avviso
        pos = self.svc.portfolio.positions[0]
        pos.valutazione.data_nav = date.today() - timedelta(days=20)
        voci = self.svc.quote_da_segnalare()
        self.assertEqual(len(voci), 1)
        self.assertIsNotNone(voci[0]["data_nav"])

    def test_fotografia_registrata_dall_analisi(self):
        self.svc.analyse()
        self.assertEqual(len(self.st.fotografie()), 1)

    def test_simulazione_non_tocca_il_portafoglio(self):
        self.svc.analyse()
        prima = [(p.isin, p.amount) for p in self.svc.portfolio.positions]
        sim = self.svc.simula([("IE00B4L5Y983", 6000.0), ("IE00B5BMR087", 9000.0)], offline=True)
        self.assertEqual([(p.isin, p.amount) for p in self.svc.portfolio.positions], prima)
        self.assertAlmostEqual(sim.totale_dopo, 15000.0)
        self.assertEqual(next(e for e in sim.etf if e.isin == "IE00B5BMR087").stato, "modificato")
        ter = next(c for c in sim.costi if c.etichetta.startswith("TER"))
        self.assertLess(ter.dopo, ter.prima)

    def test_simulazione_con_etf_nuovo_e_sovrapposizione(self):
        from app.models.core import ETFMetadata as M
        isin = "IE00BK5BQT80"
        self.st.save_metadata(M(isin=isin, name="Vanguard FTSE All-World", provider="Vanguard",
                                provider_key=isin, asset_class="Equity",
                                aggiornato_il=datetime.now()))
        self.st.save_snapshot(_snap(isin, TITOLI_A))
        self.svc.analyse()
        sim = self.svc.simula([("IE00B4L5Y983", 6000.0), ("IE00B5BMR087", 4000.0),
                               (isin, 5000.0)], offline=True)
        self.assertEqual(sim.problemi, [])
        s = next(x for x in sim.sovrapposizioni if x.isin == isin)
        self.assertGreater(s.percentuale, 50.0)
        # quota del nuovo ETF gia' posseduta >= sovrapposizione dei pesi (somma dei minimi)
        self.assertGreaterEqual(s.quota_gia_posseduta + 1e-9, s.percentuale)
        self.assertLessEqual(s.quota_gia_posseduta, 100.0 + 1e-6)
        self.svc.applica_simulazione([("IE00B4L5Y983", 6000.0), (isin, 5000.0)])
        self.assertEqual([p.isin for p in self.svc.portfolio.positions], ["IE00B4L5Y983", isin])

    def test_import_posizioni(self):
        esito = self.svc.importa_posizioni([{"isin": "IE00B4L5Y983", "importo": 8000.0},
                                            {"isin": "IE00BK5BQT80", "importo": 0.0, "quote": 3.0}])
        self.assertEqual((esito["aggiunti"], esito["aggiornati"]), (1, 1))
        pos = {p.isin: p for p in self.svc.portfolio.positions}
        self.assertAlmostEqual(pos["IE00B4L5Y983"].amount, 8000.0)
        self.assertEqual(pos["IE00BK5BQT80"].quote, 3.0)

    def test_export_completo(self):
        from openpyxl import load_workbook
        self.svc.analyse()
        self.svc.imposta_obiettivi({"tipi": {"azioni": 100}})
        with tempfile.TemporaryDirectory() as t:
            esito = self.svc.esporta_tutto(t)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                wb = load_workbook(esito["excel"])
            for foglio in ("Costi e fattori", "Aree e mercati", "Obiettivi"):
                self.assertIn(foglio, wb.sheetnames)
            port = wb["Portafoglio"]
            self.assertEqual(port.cell(4, 18).value, "TER")
            nomi = {Path(p).name for p in esito["csv"]}
            self.assertTrue({"costs.csv", "areas.csv", "factors.csv", "targets.csv"} <= nomi)
            with open(Path(t) / [n for n in os.listdir(t)][0] / "CSV" / "costs.csv",
                      encoding="utf-8-sig") as f:
                righe = list(csv.reader(f, delimiter=";"))
            self.assertEqual(len(righe), 3)
            pdf = self.svc.report_pdf(Path(t) / "r.pdf")
            self.assertGreater(pdf.stat().st_size, 20000)


# ================================================================ guida e build
class TestGuida150(unittest.TestCase):
    RADICE = Path(__file__).resolve().parents[2]

    def setUp(self):
        import re
        self.html = (self.RADICE / "resources" / "guida" / "guida.html").read_text(encoding="utf-8")
        self.sorgente = (self.RADICE / "app" / "gui" / "schede_150.py").read_text(encoding="utf-8")
        self.re = re

    def test_schede_e_sotto_schede_nuove_spiegate(self):
        schede = self.re.findall(r'addTab\([\w.]+, (?:tr\()?"([^"]+)"\)', self.sorgente)
        self.assertGreaterEqual(len(schede), 8)
        for t in schede:
            self.assertIn(t.replace("Qualita'", "Qualità"), self.html, t)
        for anc in ("broker", "quote", "costi", "obiettivi", "variazioni", "simulatore",
                    "aree", "mappa"):
            self.assertIn(f'id="{anc}"', self.html)

    def test_capitoli_numerati_in_ordine_con_indice(self):
        capitoli = self.re.findall(r'<h2 id="([^"]+)">(\d+)\. ', self.html)
        self.assertEqual([int(n) for _i, n in capitoli], list(range(1, len(capitoli) + 1)))
        # dalla guida riscritta (29/10/2026) l'indice e' diviso in parti e finisce
        # con il commento "fine indice"
        indice = self.html[self.html.index('<h2 id="indice">'):
                           self.html.index("<!-- fine indice -->")]
        self.assertEqual(self.re.findall(r'href="#([^"]+)"', indice), [i for i, _n in capitoli])
        # i rimandi "capitolo N" puntano al capitolo giusto
        numero = {i: int(n) for i, n in capitoli}
        for anc, n in self.re.findall(r'href="#([^"]+)">capitolo (\d+)</a>', self.html):
            if anc in numero:
                self.assertEqual(numero[anc], int(n), anc)

    def test_limitazioni_dichiarate(self):
        for frase in ("robots.txt", "Fidelity", "UBS", "non stima mai", "BCE", "10 giorni",
                      "media armonica", "solo descrittivo", "Applica al portafoglio"):
            self.assertIn(frase.lower(), self.html.lower(), frase)

    def test_build_include_mappa_e_xlrd(self):
        spec = (self.RADICE / "build.spec").read_text(encoding="utf-8")
        self.assertIn('"mappa"', spec)
        self.assertIn('collect_submodules("xlrd")', spec)
        self.assertIn('collect_submodules("app.importazione")', spec)
        self.assertIn("xlrd", (self.RADICE / "requirements.txt").read_text(encoding="utf-8"))

    def test_fonti_verificate_con_i_nuovi_emittenti(self):
        from app.providers.registry import VERIFICATION_MATRIX
        testo = " ".join(str(vars(r)) for r in VERIFICATION_MATRIX)
        for nome in ("HSBC", "J.P. Morgan", "Fidelity"):
            self.assertIn(nome, testo)


# ================================================================ interfaccia
try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QT = True
except Exception:                                      # pragma: no cover
    QT = False


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestInterfaccia150(TestServizio150):
    """Le stesse prove del servizio, piu' la finestra principale."""

    def setUp(self):
        super().setUp()
        from app.gui.main_window import MainWindow
        self.app = QApplication.instance() or QApplication([])
        os.environ["ETFPA_NO_AUTOLOAD"] = "1"
        self.win = MainWindow(self.svc)
        self.win._on_analysed(self.svc.analyse())

    def tearDown(self):
        self.win._busy = False
        self.win.close()
        super().tearDown()

    def test_schede_nuove(self):
        titoli = [self.win.tabs.tabText(i) for i in range(self.win.tabs.count())]
        for t in ("Costi e fattori", "Obiettivi", "Variazioni"):
            self.assertIn(t, titoli)
        self.assertEqual([self.win.paesi_tabs.tabText(i) for i in range(self.win.paesi_tabs.count())],
                         ["Per paese", "Aree e mercati", "Mappa"])
        self.assertEqual(self.win.costi_model.rowCount(), 2)
        self.assertGreater(self.win.aree_model.rowCount(), 3)
        self.assertIn("TER medio", self.win.costi_head.text())
        self.assertIn("l'anno", self.win.cards["costo"].value.text())
        self.assertTrue(self.win.mappa._valori)
        img = self.win.mappa.grab()
        self.assertFalse(img.isNull())

    def test_ricerca_nella_tabella_portafoglio(self):
        self.win.pf_search.setText("S&P")
        self.assertEqual(self.win.pf_proxy.rowCount(), 1)
        self.assertIn("1 di 2", self.win.pf_totale.text())
        self.win.pf_search.clear()
        self.assertEqual(self.win.pf_proxy.rowCount(), 2)

    def test_importo_e_quote_modificabili(self):
        from PySide6.QtCore import Qt
        colonne = [self.win.pf_model.column_title(c) for c in range(self.win.pf_model.columnCount())]
        c_imp, c_quote = colonne.index("Importo"), colonne.index("Quote")
        idx = self.win._indice_vista_pf(0, c_imp)
        self.assertTrue(self.win.pf_proxy.flags(idx) & Qt.ItemFlag.ItemIsEditable)
        self.assertTrue(self.win.pf_proxy.setData(idx, "6.500,00"))
        self.assertAlmostEqual(self.svc.portfolio.positions[0].amount, 6500.0)
        idx = self.win._indice_vista_pf(1, c_quote)
        self.assertTrue(self.win.pf_proxy.setData(idx, "45"))
        self.assertAlmostEqual(self.svc.portfolio.positions[1].amount, 4500.0)
        with mock.patch("app.gui.main_window.QMessageBox.warning"):
            self.assertFalse(self.win.pf_proxy.setData(idx, "abc"))

    def test_finestra_simulatore_e_risultato(self):
        from app.gui.simulatore_dialog import SimulatoreDialog, html_simulazione
        d = SimulatoreDialog(self.svc, self.win.pool, self.win)
        self.assertEqual(d.tabella.rowCount(), 2)
        d.tabella.item(1, 3).setText("0")
        pos, err = d.posizioni()
        self.assertEqual((len(pos), err), (1, []))
        sim = self.svc.simula(pos, offline=True)
        html = html_simulazione(sim)
        self.assertIn("tolto", html)
        d.close()

    def test_finestra_obiettivi(self):
        from app.gui.obiettivi_dialog import ObiettiviDialog
        d = ObiettiviDialog(self.svc, None, self.win)
        d.g_etf._da_oggi()
        ob = d.obiettivi()
        self.assertAlmostEqual(sum(ob["etf"].values()), 100.0, places=1)
        d.close()

    def test_finestra_import_broker(self):
        from app.gui.importa_broker_dialog import ImportaBrokerDialog
        p = Path(self._tmp.name) / "Portfolio.csv"
        p.write_text("Product,Symbol/ISIN,Amount,Closing,Local value,,Value in EUR\n"
                     "ISHARES CORE MSCI WORLD,IE00B4L5Y983,10,104.52,EUR,1045.20,1045.20\n"
                     "APPLE INC,US0378331005,1,230.10,USD,230.10,206.67\n", encoding="utf-8")
        d = ImportaBrokerDialog(self.svc, self.win)
        self.assertTrue(d.carica(str(p)))
        self.assertEqual([r.isin for r in d.scelte()], ["IE00B4L5Y983"])
        d._accetta()
        self.assertEqual(d.voci, [{"isin": "IE00B4L5Y983", "importo": 1045.2, "quote": None}])

    def test_aggiungi_etf_in_quote(self):
        from app.gui.dialogs import AddETFDialog
        d = AddETFDialog(self.win)
        d.text.setPlainText("IE00B4L5Y983 12,5q\nIE00B5BMR087 1.000")
        d._accept()
        self.assertEqual(d.positions, [("IE00B4L5Y983", 0.0, None, 12.5),
                                       ("IE00B5BMR087", 1000.0, None)])


if __name__ == "__main__":
    unittest.main()
