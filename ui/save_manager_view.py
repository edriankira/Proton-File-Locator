"""Save Manager: folders the user has confirmed, with link/backup actions."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QMessageBox, QVBoxLayout, QWidget

from core.file_classifier import user_relative
from core.process_monitor import find_running_games
from managers.symlink_manager import SymlinkError
from ui.context import AppContext
from ui.dialogs.confirm_dialog import confirm
from ui.dialogs.mark_folder_dialog import LABELS, MarkFolderDialog
from ui.dialogs.symlink_dialog import SymlinkConfirmDialog
from ui.widgets import (
    DataTable, button, button_row, copy_to_clipboard, item, open_folder, page_header, path_label, show_error,
)
from utils.filesystem import folder_stats, format_ts, human_size


def game_running_in(prefix_path: str) -> bool:
    import os
    try:
        return os.path.realpath(prefix_path) in find_running_games()
    except Exception:
        return False


def warn_if_running(parent: QWidget, ctx: AppContext, prefix_id: int, action: str) -> bool:
    """Return True if it's OK to continue."""
    prefix = ctx.db.get_prefix(prefix_id)
    if prefix and game_running_in(prefix.prefix_path):
        return confirm(
            parent, "Game is running",
            f"{prefix.display_name} appears to be running right now. {action} while the game is "
            "writing its saves can produce an incomplete copy.\n\nClose the game first, then try again.",
            confirm_text="Continue anyway", danger=True,
        )
    return True


