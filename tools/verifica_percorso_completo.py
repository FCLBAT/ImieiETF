"""Verifica del percorso completo su dati REALI scaricati ora dalle fonti (rete).

    inserimento ETF -> acquisizione dati -> dettaglio -> aggregazione -> grafico
    -> contributi -> esportazione -> salvataggio e riapertura

Portafoglio di prova: ETF pubblici scelti per coprire ogni emittente supportato
e ogni metodo di replica (fisica, sintetica, ibrida, a leva, obbligazionario),
10.000 EUR ciascuno. Nessun dato dell'utente.

Il calcolo di paesi e settori viene rifatto qui DA ZERO a partire dalle righe
dei file scaricati (senza passare dal motore di aggregazione) e confrontato con
quello del programma, con le tabelle e con i grafici della finestra.

Uso: .venv\\Scripts\\python.exe tools\\verifica_percorso_completo.py --out docs
Scrive <out>/VERIFICA_PERCORSO_COMPLETO.md (e i file esportati in una sottocartella).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import traceback
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PORTAFOGLIO = [
    ("IE00B4L5Y983", "iShares Core MSCI World (fisico)"),
    ("IE00BMTX1Y45", "iShares S&P 500 Swap (sintetico, dichiarato nella pagina)"),
    ("IE000BI8OT95", "Amundi Core MSCI World (fisico)"),
    ("LU1681043599", "Amundi MSCI World Swap (sintetico)"),
    ("FR0010342592", "Amundi Nasdaq-100 Daily 2x Leveraged (sintetico a leva)"),
    ("IE00BK5BQT80", "Vanguard FTSE All-World (fisico, dati mensili)"),
    ("IE00BFY0GT14", "SPDR MSCI World (fisico)"),
    ("IE00BD4TXV59", "UBS MSCI World (fisico)"),
    ("IE00BJ0KDQ92", "Xtrackers MSCI World 1C (fisico)"),
    ("LU0274208692", "Xtrackers MSCI World Swap 1C (sintetico)"),
    ("LU2903252349", "Scalable MSCI AC World Xtrackers (ibrido)"),
    ("IE00B4X9L533", "HSBC MSCI World (fisico)"),
    ("IE00B4WXJJ64", "iShares Core Euro Govt Bond (obbligazionario)"),
]
IMPORTO = 10_000.0


class Esito:
    def __init__(self):
        self.passi: list[tuple[str, str, str]] = []   # (passo, esito, dettaglio)

    def ok(self, passo, dettaglio=""):
        self.passi.append((passo, "SUPERATO", dettaglio))
        print(f"[OK] {passo}: {dettaglio}", flush=True)

    def ko(self, passo, dettaglio=""):
        self.passi.append((passo, "FALLITO", dettaglio))
        print(f"[KO] {passo}: {dettaglio}", flush=True)

    def nota(self, passo, dettaglio=""):
        self.passi.append((passo, "NOTA", dettaglio))
        print(f"[--] {passo}: {dettaglio}", flush=True)


def ricalcolo_indipendente(portafoglio, snapshots, inclusi, classi):
    """Paesi e settori della parte azionaria rifatti dalle righe dei file.

    Regole del programma, riscritte qui senza usarne il codice: solo ETF inclusi;
    ETF obbligazionari fuori; negli ETF misti le obbligazioni fuori; cassa e
    derivati fuori dalle voci; paese/settore mancanti -> "Non classificato".
    """
    from app.models.core import AssetType
    non_titoli = {"cash", "future", "swap", "derivative", "collateral", "receivable", "payable"}
    paesi, settori = {}, {}
    for pos in portafoglio.positions:
        isin = pos.isin.upper()
        if isin not in inclusi or classi.get(isin) in ("obbligazionario", "monetario"):
            continue
        for h in snapshots[isin].holdings:
            if h.asset_type.value in non_titoli:
                continue
            if classi.get(isin) == "misto" and h.asset_type == AssetType.BOND:
                continue
            e = pos.amount * h.weight / 100.0
            p = h.country_normalized or "Non classificato"
            paesi[p] = paesi.get(p, 0.0) + e
            if h.sector_normalized:
                s = h.sector_normalized
            elif h.asset_type == AssetType.BOND:
                s = "Obbligazioni (settore non applicabile)"
            else:
                s = "Non classificato"
            settori[s] = settori.get(s, 0.0) + e
    return paesi, settori


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    dati = tempfile.mkdtemp(prefix="etfpa_verifica_")
    os.environ["ETFPA_DATA_DIR"] = dati          # ambiente pulito, nessun dato dell'utente
    from app.service import AppService, setup_logging
    setup_logging()
    e = Esito()
    inizio = time.time()
    svc = AppService()

    # 1. inserimento
    for isin, _d in PORTAFOGLIO:
        svc.add_position(isin, IMPORTO)
    e.ok("1. Inserimento", f"{len(svc.portfolio.positions)} ETF da {IMPORTO:,.0f} EUR")

    # 2. acquisizione online
    rep = svc.refresh_all()
    svc.aggiorna_profili()
    svc.aggiorna_ripartizioni()
    righe_acq = []
    for isin, desc in PORTAFOGLIO:
        o = rep.outcomes.get(isin)
        s = svc.snapshots.get(isin)
        righe_acq.append((isin, desc, o.status.value if o else "-",
                          s.holdings_date.isoformat() if s and s.holdings_date else "-",
                          s.n_holdings if s else 0, f"{s.sum_weights:.4f}" if s else "-",
                          (o.message or "")[:120] if o else ""))
    falliti = [r for r in righe_acq if r[2] not in ("ok", "manual")]
    (e.ok if not falliti else e.nota)(
        "2. Acquisizione online", f"{len(righe_acq) - len(falliti)} ETF su {len(righe_acq)} "
        f"aggiornati dalla fonte" + (f"; non aggiornati: {', '.join(r[0] for r in falliti)}"
                                    if falliti else ""))

    # 3. aggregazione + riconciliazione
    res = svc.analyse()
    from app.analytics.contributi import contributi_categoria, righe_riconciliazione
    spec = sum(v for _e, v in righe_riconciliazione(res))
    for nome, voci in (("paesi", res.countries), ("settori", res.sectors)):
        tot = sum(b.exposure for b in voci) + spec
        (e.ok if abs(tot - res.portfolio_value) < 0.01 else e.ko)(
            f"3. Riconciliazione {nome}", f"voci + righe speciali = {tot:,.2f} su "
                                          f"{res.portfolio_value:,.2f}")
    inclusi = {x.isin for x in res.etfs if x.lookthrough_reliable}
    classi = {x.isin: x.classe for x in res.etfs}
    p_ind, s_ind = ricalcolo_indipendente(svc.portfolio, svc.snapshots, inclusi, classi)
    for nome, ind, voci in (("paesi", p_ind, res.countries), ("settori", s_ind, res.sectors)):
        prog = {b.label: b.exposure for b in voci}
        diff = max((abs(prog.get(k, 0.0) - ind.get(k, 0.0)) for k in set(prog) | set(ind)),
                   default=0.0)
        (e.ok if diff < 0.005 else e.ko)(
            f"3. Ricalcolo indipendente {nome}", f"{len(prog)} voci, scarto massimo "
                                                  f"{diff:.6f} EUR")
    esclusi = [x.isin for x in res.etfs if not x.lookthrough_reliable]
    e.ok("3. Esclusioni dichiarate", "non scomposti (sintetici, ibridi, senza dati): "
                                     + (", ".join(esclusi) or "nessuno"))

    # 4. contributi (formula 100 x w x e) sulle prime voci
    tot = res.portfolio_value
    importi = {p.isin.upper(): p.amount for p in svc.portfolio.positions}
    errori = 0

    def voce_di(h, dim):
        from app.models.core import AssetType
        if dim == "paesi":
            return h.country_normalized or "Non classificato"
        if h.sector_normalized:
            return h.sector_normalized
        return ("Obbligazioni (settore non applicabile)" if h.asset_type == AssetType.BOND
                else "Non classificato")

    for dim, voci in (("paesi", res.countries[:8]), ("settori", res.sectors[:8])):
        for b in voci:
            cat = contributi_categoria(res, dim, b.label)
            if abs(sum(r.contributo_pp for r in cat.righe) - 100.0 * b.exposure / tot) > 1e-9:
                errori += 1
            for r in cat.righe:
                if classi.get(r.isin) == "misto":
                    continue
                w = importi[r.isin] / tot                          # peso nel portafoglio
                e_ic = sum(h.weight for h in svc.snapshots[r.isin].holdings
                           if h.is_security() and voce_di(h, dim) == b.label) / 100.0
                if abs(100.0 * w * e_ic - r.contributo_pp) > 1e-6:
                    errori += 1
    (e.ok if not errori else e.ko)("4. Contributi", f"prime 8 voci di paesi e settori: somma dei "
                                                    f"contributi = peso della voce; {errori} errori")

    # 5. dettaglio di ogni ETF
    from app.analytics.composizione import TipoComposizione
    problemi = []
    righe_det = []
    for isin, desc in PORTAFOGLIO:
        try:
            s = svc.scheda_etf(isin)
        except Exception as exc:                       # noqa: BLE001
            problemi.append(f"{isin}: {exc}")
            continue
        righe_det.append((isin, s.replica.etichetta if s.replica else "-",
                          s.replica.fonte if s.replica else "-",
                          s.tipo_composizione.value if s.tipo_composizione else "-",
                          s.qualita.etichetta if s.qualita else "-",
                          s.data_posizioni.isoformat() if s.data_posizioni else "-",
                          len(s.posizioni), len(s.posizioni_detenute),
                          "si" if s.indice_pubblicato is not None else "no"))
        if s.composizione_mostrata and s.tipo_composizione != TipoComposizione.TITOLI_DETENUTI:
            problemi.append(f"{isin}: composizione mostrata ma non titoli detenuti")
        if not s.composizione_mostrata and s.posizioni:
            problemi.append(f"{isin}: posizioni come esposizione senza composizione economica")
    (e.ok if not problemi else e.ko)("5. Dettaglio di ogni ETF", "; ".join(problemi) or
                                     f"{len(righe_det)} schede coerenti")

    # 6. finestra: tabelle, grafici, dettaglio asincrono, contributi da grafico
    try:
        from PySide6.QtCore import QThreadPool
        from PySide6.QtWidgets import QApplication
        from app.gui.main_window import MainWindow
        app = QApplication.instance() or QApplication([])
        win = MainWindow(svc)
        win.resize(1440, 900)
        win.show()
        win._on_analysed(res)
        app.processEvents()
        righe = [win.ctry_model.object_at(i) for i in range(win.ctry_model.rowCount())]
        somma = sum(r[2] for r in righe)
        g = win.ctry_chart
        coerente = all(abs(v - next(r[2] for r in righe if r[0] == et)) < 1e-6
                       for et, v in zip(g.etichette(), g.valori()) if not et.startswith("Altri ("))
        (e.ok if coerente and abs(somma - tot) < 0.01 else e.ko)(
            "6. Tabella e grafico Paesi", f"righe {len(righe)}, somma {somma:,.2f}; grafico "
                                           f"{'uguale' if coerente else 'DIVERSO'} dalla tabella")
        primo = svc.portfolio.positions[0].isin
        win.on_dettaglio_etf(primo)
        fine = time.time() + 30
        while time.time() < fine and (primo not in win._dettagli
                                      or win._dettagli[primo].scheda is None):
            QThreadPool.globalInstance().waitForDone(100)
            app.processEvents()
        d = win._dettagli.get(primo)
        (e.ok if d is not None and d.scheda is not None else e.ko)(
            "6. Dettaglio dalla finestra", f"{primo}: schede "
            + (", ".join(d.schede.tabText(i) for i in range(d.schede.count())) if d else "-"))
        win._clic_grafico(g, 0)
        cat = win.contributi_dialog.tabella.cat if win.contributi_dialog else None
        (e.ok if cat is not None and abs(cat.totale_pp - righe[0][1]) < 1e-9 else e.ko)(
            "6. Contributi dal grafico", f"{cat.etichetta_it if cat else '-'}: "
                                         f"{cat.totale_pp if cat else 0:.4f}% = riga della tabella")
        win._closing = True
        for dd in list(win._dettagli.values()):
            dd.close()
        win.hide()
    except Exception as exc:                           # noqa: BLE001
        e.ko("6. Finestra", f"{exc}\n{traceback.format_exc()[-800:]}")

    # 7. esportazione
    cartella = out / "verifica_export"
    try:
        esito = svc.esporta_tutto(cartella, sottocartella_datata=False)
        import csv

        from app.exporters.celle import numero_da_csv   # virgola decimale dalla 1.7.0
        with open(cartella / "CSV" / "contributions.csv", encoding="utf-8-sig") as f:
            contr = list(csv.DictReader(f, delimiter=";"))
        with open(cartella / "CSV" / "countries.csv", encoding="utf-8-sig") as f:
            paesi_csv = {r["country"]: numero_da_csv(r["portfolio_weight"])
                         for r in csv.DictReader(f, delimiter=";") if r["row_type"] != "reconciliation"}
        diff = 0.0
        for k, v in paesi_csv.items():
            s = sum(numero_da_csv(r["contribution_pp"]) for r in contr
                    if r["dimension"] == "country" and r["label"] == k)
            diff = max(diff, abs(s - v))
        (e.ok if diff < 1e-5 else e.ko)("7. Esportazione", f"Excel {Path(esito['excel']).name}, "
                                        f"{len(esito['csv'])} CSV; contributions.csv riconciliato "
                                        f"con countries.csv (scarto {diff:.2e})")
        pdf = svc.report_pdf(cartella / "report.pdf")
        e.ok("7. Report PDF", f"{pdf.name}, {pdf.stat().st_size:,} byte")
    except Exception as exc:                           # noqa: BLE001
        e.ko("7. Esportazione", f"{exc}\n{traceback.format_exc()[-800:]}")

    # 8. salvataggio e riapertura
    try:
        p = svc.save_portfolio(Path(dati) / "prova.json")
        svc2 = AppService()
        svc2.load_portfolio(p)
        a1 = [(x.isin, x.amount, x.quote) for x in svc.portfolio.positions]
        a2 = [(x.isin, x.amount, x.quote) for x in svc2.portfolio.positions]
        svc2.refresh_all(offline=True)
        svc2.aggiorna_profili(offline=True)
        res2 = svc2.analyse()
        p1 = {b.label: b.exposure for b in res.countries}
        p2 = {b.label: b.exposure for b in res2.countries}
        s1 = {b.label: b.exposure for b in res.sectors}
        s2 = {b.label: b.exposure for b in res2.sectors}
        dp = max((abs(p1.get(k, 0) - p2.get(k, 0)) for k in set(p1) | set(p2)), default=0.0)
        ds = max((abs(s1.get(k, 0) - s2.get(k, 0)) for k in set(s1) | set(s2)), default=0.0)
        inc1 = {x.isin for x in res.etfs if x.lookthrough_reliable}
        inc2 = {x.isin for x in res2.etfs if x.lookthrough_reliable}
        uguale = abs(res2.analysed_value - res.analysed_value) < 0.01 and inc1 == inc2 and \
            dp < 0.01 and ds < 0.01
        (e.ok if a1 == a2 and uguale else e.ko)(
            "8. Salvataggio e riapertura",
            f"{len(a2)} posizioni identiche; analisi offline dalla cache "
            f"{'identica' if uguale else 'DIVERSA'}: analizzato {res.analysed_value:,.2f} / "
            f"{res2.analysed_value:,.2f}; ETF scomposti uguali: {inc1 == inc2} "
            f"({sorted(inc1 ^ inc2)}); scarto massimo paesi {dp:.4f} EUR, settori {ds:.4f} EUR")
        svc2.close()
    except Exception as exc:                           # noqa: BLE001
        e.ko("8. Salvataggio e riapertura", str(exc))

    # rapporto
    righe_md = [f"# Verifica del percorso completo su dati reali",
                "", f"Eseguita il {datetime.now():%d/%m/%Y %H:%M} con "
                    f"`tools/verifica_percorso_completo.py` (versione del programma: "
                    f"{__import__('app.config', fromlist=['APP_VERSION']).APP_VERSION}), in "
                    f"{time.time() - inizio:.0f} secondi, in una cartella dati nuova (ambiente "
                    "pulito). Portafoglio di prova: ETF pubblici, 10.000 EUR ciascuno.", "",
                "## Esito dei passi", "", "| Passo | Esito | Dettaglio |", "|---|---|---|"]
    righe_md += [f"| {p} | {x} | {d.replace(chr(10), ' ').replace('|', '/')} |"
                 for p, x, d in e.passi]
    righe_md += ["", "## Acquisizione, ETF per ETF", "",
                 "| ISIN | ETF | Esito | Dati al | Righe | Somma pesi | Messaggio |",
                 "|---|---|---|---|---:|---:|---|"]
    righe_md += [f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} | "
                 f"{r[6].replace('|', '/')} |" for r in righe_acq]
    righe_md += ["", "## Dettaglio, ETF per ETF", "",
                 "| ISIN | Replica | Fonte della replica | Composizione | Qualita' | Dati al | "
                 "Righe come esposizione | Righe di patrimonio detenuto | Indice pubblicato |",
                 "|---|---|---|---|---|---|---:|---:|---|"]
    righe_md += ["| " + " | ".join(str(x) for x in r) + " |" for r in righe_det]
    falliti_tot = [p for p in e.passi if p[1] == "FALLITO"]
    righe_md += ["", f"**Passi falliti: {len(falliti_tot)}.**", ""]
    (out / "VERIFICA_PERCORSO_COMPLETO.md").write_text("\n".join(righe_md), encoding="utf-8")
    (out / "VERIFICA_PERCORSO_COMPLETO.json").write_text(
        json.dumps({"passi": e.passi, "acquisizione": righe_acq, "dettaglio": righe_det},
                   ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    svc.close()
    print(f"Rapporto: {out / 'VERIFICA_PERCORSO_COMPLETO.md'}; falliti {len(falliti_tot)}")
    return 1 if falliti_tot else 0


if __name__ == "__main__":
    sys.exit(main())
