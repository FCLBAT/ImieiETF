"""Avviso di versione nuova (dalla 1.14.0).

Una volta al giorno al massimo, dopo l'apertura della finestra principale, il programma
chiede all'API di GitHub i dati dell'ultima versione pubblicata (indirizzo
API_ULTIMA_VERSIONE di app/config.py) e, se è più recente di quella in uso, lo dice in
una finestra che non blocca il resto del programma (app/gui/aiuto_online.py).

Qui ci sono solo le decisioni, senza finestre:

* ``numeri_versione`` e ``piu_recente``: confronto NUMERICO delle versioni (tuple di
  interi, «1.10.0» viene dopo «1.9.0»); un numero non valido non dà mai un avviso;
* ``leggi_risposta``: della risposta dell'API si leggono solo ``tag_name`` (es.
  «v1.14.0») e ``html_url``; ``pagina_di_download`` apre solo indirizzi del progetto;
* ``chiedi_ultima_versione``: la richiesta, con il client HTTP del programma (stesso
  User-Agent, robots.txt rispettato, app/networking/http.py);
* ``va_controllato``: quando NON si controlla: impostazione spenta, Modalità offline,
  edizione del Microsoft Store (lì gli aggiornamenti arrivano dallo Store), autodiagnosi e
  test (nessuna rete), controllo già fatto oggi.

Privacy: GitHub riceve una normale richiesta HTTP (l'indirizzo IP del PC e lo User-Agent
del programma) e nient'altro: nessun ISIN, importo, portafoglio o identificativo.
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

from app import config

#: Impostazioni (registro di Windows o impostazioni.ini, come le altre: app/gui/impostazioni.py)
CHIAVE_CONTROLLA = "aggiornamenti/controlla"
#: data dell'ultimo controllo automatico, «AAAA-MM-GG»
CHIAVE_ULTIMO_CONTROLLO = "aggiornamenti/ultimo_controllo"
#: versione per cui l'utente ha scelto «Salta questa versione»
CHIAVE_SALTA_VERSIONE = "aggiornamenti/salta_versione"

#: Pagina da aprire quando html_url manca o non è del progetto.
PAGINA_RISERVA = config.PAGINA_ULTIMA_VERSIONE

#: Attesa massima della richiesta a GitHub, in secondi (per collegarsi e per ogni lettura;
#: vale anche per il robots.txt di api.github.com), senza nuovi tentativi: la risposta è
#: piccola e il controllo si rifà il giorno dopo. Con una rete che scarta i pacchetti la
#: chiusura del programma non resta così trattenuta a lungo dal lavoro in sottofondo.
ATTESA_MASSIMA = 5

#: «v1.14.0», «1.14.0», «v1.14»: da due a quattro numeri. Altro (es. «v1.14.0-beta») non vale.
_VERSIONE = re.compile(r"[vV]?(\d{1,6}(?:\.\d{1,6}){1,3})")


class ControlloNonRiuscito(Exception):
    """La risposta di GitHub non dice qual è l'ultima versione."""


@dataclass(frozen=True)
class UltimaVersione:
    #: numero della versione, senza la «v» iniziale (es. «1.14.0»)
    versione: str
    #: pagina di download da aprire nel browser (sempre del progetto)
    pagina: str


def numeri_versione(testo) -> tuple[int, ...] | None:
    """«v1.14.0» -> (1, 14, 0). None se il testo non è un numero di versione valido."""
    if not isinstance(testo, str):
        return None
    m = _VERSIONE.fullmatch(testo.strip())
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split("."))


def _confrontabile(numeri: tuple[int, ...]) -> tuple[int, ...]:
    """(1, 14) e (1, 14, 0) sono la stessa versione."""
    return tuple(numeri) + (0,) * (4 - len(numeri))


def piu_recente(nuova, attuale=None) -> bool:
    """True se la versione ``nuova`` viene dopo ``attuale`` (predefinito: quella in uso).

    Il confronto è numerico, non alfabetico. Se una delle due non è valida: False."""
    a = numeri_versione(nuova)
    b = numeri_versione(config.APP_VERSION if attuale is None else attuale)
    if a is None or b is None:
        return False
    return _confrontabile(a) > _confrontabile(b)


def stessa_versione(prima, seconda) -> bool:
    a, b = numeri_versione(prima), numeri_versione(seconda)
    return a is not None and b is not None and _confrontabile(a) == _confrontabile(b)


def pagina_di_download(indirizzo) -> str:
    """L'indirizzo di html_url se è una pagina del progetto (comincia con PAGINA_PROGETTO
    di app/config.py seguito da «/»); altrimenti la pagina dell'ultima versione del
    progetto. Un indirizzo di un altro sito non si apre mai."""
    prefisso = config.PAGINA_PROGETTO + "/"
    if (not isinstance(indirizzo, str) or not indirizzo.startswith(prefisso)
            or len(indirizzo) > 500
            or any(c.isspace() or ord(c) < 32 or c in '\\"<>' for c in indirizzo)):
        return PAGINA_RISERVA
    parti, progetto = urlsplit(indirizzo), urlsplit(prefisso)
    # niente «..» (nemmeno scritto come %2e%2e) che porterebbe fuori dal progetto; solo le
    # pagine delle versioni (…/releases/…), senza parametri, ancore o «@»
    if (parti.scheme != "https" or parti.netloc != progetto.netloc
            or not parti.path.startswith(progetto.path + "releases/")
            or parti.query or parti.fragment or "#" in indirizzo or "@" in indirizzo
            or any(p in (".", "..") or "%" in p for p in parti.path.split("/"))):
        return PAGINA_RISERVA
    return indirizzo


