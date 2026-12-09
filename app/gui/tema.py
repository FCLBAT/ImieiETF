"""Aspetto del programma: tavolozza e foglio di stile unici (dal 28/11/2026).

Che cosa risolve
----------------
Fino alla 1.6.0 il programma usava lo stile Fusion con i colori del sistema.
Con Windows in modalità scura il testo diventava chiaro, mentre molti sfondi
(righe di stato, riquadri del cruscotto, avvisi) restavano pastello chiaro,
scritti a mano nel codice: testo chiaro su sfondo chiaro, illeggibile.

Ora l'aspetto è UNO, deciso qui e uguale su ogni PC, qualunque sia la
modalità di Windows:

  * testo quasi nero (#0f172a) su fondi bianchi o molto chiari;
  * barra dei pulsanti blu notte (in sfumatura) con testo bianco;
  * un solo colore d'accento (blu) per pulsanti, collegamenti e scheda attiva;
  * intestazioni delle tabelle scure con testo bianco, riga selezionata
    azzurra con testo scuro;
  * ogni sfondo colorato ha il proprio colore di testo.

`tests/unit/test_tema_contrasto.py` misura con la formula WCAG 2.1 ogni coppia
testo/sfondo dichiarata in COPPIE_TESTO: minimo 7:1 per il testo normale
(livello AAA, "contrasto netto"), 4,5:1 per il testo disabilitato e 3:1 per gli
elementi grafici. Chi aggiunge un colore lo aggiunge qui e nel test.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette

# --------------------------------------------------------------- colori
# Aspetto del 02/12/2026 (1.6.3): stessa struttura, piu' carattere. Barra blu
# notte in sfumatura con le azioni principali in evidenza, intestazioni scure,
# schede piatte con la sottolineatura, riquadri con il bordo colorato.
INCHIOSTRO = "#0f172a"        # testo principale
INCHIOSTRO_2 = "#334155"      # testo secondario (titoli piccoli, note)
FONDO = "#eef2f8"             # fondo delle finestre
CARTA = "#ffffff"             # tabelle, campi, riquadri
CARTA_ALT = "#f6f8fc"         # riga alterna delle tabelle
BORDO = "#94a3b8"
BORDO_TENUE = "#d5dce8"
ACCENTO = "#1d4ed8"           # pulsanti, collegamenti, scheda attiva
ACCENTO_CHIARO = "#2563eb"    # parte alta dei pulsanti, azioni principali della barra
ACCENTO_SOPRA = "#1e40af"
ACCENTO_PREMUTO = "#1e3a8a"
SU_ACCENTO = "#ffffff"
BARRA = "#0b1533"             # barra dei pulsanti (inizio della sfumatura)
BARRA_FINE = "#1e3a8a"        # barra dei pulsanti (fine della sfumatura)
BARRA_SOPRA = "#31478f"       # pulsante della barra sotto il mouse
BARRA_LINEA = "#38bdf8"       # filo luminoso sotto la barra
SU_BARRA = "#ffffff"
SU_BARRA_SPENTO = "#b4c2e0"   # pulsante disabilitato sulla barra
INTESTAZIONE = "#1e293b"      # intestazione delle tabelle (scura)
SU_INTESTAZIONE = "#ffffff"
SCHEDA_SOPRA = "#dbe4f3"      # scheda sotto il mouse
SELEZIONE = "#cfe0ff"         # riga selezionata nelle tabelle (testo scuro)
SU_SELEZIONE = "#0f172a"
SPENTO_FONDO = "#e2e8f0"      # pulsante disabilitato
SPENTO_TESTO = "#475569"
AVVISO_FONDO = "#0f172a"      # suggerimenti (tooltip)
SU_AVVISO = "#ffffff"
AVANZAMENTO = "#93c5fd"       # barra di avanzamento (il testo sopra resta scuro)

# stati: sfondo pastello + testo scuro abbinato (usati nel codice dell'interfaccia)
STATO_OK = "#dcfce7"
STATO_ATTENZIONE = "#fef9c3"
STATO_PROBLEMA = "#fee2e2"
STATO_NEUTRO = "#f1f5f9"
STATO_INFO = "#e0f2fe"
STATO_NOTA = "#fef3c7"
TESTO_OK = "#166534"
TESTO_ATTENZIONE = "#854d0e"
TESTO_ALTO = "#9a3412"
TESTO_PROBLEMA = "#b91c1c"

#: bordo colorato dei riquadri del cruscotto e dell'avviso in alto, per sfondo
FILO_STATO = {STATO_OK: "#15803d", STATO_ATTENZIONE: "#a16207", STATO_PROBLEMA: "#b91c1c",
              STATO_NEUTRO: "#64748b", STATO_INFO: "#0e7490", STATO_NOTA: "#c2410c"}


def filo(sfondo) -> str:
    """Colore del bordo sinistro per un riquadro con questo sfondo."""
    return FILO_STATO.get(QColor(sfondo).name(), "#64748b")


#: (testo, sfondo, minimo): ogni coppia realmente usata. Verificate dal test.
COPPIE_TESTO = [
    (INCHIOSTRO, FONDO, 7.0), (INCHIOSTRO, CARTA, 7.0), (INCHIOSTRO, CARTA_ALT, 7.0),
    (INCHIOSTRO_2, FONDO, 7.0), (INCHIOSTRO_2, CARTA, 7.0),
    (SU_ACCENTO, ACCENTO, 4.5), (SU_ACCENTO, ACCENTO_CHIARO, 4.5),
    (SU_ACCENTO, ACCENTO_SOPRA, 7.0), (SU_ACCENTO, ACCENTO_PREMUTO, 7.0),
    (SU_BARRA, BARRA, 7.0), (SU_BARRA, BARRA_FINE, 7.0), (SU_BARRA, BARRA_SOPRA, 7.0),
    (SU_BARRA, ACCENTO, 4.5), (SU_BARRA, ACCENTO_CHIARO, 4.5),
    (SU_BARRA_SPENTO, BARRA, 4.5), (SU_BARRA_SPENTO, BARRA_FINE, 4.5),
    (SU_BARRA_SPENTO, BARRA_SOPRA, 4.5),
    (SU_INTESTAZIONE, INTESTAZIONE, 7.0),
    (INCHIOSTRO_2, SCHEDA_SOPRA, 7.0), (ACCENTO_PREMUTO, FONDO, 7.0),
    (ACCENTO_PREMUTO, CARTA, 7.0),
    (SU_SELEZIONE, SELEZIONE, 7.0), (ACCENTO, SELEZIONE, 4.5),
    (SPENTO_TESTO, SPENTO_FONDO, 4.5), (SPENTO_TESTO, CARTA, 4.5), (SPENTO_TESTO, FONDO, 4.5),
    (SU_AVVISO, AVVISO_FONDO, 7.0), (INCHIOSTRO, AVANZAMENTO, 7.0),
    # testo scuro sugli sfondi di stato
    (INCHIOSTRO, STATO_OK, 7.0), (INCHIOSTRO, STATO_ATTENZIONE, 7.0),
    (INCHIOSTRO, STATO_PROBLEMA, 7.0), (INCHIOSTRO, STATO_NEUTRO, 7.0),
    (INCHIOSTRO, STATO_INFO, 7.0), (INCHIOSTRO, STATO_NOTA, 7.0),
    (INCHIOSTRO_2, STATO_OK, 7.0), (INCHIOSTRO_2, STATO_ATTENZIONE, 7.0),
    (INCHIOSTRO_2, STATO_PROBLEMA, 7.0), (INCHIOSTRO_2, STATO_NEUTRO, 7.0),
    # stati scritti come testo colorato
    (TESTO_OK, CARTA, 7.0), (TESTO_ATTENZIONE, CARTA, 4.5), (TESTO_ALTO, CARTA, 7.0),
    (TESTO_PROBLEMA, CARTA, 4.5), (TESTO_PROBLEMA, STATO_PROBLEMA, 4.5),
    (TESTO_ALTO, "#ffedd5", 4.5), (TESTO_ATTENZIONE, STATO_ATTENZIONE, 4.5),
    (INCHIOSTRO_2, STATO_NEUTRO, 7.0), ("#991b1b", STATO_PROBLEMA, 4.5),
]

#: Colori delle barre dei grafici: almeno 3:1 sul fondo bianco del grafico.
SERIE_GRAFICI = ["#2563eb", "#0e7490", "#7c3aed", "#be185d", "#c2410c", "#15803d",
                 "#a16207", "#0f766e", "#b91c1c", "#4338ca", "#4d7c0f", "#7e22ce"]
BARRA_ALTRI = "#64748b"


# ------------------------------------------------------------ contrasto
def _lin(c: float) -> float:
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminanza(colore) -> float:
    c = QColor(colore)
    return 0.2126 * _lin(c.red()) + 0.7152 * _lin(c.green()) + 0.0722 * _lin(c.blue())


def contrasto(a, b) -> float:
    """Rapporto di contrasto WCAG 2.1 fra due colori (da 1 a 21)."""
    la, lb = luminanza(a), luminanza(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


# -------------------------------------------------------------- tavolozza
def tavolozza() -> QPalette:
    R, G = QPalette.ColorRole, QPalette.ColorGroup
    pal = QPalette()
    ruoli = {
        R.Window: FONDO, R.WindowText: INCHIOSTRO, R.Base: CARTA, R.AlternateBase: CARTA_ALT,
        R.Text: INCHIOSTRO, R.Button: "#e2e8f0", R.ButtonText: INCHIOSTRO,
        R.Highlight: SELEZIONE, R.HighlightedText: SU_SELEZIONE,
        R.ToolTipBase: AVVISO_FONDO, R.ToolTipText: SU_AVVISO,
        R.PlaceholderText: SPENTO_TESTO, R.Link: ACCENTO, R.LinkVisited: "#6d28d9",
        R.Light: "#ffffff", R.Midlight: "#e2e8f0", R.Mid: BORDO_TENUE, R.Dark: BORDO,
        R.Shadow: "#475569", R.BrightText: TESTO_PROBLEMA,
    }
    for ruolo, colore in ruoli.items():
        for gruppo in (G.Active, G.Inactive, G.Disabled):
            pal.setColor(gruppo, ruolo, QColor(colore))
    for ruolo in (R.WindowText, R.Text, R.ButtonText):
        pal.setColor(G.Disabled, ruolo, QColor(SPENTO_TESTO))
    return pal


# --------------------------------------------------------- foglio di stile
def _frecce_ordinamento() -> tuple[str, str] | None:
    """Disegna le due freccine bianche dell'ordinamento (l'intestazione è scura:
    quelle dello stile Fusion, scure, non si vedrebbero). Restituisce i percorsi
    (su, giù) oppure None se non si possono scrivere."""
    try:
        import tempfile
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QPainter, QPixmap, QPolygonF
        cartella = Path(tempfile.gettempdir()) / "etfpa_tema"
        cartella.mkdir(parents=True, exist_ok=True)
        percorsi = []
        for nome, punti in (("freccia_su.png", [(1, 7), (5, 2), (9, 7)]),
                            ("freccia_giu.png", [(1, 3), (5, 8), (9, 3)])):
            pm = QPixmap(10, 10)
            pm.fill(Qt.GlobalColor.transparent)
            q = QPainter(pm)
            q.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QColor(SU_INTESTAZIONE))
            q.drawPolygon(QPolygonF([QPointF(x, y) for x, y in punti]))
            q.end()
            f = cartella / nome
            if not pm.save(str(f), "PNG"):
                return None
            percorsi.append(f.as_posix())
        return percorsi[0], percorsi[1]
    except Exception:                       # noqa: BLE001
        return None


def foglio_di_stile(frecce: tuple[str, str] | None = None) -> str:
    stile_frecce = ""
    if frecce:
        stile_frecce = (
            f"QHeaderView::up-arrow {{ image: url({frecce[0]}); width: 9px; height: 9px; "
            f"subcontrol-position: top center; top: 0px; }}\n"
            f"QHeaderView::down-arrow {{ image: url({frecce[1]}); width: 9px; height: 9px; "
            f"subcontrol-position: top center; top: 0px; }}\n")
    sfumatura_barra = (f"qlineargradient(x1:0, y1:0, x2:1, y2:0, "
                       f"stop:0 {BARRA}, stop:1 {BARRA_FINE})")
    sfumatura_pulsante = (f"qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                          f"stop:0 {ACCENTO_CHIARO}, stop:1 {ACCENTO})")
    return f"""
