"""Genera resources/mappa/mondo.json dai confini Natural Earth 1:110m (dominio pubblico).

Uso (una tantum, non serve al programma per funzionare):
    python tools/genera_mappa.py ne_110m_admin_0_countries.geojson

I confini si semplificano (Douglas-Peucker, tolleranza 0,15 gradi) e si
arrotondano a 0,1 gradi: per una mappa da 1000 pixel bastano. I paesi troppo
piccoli per la scala 1:110m (Singapore, Lussemburgo, Hong Kong...) sono punti
con le coordinate del loro centro, scritte qui sotto.
"""
import json
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))

#: centro approssimativo (longitudine, latitudine) dei paesi assenti a 1:110m
PUNTI = {
    "HK": (114.17, 22.32), "MO": (113.55, 22.20), "SG": (103.82, 1.35), "BM": (-64.75, 32.31),
    "KY": (-81.25, 19.31), "JE": (-2.13, 49.21), "GG": (-2.58, 49.45), "IM": (-4.55, 54.24),
    "MT": (14.38, 35.94), "CW": (-68.99, 12.17), "AD": (1.52, 42.51), "FO": (-6.8, 62.0),
    "GI": (-5.35, 36.14), "LI": (9.56, 47.17), "MC": (7.42, 43.74), "SM": (12.46, 43.94),
    "BH": (50.56, 26.07), "MV": (73.22, 3.2), "MU": (57.55, -20.35), "SC": (55.49, -4.68),
    "AW": (-69.97, 12.52), "BB": (-59.54, 13.19), "VG": (-64.64, 18.42), "TC": (-71.8, 21.69),
    "VI": (-64.9, 18.34), "GU": (144.79, 13.44), "MH": (171.18, 7.13), "LU": (6.13, 49.61),
}


def _dp(punti, tol):
    if len(punti) < 3:
        return punti
    (x1, y1), (x2, y2) = punti[0], punti[-1]
    dx, dy = x2 - x1, y2 - y1
    norma = (dx * dx + dy * dy) ** 0.5
    massimo, indice = 0.0, 0
    for i in range(1, len(punti) - 1):
        x0, y0 = punti[i]
        d = (abs(dy * x0 - dx * y0 + x2 * y1 - y2 * x1) / norma if norma
             else ((x0 - x1) ** 2 + (y0 - y1) ** 2) ** 0.5)
        if d > massimo:
            massimo, indice = d, i
    if massimo > tol:
        return _dp(punti[:indice + 1], tol)[:-1] + _dp(punti[indice:], tol)
    return [punti[0], punti[-1]]


def semplifica(anello, tol=0.15):
    pts = _dp([(float(x), float(y)) for x, y in anello], tol)
    out = []
    for x, y in pts:
        p = [round(x, 1), round(y, 1)]
        if not out or out[-1] != p:
            out.append(p)
    return out if len(out) >= 4 else None


def main(percorso):
    d = json.loads(Path(percorso).read_text(encoding="utf-8"))
    paesi = {}
    for f in d["features"]:
        pr = f["properties"]
        iso = pr.get("ISO_A2_EH")
        if not iso or iso == "-99" or iso == "AQ":
            continue
        g = f["geometry"]
        poligoni = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        anelli = []
        for pol in poligoni:
            a = semplifica(pol[0])            # solo il contorno esterno
            if a:
                anelli.append(a)
        if anelli:
            paesi.setdefault(iso, []).extend(anelli)
    out = {"fonte": "Natural Earth 1:110m Admin 0 - Countries (dominio pubblico, "
                    "naturalearthdata.com); semplificato per il programma",
           "paesi": paesi, "punti": {k: list(v) for k, v in PUNTI.items() if k not in paesi}}
    dest = RADICE / "resources" / "mappa" / "mondo.json"
    dest.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(dest, dest.stat().st_size, "byte,", len(paesi), "paesi,", len(out["punti"]), "punti")


if __name__ == "__main__":
    main(sys.argv[1])
