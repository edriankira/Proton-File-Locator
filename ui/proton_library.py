"""Proton Library: every detected prefix. Also the base for the Folders page."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QHBoxLayout, QInputDialog, QLabel, QVBoxLayout, QWidget

from database.models import ProtonPrefix
from ui.context import AppContext
from ui.dialogs.browse_prefix_dialog import BrowsePrefixDialog
from ui.dialogs.mark_folder_dialog import MarkFolderDialog
from ui.dialogs.report_dialogs import ScanHistoryDialog
from ui.widgets import DataTable, DetailPanel, SearchField, button, item, open_folder, page_header, show_error
from utils.filesystem import format_when

SOURCE_TEXT = {"steam": "Steam game", "shortcut": "Non-Steam shortcut", "user": "Renamed by you", None: "Unidentified"}


class LocationListView(QWidget):
    """A list of scan locations (one kind) with scan/browse/watch actions."""

    KIND = "proton"
    TITLE = ""
    SUBTITLE = ""
    NOUN, NOUNS = "location", "locations"
    SEARCH_HINT = "Search"
    EMPTY_TEXT = ""
    SELECT_HINT = ""
    COLUMNS: list[str] = []
    WIDTHS: dict[int, int] = {}

    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.scan_btn = button("Scan selected", self.scan_selected, "primary", "scan")
        lay.addWidget(page_header(self.TITLE, self.SUBTITLE, self.header_actions() + [self.scan_btn]))

        row = QHBoxLayout()
        self.search = SearchField(self.SEARCH_HINT)
        row.addWidget(self.search, 1)
        self.count = QLabel()
        self.count.setObjectName("muted")
        row.addWidget(self.count)
        lay.addLayout(row)

        self.table = DataTable(self.COLUMNS, stretch_column=0, widths=self.WIDTHS, empty_text=self.EMPTY_TEXT)
        self.table.verticalHeader().setDefaultSectionSize(56)  # room for the second line under the name
        self.search.textChanged.connect(self._filter)
        self.table.doubleClicked.connect(lambda _: self.browse())
        self.table.selection_changed.connect(self._selection_changed)
        lay.addWidget(self.table, 1)

        self.monitor_btn = button("Watch", self.toggle_monitor, icon_name="activity",
                                  tooltip="Include in automatic folder monitoring")
        self.detail = DetailPanel(self.SELECT_HINT, self.detail_actions())
        lay.addWidget(self.detail)

        t = self.table
        t.add_menu_action("Scan", self.scan_selected, "scan")
        t.add_menu_action("Browse files…", self.browse, "folder")
        t.add_menu_action("Rename…", self.rename, "edit")
        t.add_menu_action("Open folder", self.open, "folder")
        t.add_menu_separator()
        t.add_menu_action("Toggle monitoring", self.toggle_monitor, "activity")
        t.add_menu_action("Scan history", self.history, "clock")

    # ------------------------------------------------------- per-kind hooks

    def header_actions(self) -> list[QWidget]:
        return [button("Scan all", self.scan_all, icon_name="scan")]

    def detail_actions(self) -> list[QWidget]:
        return [
            button("Browse files…", self.browse, "primary", "folder"),
            button("Rename…", self.rename, icon_name="edit"),
            button("Open folder", self.open, icon_name="folder"),
            self.monitor_btn,
            button("Scan history", self.history, icon_name="clock"),
        ]

    def row_items(self, p: ProtonPrefix) -> list:
        raise NotImplementedError

    def detail_info(self, p: ProtonPrefix) -> str:
        return ""

    def browse_subtitle(self) -> str:
        return ""

    # ----------------------------------------------------------------- data

    def refresh(self) -> None:
        self.table.set_rows([(p, self.row_items(p)) for p in self.ctx.db.list_prefixes(kind=self.KIND)])
        self._filter()

    def _filter(self) -> None:
        self.table.proxy.setFilterFixedString(self.search.text())
        shown, total = self.table.proxy.rowCount(), self.table.source.rowCount()
        self.count.setText(f"{shown} of {total}" if shown != total else f"{total} {self.NOUNS}")

    def _scan_columns(self, p: ProtonPrefix) -> list:
        return [
            item(p.file_count if p.last_scanned else "–", p.file_count),
            item(format_when(p.last_modified) if p.last_modified else "–", p.last_modified or 0),
            item(format_when(p.last_scanned), p.last_scanned or 0, color=None if p.last_scanned else "warn"),
            item("Watching" if p.monitored else "", p.monitored, chip="ok"),
        ]

    def _selection_changed(self) -> None:
        sel = self.table.selected_payloads()
        self.scan_btn.setEnabled(bool(sel))
        self.scan_btn.setText(f" Scan {len(sel)} selected" if len(sel) > 1 else " Scan selected")
        if not sel:
            self.detail.clear()
            return
        p = sel[0]
        info = self.detail_info(p)
        info += (f" · {p.file_count} files · scanned {format_when(p.last_scanned)}" if p.last_scanned
                 else " · not scanned yet")
        self.detail.show_item(p.display_name if len(sel) == 1 else f"{len(sel)} {self.NOUNS} selected",
                              p.prefix_path, info.lstrip(" ·"))
        self.monitor_btn.setText("Stop watching" if p.monitored else "Watch")

    def _selected(self, many: bool = False):
        sel = self.table.selected_payloads()
        if many:
            return sel
        return sel[0] if sel else None

    # -------------------------------------------------------------- actions

    def scan_selected(self) -> None:
        self.scan_locations(self._selected(many=True))

    def scan_locations(self, locations: list[ProtonPrefix]) -> None:
        if not locations:
            return

        def work(cancel_event):
            reports = []
            for p in locations:
                if cancel_event.is_set():
                    break
                reports.append(self.ctx.scans.scan_prefix(p.id, "manual", cancel_event))
            return reports

        def done(reports):
            if len(reports) == 1:
                r = reports[0]
                msg = (f"{r.prefix.display_name}: baseline recorded. Scan again later to see what changed."
                       if r.is_baseline else f"{r.prefix.display_name}: {r.changes.summary()}")
            else:
                changed = sum(1 for r in reports if not r.changes.is_empty and not r.is_baseline)
                msg = f"Scanned {len(reports)} {self.NOUNS} · {changed} with changes"
            self.ctx.notify.emit(msg, "success")

        self.ctx.run(f"Scanning {len(locations)} {self.NOUN if len(locations) == 1 else self.NOUNS}", work,
                     on_result=done, cancellable=True, on_error=lambda m: show_error(self, "Scan failed", m))

    def scan_all(self) -> None:
        self.ctx.run(f"Scanning all {self.NOUNS}", self.ctx.scans.scan_all, "manual", with_progress=True,
                     cancellable=True, kind=self.KIND,
                     on_result=lambda rs: self.ctx.notify.emit(f"Scanned {len(rs)} {self.NOUNS}", "success"))

    def rename(self) -> None:
        p = self._selected()
        if not p:
            return
        name, ok = QInputDialog.getText(self, "Rename", "Display name\n(leave empty to use the default name)",
                                        text=p.game_name or "")
        if ok:
            self.ctx.db.rename_prefix(p.id, name)
            if not name.strip() and not p.is_folder:
                self.ctx.scans.refresh_prefixes()  # restore the detected name, if any
            self.ctx.data_changed.emit()

    def browse(self) -> None:
        p = self._selected()
        if not p:
            return
        dlg = BrowsePrefixDialog(self, p.prefix_path, p.display_name, self.browse_subtitle())
        if dlg.exec() and dlg.selected_folder:
            suggested = "files" if p.is_folder else "save"
            mark = MarkFolderDialog(self, dlg.selected_folder, p.display_name, suggested,
                                    label=Path(dlg.selected_folder).name, owner_label=self.NOUN.capitalize())
            if mark.exec():
                try:
                    self.ctx.saves.mark_folder(p.id, dlg.selected_folder, mark.category, mark.label_text)
                except (ValueError, OSError) as exc:
                    show_error(self, "Cannot manage folder", str(exc))
                    return
                self.ctx.notify.emit(f"Added {Path(dlg.selected_folder).name} to Managed Folders", "success")
                self.ctx.data_changed.emit()

    def open(self) -> None:
        p = self._selected()
        if p:
            open_folder(self, p.prefix_path)

    def toggle_monitor(self) -> None:
        sel = self._selected(many=True)
        if not sel:
            return
        watch = not sel[0].monitored
        for p in sel:
            self.ctx.monitor.set_monitored(p, watch)
        if watch and not self.ctx.settings.auto_monitor:
            self.ctx.notify.emit("Saved. Turn on automatic monitoring in Settings to start watching.", "warn")
        self.ctx.data_changed.emit()

    def history(self) -> None:
        p = self._selected()
        if p:
            ScanHistoryDialog(self, p.display_name, self.ctx.db.list_scan_history(p.id)).exec()


class ProtonLibraryView(LocationListView):
    KIND = "proton"
    TITLE = "Proton Library"
    SUBTITLE = "Every Proton prefix in your Steam libraries. Non-Steam games show a generated ID — rename them."
    NOUN, NOUNS = "prefix", "prefixes"
    SEARCH_HINT = "Search by name, folder or Proton ID"
    EMPTY_TEXT = "No Proton prefixes found.\nAdd your Steam folder in Settings if it lives somewhere unusual."
    SELECT_HINT = "Select a game to see its prefix."
    COLUMNS = ["Name", "Proton ID", "Files", "Last activity", "Last scanned", "Monitoring"]
    WIDTHS = {1: 130, 2: 80, 3: 150, 4: 150, 5: 130}

    def header_actions(self) -> list[QWidget]:
        return [button("Refresh", self.refresh_prefixes, "ghost", "refresh", "Re-detect libraries and prefixes"),
                *super().header_actions()]

    def row_items(self, p: ProtonPrefix) -> list:
        return [
            item(p.display_name, color=None if p.game_name else "muted", bold=bool(p.game_name),
                 sub=p.install_folder_name, tooltip=p.install_dir),
            item(p.proton_id, int(p.proton_id) if p.proton_id.isdigit() else p.proton_id, color="muted"),
            *self._scan_columns(p),
        ]

    def detail_info(self, p: ProtonPrefix) -> str:
        info = f"{SOURCE_TEXT.get(p.name_source, 'Unidentified')} · Proton ID {p.proton_id}"
        return f"Game folder: {p.install_dir}\n{info}" if p.install_dir else info

    def browse_subtitle(self) -> str:
        return ("Read-only view of the game's Windows user folder. "
                "Select a folder and choose “Manage selected folder…”.")

    def refresh_prefixes(self) -> None:
        self.ctx.run("Discovering Proton prefixes", self.ctx.scans.refresh_prefixes,
                     on_result=lambda ps: self.ctx.notify.emit(f"Found {len(ps)} Proton prefixes", "success"))
