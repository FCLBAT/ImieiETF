"""Verifica LIVE dei provider obbligatori su ETF reali.

Cosa fa: per ogni provider prende N ETF REALI **dal catalogo del provider
stesso** (piu' alcuni ISIN gia' verificati a mano come ancoraggio), esegue la
catena completa ISIN -> provider -> download -> parsing -> validazione e
scrive un report in Markdown + JSON.

NESSUN ISIN E' INVENTATO: gli ISIN provengono dagli indici che i provider
pubblicano (screener iShares, universo prodotti Amundi, fund finder SPDR,
sweep portId Vanguard) oppure dagli ISIN ancoraggio
elencati in SEEDS, tutti scaricati realmente almeno una volta.

Per le fonti che escludono i programmi (solo import manuale, per esempio
Xtrackers) l'esito buono e' il riconoscimento dell'ETF: le posizioni non si
scaricano.

Uso:
    python tools\\live_check.py                 (5 ETF per provider)
    python tools\\live_check.py --per-provider 3
    python tools\\live_check.py --only amundi,vanguard
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import traceback
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.database.store import Store                                 # noqa: E402
from app.models.core import FetchStatus                              # noqa: E402
from app.networking.http import HttpClient                           # noqa: E402
from app.providers.registry import (                                 # noqa: E402
    MANDATORY_PROVIDER_KEYS, PROVIDER_CLASSES,
)

log = logging.getLogger("live_check")

#: ISIN ancoraggio: ognuno e' stato scaricato e ispezionato realmente almeno
#: una volta durante lo sviluppo. Servono a garantire che il test tocchi un
#: prodotto noto anche se il catalogo del provider cambia.
SEEDS: dict[str, list[str]] = {
    "ishares":    ["IE00B4L5Y983"],
    "amundi":     ["LU0908500753", "IE000BI8OT95", "LU1681043599"],
    "vanguard":   ["IE00BK5BQT80"],
    "xtrackers":  ["IE00BJ0KDQ92"],
    "spdr":       ["IE000XZSV718"],
}


#: Domicili tipici dei fondi UCITS europei. Serve a NON scegliere, nei test,
#: prodotti che non sono ETF UCITS (fondi comuni britannici o australiani
#: presenti negli stessi cataloghi) e che quindi non hanno un file holdings
#: pubblicato: sarebbero falsi fallimenti.
UCITS_DOMICILES = ("ireland", "irlanda", "luxembourg", "lussemburgo", "ie", "lu",
                   "germany", "germania", "france", "francia")


#: Nomi che nei cataloghi degli emittenti indicano prodotti che NON sono ETF
#: (fondi monetari, fondi alternativi, classi istituzionali non quotate).
#: Misurato: il fund finder SPDR restituisce anche "State Street USD Liquidity
#: LVNAV Fund" e "Global Alternative Beta Fund", che non hanno un file
#: holdings giornaliero e davano falsi fallimenti.
NON_ETF_MARKERS = ("liquidity", "lvnav", "vnav", "money market", "monetario",
                   "alternative beta", "institutional shares", "unit trust")



#: Intervallo entro cui la somma dei pesi di un ETF e' credibile.
#: Il limite BASSO esiste per un motivo preciso: il 13/09/2026 un errore
#: nell'unita' dichiarata per Xtrackers ha prodotto una somma di 1,0% - e il
#: test live la riportava come "OK". Una somma cosi' lontana da 100 e' quasi
#: sempre un errore di scala da 100x, e va segnalata come anomalia.
SOMMA_MIN, SOMMA_MAX = 50.0, 130.0


def somma_plausibile(somma: float) -> bool:
    """True se la somma dei pesi e' compatibile con un fondo intero."""
    return SOMMA_MIN <= float(somma) <= SOMMA_MAX


def looks_ucits_etf(entry: dict) -> bool:
    nome = str(entry.get("name") or "").lower()
    if nome and any(m in nome for m in NON_ETF_MARKERS):
        return False
    payload = entry.get("payload") or {}
    bucket = str(payload.get("bucket") or "").lower()
    if bucket and "etf" not in bucket:
        return False
    ptype = str(payload.get("product_type") or "").upper()
    if ptype and ptype != "ETF":
        return False
    dom = str(payload.get("domicile") or "").strip().lower()
    if dom and not any(d == dom or dom.startswith(d) for d in UCITS_DOMICILES):
        return False
    isin = entry.get("isin") or ""
    # un ETF UCITS ha ISIN IE/LU/DE/FR: esclude GB/AU/US che nei cataloghi
    # compaiono come fondi comuni o classi non quotate
    return isin[:2] in {"IE", "LU", "DE", "FR", "NL", "AT", "CH"}


