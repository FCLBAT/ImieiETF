"""ImieiETF - punto di ingresso.

Avvio normale (GUI):      python main.py
Avvio a riga di comando:  python main.py --cli [opzioni]
Matrice provider:         python main.py --cli --providers
"""
from __future__ import annotations

import sys
from pathlib import Path

# Consente l'avvio sia da sorgente sia da bundle PyInstaller
sys.path.insert(0, str(Path(__file__).resolve().parent))


def main() -> int:
    argv = sys.argv[1:]
    # Eseguibile: blocca la propria cartella temporanea e cancella quelle
    # rimaste da avvii chiusi a forza (vedi app/utils/istanza.py).
    try:
        from app.utils.istanza import avvia_pulizia_in_sottofondo
        avvia_pulizia_in_sottofondo()
    except Exception:                               # noqa: BLE001
        pass
    if argv and argv[0] == "--selftest-gui":
        # Avvio di prova dell'INTERFACCIA, senza schermo e senza restare aperta.
        # Serve a verificare che l'eseguibile costruito sappia davvero aprire la
        # finestra: provare solo "--cli" verifica il motore, non la GUI, e questo
        # il 14/09/2026 ha lasciato passare un eseguibile che la GUI non la
        # apriva affatto (shiboken6 era stato escluso dal build).
        return selftest_gui()

    # Dalla 1.9.0: lingua dell'interfaccia (Impostazioni, lingua di Windows o
    # variabile ETFPA_LINGUA), prima di costruire finestre e messaggi.
    # Dalla 1.12.0 la prima volta la si sceglie in una finestra all'apertura: la mostra
    # run_gui, quindi mai con --cli e mai con --selftest-gui.
    try:
        from app.i18n import inizializza
        inizializza()
    except Exception:                               # noqa: BLE001
        pass
    if argv and argv[0] == "--cli":
        from app.cli import run
        return run(argv[1:])

    try:
        from app.gui.main_window import run_gui
    except ImportError as exc:
        from app.i18n import tr
        print(tr("Interfaccia grafica non disponibile:"), exc)
        print(tr("PySide6 non risulta installato."))
        print(tr("Installa con:  {comando}", comando="pip install PySide6"))
        print(tr("Oppure usa la modalità testuale:  {comando}",
                 comando="python main.py --cli --help"))
        return 3
    return run_gui(argv)


def selftest_gui() -> int:
    """Costruisce la finestra vera in modalità offscreen e la chiude.

    Restituisce 0 se l'interfaccia si è aperta, 4 se Qt non è utilizzabile
    nell'eseguibile, 5 per qualunque altro errore in fase di costruzione.
    """
    import os
    import tempfile
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    # Dalla 1.12.0, prima di passare alla cartella di prova: un'apertura normale del
    # programma chiederebbe la lingua? Si legge senza scrivere nulla, con le impostazioni
    # vere (o quelle di ETFPA_DATA_DIR, se c'è); la prova dell'installatore in
    # .github/workflows/rilascio.yml controlla che a un utente nuovo dica «no».
    try:
        from app.i18n import va_chiesta_all_apertura_normale
        lingua_da_chiedere = va_chiesta_all_apertura_normale()
    except Exception:                               # noqa: BLE001
        lingua_da_chiedere = None
    # Dalla 1.6.0 la prova lavora in una cartella dati temporanea (dati e
    # impostazioni): provare l'eseguibile non tocca mai i dati di chi lo usa.
    # Dalla 1.8.0 la cartella si cancella alla fine (prima restava in %TEMP%).
    creata = None
    if not os.environ.get("ETFPA_DATA_DIR"):
        creata = tempfile.mkdtemp(prefix="etfpa_selftest_")
        os.environ["ETFPA_DATA_DIR"] = creata
    os.environ.setdefault("ETFPA_NO_AUTOLOAD", "1")
    try:
        # lingua dopo la cartella dati: la prova non scrive nelle impostazioni dell'utente
        from app.i18n import inizializza
        inizializza()
        return _selftest_gui(lingua_da_chiedere)
    finally:
        if creata:
            import logging
            import shutil
            logging.shutdown()               # chiude il file di registro, poi si cancella
            shutil.rmtree(creata, ignore_errors=True)


def _selftest_gui(lingua_da_chiedere: bool | None = None) -> int:
    try:
        from PySide6.QtWidgets import QApplication
    except Exception as exc:                       # Qt non incluso nel bundle
        print(f"SELFTEST GUI: FALLITO - Qt non utilizzabile: {exc}")
        return 4
    try:
        from app.gui.main_window import MainWindow, _installa_traduzioni_qt
        from app.service import AppService
        app = QApplication.instance() or QApplication(sys.argv[:1])
        from app.gui import tema
        tema.applica(app)
        tradotto = _installa_traduzioni_qt(app)
        win = MainWindow(AppService())
        win.show()
        app.processEvents()
        schede = [win.tabs.tabText(i) for i in range(win.tabs.count())]
        # La guida e' un file incluso nell'eseguibile: se il build lo
        # dimenticasse, il pulsante "Guida" aprirebbe una pagina vuota.
        from app.gui.dialogs import AvvisiDialog, GuidaDialog, guida_path
        guida = GuidaDialog(win)
        from app.i18n import lingua
        cartella_img = "img" if lingua() == "it" else f"img_{lingua()}"
        immagini = (len(list(guida_path().parent.glob(f"{cartella_img}/*.png")))
                    if guida.caricata else 0)
        testo_guida = guida.browser.toPlainText()
        guida.close()
        AvvisiDialog(win).mostra([])
        esito_scheda = _selftest_scheda(win)
        esito_150 = _selftest_150(win)
        esito_160 = _selftest_160(win)
        esito_170 = _selftest_170(win)
        esito_180 = _selftest_180(win)
        esito_190 = _selftest_190()
        esito_1100 = _selftest_1100()
        esito_1110 = _selftest_1110()
        esito_1120 = _selftest_1120(lingua_da_chiedere)
        esito_1130 = _selftest_1130()
        esito_1140 = _selftest_1140(win)
        esito_licenze = _selftest_licenze()
        win._busy = False
        win.close()
        for chiudi in (win.service.close, win.service.store.close):
            try:
                chiudi()
            except Exception:                      # noqa: BLE001
                pass
        esito_export = _selftest_export()
        if not guida.caricata or len(testo_guida) < 2000:
            print(f"SELFTEST GUI: FALLITO - guida mancante o vuota ({guida_path()})")
            return 6
        print(f"SELFTEST GUI: OK - finestra costruita, schede: {', '.join(schede)}; "
              f"guida: {len(testo_guida)} caratteri, {immagini} immagini; "
              f"testi Qt nella lingua ({lingua()}): {'sì' if tradotto else 'no'}; "
              f"{esito_scheda}; {esito_150}; {esito_160}; {esito_170}; {esito_180}; "
              f"{esito_190}; {esito_1100}; {esito_1110}; {esito_1120}; {esito_1130}; "
              f"{esito_1140}; {esito_licenze}; {esito_export}")
        return 0
    except Exception as exc:
        import traceback
        print(f"SELFTEST GUI: FALLITO - {type(exc).__name__}: {exc}")
        traceback.print_exc()
        return 5


