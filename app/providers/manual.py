"""Import manuale: rete di sicurezza universale.

Permette di caricare un file holdings CSV o XLSX scaricato a mano dal sito
dell'emittente, con mappatura delle colonne scelta dall'utente.
Funziona per QUALSIASI provider, anche quelli non automatizzabili
(Invesco, Vanguard, UBS, HSBC, Franklin Templeton, ...).
"""
from __future__ import annotations

import csv
import html
import io
import logging
import re
from datetime import date, datetime
from pathlib import Path

from app.analytics.normalization import normalize_country, normalize_sector
from app.data_quality.validation import classify_basket
from app.i18n import N_
from app.models.core import (
    DataOrigin, ETFMetadata, Holding, HoldingsSnapshot, ReplicationMethod, SourceType,
)
from app.providers.base import ETFProvider, ProviderError, SourceCandidate
from app.utils.parsing import (
    WeightUnit, apply_weight_unit, classify_asset_type, is_valid_isin, parse_date,
    parse_number, separatore_decimale,
)
from app.utils.xlsxread import find_header_row, header_map, read_sheet_rows

log = logging.getLogger(__name__)

#: nomi colonna riconosciuti automaticamente (tutti minuscoli)
AUTO_COLUMNS = {
    "name": ["name", "security name", "holding", "holding name", "issue name",
             "description", "denominazione", "nome", "titolo", "instrument"],
    "isin": ["isin", "isin code", "security isin", "codice isin"],
    "ticker": ["ticker", "symbol", "bloomberg ticker", "security ticker"],
    "weight": ["weight", "weight (%)", "weighting", "% of market value",
               "percent of fund", "% weight", "peso", "peso (%)", "wgt",
               "holding percent", "% of net assets", "portfolio weight",
               # intestazioni italiane realmente osservate (CSV iShares it_IT)
               "ponderazione", "ponderazione (%)", "ponderazione %"],
    "country": ["country", "location", "trade country name", "country of risk",
                "countryofrisk", "paese", "iso", "domicile", "area geografica"],
    "sector": ["sector", "sector classification", "industry classification",
               "gics sector", "settore", "sectorname"],
    "currency": ["currency", "cur", "market currency", "valuta"],
    "asset_type": ["asset class", "type", "type of security", "asset type",
                   "assetgroup", "tipo"],
    "shares": ["shares", "number of shares", "quantity", "units held", "quantita",
               "nominale"],
    "market_value": ["market value", "base market value", "marketvaluebase",
                     "valore di mercato"],
    "sedol": ["sedol"],
    "cusip": ["cusip"],
}

#: Dalla 1.11.0: nomi colonna validi SOLO se l'intestazione è esattamente questa
#: ("Security" è il nome del titolo nei file UBS, ma dentro "Security ISIN" no).
SOLO_ESATTI = {
    "name": ["security", "securities", "constituent", "constituent name", "security description"],
}

_FILE_CON_ISIN = re.compile(r"(?i)constituent[_\- ]+([A-Z]{2}[A-Z0-9]{9}\d)")


def sniff_delimiter(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in [",", ";", "\t", "|"]}
        return max(counts, key=counts.get) or ","


#: Entita' HTML che alcuni emittenti lasciano nei CSV (iShares it_IT scrive
#: "Ticker dell&#39;emittente"). Solo forme complete con il punto e virgola:
#: "AT&T" o "S&P 500" restano intatti.
_ENTITA = re.compile(r"&(?:#\d{1,6}|#[xX][0-9a-fA-F]{1,6}|amp|quot|apos|lt|gt|nbsp);")


def _decodifica_entita(cella):
    if isinstance(cella, str) and "&" in cella:
        return _ENTITA.sub(lambda m: html.unescape(m.group(0)), cella)
    return cella


