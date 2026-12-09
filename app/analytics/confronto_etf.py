"""Confronto affiancato fra ETF del portafoglio (dalla 1.6.0).

Per ogni ETF scelto: identità, replica (con la fonte), natura del dato,
date, fonte, copertura, concentrazione; poi paesi e settori in colonne
affiancate (percentuali DEL FONDO, non del portafoglio) e la sovrapposizione
fra ogni coppia (vedi analytics.sovrapposizione per la formula).

Il confronto dice quando non è omogeneo: date diverse, basi diverse (un ETF
fisico accanto al paniere sostitutivo di uno sintetico), composizioni
parziali. Non converte né completa nulla.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations

from app.i18n import N_


@dataclass
class ColonnaETF:
    isin: str
    nome: str
    confrontabile: bool                 # composizione usata come esposizione economica
    motivo: str = ""


@dataclass
class Confronto:
    etf: list[ColonnaETF] = field(default_factory=list)
    #: (voce, [testo per ETF])
    generali: list[tuple[str, list[str]]] = field(default_factory=list)
    #: (etichetta, [percentuale del fondo o None per ETF])
    paesi: list[tuple[str, list[float | None]]] = field(default_factory=list)
    settori: list[tuple[str, list[float | None]]] = field(default_factory=list)
    sovrapposizioni: list = field(default_factory=list)   # Sovrapposizione
    note: list[str] = field(default_factory=list)


def _matrice(per_etf: list[list], confrontabili: list[bool]) -> list[tuple[str, list]]:
    etichette: dict[str, float] = {}
    mappe = []
    for voci, ok in zip(per_etf, confrontabili):
        m = {v.etichetta: v.peso for v in voci} if ok else {}
        mappe.append(m)
        for k, p in m.items():
            etichette[k] = max(etichette.get(k, 0.0), p)
    in_fondo = ("Non classificato", "Obbligazioni (settore non applicabile)")
    ordine = sorted(etichette, key=lambda k: (k in in_fondo, -etichette[k]))
    return [(k, [m.get(k) if ok else None for m, ok in zip(mappe, confrontabili)])
            for k in ordine]


def confronta(isins: list[str], schede: dict, res=None) -> Confronto:
    from app.analytics.concentrazione import del_fondo
    from app.utils.formato import data, data_ora, numero, percentuale
    c = Confronto()
    righe: dict[str, list[str]] = {}
    voci = (N_("Emittente"), N_("Tipo"), N_("Replica"), N_("Fonte della replica"),
            N_("Composizione mostrata"), N_("Disponibilità"), N_("Qualità dei dati"),
            N_("Data delle posizioni"), N_("Acquisita il"), N_("Ultima verifica online"),
            N_("Righe del file"), N_("Somma dei pesi"), N_("Prime 5 posizioni"),
            N_("Prime 10 posizioni"), N_("Primo paese"), N_("Primo settore"),
            N_("Benchmark"), N_("Fonte"))
    for v in voci:
        righe[v] = []
    date_posizioni = set()
    for isin in isins:
        s = schede[isin]
        ok = bool(s.composizione_mostrata)
        motivo = "" if ok else (s.motivo_non_mostrata or N_("composizione non disponibile"))
        c.etf.append(ColonnaETF(isin, s.nome, ok, motivo))
        conc = del_fondo(s) if ok else None
        from app.analytics.composizione import DESCRIZIONI
        tipo = DESCRIZIONI[s.tipo_composizione].etichetta if s.tipo_composizione else "-"
        primo_paese = next((v for v in s.paesi if v.etichetta != "Non classificato"), None)
        primo_settore = next((v for v in s.settori if v.etichetta not in (
            "Non classificato", "Obbligazioni (settore non applicabile)")), None)
        valori = {
            "Emittente": s.emittente,
            "Tipo": s.classe.classe.etichetta,
            "Replica": s.replica.etichetta if s.replica else N_("Non determinata"),
            "Fonte della replica": s.replica.fonte if s.replica else "-",
            "Composizione mostrata": tipo,
            "Disponibilità": _etichetta_disp(s.disponibilita),
            "Qualità dei dati": s.qualita.etichetta if s.qualita else "-",
            "Data delle posizioni": data(s.data_posizioni) if s.data_posizioni
            else N_("non dichiarata"),
            "Acquisita il": data_ora(s.data_download) if s.data_download
            else "-",
            "Ultima verifica online": data_ora(s.ultimo_controllo)
            if s.ultimo_controllo else N_("mai"),
            "Righe del file": numero(s.n_posizioni, 0) if s.n_posizioni else "0",
            "Somma dei pesi": percentuale(s.somma_pesi, 2) if s.n_posizioni else "-",
            "Prime 5 posizioni": percentuale(conc["aziende"].quote_prime[5], 1) if conc else "-",
            "Prime 10 posizioni": percentuale(conc["aziende"].quote_prime[10], 1) if conc
            else "-",
            "Primo paese": (f"{primo_paese.etichetta} {percentuale(primo_paese.peso, 1)}"
                            if ok and primo_paese else "-"),
            "Primo settore": (f"{primo_settore.etichetta} {percentuale(primo_settore.peso, 1)}"
                              if ok and primo_settore else "-"),
            "Benchmark": s.benchmark or "-",
            "Fonte": s.fonte_url or "-",
        }
        for v in voci:
            righe[v].append(str(valori[v]))
        if ok and s.data_posizioni:
            date_posizioni.add(s.data_posizioni)
    c.generali = [(v, righe[v]) for v in voci]
    confrontabili = [col.confrontabile for col in c.etf]
    c.paesi = _matrice([schede[i].paesi for i in isins], confrontabili)
    c.settori = _matrice([schede[i].settori for i in isins], confrontabili)
    if res is not None:
        from app.analytics.sovrapposizione import (
            SOGLIA_COPERTURA, Sovrapposizione, pesi_per_etf, sovrapposizione_pesi,
        )
        pesi, nomi = pesi_per_etf(res)
        for a, b in combinations(isins, 2):
            if a not in pesi or b not in pesi:
                continue
            q, n, a_in_b, b_in_a = sovrapposizione_pesi(pesi[a], pesi[b])
            cop_a = sum(v for v in pesi[a].values() if v > 0)
            cop_b = sum(v for v in pesi[b].values() if v > 0)
            s = Sovrapposizione(a, nomi.get(a, a), b, nomi.get(b, b), q, n, a_in_b, b_in_a,
                                cop_a, cop_b, parziale=min(cop_a, cop_b) < SOGLIA_COPERTURA)
            c.sovrapposizioni.append(s)
    if not all(confrontabili):
        esclusi = [col.isin for col in c.etf if not col.confrontabile]
        c.note.append(N_("Senza composizione economica (non confrontati per paesi, settori e "
                         "sovrapposizione): {isin}. Basi diverse non si confrontano.").format(
                             isin=", ".join(esclusi)))
    if len(date_posizioni) > 1:
        c.note.append(N_("Le composizioni hanno date diverse ({date}): parte delle differenze "
                         "può dipendere dalla data.").format(
                             date=", ".join(data(d) for d in sorted(date_posizioni))))
    parziali = [col.isin for col, i in zip(c.etf, isins)
                if col.confrontabile and _etichetta_disp(schede[i].disponibilita)
                != "Composizione completa"]
    if parziali:
        c.note.append(N_("Composizione parziale per {isin}: le percentuali sono quelle "
                         "pubblicate, non riportate a 100%.").format(isin=", ".join(parziali)))
    return c


def _etichetta_disp(d) -> str:
    from app.analytics.composizione import ETICHETTE_DISPONIBILITA
    return ETICHETTE_DISPONIBILITA.get(d, "-") if d is not None else "-"
