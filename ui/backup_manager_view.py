"""Backup Manager: history, validation, restore and deletion."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget

from ui.context import AppContext
from ui.dialogs.confirm_dialog import confirm
from ui.save_manager_view import warn_if_running
from ui.widgets import DataTable, button, button_row, item, open_folder, page_header, show_error
from utils.filesystem import format_ts, human_size

STATUS_COLORS = {"ok": "ok", "unstable": "warn", "invalid": "danger", "missing": "danger"}


class BackupManagerView(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.addWidget(page_header(
            "Backup Manager",
            "Real copies of your save folders. Before any restore, the current save is backed up automatically.",
        ))
        row = QHBoxLayout()
        row.addWidget(QLabel("Save folder:"))
        self.location = QComboBox()
        self.location.setMinimumWidth(420)
        self.location.currentIndexChanged.connect(self._load_table)
        row.addWidget(self.location, 1)
        self.root_label = QLabel()
        self.root_label.setObjectName("muted")
        row.addWidget(self.root_label)
        lay.addLayout(row)

        self.table = DataTable(["Date", "Game / folder", "Type", "Size", "Files", "Status", "Note", "Backup path"],
                               stretch_column=None)
        lay.addWidget(self.table, 1)
        lay.addLayout(button_row(
            button("Back up selected folder", self.create, accent=True),
            button("Validate", self.validate),
            button("Restore…", self.restore),
            button("Open backup", self.open),
            button("Delete…", self.delete, danger=True),
        ))

    def select_location(self, location_id: int) -> None:
        self.refresh()
        idx = self.location.findData(location_id)
        if idx >= 0:
            self.location.setCurrentIndex(idx)

    def refresh(self) -> None:
        current = self.location.currentData()
        self.location.blockSignals(True)
        self.location.clear()
        self.location.addItem("All save folders", None)
        prefixes = {p.id: p for p in self.ctx.db.list_prefixes(include_missing=True)}
        self._names = {}
        for loc in self.ctx.db.list_save_locations():
            p = prefixes.get(loc.prefix_id)
            name = f"{p.display_name if p else '?'} – {loc.label or Path(loc.folder_path).name}"
            self._names[loc.id] = name
            self.location.addItem(name, loc.id)
        idx = self.location.findData(current)
        self.location.setCurrentIndex(max(idx, 0))
        self.location.blockSignals(False)
        self.root_label.setText(f"Backups stored in: {self.ctx.backups.backup_root}")
        self._load_table()

    def _load_table(self) -> None:
        loc_id = self.location.currentData()
        rows = []
        for b in self.ctx.db.list_backups(loc_id):
            rows.append((b, [
                item(format_ts(b.backup_date), b.backup_date),
                item(self._names.get(b.save_location_id, Path(b.source_path).name)),
                item("before restore" if b.kind == "pre_restore" else "manual"),
                item(human_size(b.backup_size), b.backup_size),
                item(b.file_count, b.file_count),
                item(b.status, color=STATUS_COLORS.get(b.status)),
                item(b.note or ""),
                item(b.backup_path),
            ]))
        self.table.set_rows(rows)
        self.table.resize_columns(400)

    def _backup(self):
        b = self.table.selected_payload()
        if b is None:
            QMessageBox.information(self, "Nothing selected", "Select a backup first.")
        return b

    def create(self) -> None:
        loc_id = self.location.currentData()
        if loc_id is None:
            QMessageBox.information(self, "Choose a folder", "Pick a save folder in the drop-down first.")
            return
        loc = self.ctx.db.get_save_location(loc_id)
        if not warn_if_running(self, self.ctx, loc.prefix_id, "Backing up"):
            return
        self.ctx.run("Creating backup", self.ctx.backups.create_backup, loc_id,
                     on_result=lambda b: self.ctx.status.emit(f"Backup created: {b.backup_path}"),
                     on_error=lambda m: show_error(self, "Backup failed", m))

    def validate(self) -> None:
        b = self._backup()
        if not b:
            return

        def done(problems):
            if problems:
                show_error(self, "Backup has problems", "\n".join(problems[:30]))
            else:
                QMessageBox.information(self, "Backup OK", "All files match the backup manifest.")

        self.ctx.run("Validating backup", self.ctx.backups.validate_backup, b.id, on_result=done,
                     on_error=lambda m: show_error(self, "Validation failed", m))

    def restore(self) -> None:
        b = self._backup()
        if not b:
            return
        if b.save_location_id:
            loc = self.ctx.db.get_save_location(b.save_location_id)
            if loc and not warn_if_running(self, self.ctx, loc.prefix_id, "Restoring"):
                return
        if not confirm(
            self, "Restore backup",
            "The save folder will be replaced with the contents of this backup.\n"
            "Close the game first. The current save folder will be backed up automatically before restoring.",
            f"Backup from {format_ts(b.backup_date)}:\n  {b.backup_path}\n\nWill be restored to:\n  {b.source_path}",
            confirm_text="Restore", danger=True,
            require_ack="I have closed the game and want to replace the current save",
        ):
            return

        def done(result):
            msg = f"Restored to {result.restored_to}."
            if result.safety_backup:
                msg += f"\nPrevious save kept at:\n{result.safety_backup.backup_path}"
            QMessageBox.information(self, "Restore complete", msg)

        self.ctx.run("Restoring backup", self.ctx.backups.restore_backup, b.id, confirmed=True,
                     on_result=done, on_error=lambda m: show_error(self, "Restore failed", m))

    def open(self) -> None:
        b = self._backup()
        if b:
            open_folder(self, b.backup_path)

    def delete(self) -> None:
        sel = self.table.selected_payloads()
        if not sel:
            QMessageBox.information(self, "Nothing selected", "Select one or more backups first.")
            return
        details = "\n".join(f"{format_ts(b.backup_date)}  {human_size(b.backup_size)}  {b.backup_path}" for b in sel)
        if not confirm(self, "Delete backups",
                       f"Permanently delete {len(sel)} backup(s)? Your current save folders are not affected.",
                       details, confirm_text="Delete", danger=True):
            return
        errors = []
        for b in sel:
            try:
                self.ctx.backups.delete_backup(b.id, confirmed=True)
            except Exception as exc:
                errors.append(f"{b.backup_path}: {exc}")
        if errors:
            show_error(self, "Some backups were not deleted", "\n".join(errors))
        self.ctx.data_changed.emit()
