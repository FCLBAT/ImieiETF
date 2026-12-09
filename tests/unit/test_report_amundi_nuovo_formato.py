"""Versione 1.3.3: report mensili Amundi nel formato nuovo (dal 30/09/2026).

Fixture: `tests/fixtures/amundi_report_mensile_LU2109787551_20260930.pdf`,
scaricato dal programma il 26/10/2026 da amundietf.it (1.957.357 byte,
"Producer: FPDF 1.86"). E' il file originale dell'emittente: i numeri qui
sotto sono quelli stampati nel PDF (controllati anche con pdftotext).

Il formato nuovo mette tutto il testo della pagina dentro un Form XObject: la
1.3.2 non ne leggeva neanche una riga e il programma mostrava il report di
agosto. Anche le ricevute di deposito (ADR) del file delle posizioni Amundi
("DEPOSITORY_RECEIPT") finivano tra la liquidita'.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

FIX = Path(__file__).resolve().parents[1] / "fixtures"
NUOVO = FIX / "amundi_report_mensile_LU2109787551_20260930.pdf"
VECCHIO = FIX / "amundi_report_mensile_LU0908500753_20260831.pdf"
URL = ("https://www.amundietf.it/pdfDocuments/monthly-factsheet/"
       "LU2109787551/ITA/ITA/RETAIL/ETF/20260930")


def _pdfminer() -> bool:
    try:
        import pdfminer.high_level  # noqa: F401
        return True
    except ImportError:
        return False


@unittest.skipUnless(NUOVO.exists() and _pdfminer(), "fixture o pdfminer assenti")
class TestFormatoNuovo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.emittente.factsheet_amundi import leggi
        cls.r = leggi(NUOVO, "LU2109787551", URL)

    def test_il_documento_viene_letto(self):
        self.assertIsNotNone(self.r, "il report nel formato nuovo deve essere leggibile")
        self.assertEqual(self.r.documento, "Report mensile")
        self.assertEqual(self.r.data, date(2026, 9, 30))

    def test_il_lettore_della_132_non_lo_leggeva(self):
        """Documenta il difetto: con il lettore precedente il risultato era None."""
        from pdfminer.high_level import extract_pages
        from app.emittente import factsheet_amundi as fa
        with mock.patch.object(fa, "_linee", side_effect=_linee_132):
            with mock.patch("pdfminer.high_level.extract_pages",
                            side_effect=lambda p, **k: extract_pages(p)):
                self.assertIsNone(fa.leggi(NUOVO, "LU2109787551", URL))

    def test_riferimento_letto_dalla_legenda(self):
        from app.emittente.modelli import RIF_INDICE
        self.assertEqual(self.r.riferimento, RIF_INDICE)
        self.assertFalse(self.r.confrontabile_col_fondo)

    def test_paesi_come_stampati(self):
        attesi = [("Taiwan", 31.76), ("Cina", 26.10), ("Corea", 17.79), ("India", 7.84),
                  ("Sudafrica", 4.01), ("Brasile", 2.23), ("Messico", 1.88),
                  ("Polonia", 1.25), ("Emirati Arabi Uniti", 1.17), ("Arabia Saudita", 1.02),
                  ("Malesia", 0.90), ("Grecia", 0.83), ("Tailandia", 0.69), ("Cile", 0.52),
                  ("Altro", 2.02)]
        self.assertEqual([(v.etichetta_fonte, v.percentuale) for v in self.r.paesi], attesi)
        self.assertAlmostEqual(self.r.somma_paesi(), 100.01, places=2)

    def test_settori_come_stampati(self):
        attesi = [("Nuove tecnologie", 45.21), ("Finanziari", 18.83), ("Beni Ciclici", 9.21),
                  ("Telecomunicazioni", 8.48), ("Industriale", 5.86), ("Materiali", 4.14),
                  ("Farmaceutico", 2.76), ("Beni non Ciclici", 2.37), ("Servizi", 1.10),
                  ("Energia", 1.07), ("Immobiliare", 0.97)]
        self.assertEqual([(v.etichetta_fonte, v.percentuale) for v in self.r.settori], attesi)


@unittest.skipUnless(VECCHIO.exists() and _pdfminer(), "fixture o pdfminer assenti")
class TestFormatoVecchioInvariato(unittest.TestCase):
    def test_stesso_risultato_del_lettore_precedente(self):
        """Il lettore nuovo, sul formato vecchio, da' esattamente quello di prima."""
        from pdfminer.high_level import extract_pages
        from app.emittente import factsheet_amundi as fa
        nuovo = fa.leggi(VECCHIO, "LU0908500753", "u")
        # lettore della 1.3.2: impostazioni predefinite, solo testo fuori dalle figure
        with mock.patch.object(fa, "_linee", side_effect=_linee_132):
            with mock.patch("pdfminer.high_level.extract_pages",
                            side_effect=lambda p, **k: extract_pages(p)):
                vecchio = fa.leggi(VECCHIO, "LU0908500753", "u")
        self.assertIsNotNone(vecchio)
        for campo in ("data", "riferimento"):
            self.assertEqual(getattr(nuovo, campo), getattr(vecchio, campo))
        self.assertEqual([(v.etichetta_fonte, v.percentuale) for v in nuovo.paesi],
                         [(v.etichetta_fonte, v.percentuale) for v in vecchio.paesi])
        self.assertEqual([(v.etichetta_fonte, v.percentuale) for v in nuovo.settori],
                         [(v.etichetta_fonte, v.percentuale) for v in vecchio.settori])


