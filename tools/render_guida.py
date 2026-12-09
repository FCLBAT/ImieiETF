"""Cattura la guida come appare DENTRO il programma (QTextBrowser), per verifica visiva.

Uso: python tools\\render_guida.py <cartella_uscita>
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt                                    # noqa: E402
from PySide6.QtWidgets import QApplication                       # noqa: E402

from app.gui.dialogs import GuidaDialog                          # noqa: E402


def main() -> int:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    dlg = GuidaDialog()
    dlg.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    dlg.resize(1040, 760)
    dlg.show()
    app.processEvents()
    print("caricata:", dlg.caricata, "caratteri:", len(dlg.browser.toPlainText()))
    for ancora in ("indice", "rapido", "barra", "aggiungere", "dashboard", "avvisi", "stati",
                   "import", "salvare", "faq", "automatico", "portafoglio", "impostazioni", "dati"):
        dlg.browser.scrollToAnchor(ancora)
        app.processEvents()
        dlg.grab().save(str(out / f"guida_{ancora}.png"))
        print("  ", ancora)
    dlg.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
