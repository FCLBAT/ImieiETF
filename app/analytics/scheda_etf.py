"""Scheda di dettaglio di un singolo ETF (dalla 1.4.0).

Tutto quello che la finestra "Dettaglio ETF" mostra viene costruito qui,
senza Qt, così si può provare senza interfaccia:

  * DESCRIZIONE: che tipo di investimento è, con le parole dell'emittente
    (obiettivo dichiarato) e i suoi dati chiave (indice, replica, costi,
    proventi, patrimonio, duration...), più una sintesi calcolata dalle
    posizioni ("1.250 titoli, i primi 10 pesano il 25%...");
  * COMPOSIZIONE: per un ETF azionario posizioni, paesi e settori; per uno
    obbligazionario titoli, paesi, tipo di emittente, scadenze, valute e
    rating. Gli euro sono quelli dell'utente: importo x peso.

La composizione si mostra SOLO quando il file dell'emittente è davvero il
portafoglio del fondo (replica fisica, o file fatto di titoli reali quando
l'emittente non dichiara la replica). Per un ETF sintetico o ibrido il file
è il paniere di garanzia: mostrarlo come "composizione" sarebbe falso, e la
scheda lo dice.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from app.analytics.classe import EsitoClasse, classifica, quote_composizione
from app.analytics.normalization import (
    categoria_obbligazionaria_it, paese_it, settore_it,
)
from app.analytics.obbligazioni import AnalisiObbligazionaria, analizza
from app.i18n import N_
from app.models.core import AssetType, ClasseETF, ReplicationMethod

NON_CLASSIFICATO = N_("Non classificato")
#: riga dei settori per le obbligazioni (come aggregation.BOND_NO_SECTOR)
_OBBLIGAZIONI_SENZA_SETTORE = N_("Obbligazioni (settore non applicabile)")


@dataclass
class RigaPosizione:
    nome: str
    peso: float                     # % del fondo
    valore: float                   # euro dell'utente
    isin: str | None = None
    ticker: str | None = None
    paese: str | None = None        # in italiano
    settore: str | None = None      # in italiano (azioni) o tipo di emittente (obbligazioni)
    tipo: str = ""                  # Azione, Obbligazione, Liquidita'...
    valuta: str | None = None
    scadenza: date | None = None
    cedola: float | None = None
    rating: str | None = None
    completato: bool = False        # paese/settore/dati ricostruiti da altri emittenti


@dataclass
class VoceScheda:
    etichetta: str                  # gia' in italiano
    peso: float                     # % del fondo
    valore: float                   # euro dell'utente


@dataclass
class SchedaETF:
    isin: str
    nome: str
    emittente: str
    importo: float
    classe: EsitoClasse
    data_posizioni: date | None = None
    eta_giorni: int | None = None
    n_posizioni: int = 0
    somma_pesi: float = 0.0
    fonte_url: str | None = None
    metodo: str | None = None
    replica_dichiarata: str | None = None
    composizione_mostrata: bool = False
    motivo_non_mostrata: str = ""
    sintesi: list[str] = field(default_factory=list)          # frasi in italiano
    obiettivo: str | None = None
    lingua_obiettivo: str | None = None
    punti_chiave: list[str] = field(default_factory=list)
    descrizione_indice: str | None = None
    dati_chiave: list[tuple[str, str]] = field(default_factory=list)
    fonte_profilo: str | None = None
    profilo_letto_il: object | None = None
    #: pagina web del fondo da aprire nel browser (None se il programma non la conosce:
    #: per alcuni emittenti le fonti sono servizi dati, non pagine)
    pagina_web: str | None = None
    # composizione
    posizioni: list[RigaPosizione] = field(default_factory=list)
    paesi: list[VoceScheda] = field(default_factory=list)
    settori: list[VoceScheda] = field(default_factory=list)       # azioni: GICS
    obbligazioni: AnalisiObbligazionaria | None = None
    categorie: list[VoceScheda] = field(default_factory=list)     # obbligazioni
    scadenze: list[VoceScheda] = field(default_factory=list)
    valute: list[VoceScheda] = field(default_factory=list)
    rating: list[VoceScheda] = field(default_factory=list)
    rating_da_pagina: bool = False
    quota_primi_10: float | None = None
    quota_liquidita: float = 0.0                              # cassa e derivati, % del fondo
    avvisi: list[str] = field(default_factory=list)
    # ---- dalla 1.6.0: identita', replica, natura e qualita' dei dati ----------
    classe_quota: str | None = None          # share class (Acc, Dist, ...)
    ticker: str | None = None
    mercato: str | None = None               # borsa di quotazione, se nota
    valuta: str | None = None
    domicilio: str | None = None
    benchmark: str | None = None
    replica: object | None = None            # app.analytics.replica.ReplicaDeterminata
    tipo_composizione: object | None = None  # app.analytics.composizione.TipoComposizione
    disponibilita: object | None = None      # Disponibilita
    motivo_disponibilita: str = ""
    qualita: object | None = None            # GiudizioQualita
    data_download: object | None = None      # datetime dell'acquisizione del file
    ultimo_controllo: object | None = None   # datetime dell'ultima verifica online riuscita
    ultimo_tentativo: object | None = None   # datetime dell'ultimo tentativo
    esito_ultimo_controllo: str | None = None
    errore_ultimo_controllo: str | None = None
    stato_dati: str = ""                     # stato del centro di controllo (etichetta)
    peso_portafoglio: float | None = None    # % del portafoglio
    leva: object | None = None               # app.analytics.leva.Leva
    #: righe del file che NON sono l'esposizione economica (paniere sostitutivo,
    #: collaterale, componente parziale): consultabili a parte, mai aggregate
    posizioni_detenute: list[RigaPosizione] = field(default_factory=list)
    paesi_detenuti: list[VoceScheda] = field(default_factory=list)
    settori_detenuti: list[VoceScheda] = field(default_factory=list)
    #: ripartizione pubblicata dall'emittente (indice o fondo), con data e fonte
    ripartizione: object | None = None
    avvertenze_replica: list[str] = field(default_factory=list)
    anomalie: list[str] = field(default_factory=list)
    #: quota del fondo con paese o settore ripreso da altri emittenti (%)
    quota_ricostruita: float = 0.0

    @property
    def obbligazionario(self) -> bool:
        return self.classe.classe.parte == "obbligazioni"

    @property
    def indice_pubblicato(self):
        """Ripartizione dell'INDICE pubblicata dall'emittente, se c'è."""
        from app.emittente.modelli import RIF_INDICE
        r = self.ripartizione
        if r is not None and getattr(r, "riferimento", None) == RIF_INDICE and (
                getattr(r, "paesi", None) or getattr(r, "settori", None)):
            return r
        return None