QMainWindow, QDialog {{ background: {FONDO}; }}
QWidget {{ color: {INCHIOSTRO}; }}
QToolTip {{ color: {SU_AVVISO}; background-color: {AVVISO_FONDO};
            border: 1px solid {AVVISO_FONDO}; border-radius: 4px; padding: 5px 8px; }}

/* ---- barra dei pulsanti: blu notte in sfumatura, testo bianco */
QToolBar {{ background: {sfumatura_barra}; border: none; padding: 5px 8px; spacing: 3px; }}
QToolBar#barra_azioni_2 {{ border-bottom: 3px solid {BARRA_LINEA}; padding-top: 2px; }}
QToolBar QToolButton {{ color: {SU_BARRA}; background: transparent; border: none;
                        border-radius: 7px; padding: 6px 10px; font-weight: 600; }}
QToolBar QToolButton:hover {{ background: {BARRA_SOPRA}; }}
QToolBar QToolButton:pressed, QToolBar QToolButton:checked {{ background: {ACCENTO}; }}
QToolBar QToolButton:disabled {{ color: {SU_BARRA_SPENTO}; }}
/* le azioni principali: Aggiungi ETF, Aggiorna dati, Analizza */
QToolBar QToolButton#azione_principale {{ background: {ACCENTO_CHIARO};
                        border: 1px solid #60a5fa; padding: 5px 12px; }}
