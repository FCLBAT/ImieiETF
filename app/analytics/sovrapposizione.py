"""Sovrapposizione fra ETF (dalla 1.6.0; formula invariata dalla 1.3.0).

FORMULA. Per due ETF A e B, con w_A,k e w_B,k = peso (% del fondo) della
società k nelle posizioni di ciascuno:

    sovrapposizione(A, B) = somma su k di min(w_A,k , w_B,k)        [0..100]

0% = nessuna società in comune; 100% = stesse società con gli stessi pesi.
Si riportano anche le due quote "direzionali":

    quota di A presente in B = somma dei w_A,k sulle società comuni
    quota di B presente in A = somma dei w_B,k sulle società comuni

BASE. Solo ETF di cui il programma usa i titoli detenuti come esposizione
economica (replica fisica, file completo). Le società sono quelle consolidate
(share class unite), così Alphabet A in un ETF e Alphabet C nell'altro sono
la stessa società. Pesi negativi (posizioni corte) non contano come
sovrapposizione.

QUANDO IL CONFRONTO È PARZIALE. Se la somma dei pesi delle società di un ETF
è sotto il 95% (liquidità, titoli senza società riconosciuta, file
incompleto) la sovrapposizione è segnata "parziale": è calcolata solo sulla
parte nota. Un ETF escluso dalle aggregazioni (sintetico, ibrido, senza dati)
non viene confrontato e lo si dice: confrontare un paniere sostitutivo con un
portafoglio reale non misura nulla.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations

from app.i18n import N_

SOGLIA_COPERTURA = 95.0


def sovrapposizione_pesi(pa: dict, pb: dict) -> tuple[float, int, float, float]:
    """(sovrapposizione %, società comuni, quota di A in B, quota di B in A)."""
    comuni = [k for k in pa if k in pb and pa[k] > 0 and pb[k] > 0]
    quota = sum(min(pa[k], pb[k]) for k in comuni)
    return (quota, len(comuni), sum(pa[k] for k in comuni), sum(pb[k] for k in comuni))


@dataclass
class Sovrapposizione:
    etf_a: str
    nome_a: str
    etf_b: str
    nome_b: str
    quota: float                    # somma dei pesi minimi, % 0..100
    societa_comuni: int
    quota_a_in_b: float = 0.0
    quota_b_in_a: float = 0.0
    copertura_a: float = 0.0        # somma dei pesi delle societa' di A
    copertura_b: float = 0.0
    parziale: bool = False
    note: list[str] = field(default_factory=list)


@dataclass
class EsitoSovrapposizioni:
    coppie: list[Sovrapposizione] = field(default_factory=list)
    #: isin -> motivo per cui l'ETF non e' stato confrontato
    esclusi: dict[str, str] = field(default_factory=dict)
    nomi: dict[str, str] = field(default_factory=dict)

    def matrice(self) -> tuple[list[str], dict[tuple[str, str], float]]:
        isin = sorted({s.etf_a for s in self.coppie} | {s.etf_b for s in self.coppie}
                      | set(self.nomi) - set(self.esclusi))
        valori: dict[tuple[str, str], float] = {}
        for s in self.coppie:
            valori[(s.etf_a, s.etf_b)] = valori[(s.etf_b, s.etf_a)] = s.quota
        return isin, valori


def pesi_per_etf(res) -> tuple[dict[str, dict], dict[str, str]]:
    """isin -> {chiave società: peso % del fondo}, e i nomi degli ETF."""
    pesi: dict[str, dict] = {}
    nomi: dict[str, str] = {}
    for c in res.companies:
        for x in c.contributions:
            d = pesi.setdefault(x.etf_isin, {})
            d[c.key] = d.get(c.key, 0.0) + x.weight_in_etf
            nomi.setdefault(x.etf_isin, x.etf_name or x.etf_isin)
    for e in res.etfs:
        if e.name:
            nomi[e.isin] = e.name
    return pesi, nomi


def calcola(res) -> EsitoSovrapposizioni:
    """Tutte le coppie di ETF scomposti, dalla più sovrapposta."""
    pesi, nomi = pesi_per_etf(res)
    esito = EsitoSovrapposizioni(nomi=dict(nomi))
    for e in res.etfs:
        if e.isin not in pesi:
            if not e.lookthrough_reliable:
                esito.esclusi[e.isin] = N_("non confrontabile: la composizione pubblicata non è "
                                           "l'esposizione economica del fondo o non è "
                                           "disponibile")
            elif getattr(e, "classe", "") in ("obbligazionario", "monetario"):
                esito.esclusi[e.isin] = N_("ETF obbligazionario: la sovrapposizione è per "
                                           "società")
            else:
                esito.esclusi[e.isin] = N_("nessuna società riconosciuta nelle posizioni")
    for a, b in combinations(sorted(pesi), 2):
        quota, n, a_in_b, b_in_a = sovrapposizione_pesi(pesi[a], pesi[b])
        cop_a = sum(v for v in pesi[a].values() if v > 0)
        cop_b = sum(v for v in pesi[b].values() if v > 0)
        s = Sovrapposizione(a, nomi.get(a, a), b, nomi.get(b, b), quota, n, a_in_b, b_in_a,
                            cop_a, cop_b)
        if cop_a < SOGLIA_COPERTURA or cop_b < SOGLIA_COPERTURA:
            s.parziale = True
            s.note.append(N_("Calcolata sulla parte nota: società riconosciute {quota_a} di "
                             "{isin_a} e {quota_b} di {isin_b}.").format(
                                 quota_a=f"{cop_a:.1f}%", isin_a=a,
                                 quota_b=f"{cop_b:.1f}%", isin_b=b))
        esito.coppie.append(s)
    esito.coppie.sort(key=lambda s: -s.quota)
    return esito
