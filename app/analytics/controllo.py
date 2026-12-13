"""Centro di controllo: stato dei dati per ETF, avvisi con priorità, riepilogo.

Modulo puro (niente Qt, niente rete): prende il risultato dell'analisi e
risponde a tre domande, nell'ordine in cui le fa chi apre il programma:

  1. I dati sono aggiornati? (per ETF e sul valore complessivo)
  2. C'è qualcosa che richiede attenzione? (avvisi ordinati per gravità)
  3. Qual è la fotografia del portafoglio? (KPI principali)

Regola 7 del progetto: "un dato scaricato adesso non è per questo un dato di
adesso". Per ogni ETF si tengono distinti la DATA DEL DATO (holdings al...) e
l'ULTIMO CONTROLLO ONLINE della fonte. Un ETF Vanguard con dati al 30/09
controllato oggi è "ultima pubblicazione disponibile", non "dati vecchi":
Vanguard pubblica una volta al mese.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum

from app.config import SETTINGS
from app.i18n import N_
from app.models.core import FetchStatus
from app.utils.formato import data, data_ora, importo, numero, percentuale, \
    separatore_decimale


class Stato(str, Enum):
    AGGIORNATO = "aggiornato"
    ULTIMA_PUBBLICAZIONE = "ultima_pubblicazione"
    IN_RITARDO = "in_ritardo"
    VECCHIO = "vecchio"
    NON_RAGGIUNTA = "non_raggiunta"      # fonte non raggiunta: cache mostrata
    DA_RICONTROLLARE = "da_ricontrollare"  # dato recente, ma fonte non controllata da >24h
    ERRORE = "errore"
    NON_SUPPORTATO = "non_supportato"
    DATA_IGNOTA = "data_ignota"


class Livello(str, Enum):
    """Semaforo: cosa funziona, cosa richiede attenzione, cosa ha problemi."""

    OK = "ok"
    ATTENZIONE = "attenzione"
    PROBLEMA = "problema"


ETICHETTE = {
    Stato.AGGIORNATO: N_("Aggiornato"),
    Stato.ULTIMA_PUBBLICAZIONE: N_("Ultima pubblicazione mensile"),
    Stato.IN_RITARDO: N_("In ritardo"),
    Stato.VECCHIO: N_("Dati vecchi"),
    Stato.NON_RAGGIUNTA: N_("Fonte non raggiunta"),
    Stato.DA_RICONTROLLARE: N_("Da ricontrollare"),
    Stato.ERRORE: N_("Errore"),
    Stato.NON_SUPPORTATO: N_("Nessuna fonte automatica"),
    Stato.DATA_IGNOTA: N_("Data non dichiarata"),
}

LIVELLO_DI = {
    Stato.AGGIORNATO: Livello.OK,
    Stato.ULTIMA_PUBBLICAZIONE: Livello.OK,
    Stato.IN_RITARDO: Livello.ATTENZIONE,
    Stato.VECCHIO: Livello.PROBLEMA,
    Stato.NON_RAGGIUNTA: Livello.ATTENZIONE,
    Stato.DA_RICONTROLLARE: Livello.ATTENZIONE,
    Stato.ERRORE: Livello.PROBLEMA,
    Stato.NON_SUPPORTATO: Livello.PROBLEMA,
    Stato.DATA_IGNOTA: Livello.ATTENZIONE,
}


@dataclass
class StatoETF:
    isin: str
    nome: str
    emittente: str
    importo: float
    data_dati: date | None
    eta_giorni: int | None
    cadenza: str
    ultimo_controllo: datetime | None
    stato: Stato
    livello: Livello
    etichetta: str
    dettaglio: str
    escluso: bool
    motivo_esclusione: str = ""


class Priorita(int, Enum):
    CRITICO = 0
    ALTO = 1
    MEDIO = 2
    INFO = 3


def conteggio_priorita(priorita, n: int) -> str:
    """'1 critico', '2 critici', '3 info' nella lingua dell'interfaccia (dalla 1.9.0;
    prima '2 medio'). Solo per la presentazione: finestra Avvisi, Excel, PDF."""
    from app.i18n import trn
    p = Priorita(priorita)
    if p is Priorita.CRITICO:
        return trn(n, "{n} critico", "{n} critici")
    if p is Priorita.ALTO:
        return trn(n, "{n} alto", "{n} alti")
    if p is Priorita.MEDIO:
        return trn(n, "{n} medio", "{n} medi")
    return trn(n, "{n} info", "{n} info")


NOMI_PRIORITA = {
    Priorita.CRITICO: N_("Critico"),
    Priorita.ALTO: N_("Alto"),
    Priorita.MEDIO: N_("Medio"),
    Priorita.INFO: N_("Info"),
}


@dataclass
class GuastoFonte:
    """Dalla 1.14.0: l'avviso dice che la fonte automatica di un emittente si è guastata
    (download non riuscito, file non valido, fonte che risponde con errore). Accanto a
    questi avvisi, e solo a questi, l'interfaccia mostra «Segnala un problema»
    (app/segnalazione.py)."""

    #: nome dell'emittente, come lo mostra il programma (es. «iShares / BlackRock»)
    emittente: str
    #: il messaggio della fonte, SENZA importi (testo in italiano, si traduce quando si usa)
    dettaglio: str = ""


@dataclass
class Avviso:
    priorita: Priorita
    titolo: str
    dettaglio: str = ""
    isin: str | None = None
    #: Cosa puo' fare l'utente (o "nessuna azione" quando e' solo informativo).
    azione: str = ""
    #: Etichetta breve del tipo di avviso, per raggruppare e filtrare.
    categoria: str = ""
    #: Dalla 1.10.0: testo citato così com'è, MAI tradotto (titoli delle notizie,
    #: nella lingua della fonte); va mostrato dopo il dettaglio (dettaglio_tradotto).
    citazione: str = ""
    #: Dalla 1.14.0: il tipo dell'avviso (le chiavi di AZIONI e CATEGORIE, es. "errore").
    tipo: str = ""
    #: Dalla 1.14.0: presente solo se l'avviso indica un guasto di una fonte automatica
    #: (vedi guasto_della_fonte).
    guasto: GuastoFonte | None = None


def dettaglio_tradotto(a: "Avviso") -> str:
    """Dettaglio dell'avviso nella lingua dell'interfaccia, seguito dalla citazione (che
    resta come l'ha scritta la fonte: tr_testo cambierebbe le parole di un titolo che
    coincidono con un testo del programma)."""
    from app.i18n import tr_testo
    testo = tr_testo(a.dettaglio) if a.dettaglio else ""
    citazione = getattr(a, "citazione", "")
    return f"{testo} {citazione}".strip() if citazione else testo


#: Testi "cosa fare", uno per tipo di avviso. Scritti per chi usa il
#: programma, non per chi lo sviluppa.
AZIONI = {
    "non_supportato": N_("Scarica il file delle posizioni dal sito dell'emittente, seleziona "
                         "l'ETF nella tabella Portafoglio e usa 'Import manuale...'."),
    "errore": N_("Premi 'Aggiorna dati'. Se l'errore resta, verifica l'ISIN o usa "
                 "'Import manuale...' con il file scaricato dal sito dell'emittente."),
    "vecchio": N_("Premi 'Aggiorna dati'. Se la data non cambia, l'emittente non ha ancora "
                  "pubblicato una composizione più recente: il dato è l'ultimo disponibile."),
    "vecchio_manuale": N_("Dati da import manuale: scarica dal sito dell'emittente il file "
                          "delle posizioni più recente e ripeti 'Import manuale...' su questo "
                          "ETF."),
    "non_raggiunta": N_("Controlla la connessione a internet e premi 'Aggiorna dati'. "
                        "Nel frattempo sono mostrati gli ultimi dati salvati, con la loro data."),
    "in_ritardo": N_("Premi 'Aggiorna dati' per verificare se c'è una pubblicazione più "
                     "recente; altrimenti attendi la prossima pubblicazione dell'emittente."),
    "da_ricontrollare": N_("Premi 'Aggiorna dati' (F5)."),
    "data_ignota": N_("Nessuna azione possibile: la fonte non dichiara la data. Se hai "
                      "importato il file a mano, reimportalo indicando la data."),
    "escluso": N_("Nessuna azione necessaria: è una scelta prudente. Il file pubblicato non "
                  "descrive l'esposizione reale del fondo (replica sintetica o ibrida), "
                  "quindi l'importo resta fuori da società, paesi e settori."),
    "somma_pesi": N_("Nessuna azione: è ciò che l'emittente pubblica (liquidità o derivati "
                     "non elencati). La quota mancante resta 'Non classificato'."),
    "mensile": N_("Nessuna azione: l'emittente pubblica una volta al mese."),
    "cache": N_("Premi 'Aggiorna dati' per controllare le fonti online."),
    "copertura": N_("Nessuna azione necessaria: è ciò che le fonti pubblicano. Il dettaglio "
                    "per ETF è nella scheda 'Qualità dati'."),
    "ricostruiti": N_("Nessuna azione: il dettaglio, con le fonti usate per ogni ETF, è nella "
                      "scheda 'Qualità dati'."),
    "versione": N_("Chiudi questa versione e usa la più recente: è quella che ha scritto "
                   "per ultima i dati salvati."),
    "replica_non_dichiarata": N_("Nessuna azione necessaria. Apri il dettaglio dell'ETF (scheda "
                                 "«Fonti e qualità») per vedere fonte e natura del file."),
    "leva": N_("Apri il dettaglio dell'ETF: è escluso dalle aggregazioni (replica tramite swap) "
               "e la sua esposizione non va letta come quella di un ETF normale."),
    "quote": N_("Premi 'Aggiorna dati' con la connessione attiva. Se l'emittente non pubblica "
                "il valore della quota (NAV) in forma leggibile, fai doppio clic sulla colonna "
                "Importo della tabella Portafoglio e scrivi l'importo in euro."),
    # dalla 1.10.0: ETF forse chiusi o fusi (app/analytics/chiusure.py)
    "chiusura_catalogo": N_("Controlla sul sito dell'emittente o chiedi alla tua banca o al tuo "
                            "broker. Se il fondo è stato chiuso, il controvalore delle quote viene "
                            "rimborsato: togli l'ETF con 'Rimuovi'. Se è stato fuso, le quote "
                            "passano al fondo che lo assorbe: aggiungi quello con 'Aggiungi ETF' "
                            "e togli questo."),
    "chiusura_notizie": N_("Leggi la notizia in 'Notizie ETF', dove è in evidenza fra quelle sul "
                           "tuo portafoglio, e controlla sul sito dell'emittente: chiusure e "
                           "fusioni vengono comunicate ai detentori con un avviso ufficiale, di "
                           "solito alcune settimane prima."),
}

CATEGORIE = {
    "non_supportato": N_("Fonte non disponibile"),
    "errore": N_("Dati non disponibili"),
    "vecchio": N_("Freschezza dei dati"),
    "vecchio_manuale": N_("Freschezza dei dati"),
    "non_raggiunta": N_("Collegamento"),
    "in_ritardo": N_("Freschezza dei dati"),
    "da_ricontrollare": N_("Freschezza dei dati"),
    "data_ignota": N_("Freschezza dei dati"),
    "escluso": N_("ETF escluso"),
    "somma_pesi": N_("Qualità del file"),
    "mensile": N_("Freschezza dei dati"),
    "cache": N_("Collegamento"),
    "copertura": N_("Copertura"),
    "ricostruiti": N_("Dati ricostruiti"),
    "versione": N_("Programma"),
    "quote": N_("Importo dalle quote"),
    "replica_non_dichiarata": N_("Classificazione"),
    "leva": N_("Classificazione"),
    "chiusura_catalogo": N_("Chiusura o fusione"),
    "chiusura_notizie": N_("Chiusura o fusione"),
}


def _avviso(tipo: str, priorita: "Priorita", titolo: str, dettaglio: str = "",
            isin: str | None = None) -> "Avviso":
    return Avviso(priorita, titolo, dettaglio, isin,
                  azione=AZIONI.get(tipo, ""), categoria=CATEGORIE.get(tipo, ""), tipo=tipo)


# ------------------------------------------------ guasti delle fonti (dalla 1.14.0)
#: Avvisi che POSSONO indicare un guasto della fonte: dati non disponibili (download o file
#: non riusciti) e fonte non raggiunta (dati vecchi mostrati dalla cache). Mai gli altri:
#: nessuna fonte automatica, dati semplicemente vecchi o in ritardo, chiusure e fusioni,
#: avvisi informativi.
TIPI_GUASTO = ("errore", "non_raggiunta")

#: Messaggi (in italiano, come li scrive il programma) che NON sono un guasto della fonte,
#: anche dentro quei due tipi: l'ISIN non è riconosciuto da nessuna fonte automatica, è
#: sbagliato, i dati vengono dalla cache per scelta (Modalità offline) o non sono mai stati
#: scaricati, l'import manuale non è riuscito, o un errore del programma e non della fonte
#: (anche «errore inatteso» di app/providers/base.py e gli errori del PC, «[WinError 5]
#: Accesso negato», «[Errno 28] No space left on device»: disco, permessi, antivirus), o un
#: prodotto che non ha una composizione da scaricare (ETC Invesco a sottostante fisico).
_NON_GUASTI = (
    "Nessun emittente con fonte automatica",
    "Nessuna fonte automatica",
    "ISIN non valido",
    "Modalità offline",
    "Nessun dato salvato per questo ETF",
    "errore imprevisto",
    "errore inatteso",
    "[WinError",
    "[Errno",
    "simulazione interrotta",
    "Import manuale fallito",
    "File importato ma sospetto",
    "dell'import manuale",
    "Prodotto Invesco a sottostante fisico",
)
#: Problemi di collegamento: possono dipendere dalla connessione del PC e non dalla fonte
#: (rete assente, fonte lenta, robots.txt non raggiungibile). Prudenza: niente
#: segnalazione; la sentinella settimanale controlla comunque ogni emittente.
_COLLEGAMENTO = (
    "Errore di rete",
    "Richiesta fallita",
    "non è raggiungibile",
    "troppo lenta",
)


def emittenti_automatici() -> frozenset[str]:
    """I nomi degli emittenti con una fonte automatica (come li mostra il programma):
    quelli del registro, meno quelli che consentono solo l'import manuale."""
    from app.providers.registry import PROVIDER_CLASSES
    return frozenset(c.display_name for c in PROVIDER_CLASSES
                     if getattr(c, "solo_import_manuale", False) is not True)


