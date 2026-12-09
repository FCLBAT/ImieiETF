"""Validazione dei dataset scaricati e classificazione del tipo di paniere.

Regole guida:
  * meglio dichiarare un dato mancante che inventarlo;
  * un dataset sospetto non sovrascrive una cache buona;
  * un ETF sintetico non viene mai trattato come esposizione economica reale
    senza evidenza esplicita.
"""
from __future__ import annotations

import re

from dataclasses import dataclass, field
from datetime import date
from math import isfinite

from app.i18n import N_
from app.models.core import (
    AssetType, BasketKind, HoldingsSnapshot, ReplicationMethod,
)

#: tipi che, se pesano molto, indicano che il file NON e' il portafoglio economico
_SYNTHETIC_MARKERS = {AssetType.SWAP, AssetType.DERIVATIVE, AssetType.COLLATERAL}


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def merge(self, other: "ValidationResult") -> "ValidationResult":
        return ValidationResult(self.ok and other.ok,
                                self.errors + other.errors,
                                self.warnings + other.warnings)


def validate_snapshot(snap: HoldingsSnapshot, *, today: date | None = None,
                      expected_isin: str | None = None) -> ValidationResult:
    """Sanity check prima di accettare un download."""
    today = today or date.today()
    errors: list[str] = []
    warnings: list[str] = []

    if snap.n_holdings == 0:
        errors.append(N_("Il dataset non contiene alcuna holding."))
        return ValidationResult(False, errors, warnings)

    if expected_isin and snap.etf_isin and expected_isin.upper() != snap.etf_isin.upper():
        errors.append(N_("Il file non corrisponde all'ETF richiesto "
                         "({trovato} invece di {atteso}).").format(trovato=snap.etf_isin,
                                                                   atteso=expected_isin))

    if any(not isinstance(h.weight, (int, float)) or not isfinite(h.weight)
           for h in snap.holdings):
        errors.append(N_("Il dataset contiene pesi mancanti o non numerici finiti."))
        return ValidationResult(False, errors, warnings)
    weights = [h.weight for h in snap.holdings]
    if not weights:
        errors.append(N_("Nessun peso numerico presente nel dataset."))
        return ValidationResult(False, errors, warnings)

    total = sum(weights)
    if total <= 0:
        errors.append(N_("Somma dei pesi non plausibile ({somma}).").format(
            somma=f"{total:.4f}%"))
    elif total > 130.0:
        errors.append(N_("Somma dei pesi troppo alta ({somma}).").format(somma=f"{total:.2f}%"))
    elif total < 80.0:
        warnings.append(N_("Somma dei pesi bassa ({somma}): dataset probabilmente "
                           "parziale.").format(somma=f"{total:.2f}%"))
    elif abs(total - 100.0) > 1.0:
        warnings.append(N_("Somma dei pesi = {somma} (scostamento da 100% oltre 1 "
                           "punto).").format(somma=f"{total:.2f}%"))

    mx = max(weights)
    riga_max = max(snap.holdings, key=lambda h: h.weight)
    # Dalla 1.6.0. MISURATO IL 22/11/2026 (HSBC IE0008BU0XC3, fondo di 0,77 mln
    # di euro): "EUR CAPITAL CASH" 297,75% compensato da "EUR OUTSTANDING
    # REDEMPTIONS" -297,56% (riscatti da pagare). Righe di LIQUIDITA' oltre il
    # 100% compensate da altre righe di liquidita' sono una partita contabile, non
    # un errore di lettura: avviso, non scarto, se la liquidita' netta resta fra
    # -100% e 100% e la somma dei pesi e' plausibile. Una riga di altro tipo
    # oltre il 100% (es. "S&P 500 TOTAL RETURN INDEX" 105,66% negli ETF iShares
    # "Buffer": esposizione all'indice tramite derivato) resta un errore.
    liquidita_netta = sum(h.weight for h in snap.holdings if h.asset_type == AssetType.CASH)
    if mx > 100.0 and riga_max.asset_type == AssetType.CASH and -100.0 <= liquidita_netta <= 100.0 \
            and 80.0 <= total <= 130.0:
        warnings.append(N_("La riga di liquidità «{riga}» pesa {peso} ma è "
                           "compensata da altre righe di liquidità (per esempio riscatti da "
                           "pagare): liquidità netta {netta}.").format(
                               riga=riga_max.name, peso=f"{mx:.2f}%",
                               netta=f"{liquidita_netta:.2f}%"))
    elif mx > 100.0:
        errors.append(N_("Peso massimo non plausibile ({peso}, riga «{riga}»).").format(
            peso=f"{mx:.2f}%", riga=riga_max.name))
    elif mx > 60.0 and snap.n_holdings > 5:
        warnings.append(N_("Una singola posizione pesa {peso}: verificare il dataset.").format(
            peso=f"{mx:.2f}%"))

    if snap.holdings_date is None:
        warnings.append(N_("Data delle holdings non disponibile nella fonte."))
    else:
        if snap.holdings_date > today:
            errors.append(N_("Data holdings nel futuro ({data}).").format(
                data=snap.holdings_date.isoformat()))
        elif (today - snap.holdings_date).days > 400:
            warnings.append(N_("Data holdings molto vecchia ({data}).").format(
                data=snap.holdings_date.isoformat()))

    named = sum(1 for h in snap.holdings if h.name)
    if named < snap.n_holdings * 0.5:
        senza_nome = [h for h in snap.holdings if not h.name]
        if senza_nome and all(h.asset_type == AssetType.CASH for h in senza_nome):
            # Dalla 1.6.0, trovato verificando l'intero catalogo Amundi: per alcuni ETF
            # (es. Amundi Lifecycle 2030, dati al 18/11/2026) la fonte pubblica solo
            # una riga di liquidita' al 100%, senza nome. Non e' un errore di lettura:
            # la composizione non e' pubblicata in forma utilizzabile, e lo si dice.
            errors.append(N_("La fonte pubblica solo liquidità senza descrizione "
                             "({n} righe, {peso}): composizione non utilizzabile.").format(
                                 n=len(senza_nome),
                                 peso=f"{sum(h.weight for h in senza_nome):.2f}%"))
        else:
            errors.append(N_("Più della metà delle righe non ha un nome: parsing probabilmente "
                             "errato."))

    return ValidationResult(not errors, errors, warnings)


