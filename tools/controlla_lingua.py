"""Controllo delle traduzioni sull'interfaccia vera (dalla 1.9.0).

    python tools/controlla_lingua.py en [--dettagli]

Costruisce la finestra principale con un portafoglio sintetico (nessuna rete,
cartella dati temporanea), apre tutte le finestre, produce Excel e PDF, e
raccoglie ogni testo che l'utente vedrebbe: etichette, pulsanti, menu,
suggerimenti, titoli, schede, celle delle tabelle, testi HTML, nomi e celle
dei fogli Excel, testo del PDF. Dalla 1.10.0 anche gli avvisi «Chiusura o fusione»
(Dashboard, finestra degli avvisi con ogni avviso selezionato, PDF) e l'appendice delle
notizie del PDF, con dati di prova. Dalla 1.12.0 anche la scelta della lingua all'apertura,
la finestra «Informazioni sul programma» e quella delle licenze (senza i testi delle
licenze, che non si traducono). Segnala:

  * i testi uguali a un testo italiano del catalogo che nella lingua scelta ha
    una traduzione diversa (= testo rimasto in italiano);
  * i testi lunghi con molte parole italiane (= testo italiano non passato da
    tr/tr_testo).

Esce con 1 se trova problemi. Usato da tests/unit/test_traduzioni.py.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RADICE))

PAROLE_IT = re.compile(
    r"\b(il|lo|gli|della|delle|degli|dello|nella|nelle|negli|sono|questo|questa|quando|"
    r"perché|anche|oppure|scheda|finestra|portafoglio|pulsante|emittente|aggiornamento|"
    r"cioè|però|più|già|può|così|ogni|tutti|tutte|ancora|sempre|dopo|prima|senza|"
    r"quindi|invece|soltanto|alla|alle|agli|dai|dalle|sul|sulla|sulle|nel|dei|"
    r"titoli|paesi|settori|dati|nessun|nessuna|aggiorna|scegli|apri)\b", re.I)
#: parole uguali in italiano e nelle altre lingue: non contano come indizio
COMUNI = {"es": {"del", "solo", "dato", "sin", "no", "con", "para"},
          "fr": {"il"}, "de": set(), "en": set()}


def _testi_widget(radice, escludi=()) -> list[tuple[str, str]]:
    """(dove, testo) per ogni testo visibile sotto ``radice`` (finestra o widget).

    ``escludi``: widget (con quello che contengono) i cui testi non si controllano, per
    esempio l'area con i testi delle licenze, che restano nella lingua originale."""
    from PySide6.QtWidgets import (
        QAbstractButton, QAbstractItemView, QComboBox, QGroupBox, QLabel, QLineEdit, QMenu,
        QPlainTextEdit, QTabWidget, QTextBrowser, QTextEdit, QWidget,
    )
    out: list[tuple[str, str]] = []
    nome = type(radice).__name__

    def aggiungi(dove, testo):
        if testo and isinstance(testo, str) and testo.strip():
            out.append((f"{nome}/{dove}", testo))

    widgets = [w for w in [radice] + radice.findChildren(QWidget)
               if not any(w is e or e.isAncestorOf(w) for e in escludi)]
    for w in widgets:
        t = type(w).__name__
        aggiungi(f"{t}.tooltip", w.toolTip())
        if w.isWindow():
            aggiungi(f"{t}.titolo", w.windowTitle())
        if isinstance(w, QLabel):
            aggiungi("QLabel", w.text())
        elif isinstance(w, QAbstractButton):
            aggiungi("pulsante", w.text())
        elif isinstance(w, QGroupBox):
            aggiungi("riquadro", w.title())
        elif isinstance(w, QTabWidget):
            for i in range(w.count()):
                aggiungi("scheda", w.tabText(i))
                aggiungi("scheda.tooltip", w.tabToolTip(i))
        elif isinstance(w, QComboBox):
            for i in range(w.count()):
                aggiungi("elenco", w.itemText(i))
        elif isinstance(w, (QTextBrowser, QTextEdit)):
            aggiungi("testo", w.toPlainText())
        elif isinstance(w, QPlainTextEdit):
            aggiungi("segnaposto", w.placeholderText())
        elif isinstance(w, QLineEdit):
            aggiungi("segnaposto", w.placeholderText())
        elif isinstance(w, QMenu):
            aggiungi("menu", w.title())
        if isinstance(w, QAbstractItemView) and w.model() is not None:
            m = w.model()
            from PySide6.QtCore import QModelIndex, Qt
            radice_m = QModelIndex()
            try:
                colonne = m.columnCount(radice_m)
            except TypeError:                      # QAbstractListModel: una colonna
                colonne = 1
            for c in range(min(colonne, 60)):
                aggiungi("intestazione", m.headerData(c, Qt.Orientation.Horizontal))
                aggiungi("intestazione.tooltip",
                         m.headerData(c, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole))
            for r in range(min(m.rowCount(radice_m), 80)):
                for c in range(min(colonne, 40)):
                    i = m.index(r, c)
                    aggiungi("cella", m.data(i))
                    aggiungi("cella.tooltip", m.data(i, Qt.ItemDataRole.ToolTipRole))
                    # righe figlie (alberi)
                    for rr in range(min(m.rowCount(i), 20)):
                        aggiungi("cella", m.data(m.index(rr, c, i)))
    for a in radice.findChildren(__import__("PySide6.QtGui", fromlist=["QAction"]).QAction):
        aggiungi("azione", a.text())
        aggiungi("azione.tooltip", a.toolTip())
        aggiungi("azione.stato", a.statusTip())
    return out


