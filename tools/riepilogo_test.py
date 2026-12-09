"""Resoconto dei test automatici da un file JUnit di pytest.

Uso:
    .venv\\Scripts\\python.exe -m pytest tests/unit --junitxml=risultati.xml
    .venv\\Scripts\\python.exe tools\\riepilogo_test.py risultati.xml docs\\RISULTATI_TEST.md
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RADICE))

from app.config import APP_VERSION, NOME_PROGRAMMA   # noqa: E402

DESCRIZIONI = {
    "test_versione_1_6_0": "1.6.0: contributi (caso 40/25-60/10), riconciliazione al 100%, "
                           "sovrapposizione, concentrazione, replica dichiarata, natura e qualita' "
                           "dei dati, leva, catalogo SPDR, scheda ETF, confronto, completamento "
                           "indipendente dall'ordine, file di sola liquidita', file SPDR in seconda "
                           "forma (materie prime a swap, CLO), HSBC (classe senza file, fondo "
                           "monetario), riga oltre il 100%, ETC fuori perimetro",
    "test_gui_1_6_0": "1.6.0 con la finestra vera: clic sul nome, doppio clic senza duplicati, "
                      "Invio, ordinamento e filtri, risposte in ritardo scartate, errori visibili, "
                      "contributi da tabella e grafico, grafici uguali alle tabelle, tastiera, "
                      "valori negativi, concentrazione e sovrapposizioni, confronto, catalogo, "
                      "aggiornamento fallito che conserva i dati",
    "test_rimozione_e_etp": "1.6.0, dopo la segnalazione del 22/11/2026: Rimuovi e Rimuovi tutti "
                            "funzionano durante un aggiornamento (finestra vera), l'aggiornamento "
                            "ignora gli ETF tolti, un ETC/ETN/ETP e' riconosciuto senza download "
                            "e conteggiato fra i non scomponibili",
    "test_schede_scorrevoli": "1.6.0, dopo la segnalazione del 22/11/2026: ogni scheda scorre con "
                              "la rotella, grafici con tutte le barre, tabelle non schiacciate, "
                              "Espandi/Riduci schede (finestra vera)",
    "test_guida_completa": "la guida corrisponde al programma (pulsanti, tasti, schede, colonne, "
                           "avvisi, fogli Excel, file CSV, immagini, rimandi fra capitoli)",
}


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    xml, out = Path(argv[0]), Path(argv[1])
    radice = ET.parse(xml).getroot()
    suite = radice if radice.tag == "testsuite" else radice.find("testsuite")
    per_file = defaultdict(Counter)
    falliti = []
    for tc in radice.iter("testcase"):
        parti = tc.get("classname", "").split(".")
        file = next((p for p in parti if p.startswith("test_")), parti[-1] or "?")
        esito = "superato"
        if tc.find("failure") is not None or tc.find("error") is not None:
            esito = "fallito"
            el = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
            falliti.append((tc.get("classname"), tc.get("name"), (el.get("message") or "")[:300]))
        elif tc.find("skipped") is not None:
            esito = "saltato"
        per_file[file][esito] += 1
    tot = Counter()
    for c in per_file.values():
        tot.update(c)
    righe = ["# Risultati dei test automatici", "",
             f"Eseguiti il {datetime.now():%d/%m/%Y %H:%M} su {NOME_PROGRAMMA} {APP_VERSION} "
             "con `python -m pytest tests/unit` "
             "(Windows, Python 3.12, versioni fissate in requirements-versioni.txt), in "
             f"{float(suite.get('time', 0)):.0f} secondi, con una cartella dati temporanea "
             "(ETFPA_DATA_DIR) e senza rete: i test usano file reali degli emittenti salvati in "
             "tests/fixtures, non le fonti online.", "",
             f"**Totale: {sum(tot.values())} test - superati {tot['superato']}, falliti "
             f"{tot['fallito']}, saltati {tot['saltato']}** ({suite.get('tests')} casi contando i "
             "sotto-casi di unittest, che pytest conta a parte).", "",
             "| File di test | Superati | Falliti | Saltati | Che cosa verifica (file nuovi o cambiati) |",
             "|---|---:|---:|---:|---|"]
    for f in sorted(per_file):
        c = per_file[f]
        righe.append(f"| {f} | {c['superato']} | {c['fallito']} | {c['saltato']} | "
                     f"{DESCRIZIONI.get(f, '')} |")
    righe += ["", "## Test falliti", ""]
    righe += [f"- {a}.{b}: {m}" for a, b, m in falliti] or ["- nessuno"]
    righe.append("")
    out.write_text("\n".join(righe), encoding="utf-8", newline="\n")
    print(f"{sum(tot.values())} test, falliti {tot['fallito']} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
