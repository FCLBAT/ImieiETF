"""Diagnostica: quali valori mette Vanguard in securityType e nei settori ICB.

Serve a scrivere regole basate su cio' che la fonte dichiara davvero, non su
supposizioni: stampa i valori distinti con il peso che rappresentano.
"""
from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.networking.http import HttpClient          # noqa: E402
from app.database.store import Store                # noqa: E402
from app.providers.vanguard import HOLDINGS_QUERY, VanguardProvider   # noqa: E402


def main(argv: list[str]) -> int:
    isin = (argv[0] if argv else "IE00BK5BQY34").strip().upper()
    store = Store()
    prov = VanguardProvider(HttpClient(), store)
    meta = prov.resolve_etf(isin)
    if meta is None or not meta.provider_key:
        print(f"portId non risolto per {isin}")
        return 1
    print(f"{isin} -> portId {meta.provider_key} ({meta.name})")

    items, last = [], None
    for _ in range(40):
        data = prov._gql(HOLDINGS_QUERY, {"portIds": [str(meta.provider_key)],
                                          "securityTypes": None, "lastItemKey": last})
        blk = ((data.get("borHoldings") or [{}])[0].get("holdings") or {})
        items += blk.get("items") or []
        last = blk.get("lastItemKey")
        if not last:
            break
    prof = ((data.get("funds") or [{}])[0].get("profile") or {})
    print(f"righe: {len(items)}   primarySectorEquityClassification="
          f"{prof.get('primarySectorEquityClassification')!r}")

    tipi = Counter(); esempi = defaultdict(list)
    for it in items:
        t = it.get("securityType")
        w = float(it.get("marketValuePercentage") or 0)
        tipi[repr(t)] += w
        if len(esempi[repr(t)]) < 3:
            esempi[repr(t)].append(
                (it.get("securityLongDescription") or "")[:34])
    print("\n== securityType (peso totale) ==")
    for k, v in tipi.most_common():
        print(f"  {k:<26s} {v:8.4f}%   es: {', '.join(esempi[k])}")

    gics = Counter(); icb = Counter(); vuoti = []
    for it in items:
        w = float(it.get("marketValuePercentage") or 0)
        g = it.get("gicsSectorDescription"); i = it.get("icbSectorDescription")
        gics[repr(g)] += w; icb[repr(i)] += w
        if not (g or i):
            vuoti.append(((it.get("securityLongDescription") or "")[:34], w))
    print(f"\n== gicsSectorDescription: {len(gics)} valori distinti ==")
    for k, v in gics.most_common(6):
        print(f"  {k:<46s} {v:8.4f}%")
    print(f"\n== icbSectorDescription: {len(icb)} valori distinti ==")
    for k, v in icb.most_common(40):
        print(f"  {k:<46s} {v:8.4f}%")
    if vuoti:
        print(f"\n== righe senza alcun settore: {len(vuoti)} ==")
        for n, w in vuoti[:10]:
            print(f"  {n:<36s} {w:7.4f}%")
    # payload grezzo salvato: serve a costruire fixture con valori VERI,
    # non ricostruiti a mano.
    import json
    dest = ROOT / "docs" / f"_raw_vanguard_{isin}.json"
    dest.write_text(json.dumps({"profile": prof, "items": items}, indent=1),
                    encoding="utf-8")
    print(f"\npayload grezzo salvato in {dest} ({dest.stat().st_size:,} byte)")
    prov.http.close(); store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
