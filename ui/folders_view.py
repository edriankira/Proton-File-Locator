"""Folders: any folder on disk, scanned and tracked like a Proton prefix."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QWidget

from database.models import ProtonPrefix
from ui.dialogs.confirm_dialog import confirm
from ui.proton_library import LocationListView
from ui.widgets import button, item, show_error

# Adding these is allowed, but they can hold a very large number of files.
BROAD_FOLDERS = {str(Path.home()), "/home", "/run/media", "/mnt", "/media"}


class FoldersView(LocationListView):
    KIND = "folder"
    TITLE = "Folders"
    SUBTITLE = "Track any folder — Documents, Downloads, emulators. Scans show what's new, changed or deleted."
    NOUN, NOUNS = "folder", "folders"
    SEARCH_HINT = "Search by name or path"
    EMPTY_TEXT = "No folders yet.\nUse “Add folder…” to track any folder on your Deck."
    SELECT_HINT = "Select a folder."
    COLUMNS = ["Name", "Files", "Last activity", "Last scanned", "Monitoring"]
    WIDTHS = {1: 80, 2: 150, 3: 150, 4: 130}

    def header_actions(self) -> list[QWidget]:
        return [button("Add folder…", self.add_folder, icon_name="plus"), *super().header_actions()]

    def detail_actions(self) -> list[QWidget]:
        return super().detail_actions() + [button("Remove…", self.remove, "danger", "x")]

    def row_items(self, p: ProtonPrefix) -> list:
        return [item(p.display_name, bold=True, sub=p.prefix_path, tooltip=p.prefix_path), *self._scan_columns(p)]

    def browse_subtitle(self) -> str:
        return "Read-only view of this folder. Select a sub-folder and choose “Manage selected folder…”."

    def add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder to track", str(Path.home()))
        if not folder:
            return
        if os.path.realpath(folder) in BROAD_FOLDERS and not confirm(
            self, "Large folder",
            f"{folder} may contain a very large number of files. Scanning it can take a while, and watching it "
            "for changes uses more resources. Your symlink and backup folders are skipped automatically.",
            confirm_text="Add anyway",
        ):
            return
        try:
            loc = self.ctx.scans.add_folder(folder)
        except (ValueError, OSError) as exc:
            show_error(self, "Cannot add folder", str(exc))
            return
        self.ctx.data_changed.emit()
        # The first scan only reads file details and records the baseline for later comparisons.
        self.scan_locations([loc])

    def remove(self) -> None:
        p = self._selected()
        if not p:
            return
        if not confirm(
            self, "Remove folder",
            "Stop tracking this folder? Its scan history and managed sub-folders are removed from the app. "
            "No files on disk are touched, and existing backups and symlinks are kept.",
            p.prefix_path, confirm_text="Remove from list", danger=True,
        ):
            return
        self.ctx.monitor.set_monitored(p, False)
        self.ctx.scans.remove_folder(p.id)
        self.ctx.notify.emit(f"Stopped tracking {p.display_name}", "success")
        self.ctx.data_changed.emit()