def guasto_della_fonte(rep, stato: "Stato", *, offline: bool = False) -> GuastoFonte | None:
    """Dalla 1.14.0: l'avviso di questo ETF indica un guasto della sua fonte automatica?

    Scelta prudente: sì solo se tutte queste cose sono vere:

    * lo stato è «Errore» (dati non disponibili) o «Fonte non raggiunta» (cache mostrata);
    * l'ultimo aggiornamento è stato tentato davvero online (non in Modalità offline) ed è
      fallito (download fallito, file sospetto o illeggibile, risposta di errore);
    * l'ETF è di uno degli emittenti con fonte automatica (non UBS, WisdomTree,
      Xtrackers, import manuale);
    * il messaggio non dice che l'ISIN non ha una fonte automatica, che è un ISIN non
      valido, che si usa la cache per scelta, o un problema di collegamento che può
      dipendere dal PC (rete assente, fonte lenta).
    """
    if offline or stato not in (Stato.ERRORE, Stato.NON_RAGGIUNTA):
        return None
    if rep.status not in (FetchStatus.FAILED, FetchStatus.SUSPECT, FetchStatus.CACHED_STALE):
        return None
    emittente = (rep.provider or "").strip()
    if emittente not in emittenti_automatici():
        return None
    messaggio = (rep.message or "").strip()
    if any(x in messaggio for x in _NON_GUASTI + _COLLEGAMENTO):
        return None
    return GuastoFonte(emittente=emittente, dettaglio=messaggio)