def diversified(entries: list[dict], n: int) -> list[str]:
    """Sceglie fino a n ISIN cercando di variare la categoria dichiarata."""
    by_cat: dict[str, list[str]] = {}
    for e in entries:
        payload = e.get("payload") or {}
        cat = str(payload.get("category")
                  or payload.get("assetClass")
                  or payload.get("asset_class")
                  or payload.get("bucket") or "?")
        by_cat.setdefault(cat, []).append(e["isin"])
    picked: list[str] = []
    cats = sorted(by_cat)
    i = 0
    while len(picked) < n and cats:
        cat = cats[i % len(cats)]
        bucket = by_cat.get(cat) or []
        if bucket:
            picked.append(bucket.pop(0))
        else:
            cats.remove(cat)
            continue
        i += 1
    return picked


def candidates_for(prov, store, n: int) -> list[str]:
    out: list[str] = list(SEEDS.get(prov.key, []))
    ensure = getattr(prov, "_ensure_index", None)
    if callable(ensure):
        try:
            ensure()
        except Exception as exc:
            log.warning("[%s] indice non costruito: %s", prov.key, exc)
    try:
        entries = store.provider_index_isins(prov.key)
    except Exception:
        entries = []
    usable = [e for e in entries if looks_ucits_etf(e)]
    if not usable:
        usable = entries
    for isin in diversified(usable, n * 4):
        if isin not in out:
            out.append(isin)
        if len(out) >= n:
            break
    return out[:max(n, len(SEEDS.get(prov.key, [])))]


def check_one(prov, isin: str) -> dict:
    rec: dict = {"provider": prov.key, "isin": isin}
    t0 = time.time()
    try:
        meta = prov.resolve_etf(isin)
        if meta is None:
            rec.update(esito="NON_RICONOSCIUTO", note="il provider non rivendica l'ISIN")
            return rec
        rec["nome"] = meta.name
        rec["replica"] = meta.replication.value
        if getattr(prov, "solo_import_manuale", False):
            # ETF riconosciuto; le posizioni non si scaricano per scelta della
            # fonte (robots.txt): non e' un guasto del programma.
            rec.update(esito="SOLO_IMPORT_MANUALE",
                       note="ETF riconosciuto; la fonte esclude i programmi: "
                            "posizioni solo con l'import manuale")
            rec["secondi"] = round(time.time() - t0, 2)
            return rec
        snap = prov.get_holdings(meta)
        rec["stato"] = snap.status.value
        rec["fonte"] = snap.source_url
        rec["metodo"] = snap.method
        rec["n_holdings"] = snap.n_holdings
        rec["somma_pesi"] = round(snap.sum_weights, 4)
        rec["data_holdings"] = snap.holdings_date.isoformat() if snap.holdings_date else None
        rec["paniere"] = snap.basket_kind.value
        rec["warning"] = snap.warnings[:4]
        if snap.holdings:
            rec["con_isin_titolo"] = sum(1 for h in snap.holdings if h.security_isin)
            rec["con_paese"] = sum(1 for h in snap.holdings if h.country_normalized)
            rec["con_settore"] = sum(1 for h in snap.holdings if h.sector_normalized)
            rec["esempio"] = snap.holdings[0].name[:40]
        ok = (snap.status == FetchStatus.OK and snap.n_holdings > 0
              and somma_plausibile(snap.sum_weights))
        rec["esito"] = "OK" if ok else "ANOMALIA"
        if snap.status == FetchStatus.OK and snap.n_holdings > 0 and not ok:
            rec["note"] = (
                f"Somma dei pesi implausibile ({snap.sum_weights:.4f}%): "
                f"probabile errore di scala - frazioni lette come percentuali "
                f"o viceversa. Il dato NON va usato finche' non e' chiarito.")
        if snap.status == FetchStatus.FAILED:
            msg = (snap.message or "")
            # Un blocco anti-bot non e' un difetto del programma: e' una
            # scelta della fonte. Va distinto, non nascosto fra i fallimenti.
            rec["esito"] = ("BLOCCATO_ANTIBOT" if "anti-bot" in msg.lower()
                            else "FALLITO")
            rec["note"] = msg[:200]
    except Exception as exc:
        testo = f"{type(exc).__name__}: {exc}"
        # Il challenge anti-bot puo' arrivare anche come eccezione, se scatta
        # gia' in fase di risoluzione dell'ISIN: va classificato allo stesso
        # modo, altrimenti sembra un difetto del programma.
        if "antibot" in type(exc).__name__.lower() or "anti-bot" in testo.lower():
            rec["esito"] = "BLOCCATO_ANTIBOT"
        else:
            rec["esito"] = "ECCEZIONE"
            rec["traceback"] = traceback.format_exc()[-800:]
        rec["note"] = testo[:220]
    rec["secondi"] = round(time.time() - t0, 2)
    return rec


