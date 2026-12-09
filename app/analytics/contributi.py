"""Quali ETF formano un'azienda, un paese o un settore del portafoglio (dalla 1.6.0).

DEFINIZIONI (pesi come frazioni):

    w_i   = peso dell'ETF i nel portafoglio = importo_i / valore totale del portafoglio
    e_i,c = esposizione dell'ETF i alla categoria c = (somma dei pesi delle sue
            posizioni nella categoria) / 100, cioè la quota del FONDO nella categoria

    contributo dell'ETF i, in punti percentuali del portafoglio  = 100 x w_i x e_i,c
    esposizione complessiva alla categoria, in %                 = 100 x somma_i(w_i x e_i,c)
    quota della categoria attribuibile all'ETF i, in %           = 100 x (w_i x e_i,c)
                                                                    / somma_j(w_j x e_j,c)

PESO DI PORTAFOGLIO. L'importo di ogni ETF è quello della tabella Portafoglio:
l'importo scritto dall'utente (che il programma tratta come valore attuale
della posizione) oppure, se l'ETF è inserito in quote, quote x NAV ufficiale
convertito in euro con il cambio BCE. Il programma non conosce il costo
storico: se si scrive il prezzo pagato invece del valore attuale, i pesi
sono quelli dell'allocazione inserita.

DENOMINATORE. Il valore totale del portafoglio, compresi gli ETF che non si
possono scomporre: una percentuale non viene mai calcolata sul solo totale
conosciuto spacciandola per il totale reale. La parte non scomponibile è
dichiarata a fianco.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.i18n import N_

#: Righe di riconciliazione: completano le tabelle Paesi e Settori fino al
#: 100% del portafoglio. I nomi distinguono "non classificato" (dato assente
#: per una posizione), "non applicabile" (liquidita', derivati: un paese non
#: esiste) e "non disponibile" (ETF che non si possono scomporre).
RIGA_LIQUIDITA = N_("Liquidità e derivati (non applicabile)")
RIGA_NON_ELENCATA = N_("Quota non elencata nei file (somma pesi diversa da 100%)")
RIGA_NON_SCOMPONIBILE = N_("ETF non scomponibili (non disponibile)")
RIGA_OBBLIGAZIONARIA = N_("Parte obbligazionaria (scheda Obbligazioni)")
RIGHE_SPECIALI = (RIGA_LIQUIDITA, RIGA_NON_ELENCATA, RIGA_NON_SCOMPONIBILE,
                  RIGA_OBBLIGAZIONARIA)


def contributi_pp(pesi: dict[str, float], esposizioni: dict[str, float]
                  ) -> tuple[dict[str, float], float, dict[str, float | None]]:
    """Formule pure: (contributi in punti %, totale in %, quote relative in %).

    pesi: isin -> w_i (frazione); esposizioni: isin -> e_i,c (frazione, con segno).
    Un ETF senza esposizione nota alla categoria non compare. Se la somma dei
    contributi è zero la quota relativa non è definita (None), invece di
    dividere per zero o di inventare una ripartizione.
    """
    contributi = {i: 100.0 * pesi.get(i, 0.0) * e for i, e in esposizioni.items()
                  if i in pesi}
    totale = sum(contributi.values())
    if abs(totale) < 1e-15:
        quote: dict[str, float | None] = {i: None for i in contributi}
    else:
        quote = {i: 100.0 * c / totale for i, c in contributi.items()}
    return contributi, totale, quote


@dataclass
class RigaContributo:
    isin: str
    nome: str
    importo: float                  # importo dell'ETF nel portafoglio
    peso_portafoglio: float         # 100 x w_i
    peso_nella_categoria: float     # 100 x e_i,c (% del fondo, con segno)
    contributo_pp: float            # 100 x w_i x e_i,c
    quota_categoria: float | None   # % della categoria attribuibile all'ETF
    esposizione: float              # nella valuta del portafoglio
    fonte: str = ""
    data_dati: object | None = None
    qualita: str = ""
    tipo_composizione: str = ""


@dataclass
class ContributiCategoria:
    dimensione: str                 # "paesi" | "settori" | "aziende" | "speciale"
    etichetta: str                  # chiave canonica (es. "United States")
    etichetta_it: str
    righe: list[RigaContributo] = field(default_factory=list)
    totale_pp: float = 0.0          # 100 x somma(w_i x e_i,c)
    totale_esposizione: float = 0.0
    valore_portafoglio: float = 0.0
    #: quota del portafoglio NON scomposta (ETF esclusi o senza dati), in punti %
    non_scomponibile_pp: float = 0.0
    note: list[str] = field(default_factory=list)

    @property
    def somma_contributi_pp(self) -> float:
        return sum(r.contributo_pp for r in self.righe)


def _info_etf(res) -> dict:
    return {e.isin: e for e in getattr(res, "etfs", [])}


def _riga(res, isin: str, esposizione: float, info: dict, qualita: dict | None,
          totale_esposizione: float) -> RigaContributo:
    from app.analytics.composizione import DESCRIZIONI, tipo_composizione
    rep = info.get(isin)
    importo = rep.amount if rep is not None else 0.0
    tot = res.portfolio_value or 0.0
    w = importo / tot if tot else 0.0
    e = esposizione / importo if importo else 0.0
    quota = (100.0 * esposizione / totale_esposizione
             if abs(totale_esposizione) > 1e-12 else None)
    tipo = DESCRIZIONI[tipo_composizione(rep.basket_kind)].etichetta if rep is not None else ""
    return RigaContributo(
        isin=isin, nome=(rep.name if rep is not None and rep.name else isin), importo=importo,
        peso_portafoglio=100.0 * w, peso_nella_categoria=100.0 * e,
        contributo_pp=100.0 * esposizione / tot if tot else 0.0,
        quota_categoria=quota, esposizione=esposizione,
        fonte=(rep.source_url or rep.provider or "") if rep is not None else "",
        data_dati=rep.holdings_date if rep is not None else None,
        qualita=(qualita or {}).get(isin, ""), tipo_composizione=tipo)


def contributi_categoria(res, dimensione: str, etichetta: str, *,
                         qualita: dict[str, str] | None = None) -> ContributiCategoria:
    """Dettaglio per ETF di una voce delle schede Aziende, Paesi o Settori.

    Usa gli stessi numeri dell'aggregazione (nessun ricalcolo indipendente):
    la somma delle righe coincide con il valore della voce in tabella.
    qualita: isin -> etichetta della qualità dei dati (facoltativo).
    """
    from app.analytics.normalization import paese_it, settore_it
    per_etf: dict[str, float] = {}
    etichetta_it = etichetta
    if dimensione == "paesi":
        per_etf = dict(res.countries_by_etf.get(etichetta, {}))
        etichetta_it = paese_it(etichetta)
    elif dimensione == "settori":
        per_etf = dict(res.sectors_by_etf.get(etichetta, {}))
        etichetta_it = settore_it(etichetta)
    elif dimensione == "aziende":
        azienda = next((c for c in res.companies if c.name == etichetta
                        or str(c.key) == etichetta), None)
        if azienda is not None:
            for x in azienda.contributions:
                per_etf[x.etf_isin] = per_etf.get(x.etf_isin, 0.0) + x.exposure
            etichetta_it = azienda.name
    elif dimensione == "speciale":
        if etichetta == RIGA_LIQUIDITA:
            per_etf = dict(res.non_security_by_etf)
        elif etichetta == RIGA_NON_ELENCATA:
            per_etf = dict(res.unlisted_by_etf)
        elif etichetta == RIGA_NON_SCOMPONIBILE:
            per_etf = dict(res.excluded_equity_by_etf)
        elif etichetta == RIGA_OBBLIGAZIONARIA:
            per_etf = dict(getattr(res, "bond_by_etf", {}))
    else:
        raise ValueError(N_("Dimensione sconosciuta: {dimensione}").format(dimensione=dimensione))
    return da_mappa(res, dimensione, etichetta, etichetta_it, per_etf, qualita=qualita)


def da_mappa(res, dimensione: str, etichetta: str, etichetta_it: str,
             per_etf: dict[str, float], *, qualita: dict[str, str] | None = None
             ) -> ContributiCategoria:
    """Contributi di una voce a partire da isin -> esposizione (stesse formule)."""
    info = _info_etf(res)
    tot = res.portfolio_value or 0.0
    totale = sum(per_etf.values())
    out = ContributiCategoria(dimensione=dimensione, etichetta=etichetta,
                              etichetta_it=etichetta_it, totale_esposizione=totale,
                              valore_portafoglio=tot,
                              totale_pp=100.0 * totale / tot if tot else 0.0,
                              non_scomponibile_pp=(100.0 * res.excluded_equity_value / tot
                                                   if tot else 0.0))
    out.righe = sorted((_riga(res, i, v, info, qualita, totale) for i, v in per_etf.items()),
                       key=lambda r: -abs(r.contributo_pp))
    if tot <= 0:
        out.note.append(N_("Valore del portafoglio nullo: percentuali non calcolabili."))
    if any(r.contributo_pp < 0 for r in out.righe) and any(r.contributo_pp > 0
                                                         for r in out.righe):
        out.note.append(N_("Ci sono contributi di segno opposto (posizioni corte o derivati): "
                           "le quote relative possono superare il 100% o essere negative."))
    if abs(totale) < 1e-12 and out.righe:
        out.note.append(N_("La somma dei contributi è zero: la quota relativa non è definita."))
    if out.non_scomponibile_pp > 0.005 and dimensione in ("paesi", "settori", "aziende"):
        from app.utils.formato import percentuale
        out.note.append(N_(
            "Il {quota} del portafoglio è in ETF che non si possono "
            "scomporre (sintetici, ibridi o senza dati): la loro esposizione a questa voce non "
            "è nota e NON è inclusa. Il totale reale può quindi essere diverso.").format(
                quota=percentuale(out.non_scomponibile_pp, 2)))
    return out


def righe_riconciliazione(res) -> list[tuple[str, float]]:
    """Righe che portano le tabelle Paesi/Settori al 100% del portafoglio.

    [(etichetta, esposizione)] solo per le voci diverse da zero. Insieme alle
    voci per paese (o settore), "Non classificato" compreso, sommano al valore
    totale del portafoglio (verificato nei test).
    """
    out = []
    liq = sum(res.non_security_by_etf.values())
    if abs(liq) > 1e-9:
        out.append((RIGA_LIQUIDITA, liq))
    non_el = sum(getattr(res, "unlisted_by_etf", {}).values())
    if abs(non_el) > 1e-6:
        out.append((RIGA_NON_ELENCATA, non_el))
    esc = res.excluded_equity_value
    if esc > 1e-9:
        out.append((RIGA_NON_SCOMPONIBILE, esc))
    obb = getattr(res, "bond_value", 0.0) or 0.0
    if obb > 1e-9:
        out.append((RIGA_OBBLIGAZIONARIA, obb))
    return out
