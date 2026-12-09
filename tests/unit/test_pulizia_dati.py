"""Versione 1.3.2: niente dati superati, doppioni o dati dell'utente superflui.

Richiesta: "I report non piu' aggiornati, quando sostituiti da report aggiornati
per lo stesso ISIN, devono essere eliminati in automatico" e "il sistema non
deve salvare inutilmente dati dell'utente".
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import json
import logging
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from app.models.core import (
    AssetType, ETFMetadata, FetchStatus, Holding, HoldingsSnapshot, SourceType,
)

ISIN_A = "IE00B4WXJJ64"       # nel portafoglio
ISIN_B = "LU0274208692"       # tolto da 40 giorni
ISIN_C = "IE00BKM4GZ66"       # tolto da 10 giorni
RIF = "IE00B4L5Y983"          # ETF di riferimento del programma


def _dati_temporanei() -> Path:
    d = Path(tempfile.mkdtemp())
    os.environ["ETFPA_DATA_DIR"] = str(d)
    return d


def H(nome, peso, isin=None):
    return Holding(etf_isin="X", name=nome, weight=peso, security_isin=isin,
                   asset_type=AssetType.EQUITY, country_normalized="US",
                   sector_normalized="Information Technology")


def snap(isin, giorno, righe=2, h="h", status=FetchStatus.OK, raw_path=None):
    return HoldingsSnapshot(
        etf_isin=isin, holdings=[H(f"T{i}", 100.0 / righe, f"US{i:010d}") for i in range(righe)],
        holdings_date=giorno, download_timestamp=datetime.now(), file_hash=f"{h}{giorno}",
        provider="iShares / BlackRock", source_type=SourceType.OFFICIAL_JSON,
        status=status, raw_path=raw_path)


class TestUltimaVersione(unittest.TestCase):
    def setUp(self):
        self.dir = _dati_temporanei()
        from app.database.store import Store
        self.store = Store()

    def tearDown(self):
        self.store.close()

    def _conta(self, isin):
        return self.store.conn.execute(
            "SELECT COUNT(*) FROM holdings_snapshot WHERE etf_isin=?", (isin,)).fetchone()[0]

    def test_nuovo_report_sostituisce_il_vecchio(self):
        self.store.save_snapshot(snap(ISIN_A, date(2026, 10, 20), righe=3))
        self.store.save_snapshot(snap(ISIN_A, date(2026, 10, 23), righe=5))
        self.assertEqual(self._conta(ISIN_A), 1)
        got = self.store.latest_snapshot(ISIN_A)
        self.assertEqual(got.holdings_date, date(2026, 10, 23))
        self.assertEqual(got.n_holdings, 5)
        orfane = self.store.conn.execute(
            "SELECT COUNT(*) FROM holding WHERE snapshot_id NOT IN "
            "(SELECT id FROM holdings_snapshot)").fetchone()[0]
        self.assertEqual(orfane, 0)

    def test_un_dato_piu_vecchio_non_sostituisce_il_piu_recente(self):
        self.store.save_snapshot(snap(ISIN_A, date(2026, 10, 23), righe=5))
        self.store.save_snapshot(snap(ISIN_A, date(2026, 10, 20), righe=3))   # "Forza download"
        self.assertEqual(self._conta(ISIN_A), 1)
        self.assertEqual(self.store.latest_snapshot(ISIN_A).holdings_date, date(2026, 10, 23))

    def test_un_dataset_non_valido_non_cancella_quello_buono(self):
        self.store.save_snapshot(snap(ISIN_A, date(2026, 10, 20)))
        # riga non valida con data piu' recente, scritta direttamente
        self.store.conn.execute(
            "INSERT INTO holdings_snapshot(etf_isin,holdings_date,download_timestamp,status,"
            "file_hash) VALUES(?,?,?,?,?)", (ISIN_A, "2026-10-24", "2026-10-24T10:00:00",
                                              "suspect", "zzz"))
        self.store.conn.commit()
        self.store._prune(ISIN_A)
        self.assertEqual(self._conta(ISIN_A), 1)
        self.assertEqual(self.store.latest_snapshot(ISIN_A).holdings_date, date(2026, 10, 20))

    def test_altri_etf_non_toccati(self):
        self.store.save_snapshot(snap(ISIN_A, date(2026, 10, 20)))
        self.store.save_snapshot(snap(ISIN_C, date(2026, 10, 21)))
        self.store.save_snapshot(snap(ISIN_A, date(2026, 10, 23)))
        self.assertEqual(self._conta(ISIN_C), 1)


class TestFileOriginali(unittest.TestCase):
    def setUp(self):
        self.dir = _dati_temporanei()
        from app.database.store import Store
        self.store = Store()
        self.raw = self.dir / "cache" / "raw"

    def tearDown(self):
        self.store.close()

    def test_la_copia_provvisoria_identica_sparisce(self):
        p1 = self.store.save_raw(ISIN_A, "ishares", None, b"contenuto", "json")
        p2 = self.store.save_raw(ISIN_A, "ishares", date(2026, 10, 23), b"contenuto", "json")
        self.assertFalse(Path(p1).exists())
        self.assertTrue(Path(p2).exists())
        self.assertEqual(Path(p2).name, "2026-10-23.json")

    def test_copia_provvisoria_diversa_resta_fino_alla_pulizia(self):
        p1 = self.store.save_raw(ISIN_A, "ishares", None, b"altro", "json")
        p2 = self.store.save_raw(ISIN_A, "ishares", date(2026, 10, 23), b"contenuto", "json")
        self.assertTrue(Path(p1).exists())
        self.store.save_snapshot(snap(ISIN_A, date(2026, 10, 23), raw_path=p2))
        self.assertFalse(Path(p1).exists())
        self.assertTrue(Path(p2).exists())

    def test_resta_solo_il_file_dello_snapshot_in_uso(self):
        d = self.raw / "ishares" / ISIN_A
        d.mkdir(parents=True)
        for nome in ("2026-10-20.json", "2026-10-21.json", "20261021T101010.json",
                     "20261022T101010.json"):
            (d / nome).write_bytes(nome.encode())
        attuale = self.store.save_raw(ISIN_A, "ishares", date(2026, 10, 23), b"nuovo", "json")
        self.store.save_snapshot(snap(ISIN_A, date(2026, 10, 23), raw_path=attuale))
        self.assertEqual(sorted(f.name for f in d.iterdir()), ["2026-10-23.json"])

    def test_documenti_accessori_tiene_il_piu_recente_per_tipo(self):
        msci = self.raw / "msci" / ISIN_A
        msci.mkdir(parents=True)
        for nome in ("2026-08-31.pdf", "2026-09-30.pdf", "2026-10-31.pdf"):
            (msci / nome).write_bytes(nome.encode())
        x = self.raw / "xtrackers" / ISIN_C
        x.mkdir(parents=True)
        (x / "20261020T101010.json").write_bytes(b"1")
        (x / "20261025T101010.json").write_bytes(b"2")
        (x / "2026-10-20.xlsx").write_bytes(b"vecchio")
        xlsx = x / "2026-10-24.xlsx"
        xlsx.write_bytes(b"in uso")
        self.store.save_snapshot(snap(ISIN_C, date(2026, 10, 24), raw_path=str(xlsx)))
        self.store.pulisci_file_originali()
        self.assertEqual([f.name for f in msci.iterdir()], ["2026-10-31.pdf"])
        self.assertEqual(sorted(f.name for f in x.iterdir()),
                         ["2026-10-24.xlsx", "20261025T101010.json"])

    def test_percorso_con_barre_di_windows(self):
        d = self.raw / "spdr" / ISIN_A
        d.mkdir(parents=True)
        (d / "2026-10-22.xlsx").write_bytes(b"a")
        (d / "2026-10-23.xlsx").write_bytes(b"b")
        win = "C:\\Users\\x\\AppData\\Local\\ETFPortfolioAnalyzer\\cache\\raw\\spdr\\" \
              f"{ISIN_A}\\2026-10-22.xlsx"
        self.store.save_snapshot(snap(ISIN_A, date(2026, 10, 22), raw_path=win))
        self.assertEqual([f.name for f in d.iterdir()], ["2026-10-22.xlsx"])


class TestEtfNonPiuUsati(unittest.TestCase):
    def setUp(self):
        self.dir = _dati_temporanei()
        from app.database.store import Store
        self.store = Store()
        self.oggi = datetime(2026, 10, 25, 12, 0)
        c = self.store.conn
        for isin, giorni in ((ISIN_A, 1), (ISIN_B, 40), (ISIN_C, 10), (RIF, 100)):
            quando = self.oggi - timedelta(days=giorni)
            raw = self.dir / "cache" / "raw" / "ishares" / isin
            raw.mkdir(parents=True)
            (raw / "2026-09-01.json").write_bytes(b"x" * 1000)
            self.store.save_metadata(ETFMetadata(isin=isin, name=f"ETF {isin}",
                                                 provider="iShares / BlackRock"))
            self.store.save_snapshot(snap(isin, quando.date(),
                                          raw_path=str(raw / "2026-09-01.json")))
            self.store.record_check(isin, ok=True, status="ok", when=quando)
            c.execute("UPDATE etf_metadata SET updated_at=? WHERE isin=?",
                      (quando.isoformat(), isin))
            c.execute("UPDATE holdings_snapshot SET download_timestamp=? WHERE etf_isin=?",
                      (quando.isoformat(), isin))
            c.execute("INSERT INTO published_report(isin,payload,next_check) VALUES(?,?,?)",
                      (isin, "{}", quando.isoformat()))
            self.store.registra_anagrafica(snap(isin, quando.date()))
        c.commit()
        self.store.save_provider_index("ishares", [{"isin": ISIN_B, "provider_key": "1"}])

    def tearDown(self):
        self.store.close()

    def test_cancella_solo_gli_etf_abbandonati_da_oltre_30_giorni(self):
        esito = self.store.manutenzione({ISIN_A}, oggi=self.oggi)
        self.assertEqual(esito["etf_eliminati"], [ISIN_B])
        c = self.store.conn
        for tabella, col in (("holdings_snapshot", "etf_isin"), ("etf_metadata", "isin"),
                             ("etf_check", "isin"), ("published_report", "isin"),
                             ("etf_uso", "isin")):
            n = c.execute(f"SELECT COUNT(*) FROM {tabella} WHERE {col}=?", (ISIN_B,)).fetchone()[0]
            self.assertEqual(n, 0, tabella)
        self.assertFalse((self.dir / "cache" / "raw" / "ishares" / ISIN_B).exists())
        for isin in (ISIN_A, ISIN_C, RIF):
            self.assertIsNotNone(self.store.latest_snapshot(isin), isin)
            self.assertTrue((self.dir / "cache" / "raw" / "ishares" / isin).exists(), isin)

    def test_restano_i_dati_che_servono_ad_altri_etf(self):
        self.store.manutenzione({ISIN_A}, oggi=self.oggi)
        # anagrafica dei titoli (completa paese/settore degli altri ETF) e
        # catalogo dell'emittente (riconosce gli ISIN): non sono dati del portafoglio
        n = self.store.conn.execute("SELECT COUNT(*) FROM anagrafica_titolo WHERE etf_isin=?",
                                    (ISIN_B,)).fetchone()[0]
        self.assertGreater(n, 0)
        self.assertIsNotNone(self.store.lookup_provider_index(ISIN_B, "ishares"))

    def test_l_uso_registrato_rimanda_la_cancellazione(self):
        self.store.segna_in_uso([ISIN_B], self.oggi - timedelta(days=5))
        esito = self.store.manutenzione({ISIN_A}, oggi=self.oggi)
        self.assertEqual(esito["etf_eliminati"], [])

    def test_trenta_giorni_dopo_si_cancella(self):
        self.store.manutenzione({ISIN_A, ISIN_C}, oggi=self.oggi)
        esito = self.store.manutenzione({ISIN_A}, oggi=self.oggi + timedelta(days=31))
        self.assertIn(ISIN_C, esito["etf_eliminati"])
        self.assertNotIn(ISIN_A, esito["etf_eliminati"])
        self.assertNotIn(RIF, esito["etf_eliminati"])

    def test_senza_date_non_si_cancella_subito(self):
        self.store.conn.execute("INSERT INTO etf_metadata(isin,name) VALUES('LU0000000000','x')")
        self.store.conn.commit()
        esito = self.store.manutenzione({ISIN_A}, oggi=self.oggi)
        self.assertNotIn("LU0000000000", esito["etf_eliminati"])

    def test_l_analisi_degli_etf_in_uso_non_cambia(self):
        prima = self.store.latest_snapshot(ISIN_A)
        self.store.manutenzione({ISIN_A}, oggi=self.oggi)
        dopo = self.store.latest_snapshot(ISIN_A)
        self.assertEqual([(h.name, h.weight, h.security_isin) for h in prima.holdings],
                         [(h.name, h.weight, h.security_isin) for h in dopo.holdings])
        self.assertEqual(prima.holdings_date, dopo.holdings_date)

    def test_riferimenti_coincidono_con_il_servizio(self):
        from app.database.store import ETF_DI_RIFERIMENTO
        from app.service import AppService
        self.assertEqual(ETF_DI_RIFERIMENTO,
                         {i for i, _ in AppService.UNIVERSI_RIFERIMENTO}
                         | {i for i, _ in AppService.UNIVERSI_RIFERIMENTO_OBBLIGAZIONARI})


class TestDatabaseEsistente(unittest.TestCase):
    """Un database delle versioni precedenti (fino a 8 copie per ETF) si ripulisce."""

    def test_versioni_superate_cancellate_e_file_compattato(self):
        d = _dati_temporanei()
        from app.database.store import Store
        st = Store()
        st.save_snapshot(snap(ISIN_A, date(2026, 10, 1), righe=1))
        # simula le 8 versioni della 1.3.1: righe inserite senza potatura
        sid = st.conn.execute("SELECT id FROM holdings_snapshot").fetchone()[0]
        for k in range(1, 8):
            cur = st.conn.execute(
                "INSERT INTO holdings_snapshot(etf_isin,holdings_date,download_timestamp,status,"
                "file_hash) VALUES(?,?,?,?,?)", (ISIN_A, f"2026-09-{k:02d}",
                                                  "2026-09-01T00:00:00", "ok", f"v{k}"))
            st.conn.executemany(
                "INSERT INTO holding(snapshot_id,row_index,name,weight) VALUES(?,?,?,?)",
                [(cur.lastrowid, i, "x" * 200, 0.01) for i in range(3000)])
        st.conn.commit()
        st.close()
        st = Store()
        prima = st.path.stat().st_size
        esito = st.manutenzione({ISIN_A})
        self.assertEqual(esito["snapshot_eliminati"], 7)
        self.assertTrue(esito["compattato"])
        self.assertLess(st.path.stat().st_size, prima / 3)
        self.assertEqual(st.latest_snapshot(ISIN_A).holdings_date, date(2026, 10, 1))
        self.assertEqual(st.conn.execute("SELECT COUNT(*) FROM holding").fetchone()[0], 1)
        self.assertEqual(sid, st.conn.execute("SELECT id FROM holdings_snapshot").fetchone()[0])
        st.close()


class TestServizio(unittest.TestCase):
    def setUp(self):
        self.dir = _dati_temporanei()
        from app.service import AppService
        self.svc = AppService()

    def tearDown(self):
        self.svc.store.close()

    def test_il_salvataggio_automatico_registra_gli_etf_in_uso(self):
        self.svc.add_position(ISIN_A, 1000)
        self.svc.autosave()
        r = self.svc.store.conn.execute("SELECT ultimo_uso FROM etf_uso WHERE isin=?",
                                        (ISIN_A,)).fetchone()
        self.assertIsNotNone(r)
        # nel registro solo ISIN e data: nessun importo
        self.assertEqual(
            [c[1] for c in self.svc.store.conn.execute("PRAGMA table_info(etf_uso)")],
            ["isin", "ultimo_uso"])

    def test_isin_in_uso_dal_portafoglio_salvato(self):
        self.svc.add_position(ISIN_A, 1000)
        self.svc.autosave()
        from app.service import AppService
        altro = AppService()
        self.assertEqual(altro.isin_in_uso(), {ISIN_A})
        altro.store.close()

    def test_al_massimo_tre_copie_di_rimuovi_tutti(self):
        cartella = self.dir / "portfolios"
        for k in range(5):
            (cartella / f"portafoglio prima della rimozione 2026-10-2{k} 10.00.00.json"
             ).write_text("{}")
        self.assertEqual(self.svc.pulisci_copie_rimozione(), 2)
        rimaste = sorted(f.name[-24:-14] for f in cartella.glob("portafoglio prima*"))
        self.assertEqual(rimaste, ["2026-10-22", "2026-10-23", "2026-10-24"])

    def test_copie_piu_vecchie_di_30_giorni_cancellate(self):
        f = self.dir / "portfolios" / "portafoglio prima della rimozione 2026-09-01 10.00.00.json"
        f.write_text("{}")
        vecchio = time.time() - 40 * 86400
        os.utime(f, (vecchio, vecchio))
        self.assertEqual(self.svc.pulisci_copie_rimozione(), 1)
        self.assertFalse(f.exists())

    def test_rimuovi_tutti_applica_il_limite(self):
        cartella = self.dir / "portfolios"
        for k in range(3):
            (cartella / f"portafoglio prima della rimozione 2026-01-0{k + 1} 10.00.00.json"
             ).write_text("{}")
        self.svc.add_position(ISIN_A, 1000)
        copia = self.svc.remove_all()
        copie = list(cartella.glob("portafoglio prima*"))
        self.assertEqual(len(copie), 3)
        self.assertIn(copia, copie)

    def test_la_pulizia_non_blocca_mai_l_avvio(self):
        with mock.patch.object(self.svc.store, "manutenzione", side_effect=RuntimeError("x")):
            esito = self.svc.manutenzione_dati()
        self.assertIn("errore", esito)

    def test_registro_a_dimensione_limitata(self):
        from app.service import setup_logging
        import logging.handlers
        setup_logging()
        fh = [h for h in logging.getLogger().handlers
              if isinstance(h, logging.handlers.RotatingFileHandler)]
        self.assertEqual(len(fh), 1)
        self.assertEqual(fh[0].maxBytes, 1_000_000)
        self.assertEqual(fh[0].backupCount, 1)
        for h in list(logging.getLogger().handlers):
            h.close()
            logging.getLogger().removeHandler(h)


_TIENI_BLOCCATO = textwrap.dedent("""
    import sys, time
    sys.path.insert(0, sys.argv[2])
    from app.utils import istanza
    assert istanza.segna_cartella(sys.argv[1])
    print("ok", flush=True)
    time.sleep(60)
