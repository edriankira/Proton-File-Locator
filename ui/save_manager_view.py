"""Managed Folders: folders the user has confirmed, with link/backup actions."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QMessageBox, QVBoxLayout, QWidget

from core.file_classifier import user_relative
from core.process_monitor import find_running_games
from managers.symlink_manager import SymlinkError
from ui.context import AppContext
from ui.dialogs.confirm_dialog import confirm
from ui.dialogs.mark_folder_dialog import MarkFolderDialog
from ui.dialogs.symlink_dialog import SymlinkConfirmDialog
from ui.icons import icon
from ui.theme import COLORS
from ui.widgets import (
    DataTable, DetailPanel, SearchField, button, copy_to_clipboard, item, open_folder, page_header, show_error,
)
from utils.filesystem import folder_stats, format_ts, format_when, human_size

TYPE_TONES = {"save": "ok", "config": "warn", "profile": "accent", "files": "info", "other": "muted"}
SHORT_TYPES = {"save": "Save", "config": "Config", "profile": "Profile", "files": "Files", "other": "Other"}


def game_running_in(prefix_path: str) -> bool:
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
        self._stats: dict[int, object] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(page_header(
            "Managed Folders",
            "Folders you chose to keep track of — game saves, configs or any files. Link them for easy access; "
            "back them up for safety.",
            [button("Find folders", lambda: ctx.navigate.emit("detected"), "ghost", "search")],
        ))
        row = QHBoxLayout()
        self.search = SearchField("Search managed folders")
        self.search.textChanged.connect(lambda t: self.table.proxy.setFilterFixedString(t))
        row.addWidget(self.search, 1)
        self.count = QLabel()
        self.count.setObjectName("muted")
        row.addWidget(self.count)
        lay.addLayout(row)

        self.table = DataTable(
            ["Name", "Location", "Type", "Files", "Size", "Last modified", "Linked", "Backups"],
            stretch_column=0, widths={1: 210, 2: 110, 3: 70, 4: 90, 5: 140, 6: 90, 7: 100},
            empty_text="No managed folders yet.\nPick one under Detected Files → Candidate folders, "
                       "or browse a game or folder from Proton Library / Folders.",
        )
        self.table.selection_changed.connect(self._selection_changed)
        self.table.doubleClicked.connect(lambda _: self.open())
        lay.addWidget(self.table, 1)

        more = button("More", icon_name="chevron-down")
        menu = QMenu(more)
        for text, slot, icon_name in (
            ("Backup history", self.backup_history, "clock"), ("Copy path", self.copy_path, "copy"),
            ("Edit name / type…", self.edit, "edit"), (None, None, None),
            ("Stop managing…", self.unmark, "x"),
        ):
            if text is None:
                menu.addSeparator()
            else:
                menu.addAction(icon(icon_name, COLORS["text"], 18), text, slot)
        more.setMenu(menu)
        self.detail = DetailPanel("Select a managed folder.", [
            button("Back up now", self.create_backup, "primary", "backup"),
            button("Create symlink…", self.create_symlink, icon_name="link"),
            button("Open folder", self.open, icon_name="folder"),
            more,
        ])
        lay.addWidget(self.detail)

        t = self.table
        t.add_menu_action("Back up now", self.create_backup, "backup")
        t.add_menu_action("Create symlink…", self.create_symlink, "link")
        t.add_menu_action("Open folder", self.open, "folder")
        t.add_menu_action("Backup history", self.backup_history, "clock")
        t.add_menu_action("Copy path", self.copy_path, "copy")
        t.add_menu_action("Edit name / type…", self.edit, "edit")
        t.add_menu_separator()
        t.add_menu_action("Stop managing…", self.unmark, "x")

    def refresh(self) -> None:
        db = self.ctx.db
        prefixes = {p.id: p for p in db.list_prefixes(include_missing=True)}
        self._links: dict[int, int] = {}
        for link in db.list_symlinks():
            if link.save_location_id and link.status == "ok":
                self._links[link.save_location_id] = self._links.get(link.save_location_id, 0) + 1
        self._backups: dict[int, list] = {}
        for b in db.list_backups():
            if b.save_location_id:
                self._backups.setdefault(b.save_location_id, []).append(b)
        rows = []
        self._stats = {}
        for loc in db.list_save_locations():
            p = prefixes.get(loc.prefix_id)
            exists = Path(loc.folder_path).is_dir()
            st = folder_stats(Path(loc.folder_path)) if exists else None
            self._stats[loc.id] = st
            n_links = self._links.get(loc.id, 0)
            n_backups = len(self._backups.get(loc.id, []))
            rows.append((loc, [
                item(loc.label or Path(loc.folder_path).name, bold=True),
                item(p.display_name if p else "?"),
                item(SHORT_TYPES.get(loc.category, loc.category), chip=TYPE_TONES.get(loc.category, "muted")),
                item(st.file_count if st else "missing", st.file_count if st else -1,
                     color="muted" if exists else "danger"),
                item(human_size(st.total_size) if st else "–", st.total_size if st else 0, color="muted"),
                item(format_when(st.latest_mtime) if st else "–", st.latest_mtime if st else 0, color="muted"),
                item("Yes" if n_links else "", n_links, chip="accent"),
                item(n_backups or "", n_backups, chip="ok"),
            ]))
        self.table.set_rows(rows)
        self.count.setText(f"{len(rows)} folders")

    def _selection_changed(self) -> None:
        loc = self.table.selected_payload()
        if loc is None:
            self.detail.clear()
            return
        p = self.ctx.db.get_prefix(loc.prefix_id)
        st = self._stats.get(loc.id)
        backups = self._backups.get(loc.id, [])
        parts = []
        if st:
            parts.append(f"{st.file_count} files · {human_size(st.total_size)} · modified {format_when(st.latest_mtime)}")
        else:
            parts.append("Folder is missing")
        parts.append(f"{self._links.get(loc.id, 0)} symlink(s)")
        parts.append(f"last backup {format_when(backups[0].backup_date)}" if backups else "never backed up")
        rel = user_relative(str(Path(loc.folder_path).relative_to(p.prefix_path))) if p else ""
        title = f"{loc.label or Path(loc.folder_path).name} — {p.display_name if p else '?'}"
        self.detail.show_item(title, loc.folder_path, " · ".join(parts) + (f"\n{rel}" if rel else ""))

    def _loc(self):
        return self.table.selected_payload()

    def create_symlink(self) -> None:
        loc = self._loc()
        if not loc:
            return
        plan = self.ctx.symlinks.plan_for_location(loc)
        dlg = SymlinkConfirmDialog(self, self.ctx.symlinks, plan)
        if not dlg.exec():
            return
        try:
            link = self.ctx.symlinks.execute(dlg.plan, confirmed=True,
                                             replace_existing_symlink=dlg.replace_existing)
        except (SymlinkError, OSError) as exc:
            show_error(self, "Symlink not created", str(exc))
            return
        self.ctx.notify.emit(f"Symlink created at {link.destination_path}", "success")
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
            if b.status == "unstable":
                QMessageBox.warning(self, "Backup may be inconsistent",
                                    "Files changed while copying – the game may have been running.\n"
                                    "The backup was kept and marked 'unstable'. Close the game and back up again.")
            else:
                self.ctx.notify.emit(f"Backed up {b.file_count} files ({human_size(b.backup_size)})", "success")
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
            self.ctx.notify.emit("Path copied", "info")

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
                   "Remove this folder from Managed Folders? No files, symlinks or backups are deleted.",
                   loc.folder_path, confirm_text="Remove from list"):
            self.ctx.saves.unmark(loc.id)
            self.ctx.data_changed.emit()
