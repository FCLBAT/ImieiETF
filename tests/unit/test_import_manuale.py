"""L'import manuale provato da capo a fondo, su file veri.

E' la via prevista quando una fonte non e' interrogabile (WisdomTree) o quando
un emittente non e' automatizzato: l'utente scarica il file dal sito e lo
carica. Fino a qui erano verificati i parser dei provider, non questo percorso.

I file usati sono gli stessi che scarica una persona: il CSV ufficiale iShares
(inglese e italiano) e gli XLSX ufficiali SPDR e Xtrackers, catturati davvero.
Il controllo piu' forte e' il confronto con il parser dedicato del provider:
due strade diverse sullo stesso file devono dare gli stessi numeri.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import unittest
from datetime import date
from pathlib import Path

from app.models.core import AssetType, ETFMetadata, FetchStatus, SourceType
from app.networking.http import HttpClient
from app.providers.ishares import ISharesProvider
from app.providers.manual import (
    ManualProvider, auto_mapping, build_snapshot, guess_header_row, read_table,
)
from app.providers.spdr import SPDRProvider
from app.providers.xtrackers import XtrackersProvider

FIX = Path(__file__).resolve().parents[1] / "fixtures"
HTTP = HttpClient()


def _importa(isin: str, nome_file: str, *, holdings_date=None):
    """Esegue il percorso completo: leggi file -> trova intestazione ->
    mappa colonne -> costruisci snapshot. Nessuna scorciatoia."""
    path = FIX / nome_file
    rows, fmt = read_table(path)
    hr = guess_header_row(rows)
    mapping = auto_mapping(rows[hr])
    snap = build_snapshot(isin, rows, hr, mapping, holdings_date=holdings_date,
                          source_path=str(path))
    return snap, rows, hr, mapping, fmt


class TestRiconoscimentoDelFile(unittest.TestCase):
    def test_csv_ishares_inglese(self):
        _, rows, hr, mapping, fmt = _importa("IE00B4L5Y983", "ishares_holdings.csv")
        self.assertEqual(fmt, "csv")
        self.assertIn("name", mapping)
        self.assertIn("weight", mapping)
        self.assertIn("Weight", str(rows[hr]))

    def test_csv_ishares_italiano(self):
        _, rows, hr, mapping, fmt = _importa("DE0002635299", "ishares_holdings_it.csv")
        self.assertEqual(fmt, "csv")
        self.assertIn("name", mapping)
        self.assertIn("weight", mapping)
        self.assertIn("Ponderazione", str(rows[hr]))

    def test_xlsx_spdr_intestazione_non_in_prima_riga(self):
        """Le prime righe sono metadati del fondo: l'intestazione va cercata."""
        _, rows, hr, mapping, fmt = _importa("IE000XZSV718", "spdr_holdings.xlsx")
        self.assertEqual(fmt, "xlsx")
        self.assertGreater(hr, 0)
        self.assertIn("Security Name", rows[hr])
        for campo in ("name", "weight", "isin", "country", "sector"):
            self.assertIn(campo, mapping, f"colonna '{campo}' non riconosciuta")

    def test_xlsx_xtrackers(self):
        _, rows, hr, mapping, fmt = _importa("IE00BJ0KDQ92", "xtrackers_constituent.xlsx")
        self.assertEqual(fmt, "xlsx")
        self.assertIn("Weighting", rows[hr])
        self.assertIn("weight", mapping)


