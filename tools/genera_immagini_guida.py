"""Genera le immagini della guida dalla finestra VERA del programma.

Nessuna immagine e' disegnata a mano: ogni figura e' la cattura di un widget
reale, costruito con dati reali presi dalla cache locale (nessuna rete). La
finestra non compare mai sullo schermo (WA_DontShowOnScreen).

Uso (con una cartella dati NUOVA, mai quella dell'utente):
    set ETFPA_DATA_DIR=%TEMP%\\etfpa_immagini_guida
    set ETFPA_LINGUA=en          (dalla 1.9.0: lingua delle immagini; senza, italiano)
    python tools\\genera_immagini_guida.py tools\\portafoglio_dimostrativo.json [cartella_immagini]

Le immagini vanno in resources/guida/img (italiano) o img_<lingua> (le altre
lingue), le cartelle usate dalle guide guida.html e guida_<lingua>.html.

Dalla 1.12.0, solo le finestre che non mostrano dati del portafoglio (scelta della
lingua all'apertura e Impostazioni), senza portafoglio e senza rete:
    python tools\\genera_immagini_guida.py --senza-dati [cartella_immagini]

Dalla 1.3.2 le immagini si fanno SOLO con il portafoglio dimostrativo
(tools/portafoglio_dimostrativo.json: ETF molto diffusi e importi tondi di
esempio). Mai con il portafoglio di chi usa il programma: la guida finisce
dentro l'eseguibile, e chi lo riceve non deve poter vedere ne' gli importi
ne' gli ETF di nessun altro.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["ETFPA_NO_AUTOLOAD"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Dalla 1.5.0 ogni analisi salva la "fotografia" del giorno per la scheda
# Variazioni: questo strumento usa quindi una cartella dati SUA, mai quella di chi
# usa il programma (altrimenti il portafoglio di prova finirebbe nelle sue Variazioni).
if not os.environ.get("ETFPA_DATA_DIR"):
    import tempfile
    os.environ["ETFPA_DATA_DIR"] = str(Path(tempfile.gettempdir()) / "etfpa_immagini_guida")

# Dalla 1.9.0 le immagini si fanno in ogni lingua (variabile ETFPA_LINGUA).
os.environ.setdefault("ETFPA_LINGUA", "it")
from app.i18n import imposta_lingua, lingua, tr                  # noqa: E402

imposta_lingua(os.environ["ETFPA_LINGUA"])
from app.utils.formato import numero                             # noqa: E402

from PySide6.QtCore import QPoint, QRect, Qt                     # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea, QToolBar  # noqa: E402

from app.gui.dialogs import (                                    # noqa: E402
    AddETFDialog, CompanyDetailDialog, ManualImportDialog, ProviderMatrixDialog,
    SettingsDialog,
)
from app.gui.main_window import MainWindow                       # noqa: E402
from app.service import AppService                               # noqa: E402

LARGHEZZA_MAX = 1000

#: obiettivi di esempio (1.5.0): 80% azioni e 20% obbligazioni, aree della parte azionaria
OBIETTIVI_DIMOSTRATIVI = {
    "tipi": {"azioni": 80.0, "obbligazioni": 20.0},
    "aree": {"Nord America": 60.0, "Europa": 20.0, "Giappone": 6.0,
             "Asia-Pacifico (escluso Giappone)": 10.0, "America Latina e Caraibi": 2.0,
             "Medio Oriente e Africa": 2.0},
    "tolleranza": 5.0,
}
#: ETF aggiunto nell'immagine del simulatore: HSBC MSCI World (emittente nuovo nella 1.5.0)
ISIN_SIMULATO = "IE00B4X9L533"


def _fotografia_del_giorno_prima(svc) -> None:
    """Scheda Variazioni: fotografia di ieri con Vanguard a 10.000 e iShares a 25.000."""
    from datetime import date, timedelta

    from app.analytics.variazioni import fotografia
    prima = {p.isin: p.amount for p in svc.portfolio.positions}
    for p in svc.portfolio.positions:
        if p.isin == "IE00BK5BQT80":
            p.amount = 10000.0
        elif p.isin == "IE00B4L5Y983":
            p.amount = 25000.0
    res = svc.analyse()
    svc.store.salva_fotografia(fotografia(res, svc.portfolio,
                                          giorno=date.today() - timedelta(days=1)))
    for p in svc.portfolio.positions:
        p.amount = prima[p.isin]
    svc.last_result = None


def _file_broker_dimostrativo(svc) -> str:
    """CSV nel formato Degiro con gli ETF del portafoglio dimostrativo e una riga di liquidita'.

    Le quantita' si ricavano dal NAV ufficiale (convertito in euro con il cambio
    BCE del suo giorno, se in un'altra valuta); se il NAV non c'e' la quantita'
    resta vuota: il file di esempio non inventa prezzi. Gli ETF di cui il
    programma non conosce il nome (nessuna fonte) non sono nel file.
    """
    from app.analytics.valutazione import aggiorna_cambi
    try:
        aggiorna_cambi(svc.http, svc.store, storico=True)
    except Exception:                                # noqa: BLE001
        pass
    nomi = svc.nomi_etf()
    profili = svc._profili_validi()
    righe = ["Prodotto,Ticker/ISIN,Quantita,Chiusura,Valuta,Valore locale,Valore in EUR"]
    for p in svc.portfolio.positions:
        nome = nomi.get(p.isin)
        if not nome or nome == p.isin:
            continue
        prof = profili.get(p.isin)
        nav = getattr(prof, "nav", None) if prof is not None else None
        valuta = (getattr(prof, "valuta_nav", "") or "").upper() if prof is not None else ""
        nav_eur = None
        if nav and valuta == "EUR":
            nav_eur = nav
        elif nav and valuta:
            c = svc.store.cambio(valuta, getattr(prof, "data_nav", None))
            if c is not None:
                nav_eur = nav / c[0]
        if nav_eur:
            quante = max(1, round(p.amount / nav_eur))
            q, prezzo, valore = str(quante), f"{nav_eur:.2f}".replace(".", ","), quante * nav_eur
        else:
            q, prezzo, valore = "", "", p.amount
        v = f"{valore:.2f}".replace(".", ",")
        righe.append(f'{nome.upper().replace(",", " ")},{p.isin},{q},"{prezzo}",EUR,"{v}","{v}"')
    righe.append('CASH & CASH FUND (EUR),,,,EUR,"125,40","125,40"')
    return "\n".join(righe) + "\n"


def salva(img, path: Path) -> None:
    if img.width() > LARGHEZZA_MAX:
        img = img.scaledToWidth(LARGHEZZA_MAX, Qt.TransformationMode.SmoothTransformation)
    img.save(str(path))
    print("  ", path.name, img.width(), "x", img.height())


def mostra(w, app, size=None):
    w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    if size:
        w.resize(*size)
    # Con due schermi a ingrandimenti diversi la finestra (che non compare) finirebbe su
    # quello in uso in quel momento, e le immagini uscirebbero ora al 100% ora al 125%:
    # sempre sullo schermo principale, così hanno tutte la stessa definizione (1.12.0).
    principale = app.primaryScreen()
    if w.isWindow() and principale is not None:
        w.move(principale.availableGeometry().topLeft())
    w.show()
    app.processEvents()
    app.processEvents()


def immagine_scelta_lingua(app, out: Path) -> None:
    """1.12.0 - finestra di scelta della lingua, come compare all'apertura del
    programma: nella lingua delle immagini, che è anche quella selezionata nell'elenco."""
    from app.gui.lingua_dialog import SceltaLinguaDialog
    d = SceltaLinguaDialog(preselezionata=lingua())
    mostra(d, app)                    # la misura è quella che la finestra si dà da sola
    salva(d.grab(), out / "scelta_lingua.png")
    d.close()