def esiti_buoni_per_provider(results: list[dict]) -> dict[str, int]:
    """Quanti ETF hanno l'esito buono, provider per provider.

    Per una fonte "solo import manuale" l'esito buono e' il riconoscimento
    dell'ETF: se si rompe quello, resta un release blocker.
    """
    manuali = {c.key for c in PROVIDER_CLASSES if getattr(c, "solo_import_manuale", False)}
    per_prov_ok: dict[str, int] = {}
    for r in results:
        per_prov_ok.setdefault(r["provider"], 0)
        buono = "SOLO_IMPORT_MANUALE" if r["provider"] in manuali else "OK"
        if r.get("esito") == buono:
            per_prov_ok[r["provider"]] += 1
    return per_prov_ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-provider", type=int, default=5)
    ap.add_argument("--only", default=None, help="elenco di chiavi separate da virgola")
    ap.add_argument("--out", default=str(ROOT / "docs" / "LIVE_TEST_REPORT.md"))
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    wanted = (set(args.only.split(",")) if args.only
              else set(MANDATORY_PROVIDER_KEYS))
    store = Store()
    http = HttpClient()
    results: list[dict] = []

    for cls in PROVIDER_CLASSES:
        if cls.key not in wanted:
            continue
        prov = cls(http, store)
        print(f"\n=== {cls.display_name} ({cls.key}) ===", flush=True)
        try:
            cands = candidates_for(prov, store, args.per_provider)
        except Exception as exc:
            print(f"  impossibile elencare i candidati: {exc}")
            cands = list(SEEDS.get(cls.key, []))
        if not cands:
            results.append({"provider": cls.key, "isin": None,
                            "esito": "NESSUN_CANDIDATO"})
            continue
        for isin in cands:
            rec = check_one(prov, isin)
            results.append(rec)
            print(f"  {isin}  {rec.get('esito'):<15} "
                  f"holdings={rec.get('n_holdings','-'):<6} "
                  f"somma={rec.get('somma_pesi','-'):<10} "
                  f"data={rec.get('data_holdings','-')}", flush=True)

    out_md = Path(args.out)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_json = out_md.with_suffix(".json")
    out_json.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    out_md.write_text(render_report(results), encoding="utf-8")
    print(f"\nReport scritto in:\n  {out_md}\n  {out_json}")

    per_prov_ok = esiti_buoni_per_provider(results)
    print("\nETF con esito buono per provider (fonti solo manuali: ETF riconosciuti):")
    for k in MANDATORY_PROVIDER_KEYS:
        print(f"  {k:<12} {per_prov_ok.get(k, 0)}")
    antibot = {r["provider"] for r in results if r.get("esito") == "BLOCCATO_ANTIBOT"}
    blocking = [k for k in MANDATORY_PROVIDER_KEYS
                if per_prov_ok.get(k, 0) == 0 and k not in antibot]
    if antibot:
        print("\nFonti che bloccano i client automatici (limite della fonte, "
              "non del programma):", ", ".join(sorted(antibot)))
    if blocking:
        print("\nRELEASE BLOCKER - provider obbligatori senza alcun ETF funzionante:",
              ", ".join(blocking))
    store.close()
    http.close()
    return 1 if blocking else 0


def render_report(results: list[dict]) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "# Report dei test LIVE sui provider",
        "",
        f"Eseguito il {now}. Ogni riga e' una richiesta reale alla fonte ufficiale.",
        "Gli ISIN provengono dai cataloghi pubblicati dai provider stessi o dagli",
        "ISIN ancoraggio gia' verificati: nessuno e' stato inventato.",
        "",
        "| Provider | ISIN | Esito | Holdings | Somma pesi % | Data dati | "
        "con ISIN | con paese | con settore | s |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r.get('provider','')} | {r.get('isin') or '-'} | {r.get('esito','')} | "
            f"{r.get('n_holdings','-')} | {r.get('somma_pesi','-')} | "
            f"{r.get('data_holdings') or '-'} | {r.get('con_isin_titolo','-')} | "
            f"{r.get('con_paese','-')} | {r.get('con_settore','-')} | "
            f"{r.get('secondi','-')} |")
    lines += ["", "## Dettaglio anomalie ed errori", ""]
    # il riconoscimento di un ETF di una fonte solo manuale non e' un'anomalia
    bad = [r for r in results if r.get("esito") not in {"OK", "SOLO_IMPORT_MANUALE"}]
    if not bad:
        lines.append("Nessuna anomalia.")
    for r in bad:
        lines.append(f"### {r.get('provider')} / {r.get('isin')} - {r.get('esito')}")
        if r.get("note"):
            lines.append(f"- {r['note']}")
        for w in r.get("warning") or []:
            lines.append(f"- warning: {w}")
        lines.append("")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