def _snapshot_di_prova():
    """Tre ETF azionari e uno obbligazionario sintetici, per le prove dell'eseguibile."""
    from datetime import date, datetime

    from app.models.core import AssetType, BasketKind, Holding, HoldingsSnapshot
    titoli = [("Apple", "US0378331005", "United States", "Information Technology"),
              ("Microsoft", "US5949181045", "United States", "Information Technology"),
              ("Nestlé", "CH0038863350", "Switzerland", "Consumer Staples"),
              ("ASML", "NL0010273215", "Netherlands", "Information Technology"),
              ("Toyota Motor", "JP3633400001", "Japan", "Consumer Discretionary")]
    snaps = {}
    for k, isin in enumerate(("IE00B4L5Y983", "IE00B5BMR087", "LU0908500753")):
        righe = [Holding(etf_isin=isin, name=n, weight=20.0 + (j - 2) * (k + 1), security_isin=s,
                         country_normalized=c, sector_normalized=t, asset_type=AssetType.EQUITY)
                 for j, (n, s, c, t) in enumerate(titoli)]
        snaps[isin] = HoldingsSnapshot(etf_isin=isin, holdings=righe, holdings_date=date.today(),
                                       download_timestamp=datetime.now(),
                                       basket_kind=BasketKind.PORTFOLIO)
    obb = "IE00B4WXJJ64"
    snaps[obb] = HoldingsSnapshot(
        etf_isin=obb, holdings_date=date.today(), download_timestamp=datetime.now(),
        basket_kind=BasketKind.PORTFOLIO, holdings=[
            Holding(etf_isin=obb, name=n, weight=w, security_isin=s, country_normalized=c,
                    asset_type=AssetType.BOND, maturity=date(a, 6, 1), coupon=cp,
                    bond_sector="government", rating=r, currency="EUR")
            for n, w, s, c, a, cp, r in (
                ("BTP", 40.0, "IT0005436693", "Italy", 2031, 0.6, "Baa2"),
                ("OAT", 35.0, "FR0013508470", "France", 2030, 0.0, "Aa3"),
                ("Bund", 25.0, "DE0001102580", "Germany", 2032, 0.0, "Aaa"))])
    dichiarate = {"IE00B4L5Y983": "Equity", "IE00B5BMR087": "Equity",
                  "LU0908500753": "Equity", obb: "Fixed Income"}
    return snaps, dichiarate


def _selftest_scheda(win) -> str:
    """Finestra Dettaglio ETF (1.4.0) per un ETF azionario e uno obbligazionario."""
    from app.analytics.scheda_etf import costruisci_scheda
    from app.gui.scheda_etf_dialog import ETFDetailDialog
    from app.models.core import ETFMetadata
    snaps, dichiarate = _snapshot_di_prova()
    schede = []
    for isin in ("IE00B4L5Y983", "IE00B4WXJJ64"):
        meta = ETFMetadata(isin=isin, name=isin, asset_class=dichiarate[isin])
        d = ETFDetailDialog(costruisci_scheda(isin, importo=1000.0, snap=snaps[isin], meta=meta),
                            "EUR", win)
        schede.append(d.schede.count())
        d.close()
    if min(schede) < 3:
        raise RuntimeError(f"dettaglio ETF incompleto: schede {schede}")
    return f"dettaglio ETF: {schede[0]} e {schede[1]} schede"


def _selftest_150(win) -> str:
    """Parti della 1.5.0 che dipendono da file e moduli inclusi nell'eseguibile:
    confini della mappa, lettura dei file XLS (xlrd) e CSV del broker, schede nuove."""
    import tempfile

    from app.gui.mappa import dati_mappa
    from app.i18n import tr
    from app.importazione.broker import estrai_righe, leggi_file, proponi_mappatura, \
        trova_intestazione
    schede = [win.tabs.tabText(i) for i in range(win.tabs.count())]
    # i nomi delle schede sono nella lingua dell'interfaccia (dalla 1.9.0)
    mancanti = [t for t in (tr("Costi e fattori"), tr("Obiettivi"), tr("Variazioni"))
                if t not in schede]
    sotto = [win.paesi_tabs.tabText(i) for i in range(win.paesi_tabs.count())]
    if mancanti or sotto != [tr("Per paese"), tr("Aree e mercati"), tr("Mappa")]:
        raise RuntimeError(f"schede 1.5.0 mancanti: {mancanti}, Paesi: {sotto}")
    paesi = len(dati_mappa().get("paesi") or {})
    if paesi < 150:
        raise RuntimeError(f"mappa del mondo non inclusa ({paesi} paesi)")
    import xlrd                                     # noqa: F401  (file XLS di HSBC e dei broker)
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "Portfolio.csv"
        f.write_text("Prodotto,Ticker/ISIN,Quantita,Chiusura,Valore in EUR\n"
                     "ISHARES CORE MSCI WORLD UCITS ETF,IE00B4L5Y983,10,\"104,52\",\"1045,20\"\n",
                     encoding="utf-8")
        righe, _ = leggi_file(f)
        h = trova_intestazione(righe)
        estratte, _ = estrai_righe(righe, h, proponi_mappatura(righe[h]))
    if len(estratte) != 1 or estratte[0].isin != "IE00B4L5Y983" or not estratte[0].etf_probabile:
        raise RuntimeError("lettura del file del broker non riuscita")
    return f"1.5.0: schede nuove presenti, mappa {paesi} paesi, xlrd e file del broker ok"


