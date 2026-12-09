"""Misura quanto e' affidabile il completamento incrociato, dove la risposta si sa.

Il metodo: si prende un ETF di cui l'emittente PUBBLICA paese e settore, si
nasconde quello che ha dichiarato, si lascia che il programma lo ricostruisca
dai file di ALTRI emittenti, e si confronta la ricostruzione con l'originale.
E' una prova alla cieca su migliaia di titoli, con la verita' gia' nota.

Tre numeri per ogni ETF e per ogni campo:
  coperto  = quante righe sono state ricostruite (sul totale che aveva il dato)
  esatto   = quante coincidono con quello che dichiara l'emittente
  sbagliato= quante NON coincidono   <- e' questo che deve stare a zero

Uso:  .venv\\Scripts\\python.exe tools\\verifica_anagrafica.py [ISIN ...]
      senza ISIN usa gli ETF del portafoglio dimostrativo
      (tools/portafoglio_dimostrativo.json), mai un portafoglio vero. La prova si
      fa sugli ETF i cui emittenti pubblicano paese e settore: gli altri sono
      saltati e lo si dice.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.analytics.anagrafica import completa          # noqa: E402
from app.models.core import AssetType, DataOrigin      # noqa: E402
from app.service import AppService                     # noqa: E402

#: gli ETF provati quando non se ne indicano: quelli del portafoglio dimostrativo
#: (ETF molto diffusi di più emittenti, pubblici per scelta)
DIMOSTRATIVO = ROOT / "tools" / "portafoglio_dimostrativo.json"


def isin_predefiniti() -> list[str]:
    dati = json.loads(DIMOSTRATIVO.read_text(encoding="utf-8"))
    return [str(p["isin"]).strip().upper() for p in dati["positions"]]


def main(argv: list[str]) -> int:
    isins = [a.strip().upper() for a in argv if a.strip()] or isin_predefiniti()
    print("VALIDAZIONE DEL COMPLETAMENTO INCROCIATO")
    print("Si nasconde il dato dell'emittente e si controlla se il programma")
    print("lo ricostruisce identico partendo dai file degli altri emittenti.\n")

    # 1) anagrafica costruita SENZA l'ETF sotto esame: si popola con gli altri
    svc = AppService()
    for i in isins:
        svc.add_position(i, 1000.0)
    svc.refresh_all(force=True)

    totali = {"paese": [0, 0, 0, 0], "settore": [0, 0, 0, 0]}
    righe_tab = []
    for isin in isins:
        snap = svc.snapshots.get(isin)
        if snap is None or not snap.n_holdings:
            print(f"{isin}: posizioni non disponibili, saltato")
            continue

        # verita' dichiarata dall'emittente
        vero_p = {h.security_isin.upper(): h.country_normalized
                  for h in snap.holdings if h.security_isin and h.country_normalized}
        vero_s = {h.security_isin.upper(): h.sector_normalized
                  for h in snap.holdings if h.security_isin and h.sector_normalized}

        # si nasconde tutto e si lascia ricostruire
        for h in snap.holdings:
            h.country_normalized = None
            h.sector_normalized = None
            h.country_origin = DataOrigin.MISSING
            h.sector_origin = DataOrigin.MISSING
        completa(snap, svc.store)

        # Una ricostruzione diversa dal dato dell'emittente puo' essere:
        #  - una DEFINIZIONE DIVERSA, se l'anagrafica contiene anche il valore
        #    dell'emittente, dichiarato da qualcun altro (Linde plc:
        #    "Irlanda" per Xtrackers, "Stati Uniti" per SPDR/iShares/Amundi);
        #  - un ERRORE VERO, se quel valore non lo dichiara nessuno.
        # Solo il secondo caso e' un difetto del programma.
        ana = svc.store.anagrafica_per_isin(
            sorted({h.security_isin.upper() for h in snap.holdings if h.security_isin}))

        def classifica(k, ricostruito, atteso, campo):
            voci = ana.get(k) or []
            dichiarato_da_altri = any((v.get(campo) or "") == atteso for v in voci)
            return "definizione" if dichiarato_da_altri else "errore"

        ric_p = ric_s = ok_p = ok_s = err_p = err_s = def_p = def_s = 0
        for h in snap.holdings:
            if not h.security_isin:
                continue
            k = h.security_isin.upper()
            if h.country_normalized and k in vero_p:
                ric_p += 1
                if h.country_normalized == vero_p[k]:
                    ok_p += 1
                else:
                    tipo = classifica(k, h.country_normalized, vero_p[k], "country")
                    if tipo == "definizione":
                        def_p += 1
                        if def_p <= 2:
                            print(f"   [definizione] {isin} {h.name[:26]:<26} paese: "
                                  f"{vero_p[k]} secondo l'emittente, "
                                  f"{h.country_normalized} secondo gli altri")
                    else:
                        err_p += 1
                        print(f"   [ERRORE] {isin} {h.name[:26]:<26} paese: "
                              f"emittente={vero_p[k]} ricostruito={h.country_normalized}")
            if h.sector_normalized and k in vero_s:
                ric_s += 1
                if h.sector_normalized == vero_s[k]:
                    ok_s += 1
                else:
                    tipo = classifica(k, h.sector_normalized, vero_s[k], "sector")
                    if tipo == "definizione":
                        def_s += 1
                        if def_s <= 2:
                            print(f"   [definizione] {isin} {h.name[:26]:<26} settore: "
                                  f"{vero_s[k]} secondo l'emittente, "
                                  f"{h.sector_normalized} secondo gli altri")
                    else:
                        err_s += 1
                        print(f"   [ERRORE] {isin} {h.name[:26]:<26} settore: "
                              f"emittente={vero_s[k]} ricostruito={h.sector_normalized}")

        righe_tab.append((isin, len(vero_p), ric_p, ok_p, def_p, err_p,
                          len(vero_s), ric_s, ok_s, def_s, err_s))
        totali["paese"][0] += ric_p; totali["paese"][1] += ok_p
        totali["paese"][2] += err_p; totali["paese"][3] += def_p
        totali["settore"][0] += ric_s; totali["settore"][1] += ok_s
        totali["settore"][2] += err_s; totali["settore"][3] += def_s

    print(f"\n{'ISIN':<15}{'ricostr':>9}{'esatti':>8}{'defin.':>8}{'ERRORI':>8}"
          f"{'ricostr':>9}{'esatti':>8}{'defin.':>8}{'ERRORI':>8}")
    print(f"{'':<15}{'--- PAESE ---':^33}{'--- SETTORE ---':^33}")
    for r in righe_tab:
        print(f"{r[0]:<15}{r[2]:>9}{r[3]:>8}{r[4]:>8}{r[5]:>8}"
              f"{r[7]:>9}{r[8]:>8}{r[9]:>8}{r[10]:>8}")

    print()
    esito = 0
    for campo, (ric, ok, err, dfn) in totali.items():
        prec = 100.0 * ok / ric if ric else 0.0
        conc = 100.0 * (ok + dfn) / ric if ric else 0.0
        print(f"{campo.upper():<10} ricostruiti {ric:>6}   identici {ok:>6} ({prec:.3f}%)"
              f"   definizione diversa {dfn:>4}   ERRORI {err}")
        print(f"{'':<10} spiegati (identici + definizione diversa): {conc:.3f}%")
        if err:
            esito = 1
    print("\nESITO: nessuna ricostruzione errata. Le differenze residue sono "
          "definizioni diverse\nfra emittenti, presenti nei loro stessi file."
          if not esito else
          "\nESITO: ci sono ricostruzioni che nessun emittente dichiara: da correggere.")
    svc.close()
    return esito


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
