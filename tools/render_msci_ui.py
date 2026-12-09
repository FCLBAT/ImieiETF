"""Controllo visivo offline della cache prodotta dal collaudo live."""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['ETFPA_DATA_DIR'] = str(ROOT / 'build' / 'msci-live')
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase, QFont
from app.gui.main_window import MainWindow
from app.models.core import Portfolio, PortfolioPosition
from app.service import AppService

app = QApplication([])
font_path = Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'Fonts' / 'segoeui.ttf'
QFontDatabase.addApplicationFont(str(font_path))
app.setFont(QFont('Segoe UI', 9))
app.setStyle('Fusion')
service = AppService()
service.set_portfolio(Portfolio([PortfolioPosition('LU2903252349', 1000)]))
service.refresh_all(offline=True)
service.aggiorna_ripartizioni(offline=True)
window = MainWindow(service)
window.published_timer.stop()
window._offline_mode = True
window._on_analysed(service.analyse())
window.tabs.setCurrentIndex(window.tabs.count() - 1)
window.show()
app.processEvents()
window.grab().save(str(ROOT / 'build' / 'msci-live' / 'gui.png'))
window.close()