#: Parole che, nel nome di un ETF o del suo indice, implicano un'esposizione
#: in cui gli Stati Uniti pesano molto (indicativamente oltre il 40%).
#: Servono alla rete di sicurezza "il paniere contraddice il benchmark".
_US_HEAVY_HINTS = (
    "ac world", "acwi", "all country", "all-world", "all world", "msci world",
    "ftse world", "global", "globale", "mondo", "world",
    "s&p 500", "sp500", "s&p500", "nasdaq", "usa", "u.s.", "united states",
    "north america", "america",
)
#: Sotto questa quota di Stati Uniti un paniere che dichiara uno di quei
#: benchmark non puo' esserne l'esposizione economica.
_US_MIN_PCT_IF_HINTED = 15.0


#: Indici che per costruzione NON contengono gli Stati Uniti, o li escludono.
_NO_US_BY_DESIGN = re.compile(
    r"\bex[\s.-]*(?:the\s+)?(?:usa|us|u\.s\.?|united states|north america|america)\b"
    r"|latin america|south america|central america|america latina|lateinamerika",
    re.I)


_US_NAMES = {"united states", "usa", "us", "u.s.", "u.s.a.", "stati uniti",
             "united states of america", "stati uniti d'america"}


def _country_of(h) -> str:
    return ((h.country_normalized or h.country_raw or "") or "").strip()


def _us_weight_pct(snap: HoldingsSnapshot, total: float) -> float | None:
    """Quota del paniere attribuita agli Stati Uniti, se i Paesi ci sono.

    None quando più di metà del paniere non ha Paese: senza quel dato il
    confronto col benchmark non è una prova, e una prova a metà qui non
    serve a nulla."""
    noti = sum(h.weight for h in snap.holdings if _country_of(h))
    if total <= 0 or noti < 0.5 * total:
        return None
    us = sum(h.weight for h in snap.holdings if _country_of(h).lower() in _US_NAMES)
    return 100.0 * us / total


_RIGA_INDICE = re.compile(r"\bINDEX\b", re.I)


def righe_indice(snap: HoldingsSnapshot) -> list:
    """Righe che rappresentano un INDICE, non un titolo: senza ISIN, con "INDEX" nel
    nome, tipo azione/fondo/ignoto e peso di almeno il 20% (nessun ETF fisico ha
    una riga così)."""
    return [h for h in snap.holdings
            if not h.security_isin and h.weight >= 20.0
            and h.asset_type in (AssetType.EQUITY, AssetType.UNKNOWN, AssetType.FUND)
            and _RIGA_INDICE.search(h.name or "")]