#: Intestazione dei file Excel 97-2003 (.xls, formato OLE2).
_OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def read_table(path: str | Path) -> tuple[list[list], str]:
    """Legge CSV/TXT, XLSX, XLS o una tabella HTML salvata come .xls; (righe, formato).

    Dalla 1.5.0 anche .xls (molti emittenti, per esempio HSBC, pubblicano le
    posizioni in questo formato) e le pagine web con estensione .xls: prima un
    file .xls veniva letto come testo e diventava una tabella senza senso.
    """
    p = Path(path)
    data = p.read_bytes()
    if not data:
        raise ProviderError(N_("Il file è vuoto."))
    if data[:2] == b"PK":
        rows, _sheet = read_sheet_rows(data)
        return rows, "xlsx"
    if data[:8] == _OLE2:
        try:
            import xlrd
            wb = xlrd.open_workbook(file_contents=data)
        except Exception as exc:                      # noqa: BLE001
            raise ProviderError(N_("File .xls non leggibile: {errore}").format(
                errore=exc)) from exc
        sh = wb.sheet_by_index(0)
        righe = []
        for r in range(sh.nrows):
            riga = []
            for c in range(sh.ncols):
                cella = sh.cell(r, c)
                if cella.ctype == xlrd.XL_CELL_DATE:
                    # le date restano date (prima erano il numero seriale di Excel)
                    try:
                        riga.append(xlrd.xldate.xldate_as_datetime(cella.value, wb.datemode).date())
                        continue
                    except Exception:                 # noqa: BLE001
                        pass
                riga.append(cella.value)
            righe.append(riga)
        return righe, "xls"
    from app.utils.parsing import decodifica_testo
    text = decodifica_testo(data)
    if text is None:
        raise ProviderError(N_("File non leggibile: codifica non riconosciuta."))
    if re.search(r"<table", text[:20000], re.I):
        from app.importazione.broker import _da_html
        righe = _da_html(text)
        if righe:
            return righe, "html"
    delim = sniff_delimiter(text[:4000])
    try:
        rows = [[_decodifica_entita(c) for c in r]
                for r in csv.reader(io.StringIO(text), delimiter=delim)]
    except csv.Error as exc:
        raise ProviderError(N_("Il file non è un CSV leggibile ({errore}).").format(
            errore=exc)) from exc
    return rows, "csv"


def auto_mapping(header: list) -> dict[str, int]:
    """Propone una mappatura colonna-logica -> indice, dai nomi di intestazione."""
    hmap = header_map(header)
    out: dict[str, int] = {}
    for field, aliases in AUTO_COLUMNS.items():
        for a in aliases + SOLO_ESATTI.get(field, []):
            if a in hmap:
                out[field] = hmap[a]
                break
        if field in out:
            continue
        for a in aliases:
            # Dalla 1.7.0 i nomi corti ("cur", "iso", "wgt") valgono solo se esatti:
            # "cur" trovato dentro "Security Name" metteva il nome dell'azienda
            # al posto della valuta.
            if len(a) < 4:
                continue
            for k, v in hmap.items():
                if a in k:
                    out[field] = v
                    break
            if field in out:
                break
    return out


def guess_header_row(rows: list[list], limit: int = 30) -> int:
    """Riga con il maggior numero di intestazioni riconosciute."""
    best, best_score = 0, -1
    for i, row in enumerate(rows[:limit]):
        score = len(auto_mapping(row))
        if score > best_score:
            best, best_score = i, score
    return best


_PAROLA_TOTALE = re.compile(r"^\s*(?:grand\s+)?(?:total[ei]?|summe|gesamt|somma)\b", re.I)
_SOLO_TOTALE = re.compile(r"^\s*(?:grand\s+)?(?:total[ei]?|summe|gesamt|somma)\s*[:.]?\s*$", re.I)


def _riga_totale(nome: str, peso: float, ha_isin: bool) -> bool:
    """Riga "Totale" in fondo al file (dalla 1.7.0 non diventa un titolo).

    Una società vera che si chiama così ("Total SA") ha un ISIN valido o un
    peso piccolo: resta. Si toglie solo una riga senza ISIN che è soltanto
    "Totale" oppure inizia con "Totale" e pesa quasi il 100%.
    """
    if ha_isin or not _PAROLA_TOTALE.match(nome):
        return False
    return bool(_SOLO_TOTALE.match(nome)) or abs(peso) >= 95.0