def _linee_132(pagina):
    from pdfminer.layout import LTTextContainer
    for e in pagina:
        if isinstance(e, LTTextContainer):
            for ln in e:
                t = " ".join(ln.get_text().split())
                if t:
                    yield (ln.x0, ln.x1, (ln.y0 + ln.y1) / 2, t)


@unittest.skipUnless(NUOVO.exists() and _pdfminer(), "fixture o pdfminer assenti")
class TestProviderAmundi(unittest.TestCase):
    def test_usa_il_report_piu_recente(self):
        """Con il report di settembre disponibile non si ripiega piu' su agosto."""
        d = tempfile.mkdtemp()
        os.environ["ETFPA_DATA_DIR"] = d
        from app.database.store import Store
        from app.models.core import ETFMetadata
        from app.providers.amundi import AmundiProvider
        http = mock.Mock()
        http.get.return_value = mock.Mock(content=NUOVO.read_bytes())
        st = Store()
        try:
            rip = AmundiProvider(http, st).ripartizione_pubblicata(
                ETFMetadata(isin="LU2109787551"))
        finally:
            st.close()
        self.assertIsNotNone(rip)
        self.assertEqual(rip.data, date(2026, 9, 30))
        self.assertEqual(http.get.call_count, 1)        # nessun tentativo sul mese prima


class TestRicevuteDiDeposito(unittest.TestCase):
    def test_tipi_amundi(self):
        from app.models.core import AssetType
        from app.utils.parsing import classify_asset_type as tipo
        self.assertEqual(tipo("DEPOSITORY_RECEIPT"), AssetType.EQUITY)
        self.assertEqual(tipo("Depositary Receipts"), AssetType.EQUITY)
        self.assertEqual(tipo("PREFERENCE_SHARES"), AssetType.EQUITY)
        self.assertEqual(tipo("EQUITY_ORDINARY"), AssetType.EQUITY)
        # la liquidita' vera resta liquidita'
        for t in ("CASH", "Deposit", "Time Deposits", "Cash Collateral and Margins",
                  "Money Market"):
            self.assertEqual(tipo(t), AssetType.CASH, t)
        self.assertEqual(tipo("FUTURE"), AssetType.FUTURE)

    def test_righe_vere_del_file_amundi(self):
        """Le 5 ADR di LU2109787551 al 22/10/2026 sono azioni, la liquidita' no."""
        from app.models.core import AssetType
        from app.providers.amundi import AmundiProvider
        from app.models.core import ETFMetadata, ReplicationMethod
        import json
        righe = [
            ("H WORLD GROUP LTD-ADR", "DEPOSITORY_RECEIPT", "US44332N1063", "China", 0.0014346766),
            ("KANZHUN LTD - ADR", "DEPOSITORY_RECEIPT", "US48553T1060", "China", 0.0010322797),
            ("TAIWAN SEMICONDUCTOR MANUFAC", "EQUITY_ORDINARY", "TW0002330008", "Taiwan", 0.95),
            (None, "CASH", None, None, 0.0396),
            ("MSCI EMGMKT 12/26 ICE-NYF", "FUTURE", "", "Supranationals", -0.0005),
        ]
        payload = {"products": [{"productId": "LU2109787551", "composition": {
            "totalNumberOfInstruments": len(righe),
            "compositionData": [{"compositionCharacteristics": {
                "date": "2026-10-22", "name": n, "type": t, "isin": i, "countryOfRisk": p,
                "weight": w, "currency": "USD", "sector": "Industrials", "bbg": None,
                "quantity": 1.0}, "weight": w} for n, t, i, p, w in righe]}}]}
        meta = ETFMetadata(isin="LU2109787551", replication=ReplicationMethod.PHYSICAL)
        snap = AmundiProvider(mock.Mock(), None).parse_payload(meta, json.dumps(payload))
        tipi = {h.name: h.asset_type for h in snap.holdings}
        self.assertEqual(tipi["H WORLD GROUP LTD-ADR"], AssetType.EQUITY)
        self.assertEqual(tipi["KANZHUN LTD - ADR"], AssetType.EQUITY)
        self.assertEqual(tipi["TAIWAN SEMICONDUCTOR MANUFAC"], AssetType.EQUITY)
        self.assertEqual(tipi[""], AssetType.CASH)
        self.assertEqual(tipi["MSCI EMGMKT 12/26 ICE-NYF"], AssetType.FUTURE)


