"""Servizio applicativo: orchestrazione usata sia dalla GUI sia dalla CLI.

Non dipende da Qt: tutta la logica è testabile senza interfaccia grafica.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import threading
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path, PureWindowsPath

from app.analytics.aggregation import AnalysisResult, ETFReport, analyse
from app.config import APP_NAME, APP_VERSION, SETTINGS, ensure_dirs
from app.database.store import Store
from app.i18n import N_, in_tutte_le_lingue, tr
from app.models.core import (
    FetchStatus, HoldingsSnapshot, Portfolio, PortfolioPosition,
)
from app.networking.http import HttpClient
from app.providers.resolver import RefreshOutcome, Resolver

log = logging.getLogger(__name__)


def setup_logging(level: int = logging.INFO) -> Path:
    """Logging strutturato su file + console. Nessun dato sensibile nei log."""
    logs = ensure_dirs()["logs"]
    logfile = logs / "app.log"
    fmt = "%(asctime)s | %(levelname)-7s | %(name)-28s | %(message)s"
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)
    # Registro a dimensione limitata: al massimo 1 MB + una copia precedente.
    # Prima cresceva senza limite.
    fh = logging.handlers.RotatingFileHandler(logfile, maxBytes=1_000_000, backupCount=1,
                                              encoding="utf-8")
    fh.setFormatter(logging.Formatter(fmt))
    root.addHandler(fh)
    sh = logging.StreamHandler()
    sh.setFormatter(logging.Formatter("%(levelname)-7s %(message)s"))
    root.addHandler(sh)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    log.info("Avvio %s %s", APP_NAME, APP_VERSION)
    return logfile


@dataclass
class RefreshReport:
    outcomes: dict[str, RefreshOutcome]
    cancelled: bool = False
    #: dalla 1.5.0: esiti del calcolo degli importi dalle quote (se ce ne sono)
    valutazioni: list | None = None

    @property
    def failures(self) -> list[RefreshOutcome]:
        return [o for o in self.outcomes.values()
                if o.status in (FetchStatus.FAILED, FetchStatus.NOT_SUPPORTED)]

    @property
    def stale(self) -> list[RefreshOutcome]:
        return [o for o in self.outcomes.values() if o.status == FetchStatus.CACHED_STALE]


class AppService:
    def __init__(self, store: Store | None = None, http: HttpClient | None = None):
        self.store = store or Store()
        self.http = http or HttpClient()
        self.resolver = Resolver(self.http, self.store)
        self.portfolio = Portfolio()
        self.snapshots: dict[str, HoldingsSnapshot] = {}
        #: isin ETF -> ripartizione pubblicata dall'emittente (o None se non
        #: ne pubblica una leggibile). Popolata da aggiorna_ripartizioni().
        self.ripartizioni: dict[str, object] = {}
        #: isin ETF -> profilo pubblicato dall'emittente (obiettivo, indice,
        #: duration...). Dalla 1.4.0, popolato da aggiorna_profili().
        self.profili: dict[str, object] = {}
        self.reports: dict[str, ETFReport] = {}
        self.last_result: AnalysisResult | None = None
        from app.emittente.aggiornamento import PublishedUpdater
        self.published_updater = PublishedUpdater(self.store)
        #: Richiesta di interruzione dell'aggiornamento (chiusura della finestra).
        self._cancel = threading.Event()
        #: True se l'ultimo aggiornamento e' stato fatto in modalita' offline.
        self.last_refresh_offline = False
        #: messaggi dell'ultimo calcolo non riuscito degli importi dalle quote
        self._esiti_quote: dict[str, str] = {}

    # ------------------------------------------------------- interruzione
    def request_cancel(self) -> None:
        """Chiede di fermare l'aggiornamento in corso al prossimo ETF."""
        self._cancel.set()

    @property
    def cancel_requested(self) -> bool:
        ev = getattr(self, "_cancel", None)
        return bool(ev and ev.is_set())

    # ------------------------------------------------ portafoglio automatico
    @staticmethod
    def autosave_path() -> Path:
        """Ultimo portafoglio usato: riaperto all'avvio, mai inviato a nessuno."""
        return ensure_dirs()["portfolios"] / "ultimo_portafoglio.json"

    def autosave(self) -> Path | None:
        # Anche il portafoglio vuoto si salva: prima, togliendo tutti gli ETF,
        # il file restava quello vecchio e alla riapertura gli ETF ricomparivano.
        try:
            percorso = self.save_portfolio(self.autosave_path(), per_questo_pc=True)
        except Exception as exc:                      # noqa: BLE001
            log.warning("Salvataggio automatico del portafoglio non riuscito: %s", exc)
            return None
        self._segna_in_uso()
        return percorso

    def _segna_in_uso(self) -> None:
        store = getattr(self, "store", None)
        if store is None or not self.portfolio.positions:
            return
        try:
            store.segna_in_uso(p.isin for p in self.portfolio.positions)
        except Exception as exc:                      # noqa: BLE001
            log.debug("Registro degli ETF in uso non aggiornato: %s", exc)

    # ------------------------------------------------- pulizia automatica
    #: "Rimuovi tutti" (e "Importa dal broker" con "sostituisci") salva una copia
    #: del portafoglio, "Applica al portafoglio" del simulatore un'altra: di
    #: ciascun tipo se ne tengono al massimo COPIE_MASSIME, nessuna piu' vecchia
    #: di GIORNI_COPIE giorni.
    COPIE_MASSIME = 3
    GIORNI_COPIE = 30
    #: dalla 1.9.0 il nome della copia e' nella lingua dell'interfaccia; la
    #: pulizia riconosce le copie fatte in tutte le lingue.
    PREFISSO_COPIA = N_("portafoglio prima della rimozione")
    PREFISSO_COPIA_SIMULAZIONE = N_("portafoglio prima della simulazione")

    def percorso_copia(self, prefisso: str | None = None,
                       quando: datetime | None = None) -> Path:
        """Dove salvare una copia del portafoglio: "<prefisso tradotto> AAAA-MM-GG HH.MM.SS.json"."""
        quando = quando or datetime.now()
        return ensure_dirs()["portfolios"] / (
            f"{tr(prefisso or self.PREFISSO_COPIA)} {quando:%Y-%m-%d %H.%M.%S}.json")

    def pulisci_copie_rimozione(self, oggi: datetime | None = None) -> int:
        oggi = oggi or datetime.now()
        n = 0
        for prefisso in (self.PREFISSO_COPIA, self.PREFISSO_COPIA_SIMULAZIONE):
            n += self._pulisci_copie(prefisso, oggi)
        return n

    def _pulisci_copie(self, prefisso: str, oggi: datetime) -> int:
        import glob as _glob
        try:
            cartella = ensure_dirs()["portfolios"]
            quando: dict[Path, str] = {}          # file -> "AAAA-MM-GG HH.MM.SS"
            for p in in_tutte_le_lingue(prefisso):
                for f in cartella.glob(_glob.escape(p) + " *.json"):
                    quando.setdefault(f, f.name[len(p) + 1:])
            copie = sorted(quando, key=lambda f: quando[f], reverse=True)
        except OSError:
            return 0
        n = 0
        for i, f in enumerate(copie):
            try:
                vecchia = datetime.fromtimestamp(f.stat().st_mtime) < oggi - timedelta(
                    days=self.GIORNI_COPIE)
            except OSError:
                continue
            if i >= self.COPIE_MASSIME or vecchia:
                try:
                    f.unlink()
                    n += 1
                except OSError:
                    pass
        return n

    def isin_in_uso(self) -> set[str]:
        """ETF del portafoglio aperto e di quello salvato automaticamente."""
        out = {p.isin.upper() for p in self.portfolio.positions}
        try:
            p = self.autosave_path()
            if p.exists():
                data = json.loads(p.read_text(encoding="utf-8"))
                out |= {str(x.get("isin", "")).strip().upper()
                        for x in data.get("positions", []) if x.get("isin")}
        except Exception as exc:                      # noqa: BLE001
            log.debug("Portafoglio salvato non letto per la pulizia: %s", exc)
        return out

    def manutenzione_dati(self, oggi: datetime | None = None) -> dict:
        """Pulizia all'avvio: niente dati superati, doppioni o ETF abbandonati.

        Vedi Store.manutenzione(). Un errore qui non deve mai impedire
        l'avvio: si registra e si prosegue.
        """
        try:
            esito = self.store.manutenzione(self.isin_in_uso(), oggi=oggi)
        except Exception as exc:                      # noqa: BLE001
            log.warning("Pulizia automatica dei dati non riuscita: %s", exc)
            esito = {"errore": str(exc)}
        esito["copie_eliminate"] = self.pulisci_copie_rimozione(oggi)
        if (esito.get("etf_eliminati") or esito.get("snapshot_eliminati")
                or esito.get("file_eliminati") or esito.get("copie_eliminate")):
            log.info("Pulizia automatica: %d ETF non più usati, %d versioni superate, "
                     "%d file, %d copie di portafoglio; %.1f MB liberati.",
                     len(esito.get("etf_eliminati", [])), esito.get("snapshot_eliminati", 0),
                     esito.get("file_eliminati", 0), esito.get("copie_eliminate", 0),
                     esito.get("byte_liberati", 0) / 1e6)
        return esito

    def load_autosave(self) -> bool:
        p = self.autosave_path()
        if not p.exists():
            return False
        try:
            self.load_portfolio(p, di_questo_pc=True)
        except Exception as exc:                      # noqa: BLE001
            log.warning("Portafoglio salvato non leggibile (%s): %s", p, exc)
            return False
        return bool(self.portfolio.positions)

    def last_online_check(self) -> datetime | None:
        """Il controllo online PIÙ VECCHIO fra gli ETF del portafoglio.

        È quello che conta per decidere se serve ricontrollare: basta un solo
        ETF non verificato da più di 24 ore. None se uno non è mai stato
        controllato.
        """
        piu_vecchio = None
        for pos in self.portfolio.positions:
            if pos.manual_file:
                continue                        # import manuale: nessuna fonte online
            meta = self.store.get_metadata(pos.isin)
            if meta is None or not meta.provider or meta.provider == "Import manuale":
                # ETF che nessun emittente automatico riconosce (es. WisdomTree,
                # bloccato): non avrebbe senso ricontrollarlo a ogni avvio.
                continue
            if self._solo_import_manuale(meta):
                # dalla 1.11.0 (Xtrackers, UBS, WisdomTree): nessun controllo online
                continue
            quando = self.store.last_check_ok(pos.isin)
            if quando is None:
                return None
            piu_vecchio = quando if piu_vecchio is None else min(piu_vecchio, quando)
        return piu_vecchio

    def _solo_import_manuale(self, meta) -> bool:
        """Dalla 1.11.0: ETF di un emittente che non consente il download ai programmi."""
        from app.providers.registry import EMITTENTI_SOLO_MANUALI
        if meta is None:
            return False
        if meta.provider in EMITTENTI_SOLO_MANUALI:
            return True
        prov = self.resolver.provider_for(meta)
        return bool(prov is not None and getattr(prov, "solo_import_manuale", False) is True)

    def fonte_manuale(self, isin: str) -> dict | None:
        """Dalla 1.11.0, per la finestra di import: emittente, motivo e (se c'è)
        l'indirizzo da aprire nel browser per scaricare il file delle posizioni."""
        from app.i18n import lingua
        from app.providers.registry import EMITTENTI_SOLO_MANUALI
        meta = self.store.get_metadata(isin)
        if meta is None:
            return None
        if meta.provider in EMITTENTI_SOLO_MANUALI:
            return {"emittente": meta.provider, "motivo": EMITTENTI_SOLO_MANUALI[meta.provider],
                    "url": None, "file": None,
                    "istruzioni": N_("Scarica il file delle posizioni dalla pagina dell'ETF sul "
                                     "sito dell'emittente, poi selezionalo con «Scegli file...».")}
        prov = self.resolver.provider_for(meta)
        if prov is None or getattr(prov, "solo_import_manuale", False) is not True:
            return None
        info = dict(prov.scarica_dal_sito(meta, lingua()) or {})
        info.setdefault("url", None)
        info.setdefault("file", None)
        info["emittente"] = prov.display_name
        info["motivo"] = getattr(prov, "motivo_import_manuale", "") or ""
        return info

    #: Dalla 1.4.0, all'avvio si ricontrollano le fonti se l'ultimo controllo
    #: e' di un giorno precedente o ha piu' di queste ore (prima: 24 ore). Gli
    #: emittenti giornalieri pubblicano la composizione nuova una volta al
    #: giorno, di norma al mattino: un controllo fatto ieri sera non la vede.
    ORE_CONTROLLO_AVVIO = 6.0

    def serve_controllo_online(self, ora: datetime | None = None) -> bool:
        """Vero se conviene ricontrollare le fonti (all'avvio del programma)."""
        ora = ora or datetime.now()
        ultimo = self.last_online_check()
        if ultimo is None:
            return True
        if ultimo.date() < ora.date():
            return True
        return (ora - ultimo).total_seconds() > self.ORE_CONTROLLO_AVVIO * 3600

    def controllo(self, today: date | None = None):
        """Riepilogo del centro di controllo sull'ultima analisi."""
        from app.analytics.controllo import riepiloga
        if self.last_result is None:
            self.analyse(today=today)
        store = getattr(self, "store", None)
        try:
            chiusure = self.segnali_chiusura()
        except Exception as exc:                      # noqa: BLE001 - mai bloccare il riepilogo
            log.info("Segnali di chiusura o fusione non calcolati: %s", exc)
            chiusure = []
        return riepiloga(self.last_result, today=today,
                         offline=getattr(self, "last_refresh_offline", False),
                         newer_db_version=getattr(store, "newer_version_seen", None),
                         quote=self.quote_da_segnalare(today), chiusure=chiusure)

    # -------------------------------------- ETF chiusi o fusi (dalla 1.10.0)
    def segnali_chiusura(self) -> list:
        """ETF del portafoglio forse chiusi o fusi: assenti dall'ultima lettura completa
        del catalogo dell'emittente, o citati da notizie su chiusure e fusioni (vedi
        app/analytics/chiusure.py). Solo dati già sul PC: nessuna richiesta in rete."""
        from app.analytics.chiusure import NOTIZIE, SegnaleChiusura, assenza_dal_catalogo
        posizioni = list(getattr(self.portfolio, "positions", []) or [])
        if not posizioni:
            return []
        try:
            meta = self.metadati()
        except Exception:                             # noqa: BLE001
            meta = {}
        resolver = getattr(self, "resolver", None)
        chiavi_emittenti = {p.display_name: p.key
                            for p in (getattr(resolver, "providers", None) or [])}
        store = getattr(self, "store", None)
        out = []
        for pos in posizioni:
            isin = pos.isin.upper()
            emittente = getattr(meta.get(isin), "provider", None) or ""
            s = assenza_dal_catalogo(store, isin, chiavi_emittenti.get(emittente), emittente)
            if s is not None:
                out.append(s)
        from app.notizie.chiusure import notizie_su_chiusure
        from app.notizie.portafoglio import chiavi_portafoglio
        chiavi = chiavi_portafoglio(posizioni, meta)
        if chiavi.etf:
            for isin, notizie in notizie_su_chiusure(self._notizie_archiviate(), chiavi).items():
                out.append(SegnaleChiusura(isin=isin, fonte=NOTIZIE, notizie=notizie))
        return out

    def _notizie_archiviate(self) -> list:
        """Notizie dell'archivio locale, rilette solo se il file è cambiato."""
        return self._archivio_notizie()[0]

    def _archivio_notizie(self) -> tuple[list, datetime | None]:
        """(notizie, ultima lettura riuscita delle fonti) dall'archivio locale; ([], None)
        se le fonti non sono mai state lette."""
        from app.notizie.archivio import ArchivioNotizie, percorso_archivio
        p = percorso_archivio()
        try:
            firma = (str(p), p.stat().st_mtime_ns)
        except OSError:
            return [], None
        memo = getattr(self, "_memo_notizie", None)
        if memo is not None and memo[0] == firma:
            return memo[1], memo[2]
        esito = ArchivioNotizie(p).esito()
        self._memo_notizie = (firma, esito.notizie, esito.ultimo_aggiornamento)
        return esito.notizie, esito.ultimo_aggiornamento

    def notizie_report(self):
        """Dalla 1.10.0: notizie sul portafoglio per l'appendice del report PDF (None se le
        fonti delle notizie non sono mai state lette). Solo l'archivio locale."""
        from app.exporters.dati_report import notizie_report
        from app.notizie.portafoglio import chiavi_portafoglio
        notizie, lette_il = self._archivio_notizie()
        if lette_il is None:
            return None
        try:
            meta = self.metadati()
        except Exception:                             # noqa: BLE001
            meta = {}
        return notizie_report(notizie, chiavi_portafoglio(self.portfolio.positions, meta),
                              lette_il)

    # ------------------------------------------------------------ portfolio
    def set_portfolio(self, portfolio: Portfolio) -> None:
        self.portfolio = portfolio
        self.snapshots.clear()
        self.ripartizioni.clear()
        self.profili = {}
        for position in portfolio.positions:
            self.ripartizioni[position.isin] = self.published_updater.cached(position.isin)
            self._carica_profilo(position.isin)
        self.reports.clear()
        self.last_result = None

    def _carica_profilo(self, isin: str) -> None:
        store = getattr(self, "store", None)
        if store is None:
            return
        from app.emittente.profilo import ProfiloETF
        try:
            prof = store.get_profilo(isin.upper())
        except Exception:                             # noqa: BLE001
            prof = None
        if not hasattr(self, "profili"):
            self.profili = {}
        if isinstance(prof, ProfiloETF):
            self.profili[isin.upper()] = prof

    def add_position(self, isin: str, amount: float, hint: str | None = None,
                     quote: float | None = None) -> None:
        """Aggiunge (o aggiorna) un ETF. Dalla 1.5.0 si può indicare il numero
        di quote: l'importo si calcola poi da quote x NAV (vedi aggiorna_valutazioni);
        `amount` resta l'importo provvisorio finché il NAV non è disponibile."""
        isin = isin.strip().upper()
        position = PortfolioPosition(isin=isin, amount=amount, provider_hint=hint, quote=quote)
        self.last_result = None
        for p in self.portfolio.positions:
            if p.isin == isin:
                # In quote senza importo provvisorio: resta l'ultimo importo noto
                # finche' il NAV non permette di calcolarlo (prima diventava 0).
                if not (quote is not None and amount <= 0):
                    p.amount = amount
                p.provider_hint = hint or p.provider_hint
                if quote is not None or p.quote is not None:
                    p.quote = quote
                    p.valutazione = None
                return
        self.portfolio.positions.append(position)
        self.ripartizioni[isin] = self.published_updater.cached(isin)
        self._carica_profilo(isin)

    def modifica_posizione(self, isin: str, *, nuovo_isin: str | None = None,
                           importo: float | None = None, quote: float | None = None,
                           hint: str | None = None) -> str:
        """Modifica un ETF già nel portafoglio (dalla 1.6.2). Restituisce l'ISIN finale.

        `quote` indicato: la posizione è in quote (l'importo si calcola dal NAV;
        `importo`, se positivo, è quello provvisorio). Altrimenti vale `importo`
        e le quote vengono tolte. `hint` sostituisce l'identificativo del fondo
        (None lo toglie). Se cambia l'ISIN, l'ETF resta nella stessa riga ma i
        dati scaricati del vecchio ISIN escono dalla memoria.
        """
        isin = isin.strip().upper()
        nuovo = (nuovo_isin or isin).strip().upper()
        indice = next((i for i, p in enumerate(self.portfolio.positions)
                       if p.isin.upper() == isin), None)
        if indice is None:
            raise KeyError(isin)
        if quote is not None and not (quote > 0):
            raise ValueError(N_("Il numero di quote deve essere positivo."))
        if quote is None and (importo is None or importo < 0):
            raise ValueError(N_("L'importo deve essere un numero non negativo."))
        vecchia = self.portfolio.positions[indice]
        if nuovo != isin:
            if self.in_portafoglio(nuovo):
                raise ValueError(N_("{isin} è già nel portafoglio.").format(isin=nuovo))
            if quote is not None:
                ammontare = float(importo) if importo and importo > 0 else 0.0
            else:
                ammontare = float(importo)
            nuova = PortfolioPosition(isin=nuovo, amount=ammontare, provider_hint=hint or None,
                                      quote=quote)
            self.remove_position(isin)
            self.portfolio.positions.insert(indice, nuova)
            self.ripartizioni[nuovo] = self.published_updater.cached(nuovo)
            self._carica_profilo(nuovo)
            return nuovo
        if quote is not None:
            if importo is not None and importo > 0:
                vecchia.amount = float(importo)
            if vecchia.quote != quote:
                vecchia.quote = quote
                vecchia.valutazione = None
        else:
            vecchia.amount = float(importo)
            vecchia.quote = None
            vecchia.valutazione = None
        vecchia.provider_hint = hint or None
        getattr(self, "_esiti_quote", {}).pop(isin, None)
        self.last_result = None
        return isin

    def remove_position(self, isin: str, *, solo_elenco: bool = False) -> None:
        """Toglie un ETF dal portafoglio.

        solo_elenco=True (dalla 1.6.0) toglie l'ETF dal solo elenco delle posizioni,
        con una sostituzione della lista (atomica): si può fare mentre un
        aggiornamento lavora in background, che da quel momento lo ignora. I dati
        in memoria si ripuliscono con una seconda chiamata normale a lavoro finito.
        """
        self.last_result = None
        isin = isin.strip().upper()
        self.portfolio.positions = [p for p in self.portfolio.positions if p.isin.upper() != isin]
        if solo_elenco:
            return
        self.snapshots.pop(isin, None)
        self.reports.pop(isin, None)
        self.ripartizioni.pop(isin, None)
        getattr(self, "profili", {}).pop(isin, None)

    def remove_all(self, *, copia: bool = True, solo_elenco: bool = False) -> Path | None:
        """Toglie tutti gli ETF dal portafoglio. Restituisce la copia di sicurezza.

        Prima di svuotare salva l'elenco (ISIN e importi) in portfolios/
        "portafoglio prima della rimozione AAAA-MM-GG HH.MM.SS.json" (nome nella
        lingua dell'interfaccia, vedi percorso_copia): chi cambia
        idea lo riapre con "Carica portafoglio". I dati scaricati restano nel
        database per GIORNI_CONSERVAZIONE giorni, quindi un ETF reinserito in
        quel periodo si ricarica subito. Le copie sono al massimo COPIE_MASSIME.
        """
        salvato = None
        if copia and self.portfolio.positions:
            self._segna_in_uso()
            try:
                salvato = self.save_portfolio(self.percorso_copia(self.PREFISSO_COPIA))
            except Exception as exc:                  # noqa: BLE001
                log.warning("Copia del portafoglio prima della rimozione non salvata: %s", exc)
            self.pulisci_copie_rimozione()
        for pos in list(self.portfolio.positions):
            self.remove_position(pos.isin, solo_elenco=solo_elenco)
        self.last_result = None
        return salvato

    def in_portafoglio(self, isin: str) -> bool:
        """L'ETF è (ancora) nel portafoglio? Legge l'elenco attuale."""
        isin = (isin or "").strip().upper()
        return any(p.isin.upper() == isin for p in self.portfolio.positions)

    def save_portfolio(self, path: str | Path, *, per_questo_pc: bool = False) -> Path:
        """Scrive il portafoglio in un file JSON, senza percorsi del PC (dalla 1.14.0);
        con per_questo_pc=True, il salvataggio automatico, anche con quelli."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        dati = self.portfolio.to_dict(per_questo_pc=per_questo_pc)
        p.write_text(json.dumps(dati, indent=2, ensure_ascii=False), encoding="utf-8")
        return p

    def load_portfolio(self, path: str | Path, *, di_questo_pc: bool = False) -> Portfolio:
        """Apre un portafoglio salvato. Il file può venire da chiunque: i percorsi scritti
        dentro valgono solo per il salvataggio automatico (di_questo_pc=True)."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        portafoglio = Portfolio.from_dict(data, di_questo_pc=di_questo_pc)
        if not di_questo_pc:
            self._ritrova_import_manuali(portafoglio, data)
        self.set_portfolio(portafoglio)
        return self.portfolio

    def _ritrova_import_manuali(self, portafoglio: Portfolio, data: dict) -> None:
        """Dalla 1.14.0: un ETF che nel file risulta importato a mano usa il file importato
        su QUESTO PC, se c'è; mai il percorso scritto nel file."""
        importati = {str(p["isin"]).strip().upper() for p in data.get("positions", [])
                     if p.get("import_manuale") or p.get("manual_file")}
        for pos in portafoglio.positions:
            if pos.isin not in importati:
                continue
            try:
                salvato = self.store.latest_snapshot(pos.isin)
            except Exception:                         # noqa: BLE001
                continue
            if salvato is not None and salvato.status == FetchStatus.MANUAL:
                pos.manual_file = salvato.source_url or None

    # -------------------------------------------------------------- refresh
    def refresh_all(self, *, force: bool = False, offline: bool = False,
                    progress=None, today: date | None = None) -> RefreshReport:
        """Aggiorna tutti gli ETF. progress(i, n, isin, messaggio)."""
        outcomes: dict[str, RefreshOutcome] = {}
        n = len(self.portfolio.positions)
        if hasattr(self, "_cancel"):
            self._cancel.clear()
        self.last_refresh_offline = offline
        for i, pos in enumerate(list(self.portfolio.positions), start=1):
            if self.cancel_requested:
                log.info("Aggiornamento interrotto su richiesta dopo %d ETF su %d.", i - 1, n)
                return RefreshReport(outcomes, cancelled=True)
            # Dalla 1.6.0 un ETF si puo' togliere anche durante l'aggiornamento:
            # da quel momento non si scarica piu'.
            if not self.in_portafoglio(pos.isin):
                continue
            def cb(isin, msg, _i=i):
                if progress:
                    progress(_i, n, isin, msg)
            if progress:
                progress(i, n, pos.isin, N_("in coda"))
            try:
                out = self._aggiorna_posizione(pos, offline=offline, force=force,
                                               today=today, cb=cb)
            except Exception as exc:                  # noqa: BLE001
                # Dalla 1.7.0 un errore imprevisto su UN ETF non ferma piu'
                # l'aggiornamento di tutti gli altri: per quell'ETF restano i
                # dati salvati, dichiarati come non aggiornati.
                log.exception("Aggiornamento di %s non riuscito", pos.isin)
                out = self._esito_di_ripiego(pos.isin, exc)
            if not self.in_portafoglio(pos.isin):
                continue                              # tolto mentre si scaricava
            outcomes[pos.isin.upper()] = out
            try:
                self._store_outcome(out)
            except Exception:                         # noqa: BLE001
                log.exception("Esito di %s non registrato", pos.isin)
        if self.cancel_requested:
            return RefreshReport(outcomes, cancelled=True)
        self.completa_dati_mancanti(offline=offline, progress=progress)
        if not offline:
            # Un controllo che trova dati identici scarica comunque il file:
            # la copia in piu' si cancella subito.
            self._segna_in_uso()
            try:
                self.store.pulisci_file_originali(
                    list(outcomes) + [i for i, _ in self.UNIVERSI_RIFERIMENTO]
                    + [i for i, _ in self.UNIVERSI_RIFERIMENTO_OBBLIGAZIONARI])
            except Exception as exc:                  # noqa: BLE001
                log.debug("Pulizia dei file scaricati non riuscita: %s", exc)
        return RefreshReport(outcomes)

    def _esito_di_ripiego(self, isin: str, exc: Exception) -> RefreshOutcome:
        """Dati salvati di un ETF il cui aggiornamento si è interrotto per un errore."""
        testo = N_("Aggiornamento non riuscito per un errore imprevisto ({errore}).").format(
            errore=type(exc).__name__)
        try:
            out = self.resolver.load_from_cache(isin)
        except Exception:                             # noqa: BLE001
            out = None
        if out is not None and out.snapshot is not None:
            out.status = FetchStatus.CACHED_STALE
            out.used_cache = True
            out.message = testo + " " + N_("Mostrati i dati salvati in precedenza.")
            out.snapshot.message = out.message
            return out
        return RefreshOutcome(isin=isin.upper(), meta=None, snapshot=None,
                              status=FetchStatus.FAILED,
                              message=testo + " " + N_("Nessun dato salvato da mostrare."))

    def _aggiorna_posizione(self, pos, *, offline: bool, force: bool, today, cb):
        """Un ETF di refresh_all: cache, import manuale o fonte online."""
        if offline:
            out = self.resolver.load_from_cache(pos.isin)
        elif pos.manual_file and (gia_importato := self._import_manuale_salvato(pos)):
            # Dalla 1.3.3: dati gia' importati, con la data e le colonne scelte
            # nella finestra di import. Prima il file veniva riletto a ogni
            # "Aggiorna dati" senza quelle scelte: la data inserita a mano si
            # perdeva ("Data non dichiarata") e le colonne scelte a mano
            # potevano essere lette in un altro modo.
            out = gia_importato
        elif pos.manual_file:
            out = self.resolver.import_manual(pos.isin, pos.manual_file)
            if out.status == FetchStatus.FAILED:
                # Il file importato a mano e' stato spostato o cancellato:
                # prima l'ETF perdeva i dati gia' importati e risultava in
                # errore. Ora si usano quelli salvati, dicendolo.
                salvato = self.resolver.load_from_cache(pos.isin)
                if salvato.snapshot is not None:
                    salvato.message = (
                        N_("File dell'import manuale non leggibile ({file}):").format(
                            file=PureWindowsPath(pos.manual_file).name) + " "
                        + N_("mostrati i dati importati in precedenza.") + " "
                        + (salvato.message or ""))
                    salvato.snapshot.message = salvato.message
                    out = salvato
        else:
            out = self.resolver.refresh(pos, force=force, today=today, progress=cb)
        return out

    # ---------------------------------------------- completamento incrociato
    #: Universi di riferimento: ETF ampi, di emittenti diversi, che pubblicano
    #: paese E settore per ogni riga. Servono solo se dopo aver usato gli ETF
    #: del portafoglio restano righe senza geografia o settore: e' il caso di
    #: UBS, che quelle colonne non le pubblica affatto. Sono dati pubblici e
    #: gratuiti degli stessi emittenti gia' supportati; il loro uso e' scritto
    #: nella nota che compare sull'ETF completato.
    UNIVERSI_RIFERIMENTO = [
        ("IE000KCKFHE8", N_("Amundi FTSE All World GDP-Weighted (~3.100 titoli)")),
        ("IE00BFY0GT14", N_("SPDR MSCI World (~1.240 titoli)")),
        ("IE00B4L5Y983", N_("iShares Core MSCI World (~1.270 titoli)")),
    ]

    #: Dalla 1.4.0: universi di riferimento per le OBBLIGAZIONI. Servono agli
    #: ETF che non pubblicano paese o tipo di emittente dei titoli (UBS,
    #: SPDR); si scaricano solo se dopo il completamento con gli ETF del
    #: portafoglio restano obbligazioni scoperte. Insieme coprono titoli di
    #: Stato, enti pubblici, societarie investment grade e cartolarizzazioni
    #: globali (Core Global Aggregate, le 20.000 posizioni maggiori), i titoli
    #: di Stato emergenti in dollari e le societarie europee ad alto rendimento.
    UNIVERSI_RIFERIMENTO_OBBLIGAZIONARI = [
        ("IE00BDBRDM35", N_("iShares Core Global Aggregate Bond (~20.000 titoli)")),
        ("IE00B2NPKV68", N_("iShares J.P. Morgan $ EM Bond (~650 titoli)")),
        ("IE00B66F4759", N_("iShares € High Yield Corp Bond (~700 titoli)")),
    ]

    def _righe_incomplete_per_parte(self) -> tuple[int, int]:
        """(righe azionarie incomplete, obbligazioni incomplete)."""
        from app.models.core import AssetType
        azioni = obbligazioni = 0
        for snap in self.snapshots.values():
            for h in snap.holdings:
                if not (h.security_isin or h.sedol) or not h.is_security():
                    continue
                if h.asset_type == AssetType.BOND:
                    # Si completa cio' che la fonte TACE (UBS, SPDR), non cio' che
                    # dichiara in un modo che il programma non classifica ("Other"):
                    # altrimenti ogni aggiornamento riscaricherebbe gli universi.
                    from app.analytics.normalization import is_sovranazionale
                    senza_paese = (not h.country_normalized
                                   and not is_sovranazionale(h.country_raw))
                    senza_categoria = not h.bond_sector and not h.sector_raw
                    if senza_paese or senza_categoria:
                        obbligazioni += 1
                elif (not h.country_normalized or not h.sector_normalized
                      or h.asset_type == AssetType.UNKNOWN):
                    azioni += 1
        return azioni, obbligazioni

    def _righe_incomplete(self) -> int:
        return sum(self._righe_incomplete_per_parte())

    def completa_dati_mancanti(self, *, offline: bool = False, progress=None) -> int:
        """Riempie paese/settore/tipo mancanti con quanto dichiarano altri emittenti.

        Prima si usa quello che già c'è nel portafoglio; solo se restano
        righe scoperte si scaricano gli universi di riferimento. Restituisce
        il numero di righe ancora incomplete alla fine.
        """
        from app.analytics.anagrafica import completa

        self.last_result = None
        for snap in self.snapshots.values():
            self.store.registra_anagrafica(snap)
        for snap in self.snapshots.values():
            completa(snap, self.store)

        rimaste = self._righe_incomplete()
        if rimaste and not offline:
            az, ob = self._righe_incomplete_per_parte()
            obbligazionari = {i for i, _ in self.UNIVERSI_RIFERIMENTO_OBBLIGAZIONARI}
            universi = ((list(self.UNIVERSI_RIFERIMENTO) if az else [])
                        + (list(self.UNIVERSI_RIFERIMENTO_OBBLIGAZIONARI) if ob else []))
            for isin, descrizione in universi:
                if isin in self.snapshots or self.cancel_requested:
                    continue
                # si scarica un universo solo se resta qualcosa che puo' completare
                az, ob = self._righe_incomplete_per_parte()
                if (isin in obbligazionari and not ob) or (isin not in obbligazionari
                                                           and not az):
                    continue
                snap_rif = self._riferimento_recente(isin)
                if snap_rif is None:
                    if progress:
                        progress(0, 0, isin, N_("riferimento: {descrizione}").format(
                            descrizione=descrizione))
                    try:
                        out = self.resolver.refresh(PortfolioPosition(isin, 0.0))
                    except Exception as exc:             # noqa: BLE001
                        log.info("Universo di riferimento %s non scaricato: %s", isin, exc)
                        continue
                    snap_rif = out.snapshot
                if snap_rif is not None and snap_rif.n_holdings:
                    self.store.registra_anagrafica(snap_rif)
                    for snap in self.snapshots.values():
                        completa(snap, self.store)
                    rimaste = self._righe_incomplete()
                    if not rimaste:
                        break
            # Dalla 1.6.0: un ultimo completamento da capo sull'anagrafica finale,
            # cosi' il risultato non dipende dall'ordine in cui le fonti sono
            # arrivate ed e' identico a quello di una riapertura dalla cache.
            from app.analytics.anagrafica import azzera_completamenti
            for snap in self.snapshots.values():
                azzera_completamenti(snap)
                completa(snap, self.store)
            rimaste = self._righe_incomplete()
        return rimaste

    def _riferimento_recente(self, isin: str):
        """Snapshot in cache di un ETF di riferimento, se controllato da poco.

        Gli ETF di riferimento servono solo a completare paese/settore di fondi
        che non li pubblicano: riscaricarli (fino a 3.100 righe) a ogni
        aggiornamento non aggiunge informazione se l'ultimo controllo è di
        poche ore fa.
        """
        try:
            quando = self.store.last_check_ok(isin)
            if quando is None:
                return None
            ore = (datetime.now() - quando).total_seconds() / 3600.0
            if ore > SETTINGS.reference_max_age_hours:
                return None
            return self.store.latest_snapshot(isin)
        except Exception:                             # noqa: BLE001
            return None

    def applica_impostazioni_rete(self) -> None:
        """Rende subito validi timeout, tentativi e intervallo per sito scelti
        nelle Impostazioni. Prima il client di rete li leggeva solo all'avvio:
        le modifiche valevano dalla riapertura del programma."""
        h = self.http
        try:
            h.timeout = SETTINGS.http_timeout
            h.retries = SETTINGS.http_retries
            h.limiter.min_interval = SETTINGS.rate_limit_per_host
        except AttributeError:                        # client di prova senza limiter
            pass

    def _import_manuale_salvato(self, pos: PortfolioPosition) -> RefreshOutcome | None:
        """Dati di un import manuale già salvati, se il file non è cambiato da allora.

        Il file si rilegge (con il riconoscimento automatico delle colonne) solo
        se è un altro file (es. --manual da riga di comando) o se è stato
        modificato dopo l'import. Se non esiste più, il ramo successivo usa i
        dati salvati e lo dice ("non leggibile").
        """
        import os
        isin = pos.isin.strip().upper()
        try:
            salvato = self.store.latest_snapshot(isin)
        except Exception:                             # noqa: BLE001
            return None
        if salvato is None or salvato.status != FetchStatus.MANUAL:
            return None
        percorso = str(pos.manual_file or "")
        if not percorso or not os.path.exists(percorso):
            return None

        def _norma(p: str) -> str:
            return os.path.normcase(os.path.abspath(p))

        if not salvato.source_url or _norma(salvato.source_url) != _norma(percorso):
            return None
        try:
            modificato = datetime.fromtimestamp(os.path.getmtime(percorso))
        except OSError:
            return None
        # 2 secondi di margine: alcune unita' (FAT, rete) registrano l'ora a scatti
        if (salvato.download_timestamp is None
                or modificato > salvato.download_timestamp + timedelta(seconds=2)):
            return None
        from app.utils import formato
        if salvato.holdings_date:
            prima = N_("Dati da import manuale (posizioni al {data}).").format(
                data=formato.data(salvato.holdings_date))
        else:
            prima = N_("Dati da import manuale (posizioni senza data indicata).")
        salvato.message = prima + " " + N_("Per aggiornarli ripeti 'Import manuale' con il "
                                           "file più recente dell'emittente.")
        return RefreshOutcome(isin, self.store.get_metadata(isin), salvato,
                              FetchStatus.MANUAL, salvato.message, used_cache=True)

    def _store_outcome(self, out: RefreshOutcome) -> None:
        self.last_result = None
        isin = out.isin.upper()
        meta = out.meta or self.store.get_metadata(isin)
        snap = out.snapshot
        name = (meta.name if meta and meta.name else isin)
        rep = ETFReport(
            isin=isin, name=name,
            provider=(meta.provider if meta else (snap.provider if snap else None)),
            amount=0.0,
            method=(snap.method if snap else None),
            source_url=(snap.source_url if snap else (meta.holdings_source_url if meta else None)),
            source_type=(snap.source_type.value if snap else None),
            holdings_date=(snap.holdings_date if snap else None),
        )
        rep.status = out.status
        rep.message = out.message
        rep.asset_class = meta.asset_class if meta else None
        if out.validation_errors:
            rep.warnings.extend(out.validation_errors)
        if out.validation_warnings:
            rep.warnings.extend(out.validation_warnings)
        self.reports[isin] = rep
        if snap is not None and snap.n_holdings > 0:
            self.snapshots[isin] = snap
        else:
            self.snapshots.pop(isin, None)
        self.ripartizioni.pop(isin, None)

    def import_manual(self, isin: str, path: str, *, header_row=None,
                      mapping=None, holdings_date=None) -> RefreshOutcome:
        out = self.resolver.import_manual(isin, path, header_row=header_row,
                                          mapping=mapping, holdings_date=holdings_date)
        self._store_outcome(out)
        for p in self.portfolio.positions:
            if p.isin.upper() == isin.upper():
                p.manual_file = path
        return out

    # ------------------------------------------- ripartizioni pubblicate
    def aggiorna_ripartizioni(self, *, progress=None, force=False, offline=False,
                             xtrackers_only=False) -> dict[str, object]:
        """Scarica, per ogni ETF, la ripartizione che l'emittente pubblica.

        È un'informazione accessoria: serve alla colonna di confronto, non ai
        calcoli. Se una fonte è giù o non pubblica nulla, il valore resta
        None e l'analisi del portafoglio non ne risente in alcun modo.
        """
        n = len(self.portfolio.positions)
        for i, pos in enumerate(self.portfolio.positions, start=1):
            isin = pos.isin.upper()
            if offline:
                self.ripartizioni[isin] = self.published_updater.cached(isin)
                continue
            if progress:
                progress(i, n, isin, N_("ripartizione pubblicata"))
            meta = self.store.get_metadata(isin)
            if meta is None:
                self.ripartizioni[isin] = None
                continue
            from app.catalogo.inventario import e_titolo_non_fondo
            if e_titolo_non_fondo(meta.name):
                # un ETC/ETN/ETP non ha una ripartizione per paesi e settori
                self.ripartizioni[isin] = None
                continue
            prov = self.resolver.provider_for(meta)
            if xtrackers_only and (prov is None or prov.key != 'xtrackers'):
                continue
            if prov is not None and getattr(prov, "solo_import_manuale", False) is True:
                # dalla 1.11.0 (Xtrackers): la tabella veniva da un percorso escluso
                # dal robots.txt; resta l'ultima salvata, con la sua data, e non
                # si segna un errore a ogni aggiornamento
                self.ripartizioni[isin] = self.published_updater.cached(isin)
                continue
            if prov is not None:
                self.ripartizioni[isin] = self.published_updater.update(
                    isin, lambda: (prov.ripartizione_pubblicata(meta, refresh=xtrackers_only)
                                   if prov.key == 'xtrackers' else prov.ripartizione_pubblicata(meta)),
                    force=force)
        return self.ripartizioni

    def stato_ripartizioni(self) -> tuple[dict, dict]:
        """(stati, nomi) per spiegare nella scheda Dati ufficiali gli ETF senza tabella."""
        stati: dict[str, dict] = {}
        nomi: dict[str, str] = {}
        for pos in self.portfolio.positions:
            isin = pos.isin.upper()
            meta = self.store.get_metadata(isin)
            if meta is not None and getattr(meta, "name", None):
                nomi[isin] = meta.name
            stato = dict(self.published_updater.stato(isin) or {"controllato": False})
            stato["identificato"] = meta is not None
            # Si ricontrollano da sole (ogni 24 ore, programma aperto) solo le
            # pubblicazioni degli emittenti che lo consentono: vedi
            # published_updates_due(). Fino alla 1.10.0 erano quelle Xtrackers;
            # dalla 1.11.0 nessuna (la scheda DWS è sotto "Disallow: /api/").
            stato["automatico"] = self._ripartizioni_automatiche(meta)
            stati[isin] = stato
        return stati, nomi

    def _ripartizioni_automatiche(self, meta) -> bool:
        prov = self.resolver.provider_for(meta) if meta is not None else None
        return bool(prov is not None and getattr(prov, "ripartizioni_automatiche", False) is True)

    def published_updates_due(self) -> bool:
        for pos in self.portfolio.positions:
            meta = self.store.get_metadata(pos.isin)
            if (meta and self._ripartizioni_automatiche(meta)
                    and self.published_updater.due(pos.isin)):
                return True
        return False

    # ------------------------------------------------------ profili ETF
    def aggiorna_profili(self, *, progress=None, force: bool = False,
                         offline: bool = False) -> dict[str, object]:
        """Scarica, per ogni ETF, il profilo pubblicato dall'emittente.

        Dalla 1.4.0. Obiettivo, indice, costi, duration e rendimento: servono
        alla scheda di dettaglio e alla parte obbligazionaria, non ai calcoli
        delle esposizioni. Un profilo si ricontrolla se ha più di
        ORE_VALIDITA ore (o con "Forza download"); se la fonte non risponde
        resta l'ultimo valido, con la sua data.
        """
        from app.emittente.profilo import ORE_VALIDITA, ORE_VALIDITA_NAV
        if not hasattr(self, "profili"):
            self.profili = {}
        n = len(self.portfolio.positions)
        catalogo_ubs_controllato = False
        for i, pos in enumerate(self.portfolio.positions, start=1):
            isin = pos.isin.upper()
            if self.cancel_requested:
                break
            if offline:
                self._carica_profilo(isin)
                continue
            meta = self.store.get_metadata(isin)
            prov = self.resolver.provider_for(meta) if meta is not None else None
            # Dalla 1.6.0: il profilo UBS si costruisce dal catalogo gia' salvato,
            # senza rete, e si rifa' ogni volta (cosi' la commissione del catalogo
            # compare subito, senza aspettare che il profilo salvato scada).
            dal_catalogo = prov is not None and prov.key == "ubs"
            if dal_catalogo and not catalogo_ubs_controllato:
                catalogo_ubs_controllato = True
                try:
                    prov._ensure_index()
                except Exception as exc:              # noqa: BLE001
                    log.info("Catalogo UBS non aggiornato: %s", exc)
            eta = self.store.profilo_eta_ore(isin)
            validita = ORE_VALIDITA_NAV if getattr(pos, "quote", None) else ORE_VALIDITA
            if not force and not dal_catalogo and eta is not None and eta < validita:
                self._carica_profilo(isin)
                continue
            if prov is None:
                self._carica_profilo(isin)
                continue
            if progress:
                progress(i, n, isin, N_("scheda dell'emittente"))
            prof = prov.profilo_sicuro(meta)
            if prof is None:
                self._carica_profilo(isin)
                continue
            prof.letto_il = datetime.now()
            prof.nome = prof.nome or meta.name
            try:
                self.store.save_profilo(prof)
            except Exception as exc:                  # noqa: BLE001
                log.info("Profilo di %s non salvato: %s", isin, exc)
            self.profili[isin] = prof
        self.last_result = None
        return self.profili

    def _dati_per_analisi(self) -> tuple[dict, dict, dict]:
        """(classi dichiarate, metriche obbligazionarie, rating pubblicati) per ETF."""
        from app.emittente.profilo import ProfiloETF
        dichiarate: dict[str, str | None] = {}
        metriche: dict[str, dict] = {}
        rating: dict[str, list] = {}
        profili = getattr(self, "profili", {}) or {}
        store = getattr(self, "store", None)
        for pos in self.portfolio.positions:
            isin = pos.isin.upper()
            meta = None
            if store is not None:
                try:
                    meta = store.get_metadata(isin)
                except Exception:                     # noqa: BLE001
                    meta = None
            prof = profili.get(isin)
            if not isinstance(prof, ProfiloETF):
                prof = None
            dichiarata = getattr(meta, "asset_class", None) if meta is not None else None
            if not isinstance(dichiarata, str):
                dichiarata = None
            dichiarate[isin] = dichiarata or (prof.classe if prof is not None else None)
            if prof is not None and (prof.duration is not None or prof.rendimento is not None):
                fonte = prof.emittente or N_("emittente")
                if prof.tipo_duration:
                    fonte = N_("{fonte}, duration {tipo}").format(fonte=fonte,
                                                                  tipo=prof.tipo_duration)
                if prof.tipo_rendimento:
                    fonte = N_("{fonte}, rendimento {tipo}").format(fonte=fonte,
                                                                    tipo=prof.tipo_rendimento)
                metriche[isin] = {"duration": prof.duration, "rendimento": prof.rendimento,
                                  "fonte": fonte, "data": prof.data_metriche}
            if prof is not None and prof.rating_fondo:
                rating[isin] = list(prof.rating_fondo)
        return dichiarate, metriche, rating

    def isin_parte_azionaria(self) -> set[str]:
        """ETF che entrano (anche in parte) nell'analisi azionaria."""
        from app.analytics.aggregation import classi_etf
        dichiarate, _m, _r = self._dati_per_analisi()
        classi = classi_etf(self.portfolio, self.snapshots, self.reports, dichiarate)
        return {isin for isin, e in classi.items() if e.classe.parte != "obbligazioni"}

    def confronto_emittente(self, dimensione: str):
        """Confronto programma / emittente per "paesi" o "settori".

        Dalla 1.4.0 solo sugli ETF della parte azionaria: paesi e settori di un
        ETF obbligazionario hanno un'altra scheda e un altro significato.
        """
        from app.analytics.confronto_emittente import costruisci, esposizioni_per_etf
        azionari = self.isin_parte_azionaria()
        esp = esposizioni_per_etf(self.portfolio, self.snapshots)
        importi = {p.isin.upper(): p.amount for p in self.portfolio.positions
                   if p.isin.upper() in azionari}
        return costruisci(dimensione, importi,
                          {k: v for k, v in esp.get(dimensione, {}).items() if k in azionari},
                          {k: v for k, v in self.ripartizioni.items()
                           if str(k).upper() in azionari})

    # ------------------------------------------------- scheda del singolo ETF
    def scheda_etf(self, isin: str, today: date | None = None):
        """Descrizione e composizione di un ETF del portafoglio (dalla 1.4.0).

        Usa i dati già in memoria (quelli dell'ultimo aggiornamento, completati
        con gli altri emittenti); se l'ETF non è ancora stato aggiornato in
        questa sessione, l'ultima versione salvata, con la sua data.
        """
        from app.analytics.scheda_etf import costruisci_scheda
        isin = isin.strip().upper()
        pos = next((p for p in self.portfolio.positions if p.isin.upper() == isin), None)
        importo = pos.amount if pos is not None else 0.0
        snap = self.snapshots.get(isin)
        if snap is None:
            try:
                snap = self.store.latest_snapshot(isin)
            except Exception:                         # noqa: BLE001
                snap = None
        try:
            meta = self.store.get_metadata(isin)
        except Exception:                             # noqa: BLE001
            meta = None
        prof = (getattr(self, "profili", {}) or {}).get(isin)
        if prof is None:
            self._carica_profilo(isin)
            prof = (getattr(self, "profili", {}) or {}).get(isin)
        if snap is not None:
            self._applica_replica_dichiarata(isin, snap, meta, prof)
        ripartizione = (getattr(self, "ripartizioni", {}) or {}).get(isin)
        if ripartizione is None and getattr(self, "published_updater", None) is not None:
            try:
                ripartizione = self.published_updater.cached(isin)
            except Exception:                         # noqa: BLE001
                ripartizione = None
        scheda = costruisci_scheda(
            isin, importo=importo, snap=snap, meta=meta, profilo=prof,
            report=self.reports.get(isin), oggi=today, ripartizione=ripartizione,
            controllo=self.controllo_info(isin),
            valore_portafoglio=self.portfolio.total_amount or None,
            mercato=self._mercato(isin, meta))
        st = self._stato_etf(isin)
        if st is not None:
            scheda.stato_dati = st.etichetta
        return scheda

    def controllo_info(self, isin: str) -> dict | None:
        """Ultima verifica online di un ETF: date come datetime, esito ed errore."""
        try:
            info = self.store.check_info(isin)
        except Exception:                             # noqa: BLE001
            return None
        if not info:
            return None
        out = dict(info)
        for k in ("last_ok", "last_attempt"):
            try:
                out[k] = datetime.fromisoformat(info[k]) if info.get(k) else None
            except (TypeError, ValueError):
                out[k] = None
        return out

    def _mercato(self, isin: str, meta) -> str | None:
        """Borsa di quotazione principale, solo se il catalogo dell'emittente la indica."""
        if meta is None or getattr(self, "store", None) is None:
            return None
        try:
            prov = self.resolver.provider_for(meta)
            rec = self.store.lookup_provider_index(isin, prov.key) if prov else None
        except Exception:                             # noqa: BLE001
            return None
        pl = (rec or {}).get("payload") or {}
        return pl.get("primaryExchange") or pl.get("exchange") or None

    def _stato_etf(self, isin: str):
        res = self.last_result
        if res is None:
            return None
        from app.analytics.controllo import valuta_etf
        for e in res.etfs:
            if e.isin == isin:
                return valuta_etf(e, offline=getattr(self, "last_refresh_offline", False))
        return None

    # ------------------------------------- replica dichiarata (dalla 1.6.0)
    def _applica_replica_dichiarata(self, isin: str, snap, meta=None, prof=None) -> None:
        """Usa la replica dichiarata nella pagina di prodotto quando il catalogo tace.

        iShares, SPDR, Vanguard, HSBC e J.P. Morgan non dichiarano la replica nel
        catalogo: la scrivono nella pagina del fondo, letta nel profilo. Se la
        pagina dice "sintetica" o "ibrida" l'ETF esce dalle aggregazioni anche se
        il file sembra fatto di titoli reali (è il paniere sostitutivo); se dice
        "fisica" la replica diventa dichiarata. Si cambia solo la copia in memoria:
        il file salvato resta com'è e la regola si riapplica a ogni analisi.
        """
        from app.analytics.replica import determina_replica
        from app.data_quality.validation import classify_basket
        from app.models.core import FetchStatus, ReplicationMethod
        if snap is None or snap.replication != ReplicationMethod.UNKNOWN:
            return
        if snap.status == FetchStatus.MANUAL:
            return
        if meta is None:
            try:
                meta = self.store.get_metadata(isin)
            except Exception:                         # noqa: BLE001
                meta = None
        if prof is None:
            prof = (getattr(self, "profili", {}) or {}).get(isin)
        if prof is None:
            # Trovato dalla verifica del percorso completo: dopo una riapertura
            # (dati dalla cache, senza aver ancora riletto le schede dei fondi) il
            # profilo non era in memoria e un ETF dichiarato "sintetico" nella sua
            # pagina rientrava nei totali. Il profilo si legge dall'archivio.
            try:
                self._carica_profilo(isin)
            except Exception:                         # noqa: BLE001
                pass
            prof = (getattr(self, "profili", {}) or {}).get(isin)
        rd = determina_replica(meta, prof)
        if rd.metodo == ReplicationMethod.UNKNOWN:
            return
        kind, note = classify_basket(snap, rd.metodo,
                                     benchmark_hint=(meta.name if meta is not None else None))
        snap.replication = rd.metodo
        snap.basket_kind = kind
        avviso = N_("Metodo di replica dichiarato nella pagina di prodotto dell'emittente: "
                    "«{testo}» ({replica}).").format(testo=rd.testo_fonte,
                                                      replica=rd.etichetta.lower())
        for n in [avviso] + list(note):
            if n not in snap.warnings:
                snap.warnings.append(n)

    def applica_repliche_dichiarate(self) -> None:
        for pos in self.portfolio.positions:
            isin = pos.isin.upper()
            snap = self.snapshots.get(isin)
            if snap is not None:
                self._applica_replica_dichiarata(isin, snap)

    # ------------------------------------------------ analisi (dalla 1.6.0)
    def qualita_per_etf(self) -> dict[str, object]:
        """isin -> GiudizioQualita dei dati usati come esposizione economica."""
        from app.analytics.composizione import giudica_qualita
        from app.analytics.controllo import valuta_etf
        from app.models.core import DataOrigin, FetchStatus
        res = self.last_result
        out: dict[str, object] = {}
        if res is None:
            return out
        off = getattr(self, "last_refresh_offline", False)
        for e in res.etfs:
            st = valuta_etf(e, offline=off)
            snap = self.snapshots.get(e.isin)
            ricostruita = 0.0
            if snap is not None:
                ricostruita = sum(h.weight for h in snap.holdings
                                  if DataOrigin.DERIVED in (h.country_origin, h.sector_origin))
            out[e.isin] = giudica_qualita(
                status=e.status, n_holdings=e.n_holdings, somma_pesi=e.sum_weights,
                basket_kind=e.basket_kind, livello_freschezza=st.livello.value,
                quota_ricostruita=ricostruita, manuale=e.status == FetchStatus.MANUAL)
        return out

    def contributi(self, dimensione: str, etichetta: str):
        """ETF che formano una voce di Aziende, Paesi o Settori (vedi analytics.contributi)."""
        from app.analytics.contributi import contributi_categoria
        res = self.last_result
        if res is None:
            raise ValueError(N_("Nessuna analisi disponibile: premi 'Aggiorna dati' o 'Analizza'."))
        qualita = {k: v.etichetta for k, v in self.qualita_per_etf().items()}
        return contributi_categoria(res, dimensione, etichetta, qualita=qualita)

    def concentrazione(self):
        from app.analytics.concentrazione import del_portafoglio
        return del_portafoglio(self.last_result) if self.last_result is not None else {}

    def sovrapposizioni(self):
        from app.analytics.sovrapposizione import calcola
        return calcola(self.last_result) if self.last_result is not None else None

    def confronta_etf(self, isins: list[str]):
        """Confronto affiancato (vedi analytics.confronto_etf)."""
        from app.analytics.confronto_etf import confronta
        schede = {i.upper(): self.scheda_etf(i) for i in isins}
        return confronta([i.upper() for i in isins], schede, self.last_result)

    # ------------------------------------------------- catalogo (dalla 1.6.0)
    def catalogo(self) -> list:
        """Inventario salvato dei cataloghi ufficiali (vedi app.catalogo.inventario)."""
        from app.catalogo.inventario import carica
        return carica(self.store)

    def aggiorna_catalogo(self, *, emittenti=None, progress=None) -> dict:
        """Rilegge i cataloghi ufficiali e aggiorna l'inventario (rete)."""
        from app.catalogo.inventario import carica, raccogli, salva
        if hasattr(self, "_cancel"):
            self._cancel.clear()
        provs = {p.key: p for p in self.resolver.providers}
        gia = {}
        try:
            from dataclasses import asdict
            gia = {v.isin: asdict(v) for v in carica(self.store)}
        except Exception:                             # noqa: BLE001
            gia = {}
        voci, errori = raccogli(provs, self.store, emittenti=emittenti, progress=progress,
                                annulla=lambda: self.cancel_requested, gia_noti=gia)
        letti = {v.emittente for v in voci}
        conteggi = salva(self.store, voci, letti)
        return {"voci": len(voci), "errori": errori, "conteggi": conteggi,
                "interrotto": self.cancel_requested}

    def aggiorna_un_etf(self, isin: str, *, force: bool = False) -> RefreshOutcome:
        """Aggiorna dalla fonte online un solo ETF (pulsante della sua scheda).

        Stesse regole di "Aggiorna dati": un file più vecchio non sostituisce
        quello salvato, un errore lascia i dati precedenti con la loro data.
        Il completamento di paese e settore usa l'anagrafica già raccolta
        (nessun universo di riferimento scaricato per un solo ETF).
        """
        from app.analytics.anagrafica import azzera_completamenti, completa
        isin = isin.strip().upper()
        pos = next((p for p in self.portfolio.positions if p.isin.upper() == isin), None)
        if pos is None:
            pos = PortfolioPosition(isin, 0.0)
        if hasattr(self, "_cancel"):
            self._cancel.clear()
        if pos.manual_file and (gia := self._import_manuale_salvato(pos)):
            out = gia
        else:
            out = self.resolver.refresh(pos, force=force)
        self._store_outcome(out)
        snap = self.snapshots.get(isin)
        if snap is not None:
            try:
                self.store.registra_anagrafica(snap)
                azzera_completamenti(snap)
                completa(snap, self.store)
            except Exception as exc:                  # noqa: BLE001
                log.info("Completamento di %s non riuscito: %s", isin, exc)
        try:
            meta = self.store.get_metadata(isin)
            prov = self.resolver.provider_for(meta) if meta is not None else None
            if prov is not None:
                prof = prov.profilo_sicuro(meta)
                if prof is not None:
                    prof.letto_il = datetime.now()
                    prof.nome = prof.nome or meta.name
                    self.store.save_profilo(prof)
                    self.profili[isin] = prof
                self.ripartizioni[isin] = self.published_updater.update(
                    isin, lambda: prov.ripartizione_pubblicata(meta), force=force)
        except Exception as exc:                      # noqa: BLE001
            log.info("Profilo o ripartizione di %s non aggiornati: %s", isin, exc)
        self.last_result = None
        return out

    # -------------------------------------------------------------- analyse
    def analyse(self, today: date | None = None) -> AnalysisResult:
        # Dalla 1.6.0: la replica scritta nella pagina di prodotto vale anche
        # per gli emittenti che non la dichiarano nel catalogo.
        try:
            self.applica_repliche_dichiarate()
        except Exception as exc:                      # noqa: BLE001
            log.warning("Replica dichiarata non applicata: %s", exc)
        dichiarate, metriche, rating = self._dati_per_analisi()
        res = analyse(self.portfolio, self.snapshots, self.reports, today=today,
                      dichiarate=dichiarate, metriche_obbligazionarie=metriche,
                      rating_pubblicati=rating)
        self.last_result = res
        self._registra_fotografia(res, today)
        return res

    def _registra_fotografia(self, res, today: date | None = None) -> None:
        """Dalla 1.5.0: fotografia del giorno (solo percentuali) per "Cosa è cambiato".

        Si registra solo un'analisi con dati veri (almeno un ETF analizzato):
        un portafoglio vuoto o mai aggiornato non è una fotografia utile.
        """
        store = getattr(self, "store", None)
        if store is None or not self.portfolio.positions or res.analysed_value <= 0:
            return
        if not any(e.n_holdings for e in res.etfs):
            return
        try:
            from app.analytics.variazioni import fotografia
            store.salva_fotografia(fotografia(res, self.portfolio, giorno=today))
        except Exception as exc:                      # noqa: BLE001
            log.debug("Fotografia del portafoglio non salvata: %s", exc)


    # ================================================= dalla 1.5.0
    # ------------------------------------------------------ dati di supporto
    def metadati(self) -> dict:
        """isin -> ETFMetadata degli ETF del portafoglio (None se mai riconosciuto)."""
        out = {}
        store = getattr(self, "store", None)
        for pos in self.portfolio.positions:
            isin = pos.isin.upper()
            try:
                out[isin] = store.get_metadata(isin) if store is not None else None
            except Exception:                         # noqa: BLE001
                out[isin] = None
        return out

    def nomi_etf(self) -> dict[str, str]:
        out = {}
        meta = self.metadati()
        for pos in self.portfolio.positions:
            isin = pos.isin.upper()
            rep = self.reports.get(isin)
            m = meta.get(isin)
            out[isin] = (getattr(m, "name", None) or (rep.name if rep and rep.name != isin else None)
                         or pos.label or isin)
        return out

    def _profili_validi(self) -> dict:
        from app.emittente.profilo import ProfiloETF
        out = {}
        for pos in self.portfolio.positions:
            isin = pos.isin.upper()
            prof = (getattr(self, "profili", {}) or {}).get(isin)
            if prof is None:
                self._carica_profilo(isin)
                prof = (getattr(self, "profili", {}) or {}).get(isin)
            if isinstance(prof, ProfiloETF):
                out[isin] = prof
        return out

    # ------------------------------------------------------------------ costi
    def costi(self):
        """TER di ogni ETF, TER medio ponderato e euro l'anno (app.analytics.costi)."""
        from app.analytics.costi import calcola_costi
        return calcola_costi(self.portfolio, self._profili_validi(), self.metadati(),
                             self.nomi_etf())

    # -------------------------------------------------- parte azionaria per ETF
    def valori_azionari(self) -> dict[str, float]:
        """isin -> euro che l'ETF porta nella parte azionaria.

        ETF azionari: tutto l'importo; misti: l'importo per la quota di azioni
        nella composizione pubblicata; obbligazionari: nulla.
        """
        from app.analytics.aggregation import classi_etf
        from app.analytics.classe import quote_composizione
        dichiarate, _m, _r = self._dati_per_analisi()
        classi = classi_etf(self.portfolio, self.snapshots, self.reports, dichiarate)
        out: dict[str, float] = {}
        for pos in self.portfolio.positions:
            isin = pos.isin.upper()
            esito = classi.get(isin)
            parte = esito.classe.parte if esito is not None else "azioni"
            if parte == "obbligazioni":
                continue
            if parte == "righe":
                snap = self.snapshots.get(isin)
                az, ob, _altro = quote_composizione(snap) if snap is not None else (0.0, 0.0, 0.0)
                if az + ob <= 0:
                    continue
                out[isin] = pos.amount * az / 100.0
            else:
                out[isin] = pos.amount
        return out

    def fattori(self):
        """Dimensione, stile e valutazione (P/E, P/B) della parte azionaria."""
        from app.analytics.fattori import analizza_fattori
        return analizza_fattori(self.valori_azionari(), self._profili_validi(),
                                self.metadati(), self.nomi_etf())

    # ------------------------------------------------------------------- aree
    def aree(self, per: str = "area"):
        """Esposizione della parte azionaria per area geografica o per mercato."""
        from app.analytics.aree import raggruppa
        if self.last_result is None:
            self.analyse()
        res = self.last_result
        return raggruppa([(b.label, b.exposure) for b in res.countries], per=per)

    def aree_resto(self) -> list[tuple[str, float]]:
        """Parte azionaria che non ha un paese, quindi nessuna area (dalla 1.5.0).

        Serve perché le quote delle aree, come quelle dei paesi, sommino al 100%
        della parte azionaria: [(etichetta, euro)], solo voci diverse da zero.
        """
        if self.last_result is None:
            self.analyse()
        res = self.last_result
        from app.analytics.contributi import RIGA_NON_ELENCATA
        out = []
        liquidita = float(getattr(res, "non_security_exposure", 0.0) or 0.0)
        non_analizzato = float(res.equity_base - getattr(res, "equity_analysed_value", 0.0))
        # Dalla 1.7.0 anche la quota che i file non elencano (pesi che sommano
        # a meno del 100%): senza questa riga le aree non arrivavano al 100%.
        non_elencata = float(sum((getattr(res, "unlisted_by_etf", None) or {}).values()))
        if abs(liquidita) >= 0.005:
            out.append((N_("Liquidità e derivati negli ETF"), liquidita))
        if abs(non_elencata) >= 0.005:
            out.append((RIGA_NON_ELENCATA, non_elencata))
        if non_analizzato >= 0.005:
            out.append((N_("ETF non analizzati (esclusi o senza dati)"), non_analizzato))
        return out

    def aree_obbligazioni(self, per: str = "area"):
        """Esposizione della parte obbligazionaria per area (paese dell'emittente)."""
        from app.analytics.aree import raggruppa
        if self.last_result is None:
            self.analyse()
        bond = getattr(self.last_result, "bond", None)
        if bond is None:
            return []
        return raggruppa([(v.etichetta, v.esposizione) for v in (bond.paesi or [])], per=per)

    # -------------------------------------------------------------- obiettivi
    def imposta_obiettivi(self, obiettivi: dict) -> list[str]:
        """Salva gli obiettivi nel portafoglio. Restituisce gli errori (vuoto = ok)."""
        from app.analytics.obiettivi import problemi, pulisci
        ob = pulisci(obiettivi)
        errori = problemi(ob)
        if errori:
            return errori
        self.portfolio.obiettivi = ob
        return []

    def esito_obiettivi(self, versamento: float = 0.0):
        from app.analytics.aree import AREE
        from app.analytics.obiettivi import AZIONI, ALTRO, OBBLIGAZIONI, confronta
        if self.last_result is None:
            self.analyse()
        res = self.last_result
        totale = res.portfolio_value
        azioni = res.equity_value if res.bond_value > 0 else (res.equity_value or totale)
        # ETF non classificati / materie prime: sono nella parte "azioni" del motore,
        # ma per gli obiettivi contano come "altro"
        altro = 0.0
        from app.models.core import ClasseETF
        for e in res.etfs:
            if e.classe in (ClasseETF.MATERIE_PRIME.value, ClasseETF.ALTRO.value,
                            ClasseETF.NON_DETERMINATA.value):
                pos = next((p for p in self.portfolio.positions if p.isin.upper() == e.isin), None)
                altro += pos.amount if pos is not None else 0.0
        azioni = max(0.0, azioni - altro)
        valori_tipi = {AZIONI: azioni, OBBLIGAZIONI: res.bond_value, ALTRO: altro}
        aree = self.aree("area")
        valori_aree = {v.etichetta: v.esposizione for v in aree if v.etichetta in AREE}
        # Le aree si confrontano sulla parte azionaria con paese noto: cio' che non ha
        # un paese (ETF non analizzati, liquidita', titoli senza paese) non si
        # attribuisce a nessuna area e si dichiara nella nota.
        base_aree = sum(valori_aree.values())
        non_class = max(0.0, res.equity_base - base_aree)
        return confronta(self.portfolio.obiettivi or {}, valori_tipi=valori_tipi,
                         valori_aree=valori_aree, base_aree=base_aree,
                         valori_etf={p.isin.upper(): p.amount for p in self.portfolio.positions},
                         nomi_etf=self.nomi_etf(), versamento=versamento,
                         non_classificato_aree=non_class)

    # ------------------------------------------------------------- variazioni
    def variazioni_portafoglio(self):
        """Confronto fra l'ultima fotografia e quella del giorno precedente più recente.

        None se non ci sono ancora due giorni diversi da confrontare.
        """
        from app.analytics.variazioni import confronta_fotografie
        foto = self.store.fotografie(limite=60)
        if len(foto) < 2:
            return None
        return confronta_fotografie(foto[1], foto[0])

    def variazioni_etf(self) -> dict[str, list]:
        """isin -> confronti fra composizioni (dal più recente) per gli ETF del portafoglio."""
        out = {}
        for pos in self.portfolio.positions:
            isin = pos.isin.upper()
            v = self.store.variazioni_etf(isin)
            if v:
                out[isin] = v
        return out

    # ---------------------------------------------- importi da quote x NAV
    def ha_quote(self) -> bool:
        return any(p.quote for p in self.portfolio.positions)

    def aggiorna_valutazioni(self, *, offline: bool = False, oggi: date | None = None) -> list:
        """Ricalcola gli importi delle posizioni in quote dal NAV ufficiale.

        Prima si aggiornano i cambi BCE (solo se servono: NAV in valuta
        diversa dall'euro e cambi del giorno non ancora salvati). Restituisce
        un EsitoValutazione per ogni posizione in quote.
        """
        from app.analytics.valutazione import aggiorna_cambi, valuta_posizione
        posizioni = [p for p in self.portfolio.positions if p.quote]
        if not posizioni:
            return []
        profili = self._profili_validi()
        if not offline:
            valute = {(getattr(profili.get(p.isin.upper()), "valuta_nav", None) or "").upper()
                      for p in posizioni} - {"", "EUR"}
            if valute:
                ultimo = self.store.ultimo_giorno_cambi()
                oggi_ = oggi or date.today()
                if ultimo is None or (oggi_ - ultimo).days > 3:
                    aggiorna_cambi(self.http, self.store, storico=True)
                elif ultimo < oggi_:
                    aggiorna_cambi(self.http, self.store, storico=False)
        esiti = []
        for pos in posizioni:
            esito = valuta_posizione(pos.isin.upper(), pos.quote, profili.get(pos.isin.upper()),
                                     self.store, oggi=oggi)
            if esito.importo is not None and esito.importo > 0:
                pos.amount = esito.importo
                pos.valutazione = esito.valutazione
                self.__dict__.setdefault("_esiti_quote", {}).pop(pos.isin.upper(), None)
            else:
                self.__dict__.setdefault("_esiti_quote", {})[pos.isin.upper()] = esito.messaggio
            esiti.append(esito)
        self.last_result = None
        return esiti

    def quote_da_segnalare(self, oggi: date | None = None) -> list[dict]:
        """Posizioni in quote con importo non calcolato o calcolato da un NAV vecchio.

        Servono agli avvisi (app.analytics.controllo.riepiloga, parametro quote).
        """
        from app.analytics.valutazione import GIORNI_MASSIMI_NAV
        oggi = oggi or date.today()
        nomi = {}
        try:
            nomi = self.nomi_etf()
        except Exception:                             # noqa: BLE001
            pass
        out = []
        for p in self.portfolio.positions:
            if not p.quote:
                continue
            isin = p.isin.upper()
            v = p.valutazione
            msg = getattr(self, "_esiti_quote", {}).get(isin, "")
            voce = {"isin": isin, "nome": nomi.get(isin, ""), "quote": p.quote,
                    "importo": p.amount, "messaggio": msg, "data_nav": None}
            if v is None:
                if not msg:
                    voce["messaggio"] = N_("Il valore della quota (NAV) non è ancora stato letto "
                                           "dall'emittente: premi 'Aggiorna dati'.")
                out.append(voce)
                continue
            riferimento = v.data_nav or (v.calcolato_il.date() if v.calcolato_il else None)
            if msg or (riferimento is not None and (oggi - riferimento).days > GIORNI_MASSIMI_NAV):
                voce["data_nav"] = riferimento or oggi
                out.append(voce)
        return out

    def imposta_importo(self, isin: str, importo: float) -> None:
        """Importo scritto a mano: la posizione torna "in euro" (niente quote)."""
        isin = isin.strip().upper()
        for p in self.portfolio.positions:
            if p.isin.upper() == isin:
                if importo < 0:
                    raise ValueError(N_("L'importo deve essere positivo."))
                p.amount = float(importo)
                p.quote = None
                p.valutazione = None
                getattr(self, "_esiti_quote", {}).pop(isin, None)
                self.last_result = None
                return
        raise KeyError(isin)

    def imposta_quote(self, isin: str, quote: float | None) -> None:
        isin = isin.strip().upper()
        for p in self.portfolio.positions:
            if p.isin.upper() == isin:
                if quote is not None and not (quote > 0):
                    raise ValueError(N_("Il numero di quote deve essere positivo."))
                p.quote = quote
                p.valutazione = None
                getattr(self, "_esiti_quote", {}).pop(isin, None)
                self.last_result = None
                return
        raise KeyError(isin)

    # -------------------------------------------------------------- simulatore
    def simula(self, posizioni: list[tuple[str, float]], *, progress=None,
               offline: bool = False, annulla: threading.Event | None = None):
        """Analizza un portafoglio IPOTETICO senza toccare quello vero.

        posizioni: [(isin, importo)]. Gli ETF che il programma non ha ancora
        si scaricano dalle stesse fonti ufficiali (e restano in cache, come
        sempre); il portafoglio, le analisi e la fotografia del giorno NON
        cambiano. Restituisce un app.analytics.simulatore.Simulazione.

        annulla (dalla 1.8.0): se viene impostato, gli ETF nuovi non ancora
        scaricati restano senza dati (contano nell'importo, non nelle
        esposizioni, come un ETF la cui fonte non risponde) e il confronto si
        fa subito con quello che c'è. L'ETF in corso di download si completa.
        """
        from app.analytics.aggregation import analyse
        from app.analytics.simulatore import confronta_simulazione
        from app.models.core import Portfolio as _Portfolio
        if self.last_result is None:
            self.analyse()
        prima = self.last_result
        nuove = [PortfolioPosition(i.strip().upper(), float(a)) for i, a in posizioni if a > 0]
        snapshots = dict(self.snapshots)
        reports = dict(self.reports)
        scaricati, problemi, non_scaricati = [], [], []

        def interrotta() -> bool:
            return annulla is not None and annulla.is_set()

        for k, pos in enumerate(nuove, start=1):
            isin = pos.isin
            if isin in snapshots:
                continue
            if interrotta():
                non_scaricati.append(isin)
                problemi.append((isin, N_("non scaricato: simulazione interrotta")))
                meta = self.store.get_metadata(isin)
                reports[isin] = ETFReport(
                    isin=isin, name=(meta.name if meta and meta.name else isin),
                    provider=meta.provider if meta else None, amount=0.0, method=None,
                    source_url=None, source_type=None, holdings_date=None,
                    status=FetchStatus.FAILED,
                    message=N_("Non scaricato: simulazione interrotta."))
                continue
            if progress:
                progress(k, len(nuove), isin, N_("dati per la simulazione"))
            out = self.resolver.load_from_cache(isin) if offline else \
                self.resolver.refresh(PortfolioPosition(isin, 0.0))
            if out.snapshot is not None and out.snapshot.n_holdings:
                snapshots[isin] = out.snapshot
                scaricati.append(isin)
            else:
                problemi.append((isin, out.message or N_("dati non disponibili")))
            meta = out.meta or self.store.get_metadata(isin)
            rep = ETFReport(isin=isin, name=(meta.name if meta and meta.name else isin),
                            provider=meta.provider if meta else None, amount=0.0,
                            method=out.snapshot.method if out.snapshot else None,
                            source_url=out.snapshot.source_url if out.snapshot else None,
                            source_type=out.snapshot.source_type.value if out.snapshot else None,
                            holdings_date=out.snapshot.holdings_date if out.snapshot else None)
            rep.status = out.status
            rep.message = out.message
            rep.asset_class = meta.asset_class if meta else None
            reports[isin] = rep
        if snapshots:
            from app.analytics.anagrafica import completa
            for isin in scaricati:
                try:
                    self.store.registra_anagrafica(snapshots[isin])
                    completa(snapshots[isin], self.store)
                except Exception as exc:              # noqa: BLE001
                    log.debug("Completamento per la simulazione non riuscito: %s", exc)
        # profilo dell'emittente (TER, classe dichiarata) degli ETF nuovi: si legge
        # come per quelli del portafoglio, se manca o ha piu' di ORE_VALIDITA ore
        profili = self._profili_validi()
        for p in nuove:
            if p.isin not in profili:
                # dopo un'interruzione si usano solo i profili già salvati
                prof = self._profilo_per_simulazione(p.isin, offline=offline or interrotta())
                if prof is not None:
                    profili[p.isin] = prof
        # Dalla 1.7.0: per gli ETF scaricati apposta vale la stessa regola del
        # portafoglio vero. Se la pagina del fondo dichiara la replica sintetica
        # (iShares, SPDR, Vanguard... non la scrivono nel catalogo) il paniere
        # sostitutivo resta fuori; prima nella simulazione entrava nei totali.
        for isin in scaricati:
            try:
                self._applica_replica_dichiarata(isin, snapshots[isin],
                                                 self.store.get_metadata(isin), profili.get(isin))
            except Exception as exc:                  # noqa: BLE001
                log.debug("Replica dichiarata non applicata a %s: %s", isin, exc)
        dichiarate, metriche, rating = self._dati_per_analisi()
        for pos in nuove:
            if pos.isin not in dichiarate:
                meta = self.store.get_metadata(pos.isin)
                dichiarata = getattr(meta, "asset_class", None) if meta else None
                prof = profili.get(pos.isin)
                dichiarate[pos.isin] = dichiarata or (getattr(prof, "classe", None)
                                                      if prof is not None else None)
        ipotetico = _Portfolio(positions=nuove, currency=self.portfolio.currency,
                               name=N_("Simulazione"))
        dopo = analyse(ipotetico, snapshots, reports, dichiarate=dichiarate,
                       metriche_obbligazionarie=metriche, rating_pubblicati=rating)
        from app.analytics.costi import calcola_costi
        metadati = {p.isin: self.store.get_metadata(p.isin) for p in nuove}
        costi_prima = self.costi()
        costi_dopo = calcola_costi(ipotetico, profili, metadati,
                                   {k: (getattr(v, "name", None) or k) for k, v in metadati.items()})
        sim = confronta_simulazione(prima, dopo, self.portfolio, ipotetico,
                                    costi_prima=costi_prima, costi_dopo=costi_dopo,
                                    snapshots=snapshots, problemi=problemi,
                                    dichiarate=dichiarate)
        sim.non_scaricati = non_scaricati
        return sim

    def _profilo_per_simulazione(self, isin: str, *, offline: bool = False):
        """Profilo pubblicato di un ETF che non è nel portafoglio (per il simulatore)."""
        from app.emittente.profilo import ORE_VALIDITA
        prof = None
        try:
            prof = self.store.get_profilo(isin)
            eta = self.store.profilo_eta_ore(isin)
            if offline or (prof is not None and eta is not None and eta < ORE_VALIDITA):
                return prof
            meta = self.store.get_metadata(isin)
            prov = self.resolver.provider_for(meta) if meta is not None else None
            if prov is None:
                return prof
            nuovo = prov.profilo_sicuro(meta)
            if nuovo is None:
                return prof
            nuovo.letto_il = datetime.now()
            nuovo.nome = nuovo.nome or meta.name
            self.store.save_profilo(nuovo)
            return nuovo
        except Exception as exc:                      # noqa: BLE001
            log.info("Profilo di %s per la simulazione non letto: %s", isin, exc)
            return prof

    def applica_simulazione(self, posizioni: list[tuple[str, float]]) -> None:
        """Rende reale il portafoglio simulato (importi in euro; le quote si perdono
        solo per gli ETF di cui la simulazione ha cambiato l'importo)."""
        attuali = {p.isin.upper(): p for p in self.portfolio.positions}
        nuove_isin = set()
        for isin, importo in posizioni:
            isin = isin.strip().upper()
            if importo <= 0:
                continue
            nuove_isin.add(isin)
            p = attuali.get(isin)
            if p is None:
                self.add_position(isin, float(importo))
            elif abs(p.amount - importo) > 0.005:
                self.imposta_importo(isin, float(importo))
        for isin in list(attuali):
            if isin not in nuove_isin:
                self.remove_position(isin)
        self.last_result = None

    # ---------------------------------------------------------- import broker
    def importa_posizioni(self, voci: list[dict], *, sostituisci: bool = False) -> dict:
        """Importa righe già scelte dall'utente: [{"isin", "importo", "quote"}].

        sostituisci=True: il portafoglio diventa esattamente l'elenco importato
        (con copia di sicurezza, come "Rimuovi tutti"); False: si aggiungono le
        righe nuove e si aggiornano quelle già presenti.
        """
        copia = None
        if sostituisci and self.portfolio.positions:
            copia = self.remove_all(copia=True)
        aggiunti = aggiornati = 0
        presenti = {p.isin.upper() for p in self.portfolio.positions}
        for v in voci:
            isin = str(v.get("isin") or "").strip().upper()
            importo = float(v.get("importo") or 0.0)
            quote = v.get("quote")
            if not isin or (importo <= 0 and not quote):
                continue
            if isin in presenti:
                aggiornati += 1
            else:
                aggiunti += 1
            self.add_position(isin, max(importo, 0.0), quote=float(quote) if quote else None)
            presenti.add(isin)
        self.last_result = None
        return {"aggiunti": aggiunti, "aggiornati": aggiornati, "copia": copia}

    def isin_noti_cataloghi(self, isins) -> set[str]:
        """ISIN presenti nei cataloghi degli emittenti già scaricati (quindi ETF)."""
        out = set()
        for isin in isins:
            try:
                if self.store.lookup_provider_index(isin) is not None or \
                        self.store.get_metadata(isin) is not None:
                    out.add(isin.upper())
            except Exception:                         # noqa: BLE001
                continue
        return out

    # --------------------------------------------------------------- export
    def export_csv(self, out_dir: str | Path, dati=None, formato: str | None = None) -> list[Path]:
        """Tutti i CSV. formato: "it" (punto e virgola, virgola decimale) o "int"
        (virgola, punto decimale); None = quello scelto in Impostazioni (dalla 1.8.0)."""
        from app.exporters.celle import formato_csv
        with formato_csv(formato):
            return self._export_csv(out_dir, dati)

    def _export_csv(self, out_dir: str | Path, dati=None) -> list[Path]:
        from app.exporters.csv_export import export_all
        if self.last_result is None:
            self.analyse()
        try:
            qualita = {k: v.etichetta for k, v in self.qualita_per_etf().items()}
        except Exception as exc:                      # noqa: BLE001
            log.info("Qualità dei dati non esportata: %s", exc)
            qualita = {}
        paths = export_all(self.last_result, self.snapshots, out_dir, qualita=qualita)
        # dalla 1.5.0: costi, aree, fattori, obiettivi, variazioni
        try:
            from app.exporters.csv_export import export_150
            paths.extend(export_150(dati if dati is not None else self.dati_report(), out_dir))
        except Exception as exc:                      # noqa: BLE001
            log.warning("CSV della 1.5.0 non esportati: %s", exc)
        try:
            from app.exporters.csv_export import export_controllo
            paths.append(export_controllo(self.controllo(), out_dir))
        except Exception as exc:                      # noqa: BLE001
            log.warning("controllo.csv non esportato: %s", exc)
        if any(self.ripartizioni.values()):
            # Dalla 1.7.0 con le stesse regole degli altri CSV: virgola decimale,
            # si/no, date senza microsecondi (prima "1e-05", "True", ".345678").
            from app.exporters.celle import scrivi_csv
            righe = []
            for isin, rip in self.ripartizioni.items():
                if rip is None:
                    continue
                for dimension, values in (("componenti", rip.componenti),
                                          ("paesi", rip.paesi), ("settori", rip.settori)):
                    for row in values:
                        righe.append([isin, rip.riferimento, rip.data, dimension,
                                      row.etichetta_fonte, row.percentuale, bool(rip.completa),
                                      rip.fonte_url, " ".join(rip.note), rip.verificato_il,
                                      rip.prossimo_controllo, rip.errore_aggiornamento])
            paths.append(scrivi_csv(
                Path(out_dir) / "dati_emittente.csv",
                ["etf_isin", "riferimento", "data", "dimensione", "voce", "peso_percentuale",
                 "elenco_completo", "fonte", "note", "ultimo_controllo", "prossimo_controllo",
                 "errore_aggiornamento"], righe))
        return paths

    def export_excel(self, path: str | Path) -> Path:
        from app.exporters.excel_export import export_excel
        dati = self.dati_report()
        return export_excel(self.last_result, self.snapshots, path,
                            published=dati.pubblicati, controllo=dati.ctl, dati=dati)

    # ------------------------------------------------- report ed esportazione
    def dati_report(self):
        """Tutto ciò che Excel e PDF mostrano, calcolato una volta (vedi dati_report.py)."""
        from app.exporters.dati_report import costruisci_dati
        if self.last_result is None:
            self.analyse()
        ctl = conf_p = conf_s = None
        try:
            ctl = self.controllo()
        except Exception as exc:                      # noqa: BLE001
            log.warning("Stato dei dati non disponibile per il report: %s", exc)
        for dim in ("paesi", "settori"):
            try:
                conf = self.confronto_emittente(dim)
            except Exception as exc:                  # noqa: BLE001
                log.info("Confronto con l'emittente (%s) non disponibile: %s", dim, exc)
                conf = None
            if dim == "paesi":
                conf_p = conf
            else:
                conf_s = conf
        dati = costruisci_dati(self.last_result, ctl=ctl, conf_paesi=conf_p,
                               conf_settori=conf_s, nome_portafoglio=self.portfolio.name,
                               pubblicati=getattr(self, "ripartizioni", {}))
        self._completa_dati_150(dati)
        return dati

    def _completa_dati_150(self, dati) -> None:
        """Costi, fattori, aree, obiettivi, variazioni e quote nel report (dalla 1.5.0).

        Ogni parte si calcola a sé: se una non è disponibile, il resto del
        report non ne risente.
        """
        passi = [
            ("costi", lambda: self.costi()),
            ("fattori", lambda: self.fattori()),
            ("aree", lambda: self.aree("area")),
            ("mercati", lambda: self.aree("mercato")),
            ("aree_obbligazioni", lambda: self.aree_obbligazioni("area")),
            ("aree_resto", lambda: self.aree_resto()),
            ("variazioni", lambda: self.variazioni_portafoglio()),
            ("variazioni_etf", lambda: self.variazioni_etf()),
            ("nomi_etf", lambda: self.nomi_etf()),
            # dalla 1.10.0: appendice del PDF con le notizie sul portafoglio
            ("notizie", lambda: self.notizie_report()),
        ]
        if self.portfolio.obiettivi:
            passi.append(("obiettivi", lambda: self.esito_obiettivi(0.0)))
        for nome, fn in passi:
            try:
                setattr(dati, nome, fn())
            except Exception as exc:                  # noqa: BLE001
                log.info("Report: %s non disponibile (%s)", nome, exc)
        for p in self.portfolio.positions:
            if p.quote:
                v = p.valutazione
                dati.quote[p.isin.upper()] = {
                    "quote": p.quote, "nav": v.nav if v else None,
                    "valuta_nav": v.valuta if v else None, "data_nav": v.data_nav if v else None,
                    "cambio": v.cambio if v else None, "data_cambio": v.data_cambio if v else None}

    def esporta_tutto(self, cartella: str | Path, *, sottocartella_datata: bool = True) -> dict:
        """Excel (tabelle e grafici) + CSV. Restituisce {"cartella", "excel", "csv"}.

        Con sottocartella_datata (default, usato dalla finestra) ogni esportazione
        finisce in una cartella nuova "Analisi portafoglio AAAA-MM-GG HH.MM": non
        si sovrascrive mai un'esportazione precedente né un file aperto in Excel.
        """
        from app.exporters.excel_export import export_excel
        dati = self.dati_report()
        from app.i18n import tr
        base = Path(cartella)
        if sottocartella_datata:
            # nome nella lingua dell'interfaccia (dalla 1.9.0): è un file per l'utente
            nome = tr("Analisi portafoglio {data}", data=f"{dati.generato:%Y-%m-%d %H.%M}")
            dest, i = base / nome, 2
            while dest.exists():
                dest, i = base / f"{nome} ({i})", i + 1
        else:
            dest = base
        dest.mkdir(parents=True, exist_ok=True)
        excel = export_excel(self.last_result, self.snapshots,
                             dest / (tr("Analisi portafoglio {data}",
                                         data=f"{dati.generato:%Y-%m-%d}") + ".xlsx"),
                             published=dati.pubblicati, controllo=dati.ctl, dati=dati)
        csv = self.export_csv(dest / "CSV", dati=dati)
        return {"cartella": dest, "excel": excel, "csv": csv}

    def report_pdf(self, percorso: str | Path) -> Path:
        from app.exporters.pdf_report import genera_report_pdf
        p = Path(percorso)
        if p.suffix.lower() != ".pdf":
            p = p.with_name(p.name + ".pdf")
        return genera_report_pdf(self.dati_report(), p)

    def close(self) -> None:
        try:
            self.resolver.close()
        except Exception:
            pass
