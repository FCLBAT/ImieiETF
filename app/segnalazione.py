"""«Segnala un problema» (dalla 1.14.0): gli indirizzi delle segnalazioni su GitHub.

* Menu Aiuto > «Segnala un problema…»: la pagina di una segnalazione nuova con il modello
  del progetto (.github/ISSUE_TEMPLATE/problema.md).
* Accanto agli avvisi che indicano un GUASTO di una fonte automatica (vedi
  app/analytics/controllo.py, campo ``guasto`` degli avvisi): la pagina di una
  segnalazione nuova con titolo e testo già scritti, nella lingua del programma e brevi:
  versione del programma, emittente, ISIN, testo dell'avviso, data e la frase che ricorda
  che la segnalazione è pubblica.

La segnalazione è pubblica: nel testo non finiscono MAI importi, altri ISIN, nomi di file,
percorsi del PC, nome dell'utente o del PC (``ripulisci``). L'indirizzo si costruisce con urllib.parse e resta
corto. Per inviarla serve un account GitHub gratuito; il programma apre solo la pagina,
non invia nulla da sé.
"""
from __future__ import annotations

import os
import re
from datetime import date
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import getproxies

from app import config
from app.i18n import tr

#: modello della segnalazione di un problema, nel repository (.github/ISSUE_TEMPLATE)
MODELLO_PROBLEMA = "problema.md"
#: lunghezza massima del testo dell'avviso dentro la segnalazione
LUNGHEZZA_AVVISO = 400

_ISIN = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b")
_INDIRIZZO_WEB = re.compile(r"\b(?:https?|ftp|file)://\S+", re.IGNORECASE)
_POSTA = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
#: inizio di un percorso del PC: «C:\...», «\\server\...», «%LOCALAPPDATA%\...», «/Users/...»,
#: «/home/...»
_INIZIO_PERCORSO = (r"(?:\b[A-Za-z]:[\\/]|\\\\|%[A-Za-z_]+%[\\/]?|(?<![\w/])/(?:Users|home|tmp|"
                    r"var|mnt|private)/)")
#: percorsi fra virgolette, come li scrive Python in un errore («[WinError 5] Accesso negato:
#: 'C:\\Users\\utente Rossi\\...'»): tutto fino alla virgoletta che chiude, spazi compresi
#: (i nomi delle cartelle possono averne); l'altra virgoletta non chiude («Dell'Acqua»)
_PERCORSO_FRA_VIRGOLETTE = re.compile(
    r"([\"'])" + _INIZIO_PERCORSO + r"(?:(?!\1)[^\r\n])*\1", re.IGNORECASE)
#: percorsi senza virgolette: fino alla fine della riga o al primo carattere che in un nome di
#: file di Windows non può stare ("<>|); NON allo spazio («C:\Users\utente Rossi\...»
#: lasciava «Rossi») né all'apostrofo («D:\Dati di Dell'Acqua\...»): meglio togliere
#: qualche parola in più che lasciare un pezzo del percorso
_PERCORSO = re.compile(_INIZIO_PERCORSO + r"[^\"<>|\r\n]*", re.IGNORECASE)
#: nomi di file (anche dentro un messaggio): «holdings.csv», «portafoglio.json»...
_FILE = re.compile(r"[^\s\"'<>|;,()]+\.(?:csv|xlsx|xlsm|xls|json|pdf|zip|txt|html?|xml|ini|"
                   r"sqlite3?|db|log|py|exe|msix|tmp|bak)\b", re.IGNORECASE)
#: importi: una cifra con una valuta prima o dopo («5.000 EUR», «€ 1.234,50», «$250»); le
#: migliaia separate da punto, virgola, apostrofo o spazio non separabile (come le scrive
#: il programma nelle cinque lingue), non da uno spazio normale («HTTP 404 250 €»)
_VALUTE = r"(?:EUR|USD|GBP|CHF|JPY|SEK|NOK|DKK|CAD|AUD|€|\$|£|¥)"
#: (con lo spazio normale solo se ci sono i decimali, \u00ab1 234,56 EUR\u00bb: in \u00abHTTP 404 250 \u20ac\u00bb il
#: 404 resta un codice)
_NUMERO = (r"[-+\u2212]?(?:\d{1,3}(?: \d{3})+[.,]\d{1,2}(?!\d)"
           r"|\d{1,3}(?:[.,'\u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)")
_SPAZIO = r"[ \u00a0\u202f]?"
_IMPORTO_PRIMA = re.compile(rf"(?<![A-Za-z]){_VALUTE}{_SPAZIO}{_NUMERO}")
_IMPORTO_DOPO = re.compile(rf"{_NUMERO}{_SPAZIO}{_VALUTE}(?![A-Za-z])")
#: indirizzi di rete (quattro numeri con i punti, anche con la porta): un errore può citare
#: quello del proxy
_INDIRIZZO_IP = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?(?![\w]|\.\d)")
_OMESSO = "…"