QToolBar QToolButton#azione_principale:hover {{ background: {ACCENTO}; }}
QToolBar QToolButton#azione_principale:pressed {{ background: {ACCENTO_SOPRA}; }}
QToolBar QToolButton#azione_principale:disabled {{ background: {BARRA_SOPRA};
                        border: 1px solid {BARRA_SOPRA}; color: {SU_BARRA_SPENTO}; }}
QToolBar::separator {{ background: #4a5f9c; width: 1px; margin: 7px 6px; }}
QToolBar QLabel {{ color: {SU_BARRA}; }}

/* ---- pulsanti */
QPushButton {{ background: {sfumatura_pulsante}; color: {SU_ACCENTO}; border: none;
               border-radius: 7px; padding: 7px 16px; font-weight: 600; }}
QPushButton:hover {{ background: {ACCENTO_SOPRA}; }}
QPushButton:pressed {{ background: {ACCENTO_PREMUTO}; }}
QPushButton:disabled {{ background: {SPENTO_FONDO}; color: {SPENTO_TESTO}; }}
QPushButton:focus {{ outline: none; border: 2px solid {INCHIOSTRO}; padding: 5px 14px; }}

/* ---- riquadri e schede */
QGroupBox {{ background: {CARTA}; border: 1px solid {BORDO_TENUE}; border-radius: 10px;
             margin-top: 16px; padding-top: 8px; font-weight: 700; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px;
                    color: {ACCENTO_PREMUTO}; }}
QTabWidget::pane {{ border: 1px solid {BORDO_TENUE}; border-radius: 8px; background: {CARTA};
                    top: -1px; }}
QTabBar::tab {{ background: transparent; color: {INCHIOSTRO_2}; padding: 8px 15px;
                border: none; border-bottom: 3px solid transparent;
                border-top-left-radius: 7px; border-top-right-radius: 7px; margin-right: 2px; }}
QTabBar::tab:hover {{ background: {SCHEDA_SOPRA}; }}
QTabBar::tab:selected {{ background: {CARTA}; color: {ACCENTO_PREMUTO}; font-weight: 700;
                         border-bottom: 3px solid {ACCENTO}; }}

/* ---- tabelle: intestazione scura, riga selezionata azzurra con testo scuro */
QTableView, QTableWidget, QTreeView, QListView {{
    background: {CARTA}; alternate-background-color: {CARTA_ALT}; color: {INCHIOSTRO};
    gridline-color: #e6ebf3; border: 1px solid {BORDO_TENUE};
    selection-background-color: {SELEZIONE}; selection-color: {SU_SELEZIONE}; }}
QHeaderView {{ background: {INTESTAZIONE}; }}
QHeaderView::section {{ background: {INTESTAZIONE}; color: {SU_INTESTAZIONE}; font-weight: 600;
                        padding: 7px 8px; border: none; border-right: 1px solid #334155; }}
QHeaderView::section:hover {{ background: #334155; }}
QTableCornerButton::section {{ background: {INTESTAZIONE}; border: none; }}

/* ---- campi di testo */
QLineEdit, QTextEdit, QPlainTextEdit, QTextBrowser {{
    background: {CARTA}; color: {INCHIOSTRO}; border: 1px solid {BORDO}; border-radius: 7px;
    selection-background-color: {ACCENTO}; selection-color: {SU_ACCENTO}; }}
QLineEdit {{ padding: 5px 8px; }}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{ border: 2px solid {ACCENTO}; }}
QLineEdit:disabled {{ background: {SPENTO_FONDO}; color: {SPENTO_TESTO}; }}

/* ---- barra di stato e avanzamento */
QStatusBar {{ background: #e2e8f0; color: {INCHIOSTRO}; border-top: 1px solid {BORDO_TENUE}; }}
QStatusBar QLabel {{ color: {INCHIOSTRO}; }}
QProgressBar {{ border: 1px solid {BORDO}; border-radius: 7px; background: {CARTA};
                color: {INCHIOSTRO}; text-align: center; }}
QProgressBar::chunk {{ background: {AVANZAMENTO}; border-radius: 6px; }}

/* ---- menu */
QMenu {{ background: {CARTA}; color: {INCHIOSTRO}; border: 1px solid {BORDO}; padding: 4px; }}
QMenu::item {{ padding: 6px 24px; border-radius: 5px; }}
QMenu::item:selected {{ background: {ACCENTO}; color: {SU_ACCENTO}; }}
QMenu::item:disabled {{ color: {SPENTO_TESTO}; }}
QMenu::separator {{ height: 1px; background: {BORDO_TENUE}; margin: 4px 8px; }}

/* ---- barre di scorrimento sottili e arrotondate */
QScrollBar:vertical {{ background: {CARTA_ALT}; width: 12px; margin: 0; }}
QScrollBar:horizontal {{ background: {CARTA_ALT}; height: 12px; margin: 0; }}
QScrollBar::handle {{ background: {BORDO}; border-radius: 5px; min-height: 28px;
                      min-width: 28px; margin: 1px; }}
QScrollBar::handle:hover {{ background: #64748b; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QSplitter::handle {{ background: {BORDO_TENUE}; }}
""" + stile_frecce


def applica(app) -> None:
    """Stile Fusion + tavolozza chiara fissa + foglio di stile.

    La tavolozza non segue la modalità scura di Windows: è la scelta che
    garantisce lo stesso contrasto su ogni PC.
    """
    app.setStyle("Fusion")
    try:                                    # Qt 6.8+: niente tinta scura di sistema
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    except Exception:                       # noqa: BLE001
        pass
    app.setPalette(tavolozza())
    app.setStyleSheet(foglio_di_stile(_frecce_ordinamento()))
