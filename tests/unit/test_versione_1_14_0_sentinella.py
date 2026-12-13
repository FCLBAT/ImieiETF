"""1.14.0: la sentinella settimanale delle fonti automatiche.

tools/sentinella.py prova due ETF (un azionario e un obbligazionario) per ognuno dei nove
emittenti con fonte automatica, con la catena del programma; riprova una volta gli
emittenti falliti; scrive il rapporto e decide quali segnalazioni aprire, commentare o
chiudere. .github/workflows/sentinella.yml la lancia una volta a settimana e a mano, ed
esegue le decisioni con gh.

Questi test non usano la rete: le risposte degli emittenti sono simulate. La prova dal
vero si fa lanciando lo strumento.
"""
import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)

import contextlib
import csv
import importlib.util
import io
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
from datetime import date
from pathlib import Path
from unittest import mock

from app.config import APP_VERSION, NOME_PROGRAMMA
from app.models.core import (
    ETFMetadata, FetchStatus, Holding, HoldingsSnapshot, ReplicationMethod,
)
from app.providers.registry import PROVIDER_CLASSES
from app.utils.parsing import is_valid_isin

RADICE = Path(__file__).resolve().parents[2]
STRUMENTO = RADICE / "tools" / "sentinella.py"
FLUSSO = RADICE / ".github" / "workflows" / "sentinella.yml"
RILASCIO = RADICE / ".github" / "workflows" / "rilascio.yml"
DIMOSTRATIVO = RADICE / "tools" / "portafoglio_dimostrativo.json"
INVENTARIO = RADICE / "docs" / "INVENTARIO_ETF.csv"
CORSA = "https://github.com/esempio/progetto/actions/runs/123"

AUTOMATICI = {"ishares", "amundi", "spdr", "hsbc", "vanguard", "jpmorgan", "franklin",
              "vaneck", "invesco"}
#: file del progetto (già nella 1.13.0) da cui la sentinella può prendere gli ISIN
ORIGINI_AMMESSE = {"tools/portafoglio_dimostrativo.json", "tools/live_check.py",
                   "docs/INVENTARIO_ETF.csv", "tools/verifica_end_to_end.py",
                   "tests/unit/test_franklin.py", "tests/unit/test_vaneck_catalogo.py",
                   "tests/unit/test_invesco.py", "app/providers/registry.py"}


def _carica():
    """Lo strumento come modulo, senza scrivere file compilati in tools/."""
    spec = importlib.util.spec_from_file_location("_sentinella_in_prova", STRUMENTO)
    modulo = importlib.util.module_from_spec(spec)
    scrive_pyc = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(modulo)
    finally:
        sys.dont_write_bytecode = scrive_pyc
    return modulo


S = _carica()


