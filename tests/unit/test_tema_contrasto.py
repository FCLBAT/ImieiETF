"""Il testo deve essere in contrasto netto con lo sfondo (aspetto del 28/11/2026).

Formula WCAG 2.1. Le coppie e le soglie sono dichiarate in app/gui/tema.py
(COPPIE_TESTO): 7:1 per il testo normale, 4,5:1 per testo disabilitato e
colori di stato, 3:1 per gli elementi grafici (barre dei grafici).
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QPalette               # noqa: E402
from PySide6.QtWidgets import QApplication       # noqa: E402

from app.gui import tema                         # noqa: E402

GUI = Path(tema.__file__).parent
CHIARI = {tema.CARTA, tema.FONDO, tema.CARTA_ALT, tema.STATO_OK, tema.STATO_ATTENZIONE,
          tema.STATO_PROBLEMA, tema.STATO_NEUTRO, tema.STATO_INFO, tema.STATO_NOTA,
          "#ffedd5", "#e2e8f0", "#cbd5e1", "#dbeafe", "#e5e7eb"}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("testo,sfondo,minimo", tema.COPPIE_TESTO)
def test_coppie_dichiarate(testo, sfondo, minimo):
    r = tema.contrasto(testo, sfondo)
    assert r >= minimo, f"{testo} su {sfondo} = {r:.2f}:1 (minimo {minimo}:1)"


def test_formula():
    assert round(tema.contrasto("#000000", "#ffffff"), 1) == 21.0
    assert tema.contrasto("#777777", "#777777") == 1.0


def test_barre_dei_grafici_visibili_sul_bianco():
    for c in tema.SERIE_GRAFICI + [tema.BARRA_ALTRI]:
        assert tema.contrasto(c, tema.CARTA) >= 3.0, c


def test_i_grafici_usano_i_colori_del_tema():
    src = (GUI / "charts.py").read_text(encoding="utf-8")
    serie = re.findall(r'QColor\("(#[0-9a-f]{6})"\)', src.split("GREY")[0])
    assert serie and all(c in tema.SERIE_GRAFICI for c in serie), serie


def test_tavolozza_applicata(app):
    vecchia, vecchio_stile = app.palette(), app.styleSheet()
    try:
        tema.applica(app)
        pal, R = app.palette(), QPalette.ColorRole
        assert pal.color(R.Window).name() == tema.FONDO
        assert pal.color(R.Text).name() == tema.INCHIOSTRO
        assert pal.color(R.Base).name() == tema.CARTA
        assert tema.contrasto(pal.color(R.Text), pal.color(R.Base)) >= 7.0
        assert tema.contrasto(pal.color(R.HighlightedText), pal.color(R.Highlight)) >= 4.5
        assert tema.contrasto(pal.color(QPalette.ColorGroup.Disabled, R.Text),
                              pal.color(R.Window)) >= 4.5
        assert "QToolBar" in app.styleSheet()
    finally:
        app.setPalette(vecchia)
        app.setStyleSheet(vecchio_stile)


def _sorgenti():
    return [f for f in sorted(GUI.glob("*.py")) if f.name != "tema.py"]


def test_ogni_sfondo_dichiara_il_suo_testo():
    """Uno sfondo scritto in un foglio di stile o in HTML senza il colore del
    testo e' il difetto di partenza: il testo prendeva il colore del sistema."""
    for f in _sorgenti():
        righe = f.read_text(encoding="utf-8").split("\n")
        for i, riga in enumerate(righe):
            m = re.search(r"background:\s?(#[0-9a-fA-F]{6})", riga)
            if not m:
                continue
            blocco = riga + (righe[i + 1] if i + 1 < len(righe) else "")
            colori = re.findall(r"(?<!background-)(?<!background:)color:\s?(#[0-9a-fA-F]{6})",
                                blocco.replace(m.group(0), ""))
            assert colori, f"{f.name}:{i + 1}: sfondo {m.group(1)} senza colore di testo"
            r = tema.contrasto(colori[0], m.group(1))
            assert r >= 4.5, f"{f.name}:{i + 1}: {colori[0]} su {m.group(1)} = {r:.2f}:1"


def test_testi_colorati_leggibili_sul_bianco():
    """color:#... in fogli di stile e HTML, senza sfondo proprio: finisce sul
    bianco delle tabelle o sul fondo chiaro delle finestre."""
    for f in _sorgenti():
        for i, riga in enumerate(f.read_text(encoding="utf-8").split("\n")):
            if re.search(r"background:\s?#", riga):
                continue
            for c in re.findall(r"(?<![-\w])color:\s?'?(#[0-9a-fA-F]{6})", riga):
                for sfondo in (tema.CARTA, tema.FONDO):
                    r = tema.contrasto(c, sfondo)
                    assert r >= 4.5, f"{f.name}:{i + 1}: {c} su {sfondo} = {r:.2f}:1"


def test_coppie_sfondo_testo_degli_avvisi():
    """Le coppie (sfondo, testo) delle priorita' degli avvisi in dialogs.py."""
    src = (GUI / "dialogs.py").read_text(encoding="utf-8")
    coppie = re.findall(r'\("(#[0-9a-f]{6})", "(#[0-9a-f]{6})"\)', src)
    assert len(coppie) >= 4
    for sfondo, testo in coppie:
        r = tema.contrasto(testo, sfondo)
        assert r >= 4.5, f"{testo} su {sfondo} = {r:.2f}:1"


def test_sfondi_pastello_delle_righe_con_testo_scuro():
    """Gli sfondi passati come QColor (righe di tabella, riquadri) ricevono il
    testo della tavolozza: devono essere chiari abbastanza."""
    for f in _sorgenti():
        if f.name in ("charts.py", "mappa.py"):          # colori di grafici e mappa
            continue
        src = f.read_text(encoding="utf-8")
        for c in re.findall(r'QColor\("(#[0-9a-fA-F]{6})"', src):
            if c.lower() in ("#334155",):                 # puntini della maniglia
                continue
            assert tema.contrasto(tema.INCHIOSTRO, c) >= 7.0, f"{f.name}: sfondo {c}"
