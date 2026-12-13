"""Importi calcolati dalle quote (dalla 1.5.0, FACOLTATIVO).

Per gli ETF che l'utente inserisce in QUOTE invece che in euro:

    importo (EUR) = quote x NAV ufficiale / cambio BCE

  * NAV: valore della quota pubblicato dall'EMITTENTE (non il prezzo di
    borsa, che oscilla intorno al NAV durante la giornata), con la sua data,
    letto insieme al profilo dell'ETF (vedi app.emittente.profilo);
  * CAMBIO: tasso di riferimento della Banca Centrale Europea (unità di
    valuta per 1 euro) dello STESSO giorno del NAV; se quel giorno la BCE non
    ha pubblicato (festivi, fine settimana) si usa il giorno precedente più
    vicino, e lo si dice. Fonte: www.ecb.europa.eu/stats/eurofxref.

Se il NAV non è disponibile (emittente che non lo pubblica in forma
leggibile, es. UBS) l'importo NON viene stimato: resta l'ultimo calcolato
(o quello inserito) e il programma lo dice.
"""
from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime

from app.i18n import N_
from app.models.core import ValutazioneQuote
from app.utils.xml_sicuro import dichiara_entita, testo_xml

log = logging.getLogger(__name__)

URL_BCE_GIORNO = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
URL_BCE_90 = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"
FONTE_BCE = N_("Banca Centrale Europea, tassi di cambio di riferimento dell'euro")

#: Il cambio vale per il NAV se e' dello stesso giorno o di pochi giorni prima
#: (fine settimana, festivi TARGET). Oltre si considera mancante.
GIORNI_MASSIMI_CAMBIO = 5
#: Un NAV piu' vecchio di cosi' non si usa per l'importo: e' superato.
GIORNI_MASSIMI_NAV = 10


def leggi_xml_bce(contenuto: bytes | str) -> dict[date, dict[str, float]]:
    """XML eurofxref (giornaliero o storico) -> {giorno: {valuta: tasso}}."""
    contenuto = testo_xml(contenuto)
    if dichiara_entita(contenuto):
        return {}
    try:
        radice = ET.fromstring(contenuto)
    except ET.ParseError:
        return {}
    out: dict[date, dict[str, float]] = {}
    for el in radice.iter():
        tempo = el.attrib.get("time")
        if not tempo:
            continue
        try:
            giorno = date.fromisoformat(tempo)
        except ValueError:
            continue
        tassi = {}
        for figlio in el:
            v, t = figlio.attrib.get("currency"), figlio.attrib.get("rate")
            if v and t:
                try:
                    x = float(t)
                except ValueError:
                    continue
                if x > 0:
                    tassi[v.upper()] = x
        if tassi:
            out[giorno] = tassi
    return out


def aggiorna_cambi(http, store, *, storico: bool = False) -> int:
    """Scarica i cambi BCE (ultimo giorno o ultimi 90) e li salva. Righe salvate."""
    url = URL_BCE_90 if storico else URL_BCE_GIORNO
    try:
        r = http.get(url, retries=1)
    except Exception as exc:                          # noqa: BLE001
        log.info("Cambi BCE non scaricati (%s): %s", url, exc)
        return 0
    cambi = leggi_xml_bce(r.content)
    if not cambi:
        log.info("Cambi BCE: risposta senza tassi leggibili da %s", url)
        return 0
    return store.salva_cambi(cambi)


@dataclass
class EsitoValutazione:
    isin: str
    importo: float | None             # euro; None se non calcolabile
    valutazione: ValutazioneQuote | None
    messaggio: str = ""               # spiegazione in italiano (vuota se tutto regolare)


