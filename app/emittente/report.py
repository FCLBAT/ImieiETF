"""Presentazione separata dei dati pubblicati: mai confonderli col look-through."""
from html import escape
from datetime import date

from app.analytics.normalization import paese_it, settore_it
from app.i18n import N_
from app.utils.formato import data, data_breve, data_ora, percentuale
from app.utils.parsing import e_indirizzo_web

#: Errore registrato quando l'emittente non pubblica una ripartizione leggibile
#: (frammento cercato nel testo salvato: non è un testo da mostrare).
_NESSUNA = "nessuna ripartizione pubblicata"

#: Etichetta della tabella delle componenti: confrontata qui sotto, resta in
#: italiano e si traduce solo quando si scrive.
_COMPONENTI = N_("Componenti pubblicati")


def _identita(testo):
    return testo


def _motivo_assenza(isin: str, stato: dict | None, traduci=None) -> str:
    """Spiega in chiaro perché per un ETF non c'è la tabella ufficiale.

    stato: None se non è mai stato controllato, altrimenti un dict con
    'identificato' (bool), 'errore' (str | None) e 'prossimo' (datetime | None).
    traduci: vedi render_published.
    """
    t = traduci or _identita
    stato = stato or {}
    if not stato.get("identificato", True):
        return t(N_("fondo non riconosciuto automaticamente da nessun emittente supportato "
                    "(per le holdings usa Import manuale)."))
    if not stato.get("controllato"):
        return t(N_("non ancora controllato: premi <i>Aggiorna dati</i>."))
    errore = (stato.get("errore") or "").strip()
    prossimo = stato.get("prossimo")
    quando = ""
    if prossimo:
        valori = {"ora": f"{prossimo:%H:%M}", "giorno": data_breve(prossimo)}
        quando = " " + (t(N_("Nuovo tentativo automatico dopo le {ora} del {giorno}."))
                        if stato.get("automatico") else
                        t(N_("Nuovo tentativo al primo <i>Aggiorna dati</i> dopo le "
                             "{ora} del {giorno}."))).format(**valori)
    if not errore or _NESSUNA in errore.lower():
        return (t(N_("l'emittente non pubblica una ripartizione per paese/settore leggibile "
                     "per questo fondo.")) + " "
                + t(N_("Non è un errore: l'analisi usa le holdings.")) + quando)
    return t(N_("ultimo controllo non riuscito ({errore}).")).format(
        errore=escape(t(errore))) + quando


