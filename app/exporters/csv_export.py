"""Export CSV. I file corrispondono esattamente a ciò che è mostrato a video.

Dalla 1.9.0 le intestazioni delle colonne, le etichette e i messaggi (paese,
settore, stato, avvisi...) e il LEGGIMI sono nella lingua dell'interfaccia.
Restano come sono i codici fissi che si possono filtrare (row_type,
exposure_basis, dimension, si/no...) e le celle numeriche, che seguono il
formato CSV scelto in Impostazioni.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from app.analytics.aggregation import BOND_NO_SECTOR, UNCLASSIFIED, AnalysisResult, company_weight
from app.config import NOME_PROGRAMMA
from app.exporters.celle import formato_corrente, scrivi_csv
from app.i18n import tr, tr_testo
from app.utils.formato import data as _data_utente, importo as _importo, percentuale as _percentuale
from app.analytics.normalization import paese_it, settore_it
from app.models.core import HoldingsSnapshot

CSV_FILES = ["companies.csv", "countries.csv", "sectors.csv", "etfs.csv",
             "holdings.csv", "data_sources.csv", "securities.csv", "contributions.csv"]
#: dalla 1.4.0, solo se il portafoglio contiene ETF obbligazionari
CSV_OBBLIGAZIONI = ["bond_breakdown.csv", "bonds.csv", "bond_etfs.csv"]


def _w(path: Path, header: list[str], rows) -> Path:
    # Dalla 1.7.0 ogni cella passa da celle.cella_csv: decimali con la virgola
    # (Excel italiano leggeva 19.800000 come 19.800.000), niente formule.
    return scrivi_csv(path, header, rows)


def export_companies(res: AnalysisResult, out: Path) -> Path:
    rows = []
    for c in res.companies:
        rows.append([
            c.name,
            ", ".join(c.tickers),
            ", ".join(c.isins),
            c.country or "",
            c.sector or "",
            f"{c.exposure:.2f}",
            f"{company_weight(res, c.exposure):.6f}",
            c.etf_count,
            ", ".join(sorted({x.etf_isin for x in c.contributions})),
        ])
    return _w(out / "companies.csv",
              ["company_name", "ticker", "security_isin", "country", "sector",
               "exposure_eur", "portfolio_weight", "etf_count", "source_etfs"],
              rows)


def export_securities(res: AnalysisResult, out: Path) -> Path:
    rows = []
    for s in res.securities:
        rows.append([
            s.name, s.ticker or "", s.security_isin or "", s.share_class or "",
            s.country or "", s.sector or "", s.asset_type.value,
            f"{s.exposure:.2f}", f"{company_weight(res, s.exposure):.6f}",
            s.etf_count, ", ".join(sorted({x.etf_isin for x in s.contributions})),
        ])
    return _w(out / "securities.csv",
              ["security_name", "ticker", "security_isin", "share_class",
               "country", "sector", "asset_type", "exposure_eur",
               "portfolio_weight", "etf_count", "source_etfs"], rows)


def _quota_classificata(buckets, esposizione: float) -> float:
    """Percentuale sui soli titoli classificati.

    È il denominatore che usano gli emittenti nelle loro tabelle (escludono
    cassa, derivati e non classificato e normalizzano a 100). Il programma
    espone entrambe le percentuali: quella sul capitale, che non nasconde
    nulla, e questa, che è confrontabile con la pagina ufficiale.
    """
    noto = sum(b.exposure for b in buckets
               if b.label not in (UNCLASSIFIED, BOND_NO_SECTOR))
    return 100.0 * esposizione / noto if noto else 0.0


def _righe_speciali(res: AnalysisResult) -> list[list]:
    """Dalla 1.6.0: righe che portano countries/sectors al 100% del portafoglio."""
    from app.analytics.contributi import righe_riconciliazione
    tot = res.portfolio_value
    return [[e, tr_testo(e), f"{v:.2f}", f"{100.0 * v / tot if tot else 0.0:.6f}", "",
             "reconciliation"]
            for e, v in righe_riconciliazione(res)]


def export_countries(res: AnalysisResult, out: Path) -> Path:
    rows = [[b.label, tr_testo(paese_it(b.label)), f"{b.exposure:.2f}",
             f"{b.pct_of(res.portfolio_value):.6f}",
             "" if b.label in (UNCLASSIFIED, BOND_NO_SECTOR)
             else f"{_quota_classificata(res.countries, b.exposure):.6f}",
             "unclassified" if b.label == UNCLASSIFIED else "category"]
            for b in res.countries] + _righe_speciali(res)
    return _w(out / "countries.csv",
              ["country", "paese", "exposure_eur", "portfolio_weight",
               "classified_weight", "row_type"], rows)


def export_sectors(res: AnalysisResult, out: Path) -> Path:
    rows = [[b.label, tr_testo(settore_it(b.label)), f"{b.exposure:.2f}",
             f"{b.pct_of(res.portfolio_value):.6f}",
             "" if b.label in (UNCLASSIFIED, BOND_NO_SECTOR)
             else f"{_quota_classificata(res.sectors, b.exposure):.6f}",
             {UNCLASSIFIED: "unclassified", BOND_NO_SECTOR: "not_applicable"}.get(b.label,
                                                                                "category")]
            for b in res.sectors] + _righe_speciali(res)
    return _w(out / "sectors.csv",
              ["sector", "settore", "exposure_eur", "portfolio_weight",
               "classified_weight", "row_type"], rows)


def export_contributions(res: AnalysisResult, out: Path, qualita: dict | None = None) -> Path:
    """Dalla 1.6.0: per ogni paese e settore, il contributo di ogni ETF.

    contribution_pp = 100 x peso dell'ETF nel portafoglio x peso della voce
    nell'ETF; share_of_category_pct = contributo / totale della voce. Le righe
    di una voce sommano alla sua portfolio_weight in countries.csv/sectors.csv.
    """
    from app.analytics.contributi import RIGHE_SPECIALI, contributi_categoria
    rows = []
    for dim, voci in (("country", [b.label for b in res.countries]),
                      ("sector", [b.label for b in res.sectors]),
                      ("reconciliation", list(RIGHE_SPECIALI))):
        dimensione = {"country": "paesi", "sector": "settori"}.get(dim, "speciale")
        for etichetta in voci:
            cat = contributi_categoria(res, dimensione, etichetta, qualita=qualita)
            for r in cat.righe:
                rows.append([dim, etichetta, tr_testo(cat.etichetta_it), r.isin, r.nome,
                             f"{r.peso_portafoglio:.6f}", f"{r.peso_nella_categoria:.6f}",
                             f"{r.contributo_pp:.6f}",
                             "" if r.quota_categoria is None else f"{r.quota_categoria:.6f}",
                             f"{r.esposizione:.2f}", _data(r.data_dati),
                             tr_testo(r.tipo_composizione), tr_testo(r.qualita), r.fonte])
    return _w(out / "contributions.csv",
              ["dimension", "label", "etichetta", "etf_isin", "etf_name",
               "etf_portfolio_weight_pct", "category_weight_in_etf_pct",
               "contribution_pp", "share_of_category_pct", "exposure_eur",
               "holdings_date", "composition_type", "data_quality", "source"],
              rows)


def export_etfs(res: AnalysisResult, out: Path, qualita: dict | None = None) -> Path:
    from app.analytics.composizione import DESCRIZIONI, tipo_composizione
    tot = res.portfolio_value
    rows = []
    for e in res.etfs:
        tipo = tipo_composizione(e.basket_kind)
        rows.append([
            e.isin, e.name, e.provider or "", f"{e.amount:.2f}",
            e.holdings_date.isoformat() if e.holdings_date else "",
            e.age_days if e.age_days is not None else "",
            e.n_holdings, f"{e.sum_weights:.4f}",
            f"{e.coverage_company:.4f}", f"{e.coverage_country:.4f}",
            f"{e.coverage_sector:.4f}",
            e.basket_kind.value, e.replication,
            "si" if e.lookthrough_reliable else "no",
            e.status.value, tr_testo(e.message),
            getattr(e, "asset_class", None) or "", getattr(e, "classe", "") or "",
            tr_testo(getattr(e, "classe_fonte", "") or ""),
            # dalla 1.6.0
            f"{100.0 * e.amount / tot if tot else 0.0:.6f}",
            f"{tr_testo(DESCRIZIONI[tipo].lettera)} {tr_testo(DESCRIZIONI[tipo].etichetta)}"
            if e.n_holdings else "",
            "economic_exposure" if e.lookthrough_reliable else "not_used_as_exposure",
            tr_testo((qualita or {}).get(e.isin, "")),
            e.checked_at.isoformat(timespec="seconds") if getattr(e, "checked_at", None) else "",
        ])
    return _w(out / "etfs.csv",
              ["etf_isin", "etf_name", "provider", "amount_eur",
               "holdings_date", "age_days", "n_holdings", "sum_weights_pct",
               "coverage_company_pct", "coverage_country_pct", "coverage_sector_pct",
               "basket_kind", "replication", "lookthrough_reliable", "status",
               "message", "asset_class_declared", "etf_class",
               "etf_class_source", "portfolio_weight_pct", "composition_type",
               "exposure_basis", "data_quality", "last_online_check"], rows)


def export_holdings(snapshots: dict[str, HoldingsSnapshot],
                    names: dict[str, str], out: Path) -> Path:
    """Dataset completo usato per i calcoli, con tracciabilità per riga."""
    rows = []
    for isin, snap in snapshots.items():
        for h in snap.holdings:
            rows.append([
                isin, names.get(isin, ""), snap.provider or "",
                h.name, h.security_isin or "", h.ticker or "", h.exchange or "",
                f"{h.weight:.8f}",
                h.country_raw or "", h.country_normalized or "",
                h.sector_raw or "", h.sector_normalized or "",
                h.asset_type.value,
                snap.holdings_date.isoformat() if snap.holdings_date else "",
                snap.download_timestamp.isoformat(timespec="seconds")
                if snap.download_timestamp else "",
                snap.source_url or "", snap.source_type.value,
                h.country_origin.value, h.sector_origin.value,
                _data(getattr(h, "maturity", None)), _num(getattr(h, "coupon", None)),
                getattr(h, "rating", None) or "", getattr(h, "bond_sector", None) or "",
            ])
    return _w(out / "holdings.csv",
              ["ETF_ISIN", "ETF_NAME", "PROVIDER", "HOLDING_NAME",
               "HOLDING_ISIN", "TICKER", "EXCHANGE", "WEIGHT", "COUNTRY_RAW",
               "COUNTRY_NORMALIZED", "SECTOR_RAW", "SECTOR_NORMALIZED",
               "ASSET_TYPE", "HOLDINGS_DATE", "DOWNLOAD_TIMESTAMP", "SOURCE_URL",
               "SOURCE_TYPE", "COUNTRY_ORIGIN", "SECTOR_ORIGIN", "MATURITY",
               "COUPON_PCT", "RATING", "BOND_ISSUER_TYPE"], rows)


def _data(d) -> str:
    return d.isoformat() if d else ""


def _num(x, cifre: int = 4) -> str:
    return "" if x is None else f"{x:.{cifre}f}"


def export_bonds(res: AnalysisResult, out: Path) -> list[Path]:
    """La parte obbligazionaria (dalla 1.4.0): ripartizioni, titoli, ETF."""
    from app.analytics.normalization import categoria_obbligazionaria_it
    b = getattr(res, "bond", None)
    if b is None or not getattr(b, "presente", False):
        return []
    tot = res.portfolio_value
    traduci = {"paesi": paese_it, "categorie": categoria_obbligazionaria_it}
    rows = []
    for dimensione, nome in (("paesi", "country"), ("categorie", "issuer_type"),
                             ("scadenze", "maturity_bucket"), ("rating", "rating"),
                             ("valute", "currency")):
        for v in getattr(b, dimensione):
            rows.append([nome, v.etichetta,
                         tr_testo(traduci.get(dimensione, str)(v.etichetta)),
                         f"{v.esposizione:.2f}", f"{b.quota_titoli(v.esposizione):.6f}",
                         f"{100.0 * v.esposizione / tot if tot else 0.0:.6f}"])
    paths = [_w(out / "bond_breakdown.csv",
                ["dimension", "label", "etichetta", "exposure_eur",
                 "bonds_weight", "portfolio_weight"], rows)]
    rows = []
    for t in b.titoli:
        rows.append([t.nome, t.isin or "", t.paese or "", t.categoria or "",
                     _num(t.cedola), _data(t.scadenza), t.rating or "",
                     tr_testo(t.classe_rating or ""),
                     t.valuta or "", f"{t.esposizione:.2f}",
                     f"{b.quota_titoli(t.esposizione):.6f}",
                     f"{100.0 * t.esposizione / tot if tot else 0.0:.6f}", t.n_etf,
                     ", ".join(sorted({c.etf_isin for c in t.contributi})),
                     "si" if t.dati_completati else "no"])
    paths.append(_w(out / "bonds.csv",
                    ["bond_name", "bond_isin", "issuer_country", "issuer_type",
                     "coupon_pct", "maturity", "rating", "rating_class",
                     "currency", "exposure_eur", "bonds_weight",
                     "portfolio_weight", "etf_count", "source_etfs",
                     "data_from_other_issuers"], rows))
    rows = []
    for e in b.etf:
        rows.append([e.isin, e.nome, f"{e.importo:.2f}", "si" if e.incluso else "no",
                     _data(e.data_posizioni), e.n_titoli, _num(e.quota_titoli),
                     _num(e.vita_residua), _num(e.copertura_vita), _num(e.cedola_media),
                     _num(e.duration), _num(e.rendimento), _data(e.data_metriche),
                     tr_testo(e.fonte_metriche or "")])
    paths.append(_w(out / "bond_etfs.csv",
                    ["etf_isin", "etf_name", "amount_eur", "lookthrough",
                     "holdings_date", "n_bonds", "bonds_pct",
                     "residual_life_years_calc", "residual_life_coverage",
                     "avg_coupon_pct_calc", "duration_declared", "yield_declared_pct",
                     "metrics_date", "metrics_source"], rows))
    return paths


def export_data_sources(res: AnalysisResult, out: Path, qualita: dict | None = None) -> Path:
    from app.analytics.composizione import DESCRIZIONI, tipo_composizione
    rows = []
    for e in res.etfs:
        tipo = DESCRIZIONI[tipo_composizione(e.basket_kind)]
        rows.append([
            e.name, e.isin, e.provider or "", e.method or "",
            e.holdings_date.isoformat() if e.holdings_date else "",
            e.download_timestamp.isoformat(timespec="seconds")
            if e.download_timestamp else "",
            e.source_url or "", e.source_type or "",
            e.n_holdings, f"{e.sum_weights:.4f}", e.status.value,
            e.file_hash or "", e.raw_path or "",
            " | ".join(tr_testo(w) for w in e.warnings),
            # dalla 1.6.0
            e.checked_at.isoformat(timespec="seconds") if getattr(e, "checked_at", None) else "",
            f"{tr_testo(tipo.lettera)} {tr_testo(tipo.etichetta)}" if e.n_holdings else "",
            e.replication, tr_testo((qualita or {}).get(e.isin, "")), tr_testo(e.message or ""),
        ])
    return _w(out / "data_sources.csv",
              ["ETF", "ISIN", "Provider", "Holdings date", "Download date",
               "Source URL", "Source type", "N holdings", "Sum weights",
               "Status", "File hash", "Raw file", "Warnings",
               "Last online check", "Composition type", "Replication",
               "Data quality", "Status message"],
              [[r[0], r[1], r[2], r[4], r[5], r[6], r[7], r[8], r[9], r[10],
                r[11], r[12], r[13], r[14], r[15], r[16], r[17], r[18]] for r in rows])


def export_all(res: AnalysisResult, snapshots: dict[str, HoldingsSnapshot],
               out_dir: str | Path, *, qualita: dict | None = None) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    names = {e.isin: e.name for e in res.etfs}
    paths = [
        export_companies(res, out),
        export_securities(res, out),
        export_countries(res, out),
        export_sectors(res, out),
        export_etfs(res, out, qualita),
        export_holdings(snapshots, names, out),
        export_data_sources(res, out, qualita),
        export_contributions(res, out, qualita),
    ]
    paths += export_bonds(res, out)
    b = getattr(res, "bond", None)
    parte_obb = ""
    if b is not None and getattr(b, "presente", False):
        parte_obb = (
            tr("Parte azionaria: {azioni}; parte obbligazionaria: {obbligazioni}.",
               azioni=_importo(res.equity_base, res.currency),
               obbligazioni=_importo(b.valore, res.currency)) + "\n"
            + tr("Le coperture e i file countries/sectors/companies riguardano la parte\n"
                 "azionaria; la parte obbligazionaria è in bond_breakdown.csv (paese e\n"
                 "tipo dell'emittente, fasce di scadenza, rating, valute), bonds.csv (le\n"
                 "singole obbligazioni) e bond_etfs.csv (gli ETF obbligazionari, con duration\n"
                 "e rendimento DICHIARATI dagli emittenti).") + "\n\n")
    fmt = formato_corrente()
    if fmt.decimale == ",":
        formato = tr(
            "FORMATO EUROPEO (scelto in Impostazioni): colonne separate da punto e\n"
            "virgola, numeri con la VIRGOLA decimale e nessun separatore delle migliaia\n"
            "(19,8 = diciannove virgola otto), come li legge Excel in italiano, francese,\n"
            "tedesco o spagnolo con un doppio clic sul file. Per leggere i file con un\n"
            "altro programma: separatore ';', separatore decimale ','.") + "\n"
    else:
        formato = tr(
            "FORMATO INTERNAZIONALE (scelto in Impostazioni): colonne separate da\n"
            "virgola, numeri con il PUNTO decimale e nessun separatore delle migliaia\n"
            "(19.8 = diciannove virgola otto). È il formato standard per Excel in\n"
            "inglese, Python (pandas.read_csv), R (read.csv) e i database. Excel in\n"
            "italiano (o francese, tedesco, spagnolo) NON lo legge bene con un doppio\n"
            "clic: usa Dati > Da testo/CSV oppure scegli il formato europeo in\n"
            "Impostazioni.") + "\n"
    ora = datetime.now()
    # I nomi delle colonne citati nel testo sono quelli delle intestazioni (anche tradotte).
    readme = out / tr("LEGGIMI_export.txt")
    readme.write_text(
        tr("Export {programma}", programma=NOME_PROGRAMMA) + "\n"
        + tr("Generato il: {data}", data=f"{_data_utente(ora)} {ora:%H:%M:%S}") + "\n"
        + tr("Valore portafoglio: {valore}",
             valore=_importo(res.portfolio_value, res.currency)) + "\n"
        + tr("Valore con look-through utilizzabile: {valore}",
             valore=_importo(res.analysed_value, res.currency)) + "\n"
        + tr("Valore escluso (fonte fallita o look-through non affidabile): {valore}",
             valore=_importo(res.excluded_value, res.currency)) + "\n"
        + tr("Copertura aziende: {copertura}",
             copertura=_percentuale(res.coverage_company)) + "\n"
        + tr("Copertura paesi: {copertura}", copertura=_percentuale(res.coverage_country)) + "\n"
        + tr("Copertura settori: {copertura}",
             copertura=_percentuale(res.coverage_sector)) + "\n\n"
        + parte_obb
        + tr("I pesi NON sono normalizzati a 100%: le percentuali sono calcolate sul\n"
             "valore totale del portafoglio, quindi la quota non classificata resta\n"
             "visibile.") + "\n\n"
        + formato
        + tr("Codifica: UTF-8 con BOM. Le date sono AAAA-MM-GG. Un testo che inizia\n"
             "con = + - @ è preceduto da un apostrofo, perché Excel non lo prenda per\n"
             "una formula.") + "\n\n"
        + tr("Dalla 1.6.0:") + "\n"
        + tr("- countries.csv e sectors.csv hanno la colonna {colonna}: 'category' (voce),\n"
             "  'unclassified' (titolo senza paese/settore dichiarato), 'not_applicable'\n"
             "  (obbligazioni senza settore GICS), 'reconciliation' (liquidità e derivati,\n"
             "  quota non elencata nei file, ETF non scomponibili, parte obbligazionaria).\n"
             "  Tutte le righe insieme sommano al valore totale del portafoglio.",
             colonna="row_type") + "\n"
        + tr("- contributions.csv: per ogni paese e settore, il contributo di ogni ETF\n"
             "  ({colonna} = 100 x peso dell'ETF x peso della voce nell'ETF).",
             colonna="contribution_pp") + "\n"
        + tr("- etfs.csv e data_sources.csv: tipo di composizione (B titoli detenuti,\n"
             "  D paniere sostitutivo, E collaterale...), base dell'esposizione, qualità\n"
             "  dei dati, ultimo controllo online. Gli ETF con {colonna}\n"
             "  'not_used_as_exposure' (sintetici, ibridi, senza dati) non sono scomposti.",
             colonna="exposure_basis") + "\n",
        encoding="utf-8-sig")       # con BOM: il Blocco note lo apre bene con gli accenti
    paths.append(readme)
    return paths


def export_controllo(ctl, out_dir: str | Path) -> Path:
    """Stato dei dati per ETF + avvisi (lo stesso contenuto del centro di controllo)."""
    from app.analytics.controllo import NOMI_PRIORITA, dettaglio_tradotto
    out = Path(out_dir)
    rows = []
    for s in ctl.etf:
        rows.append(["etf", s.isin, s.nome, s.emittente, f"{s.importo:.2f}",
                     s.data_dati.isoformat() if s.data_dati else "",
                     "" if s.eta_giorni is None else s.eta_giorni,
                     s.cadenza,
                     s.ultimo_controllo.isoformat(timespec="seconds") if s.ultimo_controllo else "",
                     s.stato.value, s.livello.value, "si" if s.escluso else "no",
                     tr_testo(s.dettaglio)])
    for a in ctl.avvisi:
        rows.append(["avviso", a.isin or "", tr_testo(a.titolo), "", "", "", "", "", "",
                     tr_testo(NOMI_PRIORITA[a.priorita]), tr_testo(a.categoria), "",
                     dettaglio_tradotto(a), tr_testo(a.azione)])
    return _w(out / "controllo.csv",
              ["tipo", "etf_isin", "nome_o_titolo", "emittente", "importo",
               "data_dati", "eta_giorni", "cadenza", "ultimo_controllo_online",
               "stato_o_priorita", "livello_o_categoria", "escluso",
               "dettaglio", "cosa_fare"], rows)


#: dalla 1.5.0
CSV_150 = ["costs.csv", "areas.csv", "factors.csv", "targets.csv", "changes.csv"]


def export_150(dati, out_dir: str | Path) -> list[Path]:
    """Costi, aree e mercati, fattori, obiettivi e variazioni (solo quelli disponibili)."""
    out = Path(out_dir)
    paths: list[Path] = []
    c = getattr(dati, "costi", None)
    if c is not None:
        paths.append(_w(out / "costs.csv",
                        ["etf_isin", "etf_name", "amount_eur", "ter_pct",
                         "annual_cost_eur", "ter_source", "read_on"],
                        [[x.isin, x.nome, _num(x.importo, 2), _num(x.ter, 4),
                          _num(x.costo_annuo, 2), tr_testo(x.fonte), _data(x.letto_il)]
                         for x in c.voci]))
    base = dati.res.equity_base if dati.res is not None else 0.0
    if getattr(dati, "aree", None):
        righe = []
        for gruppo, voci in (("area", dati.aree), ("market", dati.mercati),
                             ("bond_area", dati.aree_obbligazioni)):
            b = base if gruppo != "bond_area" else (dati.bond.valore if dati.bond else 0.0)
            for x in voci or []:
                righe.append([gruppo, tr_testo(x.etichetta), _num(x.esposizione, 2),
                              _num(x.pct_di(b), 4), ", ".join(p for p, _e in x.paesi[:10])])
            if gruppo != "bond_area":
                for etichetta, euro in getattr(dati, "aree_resto", None) or []:
                    righe.append([gruppo, tr_testo(etichetta), _num(euro, 2),
                                  _num(100 * euro / b if b else 0.0, 4), ""])
        paths.append(_w(out / "areas.csv",
                        ["grouping", "label", "exposure_eur", "pct_of_part",
                         "countries"], righe))
    f = getattr(dati, "fattori", None)
    if f is not None and f.etf:
        paths.append(_w(out / "factors.csv",
                        ["etf_isin", "etf_name", "equity_eur", "index",
                         "index_source", "size", "style", "esg", "pe", "pb",
                         "pe_type", "pe_basis", "valuation_date"],
                        [[x.isin, x.nome, _num(x.valore_azionario, 2), x.indice or "",
                          tr_testo(x.fonte_indice), tr_testo(x.dimensione), tr_testo(x.stile),
                          "yes" if x.esg else "no", _num(x.pe, 2), _num(x.pb, 2),
                          tr_testo(x.tipo_pe or ""), tr_testo(x.base_pe or ""),
                          _data(x.data_pe)] for x in f.etf]))
    e = getattr(dati, "obiettivi", None)
    if e is not None and getattr(e, "confronti", None):
        righe = []
        for conf in e.confronti:
            for x in conf.voci:
                righe.append([conf.livello, x.chiave, tr_testo(x.etichetta), _num(x.attuale, 2),
                              _num(x.pct_attuale, 4), _num(x.pct_obiettivo, 4),
                              _num(x.scostamento, 4), _num(x.euro_per_obiettivo, 2),
                              "yes" if x.fuori_tolleranza(e.tolleranza) else "no"])
        paths.append(_w(out / "targets.csv",
                        ["level", "key", "label", "current_eur",
                         "current_pct", "target_pct", "deviation_points",
                         "eur_to_target", "outside_tolerance"], righe))
    vp = getattr(dati, "variazioni", None)
    var_etf = getattr(dati, "variazioni_etf", {}) or {}
    if vp is not None or var_etf:
        righe = []
        if vp is not None:
            for gruppo, voci in (("etf_weight", vp.pesi_etf), ("part", vp.parti),
                                 ("top10_in", vp.entrate_primi), ("top10_out", vp.uscite_primi),
                                 ("company", vp.aziende), ("country", vp.paesi),
                                 ("sector", vp.settori)):
                for d in voci:
                    righe.append(["portfolio", vp.giorno_prima, vp.giorno_dopo, gruppo,
                                  tr_testo(d.etichetta) if gruppo == "part" else d.etichetta,
                                  _num(d.prima, 4), _num(d.dopo, 4), _num(d.diff, 4)])
        for isin, lista in var_etf.items():
            v = lista[0]
            for m in v.maggiori:
                righe.append([isin, _data(v.data_prima), _data(v.data_dopo), "holding",
                              m.nome, _num(m.peso_prima, 4), _num(m.peso_dopo, 4),
                              _num(m.differenza, 4)])
        paths.append(_w(out / "changes.csv",
                        ["scope", "date_before", "date_after", "group",
                         "label", "before_pct", "after_pct", "change_points"],
                        righe))
    return paths
