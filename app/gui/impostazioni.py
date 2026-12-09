"""Impostazioni dell'interfaccia (dalla 1.6.0: un solo punto d'accesso).

Normalmente le preferenze (altezza della tabella, grafici visibili, guida
già vista...) stanno nel registro di Windows, come sempre. Se è impostata
la variabile ETFPA_DATA_DIR (cartella dati alternativa: test automatici,
prove in "ambiente pulito", più profili), stanno invece in un file
impostazioni.ini dentro quella cartella: chi prova il programma non tocca le
preferenze dell'utente, e viceversa.

Dalla 1.12.0 anche l'app del Microsoft Store (pacchetto MSIX) le tiene in un
file impostazioni.ini, nella sua cartella dei dati (app.config.user_data_dir).
Dentro un pacchetto Windows devia le scritture nel registro in una copia
privata ma legge anche le chiavi vere: l'app dello Store partirebbe con le
preferenze (e la lingua) della versione classica e scriverebbe le proprie
altrove, uno stato misto. Con il file le due versioni restano separate, e
Windows lo cancella con gli altri dati quando l'app viene disinstallata.
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QSettings

from app.config import APP_NAME, in_pacchetto_msix, user_data_dir


def qsettings() -> QSettings:
    if os.environ.get("ETFPA_DATA_DIR") or in_pacchetto_msix():
        # con ETFPA_DATA_DIR user_data_dir() è proprio quella cartella
        cartella = user_data_dir()
        cartella.mkdir(parents=True, exist_ok=True)
        return QSettings(str(cartella / "impostazioni.ini"), QSettings.Format.IniFormat)
    return QSettings(APP_NAME, APP_NAME)


def leggi_senza_scrivere(chiavi) -> dict:
    """Dalla 1.12.0: i valori di alcune impostazioni («gruppo/nome», come per
    qsettings()), letti dallo stesso posto ma senza creare nulla: né la cartella, né il
    file, né la chiave del registro. Le impostazioni che non ci sono mancano dal
    risultato.

    Serve all'autodiagnosi (app.i18n.va_chiesta_all_apertura_normale). Nel registro di
    Windows si legge in sola lettura, senza QSettings: aprendo il registro QSettings
    crea la chiave del programma, e l'installatore la usa per riconoscere chi aggiorna.
    """
    valori: dict = {}
    if os.environ.get("ETFPA_DATA_DIR") or in_pacchetto_msix():
        ini = user_data_dir() / "impostazioni.ini"
        if ini.is_file():
            qs = QSettings(str(ini), QSettings.Format.IniFormat)
            valori = {k: qs.value(k) for k in chiavi if qs.contains(k)}
    elif sys.platform == "win32":
        import winreg
        for chiave in chiavi:
            gruppo, _, nome = chiave.rpartition("/")
            percorso = "\\".join(("Software", APP_NAME, APP_NAME,
                                  *[p for p in gruppo.split("/") if p]))
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, percorso, 0,
                                    winreg.KEY_READ) as aperta:
                    valori[chiave] = winreg.QueryValueEx(aperta, nome)[0]
            except OSError:
                continue
    else:
        qs = QSettings(APP_NAME, APP_NAME)
        valori = {k: qs.value(k) for k in chiavi if qs.contains(k)}
    return valori
