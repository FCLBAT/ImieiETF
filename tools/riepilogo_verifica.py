"""Riepilogo della verifica sull'intero catalogo e aggiornamento dell'inventario.

Uso:
    .venv\\Scripts\\python.exe tools\\riepilogo_verifica.py --verifiche docs\\verifica
        --inventario docs\\INVENTARIO_ETF.csv --out docs

Legge i file VERIFICA_<emittente>.csv prodotti da tools/verifica_catalogo.py e
scrive:
    <out>/VERIFICA_CATALOGO.md    esiti per emittente e replica, anomalie, prodotti
                                  non scaricati con il motivo, controlli eseguiti
    <out>/VERIFICA_CATALOGO.csv   tutte le righe unite
    <out>/INVENTARIO_ETF.csv      riscritto con le colonne della verifica
                                  (verifica_esito, verifica_data, verifica_dettaglio)
Nessuna rete.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verifiche", required=True)
    ap.add_argument("--inventario", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    righe = []
    for f in sorted(Path(a.verifiche).glob("VERIFICA_*.csv")):
        with open(f, encoding="utf-8-sig") as s:
            righe += list(csv.DictReader(s, delimiter=";"))
    per_isin = {r["isin"]: r for r in righe}
    with open(a.inventario, encoding="utf-8-sig") as s:
        inv = list(csv.DictReader(s, delimiter=";"))
        colonne = list(inv[0].keys()) if inv else []
    # il perimetro si ricalcola con la regola attuale (app/catalogo/inventario.py)
    from app.catalogo.inventario import VoceCatalogo
    for r in inv:
        r["perimetro"] = VoceCatalogo(emittente=r["emittente"], isin=r["isin"],
                                      nome=r.get("nome") or None,
                                      domicilio=r.get("domicilio") or None).perimetro
    perimetro = {r["isin"]: r["perimetro"] for r in inv}
    # nome dall'inventario dove la verifica non lo ha (UBS fino alla 1.6.0)
    nomi = {r["isin"]: r.get("nome") or "" for r in inv}
    for r in righe:
        if not r.get("nome"):
            r["nome"] = nomi.get(r["isin"], "")
    for r in inv:
        v = per_isin.get(r["isin"])
        if v is None:
            if r.get("stato", "").startswith(("non più", "non piu'")):
                r["verifica_esito"] = "non eseguita (non più nel catalogo)"
            continue
        r["verifica_esito"] = v["esito"]
        r["verifica_data"] = v["quando"]
        dettaglio = [f"righe {v['righe']}" if v.get("righe") else "",
                     f"somma {v['somma_pesi']}%" if v.get("somma_pesi") else "",
                     f"dati al {v['data_posizioni']}" if v.get("data_posizioni") else "",
                     v.get("tipo_composizione") or "", v.get("dettaglio") or ""]
        r["verifica_dettaglio"] = "; ".join(x for x in dettaglio if x)[:500]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "INVENTARIO_ETF.csv", "w", encoding="utf-8-sig", newline="") as s:
        w = csv.DictWriter(s, fieldnames=colonne, delimiter=";")
        w.writeheader()
        w.writerows(inv)
    if righe:
        with open(out / "VERIFICA_CATALOGO.csv", "w", encoding="utf-8-sig", newline="") as s:
            w = csv.DictWriter(s, fieldnames=list(righe[0].keys()), delimiter=";")
            w.writeheader()
            w.writerows(righe)

    # ------------------------------------------------------------ riepilogo
    per_em = defaultdict(Counter)
    per_rep = defaultdict(Counter)
    for r in righe:
        per_em[r["emittente"]][r["esito"]] += 1
        per_rep[r.get("replica_inventario") or "-"][r["esito"]] += 1
    esiti = ["OK", "OK con avvisi", "ANOMALIA", "NON SCARICATO", "NON ESEGUITO"]
    inv_per_em = Counter(r["emittente"] for r in inv if not r.get("stato", "").startswith(("non più", "non piu'")))
    md = ["# Verifica delle posizioni sull'intero catalogo", "",
          f"Riepilogo generato il {datetime.now():%d/%m/%Y %H:%M} da `tools/riepilogo_verifica.py` "
          f"sui risultati di `tools/verifica_catalogo.py` ({len(righe)} prodotti). Ogni riga di "
          "`VERIFICA_CATALOGO.csv` dice quali controlli sono stati eseguiti su quel prodotto, "
          "quando e con che esito: nessun risultato e' esteso da un prodotto all'altro.", "",
          "## Controlli eseguiti per ogni prodotto scaricato", "",
          "1. **identita'**: la risposta appartiene al prodotto richiesto (validazione del "
          "programma; i provider rifiutano i file di un altro fondo);",
          "2. **parsing**: righe lette, nomi presenti, pesi numerici finiti;",
          "3. **replica**: metodo dichiarato nell'inventario (con la sua fonte);",
          "4. **natura**: tipo di composizione coerente con la replica (un sintetico non puo' "
          "risultare «titoli detenuti»);",
          "5. **data**: data delle posizioni dichiarata ed eta' in giorni;",
          "6. **percentuali**: somma dei pesi, peso massimo, righe negative, ISIN su piu' righe, "
          "copertura di paese e settore;",
          "7. **calcolo**: un portafoglio fatto del solo ETF, analizzato dal motore del "
          "programma, si riconcilia al 100% (voci + righe di riconciliazione).", "",
          "Esiti: **OK**; **OK con avvisi** (per esempio somma dei pesi lontana da 100%, tipica "
          "dei panieri sostitutivi, o data non dichiarata); **ANOMALIA** (da approfondire); "
          "**NON SCARICATO** (con il motivo); **NON ESEGUITO** (Xtrackers: i file dei "
          "costituenti sono esclusi dal robots.txt di DWS e non si scaricano in serie).", "",
          "## Esiti per emittente", "",
          "| Emittente | Nel catalogo (in perimetro e non) | Verificati | " + " | ".join(esiti) + " |",
          "|---|---:|---:|" + "---:|" * len(esiti)]
    for em in sorted(set(per_em) | set(inv_per_em)):
        c = per_em.get(em, Counter())
        md.append(f"| {em} | {inv_per_em.get(em, 0)} | {sum(c.values())} | "
                  + " | ".join(str(c.get(x, 0)) for x in esiti) + " |")
    tot = Counter()
    for c in per_em.values():
        tot.update(c)
    md.append(f"| **Totale** | {sum(inv_per_em.values())} | {sum(tot.values())} | "
              + " | ".join(str(tot.get(x, 0)) for x in esiti) + " |")
    # solo i prodotti nel perimetro (fondi UCITS domiciliati nello SEE)
    per_em_p = defaultdict(Counter)
    for r in righe:
        if perimetro.get(r["isin"], "").startswith("UCITS"):
            per_em_p[r["emittente"]][r["esito"]] += 1
    inv_p = Counter(r["emittente"] for r in inv if r["perimetro"].startswith("UCITS")
                    and not r.get("stato", "").startswith(("non più", "non piu'")))
    fuori = Counter(r["perimetro"].split("(")[-1].rstrip(")").split(":")[0]
                    for r in inv if not r["perimetro"].startswith("UCITS")
                    and not r.get("stato", "").startswith(("non più", "non piu'")))
    md += ["", "## Esiti per emittente, solo prodotti nel perimetro (fondi UCITS dello SEE)", "",
           "Fuori perimetro e quindi esclusi da questa tabella: "
           + (", ".join(f"{n} ({k})" for k, n in fuori.most_common()) or "nessuno") + ".", "",
           "| Emittente | Nel perimetro | Verificati | " + " | ".join(esiti) + " |",
           "|---|---:|---:|" + "---:|" * len(esiti)]
    tot_p = Counter()
    for em in sorted(set(per_em_p) | set(inv_p)):
        c = per_em_p.get(em, Counter())
        tot_p.update(c)
        md.append(f"| {em} | {inv_p.get(em, 0)} | {sum(c.values())} | "
                  + " | ".join(str(c.get(x, 0)) for x in esiti) + " |")
    md.append(f"| **Totale** | {sum(inv_p.values())} | {sum(tot_p.values())} | "
              + " | ".join(str(tot_p.get(x, 0)) for x in esiti) + " |")
    md += ["", "## Esiti per metodo di replica (dichiarato nell'inventario)", "",
           "| Replica | " + " | ".join(esiti) + " |", "|---|" + "---:|" * len(esiti)]
    for rep, c in sorted(per_rep.items()):
        md.append(f"| {rep} | " + " | ".join(str(c.get(x, 0)) for x in esiti) + " |")
    anom = [r for r in righe if r["esito"] == "ANOMALIA"]
    md += ["", f"## Anomalie ({len(anom)})", ""]
    md += [f"- {r['isin']} {r['nome']} ({r['emittente']}): {r['dettaglio']}" for r in anom] or ["- nessuna"]
    non = [r for r in righe if r["esito"] == "NON SCARICATO"]
    motivi = Counter((r["emittente"], (r.get("dettaglio") or "")[:140]) for r in non)
    md += ["", f"## Non scaricati ({len(non)}), raggruppati per motivo", ""]
    md += [f"- {em}: {n} prodotti - {mot}" for (em, mot), n in motivi.most_common()] or ["- nessuno"]
    md += ["", "### Elenco dei non scaricati", ""]
    md += [f"- {r['isin']} {r['nome']} ({r['emittente']})" for r in non[:400]]
    avv = Counter()
    for r in righe:
        if r["esito"] == "OK con avvisi":
            for pezzo in (r.get("dettaglio") or "").split(";"):
                chiave = pezzo.strip().split("(")[0].split("=")[0].split(":")[0].strip()[:60]
                if chiave:
                    avv[chiave] += 1
    md += ["", "## Avvisi piu' frequenti (prodotti con esito «OK con avvisi»)", ""]
    md += [f"- {k}: {n}" for k, n in avv.most_common(12)] or ["- nessuno"]
    ricon = [r for r in righe if r.get("riconciliazione") and
             abs(float(r["riconciliazione"]) - 100.0) > 1e-6]
    md += ["", "## Riconciliazione del calcolo", "",
           f"Prodotti scaricati con calcolo di prova: "
           f"{sum(1 for r in righe if r.get('riconciliazione'))}; non riconciliati al 100%: "
           f"{len(ricon)}.", ""]
    (out / "VERIFICA_CATALOGO.md").write_text("\n".join(md), encoding="utf-8")
    print(f"{len(righe)} righe; inventario aggiornato in {out / 'INVENTARIO_ETF.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