_TIPI = {
    AssetType.EQUITY: N_("Azione"), AssetType.BOND: N_("Obbligazione"),
    AssetType.CASH: N_("Liquidità"),
    AssetType.FUTURE: N_("Future/derivato"), AssetType.SWAP: N_("Swap"),
    AssetType.DERIVATIVE: N_("Derivato"), AssetType.COLLATERAL: N_("Collaterale"),
    AssetType.RECEIVABLE: N_("Credito"), AssetType.PAYABLE: N_("Debito"),
    AssetType.FUND: N_("Fondo"),
    AssetType.OTHER: N_("Altro"), AssetType.UNKNOWN: N_("Non dichiarato"),
}


def _num(v: float | None, decimali: int = 2, suffisso: str = "") -> str:
    from app.utils.formato import numero
    return "" if v is None else numero(v, decimali) + suffisso


def _data(d) -> str:
    from app.utils.formato import data
    return data(d)


def _dati_chiave(prof, meta) -> list[tuple[str, str]]:
    from app.emittente.profilo import in_italiano
    righe: list[tuple[str, str]] = []

    def add(etichetta, valore):
        if valore not in (None, "", []):
            testo = str(valore)
            # "fisica", "accumulazione": in tabella con l'iniziale maiuscola
            righe.append((etichetta, testo[:1].upper() + testo[1:]))

    from app.utils.formato import percentuale
    if prof is not None:
        from app.emittente.profilo import nome_pulito
        add(N_("Indice replicato"), nome_pulito(prof.indice))
        add(N_("Classe di attivo (dichiarata)"), in_italiano(prof.classe))
        add(N_("Sottoclasse"), prof.sotto_classe)
        add(N_("Area"), prof.area)
        add(N_("Replica (dichiarata)"), in_italiano(prof.replica))
        add(N_("Metodo di replica"), in_italiano(prof.metodo_replica))
        add(N_("Uso dei proventi"), in_italiano(prof.proventi))
        add(N_("Frequenza di distribuzione"), in_italiano(prof.frequenza_distribuzione))
        add(N_("Costi correnti (TER)"),
            (percentuale(prof.ter, 2) + (f" ({prof.fonte_ter})"
                                         if getattr(prof, "fonte_ter", None) else ""))
            if prof.ter is not None else None)
        if prof.patrimonio is not None:
            valuta = prof.valuta_patrimonio or ""
            if prof.data_patrimonio:
                modello = (N_("{importo} milioni {valuta} (al {data})") if valuta.strip()
                           else N_("{importo} milioni (al {data})"))
            else:
                modello = (N_("{importo} milioni {valuta}") if valuta.strip()
                           else N_("{importo} milioni"))
            add(N_("Patrimonio del fondo"),
                modello.format(importo=_num(prof.patrimonio, 1), valuta=valuta.strip(),
                               data=_data(prof.data_patrimonio)))
        add(N_("Data di lancio"), _data(prof.data_lancio))
        add(N_("Domicilio"), in_italiano(prof.domicilio))
        add(N_("Valuta"), prof.valuta)
        add(N_("Numero di posizioni (dichiarato)"), prof.n_posizioni)
        data_metriche = _data(prof.data_metriche) if prof.data_metriche else ""

        def _al(valore: str) -> str:
            """'2,50 anni' -> '2,50 anni (al 30/09/2026)' se la data delle metriche c'è."""
            return (N_("{valore} (al {data})").format(valore=valore, data=data_metriche)
                    if data_metriche else valore)
        if prof.duration is not None:
            add(N_("Duration {tipo}").format(tipo=prof.tipo_duration).strip()
                if prof.tipo_duration else N_("Duration"),
                _al(N_("{n} anni").format(n=_num(prof.duration, 2))))
        if prof.rendimento is not None:
            add(N_("Rendimento {tipo}").format(tipo=prof.tipo_rendimento).strip()
                if prof.tipo_rendimento else N_("Rendimento"),
                _al(percentuale(prof.rendimento, 2)))
        if prof.cedola_media is not None:
            add(N_("Cedola media"), _al(percentuale(prof.cedola_media, 2)))
        if prof.scadenza_media is not None:
            add(N_("Scadenza media"), _al(N_("{n} anni").format(n=_num(prof.scadenza_media, 2))))
        add(N_("Qualità media del credito"), prof.qualita_media)
        if prof.pe is not None:
            add(N_("Prezzo/utili (P/E)"), _num(prof.pe, 2))
        if prof.pb is not None:
            add(N_("Prezzo/valore contabile (P/B)"), _num(prof.pb, 2))
    if meta is not None:
        nomi = {r[0] for r in righe}
        if "Costi correnti (TER)" not in nomi and meta.ter is not None:
            add(N_("Costi correnti (TER)"), percentuale(meta.ter, 2))
        if "Domicilio" not in nomi:
            add(N_("Domicilio"), in_italiano(meta.domicile))
        if "Valuta" not in nomi:
            add(N_("Valuta"), meta.currency)
        add(N_("Ticker"), meta.ticker)
    return righe


