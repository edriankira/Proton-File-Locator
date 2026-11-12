"""Detected Files: candidate save/config folders and recent changes."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QTabWidget, QVBoxLayout, QWidget

from core.file_classifier import Category, user_relative
from ui.context import AppContext
from ui.dialogs.mark_folder_dialog import LABELS, MarkFolderDialog
from ui.widgets import (
    DataTable, DetailPanel, SearchField, button, copy_to_clipboard, item, open_folder, page_header, show_error,
)
from utils.filesystem import format_when, human_size

CHANGE_LABELS = {
    "new_dir": "New folder", "new_file": "New file", "modified": "Modified",
    "deleted": "Deleted", "deleted_dir": "Deleted folder", "renamed": "Renamed",
}
CHANGE_TONES = {"new_dir": "ok", "new_file": "ok", "modified": "warn", "deleted": "danger",
                "deleted_dir": "danger", "renamed": "accent"}
CATEGORY_TONES = {"save": "ok", "unreal": "ok", "unity": "ok", "profile": "accent", "config": "warn",
                  "database": "accent", "document": "info", "image": "info", "video": "info", "audio": "info",
                  "archive": "warn", "code": "accent", "program": "accent",
                  "log": "muted", "cache": "muted", "system": "muted", "unknown": "muted"}

CANDIDATES, CHANGES = 0, 1


def confidence_tone(value: int) -> str:
    return "ok" if value >= 80 else "accent" if value >= 60 else "muted"


class DetectedFilesView(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(page_header(
            "Detected Files",
            "Folders worth keeping track of — game saves in Proton prefixes, any file type in your own "
            "folders — and what changed in your latest scans. You decide what to manage.",
        ))

        filters = QHBoxLayout()
        filters.setSpacing(10)
        self.text = SearchField("Filter by path")
        self.prefix_combo = QComboBox()
        self.prefix_combo.setMinimumWidth(240)
        self.category_combo = QComboBox()
        self.category_combo.addItem("All categories", None)
        for c in Category:
            self.category_combo.addItem(c.value.capitalize(), c.value)
        filters.addWidget(self.text, 1)
        filters.addWidget(self.prefix_combo)
        filters.addWidget(self.category_combo)
        lay.addLayout(filters)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        lay.addWidget(self.tabs, 1)

        # --- Candidate folders
        cands = QWidget()
        kl = QVBoxLayout(cands)
        kl.setContentsMargins(0, 10, 0, 0)
        krow = QHBoxLayout()
        self.only_new = QCheckBox("Only new since first scan")
        self.show_all = QCheckBox("Include cache, logs and unknown")
        krow.addWidget(self.only_new)
        krow.addSpacing(16)
        krow.addWidget(self.show_all)
        krow.addStretch(1)
        kl.addLayout(krow)
        self.cand_table = DataTable(
            ["Location", "Folder", "Category", "Confidence", "Files", "Last modified", "Status"],
            stretch_column=1, widths={0: 170, 2: 120, 3: 105, 4: 60, 5: 130, 6: 100},
            empty_text="No candidate folders yet.\nScan your prefixes from the Proton Library.",
            sort=(6, Qt.DescendingOrder),
        )
        self.cand_table.doubleClicked.connect(lambda _: self.manage())
        kl.addWidget(self.cand_table, 1)
        self.tabs.addTab(cands, "Candidate folders")

        # --- Recent changes
        changes = QWidget()
        cl = QVBoxLayout(changes)
        cl.setContentsMargins(0, 10, 0, 0)
        crow = QHBoxLayout()
        self.change_combo = QComboBox()
        self.change_combo.addItem("All changes", None)
        for k, v in CHANGE_LABELS.items():
            self.change_combo.addItem(v, k)
        self.all_history = QCheckBox("Include older scans")
        crow.addWidget(self.change_combo)
        crow.addSpacing(16)
        crow.addWidget(self.all_history)
        crow.addStretch(1)
        cl.addLayout(crow)
        self.changes_table = DataTable(
            ["Change", "Location", "Path", "Category", "Size", "When"],
            stretch_column=2, widths={0: 140, 1: 190, 3: 110, 4: 90, 5: 140},
            empty_text="No changes recorded.\nThe first scan of a game is its baseline; changes show up on the next scan.",
            sort=(5, Qt.DescendingOrder),
        )
        cl.addWidget(self.changes_table, 1)
        self.tabs.addTab(changes, "Recent changes")

        self.detail = DetailPanel("Select a folder to see why it was suggested.", [
            button("Manage folder…", self.manage, "primary", "plus"),
            button("Open folder", self.open, icon_name="folder"),
            button("Copy path", self.copy_path, icon_name="copy"),
        ])
        lay.addWidget(self.detail)

        for t in (self.cand_table, self.changes_table):
            t.add_menu_action("Manage folder…", self.manage, "plus")
            t.add_menu_action("Open folder", self.open, "folder")
            t.add_menu_action("Copy path", self.copy_path, "copy")
            t.selection_changed.connect(self._update_detail)

        for w in (self.prefix_combo, self.category_combo, self.change_combo):
            w.currentIndexChanged.connect(self._apply_filters)
        self.text.textChanged.connect(self._apply_filters)
        self.only_new.toggled.connect(self._apply_filters)
        self.all_history.toggled.connect(self.refresh)
        self.show_all.toggled.connect(self.refresh)
        self.tabs.currentChanged.connect(lambda _: self.refresh())
        self._pending_prefix: int | None = None

    # ------------------------------------------------------------- data

    def show_candidates(self, prefix_id: int) -> None:
        self._pending_prefix = prefix_id
        self.only_new.setChecked(True)
        self.tabs.setCurrentIndex(CANDIDATES)

    def _fill_prefix_combo(self) -> None:
        current = self._pending_prefix if self._pending_prefix is not None else self.prefix_combo.currentData()
        self._pending_prefix = None
        self.prefix_combo.blockSignals(True)
        self.prefix_combo.clear()
        self.prefix_combo.addItem("All locations", None)
        for p in self.ctx.db.list_prefixes():
            self.prefix_combo.addItem(p.display_name, p.id)
        idx = self.prefix_combo.findData(current)
        self.prefix_combo.setCurrentIndex(max(idx, 0))
        self.prefix_combo.blockSignals(False)

    def refresh(self) -> None:
        self._fill_prefix_combo()
        if self.tabs.currentIndex() == CANDIDATES:
            self._refresh_candidates()
        else:
            self._refresh_changes()
        self._apply_filters()
        self._update_detail()

    def _refresh_changes(self) -> None:
        db = self.ctx.db
        prefixes = {p.id: p for p in db.list_prefixes(include_missing=True)}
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
                item(CHANGE_LABELS.get(c.change_type, c.change_type), chip=CHANGE_TONES.get(c.change_type)),
                item(p.display_name if p else "?"),
                item(path + ("/" if c.is_dir else ""), tooltip=c.relative_path),
                item(c.category or "", chip=CATEGORY_TONES.get(c.category or "", "muted")),
                item(human_size(c.file_size) if c.file_size is not None else "", c.file_size or 0, color="muted"),
                item(format_when(dates.get(c.scan_id)), dates.get(c.scan_id, 0), color="muted"),
            ]))
        self.changes_table.set_rows(rows)

    def _refresh_candidates(self) -> None:
        rows = []
        for c in self.ctx.saves.candidate_folders(include_uninteresting=self.show_all.isChecked()):
            if c.marked_as:
                status, tone = "Managed", "accent"
            elif c.is_new:
                status, tone = "New", "ok"
            else:
                status, tone = "", None
            rows.append((c, [
                item(c.game_name, bold=True),
                item(c.display_path, tooltip=c.absolute_path),
                item(c.category.value, chip=CATEGORY_TONES.get(c.category.value, "muted")),
                item(f"{c.confidence}%", c.confidence, chip=confidence_tone(c.confidence)),
                item(c.file_count, c.file_count, color="muted"),
                item(format_when(c.last_modified), c.last_modified, color="muted"),
                item(status, (2 if c.is_new else 0) + (1 if c.marked_as else 0), chip=tone),
            ]))
        self.cand_table.set_rows(rows)

    def _apply_filters(self) -> None:
        pid = self.prefix_combo.currentData()
        cat = self.category_combo.currentData()
        change = self.change_combo.currentData()
        only_new = self.only_new.isChecked()
        self.changes_table.proxy.set_predicate(
            lambda c: (pid is None or c.prefix_id == pid) and (cat is None or c.category == cat)
            and (change is None or c.change_type == change))
        self.cand_table.proxy.set_predicate(
            lambda c: (pid is None or c.prefix_id == pid) and (cat is None or c.category.value == cat)
            and (not only_new or c.is_new))
        for t in (self.changes_table, self.cand_table):
            t.proxy.setFilterFixedString(self.text.text())

    # ---------------------------------------------------------- selection

    def _target(self):
        """(prefix, folder path, suggested category, info) for the current selection."""
        if self.tabs.currentIndex() == CANDIDATES:
            c = self.cand_table.selected_payload()
            if c is None:
                return None
            counts = ", ".join(f"{v} {k}" for k, v in sorted(c.category_counts.items(), key=lambda kv: -kv[1]))
            info = f"{c.category.value} · {c.confidence}% · {'; '.join(c.reasons)} · files: {counts}"
            if c.marked_as:
                info = f"Already managed as {LABELS.get(c.marked_as, c.marked_as)} · " + info
            return self.ctx.db.get_prefix(c.prefix_id), Path(c.absolute_path), c.suggested_user_category, info
        ch = self.changes_table.selected_payload()
        if ch is None:
            return None
        p = self.ctx.db.get_prefix(ch.prefix_id)
        full = Path(p.prefix_path) / ch.relative_path
        folder = full if ch.is_dir else full.parent
        info = f"{CHANGE_LABELS.get(ch.change_type, ch.change_type)}: {user_relative(ch.relative_path)}"
        return p, folder, "files" if p.is_folder else "save", info

    def _update_detail(self) -> None:
        t = self._target()
        if t is None:
            self.detail.clear()
            return
        prefix, folder, _, info = t
        name = prefix.display_name if prefix else "?"
        at_root = prefix is not None and folder == Path(prefix.prefix_path)
        self.detail.show_item(name if at_root else f"{name} — {folder.name}", str(folder), info)

    # ------------------------------------------------------------ actions

    def manage(self) -> None:
        t = self._target()
        if t is None:
            return
        prefix, folder, suggested, info = t
        dlg = MarkFolderDialog(self, str(folder), prefix.display_name, suggested, folder.name, info,
                               owner_label="Folder" if prefix.is_folder else "Game")
        if not dlg.exec():
            return
        try:
            self.ctx.saves.mark_folder(prefix.id, str(folder), dlg.category, dlg.label_text)
        except (ValueError, OSError) as exc:
            show_error(self, "Cannot manage folder", str(exc))
            return
        self.ctx.notify.emit(f"Added “{dlg.label_text or folder.name}” to Managed Folders", "success")
        self.ctx.data_changed.emit()

    def open(self) -> None:
        t = self._target()
        if t:
            open_folder(self, t[1])

    def copy_path(self) -> None:
        t = self._target()
        if t:
            copy_to_clipboard(str(t[1]))
            self.ctx.notify.emit("Path copied", "info")