class SaveManagerView(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.addWidget(page_header(
            "Save Manager",
            "Folders you confirmed as saves, configs or profiles. Create symlinks for convenient access "
            "and real backup copies for safety.",
        ))
        self.table = DataTable(["Game", "Proton ID", "Label", "Type", "Files", "Size", "Last modified",
                                "Symlinks", "Backups", "Folder"], stretch_column=None)
        self.table.selectionModel().selectionChanged.connect(self._selected_changed)
        lay.addWidget(self.table, 1)
        self.path = path_label()
        lay.addWidget(self.path)
        lay.addLayout(button_row(
            button("Create symlink…", self.create_symlink, accent=True),
            button("Create backup", self.create_backup, accent=True),
            button("Backup history", self.backup_history),
            button("Open folder", self.open),
            button("Copy path", self.copy_path),
            button("Edit…", self.edit),
            button("Stop managing", self.unmark, danger=True,
                   tooltip="Remove from this list. No files are touched."),
        ))

    def refresh(self) -> None:
        db = self.ctx.db
        prefixes = {p.id: p for p in db.list_prefixes(include_missing=True)}
        links: dict[int, int] = {}
        for l in db.list_symlinks():
            if l.save_location_id:
                links[l.save_location_id] = links.get(l.save_location_id, 0) + 1
        backups: dict[int, int] = {}
        for b in db.list_backups():
            if b.save_location_id:
                backups[b.save_location_id] = backups.get(b.save_location_id, 0) + 1
        rows = []
        for loc in db.list_save_locations():
            p = prefixes.get(loc.prefix_id)
            exists = Path(loc.folder_path).is_dir()
            st = folder_stats(Path(loc.folder_path)) if exists else None
            rel = user_relative(str(Path(loc.folder_path).relative_to(p.prefix_path))) if p else loc.folder_path
            rows.append((loc, [
                item(p.display_name if p else "?"),
                item(p.proton_id if p else "?"),
                item(loc.label or ""),
                item(LABELS.get(loc.category, loc.category)),
                item(st.file_count if st else "missing", st.file_count if st else -1,
                     color=None if exists else "danger"),
                item(human_size(st.total_size) if st else "-", st.total_size if st else 0),
                item(format_ts(st.latest_mtime) if st else "-", st.latest_mtime if st else 0),
                item(links.get(loc.id, 0), links.get(loc.id, 0)),
                item(backups.get(loc.id, 0), backups.get(loc.id, 0)),
                item(rel, tooltip=loc.folder_path),
            ]))
        self.table.set_rows(rows)
        self.table.resize_columns(420)

    def _selected_changed(self) -> None:
        loc = self.table.selected_payload()
        self.path.setText(loc.folder_path if loc else "")

    def _loc(self):
        loc = self.table.selected_payload()
        if loc is None:
            QMessageBox.information(self, "Nothing selected", "Select a save folder first.")
        return loc

    def create_symlink(self) -> None:
        loc = self._loc()
        if not loc:
            return
        plan = self.ctx.symlinks.plan_for_location(loc)
        dlg = SymlinkConfirmDialog(self, self.ctx.symlinks, plan)
        if not dlg.exec():
            self.ctx.status.emit("Symlink creation cancelled")
            return
        try:
            link = self.ctx.symlinks.execute(dlg.plan, confirmed=True,
                                             replace_existing_symlink=dlg.replace_existing)
        except (SymlinkError, OSError) as exc:
            show_error(self, "Symlink not created", str(exc))
            return
        self.ctx.status.emit(f"Symlink created: {link.destination_path} → {link.source_path}")
        self.ctx.data_changed.emit()

    def create_backup(self) -> None:
        loc = self._loc()
        if not loc or not warn_if_running(self, self.ctx, loc.prefix_id, "Backing up"):
            return
        dest = self.ctx.backups.backup_dir_for(loc)
        if not confirm(self, "Create backup",
                       "A full copy of this folder will be made. Close the game before backing up.",
                       f"Source:\n  {loc.folder_path}\n\nBackup folder:\n  {dest}/backup_<date>_<time>",
                       confirm_text="Create backup"):
            return

        def done(b):
            msg = f"Backup created: {b.backup_path} ({human_size(b.backup_size)}, {b.file_count} files)"
            if b.status == "unstable":
                QMessageBox.warning(self, "Backup may be inconsistent",
                                    "Files changed while copying – the game may have been running.\n"
                                    "The backup was kept and marked 'unstable'. Close the game and back up again.")
            self.ctx.status.emit(msg)
            self._offer_retention(loc.id)

        self.ctx.run("Creating backup", self.ctx.backups.create_backup, loc.id, on_result=done,
                     on_error=lambda m: show_error(self, "Backup failed", m))

    def _offer_retention(self, location_id: int) -> None:
        old = self.ctx.backups.retention_candidates(location_id)
        if not old:
            return
        details = "\n".join(f"{format_ts(b.backup_date)}  {human_size(b.backup_size)}  {b.backup_path}" for b in old)
        if confirm(self, "Delete old backups?",
                   f"You have more than {self.ctx.settings.backup_retention} backups of this folder. "
                   f"Delete the {len(old)} oldest?", details, confirm_text="Delete old backups", danger=True):
            errors = []
            for b in old:
                try:
                    self.ctx.backups.delete_backup(b.id, confirmed=True)
                except Exception as exc:
                    errors.append(str(exc))
            if errors:
                show_error(self, "Some backups were not deleted", "\n".join(errors))
            self.ctx.data_changed.emit()

    def backup_history(self) -> None:
        loc = self._loc()
        if loc:
            self.ctx.navigate.emit("backups")
            self.window().views["backups"].select_location(loc.id)

    def open(self) -> None:
        loc = self._loc()
        if loc:
            open_folder(self, loc.folder_path)

    def copy_path(self) -> None:
        loc = self._loc()
        if loc:
            copy_to_clipboard(loc.folder_path)
            self.ctx.status.emit("Path copied")

    def edit(self) -> None:
        loc = self._loc()
        if not loc:
            return
        p = self.ctx.db.get_prefix(loc.prefix_id)
        dlg = MarkFolderDialog(self, loc.folder_path, p.display_name if p else "?", loc.category, loc.label or "")
        if dlg.exec():
            self.ctx.db.update_save_location(loc.id, dlg.category, dlg.label_text)
            self.ctx.data_changed.emit()

    def unmark(self) -> None:
        loc = self._loc()
        if not loc:
            return
        if confirm(self, "Stop managing folder",
                   "Remove this folder from the Save Manager? No files, symlinks or backups are deleted.",
                   loc.folder_path, confirm_text="Remove from list"):
            self.ctx.saves.unmark(loc.id)
            self.ctx.data_changed.emit()
