"""Worker su thread separati: il download non deve mai bloccare la GUI."""
from __future__ import annotations

import logging
import traceback

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from app.i18n import tr, tr_testo

log = logging.getLogger(__name__)


class WorkerSignals(QObject):
    progress = Signal(int, int, str, str)   # i, n, isin, messaggio
    finished = Signal(object)               # RefreshReport oppure risultato
    failed = Signal(str)


def _emetti(signal, *valori) -> bool:
    """Emette senza sollevare se la finestra che ascolta è già stata distrutta."""
    try:
        signal.emit(*valori)
        return True
    except RuntimeError:
        log.info("Finestra chiusa prima della fine del lavoro in background.")
        return False


def _rilascia(service) -> None:
    """Chiude la connessione al database del thread del pool (dalla 1.7.0).

    Ogni lavoro in background apre la sua connessione SQLite: prima restava
    aperta finché il garbage collector non la liberava.
    """
    store = getattr(service, "store", None)
    rilascia = getattr(store, "rilascia_thread", None)
    if rilascia is not None:
        try:
            rilascia()
        except Exception:                            # noqa: BLE001
            pass


def messaggio_errore(exc: BaseException) -> str:
    """Testo leggibile per l'utente (dalla 1.7.0): niente 'HTTPSConnectionPool...'.

    Dalla 1.9.0 il testo è già nella lingua dell'interfaccia (anche quello
    dell'eccezione, tradotto con tr_testo)."""
    if isinstance(exc, PermissionError):
        return tr("Il file non si può scrivere: probabilmente è aperto in un altro programma "
                  "(Excel o il lettore PDF). Chiudilo oppure scegli un altro nome o un'altra "
                  "cartella.")
    try:
        import requests
        if isinstance(exc, requests.exceptions.Timeout):
            return tr("La fonte online non ha risposto in tempo. Controlla la connessione e "
                      "riprova fra qualche minuto.")
        if isinstance(exc, requests.exceptions.ConnectionError):
            return tr("Impossibile collegarsi alla fonte online. Controlla la connessione a "
                      "Internet e riprova.")
    except ImportError:                              # pragma: no cover
        pass
    from app.networking.http import HttpError
    if isinstance(exc, HttpError):
        stato = getattr(exc, "status", None)
        if stato in (401, 403):
            return tr("La fonte online ha rifiutato la richiesta (accesso negato). Riprova più "
                      "tardi.")
        if stato == 404:
            return tr("La fonte online non ha trovato il documento richiesto.")
        if stato == 429:
            return tr("La fonte online chiede di rallentare: riprova fra qualche minuto.")
        if stato is not None and stato >= 500:
            return tr("La fonte online è temporaneamente non disponibile. Riprova più tardi.")
        return tr("Impossibile collegarsi alla fonte online. Controlla la connessione e riprova.")
    testo = str(exc).strip()
    return tr_testo(testo) or exc.__class__.__name__


# Compatibilita' con il nome usato fino alla 1.6.3
_messaggio_file = messaggio_errore


class _Lavoro(QRunnable):
    """Base comune: esegue `esegui()`, emette finished/failed, rilascia il database."""

    descrizione = "Lavoro in background"

    def __init__(self, service):
        super().__init__()
        self.service = service
        self.signals = WorkerSignals()

    def esegui(self):                                # pragma: no cover - astratto
        raise NotImplementedError

    @Slot()
    def run(self) -> None:
        try:
            risultato = self.esegui()
        except Exception as exc:                     # noqa: BLE001
            log.error("%s non riuscito: %s\n%s", self.descrizione, exc, traceback.format_exc())
            _emetti(self.signals.failed, messaggio_errore(exc))
        else:
            _emetti(self.signals.finished, risultato)
        finally:
            _rilascia(self.service)