def classify_basket(snap: HoldingsSnapshot,
                    declared: ReplicationMethod = ReplicationMethod.UNKNOWN,
                    *,
                    n_published_components: int | None = None,
                    benchmark_hint: str | None = None) -> tuple[BasketKind, list[str]]:
    """Stabilisce cosa rappresenta il file, con evidenze esplicite.

    PORTFOLIO viene assegnato solo con evidenza positiva:
      - il provider dichiara replica fisica, oppure
      - il file è composto quasi interamente da titoli (equity/bond/fund/cash)
        senza swap/derivati rilevanti.
    Per la replica sintetica il file è il paniere sostitutivo: il look-through
    economico non è affidabile e viene segnalato.
    """
    notes: list[str] = []
    total = sum(h.weight for h in snap.holdings) or 0.0
    if total <= 0:
        return BasketKind.UNKNOWN, [N_("Pesi non utilizzabili per classificare il paniere.")]

    # Dalla 1.6.0. MISURATO IL 22/11/2026: i file iShares degli ETF a swap hanno
    # una riga SENZA ISIN con il nome dell'indice ("S&P 500 TOTAL RETURN INDEX
    # 500" 99,98%, "MSCI USA INDEX" 99,89%) di tipo "Equity": e' l'esposizione
    # all'indice tramite swap, non un titolo. Per due classi (IE0001OGLP52,
    # IE000DLDNVK1) la pagina del fondo non dichiara la replica: senza questa
    # regola l'ETF passava per fisico e l'indice per un'azienda al 99,98%.
    for h in righe_indice(snap):
        notes.append(N_("La riga «{riga}» ({peso}, senza ISIN) è l'esposizione "
                        "all'indice tramite un derivato (swap), non un titolo: trattata come "
                        "swap.").format(riga=h.name, peso=f"{h.weight:.2f}%"))
        h.asset_type = AssetType.SWAP

    synth_w = sum(h.weight for h in snap.holdings if h.asset_type in _SYNTHETIC_MARKERS)
    # Sono "titoli" tutte le righe che non sono derivati/partite tecniche:
    # include EQUITY, BOND, FUND, CASH e anche UNKNOWN (tipo non dichiarato
    # dalla fonte). Molti file ufficiali non hanno una colonna 'asset class'.
    securities_w = sum(h.weight for h in snap.holdings
                       if h.asset_type not in _SYNTHETIC_MARKERS
                       and h.asset_type not in {AssetType.RECEIVABLE,
                                                AssetType.PAYABLE,
                                                AssetType.FUTURE})
    synth_pct = 100.0 * synth_w / total
    sec_pct = 100.0 * securities_w / total

    # --- 1. l'emittente dichiara una replica non fisica -------------------
    if declared == ReplicationMethod.HYBRID:
        notes.append(N_("Replica ibrida dichiarata da DWS: il file descrive una componente "
                        "del fondo, non l'intera esposizione economica. I pesi delle componenti "
                        "non possono essere sommati senza le rispettive quote. "
                        "ETF escluso dalle aggregazioni look-through."))
        return BasketKind.HYBRID_BASKET, notes
    if declared == ReplicationMethod.SYNTHETIC:
        come = (N_("sintetica") if declared == ReplicationMethod.SYNTHETIC
                else N_("ibrida (parte fisica, parte a swap)"))
        notes.append(N_(
            "ETF a replica {replica} dichiarata dall'emittente: il file pubblicato è "
            "il paniere sostitutivo / di garanzia, NON l'esposizione economica "
            "all'indice. I titoli elencati sono reali, ma non sono quelli a cui "
            "l'investimento è esposto: il look-through per società, Paese e "
            "settore non è attendibile e l'ETF viene escluso dalle aggregazioni.").format(
                replica=come))
        return BasketKind.SUBSTITUTE_BASKET, notes

    # --- 2. l'emittente pubblica piu' componenti, noi ne abbiamo una ------
    # Nessuna euristica: e' l'emittente stesso a dire che il fondo ha piu' di
    # un paniere. Sommare il solo paniere scaricato descriverebbe una parte
    # del fondo spacciandola per il tutto.
    if n_published_components is not None and n_published_components > 1:
        notes.append(N_(
            "L'emittente pubblica {n} componenti distinte per "
            "questo fondo, ciascuna con pesi che sommano al 100%, e il file "
            "scaricato ne contiene una sola. Il paniere non rappresenta l'intero "
            "fondo: è tipico delle strutture ibride, dove una componente è "
            "fisica e l'altra è garanzia dello swap.").format(n=n_published_components))
        return BasketKind.PARTIAL_COMPONENT, notes

    if synth_pct >= 20.0:
        notes.append(N_(
            "Il {quota} del file è composto da swap/derivati/collaterale: "
            "il look-through economico non è affidabile.").format(quota=f"{synth_pct:.1f}%"))
        return BasketKind.UNKNOWN, notes

    # --- 3. il paniere contraddice il benchmark dichiarato ----------------
    # Ultima rete, per gli emittenti che non dichiarano il metodo di replica.
    # Non altera alcun numero: puo' solo ESCLUDERE un ETF dalle aggregazioni,
    # che e' la direzione sicura in cui sbagliare.
    # Vale SOLO quando l'emittente non dichiara il metodo di replica: se lo
    # dichiara fisico, la sua dichiarazione prevale su un indizio ricavato dal
    # nome. E non vale per gli indici che escludono esplicitamente gli Stati
    # Uniti ("World ex USA", "All-World ex US") o che non li comprendono
    # ("Latin America"): li' un paniere senza USA e' corretto, non sospetto.
    testo = " ".join(filter(None, [benchmark_hint or "",
                                   snap.etf_isin or ""])).lower()
    if (declared == ReplicationMethod.UNKNOWN
            and any(k in testo for k in _US_HEAVY_HINTS)
            and not _NO_US_BY_DESIGN.search(testo)):
        us = _us_weight_pct(snap, total)
        if us is not None and us < _US_MIN_PCT_IF_HINTED:
            notes.append(N_(
                "Il fondo dichiara un indice globale o statunitense, ma nel paniere "
                "gli Stati Uniti pesano solo il {quota}. Le due cose non possono "
                "stare insieme: il file è quasi certamente un paniere sostitutivo e "
                "non l'esposizione economica. Escluso dalle aggregazioni.").format(
                    quota=f"{us:.1f}%"))
            return BasketKind.SUBSTITUTE_BASKET, notes

    if declared == ReplicationMethod.PHYSICAL:
        return BasketKind.PORTFOLIO, notes

    if sec_pct >= 90.0:
        notes.append(N_("Metodo di replica non dichiarato dalla fonte; il file risulta "
                        "composto da titoli reali ed è stato trattato come portafoglio."))
        return BasketKind.PORTFOLIO, notes

    notes.append(N_("Non è stato possibile stabilire se il file rappresenti il portafoglio "
                    "economico del fondo."))
    return BasketKind.UNKNOWN, notes


