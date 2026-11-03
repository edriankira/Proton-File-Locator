"""Detected Files: recent changes and candidate save/config folders."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSortFilterProxyModel
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QTabWidget, QVBoxLayout, QWidget,
)

from core.file_classifier import Category, user_relative
from ui.context import AppContext
from ui.dialogs.mark_folder_dialog import MarkFolderDialog
from ui.widgets import (
    PAYLOAD_ROLE, DataTable, button, button_row, copy_to_clipboard, item, open_folder, page_header, path_label,
    show_error,
)
from utils.filesystem import format_ts, human_size

CHANGE_LABELS = {
    "new_dir": "New folder", "new_file": "New file", "modified": "Modified",
    "deleted": "Deleted", "deleted_dir": "Deleted folder", "renamed": "Renamed",
}
CHANGE_COLORS = {"new_dir": "ok", "new_file": "ok", "modified": "warn", "deleted": "danger",
                 "deleted_dir": "danger", "renamed": "highlight"}


class _FilteredProxy(QSortFilterProxyModel):
    """Text filter plus per-column exact-match filters on the payload."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.predicate = lambda payload: True

    def set_predicate(self, predicate) -> None:
        if hasattr(self, "beginFilterChange"):  # Qt >= 6.9
            self.beginFilterChange()
            self.predicate = predicate
            self.endFilterChange()
        else:
            self.predicate = predicate
            self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        payload = self.sourceModel().index(row, 0, parent).data(PAYLOAD_ROLE)
        return self.predicate(payload) and super().filterAcceptsRow(row, parent)


def _install_proxy(table: DataTable) -> _FilteredProxy:
    proxy = _FilteredProxy(table)
    proxy.setSourceModel(table.source)
    proxy.setSortRole(table.proxy.sortRole())
    proxy.setFilterCaseSensitivity(table.proxy.filterCaseSensitivity())
    proxy.setFilterKeyColumn(-1)
    table.proxy = proxy
    table.setModel(proxy)
    return proxy