class TestCorrezioniDatiSalvati(unittest.TestCase):
    """Chi aggiorna dalla 1.3.2: report di agosto da rileggere e ADR salvate come liquidita'."""

    def test_correzioni_una_tantum(self):
        d = Path(tempfile.mkdtemp())
        os.environ["ETFPA_DATA_DIR"] = str(d)
        from app.database.store import Store
        st = Store()
        c = st.conn
        c.execute("DELETE FROM schema_info WHERE key='correzioni_1_3_3'")
        futuro = "2099-01-01T00:00:00"
        c.execute("INSERT INTO published_report(isin,payload,next_check) VALUES(?,?,?)",
                  ("LU2109787551", '{"etf_isin": "LU2109787551", "documento": "Report mensile"}',
                   futuro))
        c.execute("INSERT INTO published_report(isin,payload,next_check) VALUES(?,?,?)",
                  ("LU0274208692", '{"etf_isin": "LU0274208692", "documento": "Factsheet MSCI"}',
                   futuro))
        cur = c.execute("INSERT INTO holdings_snapshot(etf_isin,holdings_date,download_timestamp,"
                        "status) VALUES('LU2109787551','2026-10-22','2026-10-26T18:24:00','ok')")
        sid = cur.lastrowid
        c.executemany("INSERT INTO holding(snapshot_id,row_index,name,weight,security_isin,"
                      "asset_type) VALUES(?,?,?,?,?,?)", [
                          (sid, 0, "H WORLD GROUP LTD-ADR", 0.14, "US44332N1063", "cash"),
                          (sid, 1, "", 0.55, None, "cash"),
                          (sid, 2, "SAMSUNG GDR", 0.2, "US7960508882", "cash"),
                          (sid, 3, "TSMC", 15.8, "TW0002330008", "equity"),
                          (sid, 4, "DEPOSITO BANCO MADRID", 0.1, "ES0000000001", "cash")])
        c.commit()
        st.close()
        st = Store()                                  # riapertura = migrazione
        c = st.conn
        prossimo = dict(c.execute("SELECT isin, next_check FROM published_report").fetchall())
        self.assertLess(prossimo["LU2109787551"], datetime.now().isoformat())
        self.assertEqual(prossimo["LU0274208692"], futuro)
        tipi = dict(c.execute("SELECT row_index, asset_type FROM holding").fetchall())
        self.assertEqual(tipi, {0: "equity", 1: "cash", 2: "equity", 3: "equity", 4: "cash"})
        # una volta sola: un report riletto non torna "da ricontrollare"
        c.execute("UPDATE published_report SET next_check=? WHERE isin='LU2109787551'", (futuro,))
        c.commit()
        st.close()
        st = Store()
        self.assertEqual(st.conn.execute("SELECT next_check FROM published_report "
                                         "WHERE isin='LU2109787551'").fetchone()[0], futuro)
        st.close()


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------
# Regole di abbinamento etichetta/cifra, su righe costruite a mano.
# Le coordinate imitano quelle reali (punti PDF, y crescente verso l'alto):
# grafico dei paesi a sinistra (x < 300), grafico dei settori a destra.
# ---------------------------------------------------------------------------
def _riga(x0, x1, y, t):
    return (x0, x1, y, t)


