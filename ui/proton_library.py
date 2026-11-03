"""Proton Library: every detected prefix."""

from __future__ import annotations

from PySide6.QtWidgets import QInputDialog, QLineEdit, QMessageBox, QVBoxLayout, QWidget

from ui.context import AppContext
from ui.dialogs.browse_prefix_dialog import BrowsePrefixDialog
from ui.dialogs.mark_folder_dialog import MarkFolderDialog
from ui.dialogs.report_dialogs import ScanHistoryDialog
from ui.widgets import DataTable, button, button_row, item, open_folder, page_header, show_error
from utils.filesystem import format_ts


class ProtonLibraryView(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.addWidget(page_header(
            "Proton Library",
            "All Proton prefixes found in your Steam libraries and manually added folders. "
            "Non-Steam games show a generated ID; rename them to something recognisable.",
        ))
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter by name or ID…")
        lay.addWidget(self.filter)

        self.table = DataTable(["Name", "Proton ID", "Files", "Last scanned", "Last modified", "Monitored",
                                "Name source", "Prefix path"], stretch_column=None)
        self.filter.textChanged.connect(self.table.proxy.setFilterFixedString)
        self.table.doubleClicked.connect(lambda _: self.browse())
        lay.addWidget(self.table, 1)

        lay.addLayout(button_row(
            button("Scan selected", self.scan_selected, accent=True),
            button("Scan all", self.scan_all),
            button("Refresh list", self.refresh_prefixes, tooltip="Re-detect libraries and prefixes"),
        ))
        lay.addLayout(button_row(
            button("Rename…", self.rename),
            button("Browse…", self.browse),
            button("Open folder", self.open),
            button("Toggle monitoring", self.toggle_monitor,
                   tooltip="Include this prefix in automatic folder monitoring"),
            button("History", self.history),
        ))

    def refresh(self) -> None:
        rows = []
        for p in self.ctx.db.list_prefixes():
            rows.append((p, [
                item(p.display_name, color=None if p.game_name else "muted"),
                item(p.proton_id, int(p.proton_id) if p.proton_id.isdigit() else p.proton_id),
                item(p.file_count, p.file_count),
                item(format_ts(p.last_scanned) if p.last_scanned else "never", p.last_scanned or 0),
                item(format_ts(p.last_modified), p.last_modified or 0),
                item("yes" if p.monitored else "", p.monitored),
                item(p.name_source or ""),
                item(p.prefix_path),
            ]))
        self.table.set_rows(rows)
        self.table.resize_columns(360)

    def _selected(self, many: bool = False):
        sel = self.table.selected_payloads()
        if not sel:
            QMessageBox.information(self, "Nothing selected", "Select a prefix first.")
            return [] if many else None
        return sel if many else sel[0]

    def refresh_prefixes(self) -> None:
        self.ctx.run("Discovering Proton prefixes", self.ctx.scans.refresh_prefixes,
                     on_result=lambda ps: self.ctx.status.emit(f"Found {len(ps)} Proton prefixes"))

    def scan_selected(self) -> None:
        prefixes = self._selected(many=True)
        if not prefixes:
            return

        def work(cancel_event):
            reports = []
            for p in prefixes:
                if cancel_event.is_set():
                    break
                reports.append(self.ctx.scans.scan_prefix(p.id, "manual", cancel_event))
            return reports

        def done(reports):
            parts = [f"{r.prefix.display_name}: {'baseline recorded' if r.is_baseline else r.changes.summary()}"
                     for r in reports]
            self.ctx.status.emit(" | ".join(parts))

        self.ctx.run(f"Scanning {len(prefixes)} prefix(es)", work, on_result=done, cancellable=True,
                     on_error=lambda m: show_error(self, "Scan failed", m))

    def scan_all(self) -> None:
        self.ctx.run("Scanning all prefixes", self.ctx.scans.scan_all, "manual", with_progress=True,
                     cancellable=True,
                     on_result=lambda rs: self.ctx.status.emit(f"Scanned {len(rs)} prefixes"))

    def rename(self) -> None:
        p = self._selected()
        if not p:
            return
        name, ok = QInputDialog.getText(self, "Rename", f"Display name for Proton ID {p.proton_id}\n"
                                        "(leave empty to use the detected name)", text=p.game_name or "")
        if ok:
            self.ctx.db.rename_prefix(p.id, name)
            if not name.strip():
                self.ctx.scans.refresh_prefixes()  # restore the detected name, if any
            self.ctx.data_changed.emit()

    def browse(self) -> None:
        p = self._selected()
        if not p:
            return
        dlg = BrowsePrefixDialog(self, p.prefix_path, p.display_name)
        if dlg.exec() and dlg.selected_folder:
            from pathlib import Path
            mark = MarkFolderDialog(self, dlg.selected_folder, p.display_name, label=Path(dlg.selected_folder).name)
            if mark.exec():
                try:
                    self.ctx.saves.mark_folder(p.id, dlg.selected_folder, mark.category, mark.label_text)
                except (ValueError, OSError) as exc:
                    show_error(self, "Cannot manage folder", str(exc))
                    return
                self.ctx.status.emit(f"Added {dlg.selected_folder} to Save Manager")
                self.ctx.data_changed.emit()

    def open(self) -> None:
        p = self._selected()
        if p:
            open_folder(self, p.prefix_path)

    def toggle_monitor(self) -> None:
        for p in self._selected(many=True):
            self.ctx.monitor.set_monitored(p, not p.monitored)
        if not self.ctx.settings.auto_monitor:
            self.ctx.status.emit("Saved. Automatic monitoring is off – enable it in Settings to watch these prefixes.")
        self.ctx.data_changed.emit()

    def history(self) -> None:
        p = self._selected()
        if p:
            ScanHistoryDialog(self, p.display_name, self.ctx.db.list_scan_history(p.id)).exec()