#: Indirizzi di servizi dati (API) che il programma interroga, ma che non sono
#: pagine da leggere nel browser: alcuni rispondono solo a richieste POST.
_SERVIZI_DATI = ("/api/", "/mapi/", "graphql", "fundsmarketinghandler", "pcf-xls",
                 "/fund-data/", "/download/document/", "get-product-data", "get-fund-document")


def e_pagina_web(url) -> bool:
    """Vero se `url` è una pagina web del fondo (non un servizio dati o un file)."""
    if not url or not str(url).lower().startswith(("http://", "https://")):
        return False
    u = str(url).lower()
    if any(m in u for m in _SERVIZI_DATI):
        return False
    return not u.split("?", 1)[0].rstrip("/").endswith((".json", ".csv", ".xls", ".xlsx",
                                                        ".pdf", ".zip"))


def apribile_nel_browser(url) -> bool:
    """Vero se aprire `url` nel browser mostra o scarica qualcosa (non è un servizio
    che risponde solo a richieste POST del programma, come Amundi, UBS e Vanguard)."""
    if not url or not str(url).lower().startswith(("http://", "https://")):
        return False
    u = str(url).lower()
    return not any(m in u for m in ("/mapi/", "graphql"))


def _ordina_voci(diz: dict[str, float], importo: float,
                 in_fondo: tuple[str, ...] = (NON_CLASSIFICATO,)) -> list[VoceScheda]:
    voci = [VoceScheda(k, v, importo * v / 100.0) for k, v in diz.items() if abs(v) > 1e-12]
    voci.sort(key=lambda x: (x.etichetta in in_fondo, -x.peso))
    return voci


def _righe_posizioni(snap, importo: float, obbligazionario: bool) -> list[RigaPosizione]:
    from app.models.core import DataOrigin
    out = []
    for h in sorted(snap.holdings, key=lambda h: -h.weight):
        bond = h.asset_type == AssetType.BOND or (
            obbligazionario and h.asset_type == AssetType.UNKNOWN)
        paese = (h.country_normalized and paese_it(h.country_normalized)) or None
        if bond and paese is None:
            from app.analytics.obbligazioni import paese_obbligazione
            p = paese_obbligazione(h)
            paese = paese_it(p) if p else None
        out.append(RigaPosizione(
            nome=" ".join(str(h.name or "").split()), peso=h.weight,
            valore=importo * h.weight / 100.0,
            isin=h.security_isin, ticker=h.ticker, paese=paese,
            settore=(categoria_obbligazionaria_it(h.bond_sector) if bond and h.bond_sector
                     else (settore_it(h.sector_normalized) or None)),
            tipo=_TIPI.get(h.asset_type, h.asset_type.value), valuta=h.currency,
            scadenza=h.maturity, cedola=h.coupon, rating=h.rating,
            completato=DataOrigin.DERIVED in (h.country_origin, h.sector_origin,
                                              h.bond_sector_origin, h.maturity_origin,
                                              h.rating_origin)))
    return out


