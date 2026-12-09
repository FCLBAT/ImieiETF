"""Confronto fra i numeri del programma e quelli pubblicati dall'emittente.

Il programma calcola la ripartizione dalle POSIZIONI; l'emittente ne pubblica
una propria. Finché le due cose stavano su due schermi diversi, ogni
differenza sembrava un errore. Questo modulo le mette sulla stessa riga e
soprattutto le rende paragonabili:

  * **stesso insieme di ETF**. Se per un ETF l'emittente non pubblica nulla,
    quell'ETF esce da ENTRAMBE le colonne, non solo da una. La quota di
    capitale effettivamente confrontata viene dichiarata (`copertura`).
  * **stesso denominatore**. Le percentuali sono sull'importo degli ETF
    confrontati, non sul portafoglio intero. iShares include la liquidità
    nel proprio denominatore, e questo modo di contare la rispetta: la cassa
    sta sotto, non in una riga.
  * **stesso oggetto**. Una tabella che descrive l'INDICE non entra nel
    confronto: verrebbe letta come uno scarto del programma mentre è un'altra
    grandezza. Viene mostrata a parte, con la sua etichetta.

Quello che resta dopo questi tre allineamenti è scarto vero, ed è l'unico
che meriti di essere guardato.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from app.analytics.normalization import normalize_country, normalize_sector
from app.emittente.modelli import RipartizionePubblicata
from app.i18n import N_

#: righe della fonte che non sono un paese/settore ma la quota non investita
NON_CLASSIFICATA = N_("Non classificato dalla fonte")


@dataclass
class VoceConfronto:
    etichetta: str                  # nome canonico (inglese), come nel programma
    programma: float                # % calcolata dal programma
    emittente: float | None         # % pubblicata dall'emittente
    differenza: float | None        # emittente - programma

    @property
    def concorde(self) -> bool:
        return self.differenza is not None and abs(self.differenza) < 0.005


@dataclass
class ConfrontoDimensione:
    dimensione: str                 # "paesi" | "settori"
    disponibile: bool = False
    copertura: float = 0.0          # % del capitale su cui il confronto e' fatto
    voci: list[VoceConfronto] = field(default_factory=list)
    data_min: date | None = None
    data_max: date | None = None
    completo: bool = True           # falso se un emittente pubblica solo le prime voci
    fonti: list[str] = field(default_factory=list)
    note: list[str] = field(default_factory=list)
    #: scarto oltre il quale la differenza non e' piu' spiegabile con il solo
    #: arrotondamento della fonte (iShares pubblica due decimali, SPDR sei)
    tolleranza: float = 0.0

    @property
    def concorde(self) -> bool:
        return self.scarto_massimo <= max(self.tolleranza, 1e-9)

    @property
    def scarto_massimo(self) -> float:
        v = [abs(x.differenza) for x in self.voci if x.differenza is not None]
        return max(v) if v else 0.0


def _canonico(dimensione: str, etichetta: str) -> str | None:
    return (normalize_country(etichetta) if dimensione == "paesi"
            else normalize_sector(etichetta))


def costruisci(dimensione: str,
               importi: dict[str, float],
               esposizioni_programma: dict[str, dict[str, float]],
               ripartizioni: dict[str, RipartizionePubblicata | None],
               ) -> ConfrontoDimensione:
    """Confronta una dimensione ("paesi" o "settori").

    importi:                isin ETF -> importo investito
    esposizioni_programma:  isin ETF -> {etichetta canonica -> esposizione EUR}
    ripartizioni:           isin ETF -> ripartizione pubblicata (o None)
    """
    conf = ConfrontoDimensione(dimensione=dimensione)

    confrontabili: list[str] = []
    for isin, rip in ripartizioni.items():
        if rip is None or not rip.confrontabile_col_fondo:
            continue
        voci = rip.paesi if dimensione == "paesi" else rip.settori
        if not voci:
            continue
        confrontabili.append(isin)
        conf.fonti.append(rip.fonte_url)
        conf.tolleranza = max(conf.tolleranza, rip.tolleranza)
        if rip.data:
            conf.data_min = min(conf.data_min or rip.data, rip.data)
            conf.data_max = max(conf.data_max or rip.data, rip.data)
        if not rip.completa:
            conf.completo = False
            conf.note.extend(rip.note)

    if not confrontabili:
        return conf

    base = sum(importi.get(i, 0.0) for i in confrontabili)
    totale = sum(importi.values())
    if base <= 0:
        return conf
    conf.disponibile = True
    conf.copertura = 100.0 * base / totale if totale else 0.0

    # ---- il denominatore si LEGGE dal modo di contare dell'emittente ----
    # Se nella sua tabella c'e' una voce che non e' un paese/settore (la riga
    # "Liquidita' e/o derivati" di iShares), allora sta contando sul fondo
    # intero: il programma deve fare altrettanto e mostrare a sua volta la
    # quota non classificata. Se invece quella riga non c'e' (Vanguard, SPDR),
    # l'emittente normalizza sui soli titoli che elenca, e il programma va
    # riportato sulla stessa base. Senza questo, Vanguard risultava sempre
    # piu' alto del programma di circa mezzo punto in proporzione: non era uno
    # scarto, erano due denominatori.
    # Dalla 1.7.0 la scelta si fa ETF per ETF: con un ETF iShares e uno
    # Vanguard insieme, prima valeva per tutti il modo di contare del primo
    # (la riga di liquidita' di uno solo bastava a cambiare il denominatore
    # anche dell'altro) e comparivano scarti che non esistono.
    emittente: dict[str, float] = {}
    programma: dict[str, float] = {}
    normalizzati = False
    for isin in confrontabili:
        rip = ripartizioni[isin]
        voci = rip.paesi if dimensione == "paesi" else rip.settori
        quota = importi.get(isin, 0.0)
        em_etf: dict[str, float] = {}
        for v in voci:
            canon = v.etichetta or _canonico(dimensione, v.etichetta_fonte)
            chiave = canon or NON_CLASSIFICATA
            em_etf[chiave] = em_etf.get(chiave, 0.0) + quota * v.percentuale / 100.0
        for k, x in em_etf.items():
            emittente[k] = emittente.get(k, 0.0) + x
        # colonna programma: SOLO gli stessi ETF, sulla base dell'emittente
        pr_etf = dict(esposizioni_programma.get(isin) or {})
        classificato = sum(pr_etf.values())
        if NON_CLASSIFICATA in em_etf:
            pr_etf[NON_CLASSIFICATA] = (pr_etf.get(NON_CLASSIFICATA, 0.0)
                                        + max(quota - classificato, 0.0))
        elif classificato > 0:
            fattore = quota / classificato
            pr_etf = {k: x * fattore for k, x in pr_etf.items()}
            normalizzati = True
        for k, x in pr_etf.items():
            programma[k] = programma.get(k, 0.0) + x
    den_programma = base
    if normalizzati:
        conf.note.append(N_(
            "L'emittente normalizza sui soli titoli che elenca: le percentuali "
            "del programma sono riportate sulla stessa base per poterle "
            "confrontare voce per voce."))

    etichette = set(programma) | set(emittente)
    voci_out: list[VoceConfronto] = []
    for e in etichette:
        p = 100.0 * programma.get(e, 0.0) / den_programma
        q = emittente.get(e)
        qp = 100.0 * q / base if q is not None else None
        voci_out.append(VoceConfronto(etichetta=e, programma=p, emittente=qp,
                                      differenza=None if qp is None else qp - p))
    voci_out.sort(key=lambda v: -max(v.programma, v.emittente or 0.0))
    conf.voci = voci_out
    return conf


def esposizioni_per_etf(portfolio, snapshots) -> dict[str, dict[str, dict[str, float]]]:
    """Esposizione in EUR per ETF e per etichetta, nelle due dimensioni.

    Stesse regole dell'aggregazione principale: le righe che non sono titoli
    (cassa, derivati) non finiscono in nessuna etichetta ma restano
    nell'importo dell'ETF, cioè nel denominatore. È anche il modo di contare
    di iShares, che nella sua tabella tiene una riga "Liquidità e/o derivati".
    """
    out: dict[str, dict[str, dict[str, float]]] = {"paesi": {}, "settori": {}}
    for pos in portfolio.positions:
        isin = pos.isin.upper()
        snap = snapshots.get(isin)
        if snap is None or snap.n_holdings == 0 or not snap.lookthrough_reliable():
            continue
        paesi: dict[str, float] = {}
        settori: dict[str, float] = {}
        for h in snap.holdings:
            if not h.is_security():
                continue
            eur = pos.amount * (h.weight / 100.0)
            if h.country_normalized:
                paesi[h.country_normalized] = paesi.get(h.country_normalized, 0.0) + eur
            if h.sector_normalized:
                settori[h.sector_normalized] = settori.get(h.sector_normalized, 0.0) + eur
        out["paesi"][isin] = paesi
        out["settori"][isin] = settori
    return out