""")


class TestCartelleTemporanee(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.radice = str(Path(__file__).resolve().parents[2])

    def _cartella(self, nome, blocco=True, eta=600):
        d = self.base / nome
        (d / "PySide6").mkdir(parents=True)
        (d / "PySide6" / "Qt6Core.dll").write_bytes(b"x" * 5000)
        if blocco:
            (d / "etfpa_istanza.lock").write_bytes(b"")
        t = time.time() - eta
        os.utime(d, (t, t))
        return d

    def test_pulisce_solo_le_cartelle_orfane_del_programma(self):
        from app.utils import istanza
        orfana = self._cartella("_MEI1001")
        altro_programma = self._cartella("_MEI1002", blocco=False)
        giovane = self._cartella("_MEI1003", eta=10)
        propria = self._cartella("_MEI1004")
        aperta = self._cartella("_MEI1005")
        proc = subprocess.Popen([sys.executable, "-c", _TIENI_BLOCCATO, str(aperta),
                                 self.radice], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(proc.stdout.readline().strip(), "ok")
            n, liberati = istanza.pulisci_cartelle_orfane(self.base, propria)
        finally:
            proc.kill()
            proc.wait()
            proc.stdout.close()
        self.assertEqual(n, 1)
        self.assertGreaterEqual(liberati, 5000)
        self.assertFalse(orfana.exists())
        for d in (altro_programma, giovane, propria, aperta):
            self.assertTrue(d.exists(), d.name)
        # chiuso a forza il programma, al prossimo avvio la sua cartella si libera
        t = time.time() - 600
        os.utime(aperta, (t, t))
        # Windows rilascia il blocco di un processo terminato con un piccolo
        # ritardo (a volte con il PC sotto carico): si riprova per al massimo 3 s.
        # Al prossimo avvio vero il ritardo non conta. (Una volta su molte la
        # prova falliva per questo, durante il collaudo della 1.3.3.)
        for _ in range(30):
            n, _ = istanza.pulisci_cartelle_orfane(self.base, propria)
            if n:
                break
            time.sleep(0.1)
        self.assertEqual(n, 1)
        self.assertFalse(aperta.exists())

    def test_fuori_dall_eseguibile_non_fa_nulla(self):
        from app.utils import istanza
        with mock.patch.object(istanza, "pulisci_cartelle_orfane") as pulisci:
            istanza.avvia_pulizia_in_sottofondo()
        pulisci.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class TestReportMensileSenzaCopia(unittest.TestCase):
    """Con "Conserva il file originale" disattivato il report Amundi si legge lo stesso."""

    FIXTURE = (Path(__file__).resolve().parents[1] / "fixtures"
               / "amundi_report_mensile_LU0908500753_20260831.pdf")

    @unittest.skipUnless(FIXTURE.exists(), "fixture PDF assente")
    def test_report_letto_e_nessun_file_lasciato(self):
        try:
            import pdfminer.high_level  # noqa: F401
        except ImportError:
            self.skipTest("pdfminer non installato")
        d = _dati_temporanei()
        from app.config import SETTINGS
        from app.database.store import Store
        from app.providers.amundi import AmundiProvider
        contenuto = self.FIXTURE.read_bytes()
        http = mock.Mock()
        http.get.return_value = mock.Mock(content=contenuto)
        prima = SETTINGS.keep_raw_files
        SETTINGS.keep_raw_files = False
        try:
            st = Store()
            prov = AmundiProvider(http, st)
            rip = prov.ripartizione_pubblicata(ETFMetadata(isin="LU0908500753"))
            st.close()
        finally:
            SETTINGS.keep_raw_files = prima
        self.assertIsNotNone(rip)
        self.assertEqual(rip.data, date(2026, 8, 31))
        self.assertFalse(any((d / "cache" / "raw").rglob("*.pdf")))


class TestGuida132(unittest.TestCase):
    GUIDA = Path(__file__).resolve().parents[2] / "resources" / "guida" / "guida.html"

    def setUp(self):
        self.html = self.GUIDA.read_text(encoding="utf-8")

    def test_spiega_pulizia_e_riquadro(self):
        for testo in ("Pulizia automatica", "30 giorni", "ultima versione", "img/divisore.png",
                      "doppio clic", "Il programma non contiene i tuoi dati"):
            self.assertIn(testo, self.html)
        self.assertNotIn("Versioni storiche per ETF", self.html)

    def test_immagini_senza_spazio_vuoto_sotto(self):
        # con interlinea 1.45 ogni immagine lasciava sotto il 45% della sua altezza vuoto
        import re
        self.assertIn("p.img { line-height: 100%; }", self.html)
        paragrafi = re.findall(r"<p[^>]*>\s*<img", self.html)
        self.assertTrue(paragrafi)
        for p in paragrafi:
            self.assertIn('class="img"', p)
        for src in re.findall(r'<img[^>]+src="([^"]+)"', self.html):
            self.assertTrue((self.GUIDA.parent / src).exists(), src)

    def test_immagini_dal_portafoglio_dimostrativo(self):
        demo = Path(__file__).resolve().parents[2] / "tools" / "portafoglio_dimostrativo.json"
        dati = json.loads(demo.read_text(encoding="utf-8"))
        self.assertIn("dimostrativo", dati["name"])
        importi = [p["amount"] for p in dati["positions"]]
        self.assertTrue(all(a % 5000 == 0 for a in importi))      # solo importi tondi di esempio
        self.assertEqual(sum(importi), 100000)
