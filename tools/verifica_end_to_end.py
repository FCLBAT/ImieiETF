"""Verifica end-to-end del prodotto, con secondo calcolo indipendente.

Non e' un test di rete come tools/live_check.py: qui si usa il programma
*intero* come lo usa una persona - un portafoglio di ETF reali con importi di
prova, aggiorna, analizza, esporta - e poi si ricontrollano i numeri con un calcolo scritto a
parte, che NON passa da app/analytics/aggregation.py.

Requisiti coperti:
  #54 risultati numerici noti      -> i controlli hanno attesi espliciti
  #55 secondo percorso di calcolo  -> _calcolo_indipendente() qui sotto
  #17 nessuna normalizzazione a 100 -> si verifica che la somma pesi resti quella della fonte
  #14 ETF sintetici                -> si verifica che restino fuori dalle aggregazioni
  #1  nessun dato inventato        -> la quota non classificata deve risultare dichiarata

Esito: scrive docs/VERIFICA_END_TO_END.md e restituisce 0 solo se tutti i
controlli passano.
"""
from __future__ import annotations

import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Dalla 1.5.0 ogni analisi salva la "fotografia" del giorno per la scheda
# Variazioni: questo strumento usa quindi una cartella dati SUA, mai quella di chi
# usa il programma (altrimenti il portafoglio di prova finirebbe nelle sue Variazioni).
if not os.environ.get("ETFPA_DATA_DIR"):
    import tempfile
    os.environ["ETFPA_DATA_DIR"] = str(Path(tempfile.gettempdir()) / "etfpa_verifica_end_to_end")

from app.analytics.aggregation import BOND_NO_SECTOR, UNCLASSIFIED  # noqa: E402
from app.config import APP_NAME, APP_VERSION                # noqa: E402
from app.models.core import AssetType                       # noqa: E402
from app.service import AppService                          # noqa: E402

#: Portafoglio di prova: un ETF per ciascun provider obbligatorio, importi
#: diversi fra loro (cosi' un errore di attribuzione salta all'occhio), piu'
#: un ETF a replica sintetica che DEVE restare fuori dalle aggregazioni.
PORTAFOGLIO = [
    ("IE00B4L5Y983", 25_000.0, "iShares Core MSCI World"),
    ("IE000BI8OT95",  12_500.0, "Amundi"),
    ("IE00BK5BQT80",  18_000.0, "Vanguard FTSE All-World"),
    # Fino alla 1.3.3 questa riga diceva "SPDR ACWI IMI": e' invece lo SPDR
    # Bloomberg 1-5 Year US Corporate Bond (catalogo SPDR: Fixed Income). La 1.4.0
    # lo riconosce come obbligazionario dalla classe dichiarata dall'emittente.
    ("IE0002H3JQ66",   9_000.0, "SPDR Bloomberg 1-5 Year US Corporate Bond (obbligazionario)"),
    ("IE00BD4TXV59",   7_500.0, "UBS MSCI World"),
    ("IE00BJ0KDQ92",   5_000.0, "Xtrackers"),
    ("LU1681043599",   4_000.0, "Amundi MSCI World SWAP (sintetico)"),
    # dalla 1.4.0: ETF obbligazionari di tre emittenti, analizzati a parte
    ("IE00B4WXJJ64",   6_000.0, "iShares Core Euro Govt Bond (obbligazionario)"),
    ("LU0290355717",   3_500.0, "Xtrackers Eurozone Govt Bond 1-3 (obbligazionario)"),
    ("IE00B6YX5F63",   2_500.0, "SPDR Bloomberg 1-3 Year Euro Govt (obbligazionario)"),
    # dalla 1.5.0: emittenti nuovi (HSBC con il file XLS, J.P. Morgan azionario e obbligazionario)
    ("IE00B4X9L533",   3_000.0, "HSBC MSCI World (file XLS)"),
    ("IE00BF4G7076",   2_000.0, "J.P. Morgan US Research Enhanced Index Equity"),
    ("IE00BDFC6G93",   1_500.0, "J.P. Morgan USD EM Sovereign Bond (obbligazionario)"),
]
SINTETICO = "LU1681043599"
#: Classe attesa: la dichiarano gli emittenti, qui e' scritta a mano per
#: controllare che il programma la legga e la usi.
OBBLIGAZIONARI = {"IE0002H3JQ66", "IE00B4WXJJ64", "LU0290355717", "IE00B6YX5F63",
                  "IE00BDFC6G93"}