@dataclass
class Riepilogo:
    etf: list[StatoETF] = field(default_factory=list)
    avvisi: list[Avviso] = field(default_factory=list)
    n_ok: int = 0
    n_attenzione: int = 0
    n_problema: int = 0
    valore_ok: float = 0.0
    valore_totale: float = 0.0
    ultimo_controllo: datetime | None = None
    controllo_piu_vecchio: datetime | None = None

    @property
    def quota_valore_ok(self) -> float:
        return 100.0 * self.valore_ok / self.valore_totale if self.valore_totale else 0.0

    @property
    def livello_generale(self) -> Livello:
        if any(a.priorita == Priorita.CRITICO for a in self.avvisi) or self.n_problema:
            return Livello.PROBLEMA
        if self.n_attenzione or any(a.priorita == Priorita.ALTO for a in self.avvisi):
            return Livello.ATTENZIONE
        return Livello.OK

    @property
    def n_critici(self) -> int:
        return sum(1 for a in self.avvisi if a.priorita == Priorita.CRITICO)


def _testo_motivo_esclusione(rep) -> str:
    bk = getattr(rep.basket_kind, "value", str(rep.basket_kind))
    return {
        "substitute_basket": N_("replica sintetica: il file è il paniere sostitutivo"),
        "hybrid_basket": N_("replica ibrida: il file è solo una componente"),
        "partial_component": N_("l'emittente pubblica più componenti, scaricata solo una"),
        "collateral": N_("pubblicato solo il collaterale dello swap"),
    }.get(bk, N_("composizione economica non verificabile"))


