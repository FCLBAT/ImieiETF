"""Licenze del programma e dei componenti di altri autori (dalla 1.12.0).

Il programma è software libero a codice aperto con licenza MIT (dalla 1.12.0;
prima GNU GPL versione 3) e contiene Qt e PySide6 (GNU LGPL versione 3), Python e
altre librerie libere. Chi lo riceve deve poter leggere gli avvisi e i testi di
quelle licenze senza cercarli altrove: i file viaggiano con il programma
(LICENSE, THIRD_PARTY_NOTICES.txt e cartella «licenze», li mette nell'eseguibile
build.spec) e si leggono da Aiuto > Informazioni sul programma > Licenze. Nella
cartella «licenze» c'è anche il testo della GNU GPL versione 3 (GPL-3.0.txt):
non è la licenza del programma, ma la LGPL lo richiama e chiede che accompagni
le librerie Qt e PySide6.

I testi delle licenze non si traducono: valgono nella lingua in cui i loro
autori li hanno scritti.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget, QMessageBox,
    QPlainTextEdit, QVBoxLayout,
)

from app.config import resource_path
from app.i18n import tr

#: i due documenti principali, nella radice del programma: prima gli avvisi
#: (dicono che cosa c'è dentro e con quale licenza), poi la licenza del programma
DOCUMENTI_PRINCIPALI = ("THIRD_PARTY_NOTICES.txt", "LICENSE")
#: cartella con i testi delle altre licenze (una sottocartella per libreria)
CARTELLA_LICENZE = "licenze"


def documenti_licenze() -> list[tuple[str, Path]]:
    """(titolo, file) dei documenti di licenza presenti, nell'ordine di lettura.

    Il titolo è il nome del file (per le librerie «libreria/file»): sono nomi
    propri e non si traducono. Dai sorgenti si trovano solo i file del progetto;
    nell'eseguibile ci sono anche le licenze di ogni libreria inclusa.
    """
    documenti = [(nome, resource_path(nome)) for nome in DOCUMENTI_PRINCIPALI
                 if resource_path(nome).is_file()]
    cartella = resource_path(CARTELLA_LICENZE)
    if cartella.is_dir():
        trovati = [f for f in cartella.rglob("*") if f.is_file()]
        # prima i testi generali (GPL, LGPL, Python), poi le librerie in ordine alfabetico
        trovati.sort(key=lambda f: (len(f.relative_to(cartella).parts),
                                    f.relative_to(cartella).as_posix().lower()))
        documenti += [(f.relative_to(cartella).as_posix(), f) for f in trovati]
    return documenti


def testi_licenze() -> list[tuple[str, str]]:
    """(titolo, testo) di ogni documento di licenza. Un file che non si legge
    viene saltato: gli altri restano leggibili."""
    testi = []
    for titolo, percorso in documenti_licenze():
        try:
            testi.append((titolo, percorso.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    return testi


def avviso_licenze() -> str:
    """Il paragrafo sulle licenze della finestra «Informazioni sul programma».

    La LGPL chiede un avviso ben visibile che il programma usa le librerie Qt e
    che queste sono coperte da quella licenza: sta qui, accanto al pulsante. Dalla
    1.12.0 la licenza del programma è la MIT (prima la GNU GPL versione 3).
    """
    return tr("Software libero a codice aperto con licenza MIT, senza alcuna garanzia. "
              "Usa le librerie Qt e PySide6 (© The Qt Company Ltd e altri autori) "
              "secondo la licenza GNU LGPL versione 3, Python e altri componenti liberi: "
              "premi «Licenze» per l'elenco, i testi delle licenze e gli indirizzi del "
              "codice sorgente.")


class LicenzeDialog(QDialog):
    """Elenco dei documenti di licenza a sinistra, testo di quello scelto a destra."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Licenze"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        from app.gui.schermo import adatta_allo_schermo
        adatta_allo_schermo(self, 980, 680)
        self._testi = testi_licenze()
        v = QVBoxLayout(self)
        introduzione = QLabel(tr("Licenze del programma e dei componenti di altri autori che "
                                 "contiene. I testi sono nella lingua originale."))
        introduzione.setWordWrap(True)
        v.addWidget(introduzione)
        centro = QHBoxLayout()
        self.elenco = QListWidget()
        self.elenco.setMaximumWidth(300)
        self.elenco.addItems([titolo for titolo, _ in self._testi])
        centro.addWidget(self.elenco)
        self.testo = QPlainTextEdit()
        self.testo.setReadOnly(True)
        # i testi delle licenze sono impaginati a spazi: servono caratteri a larghezza fissa
        self.testo.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        centro.addWidget(self.testo, 1)
        v.addLayout(centro, 1)
        pulsanti = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        pulsanti.button(QDialogButtonBox.StandardButton.Close).setText(tr("Chiudi"))
        pulsanti.rejected.connect(self.reject)
        v.addWidget(pulsanti)
        self.elenco.currentRowChanged.connect(self._mostra)
        if self._testi:
            self.elenco.setCurrentRow(0)

    def _mostra(self, riga: int) -> None:
        self.testo.setPlainText(self._testi[riga][1] if 0 <= riga < len(self._testi) else "")


def finestra_informazioni(parent, titolo: str, html: str):
    """La finestra «Informazioni sul programma» e il suo pulsante «Licenze».

    Restituisce (finestra, pulsante): chi la mostra controlla quale pulsante è
    stato premuto. Invio, Esc e la X chiudono la finestra come prima.
    """
    box = QMessageBox(parent)
    box.setWindowTitle(titolo)
    box.setTextFormat(Qt.TextFormat.RichText)
    box.setText(html)
    icona = parent.windowIcon() if parent is not None else QApplication.windowIcon()
    if not icona.isNull():
        box.setIconPixmap(icona.pixmap(QSize(64, 64)))
    licenze = box.addButton(tr("Licenze"), QMessageBox.ButtonRole.ActionRole)
    ok = box.addButton(QMessageBox.StandardButton.Ok)
    box.setDefaultButton(ok)
    box.setEscapeButton(ok)
    return box, licenze


def mostra_informazioni(parent, titolo: str, html: str) -> None:
    """Mostra la finestra delle informazioni e, se richiesto, quella delle licenze."""
    box, licenze = finestra_informazioni(parent, titolo, html)
    box.exec()
    if box.clickedButton() is licenze:
        LicenzeDialog(parent).exec()
