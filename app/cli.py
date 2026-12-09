"""Interfaccia a riga di comando.

Utile per uso non interattivo, per il debug e per verificare il funzionamento
del motore senza la GUI (es. su un PC senza Qt).

Esempi:
    python main.py --cli --add IE00B4L5Y983=25000 --add IE00B5BMR087=15000 --analyse
    python main.py --cli --load portafoglio.json --refresh --export-dir C:\\export
    python main.py --cli --load portafoglio.json --offline --analyse
    python main.py --cli --providers
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from app.config import APP_VERSION, NOME_PROGRAMMA, SETTINGS, build_label, ensure_dirs
from app.i18n import N_, tr, tr_testo
from app.models.core import FetchStatus, Portfolio, PortfolioPosition
from app.providers.registry import VERIFICATION_MATRIX
from app.service import AppService, setup_logging
from app.utils import formato

_FRESH_LABEL = {"green": N_("AGGIORNATO"), "yellow": N_("ATTENZIONE"),
                "red": N_("DATI VECCHI"), "unknown": N_("DATA IGNOTA")}
#: livello del centro di controllo (valori di app.analytics.controllo.Livello)
_NOMI_LIVELLO = {"ok": N_("OK"), "attenzione": N_("ATTENZIONE"), "problema": N_("PROBLEMA")}


def _livello(valore: str) -> str:
    return tr(_NOMI_LIVELLO[valore]) if valore in _NOMI_LIVELLO else valore.upper()


def _fmt_money(v: float, cur: str = "EUR") -> str:
    # Formato della lingua in uso con caratteri ASCII: lo spazio non separabile
    # (migliaia in francese) diventava "?" nelle console Windows con codifica diversa.
    return formato.importo(v, cur).replace("\xa0", " ")


def print_providers() -> None:
    print("\n" + tr("MATRICE DI VERIFICA DEI PROVIDER - {nome} {build}", nome=NOME_PROGRAMMA,
                    build=tr_testo(build_label())))
    print(tr("(riflette test realmente eseguiti il 2026-09-12)") + "\n")
    for v in VERIFICATION_MATRIX:
        print(f"  {v.provider}")
        print(f"    {tr('Metodo'):18}: {tr_testo(v.method)}")
        print(f"    {tr('Fonte ufficiale'):18}: {tr_testo(v.official_source)}")
        print(f"    {tr('Holdings complete'):18}: {tr_testo(v.complete_holdings)}")
        print(f"    {tr('Data presente'):18}: {tr_testo(v.date_present)}")
        print(f"    {tr('Test reale'):18}: {tr_testo(v.real_test)}")
        print(f"    {tr('Fallback'):18}: {tr_testo(v.fallback)}\n")


def _parse_add(spec: str) -> PortfolioPosition:
    """'IE00B4L5Y983=25000' oppure 'IE00BMC38736=10000:smh' (hint provider)."""
    if "=" not in spec:
        raise argparse.ArgumentTypeError(tr("Formato non valido: {valore} (usa ISIN=IMPORTO)",
                                            valore=repr(spec)))
    isin, rest = spec.split("=", 1)
    hint = None
    if ":" in rest:
        rest, hint = rest.split(":", 1)
    from app.utils.parsing import is_valid_isin
    isin = isin.strip().upper()
    if not is_valid_isin(isin):
        raise argparse.ArgumentTypeError(tr("ISIN non valido: {isin}", isin=repr(isin)))
    # Dalla 1.7.0 le stesse regole della finestra "Aggiungi ETF": "25.000" e'
    # 25000 euro (prima diventava 25, mille volte meno) e i casi ambigui come
    # "25,000" vengono rifiutati invece di essere indovinati.
    from app.utils.parsing import parse_importo
    valore, errore = parse_importo(rest)
    if errore:
        # errore: gia' nella lingua in uso (parse_importo usa tr)
        raise argparse.ArgumentTypeError(tr("Importo non valido ({errore}): {valore}",
                                            errore=errore, valore=repr(rest)))
    try:
        return PortfolioPosition(isin=isin, amount=valore, provider_hint=hint)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(tr("Importo non valido: {valore}",
                                            valore=repr(rest))) from exc


def _parse_manual(spec: str) -> tuple[str, str]:
    """'ISIN=FILE' per --manual, con ISIN controllato (dalla 1.7.0)."""
    if "=" not in spec:
        raise argparse.ArgumentTypeError(tr("Formato non valido: {valore} (usa ISIN=FILE)",
                                            valore=repr(spec)))
    isin, path = spec.split("=", 1)
    from app.utils.parsing import is_valid_isin
    isin = isin.strip().upper()
    if not is_valid_isin(isin):
        raise argparse.ArgumentTypeError(tr("ISIN non valido: {isin}", isin=repr(isin)))
    if not path.strip():
        raise argparse.ArgumentTypeError(tr("File mancante: {valore} (usa ISIN=FILE)",
                                            valore=repr(spec)))
    return isin, path.strip()


def run(argv: list[str] | None = None) -> int:
    # il nome del file eseguibile (ImieiETF.exe, vedi build.spec) da scrivere davanti a --cli
    ap = argparse.ArgumentParser(prog="ImieiETF --cli",
                                 description=tr("Analisi look-through di un portafoglio ETF UCITS"))
    ap.add_argument("--add", action="append", default=[], type=_parse_add,
                    metavar=tr("ISIN=IMPORTO[:hint]"),
                    help=tr("aggiunge una posizione (ripetibile)"))
    ap.add_argument("--load", metavar="FILE.json", help=tr("carica un portafoglio salvato"))
    ap.add_argument("--save", metavar="FILE.json", help=tr("salva il portafoglio"))
    ap.add_argument("--refresh", action="store_true", help=tr("aggiorna i dati dalle fonti"))
    ap.add_argument("--force", action="store_true",
                    help=tr("forza il download ignorando la cache"))
    ap.add_argument("--offline", action="store_true", help=tr("usa solo la cache locale"))
    ap.add_argument("--analyse", action="store_true",
                    help=tr("esegue l'analisi e stampa i risultati"))
    ap.add_argument("--export-dir", metavar="DIR",
                    help=tr("esporta Excel (tabelle e grafici) + CSV nella cartella"))
    # Dalla 1.9.0 il formato predefinito dipende dalla lingua (in inglese "int")
    from app.i18n import lingua
    ap.add_argument("--csv-formato", choices=("it", "int"),
                    default="int" if lingua() == "en" else "it",
                    help=tr("formato dei CSV: it = europeo, punto e virgola e virgola decimale "
                            "(Excel in italiano, francese, tedesco, spagnolo); int = "
                            "internazionale, virgola e punto decimale (Excel in inglese, "
                            "Python, R). Predefinito: quello della lingua del programma"))
    ap.add_argument("--pdf", metavar="FILE.pdf", help=tr("produce il report PDF"))
    ap.add_argument("--manual", action="append", default=[], metavar="ISIN=FILE",
                    type=_parse_manual, help=tr("importa manualmente un file holdings"))
    ap.add_argument("--top", type=int, default=20,
                    help=tr("quante aziende mostrare (default 20)"))
    ap.add_argument("--providers", action="store_true",
                    help=tr("stampa la matrice di verifica"))
    ap.add_argument("--data-dir", action="store_true",
                    help=tr("stampa le cartelle dati e termina"))
    args = ap.parse_args(argv)

    if args.providers:
        print_providers()
        return 0
    if args.data_dir:
        for k, v in ensure_dirs().items():
            print(f"{k:12} {v}")
        return 0

    setup_logging()
    svc = AppService()
    try:
        if args.load:
            svc.load_portfolio(args.load)
            print(tr("Portafoglio caricato: {n} ETF", n=len(svc.portfolio.positions)))
        for pos in args.add:
            svc.add_position(pos.isin, pos.amount, pos.provider_hint)
        for isin, path in args.manual:
            for p in svc.portfolio.positions:
                if p.isin.upper() == isin:
                    p.manual_file = path
                    break
            else:
                svc.portfolio.positions.append(
                    PortfolioPosition(isin=isin, amount=0.0, manual_file=path))

        if not svc.portfolio.positions:
            print(tr("Nessuna posizione. Usa --add ISIN=IMPORTO oppure --load file.json"))
            return 2

        if args.save:
            print(tr("Salvato in"), svc.save_portfolio(args.save))

        if args.refresh or args.offline or args.analyse or args.export_dir or args.pdf:
            def progress(i, n, isin, msg):
                print(f"  [{i}/{n}] {isin}: {tr_testo(msg)}")
            print("\n" + tr("Aggiornamento dati..."))
            report = svc.refresh_all(force=args.force, offline=args.offline,
                                     progress=progress)
            try:
                svc.aggiorna_profili(progress=progress, force=args.force, offline=args.offline)
            except Exception as exc:                  # noqa: BLE001
                print(tr("Schede degli emittenti non aggiornate: {errore}",
                         errore=tr_testo(str(exc))))
            svc.aggiorna_ripartizioni(progress=progress, force=args.force, offline=args.offline)
            print()
            for isin, o in report.outcomes.items():
                mark = {FetchStatus.OK: tr("OK"), FetchStatus.MANUAL: tr("MANUALE"),
                        FetchStatus.CACHED_STALE: tr("CACHE"),
                        FetchStatus.SUSPECT: tr("SOSPETTO"),
                        FetchStatus.FAILED: tr("FALLITO"),
                        FetchStatus.NOT_SUPPORTED: tr("NO AUTO")}.get(o.status, "?")
                print(f"  {mark:8} {isin}  {tr_testo(o.message)[:110]}")

        if args.analyse or args.export_dir or args.pdf:
            res = svc.analyse()
            _print_result(res, args.top)
            _print_controllo(svc.controllo())
            if args.export_dir:
                SETTINGS.csv_format = args.csv_formato
                esito = svc.esporta_tutto(args.export_dir, sottocartella_datata=False)
                print("\n" + tr("Esportati {excel} e {n} file CSV in {cartella}",
                                excel=esito['excel'].name, n=len(esito['csv']),
                                cartella=esito['cartella']))
            if args.pdf:
                print(tr("Report PDF: {percorso}", percorso=svc.report_pdf(args.pdf)))
        return 0
    finally:
        svc.close()


def _print_controllo(ctl) -> None:
    """Centro di controllo in forma testuale: stato dei dati e avvisi."""
    from app.analytics.controllo import NOMI_PRIORITA, dettaglio_tradotto
    print("=" * 78)
    print(tr("CENTRO DI CONTROLLO"))
    print("=" * 78)
    print(f"  {tr('Stato generale'):21}: {_livello(ctl.livello_generale.value)}")
    print(f"  {tr('ETF in ordine'):21}: "
          + tr("{ok} su {totale} ({quota} del valore)", ok=ctl.n_ok, totale=len(ctl.etf),
               quota=f"{ctl.quota_valore_ok:.1f}%"))
    print(f"  {tr('Da controllare'):21}: {ctl.n_attenzione}   "
          f"{tr('Con problemi')}: {ctl.n_problema}")
    if ctl.controllo_piu_vecchio:
        print(f"  {tr('Controllo online'):21}: "
              + tr("dal {inizio} al {fine}", inizio=formato.data_ora(ctl.controllo_piu_vecchio),
                   fine=formato.data_ora(ctl.ultimo_controllo)))
    print()
    for s in ctl.etf:
        dd = formato.data(s.data_dati, tr("n.d."))
        ck = formato.data_ora_breve(s.ultimo_controllo, tr("mai"))
        print(f"  [{_livello(s.livello.value).lower():10}] {s.isin} {tr_testo(s.etichetta):30} "
              + tr("dati {data}  controllo {controllo}", data=dd, controllo=ck))
    if ctl.avvisi:
        print("\n  " + tr("AVVISI"))
        for a in ctl.avvisi:
            print(f"  - [{tr_testo(NOMI_PRIORITA[a.priorita]):7}] {tr_testo(a.titolo)}")
            if a.dettaglio:
                print(f"              {dettaglio_tradotto(a)[:150]}")
    print()


def _print_result(res, top: int) -> None:
    cur = res.currency
    print("\n" + "=" * 78)
    print(tr("DASHBOARD"))
    print("=" * 78)
    print(f"  {tr('Valore portafoglio'):34}: {_fmt_money(res.portfolio_value, cur)}")
    print(f"  {tr('Valore con look-through'):34}: {_fmt_money(res.analysed_value, cur)}")
    print(f"  {tr('Valore escluso'):34}: {_fmt_money(res.excluded_value, cur)}")
    print(f"  {tr('Numero ETF'):34}: {len(res.etfs)}")
    # 33 come nelle versioni precedenti (stesso testo in italiano)
    print(f"  {tr('Numero società'):33}: {res.n_companies}")
    print(f"  {tr('Numero titoli distinti'):34}: {len(res.securities)}")
    print(f"  {tr('Copertura aziende'):34}: {res.coverage_company:6.2f}%")
    print(f"  {tr('Copertura paesi'):34}: {res.coverage_country:6.2f}%")
    print(f"  {tr('Copertura settori'):34}: {res.coverage_sector:6.2f}%")
    print(f"  {tr('Cassa/derivati/partite tecniche'):34}: "
          f"{_fmt_money(res.non_security_exposure, cur)}")
    if res.oldest_holdings_date:
        print(f"  {tr('Holdings più vecchie'):33}: {formato.data(res.oldest_holdings_date)}")
    if res.newest_holdings_date:
        print(f"  {tr('Holdings più recenti'):33}: {formato.data(res.newest_holdings_date)}")

    print("\n" + "-" * 78)
    print(tr("FONTI DATI E FRESCHEZZA"))
    print("-" * 78)
    for e in res.etfs:
        lvl = SETTINGS.freshness.level(e.age_days, e.cadence)
        d = formato.data(e.holdings_date, tr("n.d."))
        age = tr("{n} gg", n=e.age_days) if e.age_days is not None else tr("n.d.")
        print(f"  {e.isin}  {(e.name or '')[:38]:38}")
        print(f"      {tr(_FRESH_LABEL[lvl]):12} "
              + tr("Holdings: {data}   Età dati: {eta}", data=d, eta=age))
        print("      " + tr("Provider: {emittente} | {metodo}",
                            emittente=e.provider or tr("n.d."),
                            metodo=tr_testo(e.method) if e.method else tr("n.d.")))
        print("      " + tr("Holdings: {n}  Somma pesi: {somma}  Copertura: az {aziende} / "
                            "paesi {paesi} / settori {settori}", n=e.n_holdings,
                            somma=f"{e.sum_weights:.2f}%", aziende=f"{e.coverage_company:.1f}%",
                            paesi=f"{e.coverage_country:.1f}%",
                            settori=f"{e.coverage_sector:.1f}%"))
        print("      " + tr("Stato: {stato}  {messaggio}", stato=e.status.value,
                            messaggio=tr_testo(e.message)[:90]))
        if e.source_url:
            print("      " + tr("Fonte: {url}", url=e.source_url[:110]))
        for w in e.warnings[:4]:
            print(f"      ! {tr_testo(w)[:110]}")
        print()

    print("-" * 78)
    print(tr("ESPOSIZIONE AZIENDE (prime {n})", n=top))
    print("-" * 78)
    from app.analytics.aggregation import company_weight
    for i, c in enumerate(res.companies[:top], start=1):
        print(f"  {i:3}. {c.name[:34]:34} {_fmt_money(c.exposure, cur):>18}  "
              f"{company_weight(res, c.exposure):6.3f}%  ETF:{c.etf_count}")
        if len(c.securities) > 1:
            for s in c.securities:
                print(f"         - {s.name[:30]:30} class {s.share_class or '-':>4} "
                      f"{_fmt_money(s.exposure, cur):>18}")

    print("\n" + "-" * 78)
    print(tr("ESPOSIZIONE GEOGRAFICA"))
    print("-" * 78)
    for b in res.countries[:25]:
        print(f"  {tr_testo(b.label)[:28]:28} {b.pct_of(res.portfolio_value):6.2f}%  "
              f"{_fmt_money(b.exposure, cur):>18}")

    print("\n" + "-" * 78)
    print(tr("ESPOSIZIONE SETTORIALE"))
    print("-" * 78)
    for b in res.sectors:
        print(f"  {tr_testo(b.label)[:28]:28} {b.pct_of(res.portfolio_value):6.2f}%  "
              f"{_fmt_money(b.exposure, cur):>18}")

    b = getattr(res, "bond", None)
    if b is not None and b.presente:
        from app.analytics.normalization import categoria_obbligazionaria_it, paese_it
        print("\n" + "-" * 78)
        print(tr("PARTE OBBLIGAZIONARIA (dalla 1.4.0)"))
        print("-" * 78)
        quota = 100.0 * b.valore / res.portfolio_value if res.portfolio_value else 0
        print(f"  {tr('Valore'):34}: {_fmt_money(b.valore, cur)}  "
              + tr("({quota} del portafoglio)", quota=f"{quota:.2f}%"))
        print(f"  {tr('Scomposto nei singoli titoli'):34}: "
              f"{_fmt_money(b.valore_analizzato, cur)}")
        if b.duration_media is not None:
            print(f"  {tr('Duration media (dichiarata)'):34}: "
                  + tr("{valore} anni (copertura {copertura})", valore=f"{b.duration_media:6.2f}",
                       copertura=f"{b.copertura_duration:.1f}%"))
        if b.rendimento_medio is not None:
            print(f"  {tr('Rendimento medio (dichiarato)'):34}: "
                  + tr("{valore} (copertura {copertura})", valore=f"{b.rendimento_medio:6.2f}%",
                       copertura=f"{b.copertura_rendimento:.1f}%"))
        if b.vita_residua_media is not None:
            print(f"  {tr('Vita residua media (calcolata)'):34}: "
                  + tr("{valore} anni (copertura {copertura})",
                       valore=f"{b.vita_residua_media:6.2f}",
                       copertura=f"{b.copertura_vita:.1f}%"))
        for titolo, voci, nome in ((tr("Paesi"), b.paesi, paese_it),
                                   (tr("Tipo di emittente"), b.categorie,
                                    categoria_obbligazionaria_it),
                                   (tr("Scadenze"), b.scadenze, str),
                                   (tr("Rating"), b.rating, str),
                                   (tr("Valute"), b.valute, str)):
            print(f"  {titolo}:")
            for v in voci[:12]:
                etichetta = tr_testo(nome(v.etichetta) or v.etichetta)
                print(f"    {etichetta[:34]:34} {b.quota_titoli(v.esposizione):6.2f}%  "
                      f"{_fmt_money(v.esposizione, cur):>18}")

    if res.warnings:
        print("\n" + "-" * 78)
        print(tr("AVVISI QUALITÀ DATI"))
        print("-" * 78)
        for w in res.warnings:
            print("  ! " + tr_testo(w))
    print()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(run())
