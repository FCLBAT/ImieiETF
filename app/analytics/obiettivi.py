"""Allocazione obiettivo e ribilanciamento (dalla 1.5.0). SOLO DESCRITTIVO.

L'utente indica come vorrebbe il portafoglio, su tre livelli facoltativi:

  * TIPI: quota di azioni, obbligazioni e "altro" (materie prime, ETF non
    classificati) sul totale;
  * AREE: quota di ogni area geografica sulla parte AZIONARIA (vedi
    app.analytics.aree);
  * ETF: quota di ogni ETF sul totale.

Per ogni voce il programma mostra la quota attuale, lo scostamento in punti
percentuali e quanti euro servirebbero per tornare all'obiettivo (positivo:
da aggiungere; negativo: in eccesso). Con un VERSAMENTO indicato
dall'utente mostra anche come dividerlo per avvicinarsi all'obiettivo senza
vendere nulla. Non è un consiglio di investimento: è aritmetica sui numeri
che l'utente ha scelto, e il programma non compra né vende niente.

Gli obiettivi si salvano nel file del portafoglio (chiave "obiettivi"):

    {"tipi": {"azioni": 70, "obbligazioni": 30},
     "aree": {"Nord America": 55, "Europa": 25, ...},
     "etf":  {"IE00B4L5Y983": 60, ...},
     "tolleranza": 5}
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite

from app.i18n import N_

AZIONI = "azioni"
OBBLIGAZIONI = "obbligazioni"
ALTRO = "altro"
TIPI = [AZIONI, OBBLIGAZIONI, ALTRO]
ETICHETTE_TIPI = {AZIONI: N_("Azioni"), OBBLIGAZIONI: N_("Obbligazioni"),
                  ALTRO: N_("Altro (materie prime, non classificati)")}
TOLLERANZA_PREDEFINITA = 5.0


@dataclass
class VoceObiettivo:
    chiave: str                      # "azioni", "Europa", ISIN...
    etichetta: str
    attuale: float                   # euro
    pct_attuale: float               # % della base
    pct_obiettivo: float | None      # None: nessun obiettivo per questa voce
    base: float                      # euro su cui si calcolano le %

    @property
    def scostamento(self) -> float | None:
        """Punti percentuali: positivo = sopra l'obiettivo."""
        return None if self.pct_obiettivo is None else self.pct_attuale - self.pct_obiettivo

    @property
    def euro_per_obiettivo(self) -> float | None:
        """Euro da aggiungere (+) o in eccesso (-) per tornare all'obiettivo."""
        if self.pct_obiettivo is None:
            return None
        return self.base * self.pct_obiettivo / 100.0 - self.attuale

    def fuori_tolleranza(self, tolleranza: float) -> bool:
        s = self.scostamento
        return s is not None and abs(s) > tolleranza


@dataclass
class Confronto:
    livello: str                     # "tipi", "aree", "etf"
    titolo: str
    voci: list[VoceObiettivo] = field(default_factory=list)
    base: float = 0.0
    somma_obiettivi: float = 0.0
    note: list[str] = field(default_factory=list)
    #: ripartizione di un versamento: chiave -> euro
    versamento: dict[str, float] = field(default_factory=dict)

    @property
    def obiettivi_validi(self) -> bool:
        return abs(self.somma_obiettivi - 100.0) <= 0.5


@dataclass
class EsitoObiettivi:
    tolleranza: float
    confronti: list[Confronto] = field(default_factory=list)
    importo_versamento: float = 0.0

    def confronto(self, livello: str) -> Confronto | None:
        return next((c for c in self.confronti if c.livello == livello), None)

    @property
    def fuori(self) -> list[tuple[str, VoceObiettivo]]:
        return [(c.titolo, v) for c in self.confronti for v in c.voci
                if v.fuori_tolleranza(self.tolleranza)]


# ------------------------------------------------------------ validazione
def pulisci(obiettivi: dict | None) -> dict:
    """Obiettivi letti da file: solo numeri finiti 0-100, chiavi conosciute."""
    out: dict = {}
    if not isinstance(obiettivi, dict):
        return out
    for livello in ("tipi", "aree", "etf"):
        voci = obiettivi.get(livello)
        if not isinstance(voci, dict):
            continue
        buone = {}
        for k, v in voci.items():
            try:
                x = float(v)
            except (TypeError, ValueError):
                continue
            if isfinite(x) and 0 <= x <= 100 and str(k).strip():
                chiave = str(k).strip()
                buone[chiave.upper() if livello == "etf" else chiave] = x
        if buone:
            out[livello] = buone
    try:
        t = float(obiettivi.get("tolleranza", TOLLERANZA_PREDEFINITA))
        if isfinite(t) and 0 <= t <= 50:
            out["tolleranza"] = t
    except (TypeError, ValueError):
        pass
    return out


def problemi(obiettivi: dict) -> list[str]:
    """Errori che impediscono di salvare: somme diverse da 100%."""
    from app.utils.formato import percentuale
    out = []
    nomi = {"tipi": N_("Tipi di investimento"), "aree": N_("Aree geografiche (parte azionaria)"),
            "etf": N_("Singoli ETF")}
    for livello, nome in nomi.items():
        voci = obiettivi.get(livello) or {}
        if not voci:
            continue
        somma = sum(voci.values())
        if abs(somma - 100.0) > 0.5:
            out.append(N_("{livello}: gli obiettivi sommano a {somma}, "
                          "devono sommare a 100%.").format(livello=nome,
                                                           somma=percentuale(somma, 1)))
    return out


