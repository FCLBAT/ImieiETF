"""Loghi del pacchetto MSIX ricavati dall'icona del programma (resources/app.ico).

Uso (lo chiama crea_msix.ps1):
    python crea_loghi.py <icona.ico> <cartella Assets>
    python crea_loghi.py --scheda <icona.ico> <cartella>

Nella cartella Assets del pacchetto crea, su sfondo trasparente:
    StoreLogo.png            50 x 50
    Square44x44Logo.png      44 x 44     (barra delle applicazioni, elenco app)
    Square150x150Logo.png   150 x 150    (riquadro medio di Start)
    Wide310x150Logo.png     310 x 150    (riquadro largo)

Con --scheda crea invece, FUORI dal pacchetto:
    StoreIcon300.png        300 x 300    icona a tutto lato per la scheda dello Store
                                         (Partner Center > Store listings > Store logos >
                                         «1:1 App tile icon (300 x 300 pixels)»)
Senza questa immagine lo Store usa il logo del pacchetto, che è al massimo
150 x 150 con l'icona al 66% del lato: nella scheda apparirebbe piccola e sgranata.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

#: nome -> (larghezza, altezza, quota del lato corto occupata dall'icona)
LOGHI = {
    "StoreLogo.png": (50, 50, 1.0),
    "Square44x44Logo.png": (44, 44, 1.0),
    "Square150x150Logo.png": (150, 150, 0.66),
    "Wide310x150Logo.png": (310, 150, 0.66),
}

#: icona per la scheda dello Store: si carica a mano in Partner Center, non va nel pacchetto
ICONA_SCHEDA = "StoreIcon300.png"
LATO_ICONA_SCHEDA = 300


def icona_grande(percorso: Path) -> Image.Image:
    """La versione più grande contenuta nel file .ico (Pillow la apre per prima)."""
    with Image.open(percorso) as ico:
        dimensioni = sorted(ico.info.get("sizes") or {ico.size})
        if hasattr(ico, "ico") and dimensioni:
            return ico.ico.getimage(dimensioni[-1]).convert("RGBA")
        return ico.convert("RGBA")


def crea_loghi(icona: Path, cartella: Path) -> list[Path]:
    sorgente = icona_grande(icona)
    cartella.mkdir(parents=True, exist_ok=True)
    creati = []
    for nome, (larghezza, altezza, quota) in LOGHI.items():
        lato = max(1, round(min(larghezza, altezza) * quota))
        immagine = sorgente.resize((lato, lato), Image.Resampling.LANCZOS)
        tela = Image.new("RGBA", (larghezza, altezza), (0, 0, 0, 0))
        tela.alpha_composite(immagine, ((larghezza - lato) // 2, (altezza - lato) // 2))
        destinazione = cartella / nome
        tela.save(destinazione, "PNG")
        creati.append(destinazione)
    return creati


def crea_icona_scheda(icona: Path, cartella: Path) -> Path:
    """L'icona 300 x 300 per la scheda dello Store, con il disegno a tutto lato."""
    cartella.mkdir(parents=True, exist_ok=True)
    lato = LATO_ICONA_SCHEDA
    destinazione = cartella / ICONA_SCHEDA
    icona_grande(icona).resize((lato, lato), Image.Resampling.LANCZOS).save(destinazione, "PNG")
    return destinazione


def main(argomenti: list[str]) -> int:
    scheda = argomenti[:1] == ["--scheda"]
    if scheda:
        argomenti = argomenti[1:]
    if len(argomenti) != 2:
        print(__doc__)
        return 2
    icona, cartella = Path(argomenti[0]), Path(argomenti[1])
    creati = [crea_icona_scheda(icona, cartella)] if scheda else crea_loghi(icona, cartella)
    for percorso in creati:
        print(f"  {percorso.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