#: Oltre questo intervallo dall'ultimo controllo online, un dato "fresco"
#: viene comunque segnalato da ricontrollare: la fonte potrebbe aver gia'
#: pubblicato una composizione piu' recente.
CONTROLLO_MAX_ORE = 24.0


def valuta_etf(rep, *, today: date | None = None, now: datetime | None = None,
               offline: bool = False) -> StatoETF:
    """Stato dei dati di un singolo ETF (riga ETFReport dell'analisi)."""
    now = now or datetime.now()
    today = today or now.date()
    eta = rep.age_days
    if eta is None and rep.holdings_date:
        eta = (today - rep.holdings_date).days
    cadenza = getattr(rep, "cadence", "daily") or "daily"
    controllo = getattr(rep, "checked_at", None)
    dalla_cache = (rep.status == FetchStatus.CACHED_STALE
                   and (offline or "offline" in (rep.message or "").lower()))

    if rep.status == FetchStatus.NOT_SUPPORTED:
        stato = Stato.NON_SUPPORTATO
        dettaglio = rep.message or N_("Nessuna fonte automatica: usare l'import manuale.")
    elif rep.status in (FetchStatus.FAILED, FetchStatus.SUSPECT) or not rep.n_holdings:
        stato = Stato.ERRORE
        dettaglio = rep.message or N_("Nessun dato disponibile.")
    elif rep.status == FetchStatus.CACHED_STALE and not dalla_cache:
        stato = Stato.NON_RAGGIUNTA
        quando = data(rep.holdings_date) if rep.holdings_date else N_("data ignota")
        dettaglio = (N_("Mostrati i dati in cache (riferiti al {data}).").format(data=quando)
                     + " " + (rep.message or ""))
    elif eta is None:
        stato = Stato.DATA_IGNOTA
        dettaglio = N_("La fonte non dichiara la data delle posizioni.")
    else:
        lvl = SETTINGS.freshness.level(eta, cadenza)
        if lvl == "green":
            stato = (Stato.ULTIMA_PUBBLICAZIONE
                     if cadenza == "monthly" and eta > SETTINGS.freshness.green_max_days
                     else Stato.AGGIORNATO)
        elif lvl == "yellow":
            stato = Stato.IN_RITARDO
        else:
            stato = Stato.VECCHIO
        if cadenza == "monthly":
            dettaglio = (N_("Dati al {data} ({n} giorno), l'emittente pubblica una volta "
                            "al mese") if eta == 1 else
                         N_("Dati al {data} ({n} giorni), l'emittente pubblica una volta "
                            "al mese")).format(data=data(rep.holdings_date), n=eta)
        else:
            dettaglio = (N_("Dati al {data} ({n} giorno)") if eta == 1 else
                         N_("Dati al {data} ({n} giorni)")).format(data=data(rep.holdings_date),
                                                                   n=eta)
        if controllo:
            dettaglio += "; " + N_("fonte controllata il {data}").format(data=data_ora(controllo))
        else:
            dettaglio += "; " + N_("fonte mai controllata online da questa installazione")
        if dalla_cache:
            dettaglio += "; " + N_("dati letti dalla cache locale")
        if rep.status == FetchStatus.MANUAL:
            dettaglio += "; " + N_("import manuale")
        # Un dato recente non controllato da piu' di 24 ore potrebbe essere
        # gia' stato superato: lo si dice invece di mostrarlo in verde.
        if (LIVELLO_DI[stato] == Livello.OK and rep.status != FetchStatus.MANUAL
                and (controllo is None
                     or (now - controllo).total_seconds() / 3600.0 > CONTROLLO_MAX_ORE)):
            stato = Stato.DA_RICONTROLLARE
            dettaglio += ". " + N_("Premi 'Aggiorna dati' per verificare se c'è una "
                                   "pubblicazione più recente")
    escluso = bool(rep.n_holdings) and not rep.lookthrough_reliable
    return StatoETF(
        isin=rep.isin, nome=rep.name or rep.isin, emittente=rep.provider or "-",
        importo=rep.amount, data_dati=rep.holdings_date, eta_giorni=eta,
        cadenza=cadenza, ultimo_controllo=controllo, stato=stato,
        livello=LIVELLO_DI[stato], etichetta=ETICHETTE[stato], dettaglio=dettaglio.strip(),
        escluso=escluso, motivo_esclusione=_testo_motivo_esclusione(rep) if escluso else "",
    )