def leggi_risposta(dati) -> UltimaVersione | None:
    """Ultima versione dalla risposta dell'API (testo, byte o dizionario già letto).

    Si leggono solo ``tag_name`` e ``html_url``. None se la risposta non è valida: niente
    JSON, un errore («message»), una bozza o una versione di prova, un tag non valido."""
    if isinstance(dati, (bytes, bytearray)):
        try:
            dati = dati.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if isinstance(dati, str):
        try:
            dati = json.loads(dati)
        except ValueError:
            return None
    if not isinstance(dati, dict) or dati.get("draft") or dati.get("prerelease"):
        return None
    numeri = numeri_versione(dati.get("tag_name"))
    if numeri is None:
        return None
    return UltimaVersione(versione=".".join(str(n) for n in numeri),
                          pagina=pagina_di_download(dati.get("html_url")))


def chiedi_ultima_versione(http=None) -> UltimaVersione:
    """Chiede a GitHub l'ultima versione pubblicata, senza inviare nessun dato.

    Una richiesta all'API (API_ULTIMA_VERSIONE) preceduta, come per ogni sito, dalla
    lettura del robots.txt di api.github.com: alla prima richiesta della sessione del
    programma, poi la copia letta vale 24 ore (app/networking/robots.py). Senza nuovi
    tentativi e con un'attesa breve (ATTESA_MASSIMA).

    ``http``: un client con il metodo ``get`` come app.networking.http.HttpClient (i test
    ne passano uno finto); senza, un client del programma, chiuso alla fine. Solleva
    un'eccezione se la richiesta non riesce o la risposta non è valida."""
    proprio = http is None
    if proprio:
        from app.networking.http import HttpClient
        http = HttpClient(timeout=ATTESA_MASSIMA, retries=0)
    try:
        risposta = http.get(config.API_ULTIMA_VERSIONE, expect="json",
                            headers={"Accept": "application/vnd.github+json"})
    finally:
        if proprio:
            http.close()
    ultima = leggi_risposta(getattr(risposta, "content", risposta))
    if ultima is None:
        raise ControlloNonRiuscito("risposta di GitHub senza un numero di versione valido")
    return ultima


def in_prova() -> bool:
    """True durante l'autodiagnosi (main.py --selftest-gui), i test automatici e gli
    strumenti che costruiscono la finestra senza schermo: lì nessuna richiesta di rete."""
    if os.environ.get("ETFPA_NO_AUTOLOAD") or os.environ.get("ETFPA_NO_AGGIORNAMENTI"):
        return True
    if (os.environ.get("QT_QPA_PLATFORM") or "").lower() in ("offscreen", "minimal"):
        return True
    return "pytest" in sys.modules


def edizione_store() -> bool:
    """True nell'edizione del Microsoft Store: lì gli aggiornamenti arrivano dallo Store."""
    return config.in_pacchetto_msix()


def _vero(valore, predefinito: bool) -> bool:
    """Un'impostazione sì/no come la rilegge Qt (bool, «true», «false», 1, 0)."""
    if valore is None or valore == "":
        return predefinito
    if isinstance(valore, bool):
        return valore
    if isinstance(valore, (int, float)):
        return valore != 0
    return str(valore).strip().lower() in ("true", "1")


def va_controllato(*, attivo, ultimo_controllo, oggi: date | None = None, offline: bool = False,
                   store: bool | None = None, prova: bool | None = None) -> bool:
    """Il controllo automatico va fatto adesso?

    No se l'impostazione è spenta (``attivo``), in Modalità offline, nell'edizione del
    Microsoft Store, durante l'autodiagnosi e i test, o se oggi è già stato fatto
    (``ultimo_controllo``, «AAAA-MM-GG»). ``store`` e ``prova`` predefiniti: quelli veri."""
    if prova is None:
        prova = in_prova()
    if store is None:
        store = edizione_store()
    if prova or store or offline or not _vero(attivo, True):
        return False
    oggi = oggi or date.today()
    return str(ultimo_controllo or "").strip() != oggi.isoformat()


def da_mostrare(ultima: UltimaVersione | None, *, saltata=None, attuale=None) -> bool:
    """Il controllo automatico mostra la finestra? Sì se la versione pubblicata è più
    recente di quella in uso e non è quella che l'utente ha scelto di saltare."""
    if ultima is None or not piu_recente(ultima.versione, attuale):
        return False
    return not stessa_versione(ultima.versione, saltata)