def valuta_posizione(isin: str, quote: float, profilo, store, *,
                     oggi: date | None = None) -> EsitoValutazione:
    """Calcola l'importo in euro di `quote` quote dal NAV nel profilo dell'emittente."""
    from app.utils.formato import data, numero
    oggi = oggi or date.today()
    nav = getattr(profilo, "nav", None) if profilo is not None else None
    valuta = (getattr(profilo, "valuta_nav", None) or "").upper() if profilo is not None else ""
    data_nav = getattr(profilo, "data_nav", None) if profilo is not None else None
    if nav is None or nav <= 0 or not valuta:
        emittente = getattr(profilo, "emittente", None) or N_("L'emittente")
        return EsitoValutazione(isin, None, None,
                                N_("{emittente} non pubblica il valore della quota (NAV) in una "
                                   "forma leggibile dal programma: l'importo resta quello "
                                   "inserito o calcolato l'ultima volta.").format(
                                       emittente=emittente))
    if data_nav is not None and (oggi - data_nav).days > GIORNI_MASSIMI_NAV:
        return EsitoValutazione(isin, None, None,
                                N_("Il NAV pubblicato dall'emittente è del {data}, "
                                   "troppo vecchio per calcolare l'importo: premi 'Aggiorna "
                                   "dati'.").format(data=data(data_nav)))
    cambio = data_cambio = None
    if valuta != "EUR":
        trovato = store.cambio(valuta, data_nav or oggi) if store is not None else None
        if trovato is None:
            return EsitoValutazione(isin, None, None,
                                    N_("Manca il cambio BCE EUR/{valuta}: l'importo resta "
                                       "l'ultimo noto. Premi 'Aggiorna dati' con la connessione "
                                       "attiva.").format(valuta=valuta))
        cambio, data_cambio = trovato
        riferimento = data_nav or oggi
        if (riferimento - data_cambio).days > GIORNI_MASSIMI_CAMBIO:
            return EsitoValutazione(isin, None, None,
                                    N_("Il cambio BCE EUR/{valuta} più recente è del "
                                       "{data}: troppo lontano dalla data del NAV.").format(
                                           valuta=valuta, data=data(data_cambio)))
    importo = quote * nav / (cambio or 1.0)
    v = ValutazioneQuote(nav=nav, valuta=valuta, data_nav=data_nav, cambio=cambio,
                         data_cambio=data_cambio, fonte_nav=getattr(profilo, "fonte_nav", None)
                         or getattr(profilo, "fonte_url", None), calcolato_il=datetime.now())
    note = []
    if data_nav is None:
        note.append(N_("l'emittente non indica la data del NAV"))
    if cambio is not None and data_nav is not None and data_cambio != data_nav:
        note.append(N_("cambio BCE del {data_cambio} (il {data_nav} la BCE non "
                       "ha pubblicato)").format(data_cambio=data(data_cambio),
                                                data_nav=data(data_nav)))
    valori = dict(quote=numero(quote, 4).rstrip("0").rstrip(","), nav=numero(nav, 4),
                  valuta=valuta, cambio=numero(cambio, 4) if cambio is not None else "",
                  note="; ".join(note))
    if cambio is not None:
        modello = (N_("Importo = {quote} quote x NAV {nav} {valuta} / cambio {cambio} ({note})")
                   if note else N_("Importo = {quote} quote x NAV {nav} {valuta} / cambio {cambio}"))
    else:
        modello = (N_("Importo = {quote} quote x NAV {nav} {valuta} ({note})")
                   if note else N_("Importo = {quote} quote x NAV {nav} {valuta}"))
    msg = modello.format(**valori)
    return EsitoValutazione(isin, round(importo, 2), v, msg)


def descrivi(v: ValutazioneQuote | None, quote: float | None) -> str:
    """Testo per il tooltip della colonna Importo."""
    from app.utils.formato import data, numero
    if quote is None:
        return ""
    quante = numero(quote, 4).rstrip('0').rstrip(',')
    if v is None:
        return N_("{quote} quote: NAV non ancora disponibile, "
                  "importo inserito a mano.").format(quote=quante)
    parti = [N_("{quote} quote x NAV {nav} {valuta}").format(quote=quante, nav=numero(v.nav, 4),
                                                            valuta=v.valuta)]
    if v.data_nav:
        parti.append(N_("NAV del {data}").format(data=data(v.data_nav)))
    else:
        parti.append(N_("data del NAV non indicata dall'emittente"))
    if v.cambio:
        parti.append(N_("cambio BCE {cambio} {valuta} per 1 EUR del {data}").format(
            cambio=numero(v.cambio, 4), valuta=v.valuta, data=data(v.data_cambio))
            if v.data_cambio else N_("cambio BCE {cambio}").format(cambio=numero(v.cambio, 4)))
    if v.fonte_nav:
        parti.append(N_("fonte: {fonte}").format(fonte=v.fonte_nav))
    return "; ".join(parti) + "."


_NUM = re.compile(r"-?\d[\d.,]*")


def numero_da_testo(testo: str | None, *, decimale: str = ".") -> float | None:
    """'US$192.08' / '159.98 USD' / '€51.57' / '823,73' -> float."""
    if not testo:
        return None
    m = _NUM.search(str(testo).replace(" ", " "))
    if not m:
        return None
    t = m.group(0)
    if decimale == ",":
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None
