"""ETF a replica ibrida e sintetica: il paniere pubblicato NON e' l'esposizione.

CASO REALE CHE HA GENERATO QUESTI TEST
--------------------------------------
LU2903252349 - Scalable MSCI AC World Xtrackers UCITS ETF 1C.
L'utente lo confrontava con i dati dell'emittente e non tornava niente.

Verificato sul sito DWS il 19/09/2026:

  * la pagina di prodotto dichiara "Strategy: Hybrid";
  * l'API holdings restituisce DUE tabelle, ciascuna con pesi che sommano
    al 100%: una di 750 righe (ASML, HSBC, Roche... Stati Uniti allo 0,4%,
    Giappone al 21,4%) e una di 55 righe (NVIDIA, Apple, Travelers...
    Stati Uniti al 100%);
  * il file XLSX/CSV scaricabile contiene SOLO la prima.

Nessuna delle due e' MSCI ACWI, che e' l'esposizione economica reale e nel
quale gli Stati Uniti pesano circa il 65%. Sono panieri di sostituzione e di
garanzia. Il programma li leggeva correttamente ma li presentava come
portafoglio del fondo: un utente vedeva "0,4% Stati Uniti" su un ETF mondiale.

Il file era formalmente perfetto - titoli veri, Paesi veri, pesi a 100% - ed
e' esattamente per questo che l'errore non si vedeva.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import unittest

from app.data_quality.validation import classify_basket
from app.models.core import (
    AssetType, BasketKind, DataOrigin, FetchStatus, Holding, HoldingsSnapshot,
    ReplicationMethod,
)


def _h(nome: str, peso: float, paese: str, tipo: AssetType = AssetType.EQUITY,
       isin: str = "XX0000000000") -> Holding:
    return Holding(etf_isin=isin, name=nome, weight=peso,
                   country_raw=paese or None, country_normalized=paese or None,
                   asset_type=tipo,
                   country_origin=(DataOrigin.PROVIDER if paese else DataOrigin.MISSING))


def paniere_sostitutivo() -> HoldingsSnapshot:
    """Struttura del paniere reale di LU2903252349 (quote aggregate per Paese)."""
    return HoldingsSnapshot(
        etf_isin="LU2903252349",
        holdings=[
            _h("ASML HOLDING", 2.54, "Netherlands"),
            _h("HSBC HOLDINGS PLC", 1.42, "United Kingdom"),
            _h("ROCHE PS PAR AG", 1.24, "Switzerland"),
            _h("ROYAL BANK OF CANADA", 1.13, "Canada"),
            _h("resto Giappone", 21.4, "Japan"),
            _h("resto Canada", 10.8, "Canada"),
            _h("resto Regno Unito", 9.3, "United Kingdom"),
            _h("resto Svizzera", 7.0, "Switzerland"),
            _h("resto Francia", 8.1, "France"),
            _h("resto Germania", 7.7, "Germany"),
            _h("resto Australia", 6.0, "Australia"),
            _h("resto Paesi Bassi", 3.5, "Netherlands"),
            _h("altri mercati", 19.47, "Sweden"),
            _h("briciola USA", 0.40, "United States"),
        ],
        status=FetchStatus.OK,
    )


def paniere_fisico_mondiale() -> HoldingsSnapshot:
    """Un vero MSCI World a replica fisica: gli Stati Uniti pesano davvero."""
    return HoldingsSnapshot(
        etf_isin="IE00BJ0KDQ92",
        holdings=[
            _h("APPLE", 5.0, "United States"),
            _h("NVIDIA", 4.8, "United States"),
            _h("MICROSOFT", 4.1, "United States"),
            _h("resto Stati Uniti", 57.1, "United States"),
            _h("Giappone", 5.5, "Japan"),
            _h("Regno Unito", 3.6, "United Kingdom"),
            _h("resto del mondo", 19.9, "France"),
        ],
        status=FetchStatus.OK,
    )


# --------------------------------------------------------------------------- #
class TestReplicaDichiarataDallEmittente(unittest.TestCase):
    """Prima rete: l'emittente dice com'e' fatto il fondo. Gli si crede."""

    def test_ibrida_non_e_esposizione_economica(self):
        kind, note = classify_basket(paniere_sostitutivo(), ReplicationMethod.HYBRID)
        self.assertEqual(kind, BasketKind.HYBRID_BASKET)
        self.assertTrue(any("ibrida" in n for n in note), note)

    def test_sintetica_non_e_esposizione_economica(self):
        kind, _ = classify_basket(paniere_sostitutivo(), ReplicationMethod.SYNTHETIC)
        self.assertEqual(kind, BasketKind.SUBSTITUTE_BASKET)

    def test_fisica_resta_portafoglio(self):
        kind, _ = classify_basket(paniere_fisico_mondiale(), ReplicationMethod.PHYSICAL)
        self.assertEqual(kind, BasketKind.PORTFOLIO)

    def test_un_ibrido_non_entra_nelle_aggregazioni(self):
        snap = paniere_sostitutivo()
        snap.replication = ReplicationMethod.HYBRID
        snap.basket_kind = BasketKind.SUBSTITUTE_BASKET
        self.assertFalse(snap.lookthrough_reliable())

    def test_la_ridondanza_protegge_da_una_classificazione_mancata(self):
        """Se un provider dimenticasse di classificare il paniere, la replica
        dichiarata deve bastare da sola a tenerlo fuori."""
        snap = paniere_sostitutivo()
        snap.replication = ReplicationMethod.HYBRID
        snap.basket_kind = BasketKind.PORTFOLIO      # classificazione sbagliata
        self.assertFalse(snap.lookthrough_reliable())


