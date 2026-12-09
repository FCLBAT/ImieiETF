"""Interfaccia comune dei provider e helper condivisi."""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime

from app.i18n import N_
from app.models.core import (
    BasketKind, ETFMetadata, FetchStatus, HoldingsSnapshot, ReplicationMethod, SourceType,
)
from app.networking.http import HttpClient, HttpError

log = logging.getLogger(__name__)


def imposta_dati_obbligazione(h, *, scadenza=None, cedola=None, duration=None,
                              rating=None, categoria=None,
                              origine_scadenza=None) -> None:
    """Scrive su una posizione i dati di un'obbligazione PUBBLICATI dalla fonte.

    Unico punto in cui i provider assegnano questi campi, così l'origine di
    ogni valore viene marcata sempre allo stesso modo (PROVIDER, o NORMALIZED
    quando il valore è letto da un testo della fonte, come il nome del
    titolo; DERIVED resta riservato ai dati ripresi da altri emittenti per
    ISIN). Un valore assente resta assente.
    """
    from app.models.core import DataOrigin
    if scadenza is not None:
        h.maturity = scadenza
        h.maturity_origin = origine_scadenza or DataOrigin.PROVIDER
    if cedola is not None:
        h.coupon = float(cedola)
    if duration is not None:
        h.duration = float(duration)
    if rating:
        h.rating = str(rating).strip()
        h.rating_origin = DataOrigin.PROVIDER
    if categoria:
        h.bond_sector = categoria
        h.bond_sector_origin = DataOrigin.PROVIDER


def segna_catalogo_completo(store, chiave: str, n: int) -> None:
    """Registra una lettura COMPLETA del catalogo dell'emittente (dalla 1.10.0: serve a
    riconoscere gli ETF non più nel catalogo, vedi app/analytics/chiusure.py). Non
    blocca mai l'aggiornamento: se l'archivio non lo permette, si va avanti."""
    segna = getattr(store, "mark_index_complete", None)
    if segna is None:
        return
    try:
        segna(chiave, n)
    except Exception as exc:                          # noqa: BLE001
        log.info("Lettura completa del catalogo %s non registrata: %s", chiave, exc)


class ProviderError(Exception):
    """Errore recuperabile di un provider: non deve mai far cadere l'app."""


class NotSupported(ProviderError):
    """Il provider non ha (ancora) una fonte automatica verificata per questo ETF."""


class SoloImportManuale(NotSupported):
    """L'emittente non consente ai programmi di scaricare le posizioni (dalla 1.11.0):
    l'ETF si riconosce, ma le posizioni si aggiornano importando il file."""


#: Dalla 1.11.0: frase comune agli emittenti "solo import manuale".
COME_AGGIORNARE_A_MANO = N_(
    "Per aggiornare le posizioni usa «Import manuale» con il file scaricato dal sito "
    "dell'emittente.")
#: ... e per quelli di cui il programma conosce l'indirizzo del file (Xtrackers)
COME_AGGIORNARE_CON_IL_BROWSER = N_(
    "Per aggiornare le posizioni usa «Import manuale»: il pulsante «Scarica dal sito "
    "dell'emittente» fa scaricare il file al browser e il programma lo riconosce da solo.")


class SourceCandidate:
    """Una fonte candidata per le holdings, con priorità e tipo."""

    __slots__ = ("url", "source_type", "method", "kind", "fetch_kwargs")

    def __init__(self, url: str, source_type: SourceType, method: str,
                 kind: str = "primary", **fetch_kwargs):
        self.url = url
        self.source_type = source_type
        self.method = method
        self.kind = kind            # primary | secondary
        self.fetch_kwargs = fetch_kwargs

    def __repr__(self) -> str:  # pragma: no cover
        return f"<SourceCandidate {self.kind} {self.source_type.value} {self.url[:70]}>"