def _selftest_160(win) -> str:
    """Parti della 1.6.0: contributi (caso 40%/25% e 60%/10%), finestre nuove, catalogo."""
    from app.analytics.aggregation import analyse
    from app.analytics.contributi import contributi_categoria, contributi_pp
    from app.gui.catalogo_dialog import CatalogoDialog
    from app.gui.contributi_dialog import ContributiDialog
    from app.gui.scheda_etf_dialog import ETFDetailDialog
    from app.i18n import tr
    from app.models.core import Portfolio, PortfolioPosition
    schede = [win.tabs.tabText(i) for i in range(win.tabs.count())]
    if tr("Concentrazione e sovrapposizioni") not in schede:
        raise RuntimeError("scheda Concentrazione e sovrapposizioni assente")
    c, tot, q = contributi_pp({"A": 0.40, "B": 0.60}, {"A": 0.25, "B": 0.10})
    if (round(c["A"], 9), round(c["B"], 9), round(tot, 9), round(q["A"], 9)) != (10.0, 6.0, 16.0,
                                                                                62.5):
        raise RuntimeError(f"formula dei contributi errata: {c}, {tot}, {q}")
    snaps, dichiarate = _snapshot_di_prova()
    pf = Portfolio([PortfolioPosition(i, 10000.0) for i in snaps])
    res = analyse(pf, snaps, dichiarate=dichiarate)
    cat = contributi_categoria(res, "settori", "Information Technology")
    voce = next(b for b in res.sectors if b.label == "Information Technology")
    if abs(cat.totale_pp - voce.pct_of(res.portfolio_value)) > 1e-9:
        raise RuntimeError("contributi non riconciliati con la tabella Settori")
    d = ContributiDialog("EUR", win)
    d.mostra(cat)
    d.grab()
    d.close()
    det = ETFDetailDialog(None, "EUR", win, isin="IE00B4L5Y983")
    r = det.nuova_richiesta()
    if det.applica_risultato("IE00B4L5Y983", r - 1, None):
        raise RuntimeError("una risposta superata è stata accettata")
    det.close()
    cat_dlg = CatalogoDialog(win.service, win.pool, win)
    cat_dlg.ricarica()
    cat_dlg.close()
    return (f"1.6.0: contributi 10+6=16 punti (62,5%), riconciliazione esatta, finestre "
            f"contributi/dettaglio/catalogo ok")


def _selftest_170(win) -> str:
    """Parti della 1.7.0: notizie (fonti e lettura di un feed, senza rete), celle
    CSV sicure, menu e pulsante Interrompi."""
    from app.exporters.celle import cella_csv
    from app.gui.notizie_dialog import NotizieDialog
    from app.notizie.fonti import FONTI
    from app.notizie.lettore import leggi_feed
    fonte = FONTI[0]
    dominio = fonte.domini[0]
    feed = ("<?xml version='1.0' encoding='utf-8'?><rss version='2.0'><channel><title>t</title>"
            f"<item><title>ETF flows reach record in Europe</title>"
            f"<link>https://{dominio}/prova-etf</link>"
            "<pubDate>Mon, 30 Nov 2026 09:00:00 GMT</pubDate>"
            "<description>Inflows into UCITS ETFs.</description></item></channel></rss>")
    letti = leggi_feed(feed.encode("utf-8"), fonte)
    if len(FONTI) < 5 or not letti:
        raise RuntimeError(f"notizie: {len(FONTI)} fonti, {len(letti)} notizie lette dal feed")
    if cella_csv(0.125) != "0,125" or cella_csv("=1+1") != "'=1+1":
        raise RuntimeError("celle CSV non protette o senza virgola decimale")
    d = NotizieDialog(win.service, win, offline=lambda: True)
    d.ricarica()
    d.close()
    if not hasattr(win, "btn_interrompi") or win.act_interrompi.shortcut().toString() != "Esc":
        raise RuntimeError("pulsante Interrompi assente")
    menu = [a.text().replace("&", "") for a in win.menuBar().actions()]
    return (f"1.7.0: {len(FONTI)} fonti di notizie, feed letto, CSV sicuri, menu "
            f"{', '.join(menu)}, Interrompi presente")


def _versione_file_windows(percorso: str) -> str | None:
    """Versione scritta nelle proprietà del file .exe (risorsa VERSIONINFO), o None."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    ver = ctypes.WinDLL("version")
    dim = ver.GetFileVersionInfoSizeW(percorso, None)
    if not dim:
        return None
    buf = ctypes.create_string_buffer(dim)
    if not ver.GetFileVersionInfoW(percorso, 0, dim, buf):
        return None
    p, n = ctypes.c_void_p(), wintypes.UINT()
    if not ver.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(n)) or not p.value:
        return None
    ms, ls = ctypes.cast(p, ctypes.POINTER(wintypes.DWORD * 4)).contents[2:4]
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}"


def _testo_file_windows(percorso: str, voce: str) -> str | None:
    """Un testo delle proprietà del file .exe (risorsa VERSIONINFO, es. "ProductName"),
    nella prima lingua che il file dichiara; None se manca. Dalla 1.13.0."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    ver = ctypes.WinDLL("version")
    dim = ver.GetFileVersionInfoSizeW(percorso, None)
    if not dim:
        return None
    buf = ctypes.create_string_buffer(dim)
    if not ver.GetFileVersionInfoW(percorso, 0, dim, buf):
        return None
    p, n = ctypes.c_void_p(), wintypes.UINT()
    if (not ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(p),
                               ctypes.byref(n)) or not p.value or n.value < 4):
        return None
    lingua, codifica = ctypes.cast(p, ctypes.POINTER(wintypes.WORD * 2)).contents
    chiave = f"\\StringFileInfo\\{lingua:04X}{codifica:04X}\\{voce}"
    if not ver.VerQueryValueW(buf, chiave, ctypes.byref(p), ctypes.byref(n)) or not p.value:
        return None
    return ctypes.wstring_at(p.value, n.value).rstrip("\0") or None


