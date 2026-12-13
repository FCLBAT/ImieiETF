"""Aiuto online (dalla 1.14.0): avviso di versione nuova e «Segnala un problema».

* ``ControlloAggiornamenti``: il controllo della versione nuova. Quello automatico parte
  una volta al giorno al massimo, poco dopo l'apertura della finestra principale (vedi
  MainWindow.avvia_controllo_aggiornamenti), quello del menu Aiuto > «Controlla
  aggiornamenti…» subito. La richiesta a GitHub è un lavoro in sottofondo del
  QThreadPool (app/gui/workers.py, AggiornamentiWorker): la finestra principale non si
  ferma mai. Le decisioni (quando controllare, come confrontare le versioni) stanno in
  app/aggiornamenti.py.
* ``FinestraVersioneNuova``: «Versione nuova disponibile», con i pulsanti «Apri la
  pagina di download», «Non ora» e «Salta questa versione». Non è modale: il resto del
  programma resta utilizzabile mentre è aperta.
* ``segnala_problema`` (menu Aiuto > «Segnala un problema…») e ``segnala_guasto``
  (collegamento «Segnala un problema» accanto agli avvisi di guasto di una fonte
  automatica): aprono nel browser la pagina della segnalazione (app/segnalazione.py).
"""
from __future__ import annotations

import logging
from datetime import date
from html import escape

from PySide6.QtCore import QObject, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox

from app import aggiornamenti, config, segnalazione
from app.i18n import tr

log = logging.getLogger(__name__)

#: ritardo del controllo automatico dopo l'apertura della finestra principale (ms)
RITARDO_ALL_AVVIO = 6000
#: collegamenti «Segnala un problema» negli elenchi degli avvisi: «segnala:<numero>»
SCHEMA_SEGNALA = "segnala"


#: l'ultimo messaggio «Browser non disponibile» (resta vivo finché è aperto; per i test)
messaggio_browser: QMessageBox | None = None


# --------------------------------------------------------------------- browser
def apri_nel_browser(indirizzo: str, parent=None) -> bool:
    """Apre una pagina web nel browser predefinito, come il resto del programma.

    Se il browser non si apre lo dice, con l'indirizzo da aprire a mano (selezionabile per
    copiarlo), come la finestra dell'import manuale (app/gui/dialogs.py). ``parent``:
    la finestra a cui appoggiare il messaggio (predefinita: quella attiva)."""
    global messaggio_browser
    if not indirizzo:
        return False
    if QDesktopServices.openUrl(QUrl(indirizzo)):
        return True
    log.info("Browser non disponibile: pagina non aperta")
    if parent is None:
        parent = QApplication.activeWindow()
        if parent is not None and not parent.isVisible():
            parent = None
    messaggio_browser = _messaggio_non_modale(
        parent, QMessageBox.Icon.Warning, tr("Browser non disponibile"),
        tr("Non è stato possibile aprire il browser. Indirizzo da aprire: {url}",
           url=indirizzo), selezionabile=True)
    return False


def segnala_problema() -> bool:
    """Menu Aiuto > «Segnala un problema…»: una segnalazione nuova con il modello del
    progetto. Per inviarla serve un account GitHub gratuito."""
    return apri_nel_browser(segnalazione.indirizzo_segnalazione())


def segnala_guasto(avviso, quando: date | None = None) -> bool:
    """«Segnala un problema» accanto a un avviso di guasto di una fonte automatica: la
    segnalazione con titolo e testo già scritti (nessun importo, nessun altro ISIN)."""
    indirizzo = segnalazione.indirizzo_per_avviso(avviso, quando)
    return apri_nel_browser(indirizzo) if indirizzo else False


def collegamento_segnala(numero: int) -> str:
    """Il collegamento HTML «Segnala un problema» per l'avviso ``numero`` di un elenco."""
    return f'<a href="{SCHEMA_SEGNALA}:{int(numero)}">{escape(tr("Segnala un problema"))}</a>'


def numero_da_collegamento(url) -> int | None:
    """Il numero dell'avviso da un collegamento «segnala:<numero>» (QUrl o testo)."""
    testo = url.toString() if isinstance(url, QUrl) else str(url or "")
    schema, _, numero = testo.partition(":")
    if schema != SCHEMA_SEGNALA or not numero.isdigit():
        return None
    return int(numero)


# ------------------------------------------------------------ impostazioni
def _impostazioni():
    from app.gui.impostazioni import qsettings
    return qsettings()


