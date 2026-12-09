"""Verifica automatica delle posizioni sull'intero catalogo (rete).

Per ogni classe dell'inventario (INVENTARIO_ETF.csv) scarica le posizioni dalla
fonte ufficiale con gli stessi provider del programma e registra, prodotto per
prodotto, quali controlli sono stati eseguiti e con che esito:

  identita'      la risposta appartiene al prodotto richiesto (i provider
                 rifiutano un file di un altro fondo; qui lo si conferma con
                 la validazione del programma)
  replica        metodo dichiarato nell'inventario (con la sua fonte) e natura
                 del file che ne risulta (titoli detenuti, paniere sostitutivo...)
  natura         il tipo di composizione e' coerente con la replica: un ETF
                 dichiarato sintetico non deve risultare "titoli detenuti"
  data           data delle posizioni dichiarata dalla fonte ed eta' in giorni
  parsing        righe lette, nomi presenti, pesi numerici finiti
  percentuali    somma dei pesi, peso massimo, righe con peso negativo, righe
                 doppie con lo stesso ISIN, copertura di paese e settore
  calcolo        un portafoglio fatto del solo ETF, analizzato dal motore del
                 programma: voci + righe di riconciliazione = 100%

Esiti: OK, OK con avvisi, ANOMALIA (da approfondire), NON SCARICATO (con il
motivo), NON ESEGUITO (Xtrackers: i file dei costituenti sono esclusi dal
robots.txt di DWS e non vengono scaricati in serie).

Uso:
    .venv\\Scripts\\python.exe tools\\verifica_catalogo.py --inventario docs\\INVENTARIO_ETF.csv
        --emittente "Amundi ETF" --out docs\\verifica [--max 50] [--replica sintetica]

I file raw NON vengono salvati (SETTINGS.keep_raw_files = False) e nessuna
posizione entra nel database: e' una verifica, non un aggiornamento.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from collections import Counter
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

COLONNE = ("emittente", "isin", "nome", "replica_inventario", "fonte_replica", "esito",
           "quando", "righe", "somma_pesi", "peso_max", "righe_negative", "isin_doppi",
           "data_posizioni", "eta_giorni", "tipo_composizione", "copertura_paese",
           "copertura_settore", "riconciliazione", "secondi", "controlli", "dettaglio")


def _replica(testo: str):
    from app.models.core import ReplicationMethod
    t = (testo or "").lower()
    if t.startswith("sintetica"):
        return ReplicationMethod.SYNTHETIC
    if t.startswith("ibrida"):
        return ReplicationMethod.HYBRID
    if t.startswith("fisica"):
        return ReplicationMethod.PHYSICAL
    return ReplicationMethod.UNKNOWN


def verifica_una(prov, voce: dict, oggi: date) -> dict:
    from app.analytics.aggregation import analyse
    from app.analytics.composizione import DESCRIZIONI, tipo_composizione
    from app.analytics.contributi import righe_riconciliazione
    from app.data_quality.validation import classify_basket, validate_snapshot
    from app.models.core import (
        BasketKind, FetchStatus, Portfolio, PortfolioPosition, ReplicationMethod,
    )
    isin = voce["isin"]
    esito = {k: "" for k in COLONNE}
    esito.update(emittente=voce["emittente"], isin=isin, nome=voce.get("nome", ""),
                 replica_inventario=voce.get("replica", ""),
                 fonte_replica=voce.get("fonte_replica", ""),
                 quando=datetime.now().isoformat(timespec="seconds"))
    controlli = []
    avvisi = []
    t0 = time.time()
    try:
        meta = prov.resolve_etf(isin)
    except Exception as exc:                           # noqa: BLE001
        meta = None
        avvisi.append(f"identificazione fallita: {type(exc).__name__}: {exc}")
    if meta is None:
        esito.update(esito="NON SCARICATO", secondi=f"{time.time() - t0:.1f}",
                     dettaglio="; ".join(avvisi) or "il provider non riconosce l'ISIN")
        return esito
    dichiarata = _replica(voce.get("replica", ""))
    if meta.replication == ReplicationMethod.UNKNOWN and dichiarata != ReplicationMethod.UNKNOWN:
        meta.replication = dichiarata
    snap = prov.get_holdings(meta)
    esito["secondi"] = f"{time.time() - t0:.1f}"
    if snap.status == FetchStatus.FAILED or not snap.n_holdings:
        esito.update(esito="NON SCARICATO", dettaglio=(snap.message or "nessuna riga")[:400])
        return esito
    # identita' e parsing
    vr = validate_snapshot(snap, today=oggi, expected_isin=isin)
    controlli.append("identita'")
    controlli.append("parsing")
    if vr.errors:
        avvisi += vr.errors
    # replica e natura del file (come fa il programma con la replica dichiarata)
    if snap.replication == ReplicationMethod.UNKNOWN and dichiarata != ReplicationMethod.UNKNOWN:
        snap.basket_kind, _n = classify_basket(snap, dichiarata, benchmark_hint=meta.name)
        snap.replication = dichiarata
    tipo = tipo_composizione(snap.basket_kind)
    controlli.append("replica")
    controlli.append("natura")
    if dichiarata in (ReplicationMethod.SYNTHETIC, ReplicationMethod.HYBRID) and \
            snap.basket_kind == BasketKind.PORTFOLIO:
        avvisi.append("ANOMALIA: replica non fisica dichiarata ma file trattato come portafoglio")
    if dichiarata == ReplicationMethod.PHYSICAL and snap.basket_kind != BasketKind.PORTFOLIO:
        avvisi.append(f"replica fisica dichiarata ma file classificato «{snap.basket_kind.value}»")
    # data
    controlli.append("data")
    eta = (oggi - snap.holdings_date).days if snap.holdings_date else None
    if snap.holdings_date is None:
        avvisi.append("data delle posizioni non dichiarata")
    # percentuali
    controlli.append("percentuali")
    pesi = [h.weight for h in snap.holdings]
    somma = sum(pesi)
    negativi = sum(1 for p in pesi if p < 0)
    conta = Counter(h.security_isin for h in snap.holdings if h.security_isin)
    doppi = sum(1 for n in conta.values() if n > 1)
    titoli = [h for h in snap.holdings if h.is_security()]
    w_tit = sum(h.weight for h in titoli) or 0.0
    cop_p = 100.0 * sum(h.weight for h in titoli if h.country_normalized) / w_tit if w_tit else 0.0
    cop_s = 100.0 * sum(h.weight for h in titoli if h.sector_normalized) / w_tit if w_tit else 0.0
    # calcolo: portafoglio del solo ETF -> voci + righe speciali = 100%
    controlli.append("calcolo")
    res = analyse(Portfolio([PortfolioPosition(isin, 10_000.0)]), {isin: snap}, today=oggi,
                  dichiarate={isin: meta.asset_class})
    tot = sum(b.exposure for b in res.countries) + sum(v for _e, v in righe_riconciliazione(res))
    ricon = 100.0 * tot / 10_000.0
    if abs(ricon - 100.0) > 1e-6:
        avvisi.append(f"ANOMALIA: riconciliazione {ricon:.6f}%")
    if not 97.0 <= somma <= 103.0 and tipo.value == "titoli_detenuti":
        avvisi.append(f"somma dei pesi {somma:.2f}%")
    esito.update(
        righe=str(snap.n_holdings), somma_pesi=f"{somma:.4f}", peso_max=f"{max(pesi):.4f}",
        righe_negative=str(negativi), isin_doppi=str(doppi),
        data_posizioni=snap.holdings_date.isoformat() if snap.holdings_date else "",
        eta_giorni="" if eta is None else str(eta),
        tipo_composizione=DESCRIZIONI[tipo].etichetta,
        copertura_paese=f"{cop_p:.2f}", copertura_settore=f"{cop_s:.2f}",
        riconciliazione=f"{ricon:.6f}", controlli=", ".join(controlli),
        dettaglio="; ".join(avvisi + list(vr.warnings))[:600])
    if any(a.startswith("ANOMALIA") for a in avvisi) or vr.errors:
        esito["esito"] = "ANOMALIA"
    elif avvisi or vr.warnings:
        esito["esito"] = "OK con avvisi"
    else:
        esito["esito"] = "OK"
    return esito


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inventario", required=True)
    ap.add_argument("--emittente", required=True, help="nome come nel CSV (es. 'Amundi ETF')")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max", type=int, default=0)
    ap.add_argument("--replica", default="", help="sintetica, ibrida, fisica (facoltativo)")
    a = ap.parse_args(argv)
    from app.config import SETTINGS
    from app.database.store import Store
    from app.networking.http import HttpClient
    from app.providers.registry import build_providers
    from app.service import setup_logging
    setup_logging()
    SETTINGS.keep_raw_files = False
    with open(a.inventario, encoding="utf-8-sig") as f:
        voci = [r for r in csv.DictReader(f, delimiter=";") if r["emittente"] == a.emittente
                and not r["stato"].startswith(("non più", "non piu'"))]
    if a.replica:
        voci = [v for v in voci if v["replica"].lower().startswith(a.replica.lower())]
    if a.max:
        voci = voci[:a.max]
    store = Store()
    http = HttpClient()
    prov = next(p for p in build_providers(http, store) if p.display_name == a.emittente)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    nome_file = out / ("VERIFICA_" + "".join(ch if ch.isalnum() else "_" for ch in a.emittente)
                       + ".csv")
    oggi = date.today()
    fatti = set()
    if nome_file.exists():                             # ripresa dopo un'interruzione
        with open(nome_file, encoding="utf-8-sig") as f:
            fatti = {r["isin"] for r in csv.DictReader(f, delimiter=";")}
    nuovo = not nome_file.exists()
    with open(nome_file, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLONNE, delimiter=";")
        if nuovo:
            w.writeheader()
        for i, v in enumerate(voci, start=1):
            if v["isin"] in fatti:
                continue
            if prov.key == "xtrackers":
                e = {k: "" for k in COLONNE}
                e.update(emittente=v["emittente"], isin=v["isin"], nome=v["nome"],
                         replica_inventario=v["replica"], fonte_replica=v["fonte_replica"],
                         esito="NON ESEGUITO",
                         quando=datetime.now().isoformat(timespec="seconds"),
                         controlli="identita', replica (scheda DWS nell'inventario)",
                         dettaglio="Costituenti esclusi dal robots.txt di DWS (/etfdata/): "
                                   "scaricati solo per gli ETF in portafoglio, mai in serie.")
            else:
                try:
                    e = verifica_una(prov, v, oggi)
                except Exception as exc:               # noqa: BLE001
                    e = {k: "" for k in COLONNE}
                    e.update(emittente=v["emittente"], isin=v["isin"], nome=v["nome"],
                             replica_inventario=v["replica"], esito="NON SCARICATO",
                             quando=datetime.now().isoformat(timespec="seconds"),
                             dettaglio=f"{type(exc).__name__}: {exc}"[:400])
            w.writerow(e)
            f.flush()
            print(f"[{datetime.now():%H:%M:%S}] {i}/{len(voci)} {v['isin']} {e['esito']} "
                  f"{e.get('dettaglio', '')[:120]}", flush=True)
    http.close()
    store.close()
    return 0


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.exit(main())