def _selftest_180(win) -> str:
    """Parti della 1.8.0: formato CSV a scelta, Interrompi nel simulatore, notizie
    in evidenza per il portafoglio, versione nelle proprietà dell'eseguibile."""
    import tempfile
    from datetime import datetime, timezone

    from PySide6.QtCore import QThreadPool

    from app.config import APP_VERSION
    from app.exporters.celle import cella_csv, formato_csv, scrivi_csv
    from app.gui.simulatore_dialog import SimulatoreDialog
    from app.models.core import ETFMetadata, PortfolioPosition
    from app.notizie.fonti import FONTI, emittenti_citati
    from app.notizie.lettore import Notizia
    from app.notizie.portafoglio import LIVELLO_ETF, chiavi_portafoglio, richiamo
    from app.utils.istanza import file_unico
    with formato_csv("int"):
        internazionale = cella_csv(0.125)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "prova.csv"
            scrivi_csv(f, ["a", "b"], [[1.5, "x"]])
            righe = f.read_text(encoding="utf-8-sig").splitlines()
    if internazionale != "0.125" or righe != ["a,b", "1.5,x"] or cella_csv(0.125) != "0,125":
        raise RuntimeError(f"formato CSV internazionale errato: {internazionale}, {righe}")
    sim = SimulatoreDialog(win.service, QThreadPool.globalInstance(), win)
    if not hasattr(sim, "btn_interrompi") or not sim.btn_interrompi.isHidden():
        raise RuntimeError("pulsante Interrompi del simulatore assente")
    sim.close()
    chiavi = chiavi_portafoglio(
        [PortfolioPosition("IE00B4L5Y983", 1000.0)],
        {"IE00B4L5Y983": ETFMetadata(isin="IE00B4L5Y983", provider="iShares / BlackRock",
                                     name="iShares Core MSCI World UCITS ETF USD (Acc)",
                                     ticker="SWDA")})
    titolo = "iShares Core MSCI World tops $100bn"
    notizia = Notizia(fonte=FONTI[0].chiave, titolo=titolo, sommario="", uid="prova",
                      link=f"https://{FONTI[0].domini[0]}/prova", data=datetime.now(timezone.utc),
                      emittenti=emittenti_citati(titolo))
    r = richiamo(notizia, chiavi)
    if r is None or r.livello != LIVELLO_ETF or r.etf != ("SWDA",):
        raise RuntimeError(f"notizie in evidenza: riconoscimento dell'ETF non riuscito ({r})")
    tipo = "file unico" if file_unico() else ("a cartella" if getattr(sys, "frozen", False)
                                              else "sorgente")
    proprieta = ""
    if getattr(sys, "frozen", False):
        v = _versione_file_windows(sys.executable)
        if v != APP_VERSION:
            raise RuntimeError(f"versione nelle proprietà dell'eseguibile: {v} invece di "
                               f"{APP_VERSION}")
        proprieta = f", versione {v} nelle proprietà del file"
    return (f"1.8.0: CSV italiano e internazionale, Interrompi nel simulatore, notizie "
            f"in evidenza, eseguibile {tipo}{proprieta}")