class RefreshWorker(QRunnable):
    """Esegue l'aggiornamento di tutti gli ETF in background (QThreadPool)."""

    def __init__(self, service, *, force: bool = False, offline: bool = False):
        super().__init__()
        self.service = service
        self.force = force
        self.offline = offline
        self.signals = WorkerSignals()
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def _interrotto(self) -> bool:
        return self._cancelled or bool(getattr(self.service, "cancel_requested", False))

    @Slot()
    def run(self) -> None:
        try:
            def progress(i, n, isin, msg):
                if self._cancelled:
                    return
                if not _emetti(self.signals.progress, i, n, isin, msg):
                    self._cancelled = True
            report = self.service.refresh_all(force=self.force, offline=self.offline,
                                              progress=progress)
            if not (self._interrotto() or getattr(report, "cancelled", False)):
                # Dalla 1.4.0: profilo dell'ETF (obiettivo, indice, duration...).
                # Prima delle ripartizioni: la pagina di prodotto scaricata qui
                # viene riusata da quelle, senza un secondo download.
                try:
                    self.service.aggiorna_profili(progress=progress, force=self.force,
                                                  offline=self.offline)
                except Exception as exc:                     # noqa: BLE001
                    log.info("Profili degli ETF non aggiornati: %s", exc)
            if not (self._interrotto() or getattr(report, "cancelled", False)):
                # Dalla 1.5.0: importi delle posizioni in quote (quote x NAV),
                # subito dopo i profili che portano il NAV.
                try:
                    if self.service.ha_quote():
                        report.valutazioni = self.service.aggiorna_valutazioni(
                            offline=self.offline)
                except Exception as exc:                     # noqa: BLE001
                    log.info("Importi dalle quote non calcolati: %s", exc)
            if not (self._interrotto() or getattr(report, "cancelled", False)):
                # Le ripartizioni pubblicate dagli emittenti servono alle colonne
                # di confronto. Sono un di piu': se una fonte e' giu'
                # l'aggiornamento non deve fallire, percio' l'errore viene solo
                # annotato.
                try:
                    self.service.aggiorna_ripartizioni(progress=progress, force=self.force,
                                                      offline=self.offline)
                except Exception as exc:                     # noqa: BLE001
                    log.info("Ripartizioni pubblicate non aggiornate: %s", exc)
            # Si emette SEMPRE, anche se interrotto: e' cosi' che la finestra sa
            # che il lavoro in background e' finito e puo' chiudersi in sicurezza.
            _emetti(self.signals.finished, report)
        except Exception as exc:  # pragma: no cover - difensivo
            log.error("Refresh fallito: %s\n%s", exc, traceback.format_exc())
            _emetti(self.signals.failed, messaggio_errore(exc))
        finally:
            _rilascia(self.service)

    @staticmethod
    def _emit(signal, value) -> None:
        _emetti(signal, value)


class PublishedWorker(_Lavoro):
    """Aggiornamento automatico delle ripartizioni DWS/MSCI, senza scaricare holdings."""

    descrizione = "Aggiornamento delle ripartizioni pubblicate"

    def __init__(self, service, *, force=False):
        super().__init__(service)
        self.force = force

    def esegui(self):
        return self.service.aggiorna_ripartizioni(xtrackers_only=True, force=self.force)


class SimulaWorker(_Lavoro):
    """Simulazione (dalla 1.5.0): può dover scaricare i dati degli ETF nuovi."""

    descrizione = "Simulazione"

    def __init__(self, service, posizioni, annulla=None):
        super().__init__(service)
        self.posizioni = posizioni
        #: dalla 1.8.0: threading.Event della finestra (pulsante «Interrompi»)
        self.annulla = annulla

    def esegui(self):
        def progress(i, n, isin, msg):
            _emetti(self.signals.progress, i, n, isin, msg)
        if self.annulla is None:
            return self.service.simula(self.posizioni, progress=progress)
        return self.service.simula(self.posizioni, progress=progress, annulla=self.annulla)


