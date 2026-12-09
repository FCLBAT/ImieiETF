"""Cosa è cambiato fra due aggiornamenti (dalla 1.5.0).

Due confronti, tutti e due fatti solo con dati già scaricati:

  * DENTRO OGNI ETF: quando l'emittente pubblica una composizione con una
    data nuova, prima di cancellare quella superata il programma confronta
    le due (vedi Store.save_snapshot) e conserva il riepilogo: titoli
    entrati e usciti, chi entra o esce dai primi 10, le variazioni di peso
    più grandi, la rotazione complessiva.
  * NEL PORTAFOGLIO: dopo ogni analisi si conserva una "fotografia" del
    giorno, fatta solo di PERCENTUALI (nessun importo in euro): peso degli
    ETF, parte azionaria e obbligazionaria, prime aziende, paesi e settori.
    Si confronta l'ultima fotografia con quella del giorno precedente più
    recente. I cambiamenti possono venire dagli emittenti (composizione
    nuova) o dall'utente (importi cambiati, ETF aggiunti o tolti): la scheda
    mostra entrambe le cose, separate.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime

from app.i18n import N_

N_PRIMI = 10


# ======================================================== dentro un ETF
@dataclass
class MovimentoTitolo:
    nome: str
    chiave: str
    peso_prima: float               # % del fondo (0 se non c'era)
    peso_dopo: float

    @property
    def differenza(self) -> float:
        return self.peso_dopo - self.peso_prima


@dataclass
class VariazioneETF:
    isin: str
    data_prima: date | None
    data_dopo: date | None
    n_prima: int
    n_dopo: int
    entrati: int = 0                 # titoli presenti solo nella nuova composizione
    usciti: int = 0
    entrate_primi: list[MovimentoTitolo] = field(default_factory=list)
    uscite_primi: list[MovimentoTitolo] = field(default_factory=list)
    maggiori: list[MovimentoTitolo] = field(default_factory=list)
    rotazione: float = 0.0           # meta' della somma delle variazioni assolute (%)
    calcolato_il: datetime | None = None

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("data_prima", "data_dopo", "calcolato_il"):
            v = getattr(self, k)
            d[k] = v.isoformat() if v else None
        return d

    @staticmethod
    def from_dict(d: dict) -> "VariazioneETF | None":
        if not isinstance(d, dict) or not d.get("isin"):
            return None

        def mov(lista):
            out = []
            for m in lista or []:
                try:
                    out.append(MovimentoTitolo(str(m["nome"]), str(m["chiave"]),
                                               float(m["peso_prima"]), float(m["peso_dopo"])))
                except (KeyError, TypeError, ValueError):
                    continue
            return out

        def dd(v):
            try:
                return date.fromisoformat(str(v)[:10]) if v else None
            except ValueError:
                return None

        try:
            calcolato = datetime.fromisoformat(d["calcolato_il"]) if d.get("calcolato_il") else None
        except ValueError:
            calcolato = None
        try:
            return VariazioneETF(
                isin=str(d["isin"]), data_prima=dd(d.get("data_prima")),
                data_dopo=dd(d.get("data_dopo")), n_prima=int(d.get("n_prima") or 0),
                n_dopo=int(d.get("n_dopo") or 0), entrati=int(d.get("entrati") or 0),
                usciti=int(d.get("usciti") or 0), entrate_primi=mov(d.get("entrate_primi")),
                uscite_primi=mov(d.get("uscite_primi")), maggiori=mov(d.get("maggiori")),
                rotazione=float(d.get("rotazione") or 0.0), calcolato_il=calcolato)
        except (TypeError, ValueError):
            return None


_SPAZI = re.compile(r"[^A-Z0-9]+")


def _chiave_titolo(h) -> str | None:
    """Stessa riga nelle due composizioni: ISIN, poi SEDOL, poi ticker, poi nome."""
    if getattr(h, "security_isin", None):
        return "I:" + h.security_isin.upper()
    if getattr(h, "sedol", None):
        return "S:" + h.sedol.upper()
    if getattr(h, "ticker", None) and str(h.ticker).strip() not in ("-", ""):
        return "T:" + str(h.ticker).upper().strip()
    nome = _SPAZI.sub(" ", str(getattr(h, "name", "") or "").upper()).strip()
    return "N:" + nome if nome else None


def _pesi(snap) -> tuple[dict[str, float], dict[str, str]]:
    pesi: dict[str, float] = {}
    nomi: dict[str, str] = {}
    for h in snap.holdings:
        if not h.is_security():
            continue                       # cassa e derivati non sono "titoli"
        k = _chiave_titolo(h)
        if k is None:
            continue
        pesi[k] = pesi.get(k, 0.0) + float(h.weight or 0.0)
        nomi.setdefault(k, h.name or k[2:])
    return pesi, nomi


def confronta_composizioni(prima, dopo, n_primi: int = N_PRIMI,
                           n_maggiori: int = 10) -> VariazioneETF | None:
    """Confronto fra la composizione precedente e quella nuova dello stesso ETF."""
    if prima is None or dopo is None or not prima.holdings or not dopo.holdings:
        return None
    pp, np_ = _pesi(prima)
    pd, nd = _pesi(dopo)
    if not pp or not pd:
        return None
    nomi = {**np_, **nd}
    primi_prima = {k for k, _ in sorted(pp.items(), key=lambda kv: -kv[1])[:n_primi]}
    primi_dopo = {k for k, _ in sorted(pd.items(), key=lambda kv: -kv[1])[:n_primi]}
    v = VariazioneETF(isin=dopo.etf_isin, data_prima=prima.holdings_date,
                      data_dopo=dopo.holdings_date, n_prima=len(pp), n_dopo=len(pd),
                      entrati=len(set(pd) - set(pp)), usciti=len(set(pp) - set(pd)),
                      calcolato_il=datetime.now())

    def mov(k):
        return MovimentoTitolo(nomi.get(k, k), k, round(pp.get(k, 0.0), 6), round(pd.get(k, 0.0), 6))

    v.entrate_primi = sorted((mov(k) for k in primi_dopo - primi_prima),
                             key=lambda m: -m.peso_dopo)
    v.uscite_primi = sorted((mov(k) for k in primi_prima - primi_dopo),
                            key=lambda m: -m.peso_prima)
    tutte = [mov(k) for k in set(pp) | set(pd)]
    v.rotazione = sum(abs(m.differenza) for m in tutte) / 2.0
    v.maggiori = sorted((m for m in tutte if abs(m.differenza) > 1e-9),
                        key=lambda m: -abs(m.differenza))[:n_maggiori]
    return v


# ======================================================= nel portafoglio
def fotografia(result, portfolio, *, giorno: date | None = None, n_aziende: int = 40) -> dict:
    """Riepilogo del giorno in sole percentuali (nessun importo)."""
    totale = float(getattr(result, "portfolio_value", 0.0) or 0.0)
    base_az = float(result.equity_base or 0.0) if result is not None else 0.0

    def pct(x, base):
        return round(100.0 * x / base, 4) if base else 0.0

    etf = {p.isin.upper(): pct(p.amount, totale) for p in portfolio.positions}
    date_pos = {e.isin.upper(): e.holdings_date.isoformat()
                for e in (result.etfs if result is not None else []) if e.holdings_date}
    nomi_etf = {e.isin.upper(): e.name for e in (result.etfs if result is not None else [])}
    aziende = [[f"{c.key[0]}|{c.key[1]}", c.name, pct(c.exposure, base_az)]
               for c in (result.companies[:n_aziende] if result is not None else [])]
    paesi = {b.label: pct(b.exposure, base_az) for b in (result.countries if result else [])}
    settori = {b.label: pct(b.exposure, base_az) for b in (result.sectors if result else [])}
    return {"versione": 1, "giorno": (giorno or date.today()).isoformat(),
            "salvato_il": datetime.now().isoformat(timespec="seconds"),
            "etf": etf, "nomi_etf": nomi_etf, "date_posizioni": date_pos,
            "azioni_pct": pct(getattr(result, "equity_value", 0.0) or 0.0, totale),
            "obbligazioni_pct": pct(getattr(result, "bond_value", 0.0) or 0.0, totale),
            "aziende": aziende, "paesi": paesi, "settori": settori}


@dataclass
class Differenza:
    etichetta: str
    prima: float
    dopo: float

    @property
    def diff(self) -> float:
        return self.dopo - self.prima


@dataclass
class VariazionePortafoglio:
    giorno_prima: str
    giorno_dopo: str
    etf_aggiunti: list[str] = field(default_factory=list)
    etf_tolti: list[str] = field(default_factory=list)
    pesi_etf: list[Differenza] = field(default_factory=list)       # solo cambiati
    dati_nuovi: list[tuple[str, str | None, str | None]] = field(default_factory=list)
    parti: list[Differenza] = field(default_factory=list)          # azioni / obbligazioni
    entrate_primi: list[Differenza] = field(default_factory=list)  # aziende nei primi 10
    uscite_primi: list[Differenza] = field(default_factory=list)
    aziende: list[Differenza] = field(default_factory=list)        # maggiori variazioni
    paesi: list[Differenza] = field(default_factory=list)
    settori: list[Differenza] = field(default_factory=list)

    @property
    def portafoglio_cambiato(self) -> bool:
        return bool(self.etf_aggiunti or self.etf_tolti or self.pesi_etf)


def _diff_dict(prima: dict, dopo: dict, soglia: float, n: int) -> list[Differenza]:
    out = [Differenza(k, float(prima.get(k, 0.0)), float(dopo.get(k, 0.0)))
           for k in set(prima) | set(dopo)]
    out = [d for d in out if abs(d.diff) >= soglia]
    return sorted(out, key=lambda d: -abs(d.diff))[:n]


def confronta_fotografie(prima: dict, dopo: dict, *, soglia: float = 0.01,
                         n: int = 12) -> VariazionePortafoglio:
    v = VariazionePortafoglio(giorno_prima=prima.get("giorno", "?"),
                              giorno_dopo=dopo.get("giorno", "?"))
    ep, ed = prima.get("etf") or {}, dopo.get("etf") or {}
    nomi = {**(prima.get("nomi_etf") or {}), **(dopo.get("nomi_etf") or {})}
    v.etf_aggiunti = sorted(set(ed) - set(ep))
    v.etf_tolti = sorted(set(ep) - set(ed))
    v.pesi_etf = [Differenza(nomi.get(k, k), d.prima, d.dopo)
                  for d in _diff_dict(ep, ed, 0.05, 50) for k in [d.etichetta]]
    dp, dd = prima.get("date_posizioni") or {}, dopo.get("date_posizioni") or {}
    v.dati_nuovi = sorted((nomi.get(k, k), dp.get(k), dd.get(k)) for k in dd
                          if k in ep and dd.get(k) != dp.get(k))
    for chiave, nome in (("azioni_pct", N_("Parte azionaria")),
                         ("obbligazioni_pct", N_("Parte obbligazionaria"))):
        a, b = float(prima.get(chiave) or 0.0), float(dopo.get(chiave) or 0.0)
        if abs(b - a) >= soglia:
            v.parti.append(Differenza(nome, a, b))
    ap = {r[0]: (r[1], float(r[2])) for r in prima.get("aziende") or [] if len(r) >= 3}
    ad = {r[0]: (r[1], float(r[2])) for r in dopo.get("aziende") or [] if len(r) >= 3}
    primi_p = [k for k, _ in sorted(ap.items(), key=lambda kv: -kv[1][1])[:N_PRIMI]]
    primi_d = [k for k, _ in sorted(ad.items(), key=lambda kv: -kv[1][1])[:N_PRIMI]]

    def nome_az(k):
        return (ad.get(k) or ap.get(k) or (k, 0))[0]

    def peso(dct, k):
        return dct[k][1] if k in dct else 0.0

    v.entrate_primi = [Differenza(nome_az(k), peso(ap, k), peso(ad, k))
                       for k in primi_d if k not in primi_p]
    v.uscite_primi = [Differenza(nome_az(k), peso(ap, k), peso(ad, k))
                      for k in primi_p if k not in primi_d]
    comuni = set(ap) & set(ad)
    v.aziende = sorted((Differenza(nome_az(k), ap[k][1], ad[k][1]) for k in comuni
                        if abs(ad[k][1] - ap[k][1]) >= soglia),
                       key=lambda d: -abs(d.diff))[:n]
    v.paesi = _diff_dict(prima.get("paesi") or {}, dopo.get("paesi") or {}, soglia, n)
    v.settori = _diff_dict(prima.get("settori") or {}, dopo.get("settori") or {}, soglia, n)
    return v
