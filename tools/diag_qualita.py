"""Caccia agli stessi difetti su piu' ETF, tutti gli emittenti.

Per ogni ETF elencato scarica il file ufficiale e misura le tre cose che il
16/09/2026 hanno prodotto numeri sbagliati su Vanguard:

  1. righe con TIPO IGNOTO  -> un future su indice o una valuta trattati come
     azioni finiscono fra le aziende e nel paese dell'exchange;
  2. peso SENZA SETTORE     -> etichette che la tabella di normalizzazione non
     riconosce (il caso ICB di Vanguard: 40% del fondo);
  3. peso SENZA PAESE.

Stampa le etichette grezze non riconosciute, con il peso che rappresentano:
sono l'elenco di lavoro per la correzione. Nessuna euristica, nessuna stima.

Uso:  python tools/diag_qualita.py [ISIN1 ISIN2 ...]
      senza ISIN usa gli ETF del portafoglio dimostrativo
      (tools/portafoglio_dimostrativo.json), mai un portafoglio vero.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import NOME_PROGRAMMA, build_label  # noqa: E402
from app.service import AppService                  # noqa: E402

#: gli ETF provati quando non se ne indicano: quelli del portafoglio dimostrativo
#: (ETF molto diffusi di più emittenti, pubblici per scelta)
DIMOSTRATIVO = ROOT / "tools" / "portafoglio_dimostrativo.json"


def isin_predefiniti() -> list[str]:
    dati = json.loads(DIMOSTRATIVO.read_text(encoding="utf-8"))
    return [str(p["isin"]).strip().upper() for p in dati["positions"]]


def main(argv: list[str]) -> int:
    isins = [a.strip().upper() for a in argv if a.strip()] or isin_predefiniti()
    svc = AppService()
    for i in isins:
        svc.add_position(i, 1000.0)
    print(f"{NOME_PROGRAMMA} {build_label()}")
    print(f"Diagnosi qualita' su {len(isins)} ETF\n")
    svc.refresh_all(force=True,
                    progress=lambda n, tot, isin, msg: None)

    settori_ko: dict[str, float] = defaultdict(float)
    paesi_ko: dict[str, float] = defaultdict(float)
    tipi_ko: dict[str, float] = defaultdict(float)

    print(f"{'ISIN':<14}{'provider':<12}{'righe':>6}{'somma':>9}"
          f"{'no settore':>11}{'no paese':>10}{'tipo ignoto':>12}  data")
    print("-" * 92)
    for isin in isins:
        snap = svc.snapshots.get(isin)
        rep = svc.reports.get(isin)
        if snap is None or snap.n_holdings == 0:
            print(f"{isin:<14}{'-':<12}{'-':>6}{'-':>9}{'-':>11}{'-':>10}{'-':>12}  "
                  f"NESSUN DATO: {(rep.message if rep else '')[:40]}")
            continue
        titoli = [h for h in snap.holdings if h.is_security()]
        tot = sum(h.weight for h in titoli) or 1.0
        ko_s = sum(h.weight for h in titoli if not h.sector_normalized)
        ko_c = sum(h.weight for h in titoli if not h.country_normalized)
        ignoti = [h for h in snap.holdings
                  if h.asset_type.value == "unknown"]
        ko_t = sum(h.weight for h in ignoti)
        print(f"{isin:<14}{(rep.provider or '')[:11]:<12}{snap.n_holdings:>6}"
              f"{snap.sum_weights:>8.2f}%{100*ko_s/tot:>10.2f}%{100*ko_c/tot:>9.2f}%"
              f"{ko_t:>11.2f}%  {snap.holdings_date or '-'}")
        for h in titoli:
            if not h.sector_normalized:
                settori_ko[f"{rep.provider} | {h.sector_raw!r}"] += h.weight
            if not h.country_normalized:
                paesi_ko[f"{rep.provider} | {h.country_raw!r}"] += h.weight
        for h in ignoti:
            tipi_ko[f"{rep.provider} | {h.name[:34]!r}"] += h.weight

    def blocco(titolo: str, d: dict[str, float], n: int = 30) -> None:
        print(f"\n== {titolo}: {len(d)} valori ==")
        for k, v in sorted(d.items(), key=lambda kv: -kv[1])[:n]:
            print(f"  {v:7.3f}%  {k}")

    blocco("ETICHETTE DI SETTORE NON RICONOSCIUTE", settori_ko)
    blocco("ETICHETTE DI PAESE NON RICONOSCIUTE", paesi_ko)
    blocco("RIGHE CON TIPO IGNOTO (candidate a essere future/valute)", tipi_ko, 40)
    svc.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
