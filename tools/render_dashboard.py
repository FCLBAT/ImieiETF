"""Fotografa le schede della finestra principale (Qt offscreen) in file PNG.

Serve al collaudo visivo senza toccare lo schermo dell'utente: costruisce la
finestra vera, carica un portafoglio dalla cache locale (nessuna rete) ed
esegue l'analisi, poi salva un'immagine per ogni scheda.

Uso:
    set ETFPA_DATA_DIR=<cartella dati con cache>
    python tools\\render_dashboard.py <portafoglio.json> <cartella_png>
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Piattaforma grafica normale (con i font di sistema) ma finestra mai mostrata
# a schermo: WA_DontShowOnScreen. La piattaforma "offscreen" non ha font.
os.environ["ETFPA_NO_AUTOLOAD"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt                                 # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea       # noqa: E402

from app.gui.main_window import MainWindow                    # noqa: E402
from app.service import AppService                            # noqa: E402


def main() -> int:
    pf, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    svc = AppService()
    svc.load_portfolio(pf)
    svc.refresh_all(offline=True)
    res = svc.analyse()
    win = MainWindow(svc)
    win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    win.resize(1500, 1150)
    win.show()
    win._on_analysed(res)
    app.processEvents()
    for i in range(win.tabs.count()):
        win.tabs.setCurrentIndex(i)
        app.processEvents()
        nome = win.tabs.tabText(i).replace("'", "").replace(" ", "_")
        win.grab().save(str(out / f"{i:02d}_{nome}.png"))
    # la dashboard intera (dentro lo scroll) in un'unica immagine
    win.tabs.setCurrentIndex(0)
    app.processEvents()
    area = win.tabs.widget(0).findChild(QScrollArea)
    contenuto = area.widget() if area is not None else None
    if contenuto is not None:
        contenuto.resize(1460, contenuto.sizeHint().height())
        contenuto.grab().save(str(out / "00_Dashboard_completa.png"))
    print("Immagini salvate in", out)
    win._busy = False
    win.close()
    svc.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