def _pulito(testo: str) -> str:
    testo = re.sub(r"<[^>]+>", " ", testo)
    testo = testo.replace("&nbsp;", " ").replace("&amp;", "&").replace("&", "")
    return re.sub(r"\s+", " ", testo).strip()


def _notizia_di_prova(uid: str, fonte: str, titolo: str, giorni: int):
    from datetime import datetime, timedelta, timezone
    from app.notizie.lettore import Notizia
    return Notizia(fonte=fonte, titolo=titolo, link=f"https://www.example.com/{uid}",
                   data=datetime.now(timezone.utc) - timedelta(days=giorni), uid=uid)


def _segnali_chiusura_di_prova(isin: list[str]) -> list:
    """Un ETF sparito dal catalogo, uno con una notizia di chiusura, uno con quattro (oltre
    le tre citate). I titoli delle notizie sono in tedesco e in inglese, come li scrive la
    fonte: non si traducono."""
    from datetime import datetime, timedelta
    from app.analytics.chiusure import CATALOGO, NOTIZIE, SegnaleChiusura
    out = [SegnaleChiusura(isin=isin[0], fonte=CATALOGO, emittente="iShares / BlackRock",
                           letto_il=datetime.now(), visto_il=datetime.now() - timedelta(days=3))]
    if len(isin) > 1:
        out.append(SegnaleChiusura(isin=isin[1], fonte=NOTIZIE, notizie=[_notizia_di_prova(
            "a", "institutionalmoney", f"{isin[1]} wird aufgelöst", 2)]))
    if len(isin) > 2:
        out.append(SegnaleChiusura(isin=isin[2], fonte=NOTIZIE, notizie=[
            _notizia_di_prova(f"b{k}", "etfexpress", f"{isin[2]} to be merged ({k})", 3 + k)
            for k in range(4)]))
    return out


