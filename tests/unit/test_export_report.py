"""Versione 1.3.0: "Esporta in CSV e XLSX" (tabelle e grafici) e "Produci report PDF".

Girano anche senza PySide6 (servono openpyxl, ReportLab e pdfminer).
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import re
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

try:
    import reportlab  # noqa: F401
    RL = True
except Exception:                                  # pragma: no cover
    RL = False

from app.analytics.aggregation import analyse
from app.analytics.controllo import riepiloga
from app.exporters.dati_report import calcola_sovrapposizioni, costruisci_dati
from app.models.core import (
    AssetType, BasketKind, Holding, HoldingsSnapshot, Portfolio, PortfolioPosition,
)
from tests.unit.test_cross_provider import snapshots_dei_sette

OGGI = date(2026, 9, 13)


def _portafoglio_reale():
    """I sette emittenti, da file reali (fixture), importi diversi."""
    snaps = snapshots_dei_sette()
    pf = Portfolio([PortfolioPosition(i, 1000.0 * (n + 1)) for n, i in enumerate(snaps)],
                   name="Portafoglio di prova")
    res = analyse(pf, snaps, today=OGGI)
    return pf, snaps, res


def _snap(isin, pesi: dict[str, float]):
    return HoldingsSnapshot(
        etf_isin=isin, holdings_date=OGGI, download_timestamp=datetime(2026, 9, 13, 10),
        basket_kind=BasketKind.PORTFOLIO,
        holdings=[Holding(etf_isin=isin, name=n, weight=w, security_isin=f"US{abs(hash(n)) % 10**10:010d}",
                          country_normalized="United States", sector_normalized="Financials",
                          asset_type=AssetType.EQUITY) for n, w in pesi.items()])


class TestSovrapposizioni(unittest.TestCase):
    def test_stesso_contenuto_100_diverso_0(self):
        a = _snap("IE00B4L5Y983", {"Alfa": 50, "Beta": 30, "Gamma": 20})
        b = _snap("IE00B5BMR087", {"Alfa": 50, "Beta": 30, "Gamma": 20})
        c = _snap("IE000BI8OT95", {"Delta": 60, "Epsilon": 40})
        pf = Portfolio([PortfolioPosition(s.etf_isin, 1000.0) for s in (a, b, c)])
        res = analyse(pf, {s.etf_isin: s for s in (a, b, c)}, today=OGGI)
        sov = calcola_sovrapposizioni(res)
        self.assertEqual(len(sov), 1)                          # c non ha nulla in comune
        self.assertAlmostEqual(sov[0].quota, 100.0, places=6)
        self.assertEqual(sov[0].societa_comuni, 3)

    def test_quota_e_il_peso_minore(self):
        a = _snap("IE00B4L5Y983", {"Alfa": 70, "Beta": 30})
        b = _snap("IE00B5BMR087", {"Alfa": 10, "Zeta": 90})
        pf = Portfolio([PortfolioPosition(s.etf_isin, 1000.0) for s in (a, b)])
        res = analyse(pf, {s.etf_isin: s for s in (a, b)}, today=OGGI)
        self.assertAlmostEqual(calcola_sovrapposizioni(res)[0].quota, 10.0, places=6)

    def test_portafoglio_reale_valori_plausibili(self):
        _, _, res = _portafoglio_reale()
        for s in calcola_sovrapposizioni(res):
            self.assertGreater(s.quota, 0.0)
            self.assertLessEqual(s.quota, 100.0 + 1e-6)
            self.assertNotEqual(s.etf_a, s.etf_b)


class TestDatiReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pf, cls.snaps, cls.res = _portafoglio_reale()
        cls.dati = costruisci_dati(cls.res, ctl=riepiloga(cls.res), nome_portafoglio=cls.pf.name)

    def test_righe_coerenti_con_l_analisi(self):
        d = self.dati
        self.assertEqual(len(d.etf), len(self.res.etfs))
        self.assertAlmostEqual(sum(e.importo for e in d.etf), self.res.portfolio_value)
        self.assertAlmostEqual(sum(e.pct_portafoglio for e in d.etf), 100.0, places=6)
        self.assertEqual([p.chiave for p in d.paesi], [b.label for b in self.res.countries])
        self.assertAlmostEqual(sum(p.esposizione for p in d.paesi),
                               sum(b.exposure for b in self.res.countries))

    def test_sintesi_in_italiano_con_numeri_della_analisi(self):
        testo = " ".join(self.dati.sintesi())
        self.assertIn("28.000,00 EUR", testo)
        self.assertIn(f"{len(self.res.etfs)} ETF", testo)
        self.assertIn("Il primo paese è", testo)
        self.assertNotIn("e' ", testo)

    def test_meta_capitale(self):
        n = self.dati.societa_per_meta()
        self.assertIsNotNone(n)
        somma = sum(c.exposure for c in self.res.companies[:n])
        self.assertGreaterEqual(somma, sum(c.exposure for c in self.res.companies) / 2)
        self.assertLess(sum(c.exposure for c in self.res.companies[:n - 1]),
                        sum(c.exposure for c in self.res.companies) / 2)


class TestExcel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from openpyxl import load_workbook
        from app.exporters.excel_export import export_excel
        cls.pf, cls.snaps, cls.res = _portafoglio_reale()
        cls.ctl = riepiloga(cls.res)
        cls.dir = Path(tempfile.mkdtemp())
        cls.path = export_excel(cls.res, cls.snaps, cls.dir / "a.xlsx", controllo=cls.ctl)
        cls.wb = load_workbook(cls.path)

    def test_fogli_in_italiano_nell_ordine_giusto(self):
        self.assertEqual(self.wb.sheetnames[:4], ["Riepilogo", "Controllo", "Avvisi", "Portafoglio"])
        for nome in ("Aziende", "Paesi", "Settori", "Sovrapposizioni", "Società in più ETF",
                     "Titoli", "Posizioni ETF", "Fonti", "Qualità dati", "Note"):
            self.assertIn(nome, self.wb.sheetnames)

    def test_grafici_nativi(self):
        self.assertEqual(len(self.wb["Riepilogo"]._charts), 4)
        self.assertEqual(len(self.wb["Paesi"]._charts), 1)
        self.assertEqual(len(self.wb["Settori"]._charts), 1)

    def test_ogni_elenco_e_una_tabella_excel(self):
        for nome in ("Controllo", "Avvisi", "Portafoglio", "Aziende", "Paesi", "Settori",
                     "Sovrapposizioni", "Titoli", "Posizioni ETF", "Fonti", "Qualità dati"):
            self.assertTrue(self.wb[nome].tables, nome)

    def test_numeri_veri_con_formato(self):
        ws = self.wb["Aziende"]
        prima = self.res.companies[0]
        self.assertEqual(ws.cell(5, 2).value, prima.name)
        self.assertAlmostEqual(ws.cell(5, 5).value, prima.exposure, places=6)
        self.assertIn("EUR", ws.cell(5, 5).number_format)
        self.assertAlmostEqual(ws.cell(5, 6).value, prima.exposure / self.res.portfolio_value,
                               places=9)
        self.assertIn("%", ws.cell(5, 6).number_format)
        self.assertEqual(ws.max_row, 4 + len(self.res.companies))

    def test_portafoglio_con_totale(self):
        ws = self.wb["Portafoglio"]
        n = len(self.res.etfs)
        self.assertAlmostEqual(sum(ws.cell(r, 4).value for r in range(5, 5 + n)),
                               self.res.portfolio_value)
        self.assertEqual(ws.cell(5 + n, 2).value, "Totale")
        self.assertIsInstance(ws.cell(5, 8).value, (date, datetime))

    def test_avvisi_con_cosa_fare(self):
        ws = self.wb["Avvisi"]
        self.assertEqual(ws.max_row, 4 + len(self.ctl.avvisi))
        for r in range(5, ws.max_row + 1):
            self.assertTrue(ws.cell(r, 6).value)

    def test_posizioni_ed_esposizioni(self):
        ws = self.wb["Posizioni ETF"]
        totale = sum(len(s.holdings) for s in self.snaps.values())
        self.assertEqual(ws.max_row, 4 + totale)
        esposizione = sum(ws.cell(r, 10).value or 0.0 for r in range(5, ws.max_row + 1))
        atteso = sum(e.amount * e.sum_weights / 100.0 for e in self.res.etfs
                     if e.lookthrough_reliable)
        self.assertAlmostEqual(esposizione, atteso, places=2)

    def test_paesi_tradotti(self):
        ws = self.wb["Paesi"]
        self.assertNotIn("United States", [ws.cell(r, 1).value for r in range(5, ws.max_row)])

    def test_grafico_composizione_con_nomi_brevi(self):
        ws = self.wb["Portafoglio"]
        self.assertEqual(ws.cell(4, 15).value, "Nome breve")
        from app.exporters.dati_report import nome_breve
        self.assertEqual(nome_breve("State Street® SPDR® MSCI World UCITS ETF (Acc)"),
                         "SPDR MSCI World")
        self.assertEqual(nome_breve("Xtrackers NASDAQ 100 UCITS ETF 1C"), "Xtrackers NASDAQ 100")

    def test_titoli_dei_grafici_non_coprono_le_barre(self):
        for nome in ("Paesi", "Settori"):
            self.assertFalse(self.wb[nome]._charts[0].title.overlay)

    def test_indice_con_collegamenti(self):
        ws = self.wb["Riepilogo"]
        link = [c.hyperlink.location for row in ws.iter_rows() for c in row
                if c.hyperlink is not None and c.hyperlink.location]
        self.assertIn("'Aziende'!A1", link)


@unittest.skipUnless(RL, "ReportLab non installato")
class TestReportPDF(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pdfminer.high_level import extract_text
        from app.exporters.pdf_report import genera_report_pdf
        cls.pf, cls.snaps, cls.res = _portafoglio_reale()
        cls.dati = costruisci_dati(cls.res, ctl=riepiloga(cls.res), nome_portafoglio=cls.pf.name)
        cls.path = genera_report_pdf(cls.dati, Path(tempfile.mkdtemp()) / "r.pdf")
        cls.byte = cls.path.read_bytes()
        cls.testo = extract_text(str(cls.path))

    def test_pdf_valido_con_piu_pagine(self):
        self.assertTrue(self.byte.startswith(b"%PDF"))
        pagine = self.byte.count(b"/Type /Page") - self.byte.count(b"/Type /Pages")
        self.assertGreaterEqual(pagine, 7)
        self.assertIn(f"Pagina 1 di {pagine}", self.testo)

    def test_capitoli_e_contenuti(self):
        for parte in ("Analisi del portafoglio", "In sintesi", "1. Composizione del portafoglio",
                      "2. Paesi", "3. Settori", "4. Le società", "5. Sovrapposizioni fra ETF",
                      "6. Stato dei dati e avvisi", "7. Fonti e note", "Cosa fare",
                      "28.000,00 EUR", "Portafoglio di prova", "non è una consulenza"):
            self.assertIn(parte, self.testo, parte)
        for e in self.res.etfs:
            self.assertIn(e.isin, self.testo)

    def test_segnalibri_per_capitolo(self):
        self.assertEqual(len(re.findall(rb"/Title \(", self.byte)) >= 7 or
                         self.byte.count(b"/Outlines") >= 1, True)

    def test_nessun_apostrofo_al_posto_dell_accento(self):
        self.assertNotIn("e' ", self.testo)
        self.assertNotIn("piu' ", self.testo)

    def test_estensione_aggiunta(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.service import AppService
        svc = AppService.__new__(AppService)
        svc.portfolio, svc.snapshots, svc.reports, svc.last_result = (
            self.pf, self.snaps, {}, self.res)
        svc.ripartizioni = {}
        p = svc.report_pdf(Path(tempfile.mkdtemp()) / "senza_estensione")
        self.assertEqual(p.suffix, ".pdf")
        self.assertTrue(p.exists())


class TestEsportaTutto(unittest.TestCase):
    def setUp(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.service import AppService
        self.pf, self.snaps, self.res = _portafoglio_reale()
        svc = AppService.__new__(AppService)
        svc.portfolio, svc.snapshots, svc.reports, svc.last_result = (
            self.pf, self.snaps, {}, self.res)
        svc.ripartizioni = {}
        self.svc = svc

    def test_cartella_datata_con_excel_e_csv(self):
        base = Path(tempfile.mkdtemp())
        primo = self.svc.esporta_tutto(base)
        self.assertTrue(primo["cartella"].name.startswith("Analisi portafoglio "))
        self.assertTrue(primo["excel"].exists())
        self.assertEqual(primo["excel"].suffix, ".xlsx")
        self.assertTrue((primo["cartella"] / "CSV" / "companies.csv").exists())
        self.assertGreaterEqual(len(primo["csv"]), 8)
        secondo = self.svc.esporta_tutto(base)              # stesso minuto: nessuna sovrascrittura
        self.assertNotEqual(primo["cartella"], secondo["cartella"])
        self.assertTrue(primo["excel"].exists())

    def test_senza_sottocartella_per_la_riga_di_comando(self):
        base = Path(tempfile.mkdtemp())
        esito = self.svc.esporta_tutto(base, sottocartella_datata=False)
        self.assertEqual(esito["cartella"], base)


class TestPortafoglioVuotoRicordato(unittest.TestCase):
    def test_togliere_tutti_gli_etf_resta_salvato(self):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp()
        from app.service import AppService
        svc = AppService()
        try:
            svc.add_position("IE00B4L5Y983", 1000.0)
            svc.autosave()
            svc.remove_position("IE00B4L5Y983")
            svc.autosave()
            altro = AppService()
            try:
                self.assertFalse(altro.load_autosave())
                self.assertEqual(altro.portfolio.positions, [])
            finally:
                altro.close()
        finally:
            svc.close()


if __name__ == "__main__":
    unittest.main()