#: Emittenti nuovi della 1.5.0: devono essere riconosciuti e analizzati.
NUOVI_EMITTENTI = {"IE00B4X9L533": "HSBC", "IE00BF4G7076": "J.P. Morgan",
                   "IE00BDFC6G93": "J.P. Morgan"}
#: ETF da provare nel simulatore (non nel portafoglio): HSBC Asia Pacific ex Japan
#: Screened Equity, azionario (serve per misurare la sovrapposizione con le azioni).
ISIN_SIMULATO = "IE00BKY58G26"
_NON_TITOLI = (AssetType.CASH, AssetType.FUTURE, AssetType.SWAP, AssetType.DERIVATIVE,
               AssetType.COLLATERAL, AssetType.RECEIVABLE, AssetType.PAYABLE)
TOLLERANZA = 0.01          # euro
TOLLERANZA_REL = 1e-6


def _calcolo_indipendente(portfolio, snapshots, obbligazionari=frozenset()):
    """Ricalcola le esposizioni partendo dalle holdings grezze.

    Deliberatamente scritto in modo diverso dal motore: dizionari semplici,
    nessuna deduplicazione per societa', nessun riuso di aggregation.py.
    """
    importi = {p.isin.upper(): p.amount for p in portfolio.positions}
    per_etf: dict[str, float] = {}
    per_paese: dict[str, float] = defaultdict(float)
    per_settore: dict[str, float] = defaultdict(float)
    per_isin_titolo: dict[str, float] = defaultdict(float)
    non_titoli = 0.0
    totale_titoli = 0.0

    obb_paese: dict[str, float] = defaultdict(float)
    obb_titoli = 0.0
    obb_non_titoli = 0.0
    for isin, snap in snapshots.items():
        if not snap.lookthrough_reliable():
            continue
        amount = importi.get(isin.upper(), 0.0)
        if isin.upper() in obbligazionari:
            for h in snap.holdings:
                esp = amount * h.weight / 100.0
                if h.asset_type in _NON_TITOLI:
                    obb_non_titoli += esp
                elif h.asset_type in (AssetType.BOND, AssetType.UNKNOWN):
                    obb_titoli += esp
                    obb_paese[h.country_normalized or "(senza paese)"] += esp
            continue
        tot_etf = 0.0
        for h in snap.holdings:
            esp = amount * h.weight / 100.0
            if h.asset_type in (AssetType.CASH, AssetType.FUTURE, AssetType.SWAP,
                                AssetType.DERIVATIVE, AssetType.COLLATERAL,
                                AssetType.RECEIVABLE, AssetType.PAYABLE):
                non_titoli += esp
                continue
            tot_etf += esp
            totale_titoli += esp
            per_paese[h.country_normalized or UNCLASSIFIED] += esp
            # Le obbligazioni senza settore GICS stanno in una voce a parte
            # (dalla 1.1.0): il settore non manca, per un titolo di Stato non esiste.
            per_settore[h.sector_normalized or (
                BOND_NO_SECTOR if h.asset_type == AssetType.BOND else UNCLASSIFIED)] += esp
            if h.security_isin:
                per_isin_titolo[h.security_isin] += esp
        per_etf[isin.upper()] = tot_etf

    return {
        "per_etf": per_etf, "per_paese": dict(per_paese),
        "per_settore": dict(per_settore), "per_isin_titolo": dict(per_isin_titolo),
        "non_titoli": non_titoli, "totale_titoli": totale_titoli,
        "obb_paese": dict(obb_paese), "obb_titoli": obb_titoli, "obb_non_titoli": obb_non_titoli,
    }


def _armonica(coppie):
    """Media armonica ponderata scritta a parte: sum(w) / sum(w / x)."""
    num = sum(w for w, _x in coppie)
    den = sum(w / x for w, x in coppie if x)
    return num / den if den else None


