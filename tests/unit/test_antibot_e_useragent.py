"""Comportamento davanti a fonti che rifiutano i client automatici.

Due casi reali, misurati il 2026-09-13 (lo strumento di diagnostica usato
allora è stato tolto dal sorgente nella 1.11.0):

  UBS  - il firewall risponde 403 "Access Denied" allo User-Agent
         dell'applicazione e 200 a quello predefinito della libreria HTTP.
         Fino alla 1.10.0 il programma usava quest'ultimo per UBS. Dalla
         1.11.0 si presenta ovunque con il proprio nome e non interroga più
         UBS: gli ETF UBS si aggiornano con l'import manuale.

  WisdomTree - il dominio risponde 403 con la pagina di verifica Cloudflare
         "Just a moment..." a QUALSIASI client HTTP. E' un controllo anti-bot
         che richiede JavaScript. Il programma deve RICONOSCERLO e DICHIARARLO,
         mai tentare di aggirarlo e mai spacciare il fallimento per un dato
         mancante generico.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import unittest

import requests

from app.networking.http import HttpError
from app.providers.ubs import UBS_USER_AGENT
from app.providers.wisdomtree import (
    AntiBotChallenge, _raise_if_antibot, looks_like_antibot,
)

CLOUDFLARE_HTML = (
    '<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title>'
    '<meta http-equiv="refresh" content="390"><script src="/cdn-cgi/challenge-platform/'
    'h/b/orchestrate/chl_page/v1"></script></head><body>Enable JavaScript and '
    'cookies to continue</body></html>'
)


class TestRiconoscimentoAntiBot(unittest.TestCase):
    def test_pagina_cloudflare_riconosciuta(self):
        self.assertTrue(looks_like_antibot(403, CLOUDFLARE_HTML))

    def test_json_normale_non_scambiato_per_challenge(self):
        self.assertFalse(looks_like_antibot(200, '[{"dt":"2026-09-10","wgt":0.05}]'))

    def test_corpo_vuoto_non_e_challenge(self):
        self.assertFalse(looks_like_antibot(403, ""))

    def test_403_diventa_errore_esplicito(self):
        with self.assertRaises(AntiBotChallenge) as ctx:
            _raise_if_antibot(HttpError("HTTP 403", status=403), "download holdings")
        msg = str(ctx.exception)
        self.assertIn("anti-bot", msg)
        self.assertIn("non viene tentato alcun aggiramento", msg)

    def test_503_trattato_allo_stesso_modo(self):
        with self.assertRaises(AntiBotChallenge):
            _raise_if_antibot(HttpError("HTTP 503", status=503), "x")

    def test_altri_errori_non_diventano_antibot(self):
        # 404 / 500 devono restare errori normali, gestiti dal ciclo delle fonti
        _raise_if_antibot(HttpError("HTTP 404", status=404), "x")
        _raise_if_antibot(HttpError("HTTP 500", status=500), "x")
        _raise_if_antibot(ValueError("boom"), "x")


class TestUserAgentUBS(unittest.TestCase):
    """Dalla 1.11.0 nessun User-Agent speciale per UBS: il sito rifiuta il nome
    del programma e presentarsi con un altro identificativo per passare non è
    corretto. UBS non si interroga più (solo import manuale)."""

    def test_nessuno_user_agent_speciale(self):
        self.assertIsNone(UBS_USER_AGENT)

    def test_ubs_e_wisdomtree_non_registrati(self):
        from app.providers.registry import EMITTENTI_SOLO_MANUALI, build_providers
        chiavi = {p.key for p in build_providers(None, None)}
        self.assertNotIn("ubs", chiavi)
        self.assertNotIn("wisdomtree", chiavi)
        self.assertIn("UBS ETF", EMITTENTI_SOLO_MANUALI)
        self.assertIn("WisdomTree", EMITTENTI_SOLO_MANUALI)

    def test_client_http_usa_ovunque_lo_stesso_user_agent(self):
        """Lo User-Agent del programma non finge un browser e non cambia per sito."""
        from app.config import SETTINGS
        from app.networking.http import HttpClient
        c = HttpClient()
        try:
            self.assertEqual(c.session.headers["User-Agent"], SETTINGS.user_agent)
        finally:
            c.close()
        ua = SETTINGS.user_agent.lower()
        self.assertNotEqual(SETTINGS.user_agent, requests.utils.default_user_agent())
        for marcatore in ("mozilla", "chrome", "safari", "edge", "gecko"):
            self.assertNotIn(marcatore, ua)