def leggi(chiave: str, predefinito: str = "") -> str:
    try:
        valore = _impostazioni().value(chiave, predefinito)
    except Exception:                                  # noqa: BLE001
        return predefinito
    return "" if valore is None else str(valore)


def scrivi(chiave: str, valore: str) -> None:
    try:
        qs = _impostazioni()
        qs.setValue(chiave, valore)
        qs.sync()
    except Exception as exc:                           # noqa: BLE001
        log.info("Impostazione %s non salvata: %s", chiave, exc)


# --------------------------------------------------------- finestre
def _messaggio_non_modale(parent, icona, titolo: str, testo: str, *,
                          selezionabile: bool = False) -> QMessageBox:
    """Un messaggio con il solo pulsante OK che non blocca il programma.

    ``selezionabile``: testo semplice che si può selezionare e copiare (un indirizzo)."""
    box = QMessageBox(icona, titolo, "", parent=parent)
    if selezionabile:
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                    | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    box.setText(testo)
    box.setWindowModality(Qt.WindowModality.NonModal)
    box.setModal(False)
    ok = box.addButton(tr("OK"), QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(ok)
    box.setEscapeButton(ok)
    box.show()
    return box


class FinestraVersioneNuova(QMessageBox):
    """«Versione nuova disponibile»: non modale, con tre pulsanti.

    * «Apri la pagina di download»: apre nel browser la pagina della versione (solo una
      pagina del progetto, vedi aggiornamenti.pagina_di_download);
    * «Non ora»: chiude; il controllo del giorno dopo la riproporrà;
    * «Salta questa versione»: il controllo automatico non la riproporrà più (impostazione
      «aggiornamenti/salta_versione»); una versione ancora più nuova sì.

    ``automatico``: finestra del controllo automatico, che compare da sola mentre si lavora:
    si mostra senza prendere il fuoco e il pulsante predefinito è «Non ora», così un Invio
    premuto mentre si scrive altrove non apre il browser. Dal menu (richiesta esplicita)
    il pulsante predefinito è «Apri la pagina di download».
    """

    def __init__(self, ultima: aggiornamenti.UltimaVersione, parent=None, *,
                 automatico: bool = False):
        super().__init__(QMessageBox.Icon.Information, tr("Versione nuova disponibile"),
                         tr("È disponibile {app} {nuova}. Stai usando la versione {attuale}.",
                            app=config.NOME_PROGRAMMA, nuova=ultima.versione,
                            attuale=config.APP_VERSION), parent=parent)
        self.ultima = ultima
        #: «scarica», «non_ora» o «salta» dopo il clic su un pulsante
        self.scelta: str | None = None
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setModal(False)
        self.btn_scarica = self.addButton(tr("Apri la pagina di download"),
                                          QMessageBox.ButtonRole.AcceptRole)
        self.btn_non_ora = self.addButton(tr("Non ora"), QMessageBox.ButtonRole.RejectRole)
        self.btn_salta = self.addButton(tr("Salta questa versione"),
                                        QMessageBox.ButtonRole.DestructiveRole)
        self.automatico = bool(automatico)
        if self.automatico:
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.setDefaultButton(self.btn_non_ora)
        else:
            self.setDefaultButton(self.btn_scarica)
        self.setEscapeButton(self.btn_non_ora)
        self.buttonClicked.connect(self.scegli)

    def scegli(self, pulsante) -> None:
        if pulsante is self.btn_scarica:
            self.scelta = "scarica"
            # il messaggio «browser non disponibile» si appoggia alla finestra principale:
            # questa si chiude con il clic
            apri_nel_browser(aggiornamenti.pagina_di_download(self.ultima.pagina),
                             self.parentWidget())
        elif pulsante is self.btn_salta:
            self.scelta = "salta"
            scrivi(aggiornamenti.CHIAVE_SALTA_VERSIONE, self.ultima.versione)
        else:
            self.scelta = "non_ora"


# ------------------------------------------------------------- controllo
class ControlloAggiornamenti(QObject):
    """Il controllo della versione nuova per la finestra principale (una per sessione).

    ``offline``: funzione che dice se il programma è in Modalità offline. ``http``: un
    client finto (test); senza, il worker usa il client HTTP del programma."""

    def __init__(self, finestra, pool, *, offline=None, http=None):
        super().__init__(finestra)
        self._finestra = finestra
        self._pool = pool
        self._offline = offline or (lambda: False)
        self.http = http
        self._in_corso = False
        #: True se la risposta va mostrata comunque (controllo chiesto dal menu)
        self._manuale = False
        #: l'ultima finestra mostrata (versione nuova o messaggio), per i test
        self.finestra_versione: FinestraVersioneNuova | None = None
        self.messaggio: QMessageBox | None = None

    # -------------------------------------------------------------- avvio
    def all_avvio(self) -> bool:
        """Controllo automatico: una volta al giorno al massimo, mai offline, nell'edizione
        del Microsoft Store, nell'autodiagnosi o nei test. True se la richiesta è partita."""
        from app.config import SETTINGS
        if not aggiornamenti.va_controllato(
                attivo=getattr(SETTINGS, "controlla_aggiornamenti", True),
                ultimo_controllo=leggi(aggiornamenti.CHIAVE_ULTIMO_CONTROLLO),
                offline=bool(self._offline())):
            return False
        # la data si annota subito: anche se la richiesta non riesce, al più una al giorno
        scrivi(aggiornamenti.CHIAVE_ULTIMO_CONTROLLO, date.today().isoformat())
        return self._avvia(manuale=False)

    def dal_menu(self) -> bool:
        """Menu Aiuto > «Controlla aggiornamenti…»: subito, anche se oggi è già stato fatto,
        con la risposta sempre visibile. Nell'edizione del Microsoft Store nessuna richiesta:
        lo dice e basta. True se la richiesta è partita (o era già in corso)."""
        if aggiornamenti.edizione_store():
            self._mostra_messaggio(
                QMessageBox.Icon.Information,
                tr("In questa edizione gli aggiornamenti arrivano dal Microsoft Store."))
            return False
        return self._avvia(manuale=True)

    def in_corso(self) -> bool:
        return self._in_corso

    def _avvia(self, *, manuale: bool) -> bool:
        if manuale:
            self._manuale = True
        if self._in_corso:
            return True                   # la risposta arriva con il controllo già partito
        from app.gui.workers import AggiornamentiWorker
        self._in_corso = True
        lavoro = AggiornamentiWorker(self.http)
        lavoro.signals.finished.connect(self._finito)
        lavoro.signals.failed.connect(self._fallito)
        self._pool.start(lavoro)
        return True

    # ------------------------------------------------------------ risposte
    def _finestra_viva(self) -> bool:
        f = self._finestra
        return not (getattr(f, "_closing", False) or getattr(f, "_chiuso", False))

    def _finito(self, ultima) -> None:
        self._in_corso = False
        manuale, self._manuale = self._manuale, False
        if not self._finestra_viva():
            return
        if manuale:
            if aggiornamenti.piu_recente(ultima.versione):
                self.mostra_versione(ultima)
            else:
                self._mostra_messaggio(
                    QMessageBox.Icon.Information,
                    tr("Stai già usando l'ultima versione ({attuale}).",
                       attuale=config.APP_VERSION))
            return
        if aggiornamenti.da_mostrare(ultima,
                                     saltata=leggi(aggiornamenti.CHIAVE_SALTA_VERSIONE)):
            self.mostra_versione(ultima, automatico=True)

    def _fallito(self, _messaggio: str) -> None:
        """Controllo non riuscito (rete assente, risposta di errore o non valida): quello
        automatico tace (il worker lo annota nel registro), quello del menu lo dice."""
        self._in_corso = False
        manuale, self._manuale = self._manuale, False
        if manuale and self._finestra_viva():
            self._mostra_messaggio(
                QMessageBox.Icon.Warning,
                tr("Non è stato possibile controllare se c'è una versione nuova. "
                   "Riprova più tardi."))

    @staticmethod
    def _chiudi(finestra) -> None:
        if finestra is not None:
            try:
                finestra.close()
            except RuntimeError:                       # già distrutta
                pass

    def _mostra_messaggio(self, icona, testo: str) -> QMessageBox:
        """Risposta del menu, senza bloccare il programma (una sola aperta per volta)."""
        self._chiudi(self.messaggio)
        self.messaggio = _messaggio_non_modale(self._finestra, icona,
                                               tr("Controlla aggiornamenti…"), testo)
        return self.messaggio

    def mostra_versione(self, ultima: aggiornamenti.UltimaVersione, *,
                        automatico: bool = False) -> FinestraVersioneNuova:
        """Mostra «Versione nuova disponibile» senza bloccare il programma (dal controllo
        automatico anche senza prendere il fuoco: vedi FinestraVersioneNuova)."""
        self._chiudi(self.finestra_versione)
        self.finestra_versione = FinestraVersioneNuova(ultima, self._finestra,
                                                       automatico=automatico)
        self.finestra_versione.show()
        return self.finestra_versione
