"""Regole del robots.txt per ogni richiesta del programma (dalla 1.11.0).

Il robots.txt è il modo in cui chi gestisce un sito dice ai programmi quali
indirizzi non vuole che leggano. Fino alla 1.10.0 il programma lo controllava
per le notizie, mentre per gli emittenti la verifica era fatta a mano durante
lo sviluppo (tools/check_robots.py). Dalla 1.11.0 il client HTTP lo controlla
PRIMA di ogni richiesta, verso qualunque sito: un indirizzo vietato non viene
richiesto e l'errore suggerisce l'import manuale del file. Se domani un
emittente aggiunge un divieto, il programma lo rispetta senza aggiornamenti.

Regole applicate (RFC 9309):

* gruppo: quello il cui User-agent è il nome con cui il programma si presenta
  ai siti ("ETFPortfolioAnalyzer", il nome tecnico APP_NAME, che non cambia con
  il nome visibile), altrimenti quello per "*"; più gruppi con lo stesso nome si
  uniscono;
* vince la regola Allow/Disallow più lunga che corrisponde al percorso; a
  parità, Allow; "*" vale qualsiasi sequenza, "$" la fine; il percorso comprende
  la query ("?...");
* robots.txt assente o con risposta 4xx: nessun divieto;
* robots.txt irraggiungibile per un errore del server (5xx) o della rete: il
  sito non viene letto in questo momento (si riprova dopo un minuto);
* /robots.txt stesso è sempre consentito;
* il robots.txt letto vale 24 ore.

Crawl-delay non fa parte della RFC: le pause verso i singoli siti restano
quelle decise per ciascuna fonte (vedi i provider e app/notizie/archivio.py).
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

#: Nome del programma nei gruppi "User-agent" del robots.txt (il nome tecnico APP_NAME).
NOME_AGENTE = "etfportfolioanalyzer"
#: Validità di un robots.txt letto (secondi).
VALIDITA = 24 * 3600.0
#: Dopo un errore del server o della rete si riprova dopo questo tempo (secondi).
VALIDITA_ERRORE = 60.0
#: La RFC chiede di leggere almeno 500 KiB; oltre si ignora il resto.
DIMENSIONE_MASSIMA = 512 * 1024


def _token(agente: str | None) -> str:
    """Nome del programma da uno User-Agent ("Nome/1.0 (...)" -> "nome")."""
    testo = (agente or "").strip()
    if not testo:
        return NOME_AGENTE
    return re.split(r"[/\s]", testo, maxsplit=1)[0].lower() or NOME_AGENTE


def _compila(modello: str) -> re.Pattern:
    fine = modello.endswith("$")
    corpo = modello[:-1] if fine else modello
    rx = "".join(".*" if c == "*" else re.escape(c) for c in corpo)
    return re.compile(rx + ("$" if fine else ""), re.S)


@dataclass
class _Gruppo:
    agenti: list[str] = field(default_factory=list)
    regole: list[tuple[bool, str]] = field(default_factory=list)
    crawl_delay: float | None = None


class RegoleRobots:
    """Un robots.txt già letto. Interfaccia compatibile con RobotFileParser
    (can_fetch, crawl_delay) per chi lo usava prima."""

    def __init__(self, testo: str = ""):
        self.testo = (testo or "")[:DIMENSIONE_MASSIMA]
        self._gruppi: list[_Gruppo] = []
        self._analizza()
        self._cache_regole: dict[str, list[tuple[bool, str, re.Pattern]]] = {}

    # ------------------------------------------------------------ lettura
    def _analizza(self) -> None:
        corrente: _Gruppo | None = None
        aperto = False          # l'ultima riga era un User-agent
        for riga in self.testo.splitlines():
            r = riga.split("#", 1)[0].strip()
            if ":" not in r:
                continue
            chiave, valore = r.split(":", 1)
            chiave, valore = chiave.strip().lower(), valore.strip()
            if chiave in ("user-agent", "useragent"):
                if corrente is None or not aperto:
                    corrente = _Gruppo()
                    self._gruppi.append(corrente)
                corrente.agenti.append(valore.lower())
                aperto = True
            elif chiave in ("allow", "disallow"):
                aperto = False
                if corrente is not None and valore:
                    corrente.regole.append((chiave == "allow", valore))
            elif chiave == "crawl-delay":
                aperto = False
                if corrente is not None:
                    try:
                        corrente.crawl_delay = float(valore)
                    except ValueError:
                        pass

    def _gruppi_per(self, agente: str | None) -> list[_Gruppo]:
        nome = _token(agente)
        propri = [g for g in self._gruppi if nome in g.agenti]
        if propri:
            return propri
        return [g for g in self._gruppi if "*" in g.agenti]

    def _regole(self, agente: str | None) -> list[tuple[bool, str, re.Pattern]]:
        nome = _token(agente)
        if nome not in self._cache_regole:
            self._cache_regole[nome] = [
                (consenti, modello, _compila(modello))
                for g in self._gruppi_per(agente) for consenti, modello in g.regole]
        return self._cache_regole[nome]

    # ---------------------------------------------------------- decisione
    def decisione(self, url: str, agente: str | None = None) -> tuple[bool, str | None]:
        """(consentito, regola decisiva). La regola è None se nessuna corrisponde."""
        parti = urlsplit(url)
        percorso = parti.path or "/"
        if parti.query:
            percorso += "?" + parti.query
        if percorso == "/robots.txt":
            return True, None
        migliore: tuple[int, bool, str] | None = None
        for consenti, modello, rx in self._regole(agente):
            if not rx.match(percorso):
                continue
            lunghezza = len(modello)
            if (migliore is None or lunghezza > migliore[0]
                    or (lunghezza == migliore[0] and consenti and not migliore[1])):
                migliore = (lunghezza, consenti, modello)
        if migliore is None:
            return True, None
        return migliore[1], migliore[2]

    def consentito(self, url: str, agente: str | None = None) -> bool:
        return self.decisione(url, agente)[0]

    def crawl_delay(self, agente: str | None = None) -> float | None:
        valori = [g.crawl_delay for g in self._gruppi_per(agente) if g.crawl_delay is not None]
        return max(valori) if valori else None

    # compatibilità con urllib.robotparser.RobotFileParser
    def can_fetch(self, useragent: str, url: str) -> bool:
        return self.consentito(url, useragent)


class RobotsNonRaggiungibile(Exception):
    """Il robots.txt del sito non si è potuto leggere (errore del server o rete)."""

    def __init__(self, host: str, dettaglio: str):
        super().__init__(dettaglio)
        self.host = host
        self.dettaglio = dettaglio


@dataclass
class _Voce:
    letto: float
    regole: RegoleRobots | None
    errore: RobotsNonRaggiungibile | None = None


class CacheRobots:
    """robots.txt letti, condivisi da tutti i client HTTP del programma."""

    def __init__(self):
        self._voci: dict[str, _Voce] = {}
        self._lock = threading.Lock()
        self._lock_sito: dict[str, threading.Lock] = {}

    def azzera(self) -> None:
        with self._lock:
            self._voci.clear()

    def imposta(self, origine: str, testo: str | None, eta: float = 0.0) -> None:
        """robots.txt già noto per un sito, letto `eta` secondi fa (archivio
        delle notizie, test, strumenti): il client HTTP non lo riscarica."""
        with self._lock:
            self._voci[origine] = _Voce(time.monotonic() - max(0.0, eta),
                                        RegoleRobots(testo) if testo is not None else None)

    def regole(self, origine: str, scarica) -> RegoleRobots | None:
        """Regole del sito (None = nessun robots.txt). `scarica(url)` restituisce
        il testo, None per una risposta 4xx, o solleva RobotsNonRaggiungibile."""
        with self._lock:
            blocco = self._lock_sito.setdefault(origine, threading.Lock())
        with blocco:
            ora = time.monotonic()
            with self._lock:
                voce = self._voci.get(origine)
            if voce is not None:
                durata = VALIDITA_ERRORE if voce.errore else VALIDITA
                if ora - voce.letto < durata:
                    if voce.errore is not None:
                        raise voce.errore
                    return voce.regole
            try:
                testo = scarica(origine + "/robots.txt")
            except RobotsNonRaggiungibile as exc:
                with self._lock:
                    # una copia valida letta in precedenza resta buona (RFC 9309)
                    if voce is not None and voce.errore is None:
                        log.info("robots.txt di %s non riletto (%s): resta la copia "
                                 "precedente", origine, exc.dettaglio)
                        self._voci[origine] = _Voce(ora, voce.regole)
                        return voce.regole
                    self._voci[origine] = _Voce(ora, None, exc)
                raise
            regole = RegoleRobots(testo) if testo is not None else None
            with self._lock:
                self._voci[origine] = _Voce(ora, regole)
            return regole


#: Cache unica per tutto il programma.
CACHE = CacheRobots()


def origine(url: str) -> str:
    parti = urlsplit(url)
    return f"{parti.scheme}://{parti.netloc}"
