"""Finestre che stanno nello schermo (dalla 1.7.0).

Le finestre si aprivano con misure fisse (fino a 1440x900): su un portatile
1366x768, o con l'ingrandimento di Windows al 125-150%, uscivano dallo schermo
e i pulsanti in basso non si vedevano.
"""
from __future__ import annotations

from PySide6.QtWidgets import QApplication, QWidget

#: frazione massima dello spazio disponibile occupata da una finestra
QUOTA_MASSIMA = 0.92


def adatta_allo_schermo(finestra: QWidget, larghezza: int, altezza: int) -> None:
    """Ridimensiona `finestra` a larghezza x altezza, ma mai oltre lo schermo."""
    schermo = None
    try:
        genitore = finestra.parentWidget()
        schermo = (genitore.screen() if genitore is not None else None) or finestra.screen()
    except Exception:                                # noqa: BLE001
        schermo = None
    schermo = schermo or QApplication.primaryScreen()
    if schermo is not None:
        disp = schermo.availableGeometry()
        larghezza = min(larghezza, int(disp.width() * QUOTA_MASSIMA))
        altezza = min(altezza, int(disp.height() * QUOTA_MASSIMA))
        # un minimo troppo grande impedirebbe di stringerla
        minimo = finestra.minimumSize()
        if minimo.width() > larghezza or minimo.height() > altezza:
            finestra.setMinimumSize(min(minimo.width(), larghezza), min(minimo.height(), altezza))
    finestra.resize(larghezza, altezza)