def indirizzo_segnalazione() -> str:
    """Menu Aiuto > «Segnala un problema…»: una segnalazione nuova con il modello del
    progetto (…/issues/new?template=problema.md)."""
    return f"{config.NUOVA_SEGNALAZIONE}?{urlencode({'template': MODELLO_PROBLEMA})}"


def _nomi_del_pc() -> list[str]:
    """Nome dell'utente, del PC e del proxy di rete (spesso è il nome dell'azienda), dal più
    lungo. Si leggono sul momento solo per toglierli dal testo: non si salvano."""
    nomi = {(os.environ.get(v) or "").strip()
            for v in ("USERNAME", "USER", "COMPUTERNAME", "USERDOMAIN")}
    try:
        for indirizzo in getproxies().values():
            nomi.add(urlsplit(indirizzo if "//" in indirizzo else "//" + indirizzo).hostname or "")
    except (OSError, ValueError):
        pass
    return sorted((n for n in nomi if len(n) >= 3), key=len, reverse=True)


def ripulisci(testo: str, isin: str = "") -> str:
    """Il testo senza importi, altri ISIN, nomi di file, percorsi del PC, nome dell'utente e
    del PC, indirizzi web, di rete e di posta (al loro posto «…»), su una riga e lungo al
    massimo LUNGHEZZA_AVVISO."""
    t = str(testo or "")
    t = _INDIRIZZO_WEB.sub(_OMESSO, t)
    t = _POSTA.sub(_OMESSO, t)
    # prima i percorsi fra virgolette, poi gli altri (anche con spazi nei nomi)
    t = _PERCORSO_FRA_VIRGOLETTE.sub(_OMESSO, t)
    t = _PERCORSO.sub(_OMESSO, t)
    t = _FILE.sub(_OMESSO, t)
    t = _INDIRIZZO_IP.sub(_OMESSO, t)
    for nome in _nomi_del_pc():
        t = re.sub(rf"(?<!\w){re.escape(nome)}(?!\w)", _OMESSO, t, flags=re.IGNORECASE)
    # prima «€ 250» poi «250 €»: in «HTTP 404 $1,000» il 404 non è un importo
    t = _IMPORTO_PRIMA.sub(_OMESSO, t)
    t = _IMPORTO_DOPO.sub(_OMESSO, t)
    proprio = (isin or "").strip().upper()
    t = _ISIN.sub(lambda m: m.group(0) if m.group(0) == proprio else _OMESSO, t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(rf"(?:{_OMESSO}\s*)+", _OMESSO + " ", t).strip()
    if len(t) > LUNGHEZZA_AVVISO:
        t = t[:LUNGHEZZA_AVVISO - 1].rstrip() + _OMESSO
    return t


def titolo_segnalazione(emittente: str, isin: str) -> str:
    """«<emittente> <ISIN>: problema con la fonte», nella lingua del programma."""
    return tr("{emittente} {isin}: problema con la fonte",
              emittente=ripulisci(emittente)[:80], isin=(isin or "").strip().upper())


def testo_segnalazione(emittente: str, isin: str, avviso: str,
                       quando: date | None = None) -> str:
    """Testo breve della segnalazione, nella lingua del programma. La frase che ricorda che
    la segnalazione è pubblica sta fra i segni di commento: chi la scrive la vede, nella
    pagina pubblicata non compare (come nel modello del progetto)."""
    isin = (isin or "").strip().upper()
    quando = quando or date.today()
    righe = [
        "<!-- " + tr("Prima di inviare controlla il testo: la segnalazione è pubblica.") + " -->",
        "",
        "- " + tr("Versione del programma: {versione}", versione=config.APP_VERSION),
        "- " + tr("Emittente: {emittente}", emittente=ripulisci(emittente)[:80]),
        "- " + tr("ISIN: {isin}", isin=isin),
        "- " + tr("Avviso: {testo}", testo=ripulisci(avviso, isin)),
        "- " + tr("Data: {data}", data=quando.isoformat()),
    ]
    return "\n".join(righe) + "\n"


def indirizzo_guasto(emittente: str, isin: str, avviso: str, quando: date | None = None) -> str:
    """Pagina di una segnalazione nuova (…/issues/new) con titolo e testo già scritti."""
    parametri = {"title": titolo_segnalazione(emittente, isin),
                 "body": testo_segnalazione(emittente, isin, avviso, quando)}
    return f"{config.NUOVA_SEGNALAZIONE}?{urlencode(parametri, quote_via=quote)}"


def indirizzo_per_avviso(avviso, quando: date | None = None) -> str | None:
    """L'indirizzo della segnalazione per un avviso di guasto di una fonte automatica
    (app.analytics.controllo.Avviso con ``guasto``); None per tutti gli altri avvisi."""
    from app.i18n import tr_testo
    guasto = getattr(avviso, "guasto", None)
    isin = getattr(avviso, "isin", None)
    if guasto is None or not isin:
        return None
    testo = tr_testo(avviso.titolo)
    if guasto.dettaglio:
        testo += ". " + tr_testo(guasto.dettaglio)
    return indirizzo_guasto(guasto.emittente, isin, testo, quando)
