"""Resolver ISIN -> provider e motore di refresh intelligente.

Flusso per ogni ETF:

    ISIN
     |-> metadati in cache?            (etf_metadata)
     |-> altrimenti: prova i provider in ordine finché uno rivendica l'ISIN
     |
     |-> snapshot in cache             (holdings_snapshot più recente)
     |-> verifica la fonte online
     |-> confronta data holdings / hash / numero righe
     |     online più recente o contenuto cambiato -> salva nuova versione
     |     altrimenti                                -> mantiene la cache
     |-> se il download fallisce: mostra la cache, ma con status CACHED_STALE
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import PureWindowsPath

from app.data_quality.validation import is_suspicious_vs_cache, validate_snapshot
from app.database.store import Store
from app.i18n import N_
from app.models.core import (
    ETFMetadata, FetchStatus, HoldingsSnapshot, PortfolioPosition,
)
from app.networking.http import HttpClient
from app.providers.base import ETFProvider
from app.providers.registry import build_providers
from app.utils.formato import data as formato_data
from app.utils.parsing import is_valid_isin

log = logging.getLogger(__name__)


def _data_it(d) -> str:
    """Data per i messaggi mostrati all'utente: 23/10/2026 (non 2026-10-23)."""
    if d is None:
        return N_("data ignota")
    try:
        return formato_data(d)
    except (AttributeError, ValueError):
        return str(d)


@dataclass
class RefreshOutcome:
    isin: str
    meta: ETFMetadata | None
    snapshot: HoldingsSnapshot | None
    status: FetchStatus
    message: str = ""
    used_cache: bool = False
    validation_errors: list[str] = None
    validation_warnings: list[str] = None

    def __post_init__(self):
        self.validation_errors = self.validation_errors or []
        self.validation_warnings = self.validation_warnings or []


