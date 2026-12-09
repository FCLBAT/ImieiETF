"""1.7.0: esportazioni e importazioni (CSV per Excel italiano, celle sicure,
file del broker, import manuale, XLSX con dimensione sbagliata, PDF con molti ETF)."""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import csv
import io
import os
import tempfile
import unittest
import zipfile
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from app.exporters.celle import cella_csv, numero_da_csv, numero_decimale, senza_controllo
from app.models.core import AssetType, BasketKind, Holding, HoldingsSnapshot, Portfolio, \
    PortfolioPosition

_TITOLI = [("Apple", "US0378331005", "United States", "Information Technology"),
           ("Microsoft", "US5949181045", "United States", "Information Technology"),
           ("Nestlé", "CH0038863350", "Switzerland", "Consumer Staples"),
           ("Ørsted A/S", "DK0060094928", "Denmark", "Utilities"),
           ("=HYPERLINK(\"http://esempio.invalid\",\"Apple\")", None, "United States",
            "Information Technology"),
           ("Titolo\x0bcon\x1fcontrollo", None, "Japan", "Industrials")]


def _isin_etf(k: int) -> str:
    from app.utils.parsing import is_valid_isin
    base = f"IE00{k:07d}"
    for c in "0123456789":
        if is_valid_isin(base + c):
            return base + c
    raise AssertionError(base)


def _analisi(n_etf: int = 3, nome_lungo: bool = False):
    from app.analytics.aggregation import analyse
    snaps, dichiarate = {}, {}
    for k in range(n_etf):
        isin = _isin_etf(k + 1)
        righe = [Holding(etf_isin=isin, name=n, weight=100.0 / len(_TITOLI), security_isin=s,
                         country_normalized=c, sector_normalized=t, asset_type=AssetType.EQUITY)
                 for n, s, c, t in _TITOLI]
        snaps[isin] = HoldingsSnapshot(etf_isin=isin, holdings=righe, holdings_date=date.today(),
                                       download_timestamp=datetime.now(),
                                       basket_kind=BasketKind.PORTFOLIO)
        dichiarate[isin] = "Equity"
    pf = Portfolio([PortfolioPosition(i, 1000.0 + 10 * n,
                                      label=(f"iShares Core MSCI World Information Technology "
                                             f"Sector ESG Screened UCITS ETF USD Acc {n}"
                                             if nome_lungo else None))
                    for n, i in enumerate(snaps)], name="Prova\x07 1.7.0")
    return analyse(pf, snaps, dichiarate=dichiarate), snaps, pf


class TestCelle(unittest.TestCase):
    def test_numeri_con_la_virgola(self):
        self.assertEqual(cella_csv("19.800000"), "19,800000")
        self.assertEqual(cella_csv("-617.28"), "-617,28")
        self.assertEqual(cella_csv(0.00001), "0,00001")          # mai 1e-05
        self.assertEqual(cella_csv(12.5), "12,5")
        self.assertEqual(cella_csv(3.0), "3")
        self.assertEqual(cella_csv(7), "7")
        self.assertEqual(cella_csv(float("nan")), "")
        self.assertEqual(numero_decimale(-0.0000001), "0")
        self.assertEqual(numero_da_csv("19,8"), 19.8)
        self.assertEqual(numero_da_csv("200"), 200.0)

    def test_testi_date_e_valori_logici(self):
        self.assertEqual(cella_csv(True), "si")
        self.assertEqual(cella_csv(None), "")
        self.assertEqual(cella_csv(datetime(2026, 12, 5, 10, 11, 12, 345678)),
                         "2026-12-05 10:11:12")
        self.assertEqual(cella_csv(date(2026, 12, 5)), "2026-12-05")
        for testo in ("2026-12-05", "IE00B4L5Y983", "1.7.0", "7203.T", "Apple Inc."):
            self.assertEqual(cella_csv(testo), testo)

    def test_formule_neutralizzate(self):
        self.assertEqual(cella_csv("=1+2"), "'=1+2")
        self.assertEqual(cella_csv("+3+4"), "'+3+4")
        self.assertEqual(cella_csv("@SUM(A1)"), "'@SUM(A1)")
        self.assertEqual(cella_csv("-7+8"), "'-7+8")
        self.assertEqual(cella_csv("-5"), "-5")                  # numero: resta
        self.assertEqual(senza_controllo("a\x0bb\x1fc\td\ne"), "abc\td\ne")