def _notizie_report_di_prova(isin: list[str]):
    """Appendice del PDF con notizie sugli ETF (una di chiusura) e sugli emittenti, e con
    notizie oltre il massimo mostrato (righe «altre notizie»)."""
    from datetime import datetime, timedelta, timezone
    from app.exporters.dati_report import NotizieReport, RigaNotizia
    from app.i18n import tr
    ora = datetime.now(timezone.utc)
    sugli_etf = [RigaNotizia(ora - timedelta(days=2), tr("ESMA (autorità europea dei mercati)"),
                             "en", f"{isin[0]} to be liquidated", "https://www.example.com/1",
                             isin[0], True, True),
                 RigaNotizia(ora - timedelta(days=9), "L'Agefi - ETF", "fr",
                             f"{isin[0]} : nouvelle classe de parts", "https://www.example.com/2",
                             isin[0], True, False)]
    sugli_emittenti = [RigaNotizia(ora - timedelta(days=4), "Börse Frankfurt", "de",
                                   "Xetra: ETF-Handel im November", "https://www.example.com/3",
                                   "Xtrackers / DWS", False)]
    return NotizieReport(lette_il=ora - timedelta(hours=3), sugli_etf=sugli_etf,
                         sugli_emittenti=sugli_emittenti, altre_etf=3, altre_emittenti=1)


