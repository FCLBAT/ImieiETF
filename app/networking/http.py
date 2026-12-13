"""Client HTTP robusto: retry con backoff, rate limiting per host, no dati privati.

PRIVACY: questo client invia solo ciò che serve a identificare l'ETF (ISIN,
id interno del provider). Non trasmette mai importi investiti, valore del
portafoglio o la composizione complessiva.
"""
from __future__ import annotations

import hashlib
import logging
import math
import random
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

import requests

from app.config import SETTINGS
from app.i18n import N_

log = logging.getLogger(__name__)

_RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}

#: Dimensione massima di una risposta, DOPO la decompressione (dalla 1.7.0).
#: I file piu' grandi degli emittenti (holdings obbligazionarie complete)
#: restano sotto i 30 MB; oltre e' un errore della fonte o un file anomalo.
DIMENSIONE_MASSIMA = 150 * 1024 * 1024
#: Durata massima di un download intero, in secondi (il timeout di requests
#: vale per la singola lettura dal socket: una fonte che manda pochi byte alla
#: volta poteva tenere occupato l'aggiornamento per un tempo indefinito).
DURATA_MASSIMA = 300.0


def _chiudi(r) -> None:
    chiudi = getattr(r, "close", None)
    if chiudi is not None:
        try:
            chiudi()
        except Exception:                            # noqa: BLE001
            pass