def _voci_paesi_settori(holdings, importo: float, azionario_dichiarato: bool
                        ) -> tuple[list[VoceScheda], list[VoceScheda]]:
    paesi: dict[str, float] = {}
    settori: dict[str, float] = {}
    for h in holdings:
        if not h.is_security():
            continue
        if h.asset_type == AssetType.BOND and not azionario_dichiarato:
            continue
        p = paese_it(h.country_normalized) if h.country_normalized else NON_CLASSIFICATO
        paesi[p] = paesi.get(p, 0.0) + h.weight
        if h.asset_type == AssetType.BOND:
            st = _OBBLIGAZIONI_SENZA_SETTORE
        else:
            st = settore_it(h.sector_normalized) if h.sector_normalized else NON_CLASSIFICATO
        settori[st] = settori.get(st, 0.0) + h.weight
    return (_ordina_voci(paesi, importo),
            _ordina_voci(settori, importo,
                         (NON_CLASSIFICATO, _OBBLIGAZIONI_SENZA_SETTORE)))


def _completa_identita(s: "SchedaETF", snap, meta, profilo, controllo, ripartizione,
                       oggi: date) -> None:
    """Campi della 1.6.0: identità, replica, natura e qualità dei dati."""
    from app.analytics.composizione import (
        disponibilita, giudica_qualita, tipo_composizione,
    )
    from app.analytics.leva import leggi_leva
    from app.analytics.replica import determina_replica
    from app.models.core import FetchStatus
    if meta is not None:
        s.classe_quota = meta.share_class if meta.share_class not in ("-", "- ") else None
        s.ticker = meta.ticker
        s.valuta = meta.currency
        s.domicilio = meta.domicile
    if profilo is not None:
        from app.emittente.profilo import nome_pulito
        s.benchmark = nome_pulito(profilo.indice) if profilo.indice else None
        s.valuta = s.valuta or profilo.valuta
        s.domicilio = s.domicilio or profilo.domicilio
    if ripartizione is not None and getattr(ripartizione, "benchmark", None) and not s.benchmark:
        s.benchmark = ripartizione.benchmark
    s.ripartizione = ripartizione
    s.replica = determina_replica(meta, profilo)
    s.leva = leggi_leva(s.nome)
    if controllo:
        s.ultimo_controllo = controllo.get("last_ok")
        s.ultimo_tentativo = controllo.get("last_attempt")
        s.esito_ultimo_controllo = controllo.get("last_status")
        s.errore_ultimo_controllo = controllo.get("last_error")
    if snap is None or not snap.n_holdings:
        s.tipo_composizione = None
        s.disponibilita, s.motivo_disponibilita = disponibilita(0, 0.0, None, None)
        s.qualita = giudica_qualita(status=FetchStatus.FAILED, n_holdings=0, somma_pesi=0.0,
                                    basket_kind=None, livello_freschezza=None)
        return
    s.data_download = snap.download_timestamp
    if snap.checked_at and (s.ultimo_controllo is None or snap.checked_at > s.ultimo_controllo):
        s.ultimo_controllo = snap.checked_at
    s.tipo_composizione = tipo_composizione(snap.basket_kind, snap.replication)
    s.disponibilita, s.motivo_disponibilita = disponibilita(
        snap.n_holdings, snap.sum_weights, snap.basket_kind, snap.status)
    from app.models.core import DataOrigin
    ricostruita = sum(h.weight for h in snap.holdings
                      if DataOrigin.DERIVED in (h.country_origin, h.sector_origin))
    s.quota_ricostruita = ricostruita
    livello = None
    if s.eta_giorni is not None:
        from app.config import SETTINGS, cadence_for
        lvl = SETTINGS.freshness.level(s.eta_giorni, cadence_for(s.emittente))
        livello = {"green": "ok", "yellow": "attenzione", "red": "problema"}.get(lvl)
    elif snap.holdings_date is None:
        livello = "attenzione"
    s.qualita = giudica_qualita(
        status=snap.status, n_holdings=snap.n_holdings, somma_pesi=snap.sum_weights,
        basket_kind=snap.basket_kind, livello_freschezza=livello,
        quota_ricostruita=ricostruita, manuale=snap.status == FetchStatus.MANUAL)
    # anomalie numeriche osservate nel file (nessuna correzione: solo dette)
    if snap.sum_weights and not 97.0 <= snap.sum_weights <= 103.0:
        s.anomalie.append(N_("Somma dei pesi {somma}: la differenza da 100% è "
                             "liquidità, derivati o posizioni non pubblicate; non viene "
                             "ridistribuita.").format(somma=f"{snap.sum_weights:.2f}%"))
    negativi = [h for h in snap.holdings if h.weight < 0]
    if negativi:
        s.anomalie.append((N_("{n} riga con peso negativo ({somma}): posizione corta, derivato "
                              "o debito, mostrata con il suo segno.") if len(negativi) == 1 else
                           N_("{n} righe con peso negativo (somma "
                              "{somma}): posizioni corte, "
                              "derivati o debiti, mostrate con il loro segno.")).format(
                                 n=len(negativi),
                                 somma=f"{sum(h.weight for h in negativi):.3f}%"))
    chiavi = {}
    for h in snap.holdings:
        k = (h.security_isin or "", (h.name or "").strip().upper(), h.asset_type)
        if h.security_isin:
            chiavi[k] = chiavi.get(k, 0) + 1
    doppi = sum(1 for n in chiavi.values() if n > 1)
    if doppi:
        s.anomalie.append((N_("{n} titolo compare su più righe con lo stesso ISIN (per "
                              "esempio quote in valute diverse o lotti distinti): le righe sono "
                              "tenute separate come le pubblica l'emittente e sommate nelle "
                              "aggregazioni per titolo.") if doppi == 1 else
                           N_("{n} titoli compaiono su più righe con lo stesso ISIN (per "
                              "esempio quote in valute diverse o lotti distinti): le righe sono "
                              "tenute separate come le pubblica l'emittente e sommate nelle "
                              "aggregazioni per titolo.")).format(n=doppi))
    if snap.holdings_date is None:
        s.anomalie.append(N_("La fonte non dichiara la data delle posizioni."))
    if s.replica is not None and s.replica.in_conflitto:
        s.anomalie.append(s.replica.spiegazione)