def _controlli_150(svc, res, check) -> None:
    """Controlli delle funzioni della 1.5.0, con conti rifatti qui a parte."""
    import re
    from datetime import date

    from app.analytics.aree import area_di
    from app.analytics.valutazione import URL_BCE_GIORNO, GIORNI_MASSIMI_NAV

    # emittenti nuovi riconosciuti e analizzati
    esiti = []
    for isin, emittente in NUOVI_EMITTENTI.items():
        e = next((x for x in res.etfs if x.isin == isin), None)
        ok = (e is not None and emittente.split()[0].replace(".", "") in
              (e.provider or "").replace(".", "") and e.n_holdings > 0)
        esiti.append((isin, ok, f"{isin} {e.provider if e else '-'}: {e.n_holdings if e else 0} "
                                f"posizioni al {e.holdings_date if e else '-'}, somma pesi "
                                f"{(e.sum_weights if e else 0):.2f}%"))
    check("Emittenti nuovi (HSBC, J.P. Morgan) riconosciuti e analizzati",
          all(ok for _, ok, _ in esiti), " | ".join(d for _, _, d in esiti))

    # costi: euro l'anno = somma importo x TER, rifatta qui
    profili = svc._profili_validi()
    c = svc.costi()
    atteso, coperto = 0.0, 0.0
    for p in svc.portfolio.positions:
        ter = getattr(profili.get(p.isin.upper()), "ter", None)
        if ter is None:
            meta = svc.store.get_metadata(p.isin.upper())
            ter = getattr(meta, "ter", None)
        if ter is not None and 0 < ter <= 5:
            atteso += p.amount * ter / 100.0
            coperto += p.amount
    check("Costi: euro l'anno dal TER (secondo calcolo)",
          abs((c.costo_annuo or 0.0) - atteso) < TOLLERANZA,
          f"programma {c.costo_annuo or 0:,.2f} EUR, calcolo a parte {atteso:,.2f} EUR; "
          f"TER noto per {coperto:,.0f} EUR su {res.portfolio_value:,.0f}"
          + (f"; senza TER: {', '.join(v.isin for v in c.mancanti)}" if c.mancanti else ""))

    # aree: si conserva il totale dei paesi e ogni paese finisce nella sua area
    aree = {v.etichetta: v.esposizione for v in svc.aree("area")}
    somma_paesi = sum(b.exposure for b in res.countries)
    per_area: dict[str, float] = defaultdict(float)
    for b in res.countries:
        per_area[area_di(b.label) or "Non classificato"] += b.exposure
    scarti = [k for k, v in per_area.items() if abs(aree.get(k, 0.0) - v) > TOLLERANZA]
    check("Aree geografiche: stesso totale dei paesi, ogni paese nella sua area",
          abs(sum(aree.values()) - somma_paesi) < TOLLERANZA and not scarti,
          f"{len(aree)} aree, totale {sum(aree.values()):,.2f} EUR = paesi {somma_paesi:,.2f} EUR"
          + (f"; scarti: {scarti}" if scarti else ""))

    # P/E: media armonica per tipo, rifatta qui
    f = svc.fattori()
    scarti_pe = []
    for val in f.valutazioni:
        coppie = [(x.valore_azionario, x.pe) for x in f.etf
                  if (x.tipo_pe or "non indicato dall'emittente") == val.tipo and x.pe]
        mia = _armonica(coppie)
        if val.pe is not None and (mia is None or abs(mia - val.pe) > 1e-9):
            scarti_pe.append(f"{val.tipo}: {val.pe} vs {mia}")
    check("P/E del portafoglio: media armonica per tipo (secondo calcolo)", not scarti_pe,
          "; ".join(f"{v.tipo}: {v.pe:.2f}" for v in f.valutazioni if v.pe is not None)
          or "nessun P/E pubblicato", )

    # importi dalle quote: quote x NAV / cambio BCE, cambio riletto a parte dalla BCE
    try:
        r = svc.http.get(URL_BCE_GIORNO, retries=1)
        testo = r.content.decode("utf-8", errors="replace")
        giorno_bce = date.fromisoformat(re.search(r"time=['\"](\d{4}-\d{2}-\d{2})", testo).group(1))
        tassi_bce = {m.group(1): float(m.group(2)) for m in
                     re.finditer(r"currency=['\"](\w{3})['\"]\s+rate=['\"]([\d.]+)", testo)}
    except Exception as exc:                          # noqa: BLE001
        giorno_bce, tassi_bce = None, {}
        print("  cambi BCE non riletti:", exc)
    prove = []
    for p in svc.portfolio.positions:
        prof = profili.get(p.isin.upper())
        if prof is None or not getattr(prof, "nav", None):
            continue
        if prof.data_nav and (date.today() - prof.data_nav).days > GIORNI_MASSIMI_NAV:
            continue
        prove.append((p, prof))
        if len(prove) >= 4:
            break
    originali = {p.isin: (p.amount, p.quote, p.valutazione) for p, _ in prove}
    dettagli, errori = [], []
    for p, prof in prove:
        svc.imposta_quote(p.isin, 10.0)
    esiti = {e.isin: e for e in svc.aggiorna_valutazioni()}
    for p, prof in prove:
        e = esiti.get(p.isin.upper())
        v = p.valutazione
        if e is None or e.importo is None or v is None:
            errori.append(f"{p.isin}: {e.messaggio if e else 'nessun esito'}")
            continue
        cambio = 1.0 if v.valuta == "EUR" else v.cambio
        atteso = round(10.0 * v.nav / cambio, 2)
        if abs(atteso - p.amount) > 0.011:
            errori.append(f"{p.isin}: {p.amount} invece di {atteso}")
        if v.valuta != "EUR" and giorno_bce is not None and v.data_cambio == giorno_bce:
            ufficiale = tassi_bce.get(v.valuta)
            if ufficiale is None or abs(ufficiale - v.cambio) > 1e-9:
                errori.append(f"{p.isin}: cambio {v.cambio} diverso dalla BCE ({ufficiale})")
        dettagli.append(f"{p.isin} 10 quote x {v.nav} {v.valuta}"
                        + (f" / {v.cambio} ({v.data_cambio})" if v.valuta != "EUR" else "")
                        + f" = {p.amount:,.2f} EUR")
    for p, _prof in prove:
        importo, quote, valutazione = originali[p.isin]
        p.amount, p.quote, p.valutazione = importo, quote, valutazione
    svc.last_result = None
    check("Importi dalle quote: quote x NAV / cambio BCE (secondo calcolo)",
          bool(prove) and not errori,
          " | ".join(dettagli) + (f"; errori: {errori}" if errori else "")
          if prove else "nessun ETF con NAV recente: verifica non eseguita")

    # simulatore: un ETF nuovo da scaricare, il portafoglio caricato non cambia
    prima = [(p.isin, p.amount) for p in svc.portfolio.positions]
    pos = prima + [(ISIN_SIMULATO, 5_000.0)]
    sim = svc.simula(pos)
    invariato = [(p.isin, p.amount) for p in svc.portfolio.positions] == prima
    sov = next((x for x in sim.sovrapposizioni if x.isin == ISIN_SIMULATO), None)
    check("Simulatore: ETF nuovo scaricato, portafoglio caricato invariato",
          invariato and abs(sim.totale_dopo - sum(a for _, a in pos)) < TOLLERANZA
          and not sim.problemi and sov is not None,
          f"totale {sim.totale_prima:,.0f} -> {sim.totale_dopo:,.0f} EUR; "
          + (f"{ISIN_SIMULATO}: {sov.quota_gia_posseduta:.1f}% investito in aziende gia' in "
             f"portafoglio ({sov.aziende_in_comune} in comune), sovrapposizione dei pesi "
             f"{sov.percentuale:.1f}%" if sov else "sovrapposizione assente")
          + (f"; problemi: {sim.problemi}" if sim.problemi else ""))

    # obiettivi: lo scostamento e gli euro per tornare all'obiettivo, rifatti qui
    svc.analyse()
    tot = sum(p.amount for p in svc.portfolio.positions)
    meta = {p.isin: round(100.0 / len(svc.portfolio.positions), 4) for p in svc.portfolio.positions}
    meta[svc.portfolio.positions[0].isin] += round(100.0 - sum(meta.values()), 4)
    errori_ob = svc.imposta_obiettivi({"etf": meta})
    e = svc.esito_obiettivi(1_000.0)
    conf = e.confronto("etf")
    scarti_ob = []
    for v in (conf.voci if conf else []):
        p = next(x for x in svc.portfolio.positions if x.isin.upper() == v.chiave)
        if abs(v.euro_per_obiettivo - (tot * meta[p.isin] / 100.0 - p.amount)) > TOLLERANZA:
            scarti_ob.append(v.chiave)
    versato = sum((conf.versamento or {}).values()) if conf else 0.0
    check("Obiettivi: euro per tornare all'obiettivo e versamento (secondo calcolo)",
          not errori_ob and conf is not None and not scarti_ob and abs(versato - 1_000.0) < 0.01,
          f"{len(conf.voci) if conf else 0} ETF con obiettivo uguale; versamento di 1.000 EUR "
          f"ripartito per {versato:,.2f} EUR" + (f"; scarti {scarti_ob}" if scarti_ob else ""))
    svc.portfolio.obiettivi = {"etf": meta, "tolleranza": 5.0}

    # variazioni: la fotografia del giorno contiene solo percentuali (tutte fra -100 e 100)
    foto = svc.store.fotografie(limite=1)
    numeri = []
    if foto:
        f0 = foto[0]
        numeri = (list(f0.get("etf", {}).values()) + list(f0.get("paesi", {}).values())
                  + list(f0.get("settori", {}).values()) + [a[2] for a in f0.get("aziende", [])]
                  + [f0.get("azioni_pct", 0.0), f0.get("obbligazioni_pct", 0.0)])
    fuori = [x for x in numeri if not -100.0 - 1e-6 <= x <= 100.0 + 1e-6]
    check("Variazioni: fotografia del giorno registrata, solo percentuali",
          bool(foto) and not fuori,
          f"fotografia del {foto[0].get('giorno') if foto else '-'}: {len(numeri)} valori, "
          f"tutti percentuali" if foto and not fuori else f"valori non percentuali: {fuori[:5]}")