def raccogli(lingua: str) -> list[tuple[str, str]]:
    os.environ["ETFPA_LINGUA"] = lingua
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["ETFPA_NO_AUTOLOAD"] = "1"
    if not os.environ.get("ETFPA_DATA_DIR"):
        os.environ["ETFPA_DATA_DIR"] = tempfile.mkdtemp(prefix="etfpa_lingua_")
    from app.i18n import inizializza
    inizializza()
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from app.gui import tema
    from app.gui.main_window import MainWindow, _installa_traduzioni_qt
    tema.applica(app)
    _installa_traduzioni_qt(app)
    import main as principale
    from app.analytics.aggregation import analyse
    from app.models.core import ETFMetadata, Portfolio, PortfolioPosition
    from app.service import AppService

    testi: list[tuple[str, str]] = []
    snaps, dichiarate = principale._snapshot_di_prova()
    svc = AppService()
    svc.portfolio = Portfolio([PortfolioPosition(i, 10000.0 * (n + 1))
                               for n, i in enumerate(snaps)], name="Prova")
    # dalla 1.10.0: avvisi «Chiusura o fusione» di tutti i tipi (catalogo, una notizia, più
    # notizie) nella Dashboard, nella finestra degli avvisi e nel PDF
    chiusure = _segnali_chiusura_di_prova(list(snaps))
    svc.segnali_chiusura = lambda: list(chiusure)
    win = MainWindow(svc)
    win.show()
    app.processEvents()
    res = analyse(svc.portfolio, snaps, dichiarate=dichiarate)
    try:
        win._on_analysed(res)
    except Exception as exc:                              # noqa: BLE001
        testi.append(("ERRORE/_on_analysed", f"{type(exc).__name__}: {exc}"))
    app.processEvents()
    for i in range(win.tabs.count()):
        win.tabs.setCurrentIndex(i)
        app.processEvents()
    testi += _testi_widget(win)
    testi += [("barra di stato", win.statusBar().currentMessage())]

    def prova(nome, costruisci, escludi=None):
        """``escludi(finestra)``: i widget della finestra da non controllare."""
        try:
            d = costruisci()
            if d is None:
                return
            d.show()
            app.processEvents()
            from PySide6.QtWidgets import QTabWidget
            for t in d.findChildren(QTabWidget):
                for i in range(t.count()):
                    t.setCurrentIndex(i)
                    app.processEvents()
            testi.extend(_testi_widget(d, escludi(d) if escludi else ()))
            d.close()
        except Exception as exc:                          # noqa: BLE001
            import traceback
            testi.append((f"ERRORE/{nome}", f"{type(exc).__name__}: {exc}\n"
                                            + traceback.format_exc(limit=4)))

    from app.gui import dialogs
    from app.analytics.scheda_etf import costruisci_scheda
    from app.gui.scheda_etf_dialog import ETFDetailDialog
    for isin in snaps:
        meta = ETFMetadata(isin=isin, name=isin, asset_class=dichiarate[isin])
        prova(f"ETFDetailDialog {isin}", lambda isin=isin, meta=meta: ETFDetailDialog(
            costruisci_scheda(isin, importo=1000.0, snap=snaps[isin], meta=meta), "EUR", win))
    prova("SettingsDialog", lambda: dialogs.SettingsDialog(win))
    # dalla 1.12.0: la scelta della lingua all'apertura, con la lingua del controllo già
    # selezionata (casella, nota e pulsante seguono la lingua selezionata)
    from app.gui.lingua_dialog import SceltaLinguaDialog
    prova("SceltaLinguaDialog", lambda: SceltaLinguaDialog(win, preselezionata=lingua))
    from app.gui import licenze_dialog

    def informazioni():
        # la finestra vera di Aiuto > Informazioni sul programma, con il testo costruito da
        # MainWindow.on_informazioni, senza aprirla in modo bloccante
        chiesta = []
        mostra_vera = licenze_dialog.mostra_informazioni
        licenze_dialog.mostra_informazioni = lambda *argomenti: chiesta.append(argomenti)
        try:
            win.on_informazioni()
        finally:
            licenze_dialog.mostra_informazioni = mostra_vera
        return licenze_dialog.finestra_informazioni(*chiesta[0])[0]
    prova("Informazioni sul programma", informazioni)
    # i testi delle licenze (area a destra) non si traducono: valgono nella lingua in cui
    # i loro autori li hanno scritti, e THIRD_PARTY_NOTICES.txt ha anche un paragrafo in
    # italiano. Si controllano titolo, introduzione, elenco dei documenti e pulsante.
    prova("LicenzeDialog", lambda: licenze_dialog.LicenzeDialog(win),
          escludi=lambda d: [d.testo])
    prova("ProviderMatrixDialog", lambda: dialogs.ProviderMatrixDialog(win))
    prova("AddETFDialog", lambda: dialogs.AddETFDialog(win))
    prova("ManualImportDialog", lambda: dialogs.ManualImportDialog("IE00B4L5Y983", win))
    prova("AvvisiDialog", lambda: (lambda d: (d.mostra(list(getattr(res, "warnings", []) or [])),
                                              d)[1])(dialogs.AvvisiDialog(win)))
    from app.analytics.controllo import riepiloga as _riepiloga

    def avvisi_del_controllo():
        # ogni avviso selezionato a turno: il riquadro sotto mostra dettaglio e «Cosa fare»
        d = dialogs.AvvisiDialog(win)
        d.mostra(_riepiloga(res, chiusure=chiusure).avvisi)
        d.show()
        for r in range(d.tabella.rowCount()):
            d.tabella.selectRow(r)
            app.processEvents()
            testi.extend(_testi_widget(d))
        return d
    prova("AvvisiDialog del controllo", avvisi_del_controllo)
    if res.companies:
        prova("CompanyDetailDialog", lambda: dialogs.CompanyDetailDialog(
            res.companies[0], res.currency, res.portfolio_value, win))
    from app.analytics.contributi import contributi_categoria
    from app.gui.contributi_dialog import ContributiDialog

    def contributi():
        d = ContributiDialog("EUR", win)
        d.mostra(contributi_categoria(res, "settori", res.sectors[0].label))
        return d
    prova("ContributiDialog", contributi)
    from app.gui.obiettivi_dialog import ObiettiviDialog
    prova("ObiettiviDialog", lambda: ObiettiviDialog(svc, None, win))
    from app.gui.simulatore_dialog import SimulatoreDialog
    prova("SimulatoreDialog", lambda: SimulatoreDialog(svc, QThreadPool.globalInstance(), win))
    from app.gui.confronto_dialog import ConfrontoDialog
    prova("ConfrontoDialog", lambda: ConfrontoDialog(svc, win))
    from app.gui.catalogo_dialog import CatalogoDialog

    def catalogo():
        d = CatalogoDialog(svc, win.pool, win)
        d.ricarica()
        return d
    prova("CatalogoDialog", catalogo)
    from app.gui.notizie_dialog import NotizieDialog

    def notizie():
        d = NotizieDialog(svc, win, offline=lambda: True)
        d.ricarica()
        return d
    prova("NotizieDialog", notizie)
    from app.gui.importa_broker_dialog import ImportaBrokerDialog
    prova("ImportaBrokerDialog", lambda: ImportaBrokerDialog(svc, win))

    # esportazioni: Excel (nomi e celle dei fogli) e PDF (testo)
    try:
        from app.analytics.controllo import riepiloga
        from app.exporters.dati_report import costruisci_dati
        from app.exporters.excel_export import export_excel
        from app.exporters.pdf_report import genera_report_pdf
        dati = costruisci_dati(res, ctl=riepiloga(res, chiusure=chiusure),
                               nome_portafoglio="Prova")
        dati.notizie = _notizie_report_di_prova(list(snaps))      # appendice (dalla 1.10.0)
        with tempfile.TemporaryDirectory() as d:
            xls = export_excel(res, snaps, f"{d}/prova.xlsx", controllo=dati.ctl, dati=dati)
            from openpyxl import load_workbook
            wb = load_workbook(xls, read_only=True)
            for ws in wb.worksheets:
                testi.append(("Excel/foglio", ws.title))
                for riga in ws.iter_rows(max_row=200, values_only=True):
                    for v in riga:
                        if isinstance(v, str):
                            testi.append((f"Excel/{ws.title}", v))
            wb.close()
            pdf = genera_report_pdf(dati, f"{d}/prova.pdf")
            from pdfminer.high_level import extract_text
            for riga in extract_text(str(pdf)).splitlines():
                testi.append(("PDF", riga))
    except Exception as exc:                              # noqa: BLE001
        import traceback
        testi.append(("ERRORE/esportazioni", f"{type(exc).__name__}: {exc}\n"
                                             + traceback.format_exc(limit=4)))
    win._busy = False
    win.close()
    try:
        svc.close()
    except Exception:                                     # noqa: BLE001
        pass
    return testi


