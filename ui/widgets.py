"""Reusable widgets and helpers for the views."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QModelIndex, QRectF, QSortFilterProxyModel, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QAction, QColor, QDesktopServices, QFont, QFontMetrics, QGuiApplication, QPainter, QStandardItem,
    QStandardItemModel,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu,
    QMessageBox, QPushButton, QSizePolicy, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QTableView, QVBoxLayout, QWidget,
)

from ui.icons import icon, pixmap
from ui.theme import COLORS

SORT_ROLE = Qt.UserRole + 1
PAYLOAD_ROLE = Qt.UserRole + 2
CHIP_ROLE = Qt.UserRole + 3  # tone name ('ok', 'warn', 'danger', 'accent', 'muted') -> drawn as a pill
SUBTEXT_ROLE = Qt.UserRole + 4  # optional muted second line under the cell text


def item(text: Any, sort: Any = None, color: str | None = None, tooltip: str | None = None,
         chip: str | None = None, bold: bool = False, sub: str | None = None) -> QStandardItem:
    it = QStandardItem("" if text is None else str(text))
    it.setEditable(False)
    it.setData(sort if sort is not None else ("" if text is None else str(text).lower()), SORT_ROLE)
    if color:
        it.setForeground(QColor(COLORS.get(color, color)))
    if chip and text not in (None, ""):
        it.setData(chip, CHIP_ROLE)
    if sub:
        it.setData(sub, SUBTEXT_ROLE)
    if tooltip:
        it.setToolTip(tooltip)
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    return it


class ChipDelegate(QStyledItemDelegate):
    """Draws cells that carry CHIP_ROLE as rounded, tinted pills, and cells with
    SUBTEXT_ROLE as two lines (text over a muted subtitle)."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        if index.data(SUBTEXT_ROLE):
            self._paint_two_line(painter, option, index)
            return
        tone = index.data(CHIP_ROLE)
        if not tone:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)

        color = QColor(COLORS.get(tone, COLORS["muted"]))
        bold = QFont(opt.font)
        bold.setBold(True)
        fm = QFontMetrics(bold)
        w = fm.horizontalAdvance(text) + 22
        h = 24
        r = option.rect
        rect = QRectF(r.x() + 8, r.y() + (r.height() - h) / 2, min(w, r.width() - 12), h)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        bg = QColor(color)
        bg.setAlphaF(0.16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, h / 2, h / 2)
        font = QFont(opt.font)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(color)
        painter.drawText(rect, Qt.AlignCenter, fm.elidedText(text, Qt.ElideRight, int(rect.width()) - 12))
        painter.restore()

    def _paint_two_line(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text, sub = opt.text, index.data(SUBTEXT_ROLE)
        opt.text = ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)

        r = option.rect.adjusted(12, 0, -8, 0)
        main_font = QFont(opt.font)
        sub_font = QFont(opt.font)
        sub_font.setBold(False)
        sub_font.setPointSizeF(opt.font.pointSizeF() * 0.85)
        main_fm, sub_fm = QFontMetrics(main_font), QFontMetrics(sub_font)
        gap = 2
        top = r.y() + (r.height() - main_fm.height() - gap - sub_fm.height()) / 2
        painter.save()
        painter.setFont(main_font)
        fg = index.data(Qt.ForegroundRole)
        painter.setPen(fg.color() if fg is not None else QColor(COLORS["text"]))
        painter.drawText(QRectF(r.x(), top, r.width(), main_fm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                         main_fm.elidedText(text, Qt.ElideRight, r.width()))
        painter.setFont(sub_font)
        painter.setPen(QColor(COLORS["muted"]))
        painter.drawText(QRectF(r.x(), top + main_fm.height() + gap, r.width(), sub_fm.height()),
                         Qt.AlignLeft | Qt.AlignVCenter, sub_fm.elidedText(sub, Qt.ElideMiddle, r.width()))
        painter.restore()


class FilterProxy(QSortFilterProxyModel):
    """Text filter plus an arbitrary predicate on the row payload."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._predicate: Callable[[Any], bool] | None = None
        self._needle = ""

    def setFilterFixedString(self, text: str) -> None:
        self._needle = text.lower()
        super().setFilterFixedString(text)

    def set_predicate(self, predicate: Callable[[Any], bool] | None) -> None:
        if hasattr(self, "beginFilterChange"):  # Qt >= 6.9
            self.beginFilterChange()
            self._predicate = predicate
            self.endFilterChange()
        else:
            self._predicate = predicate
            self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        if self._predicate is not None:
            payload = self.sourceModel().index(row, 0, parent).data(PAYLOAD_ROLE)
            if not self._predicate(payload):
                return False
        if super().filterAcceptsRow(row, parent):
            return True
        # Also match the muted second lines, which the default filter cannot see.
        if not self._needle:
            return False
        model = self.sourceModel()
        for col in range(model.columnCount()):
            sub = model.index(row, col, parent).data(SUBTEXT_ROLE)
            if sub and self._needle in str(sub).lower():
                return True
        return False


class DataTable(QTableView):
    """Sortable, filterable read-only table with a payload object per row."""

    selection_changed = Signal()

    def __init__(self, headers: list[str], parent: QWidget | None = None, stretch_column: int | None = 0,
                 widths: dict[int, int] | None = None, empty_text: str = "Nothing here yet.",
                 sort: tuple[int, Qt.SortOrder] = (0, Qt.AscendingOrder)):
        super().__init__(parent)
        self.empty_text = empty_text
        self.source = QStandardItemModel(0, len(headers), self)
        self.source.setHorizontalHeaderLabels(headers)
        self.proxy = FilterProxy(self)
        self.proxy.setSourceModel(self.source)
        self.proxy.setSortRole(SORT_ROLE)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.setModel(self.proxy)
        self.setItemDelegate(ChipDelegate(self))
        self.selectionModel().selectionChanged.connect(lambda *_: self.selection_changed.emit())
        self.proxy.modelReset.connect(self.selection_changed.emit)

        self.setSortingEnabled(True)
        self.sortByColumn(*sort)
        self.setShowGrid(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setMouseTracking(True)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(44)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)

        hh = self.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setStretchLastSection(stretch_column is None)
        self.stretch_column = stretch_column
        if stretch_column is not None:
            hh.setSectionResizeMode(stretch_column, QHeaderView.Stretch)
        for col, w in (widths or {}).items():
            self.setColumnWidth(col, w)

        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context_menu)
        self._menu_actions: list[tuple[str, str | None, Callable[[], None]] | None] = []

    # ------------------------------------------------------------- data

    def set_rows(self, rows: list[tuple[Any, list[QStandardItem]]]) -> None:
        """rows: (payload, [items]) pairs. Selection is restored by payload id if possible."""
        selected_ids = {getattr(p, "id", None) for p in self.selected_payloads()} - {None}
        hh = self.horizontalHeader()
        sort_col, sort_order = hh.sortIndicatorSection(), hh.sortIndicatorOrder()
        self.setSortingEnabled(False)
        self.source.removeRows(0, self.source.rowCount())
        for payload, items in rows:
            items[0].setData(payload, PAYLOAD_ROLE)
            self.source.appendRow(items)
        self.setSortingEnabled(True)
        self.sortByColumn(sort_col, sort_order)
        if selected_ids:
            sel = self.selectionModel()
            for r in range(self.proxy.rowCount()):
                if getattr(self.proxy.index(r, 0).data(PAYLOAD_ROLE), "id", None) in selected_ids:
                    sel.select(self.proxy.index(r, 0), sel.SelectionFlag.Select | sel.SelectionFlag.Rows)
        self.selection_changed.emit()

    def selected_payloads(self) -> list[Any]:
        sm = self.selectionModel()
        rows = sorted({i.row() for i in sm.selectedRows()}) if sm else []
        return [self.proxy.index(r, 0).data(PAYLOAD_ROLE) for r in rows]

    def selected_payload(self) -> Any | None:
        sel = self.selected_payloads()
        return sel[0] if sel else None

    def resize_columns(self, max_width: int = 360) -> None:
        """Fit non-stretch columns to content, capped so the table never scrolls sideways."""
        for c in range(self.source.columnCount()):
            if c == self.stretch_column:
                continue
            self.resizeColumnToContents(c)
            self.setColumnWidth(c, min(self.columnWidth(c) + 12, max_width))

    # ------------------------------------------------------ context menu

    def add_menu_action(self, text: str, slot: Callable[[], None], icon_name: str | None = None) -> None:
        self._menu_actions.append((text, icon_name, slot))

    def add_menu_separator(self) -> None:
        self._menu_actions.append(None)

    def _context_menu(self, pos) -> None:
        if not self._menu_actions or not self.indexAt(pos).isValid():
            return
        if not self.selectionModel().isRowSelected(self.indexAt(pos).row(), QModelIndex()):
            self.selectRow(self.indexAt(pos).row())
        menu = QMenu(self)
        for entry in self._menu_actions:
            if entry is None:
                menu.addSeparator()
                continue
            text, icon_name, slot = entry
            act = QAction(text, menu)
            if icon_name:
                act.setIcon(icon(icon_name, COLORS["text"], 18))
            act.triggered.connect(slot)
            menu.addAction(act)
        menu.exec(self.viewport().mapToGlobal(pos))

    # ------------------------------------------------------- empty state

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.proxy.rowCount() == 0 and self.empty_text:
            p = QPainter(self.viewport())
            p.setPen(QColor(COLORS["muted"]))
            rect = self.viewport().rect().adjusted(40, 0, -40, 0)
            p.drawText(rect, Qt.AlignCenter | Qt.TextWordWrap, self.empty_text)
            p.end()


# ---------------------------------------------------------------- buttons

def button(text: str, slot=None, kind: str = "secondary", icon_name: str | None = None, tooltip: str = "",
           accent: bool = False, danger: bool = False) -> QPushButton:
    """kind: 'primary', 'secondary', 'danger' or 'ghost'."""
    if accent:
        kind = "primary"
    if danger:
        kind = "danger"
    b = QPushButton(f" {text}" if icon_name else text)  # breathing room between icon and label
    b.setProperty("kind", kind)
    b.setCursor(Qt.PointingHandCursor)
    if icon_name:
        b.setProperty("iconName", icon_name)
        _tint(b)
    if slot:
        b.clicked.connect(slot)
    if tooltip:
        b.setToolTip(tooltip)
    return b


def _tint(b: QPushButton) -> None:
    kind = b.property("kind")
    color = COLORS["on_accent"] if kind == "primary" else COLORS["danger"] if kind == "danger" else COLORS["text"]
    b.setIcon(icon(b.property("iconName"), color, 18))


def retint_icons(root: QWidget) -> None:
    """Re-color button icons after a theme change."""
    for b in root.findChildren(QPushButton):
        if b.property("iconName"):
            _tint(b)


def button_row(*buttons: QWidget, stretch: bool = True) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(8)
    for b in buttons:
        row.addWidget(b)
    if stretch:
        row.addStretch(1)
    return row


# ----------------------------------------------------------------- layout

def page_header(title: str, subtitle: str = "", actions: list[QWidget] | None = None) -> QWidget:
    w = QWidget()
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 4)
    text = QVBoxLayout()
    text.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("pageTitle")
    text.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("muted")
        s.setWordWrap(True)
        text.addWidget(s)
    row.addLayout(text, 1)
    for a in actions or []:
        row.addWidget(a, 0, Qt.AlignBottom)
    return w


def section_title(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("sectionTitle")
    return lbl


def card(layout_cls=QVBoxLayout, margins: int = 18) -> tuple[QFrame, Any]:
    frame = QFrame()
    frame.setObjectName("card")
    lay = layout_cls(frame)
    lay.setContentsMargins(margins, margins - 2, margins, margins - 2)
    return frame, lay


def path_label(text: str = "") -> QLabel:
    """A muted, selectable label for long paths that never widens the window."""
    lbl = QLabel(text)
    lbl.setObjectName("muted")
    lbl.setWordWrap(True)
    lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    lbl.setMinimumWidth(1)
    lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lbl


def pill(text: str, tone: str = "accent") -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("pill")
    c = QColor(COLORS.get(tone, tone))
    lbl.setStyleSheet(f"color: {c.name()}; background: rgba({c.red()},{c.green()},{c.blue()},40);")
    return lbl


class SearchField(QLineEdit):
    def __init__(self, placeholder: str):
        super().__init__()
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.addAction(icon("search", COLORS["muted"], 18), QLineEdit.LeadingPosition)


class StatCard(QFrame):
    def __init__(self, title: str, icon_name: str = "info", tone: str = "accent"):
        super().__init__()
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(14)
        badge = QLabel()
        badge.setFixedSize(46, 46)
        badge.setAlignment(Qt.AlignCenter)
        c = QColor(COLORS.get(tone, tone))
        badge.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},38); border-radius: 12px;")
        badge.setPixmap(pixmap(icon_name, c.name(), 22))
        lay.addWidget(badge)
        text = QVBoxLayout()
        text.setSpacing(0)
        self.value = QLabel("–")
        self.value.setObjectName("cardValue")
        t = QLabel(title)
        t.setObjectName("cardTitle")
        text.addWidget(self.value)
        text.addWidget(t)
        lay.addLayout(text, 1)

    def set(self, value: Any) -> None:
        self.value.setText(str(value))


class DetailPanel(QFrame):
    """Bottom panel describing the current selection, with its actions."""

    def __init__(self, empty_text: str, actions: list[QWidget]):
        super().__init__()
        self.setObjectName("detail")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(4)
        self.title = QLabel()
        self.title.setObjectName("detailTitle")
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.path = path_label()
        self.info = path_label()
        self.empty_text = empty_text
        lay.addWidget(self.title)
        lay.addWidget(self.path)
        lay.addWidget(self.info)
        lay.addSpacing(6)
        lay.addLayout(button_row(*actions))
        self.actions = actions
        self.clear()

    def _title_style(self, name: str) -> None:
        self.title.setObjectName(name)
        self.title.style().unpolish(self.title)
        self.title.style().polish(self.title)

    def show_item(self, title: str, path: str = "", info: str = "") -> None:
        self._title_style("detailTitle")
        self.title.setText(title)
        self.path.setText(path)
        self.path.setVisible(bool(path))
        self.info.setText(info)
        self.info.setVisible(bool(info))
        for a in self.actions:
            a.setEnabled(True)

    def clear(self) -> None:
        self._title_style("muted")
        self.title.setText(self.empty_text)
        self.path.hide()
        self.info.hide()
        for a in self.actions:
            a.setEnabled(False)



class Toast(QFrame):
    """Transient notification aligned to the bottom-right corner of the page content."""

    TONES = {"success": ("check", "ok"), "error": ("alert", "danger"), "info": ("info", "accent"),
             "warn": ("alert", "warn")}
    MAX_TEXT_WIDTH = 460
    # Inset from the corner it sits in; matches the detail panel's inner padding.
    INSET_RIGHT, INSET_BOTTOM = 18, 14

    def __init__(self, parent: QWidget, anchor: QWidget):
        super().__init__(parent)
        self.anchor = anchor
        self.setObjectName("toast")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 18, 0)
        lay.setSpacing(10)
        self.icon = QLabel()
        self.text = QLabel()
        lay.addWidget(self.icon, 0, Qt.AlignVCenter)
        lay.addWidget(self.text, 1, Qt.AlignVCenter)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 110))
        self.setGraphicsEffect(shadow)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, tone: str = "success", ms: int = 4500) -> None:
        icon_name, color = self.TONES.get(tone, self.TONES["info"])
        self.icon.setPixmap(pixmap(icon_name, COLORS[color], 20))
        self.text.setText(text)
        # Short messages stay on one line at button height; long ones wrap.
        fits = self.text.fontMetrics().horizontalAdvance(text) <= self.MAX_TEXT_WIDTH
        self.text.setWordWrap(not fits)
        self.text.setFixedWidth(self.text.fontMetrics().horizontalAdvance(text) + 4 if fits
                                else self.MAX_TEXT_WIDTH)
        self.layout().setContentsMargins(14, 0 if fits else 12, 18, 0 if fits else 12)
        self.adjustSize()
        if fits:
            self.setFixedHeight(44)
        else:
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)
            self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self.timer.start(ms)

    def reposition(self) -> None:
        """Sit in the bottom-right corner of the page content, above its detail panel
        (if any), so the toast never covers the panel's buttons."""
        parent = self.parentWidget()
        m = self.anchor.layout().contentsMargins()
        g = self.anchor.geometry()
        right = g.right() - m.right() - self.INSET_RIGHT
        bottom = g.bottom() - m.bottom() - self.INSET_BOTTOM
        panel = next((p for p in self.anchor.findChildren(DetailPanel) if p.isVisible()), None)
        if panel is not None:
            bottom = panel.mapTo(parent, panel.rect().topLeft()).y() - 14 - self.INSET_BOTTOM
        self.move(right - self.width() + 1, bottom - self.height() + 1)

    def mousePressEvent(self, event) -> None:
        self.hide()


# ---------------------------------------------------------------- helpers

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
