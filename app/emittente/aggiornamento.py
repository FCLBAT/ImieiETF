"""Cache persistente e scadenze per le ripartizioni pubblicate."""
from dataclasses import asdict
from datetime import date, datetime, timedelta
import json

from app.emittente.modelli import RipartizionePubblicata, VocePubblicata
from app.i18n import N_

CHECK_INTERVAL = timedelta(hours=24)
RETRY_INTERVAL = timedelta(hours=1)


def encode(report):
    return json.dumps(asdict(report), default=lambda v: v.isoformat(), ensure_ascii=False)


def decode(payload):
    if not payload:
        return None
    data = json.loads(payload)
    data["data"] = date.fromisoformat(data["data"]) if data.get("data") else None
    for key in ("verificato_il", "prossimo_controllo"):
        data[key] = datetime.fromisoformat(data[key]) if data.get(key) else None
    for key in ("paesi", "settori", "componenti"):
        data[key] = [VocePubblicata(**v) for v in data.get(key, [])]
    return RipartizionePubblicata(**data)


class PublishedUpdater:
    def __init__(self, store):
        self.store = store

    def _row(self, isin):
        return self.store.conn.execute("SELECT * FROM published_report WHERE isin=?", (isin,)).fetchone()

    def cached(self, isin):
        row = self._row(isin)
        try:
            return decode(row["payload"]) if row else None
        except (ValueError, TypeError, KeyError):
            return None

    def stato(self, isin):
        """Esito dell'ultimo controllo: None se mai controllato.

        Serve solo a spiegare all'utente perché manca una tabella ufficiale.
        """
        row = self._row(isin)
        if not row:
            return None
        try:
            prossimo = datetime.fromisoformat(row["next_check"]) if row["next_check"] else None
        except (ValueError, TypeError):
            prossimo = None
        return {"controllato": True, "errore": row["error"], "prossimo": prossimo}

    def due(self, isin, now=None):
        row = self._row(isin)
        try:
            return not row or datetime.fromisoformat(row["next_check"]) <= (now or datetime.now())
        except (ValueError, TypeError):
            return True

    def update(self, isin, fetch, *, force=False, offline=False, now=None):
        now = now or datetime.now()
        previous = self.cached(isin)
        if offline or (not force and not self.due(isin, now)):
            return previous
        report, error = previous, None
        try:
            fresh = fetch()
            if fresh is None:
                raise ValueError(N_("Nessuna ripartizione pubblicata disponibile."))
            if fresh.etf_isin != isin or fresh.data is None or fresh.data > now.date():
                raise ValueError(N_("Identità o data della ripartizione non valida."))
            same_basis = (previous and previous.riferimento == fresh.riferimento
                          and previous.benchmark == fresh.benchmark)
            if same_basis and previous.data and fresh.data < previous.data:
                raise ValueError(N_("La fonte restituisce dati meno recenti: "
                                    "conservati gli ultimi validi."))
            report = fresh
            error = fresh.errore_aggiornamento
            report.verificato_il = now
        except Exception as exc:
            error = str(exc)
        next_check = now + (RETRY_INTERVAL if error else CHECK_INTERVAL)
        if report:
            report.errore_aggiornamento = error
            report.prossimo_controllo = next_check
        self.store.conn.execute(
            "INSERT OR REPLACE INTO published_report(isin,payload,next_check,error) VALUES(?,?,?,?)",
            (isin, encode(report) if report else None, next_check.isoformat(), error))
        self.store.conn.commit()
        return report
