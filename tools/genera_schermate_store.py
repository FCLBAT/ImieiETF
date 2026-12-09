"""Schermate per le schede del Microsoft Store, dalla finestra VERA del programma.

Dalla 1.12.0. Quattro schermate per lingua, nell'ordine delle quattro didascalie
della sezione 5 di distribuzione/store/scheda_<lingua>.md (campo «Screenshot
captions»), che cominciano con il nome della scheda fotografata:

    1_dashboard.png        scheda Dashboard
    2_aziende.png          scheda Aziende (il grafico delle prime 20 società)
    3_paesi_mappa.png      scheda Paesi, sotto-scheda Mappa
    4_sovrapposizioni.png  scheda Concentrazione e sovrapposizioni, sotto-scheda
                           Sovrapposizioni

Uso, una lingua per volta (ETFPA_LINGUA: it, en, fr, de, es), con una cartella dati
DI PROVA che contiene già i dati degli ETF del portafoglio dimostrativo, per esempio
una copia di quella usata per le immagini della guida (tools/genera_immagini_guida.py):

    set ETFPA_DATA_DIR=<copia della cartella dati>
    set ETFPA_LINGUA=en
    python tools\\genera_schermate_store.py <cartella di uscita>

Che cosa garantisce:

* solo il portafoglio dimostrativo (tools/portafoglio_dimostrativo.json), senza gli
  ETF che servono alla guida per mostrare i casi particolari (FUORI_DALLE_SCHERMATE):
  nella scheda dello Store riempirebbero la Dashboard di avvisi rossi;
* nessuna rete: i dati si leggono dalla cartella dati, come all'apertura del
  programma, e ogni tentativo di connessione viene bloccato. Se un ETF non ha dati lo
  strumento si ferma e lo dice; se c'è stato un tentativo di connessione finisce con
  un errore;
* senza ETFPA_DATA_DIR non parte, e non usa mai la cartella dati di chi lo lancia;
* immagini PNG fra 1366 x 768 e 3840 x 2160 pixel, sotto i 50 MB, senza testi nei
  metadati (i requisiti di Partner Center sono qui sotto, in MISURA_MINIMA e seguenti);
* in basso a destra la sola versione del programma: la data di build sarebbe quella
  dei file sorgenti nel giorno delle schermate, non quella del programma pubblicato;
* niente tagliato in fondo: se una scheda fotografata è più alta della finestra (deve
  scorrere) lo strumento finisce con un errore.

Le schermate mostrano il programma come subito dopo l'ultimo «Aggiorna dati» fatto
con quella cartella dati: l'età dei dati e la regola «fonte da ricontrollare dopo 24
ore» si calcolano a quel momento, non al giorno in cui si fanno le schermate. Senza
questo, lavorando senza rete, ogni ETF risulterebbe «da ricontrollare». Date dei dati e
ore dei controlli sono quelle vere, scritte nella cartella dati.

Perché ogni scheda entri intera nella finestra, come la vede chi ha uno schermo più
alto: le schede espanse (pulsante «Espandi schede»), la Dashboard senza grafici
(casella «Mostra i grafici»), in Aziende il solo grafico senza la tabella sotto, e le
sotto-schede non fotografate (Paesi, Concentrazione e sovrapposizioni) che non
decidono più l'altezza di quella fotografata: senza, la legenda della mappa resterebbe
sotto il bordo della finestra. Nella Dashboard la tabella «Stato dei dati», che ha più
colonne di quante ne entrino, finisce fra due colonne invece che a metà di una: il
divisore accanto si sposta di quel poco che serve.

La finestra non compare sullo schermo (come per le immagini della guida) ma usa i
caratteri veri di Windows: non lanciare lo strumento con QT_QPA_PLATFORM=offscreen.
Importare questo file non ha effetti: tutto avviene in main().
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
PORTAFOGLIO_DIMOSTRATIVO = RADICE / "tools" / "portafoglio_dimostrativo.json"

#: Requisiti di Partner Center per le schermate delle app desktop (learn.microsoft.com,
#: «App screenshots, images, and trailers for MSIX app», pagina aggiornata il
#: 24/08/2026, letta il 07/12/2026): file .png, al massimo 50 MB; «Desktop 1366 x 768
#: pixels or larger», fino al 4K (3840 x 2160); da 1 a 10 per scheda, Microsoft ne
#: consiglia almeno 4; le immagini si caricano lingua per lingua.
MISURA_MINIMA = (1366, 768)
MISURA_MASSIMA = (3840, 2160)
PESO_MASSIMO = 50 * 1024 * 1024
LINGUE = ("it", "en", "fr", "de", "es")

#: Misura della finestra in punti dello schermo. Con l'ingrandimento di Windows al 100%
#: l'immagine è di 1600 x 960 pixel, al 125% di 2000 x 1200: sempre sopra il minimo, e
#: tabelle e grafici restano leggibili anche quando lo Store rimpicciolisce l'immagine.
#: Più bassa, il grafico della scheda Aziende non entrerebbe intero.
MISURA_FINESTRA = (1600, 960)

#: Le quattro schermate: file, scheda (titolo italiano, tradotto con tr) e sotto-scheda.
SCHERMATE = (
    ("1_dashboard.png", "Dashboard", None),
    ("2_aziende.png", "Aziende", None),
    ("3_paesi_mappa.png", "Paesi", "Mappa"),
    ("4_sovrapposizioni.png", "Concentrazione e sovrapposizioni", "Sovrapposizioni"),
)

#: ETF del portafoglio dimostrativo che le schermate lasciano fuori, con il motivo.
#: Servono alla guida per mostrare i casi particolari; nella scheda dello Store
#: farebbero comparire avvisi rossi o dati che il programma non scarica più da solo.
FUORI_DALLE_SCHERMATE = {
    "IE00BJ0KDQ92": "Xtrackers: posizioni solo con l'import manuale (robots.txt)",
    "LU0290355717": "Xtrackers: posizioni solo con l'import manuale (robots.txt)",
    "LU0274208692": "Xtrackers a replica sintetica: escluso dalle aggregazioni",
    "IE00BD4TXV59": "UBS: posizioni solo con l'import manuale (robots.txt)",
    "IE00BZ56SW52": "nessuna fonte automatica",
}

#: Dopo l'ultimo controllo delle fonti scritto nella cartella dati
MINUTI_DOPO_IL_CONTROLLO = 5


def _blocca_la_rete() -> list[str]:
    """Da qui in poi ogni connessione fallisce; restituisce l'elenco dei tentativi."""
    import socket
    tentativi: list[str] = []

    def rifiuta(*argomenti, **_opzioni):
        tentativi.append(repr(argomenti[-1] if argomenti else "")[:120])
        raise OSError("rete disattivata da genera_schermate_store")

    socket.getaddrinfo = rifiuta
    socket.create_connection = rifiuta
    socket.socket.connect = rifiuta
    socket.socket.connect_ex = rifiuta
    return tentativi


