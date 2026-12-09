"""Freschezza del catalogo dei provider.

REGRESSIONE DOCUMENTATA (trovata in revisione il 2026-09-13)
------------------------------------------------------------
`provider_index_age_hours()` calcola l'eta' come MAX(updated_at) sulle righe
dell'indice. Va bene per i provider che riscrivono l'indice intero, ma UBS e
WisdomTree aggiungono UNA RIGA per volta man mano che risolvono un ISIN: ogni
riga rinfrescava il massimo, quindi il catalogo risultava "sempre aggiornato" e
non veniva piu' ricostruito. Effetto: un ETF aggiunto dall'emittente dopo la
prima costruzione non sarebbe MAI stato trovato, perche' UBS considera
"ISIN assente da un indice fresco" come "non e' un mio prodotto".

Correzione: la data di costruzione del CATALOGO e' registrata a parte
(`mark_index_built` / `index_built_age_hours`) e non viene toccata dai
salvataggi riga per riga.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import tempfile
import time
import unittest
from pathlib import Path

from app.database.store import Store


class TestFreschezzaIndice(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "test.db")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_senza_costruzione_eta_e_ignota(self):
        self.assertIsNone(self.store.index_built_age_hours("ubs"))

    def test_dopo_la_costruzione_eta_e_nota(self):
        self.store.mark_index_built("ubs")
        age = self.store.index_built_age_hours("ubs")
        self.assertIsNotNone(age)
        self.assertLess(age, 1.0)

    def test_una_riga_non_finge_un_catalogo_costruito(self):
        """Il cuore del bug: salvare una riga NON deve far credere che il
        catalogo sia stato costruito."""
        self.store.save_provider_index("ubs", [{
            "isin": "IE00BD4TXV59", "provider_key": "1694907",
            "name": None, "ticker": None, "payload": {}}])
        self.assertIsNotNone(self.store.provider_index_age_hours("ubs"))
        self.assertIsNone(self.store.index_built_age_hours("ubs"),
                          "una singola riga non deve valere come catalogo costruito")

    def test_righe_successive_non_rinfrescano_il_catalogo(self):
        self.store.mark_index_built("ubs")
        prima = self.store.index_built_age_hours("ubs")
        time.sleep(1.1)
        self.store.save_provider_index("ubs", [{
            "isin": "IE00BD4TXV59", "provider_key": "1694907",
            "name": None, "ticker": None, "payload": {}}])
        dopo = self.store.index_built_age_hours("ubs")
        self.assertGreaterEqual(dopo, prima,
                                "l'eta' del catalogo deve continuare a crescere")

    def test_il_payload_del_catalogo_non_va_perso(self):
        """UBS memorizza categoria e stile dal catalogo: salvando l'instId non
        devono essere cancellati."""
        self.store.save_provider_index("ubs", [{
            "isin": "IE00BD4TXV59", "provider_key": "",
            "name": None, "ticker": None,
            "payload": {"category": "equity", "style": "core"}}])
        rec = self.store.lookup_provider_index("IE00BD4TXV59", "ubs")
        payload = dict(rec.get("payload") or {})
        self.store.save_provider_index("ubs", [{
            "isin": "IE00BD4TXV59", "provider_key": "1694907",
            "name": "UBS Core MSCI World", "ticker": None, "payload": payload}])
        rec2 = self.store.lookup_provider_index("IE00BD4TXV59", "ubs")
        self.assertEqual(rec2["provider_key"], "1694907")
        self.assertEqual((rec2.get("payload") or {}).get("category"), "equity")
