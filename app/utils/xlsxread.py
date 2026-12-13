"""Lettura tollerante di XLSX senza assumere posizioni fisse delle celle.

Gli emittenti cambiano l'impaginazione dei loro file: qui cerchiamo la riga
di intestazione in base ai nomi delle colonne, e leggiamo i metadati
(coppie chiave/valore tipo 'Holdings As Of: 10-Sep-2026') ovunque si trovino
sopra di essa.
"""
from __future__ import annotations

import io
import re
import zipfile
from typing import Any

from openpyxl import load_workbook

from app.i18n import N_
from app.utils.xml_sicuro import INIZIO, parte_xml_insolita, sembra_xml

#: Dimensione massima di un file Excel DOPO la decompressione (dalla 1.14.0). Un XLSX è un
#: archivio compresso: pochi kB costruiti apposta possono diventare decine di GB in
#: memoria e bloccare il PC. Le composizioni vere restano sotto i 100 MB.
DIMENSIONE_MASSIMA_APERTO = 1024 * 1024 * 1024


def _apri(content: bytes):
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        aperto = sum(v.file_size for v in z.infolist())
        if aperto > DIMENSIONE_MASSIMA_APERTO:
            raise ValueError(N_("il file Excel, una volta aperto, è troppo grande ({mb} MB)")
                             .format(mb=aperto // (1024 * 1024)))
        for v in z.infolist():
            with z.open(v) as f:
                inizio = f.read(INIZIO)
            if sembra_xml(inizio) and parte_xml_insolita(inizio):
                raise ValueError(N_("il file Excel contiene parti che Excel non scrive: per "
                                    "sicurezza non si legge"))
    return load_workbook(io.BytesIO(content), read_only=True, data_only=True)


def read_sheet_rows(content: bytes, sheet: str | int = 0,
                    max_rows: int | None = None) -> tuple[list[list[Any]], str]:
    """Restituisce (righe, nome_foglio). Le celle vuote diventano None."""
    wb = _apri(content)
    try:
        ws = wb[sheet] if isinstance(sheet, str) else wb[wb.sheetnames[sheet]]
        # Dalla 1.7.0: alcuni programmi scrivono nel file una dimensione sbagliata
        # (ref="A1") e se ne leggeva solo la prima cella. Con una dimensione
        # assente o di una sola riga/colonna si leggono tutte le celle presenti.
        azzerata = False
        try:
            if (ws.max_row or 0) <= 1 or (ws.max_column or 0) <= 1:
                ws.reset_dimensions()
                azzerata = True
        except Exception:                               # noqa: BLE001
            pass
        rows: list[list[Any]] = []
        for i, r in enumerate(ws.iter_rows(values_only=True)):
            if max_rows is not None and i >= max_rows:
                break
            rows.append(list(r))
        if azzerata and rows:
            larghezza = max(len(r) for r in rows)
            rows = [r + [None] * (larghezza - len(r)) for r in rows]
        return rows, ws.title
    finally:
        wb.close()


def sheet_names(content: bytes) -> list[str]:
    wb = _apri(content)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def _norm(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "").strip()).lower().rstrip(":")


def find_header_row(rows: list[list[Any]], required: list[str],
                    search_limit: int = 40) -> int | None:
    """Indice della prima riga che contiene TUTTE le intestazioni richieste."""
    req = [r.lower() for r in required]
    for i, row in enumerate(rows[:search_limit]):
        cells = [_norm(c) for c in row]
        if all(any(r == c or (len(r) > 3 and r in c) for c in cells) for r in req):
            return i
    return None


def header_map(row: list[Any]) -> dict[str, int]:
    """Mappa nome_colonna_normalizzato -> indice."""
    out: dict[str, int] = {}
    for i, c in enumerate(row):
        n = _norm(c)
        if n and n not in out:
            out[n] = i
    return out


def col(hmap: dict[str, int], *names: str) -> int | None:
    """Trova l'indice della prima colonna il cui nome corrisponde (esatto o parziale)."""
    for n in names:
        n = n.lower().rstrip(":")
        if n in hmap:
            return hmap[n]
    for n in names:
        n = n.lower().rstrip(":")
        for k, v in hmap.items():
            if n in k:
                return v
    return None


def key_value_above(rows: list[list[Any]], header_row: int) -> dict[str, Any]:
    """Estrae le coppie chiave/valore dalle righe sopra l'intestazione.

    Supporta sia il layout 'A=chiave, B=valore' sia coppie multiple sulla
    stessa riga (chiave, valore, chiave, valore, ...).
    """
    out: dict[str, Any] = {}
    for row in rows[:header_row]:
        cells = list(row)
        i = 0
        while i < len(cells) - 1:
            k = _norm(cells[i])
            v = cells[i + 1]
            if k and v not in (None, ""):
                out.setdefault(k, v)
                i += 2
            else:
                i += 1
    return out
