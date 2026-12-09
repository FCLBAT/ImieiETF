"""Simulatore: che cosa cambierebbe aggiungendo, togliendo o modificando ETF (dalla 1.5.0).

Si confrontano due analisi complete fatte con lo STESSO motore e gli STESSI
dati ufficiali: quella del portafoglio attuale e quella del portafoglio
ipotetico. Nulla viene stimato: un ETF di cui non si trovano i dati entra
nell'importo ma non nelle esposizioni, e la simulazione lo dice.

Per ogni ETF NUOVO si calcola anche la SOVRAPPOSIZIONE con la parte azionaria
attuale: la somma, azienda per azienda, del minore fra il peso dell'azienda
nel nuovo ETF e il suo peso nel portafoglio di oggi. 100% = il nuovo ETF
ricompra esattamente ciò che hai già; 0% = nessuna azienda in comune.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.i18n import N_


@dataclass
class Confronto2:
    etichetta: str
    prima: float | None   # % (o euro, secondo la tabella); None = non noto
    dopo: float | None

    @property
    def differenza(self) -> float | None:
        if self.prima is None or self.dopo is None:
            return None
        return self.dopo - self.prima


@dataclass
class VoceETFSimulata:
    isin: str
    nome: str
    importo_prima: float
    importo_dopo: float
    stato: str = ""               # "nuovo", "tolto", "modificato", ""


@dataclass
class Sovrapposizione:
    isin: str
    nome: str
    percentuale: float            # 0..100: somma dei pesi minori (sovrapposizione dei pesi)
    aziende_in_comune: int
    #: quota del nuovo ETF (sua parte azionaria) investita in aziende gia' possedute
    quota_gia_posseduta: float = 0.0
    principali: list[tuple[str, float, float]] = field(default_factory=list)  # nome, %nuovo, %ptf


@dataclass
class Simulazione:
    totale_prima: float
    totale_dopo: float
    etf: list[VoceETFSimulata] = field(default_factory=list)
    parti: list[Confronto2] = field(default_factory=list)
    aree: list[Confronto2] = field(default_factory=list)
    paesi: list[Confronto2] = field(default_factory=list)
    settori: list[Confronto2] = field(default_factory=list)
    aziende: list[Confronto2] = field(default_factory=list)
    concentrazione: list[Confronto2] = field(default_factory=list)
    costi: list[Confronto2] = field(default_factory=list)       # TER %, euro/anno
    sovrapposizioni: list[Sovrapposizione] = field(default_factory=list)
    problemi: list[tuple[str, str]] = field(default_factory=list)
    copertura_prima: float = 0.0
    copertura_dopo: float = 0.0
    #: dalla 1.8.0: ETF nuovi non scaricati perché la simulazione è stata
    #: interrotta (contano nell'importo, non nelle esposizioni)
    non_scaricati: list[str] = field(default_factory=list)

    @property
    def interrotta(self) -> bool:
        return bool(self.non_scaricati)


def _pct(x: float, base: float) -> float:
    return 100.0 * x / base if base else 0.0


def _confronta_voci(prima: dict[str, float], dopo: dict[str, float], n: int,
                    escludi_zero: bool = True) -> list[Confronto2]:
    chiavi = set(prima) | set(dopo)
    out = [Confronto2(k, prima.get(k, 0.0), dopo.get(k, 0.0)) for k in chiavi]
    if escludi_zero:
        out = [c for c in out if c.prima > 0.005 or c.dopo > 0.005]
    out.sort(key=lambda c: -max(c.prima, c.dopo))
    return out[:n]


def _aziende(res) -> dict[str, tuple[str, float]]:
    base = res.equity_base
    return {f"{c.key[0]}|{c.key[1]}": (c.name, _pct(c.exposure, base)) for c in res.companies}


def sovrapposizione(res_nuovo, res_attuale, isin: str, nome: str) -> Sovrapposizione:
    nuovo = _aziende(res_nuovo)
    attuale = _aziende(res_attuale)
    comuni = set(nuovo) & set(attuale)
    righe = sorted(((nuovo[k][0], nuovo[k][1], attuale[k][1]) for k in comuni),
                   key=lambda r: -min(r[1], r[2]))
    return Sovrapposizione(isin=isin, nome=nome,
                           percentuale=sum(min(a, b) for _, a, b in righe),
                           aziende_in_comune=len(comuni), principali=righe[:10],
                           quota_gia_posseduta=sum(a for _, a, _b in righe))


def confronta_simulazione(prima, dopo, ptf_prima, ptf_dopo, *, costi_prima=None,
                          costi_dopo=None, snapshots=None, problemi=None,
                          dichiarate=None) -> Simulazione:
    from app.analytics.aree import AREE, raggruppa
    from app.analytics.normalization import paese_it, settore_it
    sim = Simulazione(totale_prima=prima.portfolio_value, totale_dopo=dopo.portfolio_value,
                      problemi=list(problemi or []))
    nomi = {e.isin: e.name for e in list(prima.etfs) + list(dopo.etfs)}
    imp_prima = {p.isin.upper(): p.amount for p in ptf_prima.positions}
    imp_dopo = {p.isin.upper(): p.amount for p in ptf_dopo.positions}
    for isin in list(dict.fromkeys(list(imp_prima) + list(imp_dopo))):
        a, b = imp_prima.get(isin, 0.0), imp_dopo.get(isin, 0.0)
        stato = (N_("nuovo") if a == 0 and b > 0 else N_("tolto") if b == 0 and a > 0
                 else N_("modificato") if abs(a - b) > 0.005 else "")
        sim.etf.append(VoceETFSimulata(isin, nomi.get(isin, isin), a, b, stato))
    # parti
    sim.parti = [
        Confronto2(N_("Parte azionaria"), _pct(prima.equity_value if prima.bond_value else
                                           prima.portfolio_value, prima.portfolio_value),
                   _pct(dopo.equity_value if dopo.bond_value else dopo.portfolio_value,
                        dopo.portfolio_value)),
        Confronto2(N_("Parte obbligazionaria"), _pct(prima.bond_value, prima.portfolio_value),
                   _pct(dopo.bond_value, dopo.portfolio_value)),
    ]
    # aree, paesi, settori (sulla parte azionaria)
    ap = {v.etichetta: v.pct_di(prima.equity_base)
          for v in raggruppa([(b.label, b.exposure) for b in prima.countries])}
    ad = {v.etichetta: v.pct_di(dopo.equity_base)
          for v in raggruppa([(b.label, b.exposure) for b in dopo.countries])}
    ordine = {a: i for i, a in enumerate(AREE)}
    sim.aree = sorted(_confronta_voci(ap, ad, 20), key=lambda c: ordine.get(c.etichetta, 99))
    sim.paesi = [Confronto2(paese_it(c.etichetta), c.prima, c.dopo) for c in _confronta_voci(
        {b.label: _pct(b.exposure, prima.equity_base) for b in prima.countries},
        {b.label: _pct(b.exposure, dopo.equity_base) for b in dopo.countries}, 12)]
    sim.settori = [Confronto2(settore_it(c.etichetta), c.prima, c.dopo) for c in _confronta_voci(
        {b.label: _pct(b.exposure, prima.equity_base) for b in prima.sectors},
        {b.label: _pct(b.exposure, dopo.equity_base) for b in dopo.sectors}, 12)]
    azp, azd = _aziende(prima), _aziende(dopo)
    nomi_az = {k: v[0] for k, v in {**azp, **azd}.items()}
    sim.aziende = [Confronto2(nomi_az.get(c.etichetta, c.etichetta), c.prima, c.dopo)
                   for c in _confronta_voci({k: v[1] for k, v in azp.items()},
                                            {k: v[1] for k, v in azd.items()}, 15)]
    for n in (10, 50):
        sim.concentrazione.append(Confronto2(
            N_("Peso delle prime {n} aziende").format(n=n),
            sum(sorted((v[1] for v in azp.values()), reverse=True)[:n]),
            sum(sorted((v[1] for v in azd.values()), reverse=True)[:n])))
    sim.concentrazione.append(Confronto2(N_("Numero di aziende"), float(len(azp)), float(len(azd))))
    sim.copertura_prima = _pct(prima.analysed_value, prima.portfolio_value)
    sim.copertura_dopo = _pct(dopo.analysed_value, dopo.portfolio_value)
    # costi
    if costi_prima is not None and costi_dopo is not None:
        # Dalla 1.7.0 un TER medio sconosciuto resta None ("n.d." nella finestra):
        # prima diventava 0,000%, cioe' un costo zero che nessuno ha dichiarato.
        sim.costi = [
            Confronto2(N_("TER medio ponderato (%)"), costi_prima.ter_medio, costi_dopo.ter_medio),
            Confronto2(N_("Costo annuo calcolato dal TER (EUR)"), costi_prima.costo_annuo,
                       costi_dopo.costo_annuo),
            Confronto2(N_("Parte con TER noto (%)"), costi_prima.copertura, costi_dopo.copertura),
        ]
    # sovrapposizione degli ETF nuovi con la parte azionaria attuale
    if snapshots:
        from app.analytics.aggregation import analyse
        from app.models.core import Portfolio, PortfolioPosition
        for v in sim.etf:
            if v.stato != "nuovo" or v.isin not in snapshots or not prima.companies:
                continue
            solo = analyse(Portfolio(positions=[PortfolioPosition(v.isin, 100.0)]),
                           {v.isin: snapshots[v.isin]}, {},
                           dichiarate={v.isin: (dichiarate or {}).get(v.isin)})
            if solo.companies:
                sim.sovrapposizioni.append(sovrapposizione(solo, prima, v.isin, v.nome))
    return sim