def immagine_finestra(app, out: Path, cls, nome: str, size, genitore=None) -> None:
    """Una finestra che non dipende dai dati (Impostazioni, fonti verificate)."""
    d = cls(genitore)
    # nelle lingue con testi più lunghi la finestra si apre più larga (1.9.0):
    # l'immagine la mostra com'è, senza tagliare le caselle
    mostra(d, app, (max(size[0], d.sizeHint().width()), size[1]))
    salva(d.grab(), out / f"{nome}.png")
    d.close()


#: misura della finestra Impostazioni nelle immagini
MISURA_IMPOSTAZIONI = (560, 520)


def main() -> int:
    senza_dati = len(sys.argv) > 1 and sys.argv[1] == "--senza-dati"
    cartella = "img" if lingua() == "it" else f"img_{lingua()}"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "resources" / "guida" / cartella
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from app.gui import tema
    tema.applica(app)                 # stesso aspetto del programma vero
    from app.gui.main_window import _installa_traduzioni_qt
    _installa_traduzioni_qt(app)      # testi di Qt e caselle numeriche nella lingua scelta
    from app.gui.dialogs import load_persisted_settings
    load_persisted_settings()         # come all'avvio del programma: senza scelta salvata, formato CSV della lingua

    if senza_dati:
        # 1.12.0 - solo le finestre senza dati del portafoglio: nessun servizio, nessuna rete
        immagine_scelta_lingua(app, out)
        immagine_finestra(app, out, SettingsDialog, "impostazioni", MISURA_IMPOSTAZIONI)
        print("Immagini della guida (finestre senza dati) in", out)
        return 0

    pf = Path(sys.argv[1])
    svc = AppService()
    svc.load_portfolio(pf)
    # Aggiornamento VERO dalle fonti (con la cache, quindi veloce): le immagini
    # mostrano esattamente cio' che l'utente vede dopo "Aggiorna dati".
    svc.refresh_all()
    for passo in (svc.aggiorna_profili, svc.aggiorna_ripartizioni):
        try:
            passo()
        except Exception:                            # noqa: BLE001
            pass
    # 1.5.0 - scheda Variazioni: una fotografia del giorno prima con importi di
    # esempio un po' diversi (sempre e solo il portafoglio dimostrativo)
    _fotografia_del_giorno_prima(svc)
    # 1.5.0 - obiettivi di esempio per la scheda Obiettivi
    svc.imposta_obiettivi(OBIETTIVI_DIMOSTRATIVI)
    res = svc.analyse()
    win = MainWindow(svc)
    # Dalla 1.7.0 su uno schermo piccolo la finestra si apre ingrandita: per le
    # immagini serve sempre la stessa misura, qualunque sia lo schermo di chi le genera.
    win.setWindowState(Qt.WindowState.WindowNoState)
    # 1440 = larghezza con cui il programma si apre (MainWindow.resize). Se la barra
    # non ci sta, la finestra si allarga finche' anche "Guida" e' visibile: le
    # immagini devono mostrare tutti i pulsanti, non il menu ">>" di overflow.
    mostra(win, app, (1440, 980))
    win._on_analysed(res)
    app.processEvents()

    # Dalla 1.6.0 i pulsanti sono su due righe (due barre): un'immagine per riga,
    # ritagliata all'ultimo pulsante. La finestra resta larga 1440 pixel, come si apre.
    for tb, nome in zip(win.barre_azioni[:2], ("barra_1.png", "barra_2.png")):
        bordi = [tb.widgetForAction(a).geometry().right() + 6 for a in tb.actions()
                 if tb.widgetForAction(a) is not None and not a.isSeparator()
                 and tb.widgetForAction(a).isVisible()]
        salva(tb.grab(QRect(0, 0, max(bordi), tb.height())), out / nome)
    win.tabs.setCurrentIndex(0)
    app.processEvents()
    salva(win.grab(), out / "finestra.png")

    # dashboard: parti
    area = win.tabs.widget(0).findChild(QScrollArea)
    cont = area.widget()
    cont.resize(1380, cont.sizeHint().height())
    app.processEvents()

    def zona(primo, ultimo, margine=6):
        a = primo.mapTo(cont, QPoint(0, 0))
        b = ultimo.mapTo(cont, QPoint(ultimo.width(), ultimo.height()))
        return QRect(QPoint(0, max(0, a.y() - margine)),
                     QPoint(cont.width() - 1, b.y() + margine))

    ultimo = max(win.cards.values(), key=lambda c: c.mapTo(cont, QPoint(0, 0)).y())
    salva(cont.grab(zona(win.dash_banner, ultimo)), out / "dashboard_riquadri.png")
    salva(cont.grab(zona(win.ctl_view, win.dash_alerts, 30)), out / "dashboard_stato_avvisi.png")
    salva(cont.grab(zona(win.dash_chart, win.dash_age_chart)), out / "dashboard_grafici.png")
    salva(win.pf_view.parentWidget().grab(), out / "portafoglio.png")
    # barra da trascinare sotto la tabella Portafoglio (1.3.2)
    maniglia = win.divisore.handle(1)
    y = maniglia.mapTo(win, QPoint(0, 0)).y()
    salva(win.grab(QRect(0, y - 80, win.width(), 80 + maniglia.height() + 34)),
          out / "divisore.png")

    # scheda avvisi (clic sul riquadro)
    win.on_avvisi()
    dlg = win.avvisi_dialog
    mostra(dlg, app, (980, 640))
    salva(dlg.grab(), out / "avvisi.png")
    dlg.close()

    # schede (cercate per titolo: dalla 1.4.0 c'e' anche Obbligazioni). Dalla 1.6.0
    # le schede scorrono: per le immagini si usa "Espandi schede", cosi' ogni
    # scheda e' fotografata con tutta l'altezza della finestra (come la vede chi
    # preme il pulsante), non solo con la parte sotto la tabella Portafoglio.
    win.alterna_schede_espanse()
    app.processEvents()
    titoli_tradotti = {win.tabs.tabText(i): i for i in range(win.tabs.count())}

    class _Titoli(dict):
        """Schede cercate con il titolo italiano, qualunque sia la lingua."""
        def __getitem__(self, titolo):
            return titoli_tradotti[tr(titolo)]

    titoli = _Titoli()
    for titolo, nome in (("Aziende", "aziende"), ("Paesi", "paesi"), ("Settori", "settori"),
                         ("Obbligazioni", "obbligazioni"), ("Fonti dati", "fonti"),
                         ("Qualità dati", "qualita"), ("Dati ufficiali", "dati_ufficiali"),
                         ("Costi e fattori", "costi"), ("Variazioni", "variazioni")):
        win.tabs.setCurrentIndex(titoli[titolo])
        app.processEvents()
        salva(win.tabs.grab(), out / f"scheda_{nome}.png")

    # Costi e fattori > Valutazione (P/E, P/B)
    win.tabs.setCurrentIndex(titoli["Costi e fattori"])
    win.fattori_tabs.setCurrentIndex(1)
    app.processEvents()
    salva(win.tabs.grab(), out / "scheda_valutazione.png")
    win.fattori_tabs.setCurrentIndex(0)

    # 1.5.0 - Paesi: aree e mappa; Obiettivi con un versamento di esempio
    win.tabs.setCurrentIndex(titoli["Paesi"])
    for i, nome in ((1, "scheda_aree"), (2, "mappa")):
        win.paesi_tabs.setCurrentIndex(i)
        app.processEvents()
        salva(win.tabs.grab(), out / f"{nome}.png")
    win.paesi_tabs.setCurrentIndex(0)
    win.tabs.setCurrentIndex(titoli["Obiettivi"])
    win.versamento.setText(numero(5000, 0))
    win._fill_obiettivi()
    app.processEvents()
    salva(win.tabs.grab(), out / "scheda_obiettivi.png")
    from app.gui.obiettivi_dialog import ObiettiviDialog
    d = ObiettiviDialog(svc, svc.esito_obiettivi(0.0), win)
    mostra(d, app, (620, 760))
    salva(d.grab(), out / "obiettivi_finestra.png")
    d.close()

    # 1.5.0 - simulatore: un ETF HSBC in piu' e meno Vanguard (dati veri dalle fonti)
    from app.gui.simulatore_dialog import SimulatoreDialog
    d = SimulatoreDialog(svc, win.pool, win)
    for r in range(d.tabella.rowCount()):
        if d.tabella.item(r, 0).text() == "IE00BK5BQT80":
            d.tabella.item(r, 3).setText(numero(5000, 2))
    d.nuovo_isin.setText(ISIN_SIMULATO)
    d.nuovo_importo.setText(numero(10000, 0))
    d._aggiungi()
    pos, _err = d.posizioni()
    sim = svc.simula(pos)
    d._fatto(sim)                       # come al termine della simulazione nella finestra
    mostra(d, app, (1280, 820))
    salva(d.grab(), out / "simulatore.png")
    d.close()

    # 1.5.0 - importa dal broker, con un file di esempio nel formato Degiro
    import tempfile
    from app.gui.importa_broker_dialog import ImportaBrokerDialog
    with tempfile.TemporaryDirectory() as cartella:
        f = Path(cartella) / "Portfolio.csv"
        f.write_text(_file_broker_dimostrativo(svc), encoding="utf-8")
        d = ImportaBrokerDialog(svc, win)
        d.carica(str(f))
        # nell'immagine solo il nome del file: il percorso conterrebbe il nome
        # dell'utente di Windows di chi genera le immagini
        d.percorso.setText(f.name)
        mostra(d, app, (1100, 760))
        salva(d.grab(), out / "importa_broker.png")
        d.close()

    # dettaglio di un ETF (1.4.0): descrizione e paesi del primo ETF azionario
    from app.gui.scheda_etf_dialog import ETFDetailDialog
    azionari = [e.isin for e in res.etfs if getattr(e, "classe", "") == "azionario"
                and e.n_holdings and e.lookthrough_reliable]
    if azionari:
        d = ETFDetailDialog(svc.scheda_etf(azionari[0]), res.currency, win)
        mostra(d, app, (980, 720))
        salva(d.grab(), out / "dettaglio_etf.png")
        for i in range(d.schede.count()):
            if d.schede.tabText(i) == tr("Paesi"):
                d.schede.setCurrentIndex(i)
                app.processEvents()
                salva(d.grab(), out / "dettaglio_etf_paesi.png")
        d.close()

    # dettaglio di un ETF obbligazionario: scheda Titoli
    obbligazionari = [e.isin for e in res.etfs if getattr(e, "classe", "") == "obbligazionario"
                      and e.n_holdings and e.lookthrough_reliable]
    if obbligazionari:
        d = ETFDetailDialog(svc.scheda_etf(obbligazionari[0]), res.currency, win)
        mostra(d, app, (980, 720))
        for i in range(d.schede.count()):
            if d.schede.tabText(i) == tr("Titoli"):
                d.schede.setCurrentIndex(i)
                app.processEvents()
                salva(d.grab(), out / "dettaglio_etf_titoli.png")
        d.close()

    # dettaglio di una societa' (dalla 1.6.0 con la tabella completa dei contributi)
    from app.analytics.contributi import da_mappa
    societa = res.companies[1] if len(res.companies) > 1 else res.companies[0]
    per_etf = {}
    for x in societa.contributions:
        per_etf[x.etf_isin] = per_etf.get(x.etf_isin, 0.0) + x.exposure
    cat = da_mappa(res, "aziende", str(societa.key), societa.name, per_etf,
                   qualita={k: v.etichetta for k, v in svc.qualita_per_etf().items()})
    d = CompanyDetailDialog(societa, res.currency, res.portfolio_value, win, cat=cat)
    mostra(d, app, (1000, 640))
    salva(d.grab(), out / "dettaglio_societa.png")
    d.close()

    # 1.6.0 - contributi degli ETF al primo paese (come dopo un clic sulla barra)
    win.mostra_contributi("paesi", res.countries[0].label)
    d = win.contributi_dialog
    mostra(d, app, (1100, 760))
    salva(d.grab(), out / "contributi.png")
    d.close()

    # 1.6.0 - scheda Concentrazione e sovrapposizioni (sotto-scheda Concentrazione)
    win.tabs.setCurrentIndex(titoli["Concentrazione e sovrapposizioni"])
    win.analisi_tabs.setCurrentIndex(1)
    app.processEvents()
    salva(win.tabs.grab(), out / "scheda_concentrazione.png")
    win.analisi_tabs.setCurrentIndex(0)

    # 1.6.0 - confronto fra i primi due ETF azionari scomposti
    if len(azionari) >= 2:
        from app.gui.confronto_dialog import ConfrontoDialog
        d = ConfrontoDialog(svc, win, preselezionati=azionari[:2])
        mostra(d, app, (1200, 760))
        salva(d.grab(), out / "confronto.png")
        d.close()

    # 1.6.0 - catalogo ETF: inventario reale letto dal catalogo Amundi (una lettura
    # veloce), filtrato sui prodotti a replica sintetica
    from app.gui.catalogo_dialog import CatalogoDialog
    try:
        svc.aggiorna_catalogo(emittenti=["amundi"])
    except Exception as exc:                         # noqa: BLE001
        print("   catalogo non aggiornato:", exc)
    d = CatalogoDialog(svc, win.pool, win)
    d.ricarica()
    combo = d.filtri["replica"]
    i = combo.findData("Sintetica (swap)")
    if i >= 0:
        combo.setCurrentIndex(i)
    mostra(d, app, (1350, 760))
    salva(d.grab(), out / "catalogo.png")
    d.close()

    # aggiungi ETF (dalla 1.5.0 anche una riga in quote)
    d = AddETFDialog(win)
    # importi scritti come li scrive chi usa il programma in quella lingua
    d.text.setPlainText(f"IE00B4L5Y983 {numero(25000, 0)}\nIE00BK5BQT80 15000\n"
                        f"IE000BI8OT95 {numero(8500.5, 2)}\nIE00B6YX5C33 120q")
    mostra(d, app, (720, 560))
    salva(d.grab(), out / "aggiungi_etf.png")
    d.close()

    # import manuale (dalla 1.11.0 l'ETF Xtrackers, con il riquadro dell'emittente e
    # il file vero delle posizioni DWS, riconosciuto da solo; nessuna rete)
    from app.models.core import ETFMetadata
    from app.providers.xtrackers import MOTIVO, XtrackersProvider
    from app.i18n import lingua as _lingua
    fonte = dict(XtrackersProvider(None, None).scarica_dal_sito(
        ETFMetadata(isin="IE00BJ0KDQ92"), lingua()))
    fonte.update(emittente="Xtrackers / DWS", motivo=MOTIVO)
    d = ManualImportDialog("IE00BJ0KDQ92", win, fonte=fonte)
    esempio = ROOT / "tests" / "fixtures" / "xtrackers_constituent.xlsx"
    d.carica_file(str(esempio), avvisa=False)
    nome_file = "Constituent_IE00BJ0KDQ92.xlsx"
    d.path_edit.setText(nome_file)          # nessun percorso del PC nell'immagine
    d.stato_download.setText(tr("File trovato nella cartella Download: {file}", file=nome_file))
    mostra(d, app, (940, 760))
    salva(d.grab(), out / "import_manuale.png")
    d.close()

    for cls, nome, size in ((SettingsDialog, "impostazioni", MISURA_IMPOSTAZIONI),
                            (ProviderMatrixDialog, "fonti_verificate", (1180, 560))):
        immagine_finestra(app, out, cls, nome, size, genitore=win)

    # 1.12.0 - scelta della lingua all'apertura del programma
    immagine_scelta_lingua(app, out)

    # report PDF del portafoglio dimostrativo: la prima pagina diventa
    # img/report_pdf.png (la si rasterizza fuori di qui, per esempio con
    # pdftoppm -r 90 -f 1 -l 1); il percorso si sceglie con ETFPA_REPORT_PDF
    destinazione = os.environ.get("ETFPA_REPORT_PDF")
    if destinazione:
        print("  ", svc.report_pdf(destinazione))

    win._busy = False
    win.close()
    svc.close()
    print("Immagini della guida in", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