class DetectedFilesView(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.addWidget(page_header(
            "Detected Files",
            "Changes found by the most recent scans, and folders that look like save or config "
            "locations. Detection is a suggestion only — you decide what to manage.",
        ))

        # Shared filters
        filters = QHBoxLayout()
        self.prefix_combo = QComboBox()
        self.prefix_combo.setMinimumWidth(260)
        self.category_combo = QComboBox()
        self.category_combo.addItem("All categories", None)
        for c in Category:
            self.category_combo.addItem(c.value.capitalize(), c.value)
        self.text = QLineEdit()
        self.text.setPlaceholderText("Filter by path…")
        filters.addWidget(QLabel("Game:"))
        filters.addWidget(self.prefix_combo)
        filters.addWidget(QLabel("Category:"))
        filters.addWidget(self.category_combo)
        filters.addWidget(self.text, 1)
        lay.addLayout(filters)

        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)

        # --- Changes tab
        changes = QWidget()
        cl = QVBoxLayout(changes)
        crow = QHBoxLayout()
        self.change_combo = QComboBox()
        self.change_combo.addItem("All changes", None)
        for k, v in CHANGE_LABELS.items():
            self.change_combo.addItem(v, k)
        self.all_history = QCheckBox("Include older scans")
        crow.addWidget(QLabel("Change:"))
        crow.addWidget(self.change_combo)
        crow.addWidget(self.all_history)
        crow.addStretch(1)
        cl.addLayout(crow)
        self.changes_table = DataTable(["Change", "Game", "Proton ID", "Path", "Category", "Size", "Scan date"],
                                       stretch_column=None)
        self.changes_proxy = _install_proxy(self.changes_table)
        cl.addWidget(self.changes_table, 1)
        cl.addLayout(button_row(
            button("Open containing folder", self.open_change_folder),
            button("Manage containing folder…", self.mark_change_folder),
            button("Copy path", self.copy_change_path),
        ))
        self.tabs.addTab(changes, "Changes")

        # --- Candidate folders tab
        cands = QWidget()
        kl = QVBoxLayout(cands)
        krow = QHBoxLayout()
        self.only_new = QCheckBox("Only folders created after the first scan")
        self.show_all = QCheckBox("Include cache/log/unknown folders")
        krow.addWidget(self.only_new)
        krow.addWidget(self.show_all)
        krow.addStretch(1)
        kl.addLayout(krow)
        self.cand_table = DataTable(["", "Game", "Proton ID", "Folder", "Category", "Confidence", "Files",
                                     "Size", "Last modified", "Managed as"], stretch_column=None)
        self.cand_proxy = _install_proxy(self.cand_table)
        self.cand_table.doubleClicked.connect(lambda _: self.mark_candidate())
        kl.addWidget(self.cand_table, 1)
        self.cand_info = path_label()
        kl.addWidget(self.cand_info)
        kl.addLayout(button_row(
            button("Manage folder…", self.mark_candidate, accent=True),
            button("Open folder", self.open_candidate),
            button("Copy path", self.copy_candidate_path),
        ))
        self.tabs.addTab(cands, "Candidate Folders")
        self.cand_table.selectionModel().selectionChanged.connect(self._candidate_selected)

        for w in (self.prefix_combo, self.category_combo, self.change_combo):
            w.currentIndexChanged.connect(self._apply_filters)
        self.text.textChanged.connect(self._apply_filters)
        self.all_history.toggled.connect(self.refresh)
        self.only_new.toggled.connect(self._apply_filters)
        self.show_all.toggled.connect(self.refresh)
        self.tabs.currentChanged.connect(lambda _: self.refresh())
        self._pending_prefix: int | None = None

    # ------------------------------------------------------------- data

    def show_candidates(self, prefix_id: int) -> None:
        self._pending_prefix = prefix_id
        self.tabs.setCurrentIndex(1)

    def _fill_prefix_combo(self) -> None:
        current = self._pending_prefix if self._pending_prefix is not None else self.prefix_combo.currentData()
        self._pending_prefix = None
        self.prefix_combo.blockSignals(True)
        self.prefix_combo.clear()
        self.prefix_combo.addItem("All games", None)
        for p in self.ctx.db.list_prefixes():
            self.prefix_combo.addItem(f"{p.display_name} ({p.proton_id})", p.id)
        idx = self.prefix_combo.findData(current)
        self.prefix_combo.setCurrentIndex(max(idx, 0))
        self.prefix_combo.blockSignals(False)

    def refresh(self) -> None:
        self._fill_prefix_combo()
        prefixes = {p.id: p for p in self.ctx.db.list_prefixes(include_missing=True)}
        if self.tabs.currentIndex() == 0:
            self._refresh_changes(prefixes)
        else:
            self._refresh_candidates()
        self._apply_filters()

    def _refresh_changes(self, prefixes) -> None:
        db = self.ctx.db
        if self.all_history.isChecked():
            scan_ids = [h.id for h in db.list_scan_history(limit=1000) if not h.is_baseline]
        else:
            scan_ids = db.latest_scan_ids()
        dates = {h.id: h.scan_date for h in db.list_scan_history(limit=5000)}
        rows = []
        for c in db.scan_changes(scan_ids)[:20000]:
            p = prefixes.get(c.prefix_id)
            path = user_relative(c.relative_path)
            if c.old_relative_path:
                path = f"{user_relative(c.old_relative_path)}  →  {path}"
            rows.append((c, [
                item(CHANGE_LABELS.get(c.change_type, c.change_type), color=CHANGE_COLORS.get(c.change_type)),
                item(p.display_name if p else "?"),
                item(p.proton_id if p else "?"),
                item(path + ("/" if c.is_dir else ""), tooltip=c.relative_path),
                item(c.category or ""),
                item(human_size(c.file_size) if c.file_size is not None else "", c.file_size or 0),
                item(format_ts(dates.get(c.scan_id)), dates.get(c.scan_id, 0)),
            ]))
        self.changes_table.set_rows(rows)
        self.changes_table.resize_columns(520)

    def _refresh_candidates(self) -> None:
        cands = self.ctx.saves.candidate_folders(include_uninteresting=self.show_all.isChecked())
        rows = []
        for c in cands:
            rows.append((c, [
                item("NEW" if c.is_new else "", int(c.is_new), color="ok"),
                item(c.game_name),
                item(c.proton_id),
                item(c.display_path, tooltip=c.absolute_path),
                item(c.category.value),
                item(f"{c.confidence}%", c.confidence),
                item(c.file_count, c.file_count),
                item(human_size(c.total_size), c.total_size),
                item(format_ts(c.last_modified), c.last_modified),
                item(c.marked_as or "", color="highlight"),
            ]))
        self.cand_table.set_rows(rows)
        self.cand_table.resize_columns(520)

    def _apply_filters(self) -> None:
        pid = self.prefix_combo.currentData()
        cat = self.category_combo.currentData()
        change = self.change_combo.currentData()
        only_new = self.only_new.isChecked()

        def change_pred(c):
            return ((pid is None or c.prefix_id == pid) and (cat is None or c.category == cat)
                    and (change is None or c.change_type == change))

        def cand_pred(c):
            return ((pid is None or c.prefix_id == pid) and (cat is None or c.category.value == cat)
                    and (not only_new or c.is_new))

        for proxy, pred in ((self.changes_proxy, change_pred), (self.cand_proxy, cand_pred)):
            proxy.set_predicate(pred)
            proxy.setFilterFixedString(self.text.text())

    # ---------------------------------------------------------- actions

    def _change_folder(self):
        c = self.changes_table.selected_payload()
        if c is None:
            QMessageBox.information(self, "Nothing selected", "Select a change first.")
            return None, None
        p = self.ctx.db.get_prefix(c.prefix_id)
        full = Path(p.prefix_path) / c.relative_path
        return p, (full if c.is_dir else full.parent)

    def open_change_folder(self) -> None:
        _, folder = self._change_folder()
        if folder:
            open_folder(self, folder)

    def copy_change_path(self) -> None:
        c = self.changes_table.selected_payload()
        if c:
            p = self.ctx.db.get_prefix(c.prefix_id)
            copy_to_clipboard(str(Path(p.prefix_path) / c.relative_path))

    def mark_change_folder(self) -> None:
        p, folder = self._change_folder()
        if folder:
            self._mark(p.id, p.display_name, str(folder), "save", folder.name, "")

    def _candidate_selected(self) -> None:
        c = self.cand_table.selected_payload()
        if c:
            counts = ", ".join(f"{k}: {v}" for k, v in sorted(c.category_counts.items()))
            self.cand_info.setText(f"{c.absolute_path}\nWhy: {'; '.join(c.reasons)}  |  Files by type: {counts}")
        else:
            self.cand_info.setText("")

    def mark_candidate(self) -> None:
        c = self.cand_table.selected_payload()
        if c is None:
            QMessageBox.information(self, "Nothing selected", "Select a candidate folder first.")
            return
        info = f"{c.category.value}, {c.confidence}% – {'; '.join(c.reasons)}"
        self._mark(c.prefix_id, c.game_name, c.absolute_path, c.suggested_user_category,
                   Path(c.absolute_path).name, info)

    def _mark(self, prefix_id, game, folder, suggested, label, info) -> None:
        dlg = MarkFolderDialog(self, folder, game, suggested, label, info)
        if not dlg.exec():
            return
        try:
            self.ctx.saves.mark_folder(prefix_id, folder, dlg.category, dlg.label_text)
        except (ValueError, OSError) as exc:
            show_error(self, "Cannot manage folder", str(exc))
            return
        self.ctx.status.emit(f"Added to Save Manager: {folder}")
        self.ctx.data_changed.emit()

    def open_candidate(self) -> None:
        c = self.cand_table.selected_payload()
        if c:
            open_folder(self, c.absolute_path)

    def copy_candidate_path(self) -> None:
        c = self.cand_table.selected_payload()
        if c:
            copy_to_clipboard(c.absolute_path)
