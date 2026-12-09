"""Verifica, emittente per emittente, il confronto con il dato pubblicato.

Per ogni ETF: scarica le posizioni, scarica la ripartizione che l'emittente
pubblica, allinea le due cose (stessi ETF, stesso denominatore, stesso
oggetto) e stampa lo scarto voce per voce.

Cosa e' un ESITO BUONO:
  * "OK, scarto <= 0,01"  -> il programma riproduce il dato dell'emittente;
  * "non pubblicato"      -> l'emittente non pubblica nulla di leggibile per
                             quel prodotto: e' un limite della fonte, non un
                             errore, e il programma lo dichiara;
  * "indice"              -> l'emittente pubblica la ripartizione dell'INDICE,
                             non del fondo: sono due grandezze diverse e il
                             confronto non va fatto.
Cosa e' un PROBLEMA: uno scarto che resta pur essendo tutto allineato.

Uso:  .venv\\Scripts\\python.exe tools\\verifica_ripartizioni.py [ISIN ...]
      senza ISIN usa gli ETF del portafoglio dimostrativo
      (tools/portafoglio_dimostrativo.json): ETF molto diffusi di piu' emittenti,
      mai un portafoglio vero.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.analytics.normalization import paese_it, settore_it   # noqa: E402
from app.emittente.modelli import RIF_FONDO                    # noqa: E402
from app.service import AppService                             # noqa: E402

#: gli ETF provati quando non se ne indicano: quelli del portafoglio dimostrativo
#: (ETF molto diffusi di piu' emittenti, pubblici per scelta)
DIMOSTRATIVO = ROOT / "tools" / "portafoglio_dimostrativo.json"


def isin_predefiniti() -> list[str]:
    dati = json.loads(DIMOSTRATIVO.read_text(encoding="utf-8"))
    return [str(p["isin"]).strip().upper() for p in dati["positions"]]

#: La tolleranza non e' una costante scelta a mano: e' quella che deriva dai
#: decimali con cui l'emittente pubblica. iShares stampa "11,93" e allora lo
#: scarto di arrotondamento puo' arrivare a 0,005; SPDR espone "16.315601" e
#: la tolleranza scende a mezzo milionesimo. Sopra quella soglia la
#: differenza va spiegata.


def main(argv: list[str]) -> int:
    isins = [a.strip().upper() for a in argv if a.strip()] or isin_predefiniti()
    problemi = 0
    for isin in isins:
        svc = AppService()
        svc.add_position(isin, 10_000.0)
        print("\n" + "=" * 78)
        print(isin)
        rep = svc.refresh_all()
        out = rep.outcomes.get(isin)
        snap = svc.snapshots.get(isin)
        if snap is None or snap.n_holdings == 0:
            print(f"  POSIZIONI NON DISPONIBILI: {out.message if out else '?'}")
            svc.close()
            continue
        print(f"  {snap.provider} - {snap.n_holdings} posizioni al {snap.holdings_date}")

        svc.aggiorna_ripartizioni()
        rip = svc.ripartizioni.get(isin)
        if rip is None:
            print("  ripartizione pubblicata: NON PUBBLICATA (o non leggibile)")
            svc.close()
            continue
        print(f"  documento .... {rip.documento}")
        print(f"  data ......... {rip.data}")
        print(f"  si riferisce a {rip.riferimento}")
        print(f"  elenco ....... {'completo' if rip.completa else 'PARZIALE'}")
        print(f"  fonte ........ {rip.fonte_url}")
        for n in rip.note:
            print(f"  nota ......... {n}")
        if rip.riferimento != RIF_FONDO:
            print("  -> confronto NON eseguito: il documento non descrive il fondo.")
            svc.close()
            continue

        for dimensione, tradotto in (("paesi", paese_it), ("settori", settore_it)):
            conf = svc.confronto_emittente(dimensione)
            if not conf.disponibile:
                continue
            print(f"\n  {dimensione.upper()}  (confronto su {conf.copertura:.1f}% "
                  f"del capitale)")
            if conf.note:
                for n in conf.note[:2]:
                    print(f"  nota: {n}")
            print(f"  {'voce':<32}{'programma':>11}{'emittente':>11}{'diff':>11}")
            peggio = 0.0
            for v in conf.voci:
                em = "" if v.emittente is None else f"{v.emittente:10.4f}%"
                df = "" if v.differenza is None else f"{v.differenza:+10.6f}"
                if v.differenza is not None:
                    peggio = max(peggio, abs(v.differenza))
                print(f"  {tradotto(v.etichetta)[:32]:<32}{v.programma:10.4f}%{em:>11}{df:>11}")
            soglia = max(conf.tolleranza, 1e-9)
            esito = "OK" if peggio <= soglia else "SCARTO"
            if peggio > soglia and rip.completa:
                problemi += 1
            print(f"  -> {esito}: scarto massimo {peggio:.6f} punti "
                  f"(tolleranza di arrotondamento della fonte: {soglia:.6f}, "
                  f"{rip.decimali} decimali pubblicati)"
                  + ("" if rip.completa else "  [elenco parziale: atteso]"))
        svc.close()

    print("\n" + "=" * 78)
    print("Nessuno scarto inspiegato." if not problemi
          else f"{problemi} dimensioni con scarto oltre la tolleranza: da investigare.")
    return 1 if problemi else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