class TestStessiNumeriDelParserDedicato(unittest.TestCase):
    """Secondo percorso di calcolo: import manuale vs parser del provider."""

    def test_spdr(self):
        manuale, *_ = _importa("IE000XZSV718", "spdr_holdings.xlsx")
        auto = SPDRProvider(HTTP, None).parse_workbook(
            ETFMetadata(isin="IE000XZSV718"), (FIX / "spdr_holdings.xlsx").read_bytes())
        self.assertEqual(manuale.n_holdings, auto.n_holdings)
        self.assertAlmostEqual(manuale.sum_weights, auto.sum_weights, places=6)
        for m, a in zip(manuale.holdings, auto.holdings):
            self.assertAlmostEqual(m.weight, a.weight, places=6)
            self.assertEqual(m.security_isin, a.security_isin)

    def test_xtrackers(self):
        manuale, *_ = _importa("IE00BJ0KDQ92", "xtrackers_constituent.xlsx")
        auto = XtrackersProvider(HTTP, None).parse_workbook(
            ETFMetadata(isin="IE00BJ0KDQ92"),
            (FIX / "xtrackers_constituent.xlsx").read_bytes())
        self.assertEqual(manuale.n_holdings, auto.n_holdings)
        self.assertAlmostEqual(manuale.sum_weights, auto.sum_weights, places=6)

    def test_csv_ishares_italiano_virgola_decimale(self):
        """Il file italiano scrive "5,68": l'import manuale non deve leggere 568."""
        manuale, *_ = _importa("DE0002635299", "ishares_holdings_it.csv")
        auto = ISharesProvider(HTTP, None)._parse_csv(
            ETFMetadata(isin="DE0002635299", provider_key="251971"),
            (FIX / "ishares_holdings_it.csv").read_text(encoding="utf-8"))
        self.assertEqual(manuale.n_holdings, auto.n_holdings)
        self.assertAlmostEqual(manuale.holdings[0].weight, 5.68, places=4)
        self.assertAlmostEqual(manuale.sum_weights, auto.sum_weights, places=4)
        self.assertLess(max(h.weight for h in manuale.holdings), 100.0)


class TestQualitaDelDatoImportato(unittest.TestCase):
    def setUp(self):
        self.snap, *_ = _importa("IE000XZSV718", "spdr_holdings.xlsx")

    def test_dichiara_di_essere_un_import_manuale(self):
        self.assertEqual(self.snap.source_type, SourceType.MANUAL_IMPORT)
        self.assertEqual(self.snap.status, FetchStatus.MANUAL)

    def test_avvisa_che_l_unita_dei_pesi_e_dedotta(self):
        """Requisito 40: qui l'unita' non e' dichiarabile, e va detto."""
        testo = " ".join(self.snap.warnings).lower()
        self.assertIn("unità", testo)
        self.assertIn("dedotta", testo)

    def test_avvisa_se_manca_la_data_delle_holdings(self):
        testo = " ".join(self.snap.warnings).lower()
        self.assertIn("data delle holdings non indicata", testo)

    def test_con_la_data_indicata_l_avviso_sparisce(self):
        snap, *_ = _importa("IE000XZSV718", "spdr_holdings.xlsx",
                            holdings_date=date(2026, 9, 10))
        self.assertEqual(snap.holdings_date, date(2026, 9, 10))
        self.assertNotIn("data delle holdings non indicata",
                         " ".join(snap.warnings).lower())

    def test_campi_riconosciuti_dal_file(self):
        h = self.snap.holdings[0]
        self.assertEqual(h.security_isin, "US67066G1040")
        self.assertEqual(h.country_normalized, "United States")
        self.assertEqual(h.sector_normalized, "Information Technology")
        # Il file SPDR non ha una colonna "asset class": il tipo resta ignoto e
        # viene contato fra i dati mancanti, non indovinato dal nome.
        self.assertEqual(h.asset_type, AssetType.UNKNOWN)
        self.assertTrue(h.is_security())

    def test_mappatura_incompleta_fallisce_invece_di_indovinare(self):
        rows, _ = read_table(FIX / "spdr_holdings.xlsx")
        hr = guess_header_row(rows)
        with self.assertRaises(Exception):
            build_snapshot("IE000XZSV718", rows, hr, {"name": 2})   # senza 'weight'

    def test_file_senza_righe_utili_fallisce(self):
        rows = [["Nome", "Peso"], ["", ""]]
        with self.assertRaises(Exception):
            build_snapshot("IE000XZSV718", rows, 0, {"name": 0, "weight": 1})


class TestProviderManuale(unittest.TestCase):
    def test_import_file_dal_provider(self):
        snap = ManualProvider.import_file(
            "IE000XZSV718", str(FIX / "spdr_holdings.xlsx"),
            holdings_date=date(2026, 9, 10))
        self.assertEqual(snap.n_holdings, 4)
        self.assertEqual(snap.etf_isin, "IE000XZSV718")
        self.assertEqual(snap.source_type, SourceType.MANUAL_IMPORT)


if __name__ == "__main__":
    unittest.main()