class TestRegoleDiLettura(unittest.TestCase):
    def test_voce_vuota_non_prende_la_cifra_dell_altro_grafico(self):
        """FR0007054358 al 31/08/2026: «Altro» nel grafico dei paesi non ha
        barra ne' cifra; alla stessa altezza, nel grafico accanto, c'e'
        «Telecomunicazioni 2,19 %». La 1.3.2 aggiungeva «Altro 2,19 %» ai
        paesi (somma 102,18); ora le cifre si cercano solo nello stesso grafico."""
        from app.emittente.factsheet_amundi import _tabella
        righe = [
            _riga(35.0, 58.8, 300.0, "Finlandia"), _riga(75.0, 86.6, 300.0, "1,33 %"),
            _riga(46.5, 58.8, 272.4, "Altro"),
            _riga(316.4, 365.0, 269.7, "Telecomunicazioni"), _riga(386.6, 398.2, 269.7, "2,19 %"),
        ]
        paesi = _tabella(righe, lambda x: x < 300)
        self.assertEqual([(v.etichetta_fonte, v.percentuale) for v in paesi],
                         [("Finlandia", 1.33)])
        settori = _tabella(righe, lambda x: x >= 300)
        self.assertEqual([(v.etichetta_fonte, v.percentuale) for v in settori],
                         [("Telecomunicazioni", 2.19)])

    def test_due_serie_si_usa_quella_in_alto(self):
        """Grafico con «Indice» (barra in alto) e «Indice tradizionale» (in
        basso): l'etichetta sta a meta'. Si prende sempre la cifra in alto,
        anche quando quella in basso e' piu' vicina in orizzontale."""
        from app.emittente.factsheet_amundi import _due_serie, _candidati, _tabella
        righe = []
        dati = [("Stati Uniti", 73.21, 71.80), ("Canada", 4.95, 3.20), ("Giappone", 3.34, 5.60)]
        for i, (nome, alto, basso) in enumerate(dati):
            y = 500.0 - 30 * i
            righe.append(_riga(40.0, 80.0, y, nome))
            righe.append(_riga(260.0, 280.0, y + 2.2, f"{alto:.2f} %".replace(".", ",")))
            righe.append(_riga(150.0, 170.0, y - 2.2, f"{basso:.2f} %".replace(".", ",")))
        righe.append(_riga(60.0, 90.0, 400.0, "Indice"))
        righe.append(_riga(60.0, 160.0, 390.0, "Indice tradizionale"))
        self.assertTrue(_due_serie(_candidati(righe, lambda x: x < 300)))
        voci = _tabella(righe, lambda x: x < 300)
        self.assertEqual([(v.etichetta_fonte, v.percentuale) for v in voci],
                         [(n, a) for n, a, _b in dati])

    def test_una_serie_si_prende_la_cifra_piu_vicina(self):
        from app.emittente.factsheet_amundi import _due_serie, _candidati, _tabella
        righe = [_riga(40.0, 80.0, 500.0, "Francia"), _riga(120.0, 140.0, 500.3, "31,73 %"),
                 _riga(40.0, 80.0, 470.0, "Germania"), _riga(118.0, 138.0, 469.8, "30,20 %")]
        self.assertFalse(_due_serie(_candidati(righe, lambda x: x < 300)))
        self.assertEqual([(v.etichetta_fonte, v.percentuale) for v in _tabella(righe, lambda x: x < 300)],
                         [("Francia", 31.73), ("Germania", 30.20)])

    def test_ordine_dall_alto_in_basso(self):
        """L'ordine della tabella e' quello del grafico (dall'alto), qualunque
        sia l'ordine in cui il PDF elenca le righe."""
        from app.emittente.factsheet_amundi import _tabella
        righe = [_riga(40.0, 80.0, 440.0, "Italia"), _riga(100.0, 120.0, 440.0, "8,76 %"),
                 _riga(40.0, 80.0, 500.0, "Francia"), _riga(100.0, 120.0, 500.0, "31,73 %"),
                 _riga(40.0, 80.0, 470.0, "Spagna"), _riga(100.0, 120.0, 470.0, "11,54 %")]
        self.assertEqual([v.etichetta_fonte for v in _tabella(righe, lambda x: x < 300)],
                         ["Francia", "Spagna", "Italia"])

    def test_soglie_di_accettazione(self):
        from app.emittente.factsheet_amundi import _accettabile
        from app.emittente.modelli import VocePubblicata as V
        self.assertTrue(_accettabile([V(etichetta_fonte="Stati Uniti", percentuale=100.0)]))
        self.assertTrue(_accettabile([V(etichetta_fonte="Farmaceutico", percentuale=98.70),
                                      V(etichetta_fonte="Materiali", percentuale=1.30)]))
        # poche voci: tolleranza stretta, una lettura parziale resta esclusa
        self.assertFalse(_accettabile([V(etichetta_fonte="Stati Uniti", percentuale=64.66)]))
        self.assertFalse(_accettabile([V(etichetta_fonte=str(i), percentuale=24.0) for i in range(4)]))
        # cinque voci o piu': 95-105 come prima
        self.assertTrue(_accettabile([V(etichetta_fonte=str(i), percentuale=19.4) for i in range(5)]))
        self.assertFalse(_accettabile([V(etichetta_fonte=str(i), percentuale=18.0) for i in range(5)]))
        self.assertFalse(_accettabile([]))

    def test_tabella_non_attendibile_scartata_da_sola(self):
        """Un ETF di un solo paese con due serie a distanza insolita: la
        tabella dei paesi non supera il controllo e non si mostra; quella dei
        settori si', con una nota che lo dice."""
        from app.emittente import factsheet_amundi as fa
        righe = [_riga(19.4, 120.0, 700.0, "Ripartizione geografica (Fonte : Amundi)"),
                 _riga(302.9, 420.0, 700.0, "Ripartizione settoriale (Fonte : Amundi)"),
                 _riga(10.0, 80.0, 720.0, "REPORT MENSILE 31/08/2026"),
                 _riga(40.0, 80.0, 600.0, "Stati Uniti"), _riga(100.0, 120.0, 600.0, "64,66 %"),
                 _riga(60.0, 90.0, 300.0, "Indice")]
        settori = [("Finanziari", "28,53 %"), ("Industriale", "21,86 %"),
                   ("Nuove tecnologie", "14,80 %"), ("Beni Ciclici", "9,43 %"),
                   ("Farmaceutico", "25,38 %")]
        for i, (n, v) in enumerate(settori):
            righe += [_riga(320.0, 380.0, 600.0 - 30 * i, n), _riga(400.0, 420.0, 600.0 - 30 * i, v)]
        righe.append(_riga(330.0, 360.0, 300.0, "Indice"))
        with mock.patch.object(fa, "_linee", return_value=iter(righe)), \
                mock.patch("pdfminer.high_level.extract_pages", return_value=[object()]):
            r = fa.leggi("finto.pdf", "XX0000000000", "u")
        self.assertIsNotNone(r)
        self.assertEqual(r.paesi, [])
        self.assertEqual([v.etichetta_fonte for v in r.settori], [n for n, _v in settori])
        self.assertTrue(any("geografica" in n and "non riportata" in n for n in r.note))
        self.assertEqual(r.data, date(2026, 8, 31))

    def test_nessuna_tabella_attendibile_nessun_report(self):
        from app.emittente import factsheet_amundi as fa
        righe = [_riga(19.4, 120.0, 700.0, "Ripartizione geografica (Fonte : Amundi)"),
                 _riga(302.9, 420.0, 700.0, "Ripartizione settoriale (Fonte : Amundi)"),
                 _riga(40.0, 80.0, 600.0, "Stati Uniti"), _riga(100.0, 120.0, 600.0, "64,66 %"),
                 _riga(320.0, 380.0, 600.0, "Finanziari"), _riga(400.0, 420.0, 600.0, "40,00 %")]
        with mock.patch.object(fa, "_linee", return_value=iter(righe)), \
                mock.patch("pdfminer.high_level.extract_pages", return_value=[object()]):
            self.assertIsNone(fa.leggi("finto.pdf", "XX0000000000", "u"))