def _avvertenze_replica(s: "SchedaETF", snap) -> list[str]:
    from app.models.core import ReplicationMethod
    rep = s.replica.metodo if s.replica is not None else ReplicationMethod.UNKNOWN
    snap_rep = snap.replication if snap is not None else ReplicationMethod.UNKNOWN
    if ReplicationMethod.SYNTHETIC in (rep, snap_rep):
        out = [
            N_("Replica sintetica: il rendimento dell'indice è ottenuto con uno swap con una "
               "controparte. I titoli che il fondo detiene (paniere sostitutivo) e il collaterale "
               "dello swap possono essere molto diversi dall'indice: altri paesi, altri settori, "
               "altre aziende."),
            N_("Per questo il programma NON usa quei titoli come esposizione: l'ETF resta fuori "
               "da aziende, paesi e settori del portafoglio. Il patrimonio detenuto si consulta "
               "nella scheda «Patrimonio detenuto»; se l'emittente pubblica la ripartizione "
               "dell'indice, è nella scheda «Indice di riferimento» come approssimazione, con la "
               "sua data."),
        ]
    elif ReplicationMethod.HYBRID in (rep, snap_rep):
        out = [
            N_("Replica ibrida: una parte del fondo è in titoli fisici e una parte è esposta "
               "all'indice tramite swap. L'emittente pubblica le componenti senza le rispettive "
               "quote, quindi l'esposizione totale non si può ricostruire senza inventare "
               "percentuali."),
            N_("L'ETF resta fuori dalle aggregazioni. La componente pubblicata è consultabile "
               "nella scheda «Patrimonio detenuto»; l'indice (se pubblicato) nella scheda «Indice "
               "di riferimento»."),
        ]
    elif rep == ReplicationMethod.UNKNOWN:
        out = [s.replica.spiegazione] if s.replica is not None else []
        if snap is not None and snap.lookthrough_reliable():
            out.append(N_("Il file è composto da titoli reali e non contraddice l'indice "
                          "dichiarato: è trattato come portafoglio del fondo. Il metodo di "
                          "replica resta «non determinato» finché l'emittente non lo dichiara."))
    else:
        out = []
    if s.leva is not None:
        out.append(N_("Prodotto {descrizione}: {testo}").format(descrizione=s.leva.descrizione,
                                                                testo=s.leva.testo))
    return out


def costruisci_scheda(isin: str, *, importo: float, snap=None, meta=None, profilo=None,
                      report=None, oggi: date | None = None, ripartizione=None,
                      controllo: dict | None = None,
                      valore_portafoglio: float | None = None,
                      mercato: str | None = None) -> SchedaETF:
    s = _costruisci_base(isin, importo=importo, snap=snap, meta=meta, profilo=profilo,
                         report=report, oggi=oggi)
    oggi = oggi or date.today()
    if valore_portafoglio:
        s.peso_portafoglio = 100.0 * importo / valore_portafoglio
    s.mercato = mercato or None
    _completa_identita(s, snap, meta, profilo, controllo, ripartizione, oggi)
    if snap is not None and snap.n_holdings and not s.composizione_mostrata:
        # Sintetici, ibridi, file di natura incerta: il patrimonio detenuto si
        # puo' consultare, ma separato dall'esposizione e mai aggregato.
        s.posizioni_detenute = _righe_posizioni(snap, importo, s.obbligazionario)
        s.paesi_detenuti, s.settori_detenuti = _voci_paesi_settori(
            snap.holdings, importo, s.classe.classe == ClasseETF.AZIONARIO)
    s.avvertenze_replica = _avvertenze_replica(s, snap)
    return s