def _muto(funzione, *argomenti, **opzioni):
    """Esegue senza stampare nulla (lo strumento racconta ogni tentativo)."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return funzione(*argomenti, **opzioni)


def _uscita(funzione, *argomenti):
    flusso = io.StringIO()
    with contextlib.redirect_stdout(flusso), contextlib.redirect_stderr(io.StringIO()):
        codice = funzione(*argomenti)
    return codice, flusso.getvalue()


# ---------------------------------------------------------------------------
# L'elenco degli ETF
# ---------------------------------------------------------------------------

class TestElenco(unittest.TestCase):
    def test_nove_emittenti_automatici_due_etf_ciascuno(self):
        automatici = {c.key for c in PROVIDER_CLASSES
                      if not getattr(c, "solo_import_manuale", False)}
        self.assertEqual(automatici, AUTOMATICI)
        self.assertEqual(set(S.EMITTENTI), AUTOMATICI)
        self.assertEqual(list(S.EMITTENTI), ["ishares", "amundi", "spdr", "hsbc", "vanguard",
                                             "jpmorgan", "franklin", "vaneck", "invesco"])
        # HSBC e Vanguard ci sono per decisione dell'autore
        self.assertEqual(S.EMITTENTI["hsbc"], "HSBC")
        self.assertEqual(S.EMITTENTI["vanguard"], "Vanguard")
        for chiave in S.EMITTENTI:
            with self.subTest(emittente=chiave):
                suoi = [e for e in S.ETF_DA_PROVARE if e.emittente == chiave]
                self.assertEqual(len(suoi), 2)
                # un azionario e un obbligazionario: tutti e nove ne hanno
                self.assertEqual(sorted(e.tipo for e in suoi), ["azionario", "obbligazionario"])
        self.assertEqual({e.emittente for e in S.ETF_DA_PROVARE}, AUTOMATICI)
        for manuale in ("xtrackers", "ubs", "wisdomtree"):
            self.assertNotIn(manuale, S.EMITTENTI)

    def test_isin_validi_e_diversi(self):
        isin = [e.isin for e in S.ETF_DA_PROVARE]
        self.assertEqual(len(isin), 18)
        self.assertEqual(len(set(isin)), 18)
        for etf in S.ETF_DA_PROVARE:
            with self.subTest(isin=etf.isin):
                self.assertTrue(is_valid_isin(etf.isin))
                self.assertTrue(etf.nome.strip())
                self.assertIn(etf.tipo, S.TIPI)

    def test_isin_gia_nel_progetto(self):
        """Nessun ISIN nuovo: ognuno sta nel file del progetto indicato come origine.
        L'inventario del catalogo resta sul PC (.gitignore): nel repository pubblico quegli
        ETF non si ricontrollano qui."""
        dimostrativo = {p["isin"] for p in
                        json.loads(DIMOSTRATIVO.read_text(encoding="utf-8"))["positions"]}
        controllati = 0
        for etf in S.ETF_DA_PROVARE:
            with self.subTest(isin=etf.isin):
                self.assertIn(etf.origine, ORIGINI_AMMESSE)
                # prima il portafoglio dimostrativo (regola della scelta)
                if etf.isin in dimostrativo:
                    self.assertEqual(etf.origine, "tools/portafoglio_dimostrativo.json")
                origine = RADICE / etf.origine
                if not origine.is_file():
                    self.assertEqual(etf.origine, "docs/INVENTARIO_ETF.csv")
                    continue
                self.assertIn(etf.isin, origine.read_text(encoding="utf-8", errors="replace"))
                controllati += 1
        self.assertGreaterEqual(controllati, 10)

    def test_gli_etf_dell_inventario_sono_verificati(self):
        if not INVENTARIO.is_file():
            self.skipTest("docs/INVENTARIO_ETF.csv resta sul PC (.gitignore)")
        with INVENTARIO.open(encoding="utf-8-sig", newline="") as f:
            righe = {r["isin"]: r for r in csv.DictReader(f, delimiter=";")}
        nomi = {c.key: c.display_name for c in PROVIDER_CLASSES}
        for etf in S.ETF_DA_PROVARE:
            if etf.origine != "docs/INVENTARIO_ETF.csv":
                continue
            with self.subTest(isin=etf.isin):
                riga = righe[etf.isin]
                self.assertEqual(riga["emittente"], nomi[etf.emittente])
                self.assertEqual(riga["verifica_esito"], "OK")

    def test_titoli_delle_segnalazioni(self):
        self.assertEqual(S.titolo_segnalazione("jpmorgan"), "Sentinella: J.P. Morgan")
        self.assertEqual(S.titolo_segnalazione("franklin"), "Sentinella: Franklin Templeton")
        self.assertEqual(S.ETICHETTA, "sentinella")

    def test_scelta_degli_emittenti(self):
        self.assertEqual(S.scegli_emittenti(None), list(S.EMITTENTI))
        self.assertEqual(S.scegli_emittenti(""), list(S.EMITTENTI))
        self.assertEqual(S.scegli_emittenti("vanguard, HSBC"), ["hsbc", "vanguard"])
        self.assertEqual(S.scegli_emittenti("J.P. Morgan;franklin templeton"),
                         ["jpmorgan", "franklin"])
        with self.assertRaises(ValueError):
            S.scegli_emittenti("xtrackers")
        self.assertEqual([e.isin for e in S.etf_degli_emittenti(["hsbc"])],
                         ["IE00B4X9L533", "IE00066KZ5B5"])


# ---------------------------------------------------------------------------
# La prova di un ETF con la catena del programma (provider simulati)
# ---------------------------------------------------------------------------

ISIN = "IE00B4L5Y983"
ETF = S.EtfSentinella("ishares", ISIN, "azionario", "ETF di prova", "tools/live_check.py")


def _snapshot(n=4, peso=25.0, stato=FetchStatus.OK, messaggio=None, etf_isin=ISIN):
    return HoldingsSnapshot(
        etf_isin=etf_isin, status=stato, message=messaggio, holdings_date=date.today(),
        holdings=[Holding(etf_isin=ISIN, name=f"Titolo {i}", weight=peso) for i in range(n)])


class _Http:
    def __init__(self):
        self.errori = []


class _Provider:
    key = "ishares"
    solo_import_manuale = False

    def __init__(self, http, *, meta=True, snapshot=None, errore_riconoscimento=None,
                 errore_dati=None, errori_rete_riconoscimento=(), errori_rete_dati=()):
        self.http = http
        self.meta = (ETFMetadata(isin=ISIN, name="ETF di prova",
                                 replication=ReplicationMethod.PHYSICAL) if meta else None)
        self.snapshot = snapshot if snapshot is not None else _snapshot()
        self.errore_riconoscimento = errore_riconoscimento
        self.errore_dati = errore_dati
        self.errori_rete_riconoscimento = list(errori_rete_riconoscimento)
        self.errori_rete_dati = list(errori_rete_dati)
        self.scaricamenti = 0

    def resolve_etf(self, isin, hint=None):
        self.http.errori.extend(self.errori_rete_riconoscimento)
        if self.errore_riconoscimento:
            raise self.errore_riconoscimento
        return self.meta

    def get_holdings(self, meta):
        self.scaricamenti += 1
        self.http.errori.extend(self.errori_rete_dati)
        if self.errore_dati:
            raise self.errore_dati
        return self.snapshot


class TestCatena(unittest.TestCase):
    def _prova(self, **opzioni):
        http = _Http()
        provider = _Provider(http, **opzioni)
        return S.prova_con_la_catena(provider, ETF, http), provider

    def test_etf_che_funziona(self):
        esito, _ = self._prova()
        self.assertTrue(esito["ok"])
        self.assertIsNone(esito["passo"])
        self.assertIsNone(esito["errore"])
        self.assertEqual(esito["posizioni"], 4)
        self.assertEqual(esito["somma_pesi"], 100.0)
        self.assertEqual(esito["data_posizioni"], date.today().isoformat())

    def test_isin_non_riconosciuto(self):
        esito, provider = self._prova(meta=False,
                                      errori_rete_riconoscimento=["sito.example: HTTP 503"])
        self.assertEqual((esito["ok"], esito["passo"]), (False, "riconoscimento"))
        self.assertIn("non riconosce l'ISIN", esito["errore"])
        self.assertIn("HTTP 503", esito["errore"])
        self.assertEqual(provider.scaricamenti, 0)

    def test_errore_nel_riconoscimento(self):
        esito, _ = self._prova(errore_riconoscimento=RuntimeError("catalogo illeggibile"))
        self.assertEqual(esito["passo"], "riconoscimento")
        self.assertIn("catalogo illeggibile", esito["errore"])

    def test_gli_errori_di_rete_di_un_altra_prova_non_entrano(self):
        """Il client HTTP (e il suo registro degli errori) è di tutto il giro: nel messaggio
        di una prova vanno solo gli errori arrivati durante QUELLA prova."""
        http = _Http()
        altro = _Provider(http, meta=False,
                          errori_rete_riconoscimento=["sito-di-un-altro.example: HTTP 404"])
        primo = S.prova_con_la_catena(altro, ETF, http)
        self.assertIn("sito-di-un-altro.example", primo["errore"])
        # stesso client, prova dopo: nessun errore di rete suo
        esito = S.prova_con_la_catena(_Provider(http, meta=False), ETF, http)
        self.assertEqual(esito["passo"], "riconoscimento")
        self.assertIn("non riconosce l'ISIN", esito["errore"])
        self.assertNotIn("sito-di-un-altro.example", esito["errore"])
        self.assertNotIn("Ultimo errore di rete", esito["errore"])
        # e quando la prova si ferma ai dati senza descrizione, non prende l'errore altrui
        senza_nota = _Provider(http, snapshot=_snapshot(stato=FetchStatus.FAILED, n=0,
                                                         messaggio=None))
        esito = S.prova_con_la_catena(senza_nota, ETF, http)
        self.assertNotIn("sito-di-un-altro.example", esito["errore"])
        # i suoi errori invece sì
        suo = _Provider(http, meta=False, errori_rete_riconoscimento=["sito.example: HTTP 503"])
        esito = S.prova_con_la_catena(suo, ETF, http)
        self.assertIn("Ultimo errore di rete: sito.example: HTTP 503", esito["errore"])
        self.assertEqual(len(http.errori), 2)

    def test_un_eccezione_fuori_dalla_catena_e_della_sentinella(self):
        """live_check.check_one raccoglie i guasti dell'emittente; un'eccezione che esce da
        prova_con_la_catena (strumento, controlli) è della sentinella: passo «sentinella»,
        non «riconoscimento»."""
        elenco = [ETF]
        for bersaglio, eccezione in (("_live_check", ImportError("cannot import name 'X'")),
                                     ("controlli_del_programma", TypeError("boom"))):
            with self.subTest(rotto=bersaglio):
                def prova(etf, tentativo):
                    http = _Http()
                    with mock.patch.object(S, bersaglio, side_effect=eccezione):
                        return S.prova_con_la_catena(_Provider(http), etf, http)
                esito = _muto(S.esegui_sentinella, elenco, prova, attesa_minuti=0,
                              dormi=lambda s: None)
                for tentativo in esito["emittenti"][0]["etf"][0]["tentativi"]:
                    self.assertEqual(tentativo["passo"], "sentinella")
                    self.assertTrue(tentativo["errore_della_sentinella"])
                    self.assertIn(type(eccezione).__name__, tentativo["errore"])
                    self.assertIn("non dell'emittente", tentativo["errore"])
                self.assertFalse(esito["affidabile"])          # anche con un solo emittente
                self.assertEqual(len(esito["errori_della_sentinella"]), 2)

    def test_download_fallito(self):
        esito, _ = self._prova(
            snapshot=_snapshot(stato=FetchStatus.FAILED, messaggio="json: HTTP 500", n=0),
            errori_rete_dati=["sito.example: HTTP 500"])
        self.assertEqual(esito["passo"], "download")
        self.assertIn("HTTP 500", esito["errore"])

    def test_lettura_fallita(self):
        # un errore di rete nel riconoscimento non fa diventare «download» un file illeggibile
        esito, _ = self._prova(
            snapshot=_snapshot(stato=FetchStatus.FAILED, messaggio="colonna dei pesi assente",
                               n=0),
            errori_rete_riconoscimento=["sito.example: HTTP 404"])
        self.assertEqual(esito["passo"], "lettura")
        self.assertIn("colonna dei pesi assente", esito["errore"])
        esito, _ = self._prova(errore_dati=ValueError("formato nuovo"))
        self.assertEqual(esito["passo"], "lettura")
        self.assertIn("formato nuovo", esito["errore"])

    def test_nessuna_posizione(self):
        esito, _ = self._prova(snapshot=_snapshot(n=0))
        self.assertEqual(esito["passo"], "lettura")

    def test_controlli(self):
        # somma dei pesi da errore di scala (1% invece di 100%): il controllo di live_check
        esito, _ = self._prova(snapshot=_snapshot(peso=0.25))
        self.assertEqual(esito["passo"], "controlli")
        self.assertIn("Somma dei pesi implausibile", esito["errore"])
        # il file di un altro fondo: il controllo del programma (validate_snapshot)
        esito, _ = self._prova(snapshot=_snapshot(etf_isin="IE00BK5BQT80"))
        self.assertEqual(esito["passo"], "controlli")
        self.assertIn("non corrisponde", esito["errore"])

    def test_client_http_del_programma(self):
        """Lo stesso client del programma (User-Agent, robots.txt, pause), che in più annota
        gli errori di rete; un robots.txt assente (404) non è un errore. Nessuna rete: la
        sessione HTTP è simulata."""
        from app.config import SETTINGS
        from app.networking.http import HttpError

        client = S.client_http()
        self.assertEqual(client.user_agent, SETTINGS.user_agent)
        self.assertTrue(client.rispetta_robots)
        client.retries = 0
        client.limiter.min_interval = 0.0

        class _Risposta:
            def __init__(self, codice):
                self.status_code, self.headers = codice, {}

            def close(self):
                pass

        richieste = []

        def sessione(metodo, indirizzo, **opzioni):
            richieste.append(indirizzo)
            return _Risposta(404 if indirizzo.endswith("/robots.txt") else 503)

        client.session.request = sessione
        try:
            with self.assertRaises(HttpError):
                client.get("https://sentinella-di-prova.example/dati.json")
        finally:
            client.close()
        self.assertEqual(richieste, ["https://sentinella-di-prova.example/robots.txt",
                                     "https://sentinella-di-prova.example/dati.json"])
        self.assertEqual(client.errori, ["sentinella-di-prova.example: HTTP 503"])

    def test_emittente_diventato_solo_manuale(self):
        http = _Http()
        provider = _Provider(http)
        provider.solo_import_manuale = True
        esito = S.prova_con_la_catena(provider, ETF, http)
        self.assertFalse(esito["ok"])
        self.assertIn("solo import manuale", esito["errore"])
        self.assertEqual(provider.scaricamenti, 0)


# ---------------------------------------------------------------------------
# Nuovo tentativo e decisione «guasto»
# ---------------------------------------------------------------------------

def _prova_finta(piano, chiamate):
    """piano: (isin, tentativo) -> (passo, errore); ciò che manca funziona."""
    def prova(etf, tentativo):
        chiamate.append((etf.isin, tentativo))
        passo, errore = piano.get((etf.isin, tentativo), (None, None))
        if passo is None:
            return {"ok": True, "passo": None, "errore": None, "posizioni": 10,
                    "somma_pesi": 100.0, "data_posizioni": "2026-12-11", "secondi": 1.0}
        return {"ok": False, "passo": passo, "errore": errore}
    return prova


class TestNuovoTentativo(unittest.TestCase):
    ELENCO = S.etf_degli_emittenti(["ishares", "hsbc", "vanguard"])
    HSBC_OBB = "IE00066KZ5B5"
    VANGUARD_AZ = "IE00BK5BQT80"

    def _esegui(self, piano, attesa=15):
        chiamate, attese = [], []
        esito = _muto(S.esegui_sentinella, self.ELENCO, _prova_finta(piano, chiamate),
                      attesa_minuti=attesa, dormi=attese.append)
        return esito, chiamate, attese

    def test_guasto_solo_se_fallisce_due_volte(self):
        piano = {(self.HSBC_OBB, 1): ("download", "HTTP 503"),
                 (self.VANGUARD_AZ, 1): ("lettura", "formato nuovo"),
                 (self.VANGUARD_AZ, 2): ("lettura", "formato nuovo")}
        esito, chiamate, attese = self._esegui(piano)
        # una sola attesa, di 15 minuti, e si riprovano solo gli ETF falliti
        self.assertEqual(attese, [15 * 60])
        secondi = [c for c in chiamate if c[1] == 2]
        self.assertEqual(sorted(secondi), sorted([(self.HSBC_OBB, 2), (self.VANGUARD_AZ, 2)]))
        self.assertEqual(len(chiamate), len(self.ELENCO) + 2)
        stati = {e["chiave"]: e for e in esito["emittenti"]}
        self.assertEqual(stati["ishares"]["stato"], "funziona")
        self.assertFalse(stati["ishares"]["riprovato"])
        self.assertEqual(stati["hsbc"]["stato"], "funziona")      # riuscito al nuovo tentativo
        self.assertTrue(stati["hsbc"]["riprovato"])
        self.assertEqual(stati["vanguard"]["stato"], "guasto")
        self.assertEqual(stati["vanguard"]["guasti"], [{
            "isin": self.VANGUARD_AZ, "tipo": "azionario",
            "nome": "Vanguard FTSE All-World UCITS ETF (USD) Accumulating",
            "passo": "lettura", "errore": "formato nuovo"}])
        self.assertEqual(esito["guasti"], ["vanguard"])
        self.assertEqual(esito["funzionanti"], ["ishares", "hsbc"])
        self.assertEqual(esito["attesa_minuti"], 15)
        self.assertEqual((esito["programma"], esito["versione"]), (NOME_PROGRAMMA, APP_VERSION))
        json.dumps(esito)                                         # il rapporto per il flusso

    def test_attesa_zero_per_le_prove(self):
        piano = {(self.HSBC_OBB, 1): ("download", "HTTP 503"),
                 (self.HSBC_OBB, 2): ("download", "HTTP 503")}
        esito, chiamate, attese = self._esegui(piano, attesa=0)
        self.assertEqual(attese, [])
        self.assertIn((self.HSBC_OBB, 2), chiamate)
        self.assertEqual(esito["guasti"], ["hsbc"])

    def test_tutto_funziona_nessun_nuovo_tentativo(self):
        esito, chiamate, attese = self._esegui({})
        self.assertEqual(attese, [])
        self.assertTrue(all(t == 1 for _, t in chiamate))
        self.assertEqual(esito["guasti"], [])

    def test_una_prova_che_solleva_non_ferma_la_corsa(self):
        def prova(etf, tentativo):
            if etf.emittente == "hsbc":
                raise RuntimeError("guasto inatteso")
            return {"ok": True}
        esito = _muto(S.esegui_sentinella, self.ELENCO, prova, attesa_minuti=0,
                      dormi=lambda s: None)
        self.assertEqual(esito["guasti"], ["hsbc"])
        guasto = esito["emittenti"][1]["guasti"][0]
        self.assertIn("guasto inatteso", guasto["errore"])
        # 1.14.0, correzione: un'eccezione è della sentinella, non dell'emittente
        self.assertEqual(guasto["passo"], "sentinella")
        self.assertFalse(esito["affidabile"])
        self.assertEqual([(e["isin"], e["tentativo"]) for e in
                          esito["errori_della_sentinella"]],
                         [("IE00B4X9L533", 1), ("IE00B4X9L533", 2),
                          (self.HSBC_OBB, 1), (self.HSBC_OBB, 2)])
        self.assertEqual({e["emittente"] for e in esito["errori_della_sentinella"]}, {"hsbc"})
        self.assertEqual(S.decidi_segnalazioni(esito, [], CORSA), [])

    def test_ogni_tentativo_dice_se_l_errore_e_della_sentinella(self):
        piano = {(self.HSBC_OBB, 1): ("download", "HTTP 503")}
        esito, _, _ = self._esegui(piano, attesa=0)
        tentativi = [t for e in esito["emittenti"] for v in e["etf"] for t in v["tentativi"]]
        self.assertEqual(len(tentativi), len(self.ELENCO) + 1)
        self.assertTrue(all(t["errore_della_sentinella"] is False for t in tentativi))
        self.assertTrue(esito["affidabile"])
        self.assertEqual(esito["errori_della_sentinella"], [])
        self.assertFalse(esito["tutti_guasti"])


# ---------------------------------------------------------------------------
# Prova non affidabile: nessuna segnalazione, codice di uscita 1
# ---------------------------------------------------------------------------

#: segnalazioni aperte della sentinella: con una prova non affidabile non si toccano
APERTE = [{"number": 3, "title": "Sentinella: HSBC"},
          {"number": 4, "title": "Sentinella: Vanguard"}]


def _senza_rete(etf, tentativo):
    """La macchina di GitHub senza rete: ogni tentativo di ogni emittente fallisce."""
    return {"ok": False, "passo": "riconoscimento",
            "errore": "Il robots.txt di sito.example non è raggiungibile (Errore di rete: "
                      "getaddrinfo failed)"}


class TestProvaNonAffidabile(unittest.TestCase):
    def _esegui(self, chiavi, prova):
        return _muto(S.esegui_sentinella, S.etf_degli_emittenti(chiavi), prova,
                     attesa_minuti=0, dormi=lambda s: None)

    def test_errore_dello_strumento_nessuna_segnalazione(self):
        """Lo strumento rotto (live_check non si carica) farebbe «guasti» tutti e nove gli
        emittenti: nove segnalazioni false. La prova non vale e non tocca nulla."""
        def prova(etf, tentativo):
            http = _Http()
            with mock.patch.object(S, "_live_check",
                                   side_effect=ImportError("cannot import name 'X'")):
                return S.prova_con_la_catena(_Provider(http), etf, http)
        esito = self._esegui(list(S.EMITTENTI), prova)
        self.assertFalse(esito["affidabile"])
        self.assertEqual(len(esito["errori_della_sentinella"]), 36)     # 18 ETF, due volte
        self.assertTrue(esito["tutti_guasti"])
        self.assertEqual(S.decidi_segnalazioni(esito, APERTE, CORSA), [])
        self.assertEqual(S.decidi_segnalazioni(esito, [], CORSA), [])
        testo = S.rapporto_markdown(esito)
        self.assertIn("**Prova non affidabile: nessuna segnalazione aperta, commentata o "
                      "chiusa.** La sentinella stessa ha avuto un errore in 36 tentativi", testo)
        self.assertIn("| iShares | **errore della sentinella** |", testo)
        self.assertNotIn("Le segnalazioni su GitHub le gestisce", testo)
        json.dumps(esito)

    def test_un_solo_errore_dello_strumento_basta(self):
        def prova(etf, tentativo):
            if etf.isin == "IE00B6YX5F63" and tentativo == 1:
                raise KeyError("chiave")
            return _prova_finta({("IE00066KZ5B5", 1): ("download", "HTTP 503"),
                                 ("IE00066KZ5B5", 2): ("download", "HTTP 503")}, [])(
                etf, tentativo)
        esito = self._esegui(list(S.EMITTENTI), prova)
        # SPDR funziona al nuovo tentativo, HSBC è guasto: ma la prova non vale
        self.assertEqual(esito["guasti"], ["hsbc"])
        self.assertFalse(esito["tutti_guasti"])
        self.assertFalse(esito["affidabile"])
        self.assertEqual(esito["errori_della_sentinella"], [
            {"emittente": "spdr", "isin": "IE00B6YX5F63", "tentativo": 1,
             "errore": "Errore inatteso della sentinella, non dell'emittente: KeyError: 'chiave'"}])
        self.assertEqual(S.decidi_segnalazioni(esito, APERTE, CORSA), [])

    def test_tutti_guasti_per_la_rete_della_macchina(self):
        esito = self._esegui(list(S.EMITTENTI), _senza_rete)
        self.assertEqual(esito["guasti"], list(S.EMITTENTI))
        self.assertEqual(esito["errori_della_sentinella"], [])
        self.assertTrue(esito["tutti_guasti"])
        self.assertFalse(esito["affidabile"])
        self.assertEqual(S.decidi_segnalazioni(esito, APERTE, CORSA), [])
        testo = S.rapporto_markdown(esito)
        self.assertIn("**Prova non affidabile: nessuna segnalazione aperta, commentata o "
                      "chiusa.** Tutti gli emittenti provati (9 su 9) risultano guasti insieme: "
                      "quasi sempre è un problema di rete della macchina di GitHub", testo)
        # da tre emittenti in su
        self.assertEqual(S.MINIMO_PER_TUTTI_GUASTI, 3)
        self.assertFalse(self._esegui(["ishares", "hsbc", "invesco"], _senza_rete)["affidabile"])

    def test_pochi_emittenti_tutti_guasti_sono_guasti_veri(self):
        """Con --solo e uno o due emittenti, «tutti guasti» è plausibile: si segnala."""
        for chiavi in (["hsbc"], ["hsbc", "vanguard"]):
            with self.subTest(emittenti=chiavi):
                esito = self._esegui(chiavi, _senza_rete)
                self.assertTrue(esito["affidabile"])
                self.assertFalse(esito["tutti_guasti"])
                azioni = S.decidi_segnalazioni(esito, APERTE, CORSA)
                self.assertEqual([(a["azione"], a["numero"]) for a in azioni],
                                 [("commenta", 3), ("commenta", 4)][:len(chiavi)])
        # basta un emittente che funziona perché la prova valga
        piano = {(etf.isin, t): ("download", "HTTP 503") for etf in S.ETF_DA_PROVARE
                 if etf.emittente != "invesco" for t in (1, 2)}
        esito = self._esegui(list(S.EMITTENTI), _prova_finta(piano, []))
        self.assertTrue(esito["affidabile"])
        self.assertEqual(len(esito["guasti"]), 8)

    def test_riga_di_comando_codice_1_e_rapporti_scritti_lo_stesso(self):
        esito = self._esegui(list(S.EMITTENTI), _senza_rete)
        with tempfile.TemporaryDirectory() as cartella:
            radice = Path(cartella)
            riepilogo = radice / "riepilogo.md"
            riepilogo.write_text("", encoding="utf-8")
            ambiente = {"GITHUB_STEP_SUMMARY": str(riepilogo), "GITHUB_ACTIONS": "true"}
            with mock.patch.dict(os.environ, ambiente), \
                    mock.patch.object(S, "_prova_dal_vero", return_value=esito):
                codice, testo = _uscita(S.main, [
                    "--json", str(radice / "esito.json"), "--md", str(radice / "esito.md")])
            self.assertEqual(codice, 1)
            self.assertIn(
                "::error::Prova non affidabile: errore della sentinella o tutti gli emittenti "
                "guasti (probabile problema di rete della macchina). Nessuna segnalazione "
                "aperta, commentata o chiusa.\n", testo)
            self.assertNotIn("::warning::", testo)          # nessun «guasto» annunciato
            scritto = json.loads((radice / "esito.json").read_text(encoding="utf-8"))
            self.assertFalse(scritto["affidabile"])
            markdown = (radice / "esito.md").read_text(encoding="utf-8")
            self.assertIn("**Prova non affidabile", markdown)
            self.assertEqual(riepilogo.read_text(encoding="utf-8"), markdown + "\n")
        # lanciata a mano: la stessa frase, senza l'annotazione di GitHub
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": "", "GITHUB_ACTIONS": ""}), \
                mock.patch.object(S, "_prova_dal_vero", return_value=esito):
            codice, testo = _uscita(S.main, [])
        self.assertEqual(codice, 1)
        self.assertIn("\n" + S.MESSAGGIO_NON_AFFIDABILE + "\n", testo)
        self.assertNotIn("::error::", testo)
        # e con un errore della sentinella, anche l'elenco degli errori
        rotto = self._esegui(["hsbc"], lambda etf, t: 1 / 0)
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": "", "GITHUB_ACTIONS": "true"}), \
                mock.patch.object(S, "_prova_dal_vero", return_value=rotto):
            codice, testo = _uscita(S.main, ["--solo", "hsbc"])
        self.assertEqual(codice, 1)
        self.assertIn("Errore della sentinella (HSBC IE00B4X9L533, tentativo 1): Errore inatteso "
                      "della sentinella, non dell'emittente: ZeroDivisionError", testo)

    def test_il_sottocomando_non_tocca_le_segnalazioni(self):
        esito = self._esegui(list(S.EMITTENTI), _senza_rete)
        with tempfile.TemporaryDirectory() as cartella:
            radice = Path(cartella)
            (radice / "esito.json").write_text(json.dumps(esito), encoding="utf-8")
            (radice / "aperte.json").write_text(json.dumps(APERTE), encoding="utf-8")
            codice, testo = _uscita(S.main, [
                "segnalazioni", "--esito", str(radice / "esito.json"),
                "--aperte", str(radice / "aperte.json"), "--corsa", CORSA,
                "--cartella", str(radice / "decisioni")])
            self.assertEqual(codice, 0)
            self.assertEqual(json.loads((radice / "decisioni" / "azioni.json").read_text(
                encoding="utf-8")), [])
            self.assertEqual(sorted(p.name for p in (radice / "decisioni").iterdir()),
                             ["azioni.json"])
        self.assertIn("Segnalazioni: " + S.MESSAGGIO_NON_AFFIDABILE, testo)


# ---------------------------------------------------------------------------
# Rapporto senza dati personali
# ---------------------------------------------------------------------------

class TestRapporto(unittest.TestCase):
    def test_rapporto_markdown(self):
        piano = {("IE00066KZ5B5", 1): ("download", "HTTP 503"),
                 ("IE00066KZ5B5", 2): ("download", "HTTP 503 | di nuovo")}
        esito = _muto(S.esegui_sentinella, S.etf_degli_emittenti(["hsbc", "invesco"]),
                      _prova_finta(piano, []), attesa_minuti=15, dormi=lambda s: None)
        testo = S.rapporto_markdown(esito)
        self.assertTrue(testo.startswith("## Sentinella delle fonti automatiche\n"))
        self.assertIn(f"{NOME_PROGRAMMA} {APP_VERSION}", testo)
        self.assertIn("**Emittenti guasti: HSBC** (1 su 2)", testo)
        self.assertIn("dopo 15 minuti", testo)
        for etf in S.etf_degli_emittenti(["hsbc", "invesco"]):
            self.assertIn(etf.isin, testo)
        self.assertIn("HTTP 503 \\| di nuovo", testo)           # la tabella resta una tabella
        tutto_bene = _muto(S.esegui_sentinella, S.etf_degli_emittenti(["invesco"]),
                           _prova_finta({}, []), attesa_minuti=15, dormi=lambda s: None)
        self.assertIn("**Tutti gli emittenti provati funzionano (1 su 1).**",
                      S.rapporto_markdown(tutto_bene))
        self.assertNotIn("non affidabile", S.rapporto_markdown(tutto_bene))

    def test_segnaposto_visibili_nel_riepilogo(self):
        """GitHub prende «<cartella>» e «<nome>» per tag HTML e li toglie: nelle celle
        della tabella diventano entità e si leggono."""
        self.assertEqual(S._cella("File <cartella>\\x.json di <nome> | @utente"),
                         "File &lt;cartella&gt;\\x.json di &lt;nome&gt; \\| @​utente")
        piano = {("IE00066KZ5B5", 1): ("lettura", "File <cartella>\\dati non valido"),
                 ("IE00066KZ5B5", 2): ("lettura", "File <cartella>\\dati non valido")}
        esito = _muto(S.esegui_sentinella, S.etf_degli_emittenti(["hsbc"]),
                      _prova_finta(piano, []), attesa_minuti=0, dormi=lambda s: None)
        testo = S.rapporto_markdown(esito)
        self.assertIn("File &lt;cartella&gt;\\dati non valido", testo)
        self.assertNotIn("<cartella>", testo)

    def test_nessun_dato_personale(self):
        # dati finti composti a pezzi: nel file non c'è nulla che sembri un dato vero
        profilo = "C:" + "\\" + "Users" + "\\" + "persona.di.prova" + "\\AppData\\Local\\x.json"
        unix = "/" + "home" + "/" + "personadiprova" + "/dati/x.json"
        ip = ".".join(["192", "168", "1", "20"])
        posta = "persona.di.prova" + "@" + "dominio-di-prova.it"
        temporanea = os.path.join(tempfile.gettempdir(), "etfpa_sentinella_prova", "dati")
        nomi_del_pc = [n for n in S._nomi_del_pc()]
        errore = " ".join([f"File non leggibile: {profilo}", unix, f"server {ip}", posta,
                           temporanea, *nomi_del_pc, "\nseconda riga"])
        piano = {("IE00B4X9L533", 1): ("lettura", errore),
                 ("IE00B4X9L533", 2): ("lettura", errore)}
        esito = _muto(S.esegui_sentinella, S.etf_degli_emittenti(["hsbc"]),
                      _prova_finta(piano, []), attesa_minuti=0, dormi=lambda s: None)
        pulito = esito["emittenti"][0]["guasti"][0]["errore"]
        self.assertNotIn("\n", pulito)                          # su una riga sola
        self.assertIn("seconda riga", pulito)
        testi = [json.dumps(esito, ensure_ascii=False), S.rapporto_markdown(esito)]
        testi += [a["testo"] for a in S.decidi_segnalazioni(esito, [], CORSA)]
        for testo in testi:
            for dato in ["persona.di.prova", "personadiprova", ip, posta, temporanea,
                         *nomi_del_pc]:
                self.assertNotIn(dato, testo)
            self.assertNotRegex(testo, r"[A-Za-z]:\\\\?Users\\")
        self.assertIn("<cartella>", testi[0])
        self.assertIn("<indirizzo IP>", testi[0])
        self.assertIn("<indirizzo di posta>", testi[0])
        # la cartella temporanea della corsa non compare mai
        S._CARTELLE_DA_NASCONDERE.append(os.path.join("Z:\\", "cartella_della_corsa"))
        try:
            self.assertEqual(S.pulisci_testo("Z:\\cartella_della_corsa\\dati\\db"),
                             "<cartella>\\dati\\db")
        finally:
            S._CARTELLE_DA_NASCONDERE.pop()

    def test_messaggi_corti_e_su_una_riga(self):
        testo = S.pulisci_testo("riga uno\nriga due   " + "x" * 1000)
        self.assertNotIn("\n", testo)
        self.assertLessEqual(len(testo), S.LUNGHEZZA_ERRORE)
        self.assertTrue(testo.startswith("riga uno riga due x"))
        # un nome generico non si sostituisce: «User-Agent» resta com'è
        with mock.patch.object(S, "_nomi_del_pc", return_value=[]):
            self.assertEqual(S.pulisci_testo("User-Agent rifiutato"), "User-Agent rifiutato")


# ---------------------------------------------------------------------------
# Decisione delle segnalazioni
# ---------------------------------------------------------------------------

def _esito(**stati):
    """Esito minimo: emittente -> "guasto" o "funziona" (gli ETF dell'elenco)."""
    emittenti = []
    for chiave, stato in stati.items():
        etf = S.etf_degli_emittenti([chiave])
        voci = []
        for i, e in enumerate(etf):
            ok = not (stato == "guasto" and i == 1)
            tentativo = {"tentativo": 1, "ok": ok, "passo": None if ok else "download",
                         "errore": None if ok else "HTTP 503", "posizioni": 10 if ok else None}
            voci.append({"isin": e.isin, "tipo": e.tipo, "nome": e.nome, "ok": ok,
                         "tentativi": [tentativo] if ok else [tentativo, dict(tentativo,
                                                                             tentativo=2)]})
        emittenti.append({
            "chiave": chiave, "nome": S.EMITTENTI[chiave],
            "titolo": S.titolo_segnalazione(chiave), "stato": stato,
            "riprovato": stato == "guasto", "etf": voci,
            "guasti": [{"isin": v["isin"], "tipo": v["tipo"], "nome": v["nome"],
                        "passo": "download", "errore": "HTTP 503"}
                       for v in voci if not v["ok"]]})
    return {"programma": NOME_PROGRAMMA, "versione": APP_VERSION,
            "inizio": "2026-12-14T05:17:00Z", "fine": "2026-12-14T05:40:00Z",
            "attesa_minuti": 15, "affidabile": True, "errori_della_sentinella": [],
            "tutti_guasti": False, "emittenti": emittenti}


class TestSegnalazioni(unittest.TestCase):
    def test_aprire_commentare_chiudere(self):
        esito = _esito(hsbc="guasto", spdr="guasto", vanguard="funziona", ishares="funziona")
        aperte = [{"number": 9, "title": "Sentinella: HSBC"},
                  {"number": 7, "title": "Sentinella: HSBC"},
                  {"number": 4, "title": "Sentinella: Vanguard"},
                  {"number": 5, "title": "Sentinella: Amundi"},          # non provato oggi
                  {"number": 6, "title": "Un altro problema"}]
        azioni = S.decidi_segnalazioni(esito, aperte, CORSA)
        sintesi = [(a["azione"], a["emittente"], a["numero"], a["motivo"]) for a in azioni]
        self.assertEqual(sintesi, [
            ("commenta", "hsbc", 7, None),            # la più vecchia resta
            ("chiudi", "hsbc", 9, "not planned"),     # la doppia si chiude
            ("apri", "spdr", None, None),
            ("chiudi", "vanguard", 4, "completed"),
        ])
        per = {(a["azione"], a["emittente"]): a for a in azioni}
        apri = per[("apri", "spdr")]
        self.assertEqual(apri["titolo"], "Sentinella: SPDR")
        for pezzo in ("**SPDR** guasto", "IE00B6YX5F63", "obbligazionario", "download",
                      "HTTP 503", CORSA, f"{NOME_PROGRAMMA} {APP_VERSION}", "14/12/2026 05:17",
                      "dopo 15 minuti", "IE00B6YX5C33"):
            self.assertIn(pezzo, apri["testo"])
        commento = per[("commenta", "hsbc")]["testo"]
        self.assertIn("ancora guasto", commento)
        self.assertIn("IE00066KZ5B5", commento)
        self.assertIn(CORSA, commento)
        self.assertIn("#7", per[("chiudi", "hsbc")]["testo"])
        chiusura = per[("chiudi", "vanguard")]["testo"]
        self.assertIn("**Vanguard** di nuovo funzionante", chiusura)
        self.assertIn(CORSA, chiusura)
        self.assertIn("IE00BK5BQT80", chiusura)

    def test_il_falso_allarme_spiegato_in_apertura_e_nei_commenti(self):
        frase = ("Se nel programma, sul tuo PC, lo stesso ETF si aggiorna senza problemi, può "
                 "essere un falso allarme: i siti a volte bloccano i server di GitHub (negli "
                 "Stati Uniti). Dillo all'assistente prima di chiudere la segnalazione a mano.")
        self.assertEqual(S.FRASE_FALSO_ALLARME, frase)
        azioni = S.decidi_segnalazioni(
            _esito(hsbc="guasto", spdr="guasto", vanguard="funziona"),
            [{"number": 7, "title": "Sentinella: HSBC"}, {"number": 8, "title": "Sentinella: HSBC"},
             {"number": 4, "title": "Sentinella: Vanguard"}], CORSA)
        per = {(a["azione"], a["numero"]): a["testo"] for a in azioni}
        self.assertIn(frase, per[("apri", None)])
        self.assertIn(frase, per[("commenta", 7)])
        # non nella chiusura e non nella chiusura della doppia
        self.assertNotIn(frase, per[("chiudi", 4)])
        self.assertNotIn(frase, per[("chiudi", 8)])

    def test_mai_piu_di_una_aperta_per_emittente(self):
        for stato, quante in itertools.product(("guasto", "funziona"), range(4)):
            with self.subTest(stato=stato, aperte=quante):
                aperte = [{"number": 10 + i, "title": "Sentinella: VanEck"}
                          for i in range(quante)]
                azioni = S.decidi_segnalazioni(_esito(vaneck=stato), aperte, CORSA)
                restano = quante + sum(a["azione"] == "apri" for a in azioni) - sum(
                    a["azione"] == "chiudi" for a in azioni)
                self.assertEqual(restano, 1 if stato == "guasto" else 0)
                self.assertLessEqual(sum(a["azione"] == "apri" for a in azioni), 1)
                if quante:
                    self.assertNotIn("apri", [a["azione"] for a in azioni])
                if stato == "guasto" and quante:
                    self.assertEqual([a["numero"] for a in azioni if a["azione"] == "commenta"],
                                     [10])

    def test_nulla_da_fare(self):
        self.assertEqual(S.decidi_segnalazioni(_esito(invesco="funziona"), [], CORSA), [])
        self.assertEqual(S.decidi_segnalazioni({"emittenti": []}, [
            {"number": 1, "title": "Sentinella: Invesco"}], CORSA), [])
        # titolo diverso (anche solo nelle maiuscole) o voce senza numero: non è sua
        self.assertEqual([a["azione"] for a in S.decidi_segnalazioni(
            _esito(invesco="guasto"),
            [{"number": 3, "title": "sentinella: invesco"}, {"title": "Sentinella: Invesco"}],
            CORSA)], ["apri"])

    def test_il_sottocomando_scrive_azioni_e_testi(self):
        with tempfile.TemporaryDirectory() as cartella:
            radice = Path(cartella)
            (radice / "esito.json").write_text(json.dumps(_esito(hsbc="guasto",
                                                                 vanguard="funziona")),
                                               encoding="utf-8")
            (radice / "aperte.json").write_text(
                '[{"number": 4, "title": "Sentinella: Vanguard"}]', encoding="utf-8-sig")
            argomenti = ["segnalazioni", "--esito", str(radice / "esito.json"),
                         "--aperte", str(radice / "aperte.json"), "--corsa", CORSA,
                         "--cartella", str(radice / "decisioni")]
            codice, testo = _uscita(S.main, argomenti)
            self.assertEqual(codice, 0, testo)
            azioni = json.loads((radice / "decisioni" / "azioni.json").read_text(
                encoding="utf-8"))
            self.assertEqual([(a["azione"], a["numero"]) for a in azioni],
                             [("apri", None), ("chiudi", 4)])
            for a in azioni:
                # nomi di file, non percorsi: il flusso li cerca nella sua cartella
                self.assertEqual(a["testo"], Path(a["testo"]).name)
                self.assertIn(CORSA, (radice / "decisioni" / a["testo"]).read_text(
                    encoding="utf-8"))
            # nessuna segnalazione aperta: gh può scrivere un elenco vuoto
            (radice / "aperte.json").write_text("", encoding="utf-8")
            self.assertEqual(_uscita(S.main, argomenti)[0], 0)
            with self.assertRaises(SystemExit) as uscita:
                _uscita(S.main, argomenti[:6] + ["non-un-indirizzo"] + argomenti[7:])
            self.assertEqual(uscita.exception.code, 2)


# ---------------------------------------------------------------------------
# Riga di comando e cartella dati temporanea
# ---------------------------------------------------------------------------

class TestRigaDiComando(unittest.TestCase):
    def test_elenco_senza_rete(self):
        codice, testo = _uscita(S.main, ["--elenco"])
        self.assertEqual(codice, 0)
        self.assertEqual(len(testo.strip().splitlines()), 18)
        self.assertIn("IE00BG47KH54", testo)
        codice, testo = _uscita(S.main, ["--elenco", "--solo", "vaneck"])
        self.assertEqual(len(testo.strip().splitlines()), 2)

    def test_opzioni_sbagliate_errore_dello_strumento(self):
        for argomenti in (["--solo", "xtrackers"], ["--attesa-minuti", "31"],
                          ["--attesa-minuti", "-1"], ["--attesa-minuti", "dieci"],
                          ["--sconosciuta"]):
            with self.subTest(argomenti=argomenti):
                with self.assertRaises(SystemExit) as uscita:
                    _uscita(S.main, argomenti)
                self.assertEqual(uscita.exception.code, 2)
        self.assertEqual(S.parser_prova().parse_args([]).attesa_minuti, 15)
        self.assertEqual(S.parser_prova().parse_args(["--attesa-minuti", "0"]).attesa_minuti, 0)

    def test_emittenti_guasti_codice_zero_e_rapporti(self):
        esito = _esito(hsbc="guasto", vanguard="funziona")
        with tempfile.TemporaryDirectory() as cartella:
            radice = Path(cartella)
            riepilogo = radice / "riepilogo.md"
            riepilogo.write_text("prima\n", encoding="utf-8")
            ambiente = {"GITHUB_STEP_SUMMARY": str(riepilogo), "GITHUB_ACTIONS": "true"}
            with mock.patch.dict(os.environ, ambiente), \
                    mock.patch.object(S, "_prova_dal_vero", return_value=esito) as prova:
                codice, testo = _uscita(S.main, [
                    "--solo", "hsbc,vanguard", "--attesa-minuti", "0",
                    "--json", str(radice / "uscita" / "esito.json"),
                    "--md", str(radice / "uscita" / "esito.md")])
            self.assertEqual(codice, 0)
            elenco, attesa = prova.call_args.args
            self.assertEqual([e.emittente for e in elenco], ["hsbc", "hsbc", "vanguard",
                                                             "vanguard"])
            self.assertEqual(attesa, 0)
            self.assertEqual(json.loads((radice / "uscita" / "esito.json").read_text(
                encoding="utf-8")), esito)
            markdown = (radice / "uscita" / "esito.md").read_text(encoding="utf-8")
            self.assertEqual(riepilogo.read_text(encoding="utf-8"), "prima\n" + markdown + "\n")
            self.assertIn("::warning::Sentinella: HSBC guasto - IE00066KZ5B5", testo)
            self.assertNotIn("## Sentinella delle fonti automatiche", testo)
        # lanciata a mano, senza file né riepilogo: il rapporto sullo schermo, nessun file
        fuori = {"GITHUB_STEP_SUMMARY": "", "GITHUB_ACTIONS": ""}
        with mock.patch.dict(os.environ, fuori), \
                mock.patch.object(S, "_prova_dal_vero", return_value=esito):
            codice, testo = _uscita(S.main, ["--solo", "hsbc"])
        self.assertEqual(codice, 0)
        self.assertIn("## Sentinella delle fonti automatiche", testo)
        self.assertNotIn("::warning::", testo)

    def test_cartella_dati_temporanea_e_poi_cancellata(self):
        """Cartella dati temporanea, cancellata alla fine; per ogni giro (primo tentativo,
        nuovo tentativo) un client HTTP e un archivio nuovi (giro_<n>.sqlite3), chiusi
        quando comincia il giro dopo e alla fine; i robots.txt letti si dimenticano."""
        from app.networking.robots import CACHE as ROBOTS

        visto = {"provati": []}
        client = []
        dati_prima = os.environ.get("ETFPA_DATA_DIR")
        temporanei_prima = tempfile.tempdir

        class _Client:
            def __init__(self):
                self.errori = []
                self.chiuso = False
                client.append(self)

            def close(self):
                self.chiuso = True

        def catena(provider, etf, http):
            visto["provati"].append((etf.isin, provider.http, provider.store))
            visto["robots"] = "https://sentinella-di-prova.example" in ROBOTS._voci
            # la riga che il giro prima ha lasciato nell'archivio non c'è più
            visto.setdefault("indice", []).append(provider.store.provider_index_isins("ishares"))
            provider.store.save_provider_index("ishares", [{"isin": etf.isin,
                                                            "provider_key": "x"}])
            return {"ok": True}

        def finta(elenco, prova, *, attesa_minuti):
            visto["dati"] = Path(os.environ["ETFPA_DATA_DIR"])
            visto["temporanei"] = Path(tempfile.gettempdir())
            ROBOTS.imposta("https://sentinella-di-prova.example", None)
            prova(elenco[0], 1)
            prova(elenco[1], 1)
            visto["esiste"] = visto["dati"].is_dir()      # lo Store del programma l'ha creata
            visto["primo_chiuso_prima_del_secondo_giro"] = client[0].chiuso
            ROBOTS.imposta("https://sentinella-di-prova.example", None)
            prova(elenco[0], 2)
            visto["primo_chiuso_al_secondo_giro"] = client[0].chiuso
            return {"emittenti": []}

        with mock.patch.object(S, "esegui_sentinella", finta), \
                mock.patch.object(S, "client_http", _Client), \
                mock.patch.object(S, "prova_con_la_catena", catena):
            self.assertEqual(S._prova_dal_vero(S.etf_degli_emittenti(["ishares"]), 0),
                             {"emittenti": []})
        cartella = visto["dati"].parent
        self.assertTrue(cartella.name.startswith("etfpa_sentinella_"))
        self.assertTrue(visto["esiste"])
        self.assertEqual(visto["temporanei"].parent, cartella)
        self.assertNotEqual(str(visto["dati"]), dati_prima)
        # due giri: due client e due archivi, ognuno nel suo file
        self.assertEqual(len(client), 2)
        (_, http_1, store_1), (_, http_1b, store_1b), (_, http_2, store_2) = visto["provati"]
        self.assertIs(http_1, client[0])
        self.assertIs(http_1b, http_1)                    # stesso giro, stesso client
        self.assertIs(store_1b, store_1)
        self.assertIs(http_2, client[1])
        self.assertIsNot(store_2, store_1)
        self.assertEqual((store_1.path.name, store_2.path.name),
                         ("giro_1.sqlite3", "giro_2.sqlite3"))
        self.assertEqual({store_1.path.parent, store_2.path.parent}, {cartella})
        self.assertEqual(visto["indice"][0], [])
        self.assertEqual(len(visto["indice"][1]), 1)       # primo giro: la riga di prima
        self.assertEqual(visto["indice"][2], [])           # secondo giro: archivio nuovo
        self.assertFalse(visto["robots"])                  # robots.txt dimenticati a ogni giro
        self.assertFalse(visto["primo_chiuso_prima_del_secondo_giro"])
        self.assertTrue(visto["primo_chiuso_al_secondo_giro"])
        self.assertTrue(all(c.chiuso for c in client))
        self.assertTrue(store_1._chiuso and store_2._chiuso)
        # alla fine non resta nulla, e tutto torna come prima
        self.assertFalse(cartella.exists())
        self.assertEqual(os.environ.get("ETFPA_DATA_DIR"), dati_prima)
        self.assertEqual(tempfile.tempdir, temporanei_prima)

    def test_il_nuovo_tentativo_rilegge_davvero_il_catalogo(self):
        """Vanguard: al primo giro un blocco del catalogo risponde 503 e il catalogo
        parziale resta valido 24 ore nell'archivio. Al nuovo tentativo, con archivio e
        client nuovi, il provider lo rilegge e trova l'ISIN. Nessuna rete: risposte simulate."""
        from app.networking.http import HttpError
        from app.providers.vanguard import PORTID_CHUNK, PORTID_MIN

        port_id = 9679                     # il FTSE All-World (commento in vanguard.py)
        blocco = PORTID_MIN + ((port_id - PORTID_MIN) // PORTID_CHUNK) * PORTID_CHUNK
        client = []

        class _Risposta:
            def __init__(self, dati):
                self.text = json.dumps(dati)
                self.content = self.text.encode()

        class _ClientVanguard:
            def __init__(self):
                self.errori = []
                self.giro = len(client) + 1
                self.blocchi_letti = 0
                self.chiuso = False
                client.append(self)

            def post(self, url, json_body=None, **opzioni):
                variabili = (json_body or {}).get("variables", {})
                ids = variabili.get("portIds")
                if ids and len(ids) > 1:                   # un blocco del catalogo
                    self.blocchi_letti += 1
                    if int(ids[0]) == blocco and self.giro == 1:
                        self.errori.append("www.vanguard.co.uk: HTTP 503")
                        raise HttpError("HTTP 503", status=503)
                    fondi = []
                    if int(ids[0]) == blocco:
                        fondi.append({"portId": str(port_id), "profile": {"identifiers": [
                            {"altId": "ISIN", "altIdValue": "IE00BK5BQT80"}]}})
                    if int(ids[0]) == PORTID_MIN:
                        fondi.append({"portId": "8001", "profile": {"identifiers": [
                            {"altId": "ISIN", "altIdValue": "IE00BG47KH54"}]}})
                    return _Risposta({"data": {"funds": fondi}})
                self.errori.append("www.vanguard.co.uk: HTTP 500")
                raise HttpError("HTTP 500", status=500)

            def get(self, url, **opzioni):
                self.errori.append("www.vanguard.co.uk: HTTP 500")
                raise HttpError("HTTP 500", status=500)

            def close(self):
                self.chiuso = True

        elenco = [e for e in S.ETF_DA_PROVARE if e.isin == "IE00BK5BQT80"]
        with mock.patch.object(S, "client_http", _ClientVanguard):
            esito = _muto(S._prova_dal_vero, elenco, 0)
        tentativi = esito["emittenti"][0]["etf"][0]["tentativi"]
        self.assertEqual(len(client), 2)
        self.assertTrue(all(c.chiuso for c in client))
        self.assertGreater(client[0].blocchi_letti, 1)
        # il secondo giro rilegge tutto il catalogo, invece di fidarsi di quello parziale
        self.assertEqual(client[1].blocchi_letti, client[0].blocchi_letti)
        self.assertEqual(tentativi[0]["passo"], "riconoscimento")
        self.assertIn("HTTP 503", tentativi[0]["errore"])
        # al nuovo tentativo l'ISIN è riconosciuto: si ferma dopo, ai dati
        self.assertNotEqual(tentativi[1]["passo"], "riconoscimento")
        self.assertIn(tentativi[1]["passo"], ("download", "lettura"))
        self.assertNotIn("HTTP 503", tentativi[1]["errore"])

    def test_l_avviso_di_openpyxl_non_sporca_il_registro(self):
        """«Workbook contains no default style»: non è un guasto, si zittisce solo durante
        la prova (e solo quello)."""
        def avvisa(testo):
            warnings.warn_explicit(testo, UserWarning, "stylesheet.py", 237,
                                   module="openpyxl.styles.stylesheet")

        def finta(elenco, prova, *, attesa_minuti):
            avvisa("Workbook contains no default style, apply openpyxl's default")
            avvisa("un altro avviso di openpyxl")
            return {"emittenti": []}

        with warnings.catch_warnings(record=True) as avvisi:
            warnings.simplefilter("always")
            with mock.patch.object(S, "esegui_sentinella", finta):
                S._prova_dal_vero(S.etf_degli_emittenti(["ishares"]), 0)
            self.assertEqual([str(a.message) for a in avvisi], ["un altro avviso di openpyxl"])
            # dopo la prova il filtro non c'è più
            avvisa("Workbook contains no default style, apply openpyxl's default")
            self.assertEqual(len(avvisi), 2)

    def test_emittente_sconosciuto_al_programma(self):
        etf = S.EtfSentinella("inesistente", "IE00B4L5Y983", "azionario", "x", "y")
        with self.assertRaises(S.ErroreStrumento):
            S._prova_dal_vero([etf], 0)
        with mock.patch.object(S, "etf_degli_emittenti", return_value=[etf]):
            codice, _ = _uscita(S.main, ["--attesa-minuti", "0"])
        self.assertEqual(codice, 1)


# ---------------------------------------------------------------------------
# Il flusso di GitHub
# ---------------------------------------------------------------------------

def _testo_flusso() -> str:
    return FLUSSO.read_text(encoding="utf-8")


def _passi(testo: str) -> list[tuple[str, str]]:
    pezzi = re.split(r"(?m)^      - name: ", testo)[1:]
    return [(pezzo.split("\n", 1)[0].strip(), pezzo) for pezzo in pezzi]


def _script(passo: str) -> str:
    corpo = passo.split("        run: |\n", 1)[1]
    righe = []
    for riga in corpo.splitlines():
        if riga.strip() and not riga.startswith("          "):
            break
        righe.append(riga[10:])
    return "\n".join(righe).strip() + "\n"


class TestFlusso(unittest.TestCase):
    def test_file(self):
        grezzo = FLUSSO.read_bytes()
        self.assertFalse(grezzo.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", grezzo)
        self.assertNotIn(b"\t", grezzo)
        testo = grezzo.decode("utf-8")
        self.assertEqual(testo.count("${{"), testo.count("}}"))
        self.assertRegex(testo, r"(?m)^name: Sentinella$")

    def test_quando_parte(self):
        testo = _testo_flusso()
        trigger = re.search(r"(?ms)^on:\n(.*?)^\S", testo).group(1)
        self.assertEqual(re.findall(r"(?m)^  ([a-z_]+):", trigger),
                         ["schedule", "workflow_dispatch"])
        for evento in ("push", "pull_request", "pull_request_target", "workflow_run",
                       "issues", "issue_comment"):
            self.assertNotRegex(trigger, rf"(?m)^  {evento}:")
        orari = re.findall(r"cron: '([^']+)'", trigger)
        self.assertEqual(len(orari), 1)
        minuto, ora, giorno, mese, settimana = orari[0].split()
        self.assertNotIn(minuto, ("0", "00", "30", "*"))           # ora non tonda
        self.assertTrue(0 <= int(minuto) <= 59 and 0 <= int(ora) <= 23)
        self.assertEqual((giorno, mese), ("*", "*"))
        self.assertRegex(settimana, r"^[0-6]$")                  # una volta a settimana

    def test_permessi_minimi(self):
        testo = _testo_flusso()
        blocco = re.search(r"(?m)^permissions:\n((?:  .+\n)+)", testo).group(1)
        self.assertEqual(dict(re.findall(r"(?m)^  ([a-z-]+): ([a-z]+)", blocco)),
                         {"contents": "read", "issues": "write"})
        self.assertEqual(len(re.findall(r"(?m)^\s*permissions:", testo)), 1)
        self.assertNotIn("write-all", testo)
        self.assertNotIn("secrets.", testo)

    def test_lavoro_macchina_e_tempo_massimo(self):
        testo = _testo_flusso()
        self.assertEqual(re.findall(r"(?m)^  ([\w-]+):\n    runs-on:", testo), ["sentinella"])
        self.assertIn("    runs-on: windows-latest\n", testo)         # come rilascio.yml
        minuti = int(re.search(r"(?m)^    timeout-minutes: (\d+)$", testo).group(1))
        prova = dict(_passi(testo))["Prova delle fonti automatiche"]
        passo = int(re.search(r"(?m)^        timeout-minutes: (\d+)$", prova).group(1))
        # repository pubblico, minuti gratuiti: tempo anche per un sito che «si pianta»
        # (1.14.0, correzione: prima 60 e 50 minuti)
        self.assertEqual((minuti, passo), (120, 105))
        self.assertLess(passo, minuti)
        # c'è tempo per due giri e l'attesa massima fra i due
        self.assertGreater(passo, S.ATTESA_MASSIMA)
        self.assertRegex(testo, r"(?m)^concurrency:\n  group: sentinella\n")

    def test_azioni_e_dipendenze_come_il_rilascio(self):
        testo, rilascio = _testo_flusso(), RILASCIO.read_text(encoding="utf-8")
        usate = re.findall(r"(?m)^        uses: (.+)$", testo)
        self.assertEqual([a.split("@")[0] for a in usate], ["actions/checkout", "actions/setup-python"])
        for azione in usate:
            self.assertRegex(azione, r"@[0-9a-f]{40}  # v7\.[\d.]+$")
            self.assertIn(f"uses: {azione}\n", rilascio)
        self.assertIn("python-version: '3.12'", testo)
        pip = ("python -m pip install --disable-pip-version-check -r requirements.txt "
               "-c requirements-versioni.txt")
        self.assertIn(pip, testo)
        self.assertIn(pip, rilascio)

    def test_passi(self):
        testo = _testo_flusso()
        self.assertEqual([n for n, _ in _passi(testo)],
                         ["Codice", "Python 3.12", "Dipendenze (versioni collaudate)",
                          "Prova delle fonti automatiche", "Segnalazioni su GitHub"])
        for nome, passo in _passi(testo):
            with self.subTest(passo=nome):
                chiavi = re.findall(r"(?m)^        ([a-z-]+):", passo)
                self.assertEqual(len(chiavi), len(set(chiavi)))
                self.assertLessEqual(set(chiavi), {"if", "id", "uses", "with", "run", "shell",
                                                   "env", "timeout-minutes"})
                self.assertEqual(("run" in chiavi) + ("uses" in chiavi), 1)
                if "run" in chiavi:
                    self.assertRegex(passo, r"(?m)^        shell: pwsh$")
                    script = _script(passo)
                    # le scelte della corsa a mano non entrano mai nel comando
                    self.assertNotIn("${{", script)
                    # ogni programma esterno è seguito dal controllo del suo esito
                    righe = [r.strip() for r in script.splitlines() if r.strip()]
                    for i, comando in enumerate(righe):
                        if re.match(r"^(\$\w+ = )?(@\()?(python|gh) ", comando):
                            self.assertLess(i + 1, len(righe), comando)
                            self.assertTrue(
                                righe[i + 1].startswith("if ($LASTEXITCODE -ne 0) { throw "),
                                comando)

    def test_la_prova_e_le_segnalazioni(self):
        passi = dict(_passi(_testo_flusso()))
        prova = passi["Prova delle fonti automatiche"]
        self.assertIn("EMITTENTI: ${{ inputs.emittenti }}", prova)
        self.assertIn("ATTESA_MINUTI: ${{ inputs.attesa_minuti }}", prova)
        self.assertIn("'tools/sentinella.py'", prova)
        segnalazioni = passi["Segnalazioni su GitHub"]
        for pezzo in ("GH_TOKEN: ${{ github.token }}",
                      "CORSA: ${{ github.server_url }}/${{ github.repository }}/actions/runs/"
                      "${{ github.run_id }}",
                      "gh label list", "gh label create sentinella",
                      "gh issue list --label sentinella --state open",
                      # tra virgolette: per PowerShell la virgola separa gli elementi di un elenco
                      "--json 'number,title'",
                      "python tools/sentinella.py segnalazioni",
                      "gh issue create --title $a.titolo --body-file $testo --label sentinella",
                      "gh issue comment $a.numero --body-file $testo",
                      "gh issue close $a.numero --reason $a.motivo",
                      "'apri'", "'commenta'", "'chiudi'"):
            self.assertIn(pezzo, segnalazioni)
        # la prova scrive l'esito dove il passo delle segnalazioni lo cerca
        self.assertIn("(Join-Path $cartella 'esito.json')", prova)
        self.assertIn("(Join-Path $cartella 'esito.json')", segnalazioni)

    def test_le_opzioni_usate_esistono(self):
        passi = dict(_passi(_testo_flusso()))
        prova = set(re.findall(r"'(--[a-z-]+)'", passi["Prova delle fonti automatiche"]))
        self.assertEqual(prova, {"--json", "--md", "--attesa-minuti", "--solo"})
        self.assertLessEqual(prova, set(S.parser_prova()._option_string_actions))
        riga = next(r for r in passi["Segnalazioni su GitHub"].splitlines()
                    if "tools/sentinella.py segnalazioni" in r)
        usate = set(re.findall(r"(--[a-z-]+)", riga))
        self.assertEqual(usate, {"--esito", "--aperte", "--corsa", "--cartella"})
        self.assertLessEqual(usate, set(S.parser_segnalazioni()._option_string_actions))
        # gli input della corsa a mano
        testo = _testo_flusso()
        self.assertRegex(testo, r"(?m)^      emittenti:\n")
        self.assertRegex(testo, r"(?m)^      attesa_minuti:\n(?:.*\n)*?        default: '15'$")

    def test_yaml_valido(self):
        try:
            import yaml         # non è fra le dipendenze: se c'è, si controlla anche con lui
        except ImportError:
            self.skipTest("PyYAML non installato")
        dati = yaml.safe_load(_testo_flusso())
        self.assertEqual(dati["name"], "Sentinella")
        eventi = dati.get("on", dati.get(True))        # YAML 1.1 legge «on» come vero
        self.assertEqual(set(eventi), {"schedule", "workflow_dispatch"})
        self.assertEqual(eventi["schedule"], [{"cron": "17 5 * * 1"}])
        self.assertEqual(dati["permissions"], {"contents": "read", "issues": "write"})
        self.assertEqual(list(dati["jobs"]), ["sentinella"])
        lavoro = dati["jobs"]["sentinella"]
        self.assertEqual(lavoro["runs-on"], "windows-latest")
        self.assertEqual(lavoro["timeout-minutes"], 120)
        self.assertNotIn("permissions", lavoro)
        passi = dict(_passi(_testo_flusso()))
        self.assertEqual([p["name"] for p in lavoro["steps"]], list(passi))
        for passo in lavoro["steps"]:
            if "run" in passo:
                self.assertEqual(passo["shell"], "pwsh")
                # lo script che GitHub esegue è quello che i test leggono qui sopra
                self.assertEqual(passo["run"], _script(passi[passo["name"]]))
        per_nome = {p["name"]: p for p in lavoro["steps"]}
        self.assertEqual(per_nome["Prova delle fonti automatiche"]["timeout-minutes"], 105)
        self.assertEqual(per_nome["Codice"]["with"], {"persist-credentials": False})
        # gli input della corsa a mano: «segnalazioni» è un vero sì/no, acceso
        self.assertEqual(eventi["workflow_dispatch"]["inputs"]["segnalazioni"], {
            "description": "Aprire, commentare e chiudere le segnalazioni su GitHub (togli la "
                           "spunta per una prova veloce)",
            "type": "boolean", "default": True})
        self.assertEqual(list(eventi["workflow_dispatch"]["inputs"]),
                         ["emittenti", "attesa_minuti", "segnalazioni"])
        self.assertEqual(per_nome["Segnalazioni su GitHub"]["if"],
                         "success() && (github.event_name == 'schedule' || inputs.segnalazioni)")
        self.assertEqual([n for n, p in per_nome.items() if "if" in p],
                         ["Segnalazioni su GitHub"])

    def test_segnalazioni_solo_dopo_una_prova_riuscita(self):
        """Il passo delle segnalazioni parte solo se la prova è finita con il codice 0
        (success(): mai dopo una prova non affidabile, che esce con 1), il lunedì sempre,
        a mano solo con la spunta su «segnalazioni»."""
        passi = dict(_passi(_testo_flusso()))
        segnalazioni = passi["Segnalazioni su GitHub"]
        condizione = re.search(r"(?m)^        if: (.+)$", segnalazioni).group(1)
        self.assertTrue(condizione.startswith("success() && "), condizione)
        self.assertIn("github.event_name == 'schedule'", condizione)
        # per workflow_dispatch gli input booleani sono veri booleani in «inputs.*»
        # (in github.event.inputs sarebbero testi, e «'false'» varrebbe vero)
        self.assertIn("inputs.segnalazioni", condizione)
        self.assertNotIn("github.event.inputs", condizione)
        self.assertNotIn("always()", condizione)
        self.assertNotIn("failure()", condizione)
        prova = passi["Prova delle fonti automatiche"]
        self.assertNotRegex(prova, r"(?m)^        (if|continue-on-error):")
        self.assertIn("if ($LASTEXITCODE -ne 0) { throw ", prova)

    def test_il_token_non_resta_nel_repository_scaricato(self):
        codice = dict(_passi(_testo_flusso()))["Codice"]
        self.assertRegex(codice, r"        uses: actions/checkout@[0-9a-f]{40}  # v7\S+\n        with:\n")
        self.assertRegex(codice, r"(?m)^          persist-credentials: false$")

    def test_commento_in_testa(self):
        testo = _testo_flusso()
        testa = testo.split("\nname: Sentinella\n", 1)[0]
        piano = " ".join(r.lstrip("# ").strip() for r in testa.splitlines())
        # GitHub può partire tardi di ore, non di minuti
        self.assertIn("GitHub può partire in ritardo, anche di qualche ora quando le sue "
                      "macchine sono molto occupate.", piano)
        self.assertNotIn("qualche minuto", piano)
        # la prova veloce: attesa 0 e senza segnalazioni
        self.assertIn("attesa 0 e senza la spunta su «segnalazioni»", piano)
        self.assertNotIn("per esempio 0 per una prova veloce", piano)
        self.assertIn("Prova non affidabile", piano)

    def test_script_powershell_senza_errori_di_sintassi(self):
        """Gli script dei passi, letti dal parser di PowerShell (come per rilascio.yml)."""
        powershell = shutil.which("powershell") or shutil.which("pwsh")
        if not powershell:
            self.skipTest("PowerShell non disponibile")
        with tempfile.TemporaryDirectory() as cartella:
            radice = Path(cartella)
            controllo = radice / "controllo.ps1"
            controllo.write_text(
                "param([string] $Percorso)\n"
                "$errori = $null\n"
                "[void][System.Management.Automation.Language.Parser]::ParseFile("
                "$Percorso, [ref]$null, [ref]$errori)\n"
                "if ($errori) { $errori | ForEach-Object { $_.Message }; exit 1 }\n"
                "exit 0\n", encoding="utf-8-sig")
            for nome, passo in _passi(_testo_flusso()):
                if "        run: |\n" not in passo:
                    continue
                with self.subTest(passo=nome):
                    script = radice / "passo.ps1"
                    script.write_text(_script(passo), encoding="utf-8-sig")
                    esito = subprocess.run(
                        [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                         "Bypass", "-File", str(controllo), str(script)],
                        capture_output=True, timeout=120)
                    uscita = (esito.stdout + esito.stderr).decode("utf-8", "replace")
                    if esito.returncode and "PSSecurityException" in uscita:
                        self.skipTest("su questo PC l'esecuzione degli script PowerShell è "
                                      "bloccata")
                    self.assertEqual(esito.returncode, 0, uscita)

    def test_istruzioni_nel_flusso(self):
        testo = _testo_flusso()
        # in un repository pubblico GitHub spegne i flussi programmati dopo 60 giorni
        self.assertIn("60 giorni", testo)
        self.assertIn("«Enable workflow»", testo)
        for rimando in ("FIRMA_E_STORE", "distribuzione/guida", "docs/CONSEGNA"):
            self.assertNotIn(rimando, testo)


class TestInstallatore(unittest.TestCase):
    def test_versione_predefinita_dell_installatore(self):
        iss = (RADICE / "installer" / "ImieiETF.iss").read_bytes()
        self.assertTrue(iss.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(iss.count(b"\r\n"), iss.count(b"\n"))
        testo = iss.decode("utf-8-sig")
        predefinita = re.search(r'(?m)^  #define AppVer "(\d+)\.(\d+)\.(\d+)"\r?$', testo)
        self.assertIsNotNone(predefinita)
        self.assertGreaterEqual(tuple(int(n) for n in predefinita.groups()), (1, 14, 0))
        esempio = re.search(r"/DAppVer=(\d+\.\d+\.\d+) ", testo).group(1)
        self.assertEqual(esempio, ".".join(predefinita.groups()))


if __name__ == "__main__":
    unittest.main()