def _cartella_dati_di_prova() -> Path | None:
    """La cartella di ETFPA_DATA_DIR, se c'è e non è quella vera del programma."""
    scelta = os.environ.get("ETFPA_DATA_DIR", "").strip()
    if not scelta or not Path(scelta).is_dir():
        return None
    vera = os.environ.get("LOCALAPPDATA")
    # «ETFPortfolioAnalyzer» è il nome tecnico di ImieiETF: la cartella dati vera non
    # ha cambiato nome con il nome nuovo del programma
    if vera and Path(scelta).resolve() == (Path(vera) / "ETFPortfolioAnalyzer").resolve():
        return None
    return Path(scelta)


def portafoglio_delle_schermate() -> dict:
    """Il portafoglio dimostrativo senza gli ETF di FUORI_DALLE_SCHERMATE."""
    import json
    dati = json.loads(PORTAFOGLIO_DIMOSTRATIVO.read_text(encoding="utf-8"))
    dati["positions"] = [p for p in dati["positions"]
                         if p["isin"].upper() not in FUORI_DALLE_SCHERMATE]
    return dati


def _modulo_immagini_guida():
    """tools/genera_immagini_guida.py: lingua delle immagini, finestra fuori schermo."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "genera_immagini_guida", RADICE / "tools" / "genera_immagini_guida.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _solo_la_sotto_scheda_corrente(schede) -> None:
    """Le sotto-schede non fotografate smettono di decidere l'altezza della pagina.

    Qt dà a tutte le sotto-schede l'altezza della più alta: la Mappa, sorella di «Per
    paese» (grafico e tabella lunghi), sarebbe alta come quella e la sua legenda
    finirebbe sotto il bordo della finestra. Le sotto-schede nascoste non si vedono
    nell'immagine; quella fotografata resta com'è.
    """
    from PySide6.QtWidgets import QLabel, QSizePolicy
    for i in range(schede.count()):
        if i == schede.currentIndex():
            continue
        altra = schede.widget(i)
        altra.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Ignored)
        # i testi che vanno a capo chiedono un'altezza anche alle sotto-schede nascoste
        for etichetta in altra.findChildren(QLabel):
            if etichetta.wordWrap():
                etichetta.setHidden(True)


def _tagliati(area) -> list[str]:
    """Gli elementi visibili che il bordo in basso dell'area tagliano a metà.

    Un elemento tutto sotto il bordo non si vede e va bene; uno a cavallo del bordo
    comparirebbe tagliato nell'immagine. Dei grafici a barre conta la parte disegnata.
    """
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import (
        QAbstractButton, QAbstractScrollArea, QComboBox, QLabel, QLineEdit, QTabBar, QWidget,
    )

    from app.gui.charts import HBarChart
    from app.gui.mappa import MappaMondo
    bordo = area.viewport().height()
    tagliati = []
    for w in area.widget().findChildren(QWidget):
        if not w.isVisible() or (isinstance(w, QLabel) and not w.text().strip()):
            continue
        if isinstance(w, HBarChart):
            altezza = min(w.height(), w.altezza_naturale())
        elif isinstance(w, (MappaMondo, QLabel, QAbstractButton, QComboBox, QLineEdit, QTabBar,
                            QAbstractScrollArea)):
            altezza = w.height()
        else:
            continue
        alto = w.mapTo(area.viewport(), QPoint(0, 0)).y()
        if alto < bordo < alto + altezza:
            testo = w.text() if isinstance(w, (QLabel, QAbstractButton, QLineEdit)) else ""
            tagliati.append(type(w).__name__ + (f" «{testo[:40]}»" if testo else ""))
    return tagliati


def _tabella_a_colonne_intere(tabella) -> str | None:
    """Sposta il divisore accanto alla tabella: il suo bordo destro cade fra due colonne.

    La tabella «Stato dei dati, ETF per ETF» della Dashboard ha più colonne di quante ne
    entrino e scorre di lato; senza questo il bordo destro tagliava a metà una colonna
    («Pubblica...»). Il divisore va al bordo più vicino della colonna tagliata: a destra
    solo se il pannello accanto resta largo almeno quanto chiede. Le larghezze delle
    colonne non cambiano. Restituisce che cosa non è andato, oppure None.
    """
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QSplitter
    divisore, figlio = tabella.parentWidget(), tabella
    while divisore is not None and not isinstance(divisore, QSplitter):
        divisore, figlio = divisore.parentWidget(), divisore
    if divisore is None or divisore.count() < 2:
        return "tabella senza un divisore accanto"
    intestazione = tabella.horizontalHeader()
    for _tentativo in range(3):
        tabella.horizontalScrollBar().setValue(0)
        QApplication.processEvents()
        larghezza = tabella.viewport().width()
        colonna = intestazione.logicalIndexAt(larghezza - 1)
        if colonna < 0:
            return None                              # entrano tutte le colonne
        inizio = intestazione.sectionViewportPosition(colonna)
        fine = inizio + intestazione.sectionSize(colonna)
        if fine == larghezza:
            return None
        posto = divisore.indexOf(figlio)
        accanto = 1 if posto == 0 else posto - 1
        misure = divisore.sizes()
        spazio = misure[accanto] - divisore.widget(accanto).minimumSizeHint().width()
        verso_destra, verso_sinistra = fine - larghezza, inizio - larghezza
        if verso_destra <= spazio and (verso_destra <= -verso_sinistra or inizio <= 0):
            spostamento = verso_destra
        elif inizio > 0:
            spostamento = verso_sinistra
        else:
            break
        misure[posto] += spostamento
        misure[accanto] -= spostamento
        divisore.setSizes(misure)
    nome = tabella.model().headerData(colonna, Qt.Orientation.Horizontal)
    return f"{type(tabella).__name__}: il bordo destro taglia a metà la colonna «{nome}»"


def _salva(pixmap, percorso: Path) -> tuple[int, int, int]:
    """PNG senza trasparenza e senza testi nei metadati, entro le misure dello Store."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    img = pixmap.toImage().convertToFormat(QImage.Format.Format_RGB888)
    massima_l, massima_a = MISURA_MASSIMA
    if img.width() > massima_l or img.height() > massima_a:
        img = img.scaled(massima_l, massima_a, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    minima_l, minima_a = MISURA_MINIMA
    if img.width() < minima_l or img.height() < minima_a:
        raise RuntimeError(f"{percorso.name}: {img.width()} x {img.height()} pixel, "
                           f"lo Store ne vuole almeno {minima_l} x {minima_a}")
    for chiave in img.textKeys():
        img.setText(chiave, "")
    if not img.save(str(percorso), "PNG"):
        raise RuntimeError(f"{percorso.name}: immagine non salvata")
    peso = percorso.stat().st_size
    if peso > PESO_MASSIMO:
        raise RuntimeError(f"{percorso.name}: {peso} byte, oltre i 50 MB dello Store")
    return img.width(), img.height(), peso


def main(argomenti: list[str] | None = None) -> int:
    argomenti = sys.argv[1:] if argomenti is None else argomenti
    if len(argomenti) != 1 or argomenti[0].startswith("-"):
        print("Uso: python tools/genera_schermate_store.py <cartella di uscita>\n"
              "     (con ETFPA_DATA_DIR e ETFPA_LINGUA: vedi l'inizio del file)")
        return 2
    if _cartella_dati_di_prova() is None:
        print("NON FATTO. Serve ETFPA_DATA_DIR con una cartella dati di prova che contenga "
              "già i dati degli ETF del portafoglio dimostrativo (mai quella vera del "
              "programma).")
        return 2
    lingua_scelta = os.environ.get("ETFPA_LINGUA") or "it"
    if lingua_scelta not in LINGUE:
        print(f"NON FATTO. Lingua «{lingua_scelta}» sconosciuta: una fra {', '.join(LINGUE)}.")
        return 2
    uscita = Path(argomenti[0])
    uscita.mkdir(parents=True, exist_ok=True)
    tentativi = _blocca_la_rete()
    os.environ["ETFPA_LINGUA"] = lingua_scelta
    os.environ["ETFPA_NO_AUTOLOAD"] = "1"
    if str(RADICE) not in sys.path:
        sys.path.insert(0, str(RADICE))

    guida = _modulo_immagini_guida()            # imposta anche la lingua delle immagini
    from datetime import datetime, timedelta
    from unittest import mock

    from PySide6.QtCore import QSize, Qt
    from PySide6.QtWidgets import QApplication, QScrollArea, QTabWidget

    from app.analytics import controllo
    from app.config import APP_VERSION
    from app.gui import tema
    from app.gui.main_window import MainWindow, _installa_traduzioni_qt
    from app.i18n import tr
    from app.models.core import Portfolio
    from app.service import AppService

    app = QApplication.instance() or QApplication(sys.argv[:1])
    tema.applica(app)                 # stesso aspetto del programma vero
    _installa_traduzioni_qt(app)      # testi di Qt nella lingua scelta

    svc = AppService()
    svc.set_portfolio(Portfolio.from_dict(portafoglio_delle_schermate()))
    # Come all'apertura del programma: i dati salvati, senza interrogare le fonti
    svc.refresh_all(offline=True)
    senza_dati = [p.isin for p in svc.portfolio.positions
                  if p.isin not in svc.snapshots or not svc.snapshots[p.isin].n_holdings]
    if senza_dati:
        print("NON FATTO. Nella cartella dati mancano le posizioni di "
              f"{', '.join(senza_dati)}. Prepara prima la cartella dati con le immagini della "
              "guida (tools/genera_immagini_guida.py, che le scarica), poi riprova su una "
              "sua copia.")
        svc.close()
        return 1
    for passo in (svc.aggiorna_profili, svc.aggiorna_ripartizioni):
        try:
            passo(offline=True)
        except Exception as exc:                     # noqa: BLE001
            print("   ", passo.__name__, "non completato:", exc)
    controlli = [svc.snapshots[p.isin].checked_at for p in svc.portfolio.positions
                 if svc.snapshots[p.isin].checked_at]
    momento = (max(controlli) + timedelta(minutes=MINUTI_DOPO_IL_CONTROLLO)
               if controlli else datetime.now())

    class OrologioFermo(datetime):
        """L'ora del centro di controllo: subito dopo l'ultimo controllo delle fonti."""
        @classmethod
        def now(cls, tz=None):
            return momento if tz is None else momento.astimezone(tz)

    risultati = []
    tagliate: list[str] = []
    with mock.patch.object(controllo, "datetime", OrologioFermo), \
            mock.patch.object(MainWindow, "_startup", lambda self: None), \
            mock.patch.object(MainWindow, "_check_published_updates", lambda self: None):
        res = svc.analyse(today=momento.date())
        win = MainWindow(svc)
        win.published_timer.stop()
        win.setWindowState(Qt.WindowState.WindowNoState)
        guida.mostra(win, app, MISURA_FINESTRA)
        if win.size() != QSize(*MISURA_FINESTRA):
            print(f"   attenzione: finestra di {win.width()} x {win.height()} punti invece di "
                  f"{MISURA_FINESTRA[0]} x {MISURA_FINESTRA[1]}")
        win._on_analysed(res)
        app.processEvents()
        win.build_label.setText(APP_VERSION)
        messaggio = win.status.currentMessage()
        win.alterna_schede_espanse()        # le schede usano tutta l'altezza della finestra
        win.status.showMessage(messaggio)
        # Dashboard senza i grafici (sono nelle schermate di Aziende e Paesi) e Aziende
        # senza la tabella sotto il grafico: così ogni scheda entra intera nella finestra
        win.chk_charts.setChecked(False)
        win.cmp_view.setVisible(False)
        titoli = {win.tabs.tabText(i): i for i in range(win.tabs.count())}
        for nome_file, scheda, sotto_scheda in SCHERMATE:
            win.tabs.setCurrentIndex(titoli[tr(scheda)])
            if sotto_scheda:
                interne = [(interna, i)
                           for interna in win.tabs.currentWidget().findChildren(QTabWidget)
                           for i in range(interna.count())
                           if interna.tabText(i) == tr(sotto_scheda)]
                if not interne:
                    raise RuntimeError(f"{nome_file}: sotto-scheda «{tr(sotto_scheda)}» "
                                       "non trovata")
                interna, i = interne[0]
                interna.setCurrentIndex(i)
                _solo_la_sotto_scheda_corrente(interna)
            app.processEvents()
            if scheda == "Dashboard":
                problema = _tabella_a_colonne_intere(win.ctl_view)
                if problema:
                    tagliate.append(f"{nome_file}: {problema}")
                app.processEvents()
            pagina = win.tabs.currentWidget()
            aree = [pagina] if isinstance(pagina, QScrollArea) else [
                a for a in pagina.findChildren(QScrollArea) if a.isVisible()]
            for area in aree:
                area.verticalScrollBar().setValue(0)
                app.processEvents()
                tagliate.extend(f"{nome_file}: {elemento}" for elemento in _tagliati(area))
            larghezza, altezza, peso = _salva(win.grab(), uscita / nome_file)
            risultati.append((nome_file, larghezza, altezza, peso))
        win._busy = False
        win.close()
    svc.close()

    print(f"Schermate dello Store ({lingua_scelta}), dati come il "
          f"{momento:%d/%m/%Y %H:%M}, in {uscita}:")
    for nome_file, larghezza, altezza, peso in risultati:
        print(f"   {nome_file}: {larghezza} x {altezza} pixel, {peso} byte")
    esito = 0
    if tagliate:
        print("ERRORE: il bordo in basso della finestra taglia a metà:", "; ".join(tagliate),
              "- aumenta l'altezza in MISURA_FINESTRA.")
        esito = 1
    if tentativi:
        print("ERRORE: il programma ha cercato di usare la rete (bloccata):",
              "; ".join(tentativi[:5]))
        esito = 1
    return esito


if __name__ == "__main__":
    raise SystemExit(main())