def _costruisci_base(isin: str, *, importo: float, snap=None, meta=None, profilo=None,
                     report=None, oggi: date | None = None) -> SchedaETF:
    oggi = oggi or date.today()
    isin = isin.upper()
    nome = ((meta.name if meta is not None else None) or (profilo.nome if profilo else None)
            or (report.name if report is not None else None) or isin)
    emittente = ((meta.provider if meta is not None else None)
                 or (profilo.emittente if profilo else None)
                 or (snap.provider if snap is not None else None) or "-")
    dichiarata = ((meta.asset_class if meta is not None else None)
                  or (profilo.classe if profilo is not None else None))
    esito = classifica(dichiarata, snap if snap is not None and snap.n_holdings else None)
    s = SchedaETF(isin=isin, nome=nome, emittente=emittente, importo=importo, classe=esito)
    if profilo is not None:
        s.obiettivo = profilo.obiettivo
        s.lingua_obiettivo = profilo.lingua_obiettivo
        s.punti_chiave = list(profilo.punti_chiave)
        s.descrizione_indice = profilo.descrizione_indice
        s.fonte_profilo = profilo.fonte_url
        s.profilo_letto_il = profilo.letto_il
        s.replica_dichiarata = profilo.replica
    if s.replica_dichiarata is None and meta is not None:
        s.replica_dichiarata = {ReplicationMethod.PHYSICAL: N_("fisica"),
                                ReplicationMethod.SYNTHETIC: N_("sintetica (swap)"),
                                ReplicationMethod.HYBRID: N_("ibrida (fisica e swap)"),
                                }.get(meta.replication)
    s.dati_chiave = _dati_chiave(profilo, meta)
    for candidato in ((meta.product_page_url if meta is not None else None),
                      (profilo.fonte_url if profilo is not None else None)):
        if e_pagina_web(candidato):
            s.pagina_web = str(candidato)
            break
    if esito.avviso:
        s.avvisi.append(esito.avviso)

    # ---------------------------------------------------- stato dei dati
    if snap is None or not snap.n_holdings:
        s.motivo_non_mostrata = (N_("Composizione non ancora scaricata: premi «Aggiorna dati».")
                                 if snap is None
                                 else N_("Il file dell'emittente non contiene posizioni."))
        s.sintesi = _sintesi(s, profilo, None)
        return s
    s.data_posizioni = snap.holdings_date
    s.eta_giorni = snap.age_days(oggi)
    s.n_posizioni = snap.n_holdings
    s.somma_pesi = snap.sum_weights
    s.fonte_url = snap.source_url
    s.metodo = snap.method
    s.avvisi.extend(w for w in snap.warnings if w not in s.avvisi)

    if not snap.lookthrough_reliable():
        s.composizione_mostrata = False
        if snap.replication in (ReplicationMethod.SYNTHETIC, ReplicationMethod.HYBRID):
            come = (N_("sintetica") if snap.replication == ReplicationMethod.SYNTHETIC
                    else N_("ibrida (in parte a swap)"))
            s.motivo_non_mostrata = N_(
                "Questo ETF ha una replica {replica}: il file che l'emittente pubblica è il "
                "patrimonio detenuto (paniere sostitutivo o garanzia dello swap), non ciò a cui "
                "l'investimento è esposto. L'esposizione economica per aziende, paesi e "
                "settori non è pubblicata: il patrimonio detenuto si consulta a parte nella "
                "scheda «Patrimonio detenuto», l'indice (se pubblicato) nella scheda «Indice di "
                "riferimento».").format(replica=come)
        else:
            s.motivo_non_mostrata = N_(
                "Il file dell'emittente non risulta essere il portafoglio del fondo "
                "(tipo di paniere: {paniere}); non viene mostrato come "
                "esposizione per non far passare per esposizione ciò che non lo è. Il "
                "contenuto del file si consulta nella scheda «Patrimonio detenuto».").format(
                    paniere=snap.basket_kind.value)
        s.sintesi = _sintesi(s, profilo, None)
        return s
    s.composizione_mostrata = True

    # ------------------------------------------------------ posizioni
    righe = sorted(snap.holdings, key=lambda h: -h.weight)
    from app.models.core import DataOrigin
    for h in righe:
        bond = h.asset_type == AssetType.BOND or (
            s.obbligazionario and h.asset_type == AssetType.UNKNOWN)
        paese = (h.country_normalized and paese_it(h.country_normalized)) or None
        if bond and paese is None:
            from app.analytics.obbligazioni import paese_obbligazione
            p = paese_obbligazione(h)
            paese = paese_it(p) if p else None
        s.posizioni.append(RigaPosizione(
            nome=" ".join(str(h.name or "").split()), peso=h.weight, valore=importo * h.weight / 100.0,
            isin=h.security_isin, ticker=h.ticker, paese=paese,
            settore=(categoria_obbligazionaria_it(h.bond_sector) if bond and h.bond_sector
                     else (settore_it(h.sector_normalized) or None)),
            tipo=_TIPI.get(h.asset_type, h.asset_type.value), valuta=h.currency,
            scadenza=h.maturity, cedola=h.coupon, rating=h.rating,
            completato=DataOrigin.DERIVED in (h.country_origin, h.sector_origin,
                                              h.bond_sector_origin, h.maturity_origin,
                                              h.rating_origin)))
    titoli = [h for h in righe if h.is_security()]
    s.quota_liquidita = sum(h.weight for h in snap.holdings if not h.is_security())
    s.quota_primi_10 = sum(h.weight for h in titoli[:10]) if titoli else None

    if s.obbligazionario:
        rating_pag = {isin: list(profilo.rating_fondo)} if profilo and profilo.rating_fondo else {}
        metriche = {}
        if profilo is not None and (profilo.duration is not None or profilo.rendimento is not None):
            metriche[isin] = {"duration": profilo.duration, "rendimento": profilo.rendimento,
                              "fonte": profilo.emittente, "data": profilo.data_metriche}
        # Dalla 1.7.0 un importo 0 (posizione in quote con il NAV non ancora
        # letto) usa un importo nominale di 100: le percentuali sono quelle
        # del fondo. Prima tutte le ripartizioni risultavano vuote.
        nominale = importo if importo and importo > 0 else 100.0
        a = analizza([{"isin": isin, "nome": nome, "importo": nominale, "snap": snap,
                       "incluso": True}], metriche=metriche, rating_pubblicati=rating_pag,
                     oggi=oggi)
        s.obbligazioni = a
        base = nominale
        reale = bool(importo and importo > 0)

        def conv(voci, traduci=lambda x: x):
            return [VoceScheda(traduci(v.etichetta), 100.0 * v.esposizione / base,
                               v.esposizione if reale else 0.0)
                    for v in voci]
        s.paesi = conv(a.paesi, lambda x: paese_it(x) or x)
        s.categorie = conv(a.categorie, categoria_obbligazionaria_it)
        s.scadenze = conv(a.scadenze)
        s.valute = conv(a.valute)
        s.rating = conv(a.rating)
        s.rating_da_pagina = bool(a.note and any("Rating" in n for n in a.note))
    else:
        paesi: dict[str, float] = {}
        settori: dict[str, float] = {}
        for h in titoli:
            if h.asset_type == AssetType.BOND and esito.classe != ClasseETF.AZIONARIO:
                continue
            p = paese_it(h.country_normalized) if h.country_normalized else NON_CLASSIFICATO
            paesi[p] = paesi.get(p, 0.0) + h.weight
            if h.asset_type == AssetType.BOND:
                st = _OBBLIGAZIONI_SENZA_SETTORE
            else:
                st = settore_it(h.sector_normalized) if h.sector_normalized else NON_CLASSIFICATO
            settori[st] = settori.get(st, 0.0) + h.weight
        s.paesi = _ordina_voci(paesi, importo)
        s.settori = _ordina_voci(settori, importo,
                                 (NON_CLASSIFICATO, _OBBLIGAZIONI_SENZA_SETTORE))
    s.sintesi = _sintesi(s, profilo, snap)
    return s