class TestEsportazioni(unittest.TestCase):
    def setUp(self):
        self.res, self.snaps, self.pf = _analisi()
        self.dir = tempfile.TemporaryDirectory()
        self.out = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def _csv(self, nome):
        with (self.out / nome).open(encoding="utf-8-sig") as f:
            return list(csv.DictReader(f, delimiter=";"))

    def test_csv_per_excel_italiano(self):
        from app.exporters.csv_export import export_all
        export_all(self.res, self.snaps, self.out)
        paesi = self._csv("countries.csv")
        totale = sum(numero_da_csv(r["portfolio_weight"]) for r in paesi)
        self.assertAlmostEqual(totale, 100.0, places=4)
        for r in paesi:
            self.assertNotIn(".", r["portfolio_weight"])
            self.assertNotIn(".", r["exposure_eur"])
        nomi = [r["HOLDING_NAME"] for r in self._csv("holdings.csv")]
        self.assertIn("'=HYPERLINK(\"http://esempio.invalid\",\"Apple\")", nomi)
        self.assertIn("Titoloconcontrollo", nomi)
        leggimi = (self.out / "LEGGIMI_export.txt").read_text(encoding="utf-8")
        self.assertIn("VIRGOLA decimale", leggimi)
        self.assertRegex(leggimi, r"Valore portafoglio: \d{1,3}(\.\d{3})*,\d\d EUR")

    def test_excel_con_caratteri_di_controllo_e_formule(self):
        import warnings

        from openpyxl import load_workbook

        from app.analytics.controllo import riepiloga
        from app.exporters.dati_report import costruisci_dati
        from app.exporters.excel_export import export_excel
        dati = costruisci_dati(self.res, ctl=riepiloga(self.res), nome_portafoglio=self.pf.name)
        p = export_excel(self.res, self.snaps, self.out / "prova.xlsx", controllo=dati.ctl,
                         dati=dati)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            wb = load_workbook(p)
        formule, trovato = 0, False
        for ws in wb.worksheets:
            for riga in ws.iter_rows():
                for c in riga:
                    if c.data_type == "f":
                        formule += 1
                    if isinstance(c.value, str) and c.value.startswith("=HYPERLINK"):
                        trovato = True
        self.assertEqual(formule, 0)
        self.assertTrue(trovato)                                 # c'e', ma come testo
        self.assertEqual(wb["Riepilogo"]["A1"].value, "Analisi del portafoglio - Prova 1.7.0")

    def test_pdf_con_60_etf_dai_nomi_lunghi(self):
        from app.analytics.controllo import riepiloga
        from app.exporters.dati_report import costruisci_dati
        from app.exporters.pdf_report import genera_report_pdf
        res, _snaps, pf = _analisi(60, nome_lungo=True)
        dati = costruisci_dati(res, ctl=riepiloga(res), nome_portafoglio=pf.name)
        pdf = genera_report_pdf(dati, self.out / "molti.pdf")
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
        self.assertFalse((self.out / "molti.pdf.tmp").exists())

    def test_pdf_aperto_altrove_nessun_file_temporaneo(self):
        from app.analytics.controllo import riepiloga
        from app.exporters.dati_report import costruisci_dati
        from app.exporters.pdf_report import genera_report_pdf
        dati = costruisci_dati(self.res, ctl=riepiloga(self.res), nome_portafoglio="x")
        with mock.patch("app.exporters.pdf_report.os.replace",
                        side_effect=PermissionError("file in uso")):
            with self.assertRaises(PermissionError):
                genera_report_pdf(dati, self.out / "aperto.pdf")
        self.assertEqual(list(self.out.glob("*.tmp")), [])

    def test_nomi_con_lettere_speciali(self):
        from app.analytics.dedup import base_company_name
        self.assertTrue(base_company_name("Ørsted A/S").startswith("orsted"))
        self.assertEqual(base_company_name("Łódź Sp. z o.o."), base_company_name("Lodz Sp. z o.o."))
        self.assertTrue(any(c.name.startswith("Orsted") for c in self.res.companies))
        self.assertFalse(any(c.name.startswith("Rsted") for c in self.res.companies))