def _eur(v: float, cur: str) -> str:
    return importo(v, cur, 0)


def _avvisi_chiusura(r: Riepilogo, result, chiusure) -> None:
    """Dalla 1.10.0: ETF forse chiusi o fusi (segnali di app/analytics/chiusure.py)."""
    from app.analytics.chiusure import CATALOGO
    from app.i18n import lingua, tr
    from app.notizie.fonti import PER_CHIAVE
    nomi = {e.isin: e.name for e in result.etfs}
    for s in chiusure or []:
        nome_etf = nomi.get(s.isin) or ""
        nome = s.isin if nome_etf in ("", s.isin) else f"{s.isin} {nome_etf[:40].rstrip()}"
        if s.fonte == CATALOGO:
            r.avvisi.append(_avviso(
                "chiusura_catalogo", Priorita.ALTO,
                N_("{nome}: non più nel catalogo dell'emittente").format(nome=nome),
                N_("Manca nell'ultima lettura completa del catalogo di {emittente} ({data}); "
                   "c'era nella lettura del {data_prima}. Di solito vuol dire che il fondo è "
                   "stato chiuso (liquidato), fuso in un altro fondo o ritirato dalla "
                   "vendita.").format(emittente=s.emittente or "-", data=data(s.letto_il.date()),
                                      data_prima=data(s.visto_il.date())),
                s.isin))
            continue
        if not s.notizie:
            continue
        n = len(s.notizie)
        titolo = (N_("{nome}: una notizia parla di chiusura o fusione") if n == 1 else
                  N_("{nome}: {n} notizie parlano di chiusura o fusione"))
        dettaglio = (N_("La notizia cita questo ETF e parla di chiusura, liquidazione o fusione: "
                        "leggila per capire se lo riguarda davvero (il programma riconosce le "
                        "parole, non il significato).") if n == 1 else
                     N_("Le notizie citano questo ETF e parlano di chiusura, liquidazione o "
                        "fusione: leggile per capire se lo riguardano davvero (il programma "
                        "riconosce le parole, non il significato)."))
        citate = []
        for nz in s.notizie[:3]:
            f = PER_CHIAVE.get(nz.fonte)
            # titolo della notizia com'è, nome della fonte con tr (mai tr_testo: vedi fonti);
            # virgolette e separatori secondo la lingua dell'interfaccia
            fonte = tr(f.nome) if f is not None else nz.fonte
            if nz.data:
                citate.append(tr("«{titolo}» ({fonte}, {data})", titolo=nz.titolo, fonte=fonte,
                                 data=data(nz.data.astimezone().date())))
            else:
                citate.append(tr("«{titolo}» ({fonte})", titolo=nz.titolo, fonte=fonte))
        a = _avviso("chiusura_notizie", Priorita.MEDIO, titolo.format(nome=nome, n=n), dettaglio,
                    s.isin)
        separatore = " ; " if lingua() == "fr" else "; "      # tipografia francese
        a.citazione = separatore.join(citate) + (separatore + "…" if n > 3 else "")
        r.avvisi.append(a)


