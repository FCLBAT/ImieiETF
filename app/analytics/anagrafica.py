"""Completamento incrociato di paese, settore e tipo di strumento.

IL PROBLEMA, MISURATO. Non tutti gli emittenti pubblicano le stesse colonne.
Il file di composizione UBS contiene ISIN, SEDOL, valuta, prezzo e peso, ma
NON il paese e NON il settore: misurato il 19/09/2026, il 100 % del peso di
IE00BD4TXV59, LU0950670850 e LU0977261329 restava senza geografia e senza
settore. Un look-through che non sa dire in che paese sei investito, per
quegli ETF, non fa il suo lavoro.

LA SOLUZIONE, E I SUOI LIMITI. Lo stesso titolo compare nei file di ALTRI
emittenti, che il paese e il settore li dichiarano. Nestlé ha un solo ISIN,
CH0038863350: se Amundi scrive che è svizzera e del settore Consumer
Staples, quel dato vale anche quando a detenerla è un ETF UBS. Non si
inventa nulla: si usa un dato pubblicato, di cui si conserva la provenienza.

LE REGOLE, STRETTE DI PROPOSITO:

  1. **Solo per identificatore.** Si abbina per ISIN del titolo e, in
     mancanza di quello, per SEDOL: Vanguard nelle sue posizioni pubblica il
     SEDOL e non l'ISIN, e senza questa seconda chiave i suoi titoli
     resterebbero fuori dal completamento in entrambe le direzioni. Nessun
     abbinamento per nome: "SHELL PLC" e "SHELL PLC EUR" possono essere due
     righe dello stesso titolo o due titoli diversi, e indovinare non è
     ammesso.
  2. **Mai sovrascrivere.** Si riempie solo ciò che la fonte lascia vuoto.
     Quello che l'emittente dichiara vince sempre.
  3. **Serve l'accordo, e servono almeno due voci concordi quando si
     discute.** Se tutti gli emittenti che dichiarano quel titolo dicono la
     stessa cosa, basta anche uno solo. Ma se le dichiarazioni divergono, il
     valore vincente deve venire da almeno DUE emittenti distinti e stare da
     solo in testa; altrimenti il campo resta vuoto.

     Questa regola nasce da una misura. Nella validazione del 19/09/2026 le
     divergenze non erano sviste, erano definizioni diverse: Xtrackers scrive
     "Irlanda" per Linde plc (dove la società è domiciliata) mentre SPDR,
     iShares e Amundi scrivono "Stati Uniti" (dove sta il rischio); e
     Xtrackers mette Alphabet e Meta in Information Technology mentre gli
     altri seguono il GICS e le mettono in Communication Services. Con due
     voci concordi contro una si prende la definizione prevalente, che è
     quella che il programma dichiara di usare: paese di rischio e GICS.
  4. **Origine tracciata.** Ogni campo completato viene marcato
     DataOrigin.DERIVED e lo snapshot riceve una nota che dice quante righe,
     quanto peso e da quali emittenti.

Quello che questo modulo NON fa: non consulta fonti diverse dagli emittenti
già supportati, non usa il prefisso dell'ISIN come paese (dice dov'è
emesso il titolo, non dove sta il rischio: una società con ISIN irlandese
può essere americana), non riempie i titoli che nessun altro emittente
dichiara.
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from app.i18n import N_
from app.models.core import AssetType, DataOrigin

log = logging.getLogger(__name__)


@dataclass
class EsitoCompletamento:
    righe_totali: int = 0
    paese_completato: int = 0
    settore_completato: int = 0
    tipo_completato: int = 0
    peso_paese: float = 0.0
    peso_settore: float = 0.0
    peso_tipo: float = 0.0
    fonti: set[str] = field(default_factory=set)
    conflitti: int = 0
    # dalla 1.4.0: obbligazioni
    categoria_completata: int = 0
    scadenza_completata: int = 0
    rating_completato: int = 0
    peso_categoria: float = 0.0
    peso_scadenza: float = 0.0
    peso_rating: float = 0.0

    @property
    def qualcosa_fatto(self) -> bool:
        return bool(self.paese_completato or self.settore_completato
                    or self.tipo_completato or self.categoria_completata
                    or self.scadenza_completata or self.rating_completato)

    def nota(self) -> str:
        def su_righe(n: int, singolare: str, plurale: str, peso: float) -> str:
            return (singolare if n == 1 else plurale).format(n=n, peso=f"{peso:.2f}%")

        pezzi = []
        if self.paese_completato:
            pezzi.append(su_righe(self.paese_completato, N_("paese su {n} riga ({peso} del fondo)"),
                                  N_("paese su {n} righe ({peso} del fondo)"), self.peso_paese))
        if self.settore_completato:
            pezzi.append(su_righe(self.settore_completato, N_("settore su {n} riga ({peso})"),
                                  N_("settore su {n} righe ({peso})"), self.peso_settore))
        if self.tipo_completato:
            pezzi.append(su_righe(self.tipo_completato, N_("tipo di strumento su {n} riga ({peso})"),
                                  N_("tipo di strumento su {n} righe ({peso})"), self.peso_tipo))
        if self.categoria_completata:
            pezzi.append(su_righe(self.categoria_completata, N_("tipo di emittente dell'obbligazione su {n} riga ({peso})"),
                                  N_("tipo di emittente dell'obbligazione su {n} righe ({peso})"), self.peso_categoria))
        if self.scadenza_completata:
            pezzi.append(su_righe(self.scadenza_completata, N_("scadenza e cedola su {n} riga ({peso})"),
                                  N_("scadenza e cedola su {n} righe ({peso})"), self.peso_scadenza))
        if self.rating_completato:
            pezzi.append(su_righe(self.rating_completato, N_("rating su {n} riga ({peso})"),
                                  N_("rating su {n} righe ({peso})"), self.peso_rating))
        fonti = ", ".join(sorted(self.fonti)) or N_("altre fonti")
        testo = N_("Dati non pubblicati da questo emittente e completati per ISIN "
                   "con quanto dichiarano altri emittenti ({fonti}): {elenco}.").format(
            fonti=fonti, elenco="; ".join(pezzi))
        if self.conflitti:
            testo += " " + N_("{n} titoli lasciati vuoti perché le fonti "
                              "non concordano.").format(n=self.conflitti)
        return testo


def _consenso(valori: list[tuple[str, str]]) -> tuple[str | None, bool]:
    """(valore più dichiarato, c_e_stato_conflitto) contando emittenti distinti.

    valori: lista di (provider, valore). Un emittente che ripete lo stesso
    valore in dieci ETF conta una volta sola: altrimenti chi pubblica più
    fondi deciderebbe da solo.
    """
    per_valore: dict[str, set[str]] = {}
    for provider, valore in valori:
        if valore:
            per_valore.setdefault(valore, set()).add(provider)
    if not per_valore:
        return None, False
    classifica = sorted(per_valore.items(), key=lambda kv: -len(kv[1]))
    if len(classifica) == 1:
        return classifica[0][0], False         # nessuno dissente: basta una voce
    if len(classifica[0][1]) == len(classifica[1][1]):
        return None, True                      # parita': non si sceglie
    if len(classifica[0][1]) < 2:
        # si discute e chi e' in testa e' uno solo: non e' una prova
        return None, True
    return classifica[0][0], True


_PREFISSO_NOTA = "Dati non pubblicati da questo emittente e completati per ISIN"


def azzera_completamenti(snap) -> int:
    """Toglie da uno snapshot tutti i valori ripresi da altri emittenti.

    Dalla 1.6.0. Il completamento riempie solo i campi vuoti: un valore preso
    quando l'anagrafica conosceva una sola fonte non veniva più rivisto quando
    ne arrivavano altre (che potevano dissentire). Il risultato dipendeva quindi
    dall'ordine di lettura: trovato confrontando un'analisi fatta online con la
    stessa analisi riaperta dalla cache (paesi diversi di qualche euro). Prima
    del completamento finale si riparte da ciò che l'emittente dichiara.
    """
    n = 0
    for h in getattr(snap, "holdings", None) or []:
        if h.country_origin == DataOrigin.DERIVED:
            h.country_normalized, h.country_origin = None, DataOrigin.MISSING
            n += 1
        if h.sector_origin == DataOrigin.DERIVED:
            h.sector_normalized, h.sector_origin = None, DataOrigin.MISSING
            n += 1
        if getattr(h, "_tipo_derivato", False):
            h.asset_type = AssetType.UNKNOWN
            h._tipo_derivato = False
            n += 1
        if h.bond_sector_origin == DataOrigin.DERIVED:
            h.bond_sector, h.bond_sector_origin = None, DataOrigin.MISSING
            n += 1
        if h.maturity_origin == DataOrigin.DERIVED:
            h.maturity, h.maturity_origin = None, DataOrigin.MISSING
            if getattr(h, "_cedola_derivata", False):
                h.coupon = None
                h._cedola_derivata = False
            n += 1
        if h.rating_origin == DataOrigin.DERIVED:
            h.rating, h.rating_origin = None, DataOrigin.MISSING
            n += 1
    if getattr(snap, "warnings", None):
        snap.warnings = [w for w in snap.warnings if not str(w).startswith(_PREFISSO_NOTA)]
    return n


def completa(snap, store) -> EsitoCompletamento:
    """Completa paese/settore/tipo mancanti usando l'anagrafica. Modifica snap."""
    esito = EsitoCompletamento()
    if snap is None or store is None:
        return esito
    righe = [h for h in (snap.holdings or []) if h.security_isin or h.sedol]
    if not righe:
        return esito
    esito.righe_totali = len(righe)

    def _obbligazione(h):
        return h.asset_type in (AssetType.BOND, AssetType.UNKNOWN)

    def _incompleta(h):
        return (not h.country_normalized or not h.sector_normalized
                or h.asset_type == AssetType.UNKNOWN
                or (_obbligazione(h) and (not h.bond_sector or h.maturity is None
                                          or not h.rating)))

    isin_mancanti = {h.security_isin.upper() for h in righe
                     if h.security_isin and _incompleta(h)}
    sedol_mancanti = {h.sedol.upper() for h in righe
                      if h.sedol and not h.security_isin and _incompleta(h)}
    if not isin_mancanti and not sedol_mancanti:
        return esito

    per_isin = store.anagrafica_per_isin(sorted(isin_mancanti)) if isin_mancanti else {}
    per_sedol = (store.anagrafica_per_sedol(sorted(sedol_mancanti))
                 if sedol_mancanti else {})
    if not per_isin and not per_sedol:
        return esito

    mio_provider = (snap.provider or "?")
    for h in righe:
        voci = (per_isin.get(h.security_isin.upper()) if h.security_isin
                else per_sedol.get((h.sedol or "").upper()))
        if not voci:
            continue
        # le dichiarazioni dello stesso emittente non completano se stesse
        voci = [v for v in voci if v.get("provider") != mio_provider]
        if not voci:
            continue

        if not h.country_normalized:
            valore, conflitto = _consenso([(v["provider"], v.get("country"))
                                           for v in voci])
            if valore:
                h.country_normalized = valore
                h.country_origin = DataOrigin.DERIVED
                esito.paese_completato += 1
                esito.peso_paese += h.weight
                esito.fonti.update(v["provider"] for v in voci if v.get("country"))
            elif conflitto:
                esito.conflitti += 1

        if not h.sector_normalized:
            valore, conflitto = _consenso([(v["provider"], v.get("sector"))
                                           for v in voci])
            if valore:
                h.sector_normalized = valore
                h.sector_origin = DataOrigin.DERIVED
                esito.settore_completato += 1
                esito.peso_settore += h.weight
                esito.fonti.update(v["provider"] for v in voci if v.get("sector"))
            elif conflitto:
                esito.conflitti += 1

        if h.asset_type == AssetType.UNKNOWN:
            valore, _ = _consenso([(v["provider"], v.get("asset_type"))
                                   for v in voci])
            if valore and valore != AssetType.UNKNOWN.value:
                try:
                    h.asset_type = AssetType(valore)
                    h._tipo_derivato = True
                    esito.tipo_completato += 1
                    esito.peso_tipo += h.weight
                except ValueError:
                    pass

        # ---- obbligazioni (dalla 1.4.0): stesse regole, stessi limiti -----
        if h.asset_type != AssetType.BOND:
            continue
        if not h.bond_sector:
            valore, conflitto = _consenso([(v["provider"], v.get("bond_sector"))
                                           for v in voci])
            if valore:
                h.bond_sector = valore
                h.bond_sector_origin = DataOrigin.DERIVED
                esito.categoria_completata += 1
                esito.peso_categoria += h.weight
                esito.fonti.update(v["provider"] for v in voci if v.get("bond_sector"))
            elif conflitto:
                esito.conflitti += 1
        if h.maturity is None:
            # La scadenza di un titolo e' scritta nel suo prospetto e non cambia:
            # se due emittenti la riportano diversa, il campo resta vuoto.
            valore, conflitto = _consenso([(v["provider"], v.get("maturity"))
                                           for v in voci])
            if valore:
                try:
                    h.maturity = date.fromisoformat(str(valore)[:10])
                except ValueError:
                    h.maturity = None
                if h.maturity is not None:
                    h.maturity_origin = DataOrigin.DERIVED
                    if h.coupon is None:
                        cedole = {v.get("coupon") for v in voci
                                  if v.get("maturity") == valore and v.get("coupon") is not None}
                        if len(cedole) == 1:
                            h.coupon = float(cedole.pop())
                            h._cedola_derivata = True
                    esito.scadenza_completata += 1
                    esito.peso_scadenza += h.weight
                    esito.fonti.update(v["provider"] for v in voci if v.get("maturity"))
            elif conflitto:
                esito.conflitti += 1
        if not h.rating:
            valore, _ = _consenso([(v["provider"], v.get("rating")) for v in voci])
            if valore:
                h.rating = valore
                h.rating_origin = DataOrigin.DERIVED
                esito.rating_completato += 1
                esito.peso_rating += h.weight
                esito.fonti.update(v["provider"] for v in voci if v.get("rating"))

    if esito.qualcosa_fatto:
        snap.warnings.append(esito.nota())
        log.info("%s: %s", snap.etf_isin, esito.nota())
    return esito
