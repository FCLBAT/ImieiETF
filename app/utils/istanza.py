"""Cartelle temporanee dell'eseguibile rimaste orfane.

L'eseguibile "a file unico" (PyInstaller) a ogni avvio si scompatta in una
cartella temporanea %TEMP%\\_MEIxxxxxx di circa 80-140 MB e la cancella alla
chiusura. Se il programma viene chiuso a forza (Gestione attività,
spegnimento del PC con il programma aperto, blocco) la cartella resta: dopo
qualche episodio sono centinaia di MB persi.

Dalla 1.3.2 ogni avvio:
  1. crea nella PROPRIA cartella temporanea il file BLOCCO e lo tiene bloccato
     finché il programma è aperto (il sistema lo sblocca da solo quando il
     processo termina, anche se chiuso a forza);
  2. cancella le cartelle _MEI* di questo programma (riconoscibili dal file
     BLOCCO) il cui blocco è libero, cioè quelle di avvii già terminati.
Le cartelle di un programma ancora aperto (blocco attivo) e quelle di altri
programmi (senza il file BLOCCO) non vengono mai toccate.
"""
from __future__ import annotations

import logging
import os
import shutil
import sys
import time
from pathlib import Path

log = logging.getLogger(__name__)

BLOCCO = "etfpa_istanza.lock"
#: Cartelle piu' giovani di cosi' non si toccano (avvio in corso di un'altra copia).
ETA_MINIMA_S = 120

_handle = None          # file tenuto aperto e bloccato per tutta la vita del processo


def _blocca(fd: int) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _sblocca(fd: int) -> None:
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass


def segna_cartella(cartella: str | Path | None = None) -> bool:
    """Blocca il file BLOCCO nella cartella temporanea di questo avvio."""
    global _handle
    cartella = Path(cartella or getattr(sys, "_MEIPASS", "") or "")
    if not str(cartella) or not cartella.is_dir():
        return False
    try:
        fd = os.open(str(cartella / BLOCCO), os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return False
    if not _blocca(fd):
        os.close(fd)
        return False
    _handle = fd
    return True


def in_uso(cartella: Path) -> bool:
    """True se un programma aperto tiene bloccata questa cartella."""
    try:
        fd = os.open(str(cartella / BLOCCO), os.O_RDWR)
    except OSError:
        return True            # non apribile: meglio non toccarla
    try:
        if _blocca(fd):
            _sblocca(fd)
            return False
        return True
    finally:
        os.close(fd)


def _dimensione(cartella: Path) -> int:
    tot = 0
    for f in cartella.rglob("*"):
        try:
            if f.is_file():
                tot += f.stat().st_size
        except OSError:
            pass
    return tot


def pulisci_cartelle_orfane(base: str | Path | None = None, propria: str | Path | None = None,
                            eta_minima_s: float = ETA_MINIMA_S) -> tuple[int, int]:
    """Cancella le cartelle _MEI* di avvii terminati. (cartelle, byte liberati)."""
    propria = Path(propria or getattr(sys, "_MEIPASS", "") or "")
    base = Path(base) if base else (propria.parent if str(propria) else None)
    if base is None or not base.is_dir():
        return 0, 0
    n = liberati = 0
    adesso = time.time()
    for cartella in base.glob("_MEI*"):
        try:
            if (not cartella.is_dir() or cartella.resolve() == propria.resolve()
                    or not (cartella / BLOCCO).is_file()):
                continue
            if adesso - cartella.stat().st_mtime < eta_minima_s:
                continue
        except OSError:
            continue
        if in_uso(cartella):
            continue
        dim = _dimensione(cartella)
        shutil.rmtree(cartella, ignore_errors=True)
        if not cartella.exists():
            n += 1
            liberati += dim
    if n:
        log.info("Cancellate %d cartelle temporanee di avvii precedenti (%.0f MB).",
                 n, liberati / 1e6)
    return n, liberati


def file_unico() -> bool:
    """True per l'eseguibile "a file unico", che si scompatta in %TEMP%\\_MEIxxxxxx.

    Dalla 1.8.0 c'è anche la versione installata "a cartella" (installatore):
    i suoi file stanno nella cartella del programma (_internal), non si
    scompattano e non lasciano cartelle temporanee da pulire.
    """
    meipass = getattr(sys, "_MEIPASS", None)
    return bool(getattr(sys, "frozen", False) and meipass
                and Path(meipass).name.upper().startswith("_MEI"))


def avvia_pulizia_in_sottofondo() -> None:
    """Per l'eseguibile: blocca la propria cartella e pulisce le altre in sottofondo."""
    if not file_unico():
        return
    if not segna_cartella():
        return
    import threading
    threading.Thread(target=pulisci_cartelle_orfane, name="pulizia-temp", daemon=True).start()