def is_suspicious_vs_cache(new: HoldingsSnapshot, cached: HoldingsSnapshot | None, *,
                           controlla_data: bool = True) -> list[str]:
    """Confronta il nuovo dataset con la cache buona: se è anomalo, non sovrascrivere.

    controlla_data=False (usato dal resolver dalla 1.7.0): un file con una
    data PIÙ VECCHIA della cache non è "sospetto", è semplicemente non più
    recente; il resolver lo tratta come "fonte verificata, nessun dato nuovo"
    invece di segnare l'ETF come non aggiornato a ogni avvio.
    """
    if cached is None or cached.n_holdings == 0:
        return []
    problems = []
    if new.n_holdings < cached.n_holdings * 0.5:
        problems.append(N_(
            "Il nuovo dataset ha {nuove} holdings contro {in_cache} "
            "in cache (calo superiore al 50%).").format(nuove=new.n_holdings,
                                                         in_cache=cached.n_holdings))
    if (controlla_data and new.holdings_date and cached.holdings_date
            and new.holdings_date < cached.holdings_date):
        from app.utils.formato import data
        problems.append(N_(
            "La data del nuovo dataset ({nuova}) è precedente a quella "
            "in cache ({in_cache}).").format(nuova=data(new.holdings_date),
                                             in_cache=data(cached.holdings_date)))
    if cached.sum_weights > 80 and new.sum_weights < 50:
        problems.append(N_(
            "Somma pesi crollata da {prima} a {dopo}.").format(
                prima=f"{cached.sum_weights:.1f}%", dopo=f"{new.sum_weights:.1f}%"))
    return problems