def riepiloga(result, *, today: date | None = None, now: datetime | None = None,
              offline: bool = False, newer_db_version: str | None = None,
              quote: list | None = None, chiusure: list | None = None) -> Riepilogo:
    """Costruisce il riepilogo del centro di controllo da un AnalysisResult.

    quote (dalla 1.5.0): posizioni indicate in numero di quote il cui importo
    non è stato calcolato dal NAV o è calcolato da un NAV vecchio, come
    restituite da PortfolioService.quote_da_segnalare().

    chiusure (dalla 1.10.0): SegnaleChiusura di ETF forse chiusi o fusi, come
    restituiti da PortfolioService.segnali_chiusura().
    """
    now = now or datetime.now()
    today = today or now.date()
    cur = getattr(result, "currency", "EUR")
    r = Riepilogo(valore_totale=result.portfolio_value)
    for rep in result.etfs:
        s = valuta_etf(rep, today=today, now=now, offline=offline)
        r.etf.append(s)
        if s.livello == Livello.OK:
            r.n_ok += 1
            r.valore_ok += rep.amount
        elif s.livello == Livello.ATTENZIONE:
            r.n_attenzione += 1
        else:
            r.n_problema += 1
        if s.ultimo_controllo:
            r.ultimo_controllo = max(filter(None, [r.ultimo_controllo, s.ultimo_controllo]))
            r.controllo_piu_vecchio = min(filter(None, [r.controllo_piu_vecchio,
                                                        s.ultimo_controllo]))

        nome = s.isin if s.nome in ("", s.isin) else f"{s.isin} {s.nome[:40].rstrip()}"
        manuale = rep.status == FetchStatus.MANUAL
        if s.stato == Stato.NON_SUPPORTATO:
            r.avvisi.append(_avviso("non_supportato", Priorita.CRITICO,
                                   N_("{nome}: nessuna fonte automatica").format(nome=nome),
                                   N_("{importo} non analizzati. {dettaglio}").format(
                                       importo=_eur(rep.amount, cur), dettaglio=s.dettaglio),
                                   s.isin))
        elif s.stato == Stato.ERRORE:
            r.avvisi.append(_avviso("errore", Priorita.CRITICO,
                                   N_("{nome}: dati non disponibili").format(nome=nome),
                                   N_("{importo} non analizzati. {dettaglio}").format(
                                       importo=_eur(rep.amount, cur), dettaglio=s.dettaglio),
                                   s.isin))
            # dalla 1.14.0: «Segnala un problema» accanto ai soli guasti della fonte
            r.avvisi[-1].guasto = guasto_della_fonte(rep, s.stato, offline=offline)
        elif s.stato == Stato.VECCHIO:
            r.avvisi.append(_avviso("vecchio_manuale" if manuale else "vecchio",
                                    Priorita.ALTO, N_("{nome}: dati vecchi").format(nome=nome),
                                   s.dettaglio, s.isin))
        elif s.stato == Stato.NON_RAGGIUNTA:
            r.avvisi.append(_avviso("non_raggiunta", Priorita.ALTO,
                                    N_("{nome}: fonte non raggiunta").format(nome=nome),
                                   s.dettaglio, s.isin))
            r.avvisi[-1].guasto = guasto_della_fonte(rep, s.stato, offline=offline)
        elif s.stato == Stato.IN_RITARDO:
            r.avvisi.append(_avviso("vecchio_manuale" if manuale else "in_ritardo",
                                    Priorita.MEDIO,
                                    N_("{nome}: dati in ritardo").format(nome=nome),
                                   s.dettaglio, s.isin))
        elif s.stato == Stato.DA_RICONTROLLARE and not offline:
            r.avvisi.append(_avviso("da_ricontrollare", Priorita.MEDIO,
                                    N_("{nome}: fonte da ricontrollare").format(nome=nome),
                                   s.dettaglio, s.isin))
        elif s.stato == Stato.DATA_IGNOTA:
            r.avvisi.append(_avviso("data_ignota", Priorita.MEDIO,
                                    N_("{nome}: data dei dati non dichiarata").format(nome=nome),
                                   s.dettaglio, s.isin))
        if s.escluso:
            r.avvisi.append(_avviso(
                "escluso", Priorita.MEDIO,
                N_("{nome}: escluso dalle aggregazioni").format(nome=nome),
                N_("{importo} non scomposti per società/paese/settore: {motivo}.").format(
                    importo=_eur(rep.amount, cur), motivo=s.motivo_esclusione), s.isin))
        if rep.n_holdings and rep.lookthrough_reliable and rep.sum_weights:
            if rep.sum_weights < 97.0 or rep.sum_weights > 103.0:
                r.avvisi.append(_avviso(
                    "somma_pesi", Priorita.INFO,
                    N_("{nome}: somma dei pesi {somma}").format(
                        nome=nome, somma=percentuale(rep.sum_weights, 2)),
                    N_("La parte mancante (liquidità, derivati non elencati) resta non "
                       "classificata: non viene ridistribuita."), s.isin))
        # Dalla 1.6.0: classificazioni da tenere d'occhio
        if (rep.n_holdings and rep.lookthrough_reliable and not manuale
                and getattr(rep, "replication", "unknown") == "unknown"):
            r.avvisi.append(_avviso(
                "replica_non_dichiarata", Priorita.INFO,
                N_("{nome}: metodo di replica non dichiarato").format(nome=nome),
                N_("Nessuna fonte letta dichiara se il fondo è fisico o sintetico. Il file è "
                   "composto da titoli reali e non contraddice l'indice, quindi è usato come "
                   "portafoglio del fondo; la scheda del fondo spiega da dove viene ogni dato."),
                s.isin))
        from app.analytics.leva import leggi_leva
        lv = leggi_leva(rep.name)
        if lv is not None:
            r.avvisi.append(_avviso(
                "leva", Priorita.MEDIO,
                N_("{nome}: prodotto {descrizione}").format(nome=nome, descrizione=lv.descrizione),
                N_("Esposizione con segno e moltiplicatore giornaliero: può superare il 100% del "
                   "valore investito o essere negativa. Non è sommata come un ETF normale."),
                s.isin))
        if s.cadenza == "monthly" and s.stato == Stato.ULTIMA_PUBBLICAZIONE:
            r.avvisi.append(_avviso(
                "mensile", Priorita.INFO, N_("{nome}: dati mensili").format(nome=nome),
                N_("È l'ultima composizione pubblicata dall'emittente; la prossima "
                   "arriverà dopo la fine del mese."), s.isin))

    if offline:
        da_ricontrollare = sum(1 for e in r.etf if e.stato == Stato.DA_RICONTROLLARE)
        r.avvisi.append(_avviso(
            "cache", Priorita.ALTO if da_ricontrollare else Priorita.INFO,
            N_("Dati letti dalla cache locale"),
            N_("In questa sessione le fonti non sono state interrogate: ogni ETF mostra la "
               "data dei propri dati e dell'ultimo controllo online.")
            + (" " + (N_("{n} ETF non è stato controllato nelle ultime 24 ore: "
                         "premi 'Aggiorna dati'.") if da_ricontrollare == 1 else
                      N_("{n} ETF non sono stati controllati nelle ultime 24 ore: "
                         "premi 'Aggiorna dati'.")).format(n=da_ricontrollare)
               if da_ricontrollare else "")))
    # Dalla 1.7.0 copertura e parte analizzata hanno lo STESSO denominatore,
    # la parte azionaria (come nella Dashboard). Prima la parte analizzata era
    # sul totale e la copertura sulla sola parte azionaria: con ETF
    # obbligazionari in portafoglio l'avviso scattava senza motivo (anche
    # "il 100% non ha il paese" con un portafoglio solo obbligazionario).
    base = getattr(result, "equity_base", result.portfolio_value) or 0.0
    if result.portfolio_value and base > 0:
        analizzato_az = (getattr(result, "equity_analysed_value", result.analysed_value)
                         if getattr(result, "bond_value", 0.0) > 0 else result.analysed_value)
        analizzato = 100.0 * analizzato_az / base
        from app.analytics.aggregation import BOND_NO_SECTOR
        obblig = sum(b.exposure for b in getattr(result, "sectors", [])
                     if b.label == BOND_NO_SECTOR)
        cov_settori = result.coverage_sector + 100.0 * obblig / base
        azionaria = getattr(result, "bond_value", 0.0) > 0
        for titolo, spiegazione, cov in (
                (N_("Copertura paesi {quota}"),
                 N_("Del {analizzato} della parte azionaria analizzato, il {quota} non ha il "
                    "paese dichiarato (resta 'Non classificato').") if azionaria else
                 N_("Del {analizzato} analizzato, il {quota} non ha il paese dichiarato "
                    "(resta 'Non classificato')."),
                 result.coverage_country),
                (N_("Copertura settori {quota}"),
                 N_("Del {analizzato} della parte azionaria analizzato, il {quota} non ha il "
                    "settore dichiarato (resta 'Non classificato').") if azionaria else
                 N_("Del {analizzato} analizzato, il {quota} non ha il settore dichiarato "
                    "(resta 'Non classificato')."),
                 cov_settori)):
            # Si confronta con la parte analizzata, altrimenti un ETF escluso
            # (gia' segnalato) farebbe scattare anche questo.
            if analizzato - cov > 5.0:
                r.avvisi.append(_avviso(
                    "copertura", Priorita.MEDIO, titolo.format(quota=percentuale(cov, 1)),
                    spiegazione.format(analizzato=percentuale(analizzato, 1),
                                       quota=percentuale(analizzato - cov, 1))))
    if result.portfolio_value:
        dc = getattr(result, "derived_country_exposure", 0.0)
        ds = getattr(result, "derived_sector_exposure", 0.0)
        if dc or ds:
            r.avvisi.append(_avviso(
                "ricostruiti", Priorita.INFO, N_("Paese/settore ricostruiti da altri emittenti"),
                N_("Paese su {paese}, settore su {settore}: dati pubblicati da "
                   "altri emittenti per lo stesso titolo (abbinamento per ISIN), dichiarati "
                   "nella scheda Qualità dati.").format(paese=_eur(dc, cur),
                                                        settore=_eur(ds, cur))))
    for q in quote or []:
        nome = q["isin"] if q.get("nome") in (None, "", q["isin"]) else f"{q['isin']} {q['nome'][:40].rstrip()}"
        quante = numero(q["quote"], 4).rstrip("0").rstrip(separatore_decimale())
        if q.get("data_nav") is None:
            usato = (N_("Nell'analisi l'ETF vale {importo}, l'importo inserito o "
                        "calcolato l'ultima volta.").format(importo=_eur(q['importo'], cur))
                     if q["importo"] > 0 else
                     N_("Nell'analisi l'ETF vale 0: non entra nei totali finché l'importo non "
                        "si può calcolare."))
            r.avvisi.append(_avviso(
                "quote", Priorita.ALTO if q["importo"] <= 0 else Priorita.MEDIO,
                N_("{nome}: importo dalle quote non calcolato").format(nome=nome),
                (N_("Quote: {n}.").format(n=quante) + " " + (q.get('messaggio') or '')
                 + " " + usato).replace("  ", " ").strip(),
                q["isin"]))
        else:
            r.avvisi.append(_avviso(
                "quote", Priorita.MEDIO,
                N_("{nome}: importo dalle quote non aggiornato").format(nome=nome),
                (N_("Quote: {n}; l'importo ({importo}) è calcolato dal NAV del {data}.").format(
                    n=quante, importo=_eur(q['importo'], cur), data=data(q['data_nav']))
                 + " " + (q.get('messaggio') or '')).strip(), q["isin"]))
    _avvisi_chiusura(r, result, chiusure)
    if newer_db_version:
        r.avvisi.append(_avviso(
            "versione", Priorita.ALTO,
            N_("Database scritto da una versione più recente ({versione})").format(
                versione=newer_db_version),
            N_("Stai usando una versione meno recente del programma sugli stessi dati: "
               "usa la versione più recente.")))
    r.avvisi.sort(key=lambda a: (a.priorita, a.titolo))
    return r