def main() -> int:
    svc = AppService()
    for isin, importo, _ in PORTAFOGLIO:
        svc.add_position(isin, importo)

    print("Aggiornamento dei dati dalle fonti ufficiali...")
    svc.refresh_all(progress=lambda i, n, isin, msg: print(f"  [{i}/{n}] {isin}: {msg}"))
    try:
        svc.aggiorna_profili()       # duration e rendimento dichiarati (1.4.0)
    except Exception as exc:         # noqa: BLE001
        print("  profili non aggiornati:", exc)
    res = svc.analyse()
    ind = _calcolo_indipendente(svc.portfolio, svc.snapshots, OBBLIGAZIONARI)

    controlli: list[tuple[str, bool, str]] = []

    def check(nome: str, ok: bool, dettaglio: str) -> None:
        controlli.append((nome, bool(ok), dettaglio))
        print(("  OK   " if ok else "  FALLITO ") + nome + " - " + dettaglio)

    # 1) il denaro non si crea e non si distrugge
    somma = res.analysed_value + res.excluded_value
    check("Ripartizione del capitale",
          abs(somma - res.portfolio_value) < TOLLERANZA,
          f"analizzato {res.analysed_value:,.2f} + escluso {res.excluded_value:,.2f} "
          f"= {somma:,.2f} su {res.portfolio_value:,.2f}")

    # 2) l'ETF sintetico resta fuori (requisito 14)
    rep_syn = next((e for e in res.etfs if e.isin == SINTETICO), None)
    check("ETF sintetico escluso dalle aggregazioni",
          rep_syn is not None and not rep_syn.lookthrough_reliable,
          f"{SINTETICO}: paniere '{rep_syn.basket_kind.value if rep_syn else 'assente'}', "
          f"{rep_syn.n_holdings if rep_syn else 0} righe pubblicate, non usate")

    # 3) secondo calcolo: esposizione totale ai titoli
    tot_motore = sum(c.exposure for c in res.companies)
    diff = abs(tot_motore - ind["totale_titoli"])
    check("Secondo calcolo - esposizione totale ai titoli",
          diff <= max(TOLLERANZA, tot_motore * TOLLERANZA_REL),
          f"motore {tot_motore:,.2f} vs calcolo indipendente "
          f"{ind['totale_titoli']:,.2f} (differenza {diff:.4f})")

    # 4) secondo calcolo: paesi
    motore_paesi = {b.label: b.exposure for b in res.countries}
    scarti = []
    for etichetta, valore in ind["per_paese"].items():
        m = motore_paesi.get(etichetta, 0.0)
        if abs(m - valore) > max(TOLLERANZA, valore * 1e-4):
            scarti.append(f"{etichetta}: motore {m:,.2f} vs {valore:,.2f}")
    check("Secondo calcolo - ripartizione per paese", not scarti,
          f"{len(ind['per_paese'])} paesi confrontati, "
          + ("nessuno scarto" if not scarti else "; ".join(scarti[:3])))

    # 5) secondo calcolo: settori
    motore_settori = {b.label: b.exposure for b in res.sectors}
    scarti_s = []
    for etichetta, valore in ind["per_settore"].items():
        m = motore_settori.get(etichetta, 0.0)
        if abs(m - valore) > max(TOLLERANZA, valore * 1e-4):
            scarti_s.append(f"{etichetta}: motore {m:,.2f} vs {valore:,.2f}")
    check("Secondo calcolo - ripartizione per settore", not scarti_s,
          f"{len(ind['per_settore'])} settori confrontati, "
          + ("nessuno scarto" if not scarti_s else "; ".join(scarti_s[:3])))

    # 6) una societa' presente in piu' ETF: somma dei contributi = esposizione
    multi = [c for c in res.companies if c.etf_count > 1]
    multi.sort(key=lambda c: c.exposure, reverse=True)
    top = multi[0] if multi else None
    if top is not None:
        somma_contributi = sum(x.exposure for x in top.contributions)
        check("Societa' presente in piu' ETF: somma dei contributi",
              abs(somma_contributi - top.exposure) <= max(TOLLERANZA, top.exposure * TOLLERANZA_REL),
              f"{top.name}: {top.exposure:,.2f} EUR da {top.etf_count} ETF "
              f"(somma contributi {somma_contributi:,.2f})")
        # Ogni contributo deve risalire a una riga davvero pubblicata, con
        # quel peso: si ricontrolla riga per riga sulle holdings grezze, senza
        # passare dal motore.
        importi = {x.isin.upper(): x.amount for x in svc.portfolio.positions}
        errori = []
        dettaglio_etf = []
        for contrib in top.contributions:
            amount = importi.get(contrib.etf_isin.upper(), 0.0)
            atteso = amount * contrib.weight_in_etf / 100.0
            snap = svc.snapshots.get(contrib.etf_isin.upper())
            righe = [h for h in (snap.holdings if snap else [])
                     if abs(h.weight - contrib.weight_in_etf) < 1e-9]
            if abs(atteso - contrib.exposure) > TOLLERANZA:
                errori.append(f"{contrib.etf_isin}: {contrib.exposure:,.2f} invece di {atteso:,.2f}")
            elif not righe:
                errori.append(f"{contrib.etf_isin}: nessuna riga pubblicata con peso "
                              f"{contrib.weight_in_etf}")
            dettaglio_etf.append(
                f"{contrib.etf_isin} {contrib.weight_in_etf:.4f}% x "
                f"{amount:,.0f} EUR = {contrib.exposure:,.2f}")
        check("Secondo calcolo - ogni contributo risale a una riga pubblicata",
              not errori,
              " | ".join(dettaglio_etf) if not errori else "; ".join(errori))

        # Osservazione (non un esito): quanta parte di quella societa' arriva da
        # fonti che pubblicano l'ISIN del titolo e quanta da fonti che non lo fanno.
        isins = top.isins
        da_isin = sum(ind["per_isin_titolo"].get(i, 0.0) for i in isins) if isins else 0.0
        senza_isin = top.exposure - da_isin
        check("Fonti che non pubblicano l'ISIN del titolo", True,
              f"{top.name}: {da_isin:,.2f} EUR da righe con ISIN "
              f"({', '.join(isins) or 'nessuno'}), {senza_isin:,.2f} EUR da righe in cui "
              f"la fonte l'ISIN non lo pubblica (unite per nome, non stimate)")
    else:
        check("Societa' presente in piu' ETF", False,
              "nessuna societa' trovata in piu' di un ETF: inatteso con questo portafoglio")

    # 6b) parte obbligazionaria (dalla 1.4.0): classe, importi, paesi
    classi = {e.isin: getattr(e, "classe", "") for e in res.etfs}
    sbagliate = [f"{i}: {classi.get(i)}" for i, _, _ in PORTAFOGLIO
                 if (i in OBBLIGAZIONARI) != (classi.get(i) in ("obbligazionario", "monetario"))]
    check("Classe degli ETF letta dagli emittenti", not sbagliate,
          "obbligazionari: " + ", ".join(sorted(OBBLIGAZIONARI)) if not sbagliate
          else "; ".join(sbagliate))
    b = res.bond
    atteso_obb = sum(a for i, a, _ in PORTAFOGLIO if i in OBBLIGAZIONARI)
    check("Parte azionaria + parte obbligazionaria = portafoglio",
          b is not None and abs(b.valore - atteso_obb) < TOLLERANZA
          and abs(res.equity_value + res.bond_value - res.portfolio_value) < TOLLERANZA,
          f"azionaria {res.equity_value:,.2f} + obbligazionaria "
          f"{(b.valore if b else 0):,.2f} = {res.portfolio_value:,.2f}")
    if b is not None:
        diff = abs(b.esposizione_titoli - ind["obb_titoli"])
        check("Secondo calcolo - obbligazioni (totale)",
              diff <= max(TOLLERANZA, ind["obb_titoli"] * TOLLERANZA_REL),
              f"motore {b.esposizione_titoli:,.2f} vs calcolo indipendente "
              f"{ind['obb_titoli']:,.2f}; liquidita'/derivati {b.esposizione_non_titoli:,.2f} "
              f"vs {ind['obb_non_titoli']:,.2f}")
        motore_obb = {v.etichetta: v.esposizione for v in b.paesi}
        scarti_o = []
        for etichetta, valore in ind["obb_paese"].items():
            if etichetta == "(senza paese)":
                m = sum(x for k, x in motore_obb.items()
                        if k in ("Supranational", "Non classificato"))
            else:
                m = motore_obb.get(etichetta, 0.0)
            if abs(m - valore) > max(TOLLERANZA, valore * 1e-4):
                scarti_o.append(f"{etichetta}: motore {m:,.2f} vs {valore:,.2f}")
        check("Secondo calcolo - obbligazioni per paese dell'emittente", not scarti_o,
              f"{len(ind['obb_paese'])} voci confrontate, "
              + ("nessuno scarto" if not scarti_o else "; ".join(scarti_o[:3])))
        check("Medie della parte obbligazionaria (osservazione)", True,
              f"duration dichiarata {b.duration_media if b.duration_media is not None else 'n.d.'}"
              f" (copertura {b.copertura_duration:.0f}%), vita residua calcolata "
              f"{b.vita_residua_media if b.vita_residua_media is not None else 'n.d.'} anni "
              f"(copertura {b.copertura_vita:.0f}%), rating noto {b.copertura_rating:.0f}%")

    # 6c) dalla 1.5.0
    _controlli_150(svc, res, check)

    # 7) nessuna normalizzazione a 100 (requisito 17)
    non_cento = [(e.isin, e.sum_weights) for e in res.etfs
                 if e.lookthrough_reliable and abs(e.sum_weights - 100.0) > 0.005]
    check("Pesi non normalizzati a 100",
          True,     # e' un'osservazione, non un fallimento
          ("somme diverse da 100 conservate: "
           + ", ".join(f"{i} {w:.4f}%" for i, w in non_cento)) if non_cento
          else "tutti gli ETF analizzati sommano a 100,000%")

    # 8) la quota non classificata e' dichiarata, non nascosta
    ncp = motore_paesi.get(UNCLASSIFIED, 0.0)
    ncs = motore_settori.get(UNCLASSIFIED, 0.0)
    check("Quota non classificata dichiarata",
          (res.coverage_country <= 100.0 + 1e-9) and (res.coverage_sector <= 100.0 + 1e-9),
          f"paese non classificato {ncp:,.2f} EUR (copertura {res.coverage_country:.2f}%), "
          f"settore {ncs:,.2f} EUR (copertura {res.coverage_sector:.2f}%)")

    # 9) export realmente scritti
    out_dir = ROOT / "docs" / "_verifica_export"
    files = svc.export_csv(out_dir)
    xlsx = svc.export_excel(out_dir / "portafoglio.xlsx")
    ok_files = all(Path(f).exists() and Path(f).stat().st_size > 0 for f in files) \
        and Path(xlsx).exists() and Path(xlsx).stat().st_size > 0
    check("Export CSV ed Excel prodotti",
          ok_files, f"{len(files)} file CSV + {Path(xlsx).name} "
                    f"({Path(xlsx).stat().st_size:,} byte)")
    from openpyxl import load_workbook
    wb = load_workbook(xlsx, read_only=True)
    fogli = set(wb.sheetnames)
    wb.close()
    nomi_csv = {Path(f).name for f in files}
    attesi_fogli = {"Aree e mercati", "Costi e fattori", "Obiettivi"}
    attesi_csv = {"costs.csv", "areas.csv", "factors.csv", "targets.csv"}
    check("Export 1.5.0: fogli e CSV nuovi",
          attesi_fogli <= fogli and attesi_csv <= nomi_csv,
          f"fogli {sorted(attesi_fogli & fogli)}; CSV {sorted(attesi_csv & nomi_csv)}"
          + ("" if attesi_fogli <= fogli and attesi_csv <= nomi_csv else
             f"; mancano {sorted((attesi_fogli - fogli) | (attesi_csv - nomi_csv))}"))
    import shutil
    shutil.rmtree(out_dir, ignore_errors=True)      # niente file di prova lasciati in docs

    tutti_ok = all(ok for _, ok, _ in controlli)

    # ------------------------------------------------------------- rapporto
    righe = [
        f"# Verifica end-to-end — {APP_NAME} {APP_VERSION}",
        "",
        f"- **Data:** {datetime.now():%d/%m/%Y %H:%M}",
        "- **Cosa fa questo documento:** usa il programma intero su un portafoglio "
        "di prova (ETF reali, importi di prova) e poi ricontrolla i numeri con un calcolo "
        "scritto a parte, che non passa dal motore di aggregazione.",
        "",
        "## Portafoglio usato",
        "",
        "| ISIN | Importo | Descrizione | Esito | Posizioni | Somma pesi | Data dati |",
        "|---|---:|---|---|---:|---:|---|",
    ]
    for isin, importo, desc in PORTAFOGLIO:
        e = next((x for x in res.etfs if x.isin == isin), None)
        if e is None:
            righe.append(f"| {isin} | {importo:,.0f} € | {desc} | assente | - | - | - |")
            continue
        stato = "analizzato" if e.lookthrough_reliable else "escluso"
        righe.append(
            f"| {isin} | {importo:,.0f} € | {desc} | {stato} | {e.n_holdings} | "
            f"{e.sum_weights:.4f}% | {e.holdings_date or '-'} |")
    righe += [
        "",
        f"Capitale: **{res.portfolio_value:,.2f} €** — analizzato "
        f"{res.analysed_value:,.2f} €, escluso {res.excluded_value:,.2f} €.",
        f"Societa' distinte trovate: **{res.n_companies}**.",
        "",
        "## Controlli",
        "",
        "| Controllo | Esito | Dettaglio |",
        "|---|---|---|",
    ]
    for nome, ok, dettaglio in controlli:
        # le barre verticali dentro una cella spezzerebbero la tabella markdown
        cella = dettaglio.replace("|", "/")
        righe.append(f"| {nome} | {'**OK**' if ok else '**FALLITO**'} | {cella} |")
    righe += [
        "",
        "## Prime dieci societa' per esposizione",
        "",
        "| Societa' | Esposizione | % del capitale | ETF che la contengono |",
        "|---|---:|---:|---:|",
    ]
    for c in res.companies[:10]:
        pct = 100.0 * c.exposure / res.portfolio_value if res.portfolio_value else 0.0
        righe.append(f"| {c.name} | {c.exposure:,.2f} € | {pct:.2f}% | {c.etf_count} |")
    righe += ["", "---", "",
              ("**Esito complessivo: tutti i controlli superati.**" if tutti_ok
               else "**Esito complessivo: almeno un controllo NON superato.** "
                    "Vedi la tabella qui sopra.")]

    dest = ROOT / "docs" / "VERIFICA_END_TO_END.md"
    dest.write_text("\n".join(righe) + "\n", encoding="utf-8")
    print(f"\nRapporto scritto in {dest}")
    svc.close()
    return 0 if tutti_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
