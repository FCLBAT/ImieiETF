"""Quanto ci mette con il portafoglio massimo dichiarato (~20 ETF).

Il brief parla di "fino a circa 20 ETF": e' un limite dichiarato, quindi va
misurato, non supposto. Questo strumento carica 20 ETF reali di sei emittenti
diversi, misura separatamente il tempo di aggiornamento (rete + parsing) e
quello dell'analisi (look-through e aggregazione), e scrive i numeri in
docs/PRESTAZIONI.md.

Nota sul rispetto delle fonti: si usa la cache quando il dato e' ancora fresco,
esattamente come fa il programma quando lo usa una persona. Non c'e' alcun
download forzato.
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Dalla 1.5.0 ogni analisi salva la "fotografia" del giorno per la scheda
# Variazioni: questo strumento usa quindi una cartella dati SUA, mai quella di chi
# usa il programma (altrimenti il portafoglio di prova finirebbe nelle sue Variazioni).
if not os.environ.get("ETFPA_DATA_DIR"):
    import tempfile
    os.environ["ETFPA_DATA_DIR"] = str(Path(tempfile.gettempdir()) / "etfpa_misura_20_etf")

from app.config import APP_NAME, APP_VERSION      # noqa: E402
from app.service import AppService                # noqa: E402

#: 20 ETF reali, sei emittenti. Importi diversi per rendere visibile qualunque
#: errore di attribuzione.
PORTAFOGLIO = [
    ("IE00B4L5Y983", 25_000.0), ("IE000JJPY166",  4_000.0),
    ("DE000A0H0728",  3_000.0), ("DE0005933923",  3_500.0),
    ("DE0002635299",  2_500.0),
    ("IE000BI8OT95", 12_500.0), ("LU0908500753",  6_000.0),
    ("DE000ETF7011",  1_500.0), ("DE000ETF7029",  1_500.0),
    ("IE00BK5BQT80", 18_000.0), ("IE00B42WWV65",  5_000.0),
    ("IE00BMVB5K07",  2_000.0), ("IE00B3RBWM25",  4_500.0),
    ("IE0002H3JQ66",  9_000.0), ("IE000XZSV718",  7_000.0),
    ("IE0002LI4M98",  2_000.0), ("IE0002OP0LA0",  3_000.0),
    ("IE00BD4TXV59",  7_500.0), ("IE0003B4BV34",  2_500.0),
    ("IE00BJ0KDQ92",  5_000.0),
]


def main() -> int:
    svc = AppService()
    for isin, importo in PORTAFOGLIO:
        svc.add_position(isin, importo)

    print(f"Portafoglio di prova: {len(PORTAFOGLIO)} ETF, "
          f"{sum(a for _, a in PORTAFOGLIO):,.0f} EUR")

    t0 = time.perf_counter()
    svc.refresh_all(progress=lambda i, n, isin, msg: None)
    t_refresh = time.perf_counter() - t0

    t0 = time.perf_counter()
    res = svc.analyse()
    t_analisi = time.perf_counter() - t0

    import tempfile
    with tempfile.TemporaryDirectory() as out_dir:     # nessun file di prova lasciato in docs
        t0 = time.perf_counter()
        svc.export_excel(Path(out_dir) / "portafoglio20.xlsx")
        t_export = time.perf_counter() - t0

    righe_totali = sum(s.n_holdings for s in svc.snapshots.values())
    falliti = [e.isin for e in res.etfs if not e.lookthrough_reliable]

    print(f"  aggiornamento : {t_refresh:6.2f} s")
    print(f"  analisi       : {t_analisi:6.2f} s")
    print(f"  export Excel  : {t_export:6.2f} s")
    print(f"  righe lette   : {righe_totali}")
    print(f"  societa'      : {res.n_companies}")

    doc = ROOT / "docs" / "PRESTAZIONI.md"
    doc.write_text("\n".join([
        f"# Prestazioni misurate — {APP_NAME} {APP_VERSION}",
        "",
        f"- **Data della misura:** {datetime.now():%d/%m/%Y %H:%M}",
        "- **Come è stata fatta:** `tools/misura_20_etf.py`, portafoglio di "
        f"**{len(PORTAFOGLIO)} ETF reali** di sei emittenti diversi per "
        f"{sum(a for _, a in PORTAFOGLIO):,.0f} €, su un PC Windows.",
        "",
        "Il brief parla di *«fino a circa 20 ETF»*: questo documento esiste per dire",
        "cosa succede davvero a quel limite, invece di lasciarlo supposto.",
        "",
        "| Fase | Tempo |",
        "|---|---:|",
        f"| Aggiornamento dei 20 ETF (rete + parsing, cache dove il dato è fresco) "
        f"| **{t_refresh:.2f} s** |",
        f"| Analisi look-through e aggregazione | **{t_analisi:.2f} s** |",
        f"| Export Excel completo | **{t_export:.2f} s** |",
        "",
        "| Quantità | Valore |",
        "|---|---:|",
        f"| Righe di holdings lette in totale | **{righe_totali:,}** |",
        f"| Società distinte dopo l'aggregazione | **{res.n_companies:,}** |",
        f"| Titoli distinti | **{len(res.securities):,}** |",
        f"| Paesi | {len(res.countries)} |",
        f"| Settori | {len(res.sectors)} |",
        f"| Capitale analizzato | {res.analysed_value:,.2f} € su "
        f"{res.portfolio_value:,.2f} € |",
        "",
        ("Tutti i 20 ETF hanno prodotto un look-through utilizzabile."
         if not falliti else
         "ETF esclusi dalle aggregazioni in questa misura (motivo dichiarato "
         "nella scheda Fonti dati): " + ", ".join(falliti) + "."),
        "",
    ]) + "\n", encoding="utf-8")
    print(f"\nRapporto scritto in {doc}")
    svc.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