def _sintesi(s: SchedaETF, profilo, snap) -> list[str]:
    """Poche frasi semplici: che cosa compra l'ETF e come, dai dati veri."""
    from app.emittente.profilo import in_italiano
    from app.utils.formato import importo as fmt_importo, numero, percentuale
    from app.utils.formato import data
    frasi: list[str] = []
    classe = s.classe.classe
    tipo = {ClasseETF.AZIONARIO: N_("azionario"), ClasseETF.OBBLIGAZIONARIO: N_("obbligazionario"),
            ClasseETF.MONETARIO: N_("monetario"),
            ClasseETF.MISTO: N_("misto (azioni e obbligazioni)"),
            ClasseETF.MATERIE_PRIME: N_("su materie prime"), ClasseETF.ALTRO: "",
            ClasseETF.NON_DETERMINATA: ""}[classe]
    # La prima frase si compone di pezzi facoltativi: ogni combinazione ha il
    # suo modello, con il soggetto ("ETF azionario di iShares") come segnaposto.
    # Dalla 1.9.0 ogni modello del soggetto comincia con "ETF": un modello generico come
    # "{etf} di {emittente}" riconosceva per sbaglio, nelle altre lingue, i nomi di aziende
    # come "Banca Monte dei Paschi di Siena".
    emittente = s.emittente if s.emittente and s.emittente != "-" else ""
    if tipo and emittente:
        soggetto = N_("ETF {tipo} di {emittente}").format(tipo=tipo, emittente=emittente)
    elif tipo:
        soggetto = N_("ETF {tipo}").format(tipo=tipo)
    elif emittente:
        soggetto = N_("ETF di {emittente}").format(emittente=emittente)
    else:
        soggetto = "ETF"
    indice = profilo.indice if profilo is not None and profilo.indice else None
    replica = in_italiano(s.replica_dichiarata) if s.replica_dichiarata else None
    metodo = (in_italiano(profilo.metodo_replica)
              if replica and profilo is not None and profilo.metodo_replica else None)
    if indice and replica and metodo is not None:
        prima = N_("{etf} che replica l'indice {indice}, replica {replica} ({metodo}).")
    elif indice and replica:
        prima = N_("{etf} che replica l'indice {indice}, replica {replica}.")
    elif indice:
        prima = N_("{etf} che replica l'indice {indice}.")
    elif replica and metodo is not None:
        prima = N_("{etf}, replica {replica} ({metodo}).")
    elif replica:
        prima = N_("{etf}, replica {replica}.")
    else:
        prima = "{etf}."
    frasi.append(prima.format(etf=soggetto, indice=indice, replica=replica, metodo=metodo))
    frasi.append(N_("Classe: {classe}, {fonte}.").format(classe=classe.etichetta,
                                                         fonte=s.classe.fonte))
    if profilo is not None:
        proventi = in_italiano(profilo.proventi) if profilo.proventi else None
        ter = percentuale(profilo.ter, 2) if profilo.ter is not None else None
        if proventi is not None and ter is not None:
            frasi.append(N_("Proventi: {proventi}; costi correnti {ter} l'anno.").format(
                proventi=proventi, ter=ter))
        elif proventi is not None:
            frasi.append(N_("Proventi: {proventi}.").format(proventi=proventi))
        elif ter is not None:
            frasi.append(N_("Costi correnti {ter} l'anno.").format(ter=ter))
    if snap is None or not s.composizione_mostrata:
        return frasi
    n_titoli = sum(1 for p in s.posizioni if p.tipo not in (
        "Liquidità", "Future/derivato", "Swap", "Derivato", "Credito", "Debito"))
    primi_10 = s.quota_primi_10 is not None and n_titoli > 10
    if s.data_posizioni and primi_10:
        testo = N_("Contiene {n} titoli (posizioni al {data}); i primi 10 pesano il {quota} "
                   "del fondo.")
    elif s.data_posizioni:
        testo = N_("Contiene {n} titoli (posizioni al {data}).")
    elif primi_10:
        testo = N_("Contiene {n} titoli (posizioni); i primi 10 pesano il {quota} del fondo.")
    else:
        testo = N_("Contiene {n} titoli (posizioni).")
    frasi.append(testo.format(n=numero(n_titoli, 0), data=data(s.data_posizioni),
                              quota=percentuale(s.quota_primi_10, 1) if primi_10 else ""))
    if s.obbligazionario and s.obbligazioni is not None:
        a = s.obbligazioni
        noti = [v for v in s.paesi if v.etichetta != NON_CLASSIFICATO]
        if noti:
            frasi.append(N_("Il primo paese è {paese} ({quota}); paesi diversi: {n}.").format(
                paese=noti[0].etichetta, quota=percentuale(noti[0].peso, 1), n=len(noti)))
        cat = [v for v in s.categorie if v.etichetta != NON_CLASSIFICATO]
        if cat:
            frasi.append(N_("Tipo di emittente prevalente: {categoria} ({quota}).").format(
                categoria=cat[0].etichetta, quota=percentuale(cat[0].peso, 1)))
        if a.vita_residua_media is not None:
            frasi.append(N_("Vita residua media dei titoli: {anni} anni (calcolata dalle "
                            "scadenze, copertura {copertura}).").format(
                                anni=numero(a.vita_residua_media, 1),
                                copertura=percentuale(a.copertura_vita, 0)))
        ig = a.investment_grade
        if ig is not None:
            frasi.append(N_("Investment grade (da AAA a BBB): {quota} delle "
                            "obbligazioni con rating.").format(quota=percentuale(ig, 1)))
    else:
        noti = [v for v in s.paesi if v.etichetta != NON_CLASSIFICATO]
        if noti:
            frasi.append(N_("Il primo paese è {paese} ({quota} del fondo); paesi diversi: "
                            "{n}.").format(paese=noti[0].etichetta,
                                           quota=percentuale(noti[0].peso, 1), n=len(noti)))
        sett = [v for v in s.settori if v.etichetta not in (
            NON_CLASSIFICATO, _OBBLIGAZIONI_SENZA_SETTORE)]
        if sett:
            frasi.append(N_("Il primo settore è {settore} ({quota}).").format(
                settore=sett[0].etichetta, quota=percentuale(sett[0].peso, 1)))
    if s.posizioni:
        p0 = s.posizioni[0]
        frasi.append(N_("La posizione più grande è {nome} ({peso}): "
                        "con il tuo importo sono {importo}.").format(
                            nome=p0.nome, peso=percentuale(p0.peso, 2),
                            importo=fmt_importo(p0.valore)))
    if s.quota_liquidita and abs(s.quota_liquidita) >= 0.5:
        frasi.append(N_("Liquidità e derivati: {quota} del fondo.").format(
            quota=percentuale(s.quota_liquidita, 2)))
    return frasi


def quote_classi(snap) -> tuple[float, float, float]:
    """Riesportato per comodità della finestra (azioni, obbligazioni, altro)."""
    return quote_composizione(snap)
