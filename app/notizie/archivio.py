"""Archivio locale delle notizie e aggiornamento dalle fonti (dalla 1.7.0).

* Le notizie lette restano in un file JSON nella cartella dei dati del
  programma (cache/notizie.json): la finestra si apre subito con l'ultima
  lettura e funziona anche senza rete. Ogni feed contiene solo le ultime 10-50
  notizie; l'archivio le accumula, per 180 giorni al massimo.
* Cortesia verso i siti: ogni feed si rilegge al più ogni 30 minuti (5 se lo
  chiede l'utente con "Aggiorna"), il robots.txt di ogni sito si legge una volta
  al giorno e se vieta il feed la fonte non viene letta; il Crawl-delay
  richiesto viene rispettato (fino a 30 secondi).
* Una fonte che non risponde non cancella nulla: restano le notizie già lette,
  con l'errore e la data dell'ultima lettura riuscita.
* Privacy: le richieste sono le stesse per chiunque usi il programma (nessun
  ISIN, nessun importo, nessun dato del portafoglio).
"""
from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from app.i18n import N_
from app.notizie.fonti import ACCEPT_LANGUAGE, FONTI, PER_CHIAVE, FonteNotizie
from app.notizie.lettore import FeedNonValido, Notizia, leggi_feed

log = logging.getLogger(__name__)

VERSIONE_ARCHIVIO = 1
#: intervallo minimo fra due letture dello stesso feed
INTERVALLO_MINIMO = timedelta(minutes=30)
#: con "Aggiorna" premuto dall'utente
INTERVALLO_MINIMO_MANUALE = timedelta(minutes=5)
#: la finestra rilegge da sola le fonti se l'ultima lettura e' piu' vecchia di cosi'
ETA_AGGIORNAMENTO_AUTOMATICO = timedelta(hours=2)
#: robots.txt riletto una volta al giorno
VALIDITA_ROBOTS = timedelta(hours=24)
#: notizie conservate
CONSERVAZIONE = timedelta(days=180)
MAX_PER_FONTE = 300
MAX_CRAWL_DELAY = 30.0

_lock = threading.Lock()


def _adesso() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def _da_iso(s) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


@dataclass
class StatoFonte:
    chiave: str
    ultimo_tentativo: datetime | None = None
    ultima_lettura_ok: datetime | None = None
    errore: str | None = None
    #: notizie pertinenti nell'ultima lettura riuscita
    lette: int = 0

    @property
    def fonte(self) -> FonteNotizie:
        return PER_CHIAVE[self.chiave]


@dataclass
class EsitoNotizie:
    notizie: list[Notizia] = field(default_factory=list)
    stati: dict[str, StatoFonte] = field(default_factory=dict)
    #: fonti rilette online in questo giro
    lette_ora: list[str] = field(default_factory=list)
    #: fonti non rilette perche' lette da poco (dati gia' freschi)
    recenti: list[str] = field(default_factory=list)
    nuove: int = 0
    offline: bool = False
    interrotto: bool = False

    @property
    def ultimo_aggiornamento(self) -> datetime | None:
        date = [s.ultima_lettura_ok for s in self.stati.values() if s.ultima_lettura_ok]
        return max(date) if date else None

    @property
    def fonti_in_errore(self) -> list[StatoFonte]:
        return [s for s in self.stati.values() if s.errore]


def percorso_archivio() -> Path:
    from app.config import ensure_dirs
    return ensure_dirs()["cache"] / "notizie.json"