def _selftest_190() -> str:
    """Parti della 1.9.0: le cinque lingue sono tutte nell'eseguibile (traduzioni del
    programma, guide con le loro immagini, traduzioni di Qt) e quella in uso funziona."""
    import json

    from app.config import resource_path
    from app.gui.dialogs import guida_path
    from app.i18n import LINGUE, cartella_cataloghi, lingua, tr
    mancano = []
    voci = {}
    for codice in LINGUE:
        if codice != "it":
            f = cartella_cataloghi() / f"{codice}.json"
            try:
                voci[codice] = len(json.loads(f.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                voci[codice] = 0
            if voci[codice] < 1000:
                mancano.append(f"traduzioni {codice}")
        guida = guida_path(codice)
        if codice != "it" and guida.name != f"guida_{codice}.html":
            mancano.append(f"guida {codice}")
        img = guida.parent / ("img" if codice == "it" else f"img_{codice}")
        if len(list(img.glob("*.png"))) < 30:
            mancano.append(f"immagini della guida {codice}")
        if getattr(sys, "frozen", False) and codice != "en":
            qm = resource_path(f"PySide6/translations/qtbase_{codice}.qm")
            if not qm.exists():
                mancano.append(f"traduzioni di Qt {codice}")
    if mancano:
        raise RuntimeError("lingue incomplete: " + ", ".join(mancano))
    if lingua() != "it" and tr("Aggiorna dati") == "Aggiorna dati":
        raise RuntimeError(f"lingua {lingua()}: i testi non sono tradotti")
    return (f"1.9.0: lingue {', '.join(LINGUE)} (in uso: {lingua()}; voci tradotte "
            + ", ".join(f"{k} {v}" for k, v in voci.items()) + "), guide e immagini presenti")


def _selftest_1100() -> str:
    """Parti della 1.10.0: fonti di notizie nelle cinque lingue, riconoscimento delle
    chiusure e fusioni, avvisi «Chiusura o fusione» nella lingua in uso (nessuna rete)."""
    from datetime import datetime, timedelta

    from app.analytics.aggregation import analyse
    from app.analytics.chiusure import CATALOGO, SegnaleChiusura
    from app.analytics.controllo import riepiloga
    from app.i18n import LINGUE, lingua, tr_testo
    from app.models.core import Portfolio, PortfolioPosition
    from app.notizie.chiusure import parla_di_chiusura
    from app.notizie.fonti import FONTI
    lingue_fonti = {f.lingua for f in FONTI}
    if lingue_fonti != set(LINGUE):
        raise RuntimeError(f"fonti di notizie in {sorted(lingue_fonti)}, attese {sorted(LINGUE)}")
    if not (parla_di_chiusura("BlackRock cierra cinco ETF")
            and parla_di_chiusura("Der ETF wird aufgelöst")
            and not parla_di_chiusura("Piazza Affari chiude in rialzo, bene gli ETF")):
        raise RuntimeError("riconoscimento delle chiusure e fusioni non corretto")
    snaps, dichiarate = _snapshot_di_prova()
    isin = next(iter(snaps))
    pf = Portfolio([PortfolioPosition(i, 10000.0) for i in snaps], name="Prova")
    res = analyse(pf, snaps, dichiarate=dichiarate)
    ora = datetime.now()
    segnale = SegnaleChiusura(isin=isin, fonte=CATALOGO, emittente="iShares / BlackRock",
                              letto_il=ora, visto_il=ora - timedelta(days=2))
    avvisi = [a for a in riepiloga(res, chiusure=[segnale]).avvisi
              if a.categoria == "Chiusura o fusione"]
    if len(avvisi) != 1 or avvisi[0].isin != isin:
        raise RuntimeError("avviso «Chiusura o fusione» assente")
    if lingua() != "it" and tr_testo(avvisi[0].titolo) == avvisi[0].titolo:
        raise RuntimeError(f"lingua {lingua()}: avviso «Chiusura o fusione» non tradotto")
    return (f"1.10.0: {len(FONTI)} fonti di notizie in {len(lingue_fonti)} lingue, chiusure e "
            f"fusioni riconosciute, avviso «Chiusura o fusione» nella lingua in uso")


def _selftest_1110() -> str:
    """Parti della 1.11.0: regole del robots.txt, nome con cui il programma si
    presenta, emittenti solo con l'import manuale, pulsante «Scarica dal sito
    dell'emittente» per Xtrackers (nessuna rete)."""
    from app.config import SETTINGS
    from app.i18n import lingua, tr_testo
    from app.models.core import ETFMetadata
    from app.networking.robots import RegoleRobots
    from app.notizie.fonti import FONTI
    from app.providers.registry import EMITTENTI_SOLO_MANUALI, build_providers
    agente = SETTINGS.user_agent
    if not agente.startswith("ETFPortfolioAnalyzer/") or "Mozilla" in agente:
        raise RuntimeError(f"il programma non si presenta con il proprio nome: {agente}")
    regole = RegoleRobots("User-agent: *\nDisallow: /etfdata/*\nDisallow: /api/\n"
                          "Allow: /api/pubblico$\n")
    sito = "https://etf.dws.com"
    if (regole.consentito(sito + "/etfdata/export/GBR/ENG/excel/x/", agente)
            or regole.consentito(sito + "/api/pdp/en-gb/etf/x/holdings", agente)
            or not regole.consentito(sito + "/it-it/IE00BJ0KDQ92/", agente)
            or not regole.consentito(sito + "/api/pubblico", agente)):
        raise RuntimeError("regole del robots.txt non applicate")
    emittenti = build_providers(None, None)
    interrogati = {p.display_name for p in emittenti} & set(EMITTENTI_SOLO_MANUALI)
    if interrogati:
        raise RuntimeError(f"emittenti ancora interrogati: {sorted(interrogati)}")
    a_mano = [p for p in emittenti if getattr(p, "solo_import_manuale", False) is True]
    if [p.key for p in a_mano] != ["xtrackers"]:
        raise RuntimeError("Xtrackers non è nel solo import manuale")
    isin = "IE00BJ0KDQ92"
    scarica = a_mano[0].scarica_dal_sito(ETFMetadata(isin=isin), lingua())
    if not scarica or isin not in scarica["url"] or isin not in scarica["file"]:
        raise RuntimeError("pulsante «Scarica dal sito dell'emittente» senza indirizzo")
    if any("lipper" in f.chiave for f in FONTI):
        raise RuntimeError("fonte di notizie esclusa dal robots.txt ancora presente")
    if lingua() != "it":
        for motivo in EMITTENTI_SOLO_MANUALI.values():
            if tr_testo(motivo) == motivo:
                raise RuntimeError(f"lingua {lingua()}: motivo dell'import manuale non tradotto")
    return (f"1.11.0: robots.txt applicato, {len(emittenti) - len(a_mano)} emittenti automatici, "
            f"Xtrackers, UBS e WisdomTree con l'import manuale, {len(FONTI)} fonti di notizie")


def _selftest_1120(lingua_da_chiedere: bool | None = None) -> str:
    """Parti della 1.12.0: finestra di scelta della lingua all'apertura del programma.
    La si costruisce senza aprirla (nessuna finestra modale, nessuna impostazione
    salvata): le cinque lingue, quella in uso già selezionata, i testi che cambiano con
    la lingua selezionata e la lingua in uso che resta quella di prima.

    In fondo dice anche se la lingua va chiesta all'apertura («sì» o «no»): la prova
    dell'installatore in .github/workflows/rilascio.yml lo legge per controllare che
    l'installatore abbia scritto «lingua già scelta» a un utente nuovo («no»); a chi
    aggiorna l'installatore non la scrive. selftest_gui passa la risposta
    per un'apertura normale, letta prima di passare alla cartella di prova; senza,
    vale va_chiesta_la_lingua() di questo avvio."""
    from app.gui.lingua_dialog import INVITI, SceltaLinguaDialog, icona_programma
    from app.i18n import LINGUE, lingua, va_chiesta_la_lingua
    prima = lingua()
    if lingua_da_chiedere is None:
        lingua_da_chiedere = va_chiesta_la_lingua()
    da_chiedere = "sì" if lingua_da_chiedere else "no"
    finestra = SceltaLinguaDialog()
    try:
        if finestra.codici() != list(LINGUE) or set(INVITI) != set(LINGUE):
            raise RuntimeError(f"scelta della lingua: elenco {finestra.codici()}")
        if finestra.codice_scelto() != prima:
            raise RuntimeError(f"scelta della lingua: selezionata {finestra.codice_scelto()} "
                               f"invece di {prima}")
        testi = {}
        for codice in LINGUE:
            if not finestra.seleziona(codice):
                raise RuntimeError(f"scelta della lingua: {codice} non selezionabile")
            testi[codice] = (finestra.casella.text(), finestra.nota.text(),
                             finestra.btn_conferma.text())
        # in ogni lingua i tre testi sono diversi da quelli italiani: cataloghi completi
        ferme = [c for c in LINGUE if c != "it"
                 and any(a == b for a, b in zip(testi[c], testi["it"]))]
        if ferme or not all(testi["it"]):
            raise RuntimeError(f"scelta della lingua: testi non tradotti in {ferme}")
        if lingua() != prima:
            raise RuntimeError(f"scelta della lingua: l'anteprima ha cambiato la lingua in uso "
                               f"({prima} -> {lingua()})")
        # nell'eseguibile l'icona del programma c'è e si legge (file e lettore dei file .ico)
        if getattr(sys, "frozen", False) and not icona_programma().availableSizes():
            raise RuntimeError("scelta della lingua: icona del programma non inclusa")
    finally:
        finestra.close()
    return (f"1.12.0: scelta della lingua all'apertura con {len(testi)} lingue, testi nella "
            f"lingua selezionata, lingua in uso invariata ({prima}); "
            f"lingua da chiedere all'apertura: {da_chiedere}")


def _selftest_1130() -> str:
    """Parti della 1.13.0: il nome visibile del programma (NOME_PROGRAMMA, dalla 1.13.0
    ImieiETF) accanto al nome tecnico di sempre (APP_NAME: cartella dei dati, impostazioni
    e nome con cui il programma si presenta ai siti, che non cambia), e la frase
    sull'aiuto dell'intelligenza artificiale nella finestra Aiuto > Informazioni sul
    programma, tradotta in ognuna delle cinque lingue. Il testo della finestra si
    costruisce senza aprirla; alla fine la lingua in uso è quella di prima."""
    from app.config import APP_NAME, APP_VERSION, NOME_PROGRAMMA, SETTINGS
    from app.gui.licenze_dialog import avviso_licenze
    from app.gui.main_window import frase_assistente_ia, testo_informazioni
    from app.i18n import LINGUE, imposta_lingua, lingua, tr
    if not NOME_PROGRAMMA.strip() or NOME_PROGRAMMA == APP_NAME:
        raise RuntimeError(f"nome visibile non valido: {NOME_PROGRAMMA!r}")
    # il programma si presenta ai siti con il nome tecnico di sempre (vedi anche 1.11.0)
    agente = SETTINGS.user_agent
    if not agente.startswith(f"{APP_NAME}/{APP_VERSION} ") or NOME_PROGRAMMA in agente:
        raise RuntimeError(f"il programma non si presenta con il nome tecnico: {agente}")
    proprieta = ""
    if getattr(sys, "frozen", False):
        prodotto = _testo_file_windows(sys.executable, "ProductName")
        if prodotto != NOME_PROGRAMMA:
            raise RuntimeError(f"nome nelle proprietà dell'eseguibile: {prodotto!r} invece di "
                               f"{NOME_PROGRAMMA!r}")
        proprieta = ", anche nelle proprietà del file"
    prima = lingua()
    frasi = {}
    try:
        for codice in LINGUE:
            imposta_lingua(codice)
            titolo, testo = testo_informazioni()
            frase = frase_assistente_ia()
            if NOME_PROGRAMMA not in titolo or f"<h3>{NOME_PROGRAMMA} " not in testo \
                    or APP_NAME in titolo + testo:
                raise RuntimeError(f"finestra Informazioni ({codice}): nome visibile assente")
            # dopo il paragrafo delle licenze e prima del rimando alla guida
            licenze = testo.find(avviso_licenze())
            guida = testo.find(tr("Guida completa: tasto F1."))
            if not 0 <= licenze < testo.find(f"<p>{frase}</p>") < guida:
                raise RuntimeError(f"finestra Informazioni ({codice}): frase sull'aiuto "
                                   f"dell'intelligenza artificiale assente o fuori posto")
            frasi[codice] = frase
    finally:
        imposta_lingua(prima)
    ferme = [c for c in LINGUE if c != "it" and frasi[c] == frasi["it"]]
    if ferme or len(set(frasi.values())) != len(LINGUE):
        raise RuntimeError(f"finestra Informazioni: frase sull'intelligenza artificiale non "
                           f"tradotta in {ferme}")
    return (f"1.13.0: nome {NOME_PROGRAMMA}{proprieta}, nome tecnico {APP_NAME} per dati, "
            f"impostazioni e siti; frase sull'aiuto dell'intelligenza artificiale nella "
            f"finestra Informazioni in {len(frasi)} lingue")


def _selftest_1140(win) -> str:
    """Parti della 1.14.0, SENZA rete: avviso di versione nuova (confronto delle versioni,
    lettura di una risposta finta dell'API di GitHub, decisione «controllare o no»), voci
    del menu Aiuto «Controlla aggiornamenti…» e «Segnala un problema…», casella delle
    Impostazioni, indirizzo della segnalazione di un guasto (titolo e testo senza importi,
    altri ISIN o percorsi) e i testi nelle cinque lingue. Alla fine la lingua in uso è
    quella di prima."""
    import json
    from datetime import date, timedelta
    from types import SimpleNamespace
    from urllib.parse import parse_qs, urlsplit

    from app import aggiornamenti, config, segnalazione
    from app.analytics.controllo import Stato, guasto_della_fonte
    from app.gui.dialogs import SettingsDialog
    from app.i18n import LINGUE, imposta_lingua, lingua, tr
    from app.models.core import FetchStatus
    # versioni: confronto numerico, un tag non valido non dà avvisi
    if not (aggiornamenti.piu_recente("v1.10.0", "1.9.0")
            and aggiornamenti.piu_recente("v1.14.1", "1.14.0")
            and not aggiornamenti.piu_recente("v1.14.0", "1.14.0")
            and not aggiornamenti.piu_recente("v1.13.9", "1.14.0")
            and not aggiornamenti.piu_recente("v1.15.0-beta", "1.14.0")):
        raise RuntimeError("versione nuova: confronto delle versioni non corretto")
    # una risposta finta dell'API: si leggono solo tag_name e html_url
    pagina = config.PAGINA_PROGETTO + "/releases/tag/v99.0.0"
    risposta = json.dumps({"tag_name": "v99.0.0", "html_url": pagina, "body": "x"}).encode()
    chieste = []

    class _ClientFinto:
        def get(self, url, **_opzioni):
            chieste.append(url)
            return SimpleNamespace(content=risposta)
    ultima = aggiornamenti.chiedi_ultima_versione(_ClientFinto())
    if (chieste != [config.API_ULTIMA_VERSIONE] or ultima.versione != "99.0.0"
            or ultima.pagina != pagina):
        raise RuntimeError(f"versione nuova: risposta dell'API letta male ({ultima})")
    altro_sito = json.dumps({"tag_name": "v99.0.0", "html_url": "https://example.com/x"})
    if (aggiornamenti.leggi_risposta(altro_sito).pagina != config.PAGINA_ULTIMA_VERSIONE
            or aggiornamenti.leggi_risposta('{"message": "Not Found"}') is not None):
        raise RuntimeError("versione nuova: risposta non valida accettata")
    # quando controllare: mai con l'impostazione spenta, offline, nell'edizione Store, se
    # oggi è già stato fatto; e mai in questa autodiagnosi (nessuna rete)
    oggi = date.today()
    ieri = (oggi - timedelta(days=1)).isoformat()
    regola = dict(attivo=True, ultimo_controllo=ieri, oggi=oggi, offline=False, store=False,
                  prova=False)
    if not aggiornamenti.va_controllato(**regola) or any(
            aggiornamenti.va_controllato(**{**regola, chiave: valore})
            for chiave, valore in (("attivo", False), ("offline", True), ("store", True),
                                   ("ultimo_controllo", oggi.isoformat()), ("prova", True))):
        raise RuntimeError("versione nuova: decisione «controllare o no» non corretta")
    if aggiornamenti.va_controllato(attivo=True, ultimo_controllo=ieri):
        raise RuntimeError("versione nuova: l'autodiagnosi farebbe una richiesta di rete")
    # menu Aiuto e casella delle Impostazioni
    voci = [a for m in win.menuBar().actions() if m.menu() for a in m.menu().actions()]
    for azione, testo in ((win.act_aggiornamenti, "Controlla aggiornamenti…"),
                          (win.act_segnala, "Segnala un problema…")):
        if azione not in voci or azione.text() != tr(testo):
            raise RuntimeError(f"menu Aiuto: voce «{tr(testo)}» assente")
    impostazioni = SettingsDialog(win)
    try:
        casella = impostazioni.controlla_aggiornamenti
        if aggiornamenti.edizione_store():
            if casella is not None:
                raise RuntimeError("Impostazioni: casella dell'avviso nell'edizione Store")
        elif casella is None or casella.text() != tr(
                "Controlla una volta al giorno se c'è una versione nuova"):
            raise RuntimeError("Impostazioni: casella dell'avviso di versione nuova assente")
    finally:
        impostazioni.close()
    # «Segnala un problema»: solo per un guasto di una fonte automatica; titolo e testo
    # senza importi, altri ISIN o percorsi del PC
    isin, altro = "IE00B4L5Y983", "IE00B5BMR087"
    rotto = SimpleNamespace(status=FetchStatus.FAILED, provider="iShares / BlackRock",
                            message="Discovery fallita: HTTP 404")
    senza_fonte = SimpleNamespace(status=FetchStatus.NOT_SUPPORTED, provider="UBS ETF",
                                  message="")
    if (guasto_della_fonte(rotto, Stato.ERRORE) is None
            or guasto_della_fonte(rotto, Stato.ERRORE, offline=True) is not None
            or guasto_della_fonte(senza_fonte, Stato.NON_SUPPORTATO) is not None):
        raise RuntimeError("«Segnala un problema»: guasti della fonte riconosciuti male")
    indirizzo = segnalazione.indirizzo_guasto(
        "iShares / BlackRock", isin, f"{isin}: 1.234,56 EUR, {altro}, "
        r"C:\Users\utente\Documenti\portafoglio.json", oggi)
    campi = parse_qs(urlsplit(indirizzo).query)
    titolo, testo = campi.get("title", [""])[0], campi.get("body", [""])[0]
    if (not indirizzo.startswith(config.NUOVA_SEGNALAZIONE + "?") or len(indirizzo) > 3000
            or titolo != tr("{emittente} {isin}: problema con la fonte",
                            emittente="iShares / BlackRock", isin=isin)
            or isin not in testo or config.APP_VERSION not in testo
            or tr("Prima di inviare controlla il testo: la segnalazione è pubblica.") not in testo
            or any(x in titolo + testo for x in ("1.234,56", altro, "Users", "portafoglio.json"))):
        raise RuntimeError("«Segnala un problema»: indirizzo della segnalazione non valido")
    if not segnalazione.indirizzo_segnalazione().endswith("/issues/new?template=problema.md"):
        raise RuntimeError("«Segnala un problema»: modello della segnalazione assente")
    # i testi nuovi nelle cinque lingue
    testi = ("Controlla aggiornamenti…", "Segnala un problema…", "Segnala un problema",
             "Controlla una volta al giorno se c'è una versione nuova",
             "Il programma chiede a GitHub solo il numero dell'ultima versione: non invia "
             "nessun dato.", "Versione nuova disponibile", "Apri la pagina di download",
             "Non ora", "Salta questa versione",
             "Stai già usando l'ultima versione ({attuale}).",
             "Non è stato possibile controllare se c'è una versione nuova. Riprova più tardi.",
             "In questa edizione gli aggiornamenti arrivano dal Microsoft Store.",
             "Prima di inviare controlla il testo: la segnalazione è pubblica.",
             "È disponibile {app} {nuova}. Stai usando la versione {attuale}.",
             "{emittente} {isin}: problema con la fonte")
    prima = lingua()
    ferme = []
    try:
        for codice in LINGUE:
            imposta_lingua(codice)
            if codice != "it":
                ferme += [f"{codice}: {t}" for t in testi if tr(t) == t]
    finally:
        imposta_lingua(prima)
    if ferme:
        raise RuntimeError(f"versione nuova e segnalazioni: testi non tradotti {ferme[:3]}")
    return (f"1.14.0: avviso di versione nuova (versioni confrontate, risposta di GitHub letta "
            f"senza rete, nessun controllo offline, nell'edizione Store o già fatto oggi), "
            f"menu Aiuto con «{tr('Controlla aggiornamenti…')}» e "
            f"«{tr('Segnala un problema…')}», segnalazione senza importi; testi in "
            f"{len(LINGUE)} lingue")


def _selftest_licenze() -> str:
    """Licenze dentro il programma (dalla 1.12.0): gli avvisi, la licenza del programma
    (MIT), la LGPL con la GPL che richiama e la licenza di Python ci sono sempre; nel
    programma compilato ci sono anche le licenze delle librerie incluse, non ci sono più i
    font con diritti riservati né le tabelle di pdfminer né setuptools. Costruisce le due
    finestre senza aprirle."""
    import importlib.util
    from pathlib import Path

    from app.config import NOME_PROGRAMMA
    from app.gui.licenze_dialog import (LicenzeDialog, avviso_licenze, finestra_informazioni,
                                        testi_licenze)
    testi = testi_licenze()
    titoli = [titolo for titolo, _ in testi]
    mancanti = [t for t in ("THIRD_PARTY_NOTICES.txt", "LICENSE", "GPL-3.0.txt",
                            "LGPL-3.0.txt", "Python-LICENSE.txt") if t not in titoli]
    vuoti = [titolo for titolo, testo in testi if not testo.strip()]
    if mancanti or vuoti:
        raise RuntimeError(f"licenze: mancano {mancanti}, vuoti {vuoti}")
    # dalla 1.12.0 il programma è MIT: la GPL è solo il testo richiamato dalla LGPL di Qt
    licenza = dict(testi)["LICENSE"]
    if "MIT License" not in licenza or "GNU GENERAL PUBLIC LICENSE" in licenza:
        raise RuntimeError("licenze: LICENSE non è la licenza MIT del programma")
    if getattr(sys, "frozen", False):
        senza = [lib for lib in ("requests", "xlrd", "pillow", "pyinstaller", "reportlab")
                 if not any(t.startswith(lib + "/") for t in titoli)]
        if senza or len(testi) < 20:
            raise RuntimeError(f"licenze: {len(testi)} documenti, librerie senza licenza {senza}")
        radice = Path(getattr(sys, "_MEIPASS", "."))
        font = sorted(f.name for f in radice.rglob("*") if f.suffix.lower() in (".pfb", ".afm"))
        if font or (radice / "pdfminer" / "cmap").exists():
            raise RuntimeError(f"licenze: file da non distribuire nel programma: {font[:5]} "
                               f"(tabelle di pdfminer: {(radice / 'pdfminer' / 'cmap').exists()})")
        if importlib.util.find_spec("setuptools") is not None:
            raise RuntimeError("licenze: setuptools è nel programma senza il suo avviso")
    finestra = LicenzeDialog()
    try:
        if finestra.elenco.count() != len(testi) or not finestra.testo.toPlainText().strip():
            raise RuntimeError(f"licenze: finestra con {finestra.elenco.count()} voci "
                               f"su {len(testi)}")
    finally:
        finestra.close()
    box, pulsante = finestra_informazioni(None, NOME_PROGRAMMA, avviso_licenze())
    try:
        if not pulsante.text().strip() or box.defaultButton() is pulsante:
            raise RuntimeError("licenze: pulsante della finestra delle informazioni non valido")
    finally:
        box.close()
        box.deleteLater()
    return f"licenze: {len(testi)} documenti, programma con licenza MIT"


def _notizie_di_prova():
    """Appendice delle notizie del report PDF (dalla 1.10.0) con due notizie di prova."""
    from datetime import datetime, timedelta, timezone

    from app.exporters.dati_report import NotizieReport, RigaNotizia
    ora = datetime.now(timezone.utc)
    return NotizieReport(
        lette_il=ora - timedelta(hours=1),
        sugli_etf=[RigaNotizia(ora - timedelta(days=1), "ETF Express", "en",
                               "IE00B4L5Y983 to be merged", "https://www.etfexpress.com/",
                               "IE00B4L5Y983", True, True)],
        sugli_emittenti=[RigaNotizia(ora - timedelta(days=2), "Börse Frankfurt", "de",
                                     "Xetra: ETF-Handel im November",
                                     "https://www.boerse-frankfurt.de/etf", "iShares", False)])


def _testo_pdf(testo: str) -> bytes:
    """Un testo come ReportLab lo scrive in chiaro nel PDF (segnalibri): in una
    lingua con lettere accentate le scrive come sequenze di escape."""
    from reportlab.pdfbase.pdfdoc import NoEncryption, PDFString

    class _Documento:
        encrypt = NoEncryption()

    return PDFString(testo).format(_Documento())[1:-1]


def _selftest_export() -> str:
    """Excel e PDF da un piccolo portafoglio sintetico: verifica che l'eseguibile
    contenga davvero openpyxl, ReportLab e i font (nessuna rete, file temporanei)."""
    import tempfile

    from app.analytics.aggregation import analyse
    from app.analytics.controllo import riepiloga
    from app.exporters.dati_report import costruisci_dati
    from app.exporters.excel_export import export_excel
    from app.exporters.pdf_report import genera_report_pdf
    from app.models.core import Portfolio, PortfolioPosition

    snaps, dichiarate = _snapshot_di_prova()
    pf = Portfolio([PortfolioPosition(i, 10000.0 * (n + 1)) for n, i in enumerate(snaps)],
                   name="Prova dell'eseguibile")
    res = analyse(pf, snaps, dichiarate=dichiarate)
    dati = costruisci_dati(res, ctl=riepiloga(res), nome_portafoglio=pf.name)
    # 1.5.0: aree, mercati e costi (TER di prova), per provare fogli e capitolo nuovi
    from app.analytics.aree import raggruppa
    from app.analytics.costi import calcola_costi
    from app.emittente.profilo import ProfiloETF
    paesi = [(b.label, b.exposure) for b in res.countries]
    dati.aree, dati.mercati = raggruppa(paesi, "area"), raggruppa(paesi, "mercato")
    dati.costi = calcola_costi(pf, {i: ProfiloETF(isin=i, ter=0.2) for i in snaps}, {}, {})
    dati.notizie = _notizie_di_prova()             # appendice delle notizie (dalla 1.10.0)
    with tempfile.TemporaryDirectory() as d:
        xls = export_excel(res, snaps, f"{d}/prova.xlsx", controllo=dati.ctl, dati=dati)
        pdf = genera_report_pdf(dati, f"{d}/prova.pdf")
        contenuto = pdf.read_bytes()
        pagine = contenuto.count(b"/Type /Page") - contenuto.count(b"/Type /Pages")
        if not contenuto.startswith(b"%PDF") or pagine < 5 or xls.stat().st_size < 10000:
            raise RuntimeError(f"export incompleto: pdf {pagine} pagine, xlsx {xls.stat().st_size} byte")
        from openpyxl import load_workbook

        from app.i18n import tr
        wb = load_workbook(xls, read_only=True)
        fogli = len(wb.sheetnames)
        # nomi dei fogli e dei capitoli nella lingua dell'interfaccia (dalla 1.9.0)
        from app.exporters.excel_export import (FOGLIO_AREE, FOGLIO_CONTRIBUTI, FOGLIO_COSTI,
                                                FOGLIO_OBBLIGAZIONI, nome_foglio)
        obbligazioni = nome_foglio(FOGLIO_OBBLIGAZIONI) in wb.sheetnames
        nuovi = {nome_foglio(FOGLIO_AREE), nome_foglio(FOGLIO_COSTI),
                 nome_foglio(FOGLIO_CONTRIBUTI)} <= set(
            wb.sheetnames)
        wb.close()
        if not obbligazioni or res.bond is None or not res.bond.presente:
            raise RuntimeError("parte obbligazionaria assente nell'export")
        # il titolo del capitolo e' anche un segnalibro, scritto in chiaro nel PDF
        if not nuovi or _testo_pdf(tr("Aree, costi e obiettivi")) not in contenuto:
            raise RuntimeError("fogli o capitolo della 1.5.0 assenti nell'export")
        if _testo_pdf(tr("Appendice: notizie sul portafoglio")) not in contenuto:
            raise RuntimeError("appendice delle notizie assente nel report PDF")
        # il lettore dei PDF degli emittenti (pdfminer) funziona anche senza le tabelle
        # per le scritture cinesi, giapponesi e coreane, tolte dal programma con la 1.12.0
        from pdfminer.high_level import extract_text
        if len(extract_text(str(pdf), maxpages=2).strip()) < 100:
            raise RuntimeError("lettura dei PDF (pdfminer) non riuscita sul report di prova")
        from app.exporters.pdf_report import _font
        return (f"export: xlsx {fogli} fogli, pdf {pagine} pagine con l'appendice delle notizie "
                f"(font {_font()[0]})")


if __name__ == "__main__":
    sys.exit(main())
