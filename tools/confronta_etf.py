"""Stampa la composizione di UN solo ETF come la vede il programma.

Serve per il confronto con la pagina ufficiale dell'emittente: mette i numeri
nella stessa forma in cui li pubblica lui - percentuali **dentro quell'ETF**,
non sul portafoglio - e dichiara la data del dato, che e' la prima causa di
differenze quando si confronta con un sito aggiornato a oggi.

Uso:
    python tools/confronta_etf.py IE00B4L5Y983
    python tools/confronta_etf.py IE00B4L5Y983 --forza     (riscarica)
"""
from __future__ import annotations

import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.analytics.normalization import paese_it, settore_it   # noqa: E402
from app.config import APP_NAME, build_label      # noqa: E402
from app.models.core import FetchStatus, PortfolioPosition   # noqa: E402
from app.service import AppService                # noqa: E402


def _riga(nome: str, valore: float, tot: float) -> str:
    quota = 100.0 * valore / tot if tot else 0.0
    barra = "#" * int(round(quota / 2))
    return f"  {nome:<34s} {valore:7.3f}%   {barra}"


def main(argv: list[str]) -> int:
    if not argv:
        print("Uso: python tools/confronta_etf.py <ISIN> [--forza]")
        return 2
    isin = argv[0].strip().upper()
    forza = "--forza" in argv

    svc = AppService()
    svc.add_position(isin, 10_000.0)
    print(f"{APP_NAME} {build_label()}")
    print(f"Interrogo la fonte ufficiale per {isin}...")
    rep = svc.refresh_all(force=forza)
    out = rep.outcomes.get(isin)
    snap = svc.snapshots.get(isin)
    meta = out.meta if out else None

    if snap is None or snap.n_holdings == 0:
        print(f"\nNESSUN DATO: {out.message if out else 'ETF non risolto'}")
        svc.close()
        return 1

    nome = (meta.name if meta and meta.name else isin)
    print(f"\n{nome}")
    print(f"  emittente ....... {snap.provider}")
    print(f"  stato ........... {out.status.value}"
          + ("  (dati dalla cache)" if out.used_cache else ""))
    print(f"  DATA DEL DATO ... {snap.holdings_date or 'non dichiarata dalla fonte'}"
          + (f"   ({snap.age_days(date.today())} giorni fa)"
             if snap.holdings_date else ""))
    print(f"  posizioni ....... {snap.n_holdings}")
    print(f"  somma dei pesi .. {snap.sum_weights:.4f}%   (non normalizzata)")
    print(f"  fonte ........... {snap.source_url}")
    if snap.warnings:
        print("  avvisi:")
        for a in snap.warnings[:5]:
            print(f"    - {a}")

    tot = snap.sum_weights or 100.0
    print("\nPRIME 15 POSIZIONI (peso dentro l'ETF, come sul sito dell'emittente)")
    for h in sorted(snap.holdings, key=lambda x: -x.weight)[:15]:
        print(f"  {h.name[:34]:<34s} {h.weight:7.4f}%   {h.security_isin or ''}")

    # Come nel programma: cassa, valute e derivati NON entrano nella
    # ripartizione geografica e settoriale (un future sullo STOXX quotato a
    # Eurex non e' esposizione alla Germania).
    titoli = [h for h in snap.holdings if h.is_security()]
    tot_titoli = sum(h.weight for h in titoli) or 100.0
    paesi: dict[str, float] = defaultdict(float)
    settori: dict[str, float] = defaultdict(float)
    for h in titoli:
        paesi[h.country_normalized or "(non classificato)"] += h.weight
        settori[h.sector_normalized or "(non classificato)"] += h.weight

    print("\nPAESI  (a sinistra sul fondo intero, a destra sui soli titoli:")
    print("        la seconda colonna e' quella confrontabile con la pagina "
          "dell'emittente)")
    for k, v in sorted(paesi.items(), key=lambda kv: -kv[1])[:15]:
        print(f"  {paese_it(k):<30s} {v:7.3f}%   {100.0*v/tot_titoli:7.3f}%")
    from collections import Counter as _C
    tipi = _C()
    for h in snap.holdings:
        tipi[h.asset_type.value] += h.weight
    print("\nTIPI DI STRUMENTO (come li ha classificati il programma)")
    for k, v in tipi.most_common():
        print(f"  {k:<30s} {v:7.3f}%")

    print("\nSETTORI")
    for k, v in sorted(settori.items(), key=lambda kv: -kv[1]):
        print(f"  {settore_it(k):<30s} {v:7.3f}%   {100.0*v/tot_titoli:7.3f}%")

    # Righe che non sono titoli (cassa, derivati, partite tecniche): sono la
    # causa piu' comune di uno scarto costante verso la pagina dell'emittente,
    # che spesso ridistribuisce quella quota sul resto.
    non_titoli = [h for h in snap.holdings if not h.is_security()]
    if non_titoli:
        q = sum(h.weight for h in non_titoli)
        print(f"\nRIGHE NON-TITOLO (cassa/derivati): {len(non_titoli)}, "
              f"{q:.4f}% del fondo")
        for h in sorted(non_titoli, key=lambda x: -x.weight)[:8]:
            print(f"  {h.name[:40]:<40s} {h.weight:7.4f}%  {h.asset_type.value}")
        print(f"  -> se l'emittente normalizza escludendo queste righe, tutte le")
        print(f"     sue percentuali risultano piu' alte delle mie di circa "
              f"{100.0*q/max(tot-q, 1e-9):.2f}%.")

    # Righe che la scheda Aziende unisce in una sola societa'. Il raggruppamento
    # e' quello VERO usato dal programma (company_key: prefisso ISIN + nome base
    # senza suffissi legali), non un'approssimazione sulla prima parola: quella
    # accorpava per sbaglio societa' diverse che iniziano uguale (Banco Santander
    # con Banco Bilbao, Deutsche Bank con Deutsche Post) e faceva sembrare un
    # errore del programma cio' che era solo un errore di questa diagnostica.
    from app.analytics.dedup import resolve_company_keys
    titoli = [h for h in snap.holdings if h.is_security()]
    chiavi = resolve_company_keys(titoli)          # la stessa funzione usata dalle schede
    gruppi: dict[tuple[str, str], list] = {}
    for h in titoli:
        gruppi.setdefault(chiavi[id(h)], []).append(h)
    uniti = [(k, v) for k, v in gruppi.items() if len(v) > 1]
    print(f"\nSOCIETA' CHE LA SCHEDA AZIENDE UNISCE IN UNA RIGA SOLA: {len(uniti)}")
    if uniti:
        print("  (sul sito dell'emittente queste righe restano separate)")
        for k, righe in sorted(uniti, key=lambda kv: -sum(h.weight for h in kv[1]))[:10]:
            somma = sum(h.weight for h in righe)
            print(f"  {somma:7.4f}%  = " + " + ".join(
                f"{h.name.strip()[:28]} {h.weight:.4f}%" for h in righe))
    else:
        print("  nessuna: ogni riga del file resta una societa' distinta.")

    # Le prime societa' come le mostra la scheda Aziende, per il confronto
    # diretto con l'elenco 'primi titoli' pubblicato dall'emittente.
    print("\nPRIME 10 SOCIETA' COME LE MOSTRA LA SCHEDA AZIENDE")
    tops = sorted(gruppi.items(), key=lambda kv: -sum(h.weight for h in kv[1]))[:10]
    for k, righe in tops:
        somma = sum(h.weight for h in righe)
        nome = max(righe, key=lambda h: h.weight).name.strip()
        marca = f"  (unione di {len(righe)} righe)" if len(righe) > 1 else ""
        print(f"  {nome[:40]:<40s} {somma:7.4f}%{marca}")

    print("\nPerche' i numeri possono non coincidere con la pagina dell'emittente:")
    print("  1. LA DATA. Qui sopra c'e' la data del file usato: la pagina del sito")
    print("     mostra il dato di oggi. I pesi cambiano ogni giorno.")
    print("  2. IL DENOMINATORE. Queste percentuali sono dentro l'ETF. Nelle schede")
    print("     Paesi/Settori del programma sono invece sul TOTALE del portafoglio,")
    print("     quota non classificata inclusa: due denominatori diversi.")
    print("  3. LE CLASSI DI AZIONI. Nella scheda Aziende le share class della stessa")
    print("     societa' sono unite (Alphabet A + C in una riga sola); l'emittente le")
    print("     elenca separate. La vista 'per singolo titolo' le tiene divise.")

    dest = ROOT / "docs" / f"CONFRONTO_{isin}.md"
    righe = [f"# Confronto {isin} — {nome}", "",
             f"- Generato: {datetime.now():%d/%m/%Y %H:%M}",
             f"- **Data del dato usato: {snap.holdings_date or 'non dichiarata'}**",
             f"- Posizioni: {snap.n_holdings} — somma pesi {snap.sum_weights:.4f} %",
             f"- Fonte: `{snap.source_url}`", "",
             "| Paese | % del fondo | % dei soli titoli |", "|---|---:|---:|"]
    righe += [f"| {paese_it(k)} | {100.0*v/tot:.3f} % | {100.0*v/tot_titoli:.3f} % |"
              for k, v in sorted(paesi.items(), key=lambda kv: -kv[1])]
    righe += ["", "| Settore | % del fondo | % dei soli titoli |", "|---|---:|---:|"]
    righe += [f"| {settore_it(k)} | {100.0*v/tot:.3f} % | {100.0*v/tot_titoli:.3f} % |"
              for k, v in sorted(settori.items(), key=lambda kv: -kv[1])]
    # Tabella COMPLETA: serve a capire da dove viene ogni differenza rispetto
    # alla pagina dell'emittente (una riga in piu', un paese attribuito
    # diversamente, una share class separata).
    righe += ["", "## Tutte le posizioni, come le ha lette il programma", "",
              "| # | Posizione | Peso | Paese (grezzo) | Paese (normalizzato) | "
              "Settore (grezzo) | Tipo | ISIN/SEDOL |",
              "|---:|---|---:|---|---|---|---|---|"]
    for n, h in enumerate(sorted(snap.holdings, key=lambda x: -x.weight), start=1):
        ident = h.security_isin or h.sedol or h.figi or ""
        righe.append(
            f"| {n} | {h.name} | {h.weight:.5f} % | {h.country_raw or ''} | "
            f"{h.country_normalized or 'non classificato'} | {h.sector_raw or ''} | "
            f"{h.asset_type.value} | {ident} |")
    dest.write_text("\n".join(righe) + "\n", encoding="utf-8")
    print(f"\nTabella salvata in {dest}")
    svc.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
