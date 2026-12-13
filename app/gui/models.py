"""Modelli tabellari Qt: ordinabili, filtrabili, adatti a migliaia di righe."""
from __future__ import annotations

from typing import Any, Callable, Sequence

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor

from app.gui.testo_sicuro import semplice

ROLE_SORT = int(Qt.ItemDataRole.UserRole) + 1
ROLE_OBJECT = int(Qt.ItemDataRole.UserRole) + 2


class Column:
    __slots__ = ("title", "getter", "align", "fmt", "sort_getter", "editor", "edit_value",
                 "tooltip")

    def __init__(self, title: str, getter: Callable[[Any], Any],
                 align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft,
                 fmt: Callable[[Any], str] | None = None,
                 sort_getter: Callable[[Any], Any] | None = None,
                 editor: Callable[[Any, str], bool] | None = None,
                 edit_value: Callable[[Any], str] | None = None,
                 tooltip: Callable[[Any], str] | None = None):
        # Dalla 1.7.0 le intestazioni hanno le lettere accentate ("Qualità dati",
        # "Età dati") al posto dell'apostrofo usato nel codice.
        from app.utils.formato import accenti
        self.title = accenti(title)
        self.getter = getter
        self.align = align
        self.fmt = fmt
        self.sort_getter = sort_getter
        #: dalla 1.5.0: colonna modificabile. editor(oggetto, testo) -> True se
        #: il valore e' stato accettato; edit_value(oggetto) e' il testo che
        #: compare nella casella quando si inizia a modificare.
        self.editor = editor
        self.edit_value = edit_value
        self.tooltip = tooltip


class ObjectTableModel(QAbstractTableModel):
    """Modello generico su una lista di oggetti + definizione colonne."""

    def __init__(self, columns: Sequence[Column], rows: Sequence[Any] | None = None,
                 parent=None):
        super().__init__(parent)
        self._columns = list(columns)
        self._rows: list[Any] = list(rows or [])
        self._row_color: Callable[[Any], QColor | None] | None = None

    def set_rows(self, rows: Sequence[Any]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def set_row_color(self, fn) -> None:
        self._row_color = fn

    def object_at(self, row: int):
        return self._rows[row] if 0 <= row < len(self._rows) else None

    # ------------------------------------------------------------ Qt API
    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self._columns[section].title
        return section + 1

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        obj = self._rows[index.row()]
        c = self._columns[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            v = c.getter(obj)
            return c.fmt(v) if c.fmt else ("" if v is None else str(v))
        if role == ROLE_SORT:
            return (c.sort_getter or c.getter)(obj)
        if role == ROLE_OBJECT:
            return obj
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(c.align | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.BackgroundRole and self._row_color:
            col = self._row_color(obj)
            if col is not None:
                return col
        if role == Qt.ItemDataRole.ToolTipRole:
            if c.tooltip is not None:
                testo = c.tooltip(obj)
                if testo:
                    return semplice(testo)
            v = c.getter(obj)
            return semplice(c.fmt(v) if c.fmt else v)
        if role == Qt.ItemDataRole.EditRole and c.editor is not None:
            if c.edit_value is not None:
                return c.edit_value(obj)
            v = c.getter(obj)
            return "" if v is None else str(v)
        return None

    def flags(self, index: QModelIndex):
        f = super().flags(index)
        if index.isValid() and self._columns[index.column()].editor is not None:
            f |= Qt.ItemFlag.ItemIsEditable
        return f

    def setData(self, index: QModelIndex, value, role=Qt.ItemDataRole.EditRole):  # noqa: N802
        if not index.isValid() or role != Qt.ItemDataRole.EditRole:
            return False
        c = self._columns[index.column()]
        if c.editor is None:
            return False
        ok = bool(c.editor(self._rows[index.row()], "" if value is None else str(value)))
        if ok:
            self.dataChanged.emit(self.index(index.row(), 0),
                                  self.index(index.row(), self.columnCount() - 1))
        return ok

    def column_title(self, col: int) -> str:
        return self._columns[col].title if 0 <= col < len(self._columns) else ""


class SortFilterProxy(QSortFilterProxyModel):
    """Ordinamento sui valori reali (non sul testo) e ricerca su tutte le colonne."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSortRole(ROLE_SORT)
        self.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._needle = ""
        #: dalla 1.6.0: filtri per nome -> funzione(oggetto della riga) -> bool
        self._filtri: dict[str, Callable[[Any], bool]] = {}

    def _cambia_filtro(self, fn) -> None:
        # Qt 6.10+: beginFilterChange/endFilterChange (invalidateFilter e' deprecato)
        if hasattr(self, "beginFilterChange") and hasattr(self, "endFilterChange"):
            self.beginFilterChange()
            fn()
            self.endFilterChange()
        else:                                           # pragma: no cover - Qt meno recenti
            fn()
            self.invalidateFilter()

    def set_search(self, text: str) -> None:
        def fai():
            self._needle = (text or "").strip().lower()
        self._cambia_filtro(fai)

    def set_filtro(self, nome: str, condizione: Callable[[Any], bool] | None) -> None:
        """Aggiunge (o toglie, con None) un filtro sulle righe, oltre alla ricerca."""
        def fai():
            if condizione is None:
                self._filtri.pop(nome, None)
            else:
                self._filtri[nome] = condizione
        self._cambia_filtro(fai)

    def lessThan(self, left, right):  # noqa: N802
        a = self.sourceModel().data(left, ROLE_SORT)
        b = self.sourceModel().data(right, ROLE_SORT)
        if a is None:
            return True
        if b is None:
            return False
        try:
            return a < b
        except TypeError:
            return str(a) < str(b)

    def filterAcceptsRow(self, source_row, source_parent):  # noqa: N802
        m = self.sourceModel()
        if self._filtri:
            obj = m.data(m.index(source_row, 0, source_parent), ROLE_OBJECT)
            for condizione in self._filtri.values():
                try:
                    if not condizione(obj):
                        return False
                except Exception:                       # noqa: BLE001
                    return False
        if not self._needle:
            return True
        for col in range(m.columnCount()):
            idx = m.index(source_row, col, source_parent)
            txt = m.data(idx, Qt.ItemDataRole.DisplayRole)
            if txt and self._needle in str(txt).lower():
                return True
        return False
