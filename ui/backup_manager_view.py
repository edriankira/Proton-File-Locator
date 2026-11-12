"""Backup Manager: history, validation, restore and deletion."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QMessageBox, QVBoxLayout, QWidget

from ui.context import AppContext
from ui.dialogs.confirm_dialog import confirm
from ui.save_manager_view import warn_if_running
from ui.widgets import DataTable, DetailPanel, button, item, open_folder, page_header, path_label, show_error
from utils.filesystem import format_ts, format_when, human_size

STATUS = {"ok": ("Verified", "ok"), "unstable": ("Unstable", "warn"), "invalid": ("Damaged", "danger"),
          "missing": ("Missing", "danger")}


class BackupManagerView(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self._names: dict[int, str] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.create_btn = button("Back up now", self.create, "primary", "backup")
        lay.addWidget(page_header(
            "Backups",
            "Real copies of your save folders. Restoring always backs up the current save first.",
            [self.create_btn],
        ))
        row = QHBoxLayout()
        self.location = QComboBox()
        self.location.setMinimumWidth(380)
        self.location.currentIndexChanged.connect(self._location_changed)
        row.addWidget(self.location)
        self.root_label = path_label()
        row.addWidget(self.root_label, 1)
        lay.addLayout(row)

        self.table = DataTable(
            ["Date", "Save folder", "Type", "Size", "Files", "Status"],
            stretch_column=1, widths={0: 180, 2: 140, 3: 100, 4: 70, 5: 120},
            sort=(0, Qt.DescendingOrder),
            empty_text="No backups yet.\nBack up a folder from Managed Folders or with “Back up now”.",
        )
        self.table.selection_changed.connect(self._selection_changed)
        lay.addWidget(self.table, 1)

        self.detail = DetailPanel("Select a backup.", [
            button("Restore…", self.restore, "primary", "restore"),
            button("Verify", self.validate, icon_name="shield"),
            button("Open folder", self.open, icon_name="folder"),
            button("Delete…", self.delete, "danger", "trash"),
        ])
        lay.addWidget(self.detail)
        t = self.table
        t.add_menu_action("Restore…", self.restore, "restore")
        t.add_menu_action("Verify", self.validate, "shield")
        t.add_menu_action("Open folder", self.open, "folder")
        t.add_menu_separator()
        t.add_menu_action("Delete…", self.delete, "trash")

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
            name = f"{p.display_name if p else '?'} — {loc.label or Path(loc.folder_path).name}"
            self._names[loc.id] = name
            self.location.addItem(name, loc.id)
        idx = self.location.findData(current)
        self.location.setCurrentIndex(max(idx, 0))
        self.location.blockSignals(False)
        self.root_label.setText(f"Stored in {self.ctx.backups.backup_root}")
        self._location_changed()

    def _location_changed(self) -> None:
        loc_id = self.location.currentData()
        self.create_btn.setEnabled(loc_id is not None)
        self.create_btn.setToolTip("" if loc_id else "Choose a save folder first")
        rows = []
        for b in self.ctx.db.list_backups(loc_id):
            text, tone = STATUS.get(b.status, (b.status, "muted"))
            rows.append((b, [
                item(format_when(b.backup_date), b.backup_date, bold=True, tooltip=format_ts(b.backup_date)),
                item(self._names.get(b.save_location_id, Path(b.source_path).name)),
                item("Pre-restore" if b.kind == "pre_restore" else "Manual",
                     chip="accent" if b.kind == "pre_restore" else "muted"),
                item(human_size(b.backup_size), b.backup_size, color="muted"),
                item(b.file_count, b.file_count, color="muted"),
                item(text, chip=tone),
            ]))
        self.table.set_rows(rows)

    def _selection_changed(self) -> None:
        sel = self.table.selected_payloads()
        if not sel:
            self.detail.clear()
            return
        b = sel[0]
        if len(sel) > 1:
            total = sum(x.backup_size for x in sel)
            self.detail.show_item(f"{len(sel)} backups selected", "", f"{human_size(total)} in total")
            return
        info = f"{b.file_count} files · {human_size(b.backup_size)} · created {format_when(b.backup_date)}"
        info += f"\nRestores to {b.source_path}"
        if b.note:
            info += f"\n{b.note}"
        self.detail.show_item(f"Backup from {format_ts(b.backup_date)[:16]}", b.backup_path, info)

    def _backup(self):
        return self.table.selected_payload()

    def create(self) -> None:
        loc_id = self.location.currentData()
        if loc_id is None:
            return
        loc = self.ctx.db.get_save_location(loc_id)
        if not warn_if_running(self, self.ctx, loc.prefix_id, "Backing up"):
            return
        self.ctx.run("Creating backup", self.ctx.backups.create_backup, loc_id,
                     on_result=lambda b: self.ctx.notify.emit(
                         f"Backed up {b.file_count} files ({human_size(b.backup_size)})", "success"),
                     on_error=lambda m: show_error(self, "Backup failed", m))

    def validate(self) -> None:
        b = self._backup()
        if not b:
            return

        def done(problems):
            if problems:
                show_error(self, "Backup has problems", "\n".join(problems[:30]))
            else:
                self.ctx.notify.emit("Backup verified — every file matches its checksum", "success")

        self.ctx.run("Verifying backup", self.ctx.backups.validate_backup, b.id, on_result=done,
                     on_error=lambda m: show_error(self, "Verification failed", m))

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
                msg += f"\n\nYour previous save was kept at:\n{result.safety_backup.backup_path}"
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
        else:
            self.ctx.notify.emit(f"Deleted {len(sel)} backup(s)", "success")
        self.ctx.data_changed.emit()