class Resolver:
    def __init__(self, http: HttpClient | None = None, store: Store | None = None):
        self.http = http or HttpClient()
        self.store = store or Store()
        self.providers: list[ETFProvider] = build_providers(self.http, self.store)
        #: Fonti che durante l'ultima identificazione non hanno potuto
        #: rispondere (es. verifica anti-bot): servono a scrivere un messaggio
        #: vero invece di "nessun emittente ha riconosciuto l'ISIN".
        self.last_resolve_blocked: list[str] = []
        #: ISIN per cui in questa sessione si sono gia' riscaricati i cataloghi.
        self._riprovati: set[str] = set()

    #: Dalla 1.4.0 i metadati salvati (nome, classe di attivo, metodo di
    #: replica...) si rileggono dall'emittente se hanno piu' di tante ore.
    #: Prima restavano quelli del primo download per sempre: un cambio di nome
    #: o di metodo di replica non arrivava mai (tranne che per DWS).
    METADATI_MAX_ORE = 24.0

    # ------------------------------------------------------------- resolve
    def resolve(self, isin: str, hint: str | None = None,
                use_cache: bool = True) -> ETFMetadata | None:
        isin = (isin or "").strip().upper()
        if not is_valid_isin(isin):
            return None
        if use_cache:
            cached = self.store.get_metadata(isin)
            if cached and cached.provider and cached.provider_key:
                if hint and not cached.provider_key:
                    pass
                elif self._metadati_freschi(cached):
                    return cached
                else:
                    return self._rileggi_metadati(cached, hint)
        self.last_resolve_blocked = []
        for prov in self.providers:
            try:
                meta = prov.resolve_etf(isin, hint)
            except Exception as exc:
                testo = f"{type(exc).__name__}: {exc}".lower()
                if "antibot" in testo or "anti-bot" in testo:
                    self.last_resolve_blocked.append(prov.display_name)
                    log.info("Resolver %s non verificabile su %s (blocco anti-bot della fonte)",
                             prov.key, isin)
                else:
                    log.warning("Resolver %s ha fallito su %s: %s", prov.key, isin, exc)
                continue
            if meta is not None:
                meta.provider = meta.provider or prov.display_name
                try:
                    self.store.save_metadata(meta)
                except Exception as exc:              # noqa: BLE001
                    log.warning("Metadati di %s non salvati: %s", isin, exc)
                return meta
        # Nessun emittente lo riconosce con i cataloghi in memoria. Un ETF
        # quotato da poche ore non c'e' ancora nei cataloghi salvati (durano
        # fino a 24 ore): li si riscarica UNA volta, se hanno piu' di qualche
        # ora, e si riprova. Dalla 1.4.0.
        riprovati = self.__dict__.setdefault("_riprovati", set())
        if use_cache and isin not in riprovati:
            riprovati.add(isin)
            if self._ricostruisci_cataloghi():
                return self.resolve(isin, hint, use_cache=False)
        return None

    #: Eta' minima (ore) di un catalogo perche' un ISIN sconosciuto ne provochi
    #: il riscaricamento: evita di riscaricarli a ogni ETF non supportato.
    ORE_MINIME_CATALOGO = 6.0

    def _ricostruisci_cataloghi(self) -> bool:
        rifatti = False
        for prov in self.providers:
            ricostruisci = getattr(prov, "_ensure_index", None)
            if ricostruisci is None or self.store is None:
                continue
            try:
                eta = (self.store.index_built_age_hours(prov.key)
                       if prov.key in ("amundi", "vanguard", "ubs", "vaneck", "xtrackers")
                       else self.store.provider_index_age_hours(prov.key))
            except Exception:                         # noqa: BLE001
                eta = None
            if not isinstance(eta, (int, float)) or eta < self.ORE_MINIME_CATALOGO:
                continue
            try:
                ricostruisci(force=True)
                rifatti = True
                log.info("Catalogo %s riscaricato per cercare un ISIN nuovo.", prov.key)
            except Exception as exc:                  # noqa: BLE001
                log.info("Catalogo %s non riscaricato: %s", prov.key, exc)
        return rifatti

    def _metadati_freschi(self, meta: ETFMetadata) -> bool:
        quando = getattr(meta, "aggiornato_il", None)
        if not isinstance(quando, datetime):
            return False
        return (datetime.now() - quando).total_seconds() < self.METADATI_MAX_ORE * 3600

    def _rileggi_metadati(self, cached: ETFMetadata, hint: str | None) -> ETFMetadata:
        """Rilegge i metadati dallo stesso emittente; se non risponde, tiene i salvati."""
        prov = self.provider_for(cached)
        if prov is None:
            return cached
        try:
            nuovo = prov.resolve_etf(cached.isin, hint or None)
        except Exception as exc:                     # noqa: BLE001
            log.info("Metadati di %s non riletti (%s): restano quelli salvati.",
                     cached.isin, exc)
            return cached
        if nuovo is None:
            return cached
        nuovo.provider = nuovo.provider or prov.display_name
        # cio' che la nuova lettura non porta (per esempio il nome, che alcuni
        # cataloghi non hanno) resta quello gia' noto
        for campo in ("name", "ticker", "share_class", "currency", "domicile",
                      "asset_class", "product_page_url", "holdings_source_url", "ter"):
            if getattr(nuovo, campo, None) in (None, ""):
                setattr(nuovo, campo, getattr(cached, campo, None))
        self.store.save_metadata(nuovo)
        nuovo.aggiornato_il = datetime.now()
        return nuovo

    def provider_for(self, meta: ETFMetadata) -> ETFProvider | None:
        for prov in self.providers:
            if prov.display_name == meta.provider:
                return prov
        return None

    # ------------------------------------------------------------- refresh
    def refresh(self, position: PortfolioPosition, *, force: bool = False,
                today: date | None = None,
                progress=None) -> RefreshOutcome:
        """Aggiorna un singolo ETF applicando le regole di cache e validazione."""
        isin = position.isin.strip().upper()
        today = today or date.today()

        def notify(msg: str) -> None:
            if progress:
                try:
                    progress(isin, msg)
                except Exception:
                    pass

        if not is_valid_isin(isin):
            return RefreshOutcome(isin, None, None, FetchStatus.FAILED,
                                  N_("ISIN non valido (controllo di cifra fallito)."))

        cached = self.store.latest_snapshot(isin)

        notify(N_("Identificazione ETF..."))
        meta = self.resolve(isin, position.provider_hint)
        if meta is None:
            # dalla 1.11.0 l'elenco giusto (UBS e WisdomTree non sono più interrogati)
            msg = (N_("Nessun emittente con fonte automatica ha riconosciuto questo ISIN "
                      "(iShares, Amundi, Xtrackers, SPDR, Vanguard, HSBC, J.P. Morgan, "
                      "Franklin Templeton, VanEck, Invesco).") + " "
                   + N_("Gli ETF di UBS, WisdomTree e Fidelity si aggiornano solo con l'import "
                        "manuale, perché i loro siti non consentono il download ai programmi."))
            if self.last_resolve_blocked:
                msg += (" " + N_("Non è stato possibile interrogare {emittenti}: il sito blocca "
                                 "i programmi automatici con una verifica anti-bot.").format(
                            emittenti=", ".join(dict.fromkeys(self.last_resolve_blocked)))
                        + " " + N_("Se l'ETF è di questo emittente, scarica il file "
                                   "holdings dal suo sito e usa 'Import manuale'."))
            else:
                msg += " " + N_("Usa l'import manuale del file holdings.")
            if cached is not None and cached.status == FetchStatus.MANUAL:
                return self._esito_manuale(isin, cached)
            # Si annota l'esito: offline la finestra potra' dire "nessuna fonte
            # automatica" invece di un generico "nessun dato in cache".
            self._record(isin, ok=False, status="not_supported", error=msg)
            if cached:
                cached.status = FetchStatus.CACHED_STALE
                cached.message = msg
                return RefreshOutcome(isin, None, cached, FetchStatus.CACHED_STALE,
                                      msg, used_cache=True)
            return RefreshOutcome(isin, None, None, FetchStatus.NOT_SUPPORTED, msg)

        prov = self.provider_for(meta)
        if prov is None:
            from app.providers.registry import EMITTENTI_SOLO_MANUALI
            if meta.provider in EMITTENTI_SOLO_MANUALI:
                # ETF riconosciuto da una versione precedente (UBS, WisdomTree)
                return self._esito_solo_manuale(isin, meta, cached,
                                                EMITTENTI_SOLO_MANUALI[meta.provider])
            if cached is not None and cached.status == FetchStatus.MANUAL:
                return self._esito_manuale(isin, cached, meta)
            return RefreshOutcome(isin, meta, cached, FetchStatus.NOT_SUPPORTED,
                                  N_("Provider '{provider}' non disponibile.").format(
                                      provider=meta.provider),
                                  used_cache=cached is not None)

        # Dalla 1.6.0. Un ETC/ETN/ETP (es. "iShares Bitcoin ETP", XS2940466316) e' un
        # titolo di debito, non un fondo: non ha un elenco di posizioni. MISURATO il
        # 22/11/2026: per XS2940466316 le sei fonti iShares rispondevano tutte con
        # errore e, fra tentativi e ripetizioni, la finestra restava occupata circa
        # 38 secondi a ogni avvio. Ora la risposta e' immediata e senza download.
        from app.catalogo.inventario import e_titolo_non_fondo
        if e_titolo_non_fondo(meta.name) and not (
                cached is not None and cached.status == FetchStatus.MANUAL):
            msg = (N_("«{nome}» è un ETC/ETN/ETP (un titolo di debito, per esempio su "
                      "bitcoin o su un metallo), non un ETF: non ha un elenco di titoli da "
                      "scomporre.").format(nome=meta.name)
                   + " " + N_("Resta nel portafoglio con il suo importo, conteggiato fra gli "
                              "ETF non scomponibili; se non ti serve, toglilo con «Rimuovi»."))
            self._record(isin, ok=False, status="not_supported", error=msg)
            return RefreshOutcome(isin, meta, None, FetchStatus.NOT_SUPPORTED, msg)

        # Dalla 1.11.0: emittente riconosciuto, ma il suo sito chiede ai programmi
        # di non scaricare le posizioni (Xtrackers/DWS): nessuna richiesta.
        if getattr(prov, "solo_import_manuale", False) is True:
            from app.providers.base import COME_AGGIORNARE_CON_IL_BROWSER
            return self._esito_solo_manuale(isin, meta, cached,
                                            getattr(prov, "motivo_import_manuale", "") or "",
                                            COME_AGGIORNARE_CON_IL_BROWSER)

        notify(N_("{nome}: download holdings...").format(nome=meta.display_name()))
        fresh = prov.get_holdings(meta)
        checked_now = datetime.now()

        # Dalla 1.6.0. Se la fonte ha appena dimostrato che l'indirizzo da cui
        # venivano i dati salvati restituisce il file di UN ALTRO fondo (HSBC,
        # 22/11/2026: classi IE000Z4OYPZ6 e IE0007P4PBU1), quei dati non valgono
        # piu' come "cache": non devono sopravvivere a un aggiornamento fallito
        # ne' battere, per data, i dati corretti (anche se piu' vecchi).
        nota_smentita = None
        if (cached is not None and cached.status != FetchStatus.MANUAL and cached.source_url
                and cached.source_url in getattr(prov, "url_incoerenti", ())):
            nota_smentita = N_("I dati salvati in precedenza venivano da un file che "
                               "l'emittente attribuisce a un altro fondo: non sono più usati.")
            log.warning("%s: dati salvati da %s scartati (file di un altro fondo)",
                        isin, cached.source_url)
            try:
                self.store.scarta_snapshot_da_fonte(isin, cached.source_url)
            except Exception as exc:                  # noqa: BLE001
                log.warning("Impossibile cancellare i dati smentiti di %s: %s", isin, exc)
            cached = None
            if fresh.status != FetchStatus.FAILED:
                fresh.warnings.append(nota_smentita)
            else:
                fresh.message = (fresh.message or N_("Download fallito.")) + " " + nota_smentita

        # La metodologia puo' cambiare o essere stata corretta dalla scheda
        # ufficiale anche se il file successivo non si scarica. Una cache fisica
        # non deve restare utilizzabile se DWS ha appena dichiarato swap/ibrido.
        from app.models.core import ReplicationMethod
        cache_replication_changed = False
        if (cached is not None and prov.key == "xtrackers"
                and meta.replication in (ReplicationMethod.HYBRID, ReplicationMethod.SYNTHETIC)
                and cached.replication != meta.replication):
            from app.data_quality.validation import classify_basket
            cached.basket_kind, notes = classify_basket(cached, meta.replication)
            cached.replication = meta.replication
            cached.warnings.extend(notes)
            cache_replication_changed = True
            try:
                self.store.save_snapshot(cached)
            except Exception as exc:
                log.warning("Impossibile salvare la rettifica della replica DWS: %s", exc)

        # ---- download fallito: mostro la cache, ma dichiarandola non aggiornata
        if fresh.status == FetchStatus.FAILED or fresh.n_holdings == 0:
            msg = fresh.message or N_("Download fallito.")
            self._record(isin, ok=False, status="failed", error=msg)
            if cached:
                cached.status = FetchStatus.CACHED_STALE
                cached.message = (
                    N_("Aggiornamento fallito.") + " "
                    + N_("Ultimi dati disponibili: {data}.").format(
                        data=_data_it(cached.holdings_date)) + " "
                    + N_("Dettaglio: {dettaglio}").format(dettaglio=msg))
                return RefreshOutcome(isin, meta, cached, FetchStatus.CACHED_STALE,
                                      cached.message, used_cache=True)
            return RefreshOutcome(isin, meta, None, FetchStatus.FAILED, msg)

        # ---- validazione del dataset scaricato
        vr = validate_snapshot(fresh, today=today, expected_isin=isin)
        piu_vecchio_della_cache = bool(cached is not None and cached.holdings_date
                                       and fresh.holdings_date
                                       and fresh.holdings_date < cached.holdings_date)
        # Un file piu' vecchio della cache non si salva comunque (vedi sotto):
        # i controlli di plausibilita' servono solo a cio' che puo' sostituirla.
        suspicious = ([] if piu_vecchio_della_cache
                      else is_suspicious_vs_cache(fresh, cached, controlla_data=False))
        if (not vr.ok or suspicious) and not piu_vecchio_della_cache:
            problems = vr.errors + suspicious
            fresh.status = FetchStatus.SUSPECT
            fresh.message = N_("Nuovo dataset sospetto: {problemi}").format(
                problemi=" ".join(problems))
            self._record(isin, ok=False, status="suspect", error=fresh.message)
            if cached:
                cached.status = FetchStatus.CACHED_STALE
                cached.message = (fresh.message + " "
                                  + N_("La cache precedente NON è stata sovrascritta."))
                return RefreshOutcome(isin, meta, cached, FetchStatus.CACHED_STALE,
                                      cached.message, used_cache=True,
                                      validation_errors=problems,
                                      validation_warnings=vr.warnings)
            return RefreshOutcome(isin, meta, fresh, FetchStatus.SUSPECT, fresh.message,
                                  validation_errors=problems,
                                  validation_warnings=vr.warnings)

        fresh.warnings.extend(vr.warnings)

        # ---- confronto con la cache: data, hash, numero righe
        newer = True
        piu_vecchio = False
        reason = N_("primo download")
        if cached is not None:
            same_hash = bool(cached.file_hash and fresh.file_hash
                             and cached.file_hash == fresh.file_hash)
            uguale = N_("hash uguale")
            if not same_hash and cached.holdings and fresh.holdings:
                # Alcune fonti (es. l'XLSX DWS) rigenerano il file a ogni
                # download: byte diversi, posizioni identiche. Si confronta il
                # contenuto, altrimenti ogni controllo diceva "contenuto
                # cambiato" e salvava una copia identica.
                from app.database.store import content_hash
                same_hash = content_hash(cached) == content_hash(fresh)
                uguale = N_("stesse posizioni, file rigenerato dalla fonte")
            if (cached.holdings_date and fresh.holdings_date
                    and fresh.holdings_date < cached.holdings_date):
                newer = False
                piu_vecchio = True
                reason = N_("la cache ha una data più recente")
            elif (same_hash and cached.holdings_date == fresh.holdings_date
                  and not cache_replication_changed
                  and cached.replication == fresh.replication
                  and cached.basket_kind == fresh.basket_kind
                  and (prov.key != "xtrackers" or cached.method == fresh.method)):
                newer = False
                reason = N_("contenuto identico ({motivo})").format(motivo=uguale)
            else:
                reason = N_("dati online più recenti o contenuto cambiato")

        self._record(isin, ok=True, status="ok", when=checked_now)
        # Anche con "Forza download" un file con una data piu' vecchia non prende il
        # posto dei dati salvati (prima la sessione analizzava il file piu' vecchio).
        if not newer and (not force or piu_vecchio):
            cached.status = FetchStatus.OK
            cached.checked_at = checked_now
            cached.message = N_("Fonte verificata ora: {motivo}, "
                                "nessun dato più recente pubblicato.").format(motivo=reason)
            return RefreshOutcome(isin, meta, cached, FetchStatus.OK,
                                  cached.message, used_cache=True,
                                  validation_warnings=vr.warnings)

        fresh.status = FetchStatus.OK
        fresh.checked_at = checked_now
        fresh.message = N_("Aggiornato ({motivo}).").format(motivo=reason)
        try:
            self.store.save_snapshot(fresh)
        except Exception as exc:
            log.warning("Impossibile salvare lo snapshot di %s: %s", isin, exc)
        if meta.holdings_source_url is None and fresh.source_url:
            meta.holdings_source_url = fresh.source_url
            self.store.save_metadata(meta)
        return RefreshOutcome(isin, meta, fresh, FetchStatus.OK, fresh.message,
                              validation_warnings=vr.warnings)

    # -------------------------------------------------------------- manual
    def import_manual(self, isin: str, path: str, *, header_row: int | None = None,
                      mapping: dict | None = None,
                      holdings_date: date | None = None) -> RefreshOutcome:
        from app.providers.manual import ManualProvider
        isin = isin.strip().upper()
        try:
            snap = ManualProvider.import_file(isin, path, header_row=header_row,
                                              mapping=mapping, holdings_date=holdings_date,
                                              meta=self.store.get_metadata(isin))
        except OSError as exc:
            # il messaggio di Windows contiene tutto il percorso del file: basta il nome
            return RefreshOutcome(isin, self.store.get_metadata(isin), None,
                                  FetchStatus.FAILED,
                                  N_("Import manuale fallito: {errore}").format(
                                      errore=f"{exc.strerror or type(exc).__name__} "
                                             f"({PureWindowsPath(path).name})"))
        except Exception as exc:
            return RefreshOutcome(isin, self.store.get_metadata(isin), None,
                                  FetchStatus.FAILED,
                                  N_("Import manuale fallito: {errore}").format(errore=exc))
        vr = validate_snapshot(snap, expected_isin=isin)
        snap.warnings.extend(vr.warnings)
        if not vr.ok:
            snap.status = FetchStatus.SUSPECT
            snap.message = N_("File importato ma sospetto: {problemi}").format(
                problemi=" ".join(vr.errors))
            return RefreshOutcome(isin, None, snap, FetchStatus.SUSPECT,
                                  snap.message,
                                  validation_errors=vr.errors)
        meta = self.store.get_metadata(isin) or ETFMetadata(isin=isin,
                                                            provider=N_("Import manuale"))
        meta.provider = meta.provider or N_("Import manuale")
        name_from_file = getattr(snap, "etf_name_from_file", None)
        if name_from_file and not meta.name:
            meta.name = name_from_file
        self.store.save_metadata(meta)
        self.store.save_snapshot(snap)
        return RefreshOutcome(isin, meta, snap, FetchStatus.MANUAL,
                              N_("Import manuale riuscito."),
                              validation_warnings=vr.warnings)

    def _esito_solo_manuale(self, isin: str, meta, cached, motivo: str,
                            come: str | None = None) -> RefreshOutcome:
        """Dalla 1.11.0: emittente che non consente il download ai programmi.

        Con un import manuale già fatto si dice da quando sono i dati; altrimenti
        si spiega perché e come importarli. I dati scaricati da una versione
        precedente restano visibili con la loro data.
        """
        from app.providers.base import COME_AGGIORNARE_A_MANO
        if cached is not None and cached.status == FetchStatus.MANUAL:
            return self._esito_manuale(isin, cached, meta)
        msg = (motivo + " " + (come or COME_AGGIORNARE_A_MANO)).strip()
        self._record(isin, ok=False, status="not_supported", error=msg)
        if cached is not None:
            cached.status = FetchStatus.CACHED_STALE
            cached.message = (N_("Ultimi dati disponibili: {data}.").format(
                data=_data_it(cached.holdings_date)) + " " + msg)
            return RefreshOutcome(isin, meta, cached, FetchStatus.CACHED_STALE,
                                  cached.message, used_cache=True)
        return RefreshOutcome(isin, meta, None, FetchStatus.NOT_SUPPORTED, msg)

    def _esito_manuale(self, isin: str, cached, meta=None) -> RefreshOutcome:
        """ETF senza fonte automatica ma con un import manuale: lo si dice e basta.

        Prima della 1.2.1, dopo "Aggiorna dati" un ETF importato a mano veniva
        mostrato come "Fonte non raggiunta" con l'invito a controllare la
        connessione: falso, perché una fonte automatica non esiste.
        """
        # stesse frasi di service.py (un solo testo da tradurre)
        if cached.holdings_date:
            prima = N_("Dati da import manuale (posizioni al {data}).").format(
                data=formato_data(cached.holdings_date))
        else:
            prima = N_("Dati da import manuale (posizioni senza data indicata).")
        cached.status = FetchStatus.MANUAL
        cached.message = (prima + " "
                          + N_("Nessuna fonte automatica per questo ISIN: per aggiornarli "
                               "ripeti 'Import manuale' con il file più recente "
                               "dell'emittente."))
        return RefreshOutcome(isin, meta or self.store.get_metadata(isin), cached,
                              FetchStatus.MANUAL, cached.message, used_cache=True)

    def load_from_cache(self, isin: str) -> RefreshOutcome:
        """Modalità offline: usa solo ciò che c'è nel database."""
        isin = isin.strip().upper()
        meta = self.store.get_metadata(isin)
        snap = self.store.latest_snapshot(isin)
        if snap is None:
            info = None
            try:
                info = self.store.check_info(isin)
            except Exception:                         # registro accessorio
                info = None
            if meta is None and info and info.get("last_status") == "not_supported":
                return RefreshOutcome(
                    isin, None, None, FetchStatus.NOT_SUPPORTED,
                    N_("{esito} (esito dell'ultimo controllo online)").format(
                        esito=(info.get("last_error")
                               or N_("Nessuna fonte automatica per questo ISIN."))))
            return RefreshOutcome(isin, meta, None, FetchStatus.FAILED,
                                  N_("Nessun dato salvato per questo ETF: premi 'Aggiorna dati' "
                                     "per scaricarlo."))
        if snap.status == FetchStatus.MANUAL:
            # Un import manuale resta tale anche offline (non e' "cache scaduta").
            snap.message = N_("Import manuale, dati dalla cache locale ({data}).").format(
                data=_data_it(snap.holdings_date))
            return RefreshOutcome(isin, meta, snap, FetchStatus.MANUAL,
                                  snap.message, used_cache=True)
        snap.status = FetchStatus.CACHED_STALE
        snap.message = N_("Modalità offline: dati dalla cache locale ({data}).").format(
            data=_data_it(snap.holdings_date))
        return RefreshOutcome(isin, meta, snap, FetchStatus.CACHED_STALE,
                              snap.message, used_cache=True)

    def _record(self, isin: str, **kw) -> None:
        try:
            self.store.record_check(isin, **kw)
        except Exception as exc:          # il registro dei controlli e' accessorio
            log.debug("Registro controlli non aggiornato per %s: %s", isin, exc)

    def close(self) -> None:
        self.http.close()
        self.store.close()