class AnalyseWorker(_Lavoro):
    """Esegue l'analisi (può essere pesante con molti ETF)."""

    descrizione = "Analisi"

    def esegui(self):
        return self.service.analyse()


class ExportWorker(_Lavoro):
    """Esporta Excel (tabelle e grafici) + CSV in una cartella datata."""

    descrizione = "Export"

    def __init__(self, service, out_dir):
        super().__init__(service)
        self.out_dir = out_dir

    def esegui(self):
        return self.service.esporta_tutto(self.out_dir)


class ReportWorker(_Lavoro):
    """Produce il report PDF."""

    descrizione = "Report PDF"

    def __init__(self, service, path):
        super().__init__(service)
        self.path = path

    def esegui(self):
        return self.service.report_pdf(self.path)


class SchedaSignals(QObject):
    pronta = Signal(str, int, object)       # isin, numero della richiesta, SchedaETF
    errore = Signal(str, int, str)          # isin, numero della richiesta, messaggio


class SchedaWorker(QRunnable):
    """Prepara la scheda di un ETF senza bloccare la finestra (dalla 1.6.0).

    Porta con sé l'ISIN e il numero della richiesta: la finestra di dettaglio
    usa il risultato solo se corrisponde alla richiesta più recente.
    """

    def __init__(self, service, isin: str, richiesta: int):
        super().__init__()
        self.service = service
        self.isin = isin
        self.richiesta = richiesta
        self.signals = SchedaSignals()

    @Slot()
    def run(self) -> None:
        try:
            try:
                scheda = self.service.scheda_etf(self.isin)
            except Exception as exc:                     # noqa: BLE001
                log.error("Scheda di %s non costruita: %s\n%s", self.isin, exc,
                          traceback.format_exc())
                _emetti(self.signals.errore, self.isin, self.richiesta, messaggio_errore(exc))
                return
            _emetti(self.signals.pronta, self.isin, self.richiesta, scheda)
        finally:
            _rilascia(self.service)


class AggiornaETFWorker(_Lavoro):
    """Rilegge dalla fonte online un solo ETF (pulsante della sua scheda)."""

    descrizione = "Aggiornamento di un ETF"

    def __init__(self, service, isin: str, *, force: bool = False):
        super().__init__(service)
        self.isin = isin
        self.force = force

    def esegui(self):
        return self.service.aggiorna_un_etf(self.isin, force=self.force)


class AggiornamentiWorker(QRunnable):
    """Dalla 1.14.0: chiede a GitHub il numero dell'ultima versione pubblicata
    (app/aggiornamenti.py), senza fermare la finestra. finished: UltimaVersione;
    failed: messaggio. Nessun dato del portafoglio, nessun database.

    ``http``: client finto dei test; senza, il client HTTP del programma."""

    def __init__(self, http=None):
        super().__init__()
        self.http = http
        self.signals = WorkerSignals()

    @Slot()
    def run(self) -> None:
        from app.aggiornamenti import chiedi_ultima_versione
        try:
            ultima = chiedi_ultima_versione(self.http)
        except Exception as exc:                     # noqa: BLE001
            # una rete assente non è un errore del programma: solo una riga nel registro
            log.info("Controllo della versione nuova non riuscito: %s", exc)
            _emetti(self.signals.failed, messaggio_errore(exc))
        else:
            _emetti(self.signals.finished, ultima)


class CatalogoWorker(_Lavoro):
    """Ricostruisce l'inventario dei cataloghi ufficiali (dalla 1.6.0)."""

    descrizione = "Aggiornamento del catalogo"

    def __init__(self, service, emittenti=None):
        super().__init__(service)
        self.emittenti = emittenti

    def esegui(self):
        def progress(i, n, chi, msg):
            _emetti(self.signals.progress, i, n, chi, msg)
        return self.service.aggiorna_catalogo(emittenti=self.emittenti, progress=progress)