def render_published(reports, stati: dict | None = None, nomi: dict | None = None,
                     traduci=None) -> str:
    """HTML della scheda "Dati ufficiali".

    reports: isin -> RipartizionePubblicata | None
    stati:   isin -> esito dell'ultimo controllo (vedi _motivo_assenza), facoltativo
    nomi:    isin -> nome dell'ETF, facoltativo (solo per leggibilità)
    traduci: funzione che traduce i testi (dalla 1.9.0; lo strato di
             presentazione passa ``app.i18n.tr_testo``). Senza, il testo resta
             in italiano: questo modulo non sceglie la lingua.
    """
    t = traduci or _identita
    stati = stati or {}
    nomi = nomi or {}
    parts = ["<h2>" + t(N_("Dati ufficiali degli emittenti")) + "</h2>",
             "<p>" + t(N_("Ogni tabella indica se descrive il fondo o l'indice e la propria "
                          "data.")) + " "
             + t(N_("I dati dell'indice non vengono sommati alle esposizioni del "
                    "portafoglio.")) + "</p>"]
    found = False
    assenti: list[str] = []
    for isin, report in reports.items():
        if report is None:
            nome = nomi.get(isin)
            etichetta = f"<b>{escape(isin)}</b>" + (f" {escape(nome)}" if nome and nome != isin else "")
            assenti.append(f"<li>{etichetta}: {_motivo_assenza(isin, stati.get(isin), t)}</li>")
            continue
        found = True
        when = data(report.data) if report.data else t(N_("non dichiarata"))
        nome = nomi.get(isin)
        titolo = escape(isin) + (f" {escape(nome)}" if nome and nome != isin else "")
        parts.append(f"<h3>{titolo} — {escape(t(report.riferimento))}</h3>"
                     + "<p>" + t(N_("Data: <b>{data}</b>.")).format(data=when) + " "
                     + (t(N_("Elenco completo.")) if report.completa
                        else t(N_("Elenco parziale."))) + "</p>")
        parts.append(f"<p><b>{escape(t(report.documento))}</b></p>")
        if report.verificato_il:
            parts.append("<p>" + t(N_("Ultimo controllo riuscito: {quando}.")).format(
                quando=data_ora(report.verificato_il)) + "</p>")
        if report.prossimo_controllo:
            # Solo le pubblicazioni DWS/MSCI (ETF Xtrackers) si ricontrollano da
            # sole a programma aperto; le altre al primo "Aggiorna dati" dopo
            # quell'ora. Prima la frase prometteva il controllo automatico a tutti.
            if (stati.get(isin) or {}).get("automatico"):
                parts.append("<p>" + t(N_("Prossimo controllo automatico: {quando}, con "
                                          "programma aperto e aggiornamento automatico "
                                          "attivo.")).format(
                                 quando=data_ora(report.prossimo_controllo)) + " "
                             + t(N_("I controlli scaduti vengono recuperati alla riapertura "
                                    "del portafoglio.")) + "</p>")
            else:
                parts.append("<p>" + t(N_("Prossimo controllo: al primo <i>Aggiorna dati</i> "
                                          "dopo il {quando} (subito con <i>Forza "
                                          "download</i>).")).format(
                                 quando=data_ora(report.prossimo_controllo)) + "</p>")
        if report.errore_aggiornamento:
            parts.append("<p style='color:#b45309'><b>" + t(N_("Aggiornamento non completato:"))
                         + "</b> " + escape(t(report.errore_aggiornamento)) + "</p>")
        if report.data and (date.today() - report.data).days > 62:
            parts.append("<p style='color:#b45309'>"
                         + t(N_("La composizione pubblicata ha oltre due mesi: "
                                "un controllo recente non rende più recenti i pesi.")) + "</p>")
        for note in report.note:
            parts.append(f"<p>{escape(t(note))}</p>")
        if e_indirizzo_web(report.fonte_url):
            parts.append(f'<p><a href="{escape(report.fonte_url, quote=True)}">'
                         + t(N_("Fonte ufficiale")) + "</a></p>")
        for label, values, formatter in (
            (_COMPONENTI, report.componenti, lambda x: x),
            (N_("Paesi"), report.paesi, paese_it), (N_("Settori"), report.settori, settore_it)):
            if not values:
                continue
            parts.append("<h4>" + t(label) + "</h4><table cellpadding='5'><tr><th>"
                         + t(N_("Voce")) + "</th><th>" + t(N_("Peso")) + "</th></tr>")
            for row in values:
                name = (N_("Altri (dettaglio non pubblicato)")
                        if row.etichetta_fonte.lower() in {"other", "others"}
                        else formatter(row.etichetta or row.etichetta_fonte))
                parts.append(f"<tr><td>{escape(t(name or row.etichetta_fonte))}</td>"
                             f"<td align='right'>{percentuale(row.percentuale, 2)}</td></tr>")
            parts.append("</table>")
            if label == _COMPONENTI and not report.completa:
                covered = sum(v.percentuale for v in values)
                parts.append("<p>" + t(N_("Peso delle voci mostrate: {peso}.")).format(
                    peso=percentuale(covered, 2)) + " "
                    + t(N_("Nessuna rinormalizzazione al 100%.")) + "</p>")
    if not found and not assenti:
        parts.append("<p>" + t(N_("Nessuna ripartizione ufficiale disponibile in questa "
                                  "sessione.")) + " "
                     + t(N_("Premere Aggiorna dati per verificarne la disponibilità.")) + "</p>")
    if assenti:
        parts.append("<h3>" + t(N_("ETF senza tabella ufficiale")) + "</h3><ul>"
                     + "".join(assenti) + "</ul>")
    return "".join(parts)