class ArchivioNotizie:
    def __init__(self, percorso: Path | None = None, fonti: tuple[FonteNotizie, ...] = FONTI):
        self.percorso = Path(percorso) if percorso else percorso_archivio()
        self.fonti = fonti
        self._dati = self._leggi()

    # ----------------------------------------------------------- file
    def _vuoto(self) -> dict:
        return {"versione": VERSIONE_ARCHIVIO, "fonti": {}, "robots": {}}

    def _leggi(self) -> dict:
        with _lock:
            try:
                dati = json.loads(self.percorso.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return self._vuoto()
            except (OSError, ValueError) as exc:
                log.warning("Archivio delle notizie illeggibile, si riparte da zero: %s", exc)
                return self._vuoto()
        if not isinstance(dati, dict) or dati.get("versione") != VERSIONE_ARCHIVIO:
            return self._vuoto()
        dati.setdefault("fonti", {})
        dati.setdefault("robots", {})
        return dati

    def _scrivi(self) -> None:
        with _lock:
            self.percorso.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.percorso.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._dati, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.percorso)

    # ---------------------------------------------------------- lettura
    def stato(self, chiave: str) -> StatoFonte:
        d = self._dati["fonti"].get(chiave) or {}
        return StatoFonte(chiave=chiave, ultimo_tentativo=_da_iso(d.get("ultimo_tentativo")),
                          ultima_lettura_ok=_da_iso(d.get("ultima_lettura_ok")),
                          errore=d.get("errore"), lette=int(d.get("lette") or 0))

    def notizie(self) -> list[Notizia]:
        """Tutte le notizie in archivio, dalla più recente (senza data in fondo)."""
        out = []
        for f in self.fonti:
            for v in (self._dati["fonti"].get(f.chiave) or {}).get("voci", []):
                try:
                    out.append(Notizia.from_dict(v))
                except Exception:                     # noqa: BLE001 - voce rovinata
                    continue
        minimo = datetime.min.replace(tzinfo=timezone.utc)
        out.sort(key=lambda n: (n.data or minimo, n.titolo), reverse=True)
        return out

    def esito(self) -> EsitoNotizie:
        return EsitoNotizie(notizie=self.notizie(),
                            stati={f.chiave: self.stato(f.chiave) for f in self.fonti})

    def da_aggiornare(self, ora: datetime | None = None) -> bool:
        """True se almeno una fonte non è stata letta nelle ultime 2 ore."""
        ora = ora or _adesso()
        for f in self.fonti:
            s = self.stato(f.chiave)
            if s.ultimo_tentativo is None or ora - s.ultimo_tentativo > ETA_AGGIORNAMENTO_AUTOMATICO:
                return True
        return False

    # -------------------------------------------------------- robots.txt
    def _robots(self, http, host_url: str, ora: datetime):
        """Regole robots.txt del sito (dall'archivio se lette nelle ultime 24 ore).

        Regole di RFC 9309: robots.txt assente o 4xx = nessun divieto; errore del
        server o rete = il sito non si legge in questo giro. Il testo passa anche
        alla cache del client HTTP, che così non lo scarica una seconda volta.
        """
        voce = self._dati["robots"].get(host_url) or {}
        letto = _da_iso(voce.get("letto"))
        testo = voce.get("testo")
        if letto is None or ora - letto > VALIDITA_ROBOTS or testo is None:
            from app.networking.http import HttpError
            try:
                r = http.get(host_url + "/robots.txt", retries=0, timeout=20)
                testo = r.text[:200_000]
            except HttpError as exc:
                if exc.status is not None and 400 <= exc.status < 500:
                    testo = ""
                else:
                    raise
            self._dati["robots"][host_url] = {"letto": _iso(ora), "testo": testo}
            letto = ora
        from app.networking.robots import CACHE, RegoleRobots
        CACHE.imposta(host_url, testo, eta=(ora - letto).total_seconds())
        return RegoleRobots(testo)

    # ------------------------------------------------------- aggiornamento
    def aggiorna(self, http=None, *, manuale: bool = False, offline: bool = False,
                 progress=None, annullato=None, ora: datetime | None = None) -> EsitoNotizie:
        """Rilegge le fonti (quelle lette da poco restano come sono).

        Non solleva: gli errori di ogni fonte finiscono nel suo stato.
        """
        if offline:
            e = self.esito()
            e.offline = True
            return e
        propria = http is None
        if propria:
            from app.networking.http import HttpClient
            http = HttpClient(timeout=25, retries=1)
        ora = ora or _adesso()
        intervallo = INTERVALLO_MINIMO_MANUALE if manuale else INTERVALLO_MINIMO
        prima = {n.uid for n in self.notizie()}
        lette_ora, recenti = [], []
        interrotto = False
        try:
            da_leggere = []
            for f in self.fonti:
                s = self.stato(f.chiave)
                if s.ultimo_tentativo is not None and ora - s.ultimo_tentativo < intervallo:
                    recenti.append(f.chiave)
                else:
                    da_leggere.append(f)
            n = len(da_leggere)
            # Prima i robots.txt di tutti i siti, poi i feed: cosi' la pausa
            # chiesta da un sito (Crawl-delay) passa mentre si leggono gli altri.
            robots: dict[str, object] = {}
            for f in da_leggere:
                host_url = _host_url(f.feed)
                if host_url in robots:
                    continue
                try:
                    robots[host_url] = self._robots(http, host_url, ora)
                except Exception as exc:              # noqa: BLE001
                    robots[host_url] = exc
            for i, f in enumerate(da_leggere, 1):
                if annullato is not None and annullato():
                    interrotto = True
                    break
                if progress is not None:
                    try:
                        progress(i, n, f.nome)
                    except Exception:                 # noqa: BLE001
                        pass
                self._aggiorna_fonte(http, f, ora, robots.get(_host_url(f.feed)))
                lette_ora.append(f.chiave)
            self._pulisci(ora)
            self._scrivi()
        finally:
            if propria:
                http.close()
        e = self.esito()
        e.lette_ora, e.recenti, e.interrotto = lette_ora, recenti, interrotto
        e.nuove = len({x.uid for x in e.notizie} - prima)
        return e

    def _aggiorna_fonte(self, http, f: FonteNotizie, ora: datetime, rp=None) -> None:
        from app.networking.http import HttpError
        voce = self._dati["fonti"].setdefault(f.chiave, {})
        voce["ultimo_tentativo"] = _iso(ora)
        p = urlsplit(f.feed)
        try:
            if rp is None:
                rp = self._robots(http, _host_url(f.feed), ora)
            if isinstance(rp, Exception):
                raise RuntimeError(N_("robots.txt del sito non raggiungibile ({errore})").format(
                    errore=_errore_leggibile(rp)))
            ua = getattr(http, "user_agent", "*")
            if not rp.can_fetch(ua, f.feed):
                raise RuntimeError(N_("il robots.txt del sito non consente la lettura del feed"))
            ritardo = rp.crawl_delay(ua)
            limiter = getattr(http, "limiter", None)
            if ritardo and limiter is not None:
                try:
                    limiter.set_host_interval(p.netloc, min(float(ritardo), MAX_CRAWL_DELAY))
                except (TypeError, ValueError):
                    pass
            lingua = ACCEPT_LANGUAGE.get(f.lingua, ACCEPT_LANGUAGE["en"])
            r = http.get(f.feed, retries=1, timeout=25, headers={
                "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, "
                          "text/xml;q=0.9, */*;q=0.5",
                "Accept-Language": lingua})
            nuove = leggi_feed(r.content, f)
        except (HttpError, FeedNonValido, RuntimeError) as exc:
            voce["errore"] = _errore_leggibile(exc)
            log.info("Notizie %s non lette: %s", f.chiave, exc)
            return
        except Exception as exc:                      # noqa: BLE001 - mai bloccare le altre
            voce["errore"] = N_("errore imprevisto ({errore})").format(errore=type(exc).__name__)
            log.warning("Notizie %s: errore imprevisto %s", f.chiave, exc, exc_info=True)
            return
        voce["errore"] = None
        voce["ultima_lettura_ok"] = _iso(ora)
        voce["lette"] = len(nuove)
        esistenti = {v.get("uid"): v for v in voce.get("voci", []) if isinstance(v, dict)}
        for nz in nuove:
            esistenti[nz.uid] = nz.to_dict()
        voce["voci"] = list(esistenti.values())

    def _pulisci(self, ora: datetime) -> None:
        limite = ora - CONSERVAZIONE
        validi = {f.chiave for f in self.fonti}
        for chiave in list(self._dati["fonti"]):
            if chiave not in validi:
                del self._dati["fonti"][chiave]
                continue
            voce = self._dati["fonti"][chiave]
            tenute = []
            for v in voce.get("voci", []):
                d = _da_iso(v.get("data")) if isinstance(v, dict) else None
                if isinstance(v, dict) and (d is None or d >= limite):
                    tenute.append(v)
            minimo = "0000"
            tenute.sort(key=lambda v: v.get("data") or minimo, reverse=True)
            voce["voci"] = tenute[:MAX_PER_FONTE]
        for host in list(self._dati["robots"]):
            letto = _da_iso((self._dati["robots"][host] or {}).get("letto"))
            if letto is None or ora - letto > timedelta(days=7):
                del self._dati["robots"][host]


def _host_url(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


def _errore_leggibile(exc: Exception) -> str:
    status = getattr(exc, "status", None)
    if status == 403:
        return N_("la fonte rifiuta l'accesso automatico (403)")
    if status == 404:
        return N_("feed non trovato (404): la fonte potrebbe averlo spostato")
    if status:
        return N_("risposta HTTP {stato}").format(stato=status)
    testo = str(exc)
    if "Errore di rete" in testo or "Max retries" in testo or "timed out" in testo.lower():
        return N_("fonte non raggiungibile (rete o sito non disponibile)")
    return testo[:200]