class ETFProvider(ABC):
    """Ogni provider è isolato: un errore qui non deve propagarsi agli altri ETF."""

    #: chiave interna, minuscola
    key: str = "base"
    #: nome visualizzato
    display_name: str = "Base"
    #: True se le fonti sono state verificate realmente su dati live
    verified: bool = False
    #: nota da mostrare nell'audit delle fonti
    verification_note: str = ""
    #: Dalla 1.11.0. True se l'emittente chiede ai programmi di non scaricare le
    #: posizioni: l'ETF si riconosce, ma i dati arrivano solo con l'import manuale.
    solo_import_manuale: bool = False
    #: perché (testo mostrato all'utente, da tradurre)
    motivo_import_manuale: str = ""
    #: True se le ripartizioni pubblicate si ricontrollano da sole a programma aperto
    ripartizioni_automatiche: bool = False

    def __init__(self, http: HttpClient, store=None):
        self.http = http
        self.store = store
        self._cache_pagine: dict[str, tuple[float, object]] = {}

    #: Una pagina di prodotto scaricata serve sia alle ripartizioni pubblicate
    #: sia al profilo dell'ETF: nella stessa sessione di aggiornamento la si
    #: riusa invece di riscaricarla (sono pagine da circa 1 MB).
    DURATA_CACHE_PAGINE = 1800.0
    MAX_PAGINE_IN_CACHE = 40

    def pagina(self, url: str, **kw):
        """GET con memoria di breve durata (stessa sessione di aggiornamento)."""
        import time as _time
        cache = getattr(self, "_cache_pagine", None)
        if cache is None:
            cache = self._cache_pagine = {}
        ora = _time.monotonic()
        voce = cache.get(url)
        if voce is not None and ora - voce[0] < self.DURATA_CACHE_PAGINE:
            return voce[1]
        resp = self.http.get(url, **kw)
        if len(cache) >= self.MAX_PAGINE_IN_CACHE:
            cache.pop(min(cache, key=lambda k: cache[k][0]), None)
        cache[url] = (ora, resp)
        return resp

    def scarica_dal_sito(self, meta: ETFMetadata, lingua: str = "it") -> dict | None:
        """Dalla 1.11.0, per gli emittenti "solo import manuale": dove l'utente
        scarica il file delle posizioni con il browser.

        {"url": indirizzo da aprire, "file": inizio del nome del file atteso (o
        None), "istruzioni": testo da tradurre}. None se non c'è un indirizzo
        verificato.
        """
        return None

    def profilo(self, meta: ETFMetadata):
        """Profilo dell'ETF come lo pubblica l'emittente (app/emittente/profilo.py).

        None quando l'emittente non pubblica nulla di leggibile: la scheda
        dell'ETF lo dichiara invece di riempire i campi.
        """
        return None

    def profilo_sicuro(self, meta: ETFMetadata):
        try:
            return self.profilo(meta)
        except Exception as exc:                     # noqa: BLE001
            log.info("%s: profilo non disponibile per %s (%s)", self.key, meta.isin, exc)
            return None

    # -------------------------------------------------- API da implementare
    @abstractmethod
    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        """Verifica se l'ISIN appartiene a questo provider e ne estrae i metadati.

        Restituisce None se l'ISIN non appartiene al provider.
        """

    @abstractmethod
    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        """Elenco ordinato di fonti da provare (primary, poi secondary)."""

    @abstractmethod
    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        """Scarica e interpreta una singola fonte. Può sollevare ProviderError."""

    # ----------------------------------------------------------- orchestrator
    # ------------------------------------------------------------------
    # Ripartizione PUBBLICATA dall'emittente (colonna di confronto)
    # ------------------------------------------------------------------
    def ripartizione_pubblicata(self, meta: ETFMetadata):
        """Ripartizione geografica/settoriale come la pubblica l'emittente.

        Restituisce un `RipartizionePubblicata` oppure None quando l'emittente
        non pubblica nulla di leggibile per quel prodotto. None è una
        risposta legittima e frequente: si dichiara "non pubblicato", non si
        stima (requisito #1).

        Chi la implementa deve riportare, lette dal documento e mai dedotte:
        la data, se la tabella descrive il fondo o l'indice, e se l'elenco è
        completo.
        """
        return None

    def ripartizione_pubblicata_sicura(self, meta: ETFMetadata):
        """Come sopra, ma non lascia passare eccezioni.

        Il confronto con l'emittente è un di più: se la sua fonte è giù,
        l'analisi del portafoglio deve proseguire lo stesso.
        """
        try:
            return self.ripartizione_pubblicata(meta)
        except Exception as exc:                     # noqa: BLE001
            log.info("%s: ripartizione pubblicata non disponibile per %s (%s)",
                     self.key, meta.isin, exc)
            return None

    def get_holdings(self, meta: ETFMetadata) -> HoldingsSnapshot:
        """Prova le fonti in ordine di priorità. Non solleva: restituisce sempre
        uno snapshot, eventualmente con status FAILED e il messaggio d'errore."""
        candidates = []
        try:
            candidates = self.discover_holdings_source(meta)
        except (ProviderError, HttpError) as exc:
            return self._failed(meta, N_("Discovery fallita: {errore}").format(errore=exc))
        except Exception as exc:  # pragma: no cover - difensivo
            log.exception("Discovery inattesa fallita per %s", meta.isin)
            return self._failed(meta, N_("Discovery fallita: {errore}").format(errore=exc))

        if not candidates:
            return self._failed(meta, N_("Nessuna fonte holdings disponibile per questo ETF."))

        errors = []
        for cand in candidates:
            try:
                snap = self.fetch_and_parse(meta, cand)
                snap.provider = self.display_name
                snap.source_url = snap.source_url or cand.url
                snap.source_type = snap.source_type or cand.source_type
                snap.method = snap.method or cand.method
                snap.download_timestamp = snap.download_timestamp or datetime.now()
                if errors:
                    snap.warnings.append(
                        N_("Fonte primaria non disponibile, usata fonte secondaria.")
                        + " " + " | ".join(errors))
                return snap
            except (ProviderError, HttpError) as exc:
                errors.append(f"{cand.method}: {exc}")
                log.warning("Fonte %s fallita per %s: %s", cand.method, meta.isin, exc)
            except Exception as exc:  # pragma: no cover - difensivo
                errors.append(N_("{metodo}: errore inatteso {errore}").format(
                    metodo=cand.method, errore=exc))
                log.exception("Errore inatteso su %s (%s)", meta.isin, cand.method)
        return self._failed(meta, " | ".join(errors) or N_("Tutte le fonti hanno fallito."))

    def _failed(self, meta: ETFMetadata, message: str) -> HoldingsSnapshot:
        return HoldingsSnapshot(
            etf_isin=meta.isin, provider=self.display_name,
            status=FetchStatus.FAILED, message=message,
            download_timestamp=datetime.now(),
            replication=meta.replication, basket_kind=BasketKind.UNKNOWN,
        )

    # ------------------------------------------------------------- helper
    @staticmethod
    def basket_kind_for(replication: ReplicationMethod, *, explicit: BasketKind | None = None,
                        n_holdings: int = 0) -> BasketKind:
        """Determina cosa rappresenta il file scaricato.

        Per un ETF a replica sintetica il file pubblicato è il paniere
        sostitutivo / collaterale: NON è l'esposizione economica all'indice.
        Questa distinzione viene mostrata all'utente e blocca il look-through
        'economico' con avviso esplicito.
        """
        if explicit is not None:
            return explicit
        if replication == ReplicationMethod.SYNTHETIC:
            return BasketKind.SUBSTITUTE_BASKET
        if replication == ReplicationMethod.PHYSICAL:
            return BasketKind.PORTFOLIO
        return BasketKind.UNKNOWN