class TestBroker(unittest.TestCase):
    def _leggi(self, testo: str, codifica="cp1252"):
        from app.importazione.broker import estrai_righe, leggi_file, proponi_mappatura, \
            trova_intestazione
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "portafoglio.csv"
            p.write_bytes(testo.encode(codifica))
            righe, _ = leggi_file(p)
        h = trova_intestazione(righe)
        m = proponi_mappatura(righe[h])
        return estrai_righe(righe, h, m), m, righe[h]

    def test_fineco_con_prezzi_a_tre_decimali(self):
        (righe, dec), m, _ = self._leggi(
            "Titolo;ISIN;Quantita;P.zo medio di carico;P.zo di mercato;Valore di mercato €\n"
            "ISHARES CORE MSCI WORLD;IE00B4L5Y983;1.500;98,120;104,520;156.780,00\n"
            "VANGUARD FTSE ALL-WORLD;IE00BK5BQT80;200;110,050;120,330;24.066,00\n")
        self.assertEqual(dec, ",")
        self.assertEqual(righe[0].quantita, 1500.0)
        self.assertEqual(righe[0].valore, 156780.0)
        self.assertEqual(righe[0].prezzo, 104.52)

    def test_controvalore_di_mercato_non_di_carico(self):
        _r, m, intest = self._leggi(
            "ISIN;Descrizione;Quantita;Controvalore di carico;Controvalore di mercato\n"
            "IE00B4L5Y983;ISHARES CORE MSCI WORLD UCITS ETF;10;900,00;1.045,20\n")
        self.assertEqual(intest[m["valore"]], "Controvalore di mercato")
        _r, m, intest = self._leggi(
            "ISIN;Name;Quantity;Book value;Price\n"
            "IE00B4L5Y983;ISHARES CORE MSCI WORLD UCITS ETF;10;900.00;104.52\n")
        self.assertNotIn("valore", m)                           # il costo non e' il controvalore

    def test_numeri_ambigui_segnalati(self):
        from app.importazione.broker import numeri_ambigui, rileva_decimale
        self.assertIsNone(rileva_decimale(["1.500", "15,000"]))
        self.assertTrue(numeri_ambigui(["1.500"]))
        self.assertFalse(numeri_ambigui(["1500", "12,5"]))
        self.assertEqual(rileva_decimale(["1.500", "1.234,56"]), ",")
        self.assertEqual(rileva_decimale(["15,000", "1,234.56"]), ".")


class TestImportManuale(unittest.TestCase):
    def test_riga_totale_esclusa_ma_non_la_societa_total(self):
        from app.providers.manual import auto_mapping, build_snapshot
        righe = [["Security Name", "ISIN", "Weight (%)", "Currency"],
                 ["Total SA", "FR0000120271", "40", "EUR"],
                 ["Apple Inc", "US0378331005", "60", "USD"],
                 ["Total", "", "100", ""]]
        m = auto_mapping(righe[0])
        self.assertEqual(m["currency"], 3)                     # non "Security Name"
        snap = build_snapshot("IE00B4L5Y983", righe, 0, m)
        self.assertEqual([h.name for h in snap.holdings], ["Total SA", "Apple Inc"])
        self.assertAlmostEqual(sum(h.weight for h in snap.holdings), 100.0)
        self.assertTrue(any("totale" in w for w in snap.warnings))

    def test_alias_corto_solo_esatto(self):
        from app.providers.manual import auto_mapping
        m = auto_mapping(["Security Name", "ISIN", "Weight"])
        self.assertNotIn("currency", m)


class TestXlsxDimensioneSbagliata(unittest.TestCase):
    def test_tutte_le_righe(self):
        from openpyxl import Workbook

        from app.utils.xlsxread import read_sheet_rows
        wb = Workbook()
        ws = wb.active
        ws.append(["Prodotto", "ISIN", "Quantita"])
        ws.append(["ISHARES CORE MSCI WORLD", "IE00B4L5Y983", 10])
        ws.append(["VANGUARD FTSE ALL-WORLD", "IE00BK5BQT80", 5])
        buf = io.BytesIO()
        wb.save(buf)
        # dimensione sbagliata, come la scrivono alcuni generatori di report
        zin = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as zout:
            for item in zin.infolist():
                dati = zin.read(item.filename)
                if item.filename == "xl/worksheets/sheet1.xml":
                    import re
                    dati = re.sub(rb'<dimension ref="A1:C3"\s*/>', b'<dimension ref="A1"/>', dati)
                    self.assertIn(b'<dimension ref="A1"/>', dati)
                zout.writestr(item, dati)
        righe, _ = read_sheet_rows(out.getvalue())
        self.assertEqual(len(righe), 3)
        self.assertEqual(righe[2], ["VANGUARD FTSE ALL-WORLD", "IE00BK5BQT80", 5])


if __name__ == "__main__":
    unittest.main()