# --------------------------------------------------------------- versamento
def ripartisci_versamento(attuali: dict[str, float], obiettivi: dict[str, float],
                          versamento: float) -> dict[str, float]:
    """Divide un versamento fra le voci per avvicinarsi agli obiettivi SENZA vendere.

    Si colmano prima le voci sotto obiettivo, in proporzione a quanto manca;
    se il versamento basta a colmarle tutte, il resto si divide secondo gli
    obiettivi. Le voci senza obiettivo non ricevono nulla.
    """
    if versamento <= 0 or not obiettivi:
        return {}
    totale = sum(attuali.get(k, 0.0) for k in set(attuali) | set(obiettivi)) + versamento
    mancanti = {k: max(0.0, totale * p / 100.0 - attuali.get(k, 0.0))
                for k, p in obiettivi.items()}
    somma_mancanti = sum(mancanti.values())
    if somma_mancanti <= 0:
        somma_ob = sum(obiettivi.values()) or 1.0
        return {k: versamento * p / somma_ob for k, p in obiettivi.items()}
    if somma_mancanti >= versamento:
        return {k: versamento * m / somma_mancanti for k, m in mancanti.items() if m > 0}
    resto = versamento - somma_mancanti
    somma_ob = sum(obiettivi.values()) or 1.0
    return {k: mancanti[k] + resto * obiettivi[k] / somma_ob for k in obiettivi}


# --------------------------------------------------------------- confronto
def _confronto(livello: str, titolo: str, attuali: dict[str, float], etichette: dict[str, str],
               obiettivi: dict[str, float], base: float, versamento: float,
               ordine: list[str] | None = None) -> Confronto:
    c = Confronto(livello=livello, titolo=titolo, base=base,
                  somma_obiettivi=sum(obiettivi.values()))
    chiavi = list(ordine or [])
    for k in list(attuali) + list(obiettivi):
        if k not in chiavi:
            chiavi.append(k)
    for k in chiavi:
        att = attuali.get(k, 0.0)
        # con obiettivi che sommano a 100%, una voce senza obiettivo ha obiettivo 0
        ob = obiettivi.get(k, 0.0 if obiettivi else None)
        if att == 0 and not ob:
            continue
        c.voci.append(VoceObiettivo(chiave=k, etichetta=etichette.get(k, k), attuale=att,
                                    pct_attuale=100.0 * att / base if base else 0.0,
                                    pct_obiettivo=ob, base=base))
    if versamento > 0 and obiettivi:
        c.versamento = ripartisci_versamento(attuali, obiettivi, versamento)
    return c


def confronta(obiettivi: dict, *, valori_tipi: dict[str, float],
              valori_aree: dict[str, float], base_aree: float,
              valori_etf: dict[str, float], nomi_etf: dict[str, str],
              versamento: float = 0.0, non_classificato_aree: float = 0.0) -> EsitoObiettivi:
    """Confronta la situazione attuale con gli obiettivi.

    valori_tipi: {"azioni": euro, "obbligazioni": euro, "altro": euro}
    valori_aree: area -> euro della parte azionaria; base_aree: parte azionaria con
    paese noto (somma delle aree); non_classificato_aree: il resto della parte
    azionaria (non analizzato, liquidità, senza paese), solo dichiarato
    valori_etf: isin -> euro.
    """
    ob = pulisci(obiettivi)
    esito = EsitoObiettivi(tolleranza=ob.get("tolleranza", TOLLERANZA_PREDEFINITA),
                           importo_versamento=max(0.0, versamento or 0.0))
    totale = sum(valori_tipi.values())
    if ob.get("tipi"):
        esito.confronti.append(_confronto(
            "tipi", N_("Tipi di investimento"), {k: v for k, v in valori_tipi.items() if v},
            ETICHETTE_TIPI, ob["tipi"], totale, esito.importo_versamento, ordine=TIPI))
    if ob.get("aree"):
        from app.analytics.aree import AREE
        c = _confronto("aree", N_("Aree geografiche (parte azionaria)"),
                       {k: v for k, v in valori_aree.items() if v}, {}, ob["aree"], base_aree,
                       0.0, ordine=AREE)
        if non_classificato_aree > 0.005:
            from app.utils.formato import importo, percentuale
            tot = base_aree + non_classificato_aree
            c.note.append(N_(
                "Le quote delle aree sono calcolate sulla parte azionaria di cui si "
                "conosce il paese ({noto}). Il restante {resto} ({quota} "
                "della parte azionaria: ETF non analizzati, liquidità e derivati, "
                "titoli senza paese) non è attribuito a nessuna area e resta fuori "
                "dal confronto: non viene stimato.").format(
                    noto=importo(base_aree), resto=importo(non_classificato_aree),
                    quota=percentuale(100 * non_classificato_aree / tot if tot else 0, 1)))
        c.note.append(N_("Un'area non si compra direttamente: gli euro indicano di quanto "
                         "dovrebbe cambiare l'esposizione, da ottenere scegliendo gli ETF."))
        esito.confronti.append(c)
    if ob.get("etf"):
        esito.confronti.append(_confronto(
            "etf", N_("Singoli ETF"), dict(valori_etf), nomi_etf, ob["etf"], totale,
            esito.importo_versamento, ordine=list(valori_etf)))
    return esito
