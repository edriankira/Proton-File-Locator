"""Small reusable widgets and helpers for the views."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QSortFilterProxyModel, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
    QSizePolicy, QTableView, QVBoxLayout, QWidget,
)

from ui.theme import COLORS

SORT_ROLE = Qt.UserRole + 1
PAYLOAD_ROLE = Qt.UserRole + 2


def item(text: Any, sort: Any = None, color: str | None = None, tooltip: str | None = None) -> QStandardItem:
    it = QStandardItem("" if text is None else str(text))
    it.setEditable(False)
    it.setData(sort if sort is not None else ("" if text is None else str(text).lower()), SORT_ROLE)
    if color:
        it.setForeground(QColor(COLORS.get(color, color)))
    if tooltip:
        it.setToolTip(tooltip)
    return it


class DataTable(QTableView):
    """Sortable, filterable read-only table with a payload object per row."""

    def __init__(self, headers: list[str], parent: QWidget | None = None, stretch_column: int | None = None):
        super().__init__(parent)
        self.source = QStandardItemModel(0, len(headers), self)
        self.source.setHorizontalHeaderLabels(headers)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.source)
        self.proxy.setSortRole(SORT_ROLE)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.setModel(self.proxy)
        self.setSortingEnabled(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(34)
        hh = self.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setStretchLastSection(stretch_column is None)
        if stretch_column is not None:
            hh.setSectionResizeMode(stretch_column, QHeaderView.Stretch)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)

    def set_rows(self, rows: list[tuple[Any, list[QStandardItem]]]) -> None:
        """rows: (payload, [items]) pairs. Selection is restored by payload id if possible."""
        selected_ids = {getattr(p, "id", None) for p in self.selected_payloads()}
        sort_col = self.horizontalHeader().sortIndicatorSection()
        sort_order = self.horizontalHeader().sortIndicatorOrder()
        self.setSortingEnabled(False)
        self.source.removeRows(0, self.source.rowCount())
        for payload, items in rows:
            items[0].setData(payload, PAYLOAD_ROLE)
            self.source.appendRow(items)
        self.setSortingEnabled(True)
        self.sortByColumn(sort_col, sort_order)
        if selected_ids - {None}:
            sel = self.selectionModel()
            for r in range(self.proxy.rowCount()):
                p = self.proxy.index(r, 0).data(PAYLOAD_ROLE)
                if getattr(p, "id", None) in selected_ids:
                    sel.select(self.proxy.index(r, 0), sel.SelectionFlag.Select | sel.SelectionFlag.Rows)

    def selected_payloads(self) -> list[Any]:
        rows = sorted({i.row() for i in self.selectionModel().selectedRows()}) if self.selectionModel() else []
        return [self.proxy.index(r, 0).data(PAYLOAD_ROLE) for r in rows]

    def selected_payload(self) -> Any | None:
        sel = self.selected_payloads()
        return sel[0] if sel else None

    def resize_columns(self, max_width: int = 420) -> None:
        self.resizeColumnsToContents()
        for c in range(self.source.columnCount()):
            if self.columnWidth(c) > max_width:
                self.setColumnWidth(c, max_width)


def button(text: str, slot=None, accent: bool = False, danger: bool = False, tooltip: str = "") -> QPushButton:
    b = QPushButton(text)
    if accent:
        b.setProperty("accent", True)
    if danger:
        b.setProperty("danger", True)
    if slot:
        b.clicked.connect(slot)
    if tooltip:
        b.setToolTip(tooltip)
    return b


def page_header(title: str, subtitle: str = "") -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 6)
    t = QLabel(title)
    t.setObjectName("pageTitle")
    lay.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("muted")
        s.setWordWrap(True)
        lay.addWidget(s)
    return w


def button_row(*buttons: QWidget, stretch: bool = True) -> QHBoxLayout:
    row = QHBoxLayout()
    for b in buttons:
        row.addWidget(b)
    if stretch:
        row.addStretch(1)
    return row


class StatCard(QFrame):
    def __init__(self, title: str):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        self.value = QLabel("–")
        self.value.setObjectName("cardValue")
        t = QLabel(title)
        t.setObjectName("cardTitle")
        lay.addWidget(self.value)
        lay.addWidget(t)

    def set(self, value: Any) -> None:
        self.value.setText(str(value))


def path_label(text: str = "") -> QLabel:
    """A muted, selectable label for long paths that never widens the window."""
    lbl = QLabel(text)
    lbl.setObjectName("muted")
    lbl.setWordWrap(True)
    lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    lbl.setMinimumWidth(1)
    lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lbl


def open_folder(parent: QWidget, path: str | Path) -> None:
    p = Path(path)
    if not p.exists():
        QMessageBox.warning(parent, "Folder not found", f"This folder does not exist:\n{p}")
        return
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(p))):
        QMessageBox.warning(parent, "Cannot open folder", f"No file manager could open:\n{p}")


def copy_to_clipboard(text: str) -> None:
    QGuiApplication.clipboard().setText(text)


def show_error(parent: QWidget, title: str, message: str) -> None:
    QMessageBox.critical(parent, title, message)