def problemi(lingua: str, testi: list[tuple[str, str]]) -> list[str]:
    from app.i18n import _catalogo
    import json
    modello = json.loads((RADICE / "traduzioni" / "testi.json").read_text(encoding="utf-8"))
    chiavi = {v["it"] for v in modello}
    # testi che sono la traduzione di un'altra voce ("Data" = en di "Dati") o i nomi
    # delle lingue scritti nella loro lingua (scelta della lingua): non sono errori
    from app.i18n import LINGUE
    giusti = set(_catalogo.values()) | {v.replace("&", "") for v in _catalogo.values()} \
        | set(LINGUE.values())
    out = []
    visti = set()
    for dove, testo in testi:
        if dove.startswith("ERRORE/"):
            out.append(f"{dove}: {testo}")
            continue
        candidati = {testo, testo.strip(), _pulito(testo), testo.replace("&", "")}
        # «Accumulazione» mostrato con la maiuscola, mentre il catalogo ha «accumulazione»
        candidati |= {c[:1].lower() + c[1:] for c in candidati
                      if c[:1].isupper() and not c[1:2].isupper() and c not in giusti}
        for candidato in candidati:
            if candidato in chiavi and _catalogo.get(candidato, candidato) != candidato \
                    and candidato not in giusti:
                chiave = (dove, candidato)
                if chiave not in visti:
                    visti.add(chiave)
                    out.append(f"NON TRADOTTO [{dove}]: {candidato[:100]!r}")
                break
        else:
            pulito = _pulito(testo)
            parole = [p for p in PAROLE_IT.findall(pulito)
                      if p.lower() not in COMUNI.get(lingua, set())]
            if len(parole) >= 3 and (dove, pulito[:80]) not in visti:
                visti.add((dove, pulito[:80]))
                out.append(f"ITALIANO? [{dove}]: {pulito[:140]!r}")
    return out


def main(argv: list[str]) -> int:
    lingua = argv[0] if argv else "en"
    testi = raccogli(lingua)
    trovati = problemi(lingua, testi)
    if "--dettagli" in argv:
        for dove, t in testi:
            print(f"[{dove}] {t[:160]!r}")
    for p in trovati:
        print(p)
    print(f"{lingua}: {len(testi)} testi controllati, {len(trovati)} problemi")
    return 1 if trovati else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
