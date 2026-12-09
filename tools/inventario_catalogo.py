"""Costruisce l'inventario degli ETF degli emittenti supportati (rete).

Uso:
    .venv\\Scripts\\python.exe tools\\inventario_catalogo.py [--emittenti amundi,ubs] [--out docs]

Scrive:
    <out>/INVENTARIO_ETF.csv   una riga per classe (ISIN): emittente, nome, fondo, classe,
                              ticker, replica e sua fonte, leva, stato, composizione attesa,
                              esito della verifica delle posizioni (se eseguita)
    <out>/INVENTARIO_ETF.md    riepilogo per emittente e per metodo di replica, con gli
                              errori di lettura e i limiti del perimetro

Usa gli stessi provider del programma (stesse regole di rete e di robots.txt).
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--emittenti", default="")
    ap.add_argument("--out", default="docs")
    ap.add_argument("--senza-rete", action="store_true",
                    help="riscrive CSV e riepilogo dal catalogo gia' salvato, senza rileggerlo")
    a = ap.parse_args(argv)
    from app.catalogo.inventario import carica, scrivi_csv
    from app.service import AppService, setup_logging
    setup_logging()
    svc = AppService()
    inizio = time.time()

    def progress(i, n, chi, msg):
        print(f"[{datetime.now():%H:%M:%S}] {chi}: {msg} ({i}/{n})", flush=True)

    emittenti = [e.strip() for e in a.emittenti.split(",") if e.strip()] or None
    if a.senza_rete:
        esito = {"errori": {}}
    else:
        esito = svc.aggiorna_catalogo(emittenti=emittenti, progress=progress)
    voci = carica(svc.store)
    letture = sorted(v.aggiornato_il for v in voci if v.aggiornato_il)
    def it(iso):
        try:
            return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
        except ValueError:
            return iso[:16]

    if a.senza_rete:
        origine = (f"dal catalogo salvato (cataloghi ufficiali letti online fra il "
                   f"{it(letture[0])} e il {it(letture[-1])})"
                   if letture else "dal catalogo salvato")
    else:
        origine = (f"in {time.time() - inizio:.0f} secondi, leggendo i cataloghi ufficiali "
                   "online")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    scrivi_csv(out / "INVENTARIO_ETF.csv", voci)
    righe = [f"# Inventario degli ETF degli emittenti supportati",
             "",
             f"Generato il {datetime.now():%d/%m/%Y %H:%M} da `tools/inventario_catalogo.py` "
             f"{origine}.",
             "Elenco completo (una riga per classe/ISIN): `INVENTARIO_ETF.csv`.",
             "",
             "## Perimetro",
             "",
             "ETF UCITS presenti nei cataloghi pubblici che il programma legge: Amundi (API "
             "prodotti), Xtrackers (sitemap del sito italiano + scheda JSON di ogni prodotto), "
             "iShares (siti UK, IT, NL), UBS (catalogo ETF), SPDR (fund finder, sezioni ETF "
             "UCITS), Vanguard (solo ETF domiciliati in Irlanda), HSBC (catalogo delle classi). "
             "Fuori dal perimetro automatico: J.P. Morgan (nessun catalogo usato), WisdomTree "
             "(blocco anti-bot), VanEck (risoluzione ISIN non verificata), Fidelity (robots.txt).",
             "",
             "## Conteggi per emittente e replica",
             "",
             "| Emittente | Classi | Fisica | Sintetica | Ibrida | Non determinata | "
             "Non piu' nel catalogo |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    per = {}
    for v in voci:
        c = per.setdefault(v.emittente, Counter())
        c["tot"] += 1
        if v.stato.startswith(("non più", "non piu'")):
            c["spariti"] += 1
        else:
            c[v.replica] += 1
    for em, c in sorted(per.items()):
        righe.append(f"| {em} | {c['tot']} | {c['physical']} | {c['synthetic']} | "
                     f"{c['hybrid']} | {c['unknown']} | {c['spariti']} |")
    tot = Counter(v.replica for v in voci if not v.stato.startswith(("non più", "non piu'")))
    righe += ["", f"Totale: {len(voci)} classi; fisica {tot['physical']}, sintetica "
                  f"{tot['synthetic']}, ibrida {tot['hybrid']}, non determinata {tot['unknown']}.",
              "", "## Perimetro dichiarato", "",
              "Nel perimetro: fondi UCITS domiciliati nello Spazio economico europeo. I prodotti "
              "con un altro domicilio (per esempio Hong Kong nell'universo Amundi) e gli ETC/ETN "
              "(titoli di debito, non fondi) restano nell'inventario, marcati, e non vengono "
              "contati come mancanze.", ""]
    per_perimetro = Counter(v.perimetro for v in voci)
    righe += [f"- {k}: {n}" for k, n in per_perimetro.most_common()]
    fuori = [v for v in voci if v.perimetro.startswith("fuori")]
    if fuori:
        righe.append("- fuori perimetro, uno per uno: "
                     + ", ".join(f"{v.isin} {v.nome or ''}".strip() for v in fuori))
    righe += ["", "## Fonte della classificazione della replica", ""]
    fonti = Counter((v.emittente, v.fonte_replica) for v in voci)
    righe += [f"- {em}: {fonte} - {n}" for (em, fonte), n in sorted(fonti.items())]
    lev = [v for v in voci if v.leva]
    righe += ["", f"## ETF a leva o inversi (dal nome ufficiale): {len(lev)}", ""]
    righe += [f"- {v.isin} {v.nome} - {v.leva} ({v.replica_etichetta})" for v in lev[:80]]
    if len(lev) > 80:
        righe.append(f"- ... altri {len(lev) - 80} nel CSV")
    righe += ["", "## Errori di lettura", ""]
    if a.senza_rete:
        righe.append("- non applicabile: inventario riscritto dal catalogo salvato, senza "
                     "rileggere i cataloghi (gli errori sono quelli dell'ultima lettura online)")
    elif esito.get("errori"):
        righe += [f"- {k}: {v}" for k, v in esito["errori"].items()]
    else:
        righe.append("- nessuno")
    righe += ["", "## Che cosa NON dice questo inventario", "",
              "- «Nel catalogo» non vuol dire «composizione completa disponibile»: la colonna "
              "`composizione_attesa` dice cosa pubblica la fonte, la colonna `verifica_esito` "
              "cosa e' stato scaricato davvero (tools/verifica_catalogo.py).",
              "- La replica «non determinata» significa che l'emittente non la dichiara nel "
              "catalogo (iShares, HSBC) o che la scheda non e' stata letta: non e' dedotta dal "
              "nome. Per iShares si leggono solo le pagine dei prodotti con «Swap» nel nome.",
              "- «Non piu' nel catalogo» non distingue fra chiusura, fusione e ritiro dalla "
              "distribuzione: l'inventario non lo indovina.",
              ""]
    (out / "INVENTARIO_ETF.md").write_text("\n".join(righe), encoding="utf-8")
    print(f"Inventario: {len(voci)} classi -> {out / 'INVENTARIO_ETF.csv'}")
    print("Errori:", esito.get("errori") or "nessuno")
    svc.close()
    return 0


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.exit(main())