class TestComponentiMultiple(unittest.TestCase):
    """Seconda rete: l'emittente pubblica piu' panieri, noi ne abbiamo uno."""

    def test_due_componenti_rendono_il_file_parziale(self):
        kind, note = classify_basket(paniere_sostitutivo(),
                                     ReplicationMethod.UNKNOWN,
                                     n_published_components=2)
        self.assertEqual(kind, BasketKind.PARTIAL_COMPONENT)
        self.assertTrue(any("componenti distinte" in n for n in note), note)

    def test_una_sola_componente_non_cambia_nulla(self):
        kind, _ = classify_basket(paniere_fisico_mondiale(),
                                  ReplicationMethod.PHYSICAL,
                                  n_published_components=1)
        self.assertEqual(kind, BasketKind.PORTFOLIO)

    def test_componenti_ignote_non_bloccano_un_etf_sano(self):
        kind, _ = classify_basket(paniere_fisico_mondiale(),
                                  ReplicationMethod.PHYSICAL,
                                  n_published_components=None)
        self.assertEqual(kind, BasketKind.PORTFOLIO)

    def test_un_file_parziale_non_entra_nelle_aggregazioni(self):
        snap = paniere_sostitutivo()
        snap.basket_kind = BasketKind.PARTIAL_COMPONENT
        self.assertFalse(snap.lookthrough_reliable())


class TestContraddizioneCiBenchmark(unittest.TestCase):
    """Terza rete: per gli emittenti che non dichiarano niente.

    Non inventa e non corregge alcun numero: puo' soltanto escludere un ETF,
    che e' la direzione giusta in cui sbagliare."""

    def test_un_mondiale_senza_stati_uniti_viene_escluso(self):
        kind, note = classify_basket(
            paniere_sostitutivo(), ReplicationMethod.UNKNOWN,
            benchmark_hint="Scalable MSCI AC World Xtrackers UCITS ETF 1C")
        self.assertEqual(kind, BasketKind.SUBSTITUTE_BASKET)
        self.assertTrue(any("Stati Uniti pesano solo" in n for n in note), note)

    def test_un_mondiale_con_gli_stati_uniti_passa(self):
        kind, _ = classify_basket(
            paniere_fisico_mondiale(), ReplicationMethod.UNKNOWN,
            benchmark_hint="Xtrackers MSCI World UCITS ETF 1C")
        self.assertEqual(kind, BasketKind.PORTFOLIO)

    def test_un_etf_europeo_senza_stati_uniti_e_normale(self):
        """Il controllo non deve scattare su chi gli Stati Uniti non li ha
        per costruzione: sarebbe un falso allarme su meta' del listino."""
        kind, _ = classify_basket(
            paniere_sostitutivo(), ReplicationMethod.UNKNOWN,
            benchmark_hint="Xtrackers Euro Stoxx 50 UCITS ETF")
        self.assertEqual(kind, BasketKind.PORTFOLIO)

    def test_uno_sp500_senza_stati_uniti_viene_escluso(self):
        kind, _ = classify_basket(
            paniere_sostitutivo(), ReplicationMethod.UNKNOWN,
            benchmark_hint="Xtrackers S&P 500 Swap UCITS ETF")
        self.assertEqual(kind, BasketKind.SUBSTITUTE_BASKET)

    def test_senza_paesi_il_controllo_si_astiene(self):
        """Meglio non concludere che concludere male: se i Paesi mancano il
        confronto non si fa."""
        snap = HoldingsSnapshot(
            etf_isin="XX0000000000",
            holdings=[_h("titolo senza paese", 100.0, "")],
            status=FetchStatus.OK)
        kind, _ = classify_basket(snap, ReplicationMethod.UNKNOWN,
                                  benchmark_hint="MSCI World")
        self.assertEqual(kind, BasketKind.PORTFOLIO)


class TestNessunaRegressione(unittest.TestCase):
    def test_un_fisico_dichiarato_resta_analizzabile(self):
        snap = paniere_fisico_mondiale()
        snap.replication = ReplicationMethod.PHYSICAL
        snap.basket_kind = BasketKind.PORTFOLIO
        self.assertTrue(snap.lookthrough_reliable())

    def test_replica_ignota_con_titoli_veri_resta_analizzabile(self):
        snap = paniere_fisico_mondiale()
        kind, _ = classify_basket(snap, ReplicationMethod.UNKNOWN)
        snap.basket_kind = kind
        snap.replication = ReplicationMethod.UNKNOWN
        self.assertEqual(kind, BasketKind.PORTFOLIO)
        self.assertTrue(snap.lookthrough_reliable())

    def test_lo_swap_esplicito_continua_a_essere_riconosciuto(self):
        snap = HoldingsSnapshot(
            etf_isin="XX0000000001",
            holdings=[_h("SWAP TRS", 40.0, "", AssetType.SWAP),
                      _h("collaterale", 60.0, "Germany")],
            status=FetchStatus.OK)
        kind, _ = classify_basket(snap, ReplicationMethod.UNKNOWN)
        self.assertNotEqual(kind, BasketKind.PORTFOLIO)


if __name__ == "__main__":
    unittest.main()