def build_snapshot(etf_isin: str, rows: list[list], header_row: int,
                   mapping: dict[str, int], *, holdings_date: date | None = None,
                   source_path: str | None = None,
                   etf_name: str | None = None) -> HoldingsSnapshot:
    """Costruisce lo snapshot dalle righe e dalla mappatura scelta."""
    i_name = mapping.get("name")
    i_wt = mapping.get("weight")
    if i_name is None or i_wt is None:
        raise ProviderError(N_("Mappatura incompleta: servono almeno 'name' e 'weight'."))

    def g(row, idx):
        return row[idx] if idx is not None and idx < len(row) else None

    # Dalla 1.7.0 il separatore decimale si decide sull'intera colonna: in un
    # file italiano "0,012" o "1,234" (pesi a tre decimali) si leggevano come
    # 12 e 1234 (migliaia), cioe' mille volte di piu'.
    corpo = rows[header_row + 1:]
    sep = {campo: separatore_decimale(g(r, mapping.get(campo)) for r in corpo)
           for campo in ("weight", "shares", "market_value")}

    raw = []
    totali = 0
    for row in corpo:
        name = g(row, i_name)
        w = parse_number(g(row, i_wt), decimale=sep["weight"])
        if not name or w is None:
            continue
        sid = str(g(row, mapping.get("isin")) or "").strip().upper()
        if _riga_totale(str(name), w, is_valid_isin(sid)):
            totali += 1
            continue
        raw.append((row, str(name).strip(), w))
    if not raw:
        raise ProviderError(N_("Nessuna riga utilizzabile con la mappatura indicata."))

    # Requisito 40: l'unita' dei pesi si dichiara, non si indovina. L'import
    # manuale e' l'unico caso in cui NON si puo' dichiarare, perche' il file
    # arriva da chissa' dove: qui si deduce dalla scala dei valori, ma la
    # deduzione viene SCRITTA fra gli avvisi invece di restare implicita.
    weights, note_pesi = apply_weight_unit([w for _, _, w in raw], WeightUnit.UNKNOWN)
    holdings: list[Holding] = []
    for (row, name, _), w in zip(raw, weights):
        cty_raw = g(row, mapping.get("country"))
        sec_raw = g(row, mapping.get("sector"))
        cty_n = normalize_country(cty_raw)
        sec_n = normalize_sector(sec_raw)
        sid = str(g(row, mapping.get("isin")) or "").strip().upper() or None
        holdings.append(Holding(
            etf_isin=etf_isin, name=name, weight=float(w or 0.0),
            security_isin=sid if is_valid_isin(sid) else None,
            ticker=(str(g(row, mapping.get("ticker"))).strip()
                    if g(row, mapping.get("ticker")) else None),
            country_raw=str(cty_raw) if cty_raw else None, country_normalized=cty_n,
            sector_raw=str(sec_raw) if sec_raw else None, sector_normalized=sec_n,
            asset_type=classify_asset_type(g(row, mapping.get("asset_type")), name=name),
            currency=(str(g(row, mapping.get("currency"))).strip()
                      if g(row, mapping.get("currency")) else None),
            shares=parse_number(g(row, mapping.get("shares")), decimale=sep["shares"]),
            market_value=parse_number(g(row, mapping.get("market_value")),
                                      decimale=sep["market_value"]),
            sedol=(str(g(row, mapping.get("sedol"))).strip()
                   if g(row, mapping.get("sedol")) else None),
            cusip=(str(g(row, mapping.get("cusip"))).strip()
                   if g(row, mapping.get("cusip")) else None),
            country_origin=DataOrigin.NORMALIZED if cty_n else (
                DataOrigin.PROVIDER if cty_raw else DataOrigin.MISSING),
            sector_origin=DataOrigin.NORMALIZED if sec_n else (
                DataOrigin.PROVIDER if sec_raw else DataOrigin.MISSING),
        ))

    snap = HoldingsSnapshot(
        etf_isin=etf_isin, holdings=holdings, holdings_date=holdings_date,
        download_timestamp=datetime.now(), source_url=source_path,
        source_type=SourceType.MANUAL_IMPORT, provider=N_("Import manuale"),
        method=N_("File holdings importato manualmente dall'utente"),
    )
    kind, notes = classify_basket(snap, ReplicationMethod.UNKNOWN,
                                  benchmark_hint=getattr(snap, 'etf_name', None))
    snap.basket_kind = kind
    snap.warnings.extend(notes)
    snap.warnings.extend(note_pesi)
    if totali:
        snap.warnings.append(
            N_("Riga di totale del file esclusa (non è un titolo).") if totali == 1
            else N_("{n} righe di totale del file escluse (non sono titoli).").format(n=totali))
    if holdings_date is None:
        snap.warnings.append(N_(
            "Data delle holdings non indicata per l'import manuale: inseriscila "
            "manualmente, altrimenti la freschezza del dato non è verificabile."))
    from app.models.core import FetchStatus
    snap.status = FetchStatus.MANUAL
    if etf_name:
        snap.message = N_("Nome fondo dal file: {nome}").format(nome=etf_name)
        snap.provider = snap.provider or N_("Import manuale")
        setattr(snap, "etf_name_from_file", etf_name)
    return snap


