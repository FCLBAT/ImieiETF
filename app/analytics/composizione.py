"""Che cosa rappresenta una composizione, quanto è completa, quanto è affidabile.

Dalla 1.6.0. Il programma tiene distinte cinque cose che i file degli
emittenti possono contenere e che NON vanno confuse né sommate fra loro:

  A. ESPOSIZIONE ECONOMICA   ciò a cui il rendimento dell'investitore è legato;
  B. TITOLI DETENUTI         ciò che il fondo possiede davvero;
  C. COMPOSIZIONE DELL'INDICE (benchmark) che il fondo replica;
  D. PANIERE SOSTITUTIVO      i titoli che un ETF a swap detiene al posto dell'indice;
  E. COLLATERALE              le garanzie ricevute dalla controparte dello swap.

Per un ETF a replica FISICA B è (a meno di liquidità, derivati di copertura
e campionamento) la migliore misura disponibile di A: è la sola base che
entra nelle aggregazioni del portafoglio. Per un ETF SINTETICO B coincide con D
o con E e non dice nulla di A: l'ETF resta fuori dalle aggregazioni e i suoi
titoli detenuti si consultano a parte. C, quando l'emittente la pubblica, è
mostrata come approssimazione dichiarata, con la sua data, mai sommata ad A.

Qui ci sono solo regole e testi: nessun calcolo che cambi un numero.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from app.i18n import N_
from app.models.core import BasketKind, FetchStatus, ReplicationMethod


class TipoComposizione(str, Enum):
    TITOLI_DETENUTI = "titoli_detenuti"            # B (usati come A per gli ETF fisici)
    PANIERE_SOSTITUTIVO = "paniere_sostitutivo"    # D
    COLLATERALE = "collaterale"                    # E
    COMPONENTE_PARZIALE = "componente_parziale"    # B, ma solo una parte del fondo
    BENCHMARK = "benchmark"                        # C
    NON_DETERMINATO = "non_determinato"


@dataclass(frozen=True)
class DescrizioneTipo:
    lettera: str
    etichetta: str
    spiegazione: str
    #: vero solo se questa composizione e' usata come esposizione economica (A)
    esposizione_economica: bool


DESCRIZIONI = {
    TipoComposizione.TITOLI_DETENUTI: DescrizioneTipo(
        "B (= A)", N_("Titoli detenuti dal fondo"),
        N_("Posizioni effettive del fondo pubblicate dall'emittente. Per un ETF a replica fisica "
           "sono la migliore misura dell'esposizione economica: le differenze rispetto all'indice "
           "vengono da liquidità, derivati di copertura e campionamento."), True),
    TipoComposizione.PANIERE_SOSTITUTIVO: DescrizioneTipo(
        "D", N_("Paniere sostitutivo (ETF a swap)"),
        N_("Titoli che il fondo detiene, ma il cui rendimento viene scambiato con quello "
           "dell'indice tramite uno swap: NON sono l'esposizione economica dell'investitore e "
           "possono differire anche molto dall'indice (altri paesi, altri settori)."), False),
    TipoComposizione.COLLATERALE: DescrizioneTipo(
        "E", N_("Collaterale dello swap"),
        N_("Garanzie ricevute dalla controparte dello swap: servono a ridurre il rischio di "
           "controparte, non descrivono l'esposizione economica."), False),
    TipoComposizione.COMPONENTE_PARZIALE: DescrizioneTipo(
        N_("B parziale"), N_("Componente del patrimonio (parziale)"),
        N_("L'emittente pubblica più componenti (per esempio la parte fisica e il paniere "
           "dello swap di un ETF ibrido) senza la quota di ciascuna: il file descrive solo una "
           "parte del fondo e non può essere sommato come se fosse il tutto."), False),
    TipoComposizione.BENCHMARK: DescrizioneTipo(
        "C", N_("Composizione dell'indice di riferimento"),
        N_("Pesi dell'indice che il fondo replica, pubblicati dall'emittente o dal fornitore "
           "dell'indice. Per un ETF sintetico sono un'APPROSSIMAZIONE dell'esposizione economica "
           "(differiscono per date, ribilanciamenti e costi dello swap)."), False),
    TipoComposizione.NON_DETERMINATO: DescrizioneTipo(
        "?", N_("Natura del file non determinabile"),
        N_("Il programma non ha potuto stabilire se il file rappresenti il portafoglio del fondo: "
           "per prudenza non entra nelle aggregazioni."), False),
}

#: Le stesse etichette in minuscolo, come compaiono dentro le frasi
#: (``etichetta.lower()``): chiavi a sé, perché si possano tradurre.
_ETICHETTE_MINUSCOLE = {
    TipoComposizione.TITOLI_DETENUTI: N_("titoli detenuti dal fondo"),
    TipoComposizione.PANIERE_SOSTITUTIVO: N_("paniere sostitutivo (etf a swap)"),
    TipoComposizione.COLLATERALE: N_("collaterale dello swap"),
    TipoComposizione.COMPONENTE_PARZIALE: N_("componente del patrimonio (parziale)"),
    TipoComposizione.BENCHMARK: N_("composizione dell'indice di riferimento"),
    TipoComposizione.NON_DETERMINATO: N_("natura del file non determinabile"),
}


def _etichetta_minuscola(tipo) -> str:
    return _ETICHETTE_MINUSCOLE.get(tipo) or DESCRIZIONI[tipo].etichetta.lower()


def tipo_composizione(basket_kind, replication=None) -> TipoComposizione:
    """Natura del file delle posizioni, dalla classificazione del paniere."""
    bk = basket_kind if isinstance(basket_kind, BasketKind) else _enum(BasketKind, basket_kind)
    if bk == BasketKind.PORTFOLIO:
        return TipoComposizione.TITOLI_DETENUTI
    if bk == BasketKind.SUBSTITUTE_BASKET:
        return TipoComposizione.PANIERE_SOSTITUTIVO
    if bk == BasketKind.COLLATERAL:
        return TipoComposizione.COLLATERALE
    if bk in (BasketKind.PARTIAL_COMPONENT, BasketKind.HYBRID_BASKET):
        return TipoComposizione.COMPONENTE_PARZIALE
    if bk == BasketKind.INDEX_CONSTITUENTS:
        return TipoComposizione.BENCHMARK
    return TipoComposizione.NON_DETERMINATO


def _enum(cls, valore):
    try:
        return cls(getattr(valore, "value", valore))
    except (ValueError, TypeError):
        return None


# --------------------------------------------------------------- disponibilita'
class Disponibilita(str, Enum):
    COMPLETA = "completa"                 # tutte le posizioni, somma ~100%
    PARZIALE = "parziale"                 # posizioni incomplete o solo le principali
    SOLO_DETENUTO = "solo_detenuto"       # sintetico/ibrido: solo patrimonio detenuto
    ASSENTE = "assente"                   # nessuna composizione utilizzabile


ETICHETTE_DISPONIBILITA = {
    Disponibilita.COMPLETA: N_("Composizione completa"),
    Disponibilita.PARZIALE: N_("Composizione parziale"),
    Disponibilita.SOLO_DETENUTO: N_("Solo patrimonio detenuto (non l'esposizione)"),
    Disponibilita.ASSENTE: N_("Composizione non disponibile"),
}

#: Somma dei pesi entro cui una composizione si considera completa. Fuori da
#: questo intervallo la differenza e' liquidita' non elencata, derivati,
#: posizioni non pubblicate o un file troncato: si dichiara "parziale".
SOMMA_MIN_COMPLETA = 97.0
SOMMA_MAX_COMPLETA = 103.0


def disponibilita(n_holdings: int, somma_pesi: float, basket_kind,
                  status=None) -> tuple[Disponibilita, str]:
    """Livello di disponibilità della composizione, con il motivo."""
    st = status if isinstance(status, FetchStatus) else _enum(FetchStatus, status)
    if not n_holdings or st in (FetchStatus.FAILED, FetchStatus.NOT_SUPPORTED):
        return Disponibilita.ASSENTE, N_("Nessuna posizione utilizzabile.")
    tipo = tipo_composizione(basket_kind)
    if tipo in (TipoComposizione.PANIERE_SOSTITUTIVO, TipoComposizione.COLLATERALE,
                TipoComposizione.COMPONENTE_PARZIALE):
        return (Disponibilita.SOLO_DETENUTO,
                N_("Pubblicato: {tipo}. L'esposizione economica "
                   "non è pubblicata riga per riga.").format(tipo=_etichetta_minuscola(tipo)))
    if tipo == TipoComposizione.NON_DETERMINATO:
        return Disponibilita.PARZIALE, N_("Natura del file non determinabile.")
    if SOMMA_MIN_COMPLETA <= somma_pesi <= SOMMA_MAX_COMPLETA:
        return Disponibilita.COMPLETA, N_("{n} righe, somma dei pesi {somma}.").format(
            n=n_holdings, somma=f"{somma_pesi:.2f}%")
    return (Disponibilita.PARZIALE,
            N_("{n} righe, somma dei pesi {somma} (fuori da {minimo}-{massimo}%): la parte "
               "mancante resta dichiarata, non ridistribuita.").format(
                n=n_holdings, somma=f"{somma_pesi:.2f}%", minimo=f"{SOMMA_MIN_COMPLETA:.0f}",
                massimo=f"{SOMMA_MAX_COMPLETA:.0f}"))


# --------------------------------------------------------------------- qualita'
class LivelloQualita(str, Enum):
    UFFICIALE_VERIFICATO = "ufficiale_verificato"
    DERIVATO = "derivato"
    APPROSSIMAZIONE = "approssimazione"
    PARZIALE = "parziale"
    POTENZIALMENTE_OBSOLETO = "potenzialmente_obsoleto"
    NON_DISPONIBILE = "non_disponibile"


ETICHETTE_QUALITA = {
    LivelloQualita.UFFICIALE_VERIFICATO: N_("Dato ufficiale verificato"),
    LivelloQualita.DERIVATO: N_("Dato derivato (metodo documentato)"),
    LivelloQualita.APPROSSIMAZIONE: N_("Approssimazione dichiarata"),
    LivelloQualita.PARZIALE: N_("Dato parziale"),
    LivelloQualita.POTENZIALMENTE_OBSOLETO: N_("Potenzialmente obsoleto"),
    LivelloQualita.NON_DISPONIBILE: N_("Non disponibile o non verificabile"),
}

#: Criteri, in parole, mostrati nella guida e nella scheda dell'ETF.
CRITERI_QUALITA = (
    (N_("Autorevolezza"), N_("fonte ufficiale dell'emittente (file, API o pagina) e identità del "
                             "prodotto confermata nella risposta; un import manuale è dichiarato "
                             "tale")),
    (N_("Aggiornamento"), N_("data delle posizioni dichiarata dalla fonte, età entro le soglie "
                             "delle Impostazioni e fonte controllata online nelle ultime 24 ore")),
    (N_("Completezza"), N_("somma dei pesi fra 97% e 103% e file che rappresenta il portafoglio "
                           "del fondo (non paniere sostitutivo, collaterale o componente "
                           "parziale)")),
    (N_("Coerenza"), N_("nessun errore di validazione (pesi non numerici, identità diversa, "
                        "somma non plausibile); paese e settore dichiarati o ripresi per ISIN da "
                        "altri emittenti, mai stimati")),
)


@dataclass
class GiudizioQualita:
    livello: LivelloQualita
    motivi: list[str] = field(default_factory=list)

    @property
    def etichetta(self) -> str:
        return ETICHETTE_QUALITA[self.livello]


def giudica_qualita(*, status, n_holdings: int, somma_pesi: float, basket_kind,
                    livello_freschezza: str | None, quota_ricostruita: float = 0.0,
                    manuale: bool = False, errori: list[str] | None = None) -> GiudizioQualita:
    """Livello di qualità dei dati usati come esposizione economica di un ETF.

    livello_freschezza: "ok" | "attenzione" | "problema" (centro di controllo).
    quota_ricostruita: % del fondo con paese o settore ripreso da altri emittenti.
    L'ordine delle regole va dal giudizio più severo al meno severo.
    """
    st = status if isinstance(status, FetchStatus) else _enum(FetchStatus, status)
    motivi: list[str] = []
    disp, perche = disponibilita(n_holdings, somma_pesi, basket_kind, st)
    if disp == Disponibilita.ASSENTE or st == FetchStatus.SUSPECT or errori:
        motivi.append(perche if disp == Disponibilita.ASSENTE
                      else N_("Il file non ha superato i controlli di validazione."))
        motivi += list(errori or [])
        return GiudizioQualita(LivelloQualita.NON_DISPONIBILE, motivi)
    if disp == Disponibilita.SOLO_DETENUTO:
        motivi.append(N_("Esposizione economica non pubblicata: disponibile solo il patrimonio "
                         "detenuto. {motivo}").format(motivo=perche))
        return GiudizioQualita(LivelloQualita.NON_DISPONIBILE, motivi)
    if st == FetchStatus.CACHED_STALE or livello_freschezza == "problema":
        motivi.append(N_("Dati non confermati dalla fonte o oltre le soglie di freschezza."))
        return GiudizioQualita(LivelloQualita.POTENZIALMENTE_OBSOLETO, motivi)
    if disp == Disponibilita.PARZIALE:
        motivi.append(perche)
        return GiudizioQualita(LivelloQualita.PARZIALE, motivi)
    if livello_freschezza == "attenzione":
        motivi.append(N_("Fonte da ricontrollare o dati in ritardo rispetto alle soglie."))
        return GiudizioQualita(LivelloQualita.POTENZIALMENTE_OBSOLETO, motivi)
    if quota_ricostruita > 0.005:
        motivi.append(N_("Paese o settore ripresi per ISIN da altri emittenti su "
                         "{quota} del fondo (nessuna stima).").format(
                             quota=f"{quota_ricostruita:.2f}%"))
        return GiudizioQualita(LivelloQualita.DERIVATO, motivi)
    if manuale:
        motivi.append(N_("Import manuale: file ufficiale scaricato dall'utente."))
        return GiudizioQualita(LivelloQualita.DERIVATO, motivi)
    motivi.append(N_("Fonte ufficiale, composizione completa, dati entro le soglie di "
                     "freschezza."))
    return GiudizioQualita(LivelloQualita.UFFICIALE_VERIFICATO, motivi)


def descrizione_replica_e_composizione(replication, basket_kind) -> str:
    """Una frase per l'utente: che cosa mostra il programma per questo ETF."""
    tipo = tipo_composizione(basket_kind)
    rep = replication if isinstance(replication, ReplicationMethod) else _enum(
        ReplicationMethod, replication)
    d = DESCRIZIONI[tipo]
    if d.esposizione_economica:
        return N_("Sono mostrati i titoli detenuti dal fondo, usati come esposizione economica "
                  "nelle aggregazioni del portafoglio.")
    if rep == ReplicationMethod.SYNTHETIC:
        return N_("ETF sintetico: l'esposizione economica è ottenuta con uno swap. Il file "
                  "pubblicato è il {tipo}: si consulta a parte e NON entra nelle "
                  "aggregazioni.").format(tipo=_etichetta_minuscola(tipo))
    if rep == ReplicationMethod.HYBRID:
        return N_("ETF ibrido: una parte è fisica e una parte a swap. L'emittente non pubblica le "
                  "quote delle due componenti: l'esposizione totale non è ricostruibile e l'ETF "
                  "resta fuori dalle aggregazioni.")
    return N_("{etichetta}: non usato come esposizione economica. {spiegazione}").format(
        etichetta=d.etichetta, spiegazione=d.spiegazione)