def _leggi_corpo(r, url: str, scadenza: float) -> bytes:
    """Legge la risposta a pezzi, con un limite di dimensione e di durata."""
    itera = getattr(r, "iter_content", None)
    if itera is None:                                # risposte finte dei test
        return r.content
    try:
        dichiarata = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        dichiarata = 0
    if dichiarata > DIMENSIONE_MASSIMA:
        _chiudi(r)
        raise HttpError(N_("Risposta troppo grande ({mb} MB).").format(
            mb=dichiarata // (1024 * 1024)), url=url)
    pezzi: list[bytes] = []
    totale = 0
    try:
        for pezzo in itera(chunk_size=65536):
            if not pezzo:
                continue
            totale += len(pezzo)
            if totale > DIMENSIONE_MASSIMA:
                raise HttpError(N_("Risposta troppo grande: download interrotto."), url=url)
            if time.monotonic() > scadenza:
                raise HttpError(N_("La fonte online è troppo lenta: download interrotto."),
                                url=url)
            pezzi.append(pezzo)
    finally:
        _chiudi(r)
    return b"".join(pezzi)


class HttpError(Exception):
    def __init__(self, message: str, *, status: int | None = None, url: str | None = None):
        super().__init__(message)
        self.status = status
        self.url = url


class PercorsoVietato(HttpError):
    """Il robots.txt del sito chiede ai programmi di non leggere questo indirizzo
    (dalla 1.11.0): la richiesta non viene fatta."""

    def __init__(self, message: str, *, url: str | None = None, regola: str | None = None):
        super().__init__(message, url=url)
        self.regola = regola


@dataclass
class HttpResponse:
    url: str
    status: int
    content: bytes
    content_type: str
    headers: dict
    elapsed: float

    @property
    def text(self) -> str:
        enc = None
        ct = self.content_type or ""
        if "charset=" in ct:
            enc = ct.split("charset=")[-1].split(";")[0].strip()
        for candidate in (enc, "utf-8", "utf-8-sig", "cp1252", "latin-1"):
            if not candidate:
                continue
            try:
                return self.content.decode(candidate)
            except (UnicodeDecodeError, LookupError):
                continue
        return self.content.decode("utf-8", errors="replace")

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.content).hexdigest()

    def looks_like_html(self) -> bool:
        head = self.content[:2048].lstrip().lower()
        return head.startswith(b"<!doctype html") or head.startswith(b"<html") or b"<head>" in head[:512]

    def looks_like_zip(self) -> bool:
        return self.content[:2] == b"PK"


class RateLimiter:
    """Minimo intervallo fra due richieste allo stesso host. Non bombardiamo i siti."""

    def __init__(self, min_interval: float):
        self.min_interval = min_interval
        #: intervallo piu' severo per host specifici (vedi set_host_interval)
        self.per_host: dict[str, float] = {}
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def set_host_interval(self, host: str, seconds: float) -> None:
        """Impone a un singolo host un intervallo minimo più lungo.

        Usato per le fonti che chiedono esplicitamente cautela agli agenti
        automatici (per esempio etf.dws.com, il cui robots.txt copre il
        percorso dei costituenti): meno richieste, più distanziate.
        """
        self.per_host[host] = max(seconds, self.min_interval)

    def interval_for(self, host: str) -> float:
        # il piu' lungo fra quello del sito e quello scelto nelle Impostazioni
        # (che si puo' cambiare mentre il programma e' aperto)
        return max(self.per_host.get(host, 0.0), self.min_interval)

    def wait(self, host: str) -> None:
        # Dalla 1.7.0 il turno si PRENOTA sotto il lock e si aspetta fuori:
        # prima l'attesa per un host bloccava anche le richieste agli altri
        # (es. le notizie aspettavano il Crawl-delay di un emittente).
        with self._lock:
            interval = self.interval_for(host)
            now = time.monotonic()
            last = self._last.get(host)
            turno = now if last is None else max(now, last + interval)
            self._last[host] = turno
        attesa = turno - now
        if attesa > 0:
            time.sleep(attesa)


def _senza_credenziali(richiesta):
    """Nessun nome utente e nessuna password, per nessun sito (vedi SessioneSicura)."""
    return richiesta


class SessioneSicura(requests.Session):
    """Sessione di requests più prudente (dalla 1.14.0).

    * Niente credenziali del PC: da sola la libreria cerca nome utente e password per ogni
      sito nel file .netrc dell'utente (lo usano git, curl e altri programmi) e li manda
      senza dirlo. Qui quel file non si usa mai, nemmeno dopo un rinvio.
    * Mai da HTTPS a HTTP: se un sito rinvia a un indirizzo http:// si chiede lo stesso
      indirizzo in https://. Il proxy impostato in Windows continua a valere.
    """

    def __init__(self) -> None:
        super().__init__()
        self.auth = _senza_credenziali

    def rebuild_auth(self, prepared_request, response) -> None:
        intestazioni = prepared_request.headers
        if ("Authorization" in intestazioni
                and self.should_strip_auth(response.request.url, prepared_request.url)):
            del intestazioni["Authorization"]

    def get_redirect_target(self, resp):
        meta = super().get_redirect_target(resp)
        if not meta or urlsplit(resp.url).scheme.lower() != "https":
            return meta
        parti = urlsplit(urljoin(resp.url, meta))
        if parti.scheme.lower() != "http":
            return meta
        return parti._replace(scheme="https",
                              netloc=parti.netloc.removesuffix(":80")).geturl()


class HttpClient:
    """Sessione riutilizzabile, thread-safe a livello di rate limiting.

    Dalla 1.11.0 ogni richiesta rispetta il robots.txt del sito
    (app/networking/robots.py). Si spegne solo nei test che contano le
    richieste fatte a una sessione finta (rispetta_robots=False).
    """

    def __init__(self, *, user_agent: str | None = None, timeout: float | None = None,
                 retries: int | None = None, rate_limit: float | None = None,
                 rispetta_robots: bool = True):
        self.session = SessioneSicura()
        self.user_agent = user_agent or SETTINGS.user_agent
        self.timeout = timeout or SETTINGS.http_timeout
        self.retries = retries if retries is not None else SETTINGS.http_retries
        self.rispetta_robots = rispetta_robots
        self.limiter = RateLimiter(rate_limit if rate_limit is not None else SETTINGS.rate_limit_per_host)
        self.session.headers.update({
            "User-Agent": self.user_agent,
            "Accept-Language": "en-GB,en;q=0.9",
            "Accept-Encoding": "gzip, deflate",
            # Dalla 1.4.0: si chiede SEMPRE la versione corrente della risorsa.
            # I siti degli emittenti stanno dietro a reti di distribuzione
            # (Akamai, Varnish, Cloudflare) che possono servire una copia
            # memorizzata; con queste due intestazioni la cache intermedia deve
            # riconvalidare con il server d'origine prima di rispondere.
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        })

    def close(self) -> None:
        try:
            self.session.close()
        except Exception:  # pragma: no cover
            pass

    # ---------------------------------------------------------- robots.txt
    def _scarica_robots(self, url: str) -> str | None:
        """Testo del robots.txt; None se il sito non lo pubblica (4xx).

        429 (troppe richieste) vale come sito non raggiungibile, non come
        robots.txt assente: il sito chiede di rallentare, non dà il permesso.

        Attesa: 20 secondi, o meno se il client ne ha una più breve (dalla 1.14.0: il
        controllo della versione nuova, app/aggiornamenti.py)."""
        from app.networking.robots import DIMENSIONE_MASSIMA, RobotsNonRaggiungibile
        host = urlsplit(url).netloc
        try:
            r = self.request("GET", url, retries=0, timeout=min(20, self.timeout), robots=False)
        except HttpError as exc:
            if exc.status is not None and 400 <= exc.status < 500 and exc.status != 429:
                return None
            raise RobotsNonRaggiungibile(host, str(exc)) from exc
        return r.content[:DIMENSIONE_MASSIMA].decode("utf-8", errors="replace")

    def _controlla_robots(self, url: str) -> None:
        from app.networking.robots import CACHE, RobotsNonRaggiungibile, origine
        parti = urlsplit(url)
        if parti.scheme not in ("http", "https") or parti.path == "/robots.txt":
            return
        try:
            regole = CACHE.regole(origine(url), self._scarica_robots)
        except RobotsNonRaggiungibile as exc:
            raise HttpError(
                N_("Il robots.txt di {sito} non è raggiungibile ({errore}): per rispettare "
                   "le regole del sito la richiesta non viene fatta ora. Riprova più "
                   "tardi.").format(sito=exc.host, errore=exc.dettaglio), url=url) from exc
        if regole is None:
            return
        consentito, regola = regole.decisione(url, self.user_agent)
        if not consentito:
            log.info("robots.txt di %s: %s non consentito (Disallow: %s)",
                     parti.netloc, parti.path, regola)
            raise PercorsoVietato(
                N_("Il sito {sito} chiede ai programmi di non scaricare questo indirizzo "
                   "(robots.txt, regola «Disallow: {regola}»): il programma lo rispetta e "
                   "non lo scarica.").format(sito=parti.netloc, regola=regola)
                + " " + N_("Usare l'import manuale."), url=url, regola=regola)

    def request(self, method: str, url: str, *, headers: dict | None = None,
                json_body=None, data=None, params=None,
                expect: str | None = None,
                retries: int | None = None,
                timeout: float | None = None,
                robots: bool = True) -> HttpResponse:
        if robots and self.rispetta_robots:
            if params:
                from requests.models import PreparedRequest
                pronta = PreparedRequest()
                pronta.prepare_url(url, params)
                self._controlla_robots(pronta.url)
            else:
                self._controlla_robots(url)
        host = urlsplit(url).netloc
        # retries=0 per le "sonde" (es. un ISIN chiesto a un emittente che
        # non lo ha): un 404/500 li' e' una risposta, non un guasto da ritentare.
        max_retries = self.retries if retries is None else max(0, int(retries))
        last_exc: Exception | None = None
        per_lettura = timeout or self.timeout
        for attempt in range(max_retries + 1):
            self.limiter.wait(host)
            try:
                t0 = time.monotonic()
                r = self.session.request(
                    method, url, headers=headers, json=json_body, data=data,
                    params=params, timeout=per_lettura, allow_redirects=True,
                    stream=True,
                )
                if r.status_code in _RETRYABLE_STATUS and attempt < max_retries:
                    delay = self._backoff(attempt, r.headers.get("Retry-After"))
                    _chiudi(r)
                    log.warning("HTTP %s su %s, retry fra %.1fs (tentativo %d)",
                                r.status_code, url, delay, attempt + 1)
                    time.sleep(delay)
                    continue
                if r.status_code == 403:
                    _chiudi(r)
                    raise HttpError(
                        N_("403 Forbidden: la fonte rifiuta l'accesso automatico."),
                        status=403, url=url)
                if r.status_code >= 400:
                    _chiudi(r)
                    raise HttpError(f"HTTP {r.status_code}", status=r.status_code, url=url)
                contenuto = _leggi_corpo(r, url, t0 + max(10.0 * per_lettura, DURATA_MASSIMA))
                elapsed = time.monotonic() - t0
                resp = HttpResponse(
                    url=r.url, status=r.status_code, content=contenuto,
                    content_type=r.headers.get("Content-Type", ""),
                    headers=dict(r.headers), elapsed=elapsed,
                )
                if expect == "json" and resp.looks_like_html():
                    raise HttpError(N_("Attesa risposta JSON ma ricevuto HTML "
                                       "(probabile pagina di errore o disclaimer)."), url=url)
                if expect == "csv" and resp.looks_like_html():
                    raise HttpError(N_("Atteso CSV ma ricevuto HTML "
                                       "(probabile pagina di errore o disclaimer)."), url=url)
                if expect == "xlsx" and not resp.looks_like_zip():
                    raise HttpError(N_("Atteso XLSX ma il contenuto non è un file ZIP/OOXML."),
                                    url=url)
                return resp
            except HttpError:
                raise
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < max_retries:
                    delay = self._backoff(attempt, None)
                    log.warning("Errore rete su %s (%s), retry fra %.1fs", url, exc, delay)
                    time.sleep(delay)
                    continue
                raise HttpError(N_("Errore di rete: {errore}").format(errore=exc),
                                url=url) from exc
        raise HttpError(N_("Richiesta fallita: {errore}").format(errore=last_exc), url=url)

    @staticmethod
    def _backoff(attempt: int, retry_after: str | None) -> float:
        """Attesa prima di ritentare. Retry-After in secondi o come data HTTP;
        un valore negativo, infinito o illeggibile non si usa (dalla 1.7.0:
        prima un "-1" faceva fallire time.sleep con un errore non gestito)."""
        if retry_after:
            secondi = None
            try:
                secondi = float(retry_after)
            except (TypeError, ValueError):
                try:
                    quando = parsedate_to_datetime(str(retry_after))
                    if quando is not None:
                        if quando.tzinfo is None:
                            quando = quando.replace(tzinfo=timezone.utc)
                        secondi = (quando - datetime.now(timezone.utc)).total_seconds()
                except (TypeError, ValueError, IndexError, OverflowError):
                    secondi = None
            if secondi is not None and math.isfinite(secondi):
                return min(max(secondi, 0.0), 30.0)
        return min(2.0 ** attempt + random.uniform(0, 0.6), 20.0)

    def get(self, url: str, **kw) -> HttpResponse:
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw) -> HttpResponse:
        return self.request("POST", url, **kw)