class ManualProvider(ETFProvider):
    """Provider di fallback: non scarica nulla, legge il file indicato dall'utente."""

    key = "manual"
    display_name = N_("Import manuale")
    verified = True
    verification_note = N_("Rete di sicurezza: nessuna rete, legge il file fornito dall'utente.")

    def resolve_etf(self, isin: str, hint: str | None = None) -> ETFMetadata | None:
        return ETFMetadata(isin=isin.strip().upper(), provider=self.display_name,
                           provider_key="manual")

    def discover_holdings_source(self, meta: ETFMetadata) -> list[SourceCandidate]:
        return []

    def fetch_and_parse(self, meta: ETFMetadata, cand: SourceCandidate) -> HoldingsSnapshot:
        raise ProviderError(N_("L'import manuale si effettua dalla finestra dedicata."))

    # ------------------------------------------------------------------ API
    @staticmethod
    def import_file(etf_isin: str, path: str | Path, *,
                    header_row: int | None = None,
                    mapping: dict[str, int] | None = None,
                    holdings_date: date | None = None,
                    meta: ETFMetadata | None = None) -> HoldingsSnapshot:
        controlla_nome_file(etf_isin, path)
        rows, fmt = read_table(path)
        if not rows:
            raise ProviderError(N_("Il file non contiene righe."))
        # Dalla 1.11.0 il file delle posizioni Xtrackers (DWS) si legge con il suo
        # parser, verificato sul file vero (unità dei pesi dichiarata, rating).
        if fmt == "xlsx" and formato_riconosciuto(rows) == "xtrackers":
            return importa_file_xtrackers(etf_isin, path, holdings_date=holdings_date, meta=meta)
        hr = header_row if header_row is not None else guess_header_row(rows)
        mp = mapping if mapping is not None else auto_mapping(rows[hr])
        if holdings_date is None:
            from app.utils.xlsxread import key_value_above
            kv = key_value_above(rows, hr)
            for k, v in kv.items():
                if "as of" in k or "data" in k or "date" in k:
                    holdings_date = parse_date(v)
                    if holdings_date:
                        break
        from app.utils.xlsxread import key_value_above as _kv
        kv2 = _kv(rows, hr)
        etf_name = None
        for k, v in kv2.items():
            if "fund name" in k or "nome fondo" in k or k == "etf":
                etf_name = str(v).strip()
                break
        return build_snapshot(etf_isin, rows, hr, mp, holdings_date=holdings_date,
                              source_path=str(path), etf_name=etf_name)


# ------------------------------------------------------------------ dalla 1.11.0
def formato_riconosciuto(rows: list[list]) -> str | None:
    """Formato di un emittente riconosciuto dalle intestazioni ("xtrackers") o None."""
    from app.providers.xtrackers import e_file_dws
    try:
        return "xtrackers" if e_file_dws(rows) else None
    except Exception:                                 # noqa: BLE001 - file strano
        return None


def isin_dal_nome_file(path: str | Path) -> str | None:
    """ISIN scritto nel nome del file dall'emittente ("Constituent_IE00BJ0KDQ92.xlsx")."""
    m = _FILE_CON_ISIN.search(Path(str(path)).name)
    if m and is_valid_isin(m.group(1).upper()):
        return m.group(1).upper()
    return None


def controlla_nome_file(etf_isin: str, path: str | Path) -> None:
    """Rifiuta un file che, per il suo nome, è le posizioni di un altro ETF."""
    altro = isin_dal_nome_file(path)
    if altro and altro != etf_isin.strip().upper():
        raise ProviderError(N_("Il file «{file}» contiene le posizioni di {altro}, non di "
                               "{isin}: scegli il file giusto.").format(
                                   file=Path(str(path)).name, altro=altro,
                                   isin=etf_isin.strip().upper()))


def importa_file_xtrackers(etf_isin: str, path: str | Path, *,
                           holdings_date: date | None = None,
                           meta: ETFMetadata | None = None) -> HoldingsSnapshot:
    """File delle posizioni scaricato dal sito Xtrackers (DWS) con il browser."""
    from app.models.core import FetchStatus
    from app.providers.xtrackers import (
        XtrackersProvider, data_esportazione, replica_dal_nome,
    )
    from app.utils.formato import data as formato_data
    isin = etf_isin.strip().upper()
    snap = XtrackersProvider(None, None).parse_workbook(ETFMetadata(isin=isin),
                                                        Path(path).read_bytes())
    if holdings_date is None:
        esportato = data_esportazione(getattr(snap, "foglio", None))
        if esportato is not None:
            holdings_date = esportato
            snap.warnings.append(N_(
                "Il file Xtrackers non scrive la data delle posizioni: si usa la data di "
                "esportazione del file ({data}), di solito il giorno lavorativo dopo quella "
                "delle posizioni.").format(data=formato_data(esportato)))
        else:
            snap.warnings.append(N_(
                "Data delle holdings non indicata per l'import manuale: inseriscila "
                "manualmente, altrimenti la freschezza del dato non è verificabile."))
    nome = getattr(meta, "name", None)
    replica = getattr(meta, "replication", None)
    if replica in (None, ReplicationMethod.UNKNOWN):
        replica = replica_dal_nome(nome)
    snap.holdings_date = holdings_date
    snap.download_timestamp = datetime.now()
    snap.source_url = str(path)
    snap.source_type = SourceType.MANUAL_IMPORT
    snap.provider = N_("Import manuale")
    snap.method = N_("File delle posizioni Xtrackers (DWS) importato dall'utente")
    kind, notes = classify_basket(snap, replica, benchmark_hint=nome)
    snap.basket_kind = kind
    snap.replication = replica
    snap.warnings.extend(notes)
    snap.status = FetchStatus.MANUAL
    snap.formato = "xtrackers"
    return snap
