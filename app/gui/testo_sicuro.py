"""Testi che arrivano da fuori, mostrati senza rischi (dalla 1.14.0).

Nomi di società e di ETF, messaggi delle fonti, notizie e file importati sono testi scritti
da altri. Qt mostra come HTML ogni testo che somiglia all'HTML anche nei suggerimenti a
comparsa, nelle etichette e nelle finestre di messaggio: un nome costruito apposta, con
dentro un'immagine su un server di rete, farebbe aprire a Windows un collegamento a quel
server, che vedrebbe il nome dell'utente e del PC.

* ``semplice``: il testo si vede così com'è, carattere per carattere;
* ``PaginaSicura``: una pagina di testo che non carica MAI immagini o fogli di stile (le
  pagine del programma non ne usano). La guida, che ha le sue figure, resta un QTextBrowser.
"""
from __future__ import annotations

import os
from html import escape

from PySide6.QtGui import QImage, Qt
from PySide6.QtWidgets import QTextBrowser


# Sugli schermi ad alta risoluzione Qt cerca da sé, accanto a ogni immagine di una pagina, la
# versione «@2x», prima di chiedere a loadResource: il programma non ne ha, e così non la cerca.
os.environ["QT_HIGHDPI_DISABLE_2X_IMAGE_LOADING"] = "1"


def semplice(testo) -> str:
    """Testo per suggerimenti, etichette e finestre di messaggio: se Qt lo prenderebbe per
    HTML torna neutralizzato (si vede identico, niente immagini né collegamenti); tutti gli
    altri testi restano uguali."""
    t = "" if testo is None else str(testo)
    if "<" not in t and "&" not in t:
        return t
    if not Qt.mightBeRichText(t):
        return t
    return "<span style='white-space:pre-wrap'>" + escape(t) + "</span>"


class PaginaSicura(QTextBrowser):
    """QTextBrowser che non carica alcuna risorsa, né dalla rete né dal disco."""

    def loadResource(self, tipo, indirizzo):  # noqa: N802, ARG002
        # Un'immagine vuota e non "niente": con "niente" Qt proverebbe a leggere il file da sé.
        return QImage(1, 1, QImage.Format.Format_ARGB32)
