"""Versione 1.12.0: le schermate per le schede del Microsoft Store.

Le prepara tools/genera_schermate_store.py, dalla finestra vera del programma, con il
portafoglio dimostrativo e senza rete: quattro PNG per lingua in
distribuzione/store/schermate/<lingua>/, nell'ordine delle quattro didascalie delle
schede dello Store. Qui si prova lo strumento senza lanciarlo davvero (importarlo non ha
effetti, senza una cartella dati di prova non fa nulla) e si controllano le immagini
già pronte: quante, nomi, misure e peso chiesti da Partner Center, nessun testo nei
metadati. La cartella distribuzione/store non fa parte della copia pubblica del
progetto: senza, le prove sulle immagini si saltano.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import hashlib
import importlib.util
import json
import os
import re
import socket
import struct
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QT = True
except ImportError:                                    # pragma: no cover
    QT = False

RADICE = Path(__file__).resolve().parents[2]
STRUMENTO = RADICE / "tools" / "genera_schermate_store.py"
DIMOSTRATIVO = RADICE / "tools" / "portafoglio_dimostrativo.json"
STORE = RADICE / "distribuzione" / "store"
SCHERMATE = STORE / "schermate"
FIRMA_PNG = b"\x89PNG\r\n\x1a\n"
#: blocchi PNG che portano testi (anche nomi, programmi, percorsi) o dati della foto
BLOCCHI_DI_TESTO = {"tEXt", "zTXt", "iTXt", "eXIf"}

richiede_qt = pytest.mark.skipif(not QT, reason="PySide6 non installato")


def _carica_strumento(nome: str = "genera_schermate_store_in_prova"):
    spec = importlib.util.spec_from_file_location(nome, STRUMENTO)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture(scope="module")
def strumento():
    return _carica_strumento()


@pytest.fixture()
def rete_intatta(monkeypatch):
    """Rimette a posto la rete anche se lo strumento la bloccasse per errore."""
    for oggetto, nome in ((socket, "getaddrinfo"), (socket, "create_connection"),
                          (socket.socket, "connect"), (socket.socket, "connect_ex")):
        monkeypatch.setattr(oggetto, nome, getattr(oggetto, nome))
    return (socket.getaddrinfo, socket.create_connection, socket.socket.connect,
            socket.socket.connect_ex)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _schermate_o_salta() -> Path:
    if not SCHERMATE.is_dir():
        pytest.skip("distribuzione/store/schermate non c'è: le schermate per lo Store non "
                    "fanno parte della copia pubblica del progetto")
    return SCHERMATE


def _blocchi_png(dati: bytes) -> list[tuple[str, bytes]]:
    assert dati[:8] == FIRMA_PNG, "non è un file PNG"
    blocchi, pos = [], 8
    while pos < len(dati):
        lunghezza = int.from_bytes(dati[pos:pos + 4], "big")
        tipo = dati[pos + 4:pos + 8].decode("ascii")
        blocchi.append((tipo, dati[pos + 8:pos + 8 + lunghezza]))
        pos += 12 + lunghezza
    return blocchi


# --------------------------------------------------------------- lo strumento
def test_lo_strumento_si_importa_senza_effetti(rete_intatta):
    ambiente, percorsi = dict(os.environ), list(sys.path)
    modulo = _carica_strumento("genera_schermate_store_import")
    assert callable(modulo.main)
    assert dict(os.environ) == ambiente
    assert sys.path == percorsi
    assert (socket.getaddrinfo, socket.create_connection, socket.socket.connect,
            socket.socket.connect_ex) == rete_intatta


def test_requisiti_dello_store_e_nomi_dei_file(strumento):
    assert strumento.MISURA_MINIMA == (1366, 768)
    assert strumento.MISURA_MASSIMA == (3840, 2160)
    assert strumento.PESO_MASSIMO == 50 * 1024 * 1024
    assert strumento.LINGUE == ("it", "en", "fr", "de", "es")
    nomi = [nome for nome, _scheda, _sotto in strumento.SCHERMATE]
    assert len(nomi) == 4
    assert nomi == sorted(nomi), "l'ordine dei nomi è l'ordine delle didascalie"
    assert all(re.fullmatch(r"[1-4]_[a-z_]+\.png", nome) for nome in nomi)
    assert [scheda for _nome, scheda, _sotto in strumento.SCHERMATE] == [
        "Dashboard", "Aziende", "Paesi", "Concentrazione e sovrapposizioni"]
    # anche al 100% di ingrandimento la finestra dà immagini sopra il minimo
    assert strumento.MISURA_FINESTRA[0] >= strumento.MISURA_MINIMA[0]
    assert strumento.MISURA_FINESTRA[1] >= strumento.MISURA_MINIMA[1]


@pytest.mark.parametrize("argomenti", [[], ["a", "b"], ["--help"]])
def test_senza_una_cartella_di_uscita_non_fa_nulla(strumento, rete_intatta, tmp_path,
                                                   monkeypatch, argomenti):
    monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    assert strumento.main(argomenti) == 2
    assert list(tmp_path.iterdir()) == []
    assert socket.getaddrinfo is rete_intatta[0]


def test_senza_cartella_dati_di_prova_non_fa_nulla(strumento, rete_intatta, tmp_path,
                                                    monkeypatch):
    uscita = tmp_path / "uscita"
    monkeypatch.delenv("ETFPA_DATA_DIR", raising=False)
    assert strumento.main([str(uscita)]) == 2
    monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path / "non_esiste"))
    assert strumento.main([str(uscita)]) == 2
    assert not uscita.exists()
    assert socket.getaddrinfo is rete_intatta[0]


def test_non_usa_mai_la_cartella_dati_vera_del_programma(strumento, rete_intatta, tmp_path,
                                                         monkeypatch):
    # LOCALAPPDATA finta: la cartella vera di chi lancia i test non si tocca. La cartella
    # dati vera ha il nome tecnico, «ETFPortfolioAnalyzer», anche dopo il nome ImieiETF
    finta = tmp_path / "AppData_finta"
    (finta / "ETFPortfolioAnalyzer").mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(finta))
    monkeypatch.setenv("ETFPA_DATA_DIR", str(finta / "ETFPortfolioAnalyzer"))
    uscita = tmp_path / "uscita"
    assert strumento.main([str(uscita)]) == 2
    assert not uscita.exists()
    assert list((finta / "ETFPortfolioAnalyzer").iterdir()) == []
    assert socket.getaddrinfo is rete_intatta[0]


def test_lingua_sconosciuta(strumento, rete_intatta, tmp_path, monkeypatch):
    dati = tmp_path / "dati"
    dati.mkdir()
    monkeypatch.setenv("ETFPA_DATA_DIR", str(dati))
    monkeypatch.setenv("ETFPA_LINGUA", "xx")
    uscita = tmp_path / "uscita"
    assert strumento.main([str(uscita)]) == 2
    assert not uscita.exists()
    assert os.environ["ETFPA_LINGUA"] == "xx"
    assert socket.getaddrinfo is rete_intatta[0]


def test_solo_il_portafoglio_dimostrativo(strumento):
    dimostrativo = json.loads(DIMOSTRATIVO.read_text(encoding="utf-8"))
    schermate = strumento.portafoglio_delle_schermate()
    isin_dimostrativi = {p["isin"] for p in dimostrativo["positions"]}
    # gli ETF lasciati fuori esistono davvero nel portafoglio dimostrativo, con il motivo
    assert set(strumento.FUORI_DALLE_SCHERMATE) <= isin_dimostrativi
    assert all(motivo.strip() for motivo in strumento.FUORI_DALLE_SCHERMATE.values())
    # gli altri restano identici: stessi ISIN, stessi importi, stesso ordine
    attese = [p for p in dimostrativo["positions"]
              if p["isin"] not in strumento.FUORI_DALLE_SCHERMATE]
    assert schermate["positions"] == attese
    assert len(attese) >= 4
    assert schermate["currency"] == dimostrativo["currency"]


@richiede_qt
def test_le_parti_del_programma_che_lo_strumento_usa_esistono():
    from app.analytics import controllo
    from app.gui.main_window import MainWindow
    from app.service import AppService
    import inspect
    # l'orologio fermo sostituisce il datetime del modulo controllo
    assert hasattr(controllo, "datetime")
    for nome in ("_startup", "_check_published_updates", "_on_analysed",
                 "alterna_schede_espanse"):
        assert callable(getattr(MainWindow, nome, None)), nome
    for nome in ("refresh_all", "aggiorna_profili", "aggiorna_ripartizioni"):
        assert "offline" in inspect.signature(getattr(AppService, nome)).parameters, nome
    assert "today" in inspect.signature(AppService.analyse).parameters


@richiede_qt
def test_tagliati_segnala_solo_cio_che_il_bordo_taglia_a_meta(strumento, qapp):
    from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QWidget

    from app.gui.charts import HBarChart
    area = QScrollArea()
    area.setFrameShape(QFrame.Shape.NoFrame)
    pagina = QWidget()
    pagina.resize(400, 900)
    area.setWidget(pagina)
    area.resize(440, 300)
    area.show()
    qapp.processEvents()
    bordo = area.viewport().height()

    def metti(widget, y, altezza=20):
        widget.setGeometry(0, y, 300, altezza)
        widget.show()

    metti(QLabel("dentro", pagina), bordo - 60)
    metti(QLabel("a cavallo", pagina), bordo - 10)
    metti(QLabel("tutta sotto", pagina), bordo + 40)
    metti(QLabel("", pagina), bordo - 5)                 # vuota: non si vede
    nascosta = QLabel("nascosta", pagina)
    metti(nascosta, bordo - 8)
    nascosta.hide()
    disegno_dentro = HBarChart(pagina)                   # widget alto, barre in alto
    metti(disegno_dentro, bordo - disegno_dentro.altezza_naturale() - 20, 400)
    disegno_tagliato = HBarChart(pagina)
    metti(disegno_tagliato, bordo - 15, 400)
    qapp.processEvents()
    try:
        assert sorted(strumento._tagliati(area)) == ["HBarChart", "QLabel «a cavallo»"]
    finally:
        area.close()


@richiede_qt
def test_la_tabella_della_dashboard_finisce_fra_due_colonne(strumento, qapp):
    from PySide6.QtGui import QStandardItemModel
    from PySide6.QtWidgets import (
        QGroupBox, QHeaderView, QSplitter, QTableView, QTextBrowser, QVBoxLayout,
    )

    def fra_due_colonne(tabella) -> bool:
        intestazione, larghezza = tabella.horizontalHeader(), tabella.viewport().width()
        colonna = intestazione.logicalIndexAt(larghezza - 1)
        return colonna < 0 or (intestazione.sectionViewportPosition(colonna)
                               + intestazione.sectionSize(colonna)) == larghezza

    divisore = QSplitter(Qt.Orientation.Horizontal)
    scatola = QGroupBox("Stato dei dati")
    tabella = QTableView()
    QVBoxLayout(scatola).addWidget(tabella)
    tabella.setModel(QStandardItemModel(3, 9))
    tabella.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    tabella.horizontalHeader().setStretchLastSection(False)
    for colonna in range(9):
        tabella.setColumnWidth(colonna, 80 + 9 * colonna)
    larghezze = [tabella.columnWidth(c) for c in range(9)]
    divisore.addWidget(scatola)
    divisore.addWidget(QTextBrowser())
    divisore.resize(1000, 300)
    divisore.show()
    tagliate_prima = 0
    try:
        for sinistra in (430, 517, 601, 688):
            divisore.setSizes([sinistra, 1000 - sinistra])
            qapp.processEvents()
            tagliate_prima += not fra_due_colonne(tabella)
            assert strumento._tabella_a_colonne_intere(tabella) is None
            qapp.processEvents()
            assert fra_due_colonne(tabella), sinistra
            assert tabella.horizontalScrollBar().value() == 0
            assert [tabella.columnWidth(c) for c in range(9)] == larghezze
        assert tagliate_prima, "la prova deve partire anche da colonne tagliate a metà"
    finally:
        divisore.close()


@richiede_qt
def test_tabella_senza_divisore_lo_dice(strumento, qapp):
    from PySide6.QtGui import QStandardItemModel
    from PySide6.QtWidgets import QTableView
    tabella = QTableView()
    tabella.setModel(QStandardItemModel(2, 2))
    assert "divisore" in strumento._tabella_a_colonne_intere(tabella)


# ---------------------------------------------------------- le immagini pronte
def test_quattro_schermate_per_lingua(strumento):
    cartella = _schermate_o_salta()
    attesi = {nome for nome, _scheda, _sotto in strumento.SCHERMATE}
    assert {p.name for p in cartella.iterdir()} == set(strumento.LINGUE)
    for lingua in strumento.LINGUE:
        assert {p.name for p in (cartella / lingua).iterdir()} == attesi, lingua


def test_misure_peso_e_metadati_come_vuole_lo_store(strumento):
    cartella = _schermate_o_salta()
    minima_l, minima_a = strumento.MISURA_MINIMA
    massima_l, massima_a = strumento.MISURA_MASSIMA
    for lingua in strumento.LINGUE:
        for nome, _scheda, _sotto in strumento.SCHERMATE:
            file = cartella / lingua / nome
            dati = file.read_bytes()
            assert len(dati) <= strumento.PESO_MASSIMO, file
            blocchi = _blocchi_png(dati)
            assert blocchi[0][0] == "IHDR" and blocchi[-1][0] == "IEND", file
            larghezza, altezza, _bit, colori = struct.unpack(">IIBB", blocchi[0][1][:10])
            assert minima_l <= larghezza <= massima_l, (file, larghezza)
            assert minima_a <= altezza <= massima_a, (file, altezza)
            assert colori == 2, f"{file}: atteso RGB senza trasparenza"
            testi = {tipo for tipo, _contenuto in blocchi} & BLOCCHI_DI_TESTO
            assert not testi, f"{file}: testi nei metadati {sorted(testi)}"


def test_ogni_lingua_ha_le_sue_schermate(strumento):
    cartella = _schermate_o_salta()
    for nome, _scheda, _sotto in strumento.SCHERMATE:
        impronte = {hashlib.sha256((cartella / lingua / nome).read_bytes()).hexdigest()
                    for lingua in strumento.LINGUE}
        assert len(impronte) == len(strumento.LINGUE), f"{nome}: due lingue uguali"


def _didascalie(lingua: str) -> list[str]:
    testo = (STORE / f"scheda_{lingua}.md").read_text(encoding="utf-8")
    sezione = re.search(r"^##[^\n]*Screenshot captions[^\n]*\n(.*?)(?=^## )", testo,
                        re.MULTILINE | re.DOTALL)
    assert sezione, f"scheda_{lingua}.md: sezione delle didascalie non trovata"
    blocco = re.search(r"```text\n(.*?)```", sezione.group(1), re.DOTALL)
    assert blocco, f"scheda_{lingua}.md: didascalie non trovate"
    return [riga.strip() for riga in blocco.group(1).splitlines() if riga.strip()]


def test_le_didascalie_seguono_l_ordine_delle_schermate(strumento):
    _schermate_o_salta()
    for lingua in strumento.LINGUE:
        catalogo = ({} if lingua == "it" else json.loads(
            (RADICE / "resources" / "i18n" / f"{lingua}.json").read_text(encoding="utf-8")))
        didascalie = _didascalie(lingua)
        assert len(didascalie) == len(strumento.SCHERMATE), lingua
        for didascalia, (nome, scheda, _sotto) in zip(didascalie, strumento.SCHERMATE):
            titolo = catalogo.get(scheda, scheda)
            assert didascalia.startswith(titolo), (lingua, nome, didascalia)
            assert didascalia[len(titolo):].lstrip("  ").startswith(":"), (
                lingua, nome, didascalia)
            assert len(didascalia) <= 200, (lingua, nome)
