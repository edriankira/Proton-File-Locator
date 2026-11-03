"""Symlink Manager: view, validate, remove and recreate links."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QMessageBox, QVBoxLayout, QWidget

from managers.symlink_manager import SymlinkError
from ui.context import AppContext
from ui.dialogs.confirm_dialog import confirm
from ui.dialogs.symlink_dialog import SymlinkConfirmDialog
from ui.widgets import DataTable, button, button_row, item, open_folder, page_header, show_error
from utils.filesystem import format_ts

STATUS_TEXT = {
    "ok": ("OK", "ok"),
    "broken": ("Broken – target missing", "danger"),
    "missing": ("Link missing", "warn"),
    "changed": ("Points elsewhere", "warn"),
    "not_a_link": ("Replaced by a real folder", "danger"),
    "removed": ("Removed", "muted"),
}


class SymlinkManagerView(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.addWidget(page_header(
            "Symlink Manager",
            "Links created by this app. Removing a link deletes only the link — never the save folder it points to.",
        ))
        self.show_removed = QCheckBox("Show removed links")
        self.show_removed.toggled.connect(self.refresh)
        lay.addWidget(self.show_removed)
        self.table = DataTable(["Game", "Status", "Link (destination)", "Original location", "Created",
                                "Last validated"], stretch_column=None)
        lay.addWidget(self.table, 1)
        lay.addLayout(button_row(
            button("Validate all", self.validate_all, accent=True),
            button("Open link folder", self.open_destination),
            button("Open original", self.open_source),
            button("Recreate…", self.recreate),
            button("Remove link…", self.remove, danger=True),
        ))

    def refresh(self) -> None:
        db = self.ctx.db
        rows = []
        for link in db.list_symlinks(include_removed=self.show_removed.isChecked()):
            loc = db.get_save_location(link.save_location_id) if link.save_location_id else None
            prefix = db.get_prefix(loc.prefix_id) if loc else None
            text, color = STATUS_TEXT.get(link.status, (link.status, None))
            rows.append((link, [
                item(prefix.display_name if prefix else "-"),
                item(text, color=color),
                item(link.destination_path),
                item(link.source_path),
                item(format_ts(link.created_at), link.created_at),
                item(format_ts(link.last_validated), link.last_validated or 0),
            ]))
        self.table.set_rows(rows)
        self.table.resize_columns(440)

    def _link(self):
        link = self.table.selected_payload()
        if link is None:
            QMessageBox.information(self, "Nothing selected", "Select a symlink first.")
        return link

    def validate_all(self) -> None:
        results = self.ctx.symlinks.validate_all()
        bad = sum(1 for s in results.values() if s != "ok")
        self.ctx.status.emit(f"Validated {len(results)} links, {bad} need attention")
        self.ctx.data_changed.emit()

    def open_destination(self) -> None:
        link = self._link()
        if link:
            open_folder(self, Path(link.destination_path).parent)

    def open_source(self) -> None:
        link = self._link()
        if link:
            open_folder(self, link.source_path)

    def remove(self) -> None:
        link = self._link()
        if not link or link.status == "removed":
            return
        if not confirm(
            self, "Remove symlink",
            "Only the symbolic link will be removed. The original save folder and its files stay untouched.",
            f"Link to remove:\n  {link.destination_path}\n\nOriginal (kept):\n  {link.source_path}",
            confirm_text="Remove link", danger=True,
        ):
            return
        try:
            self.ctx.symlinks.remove(link.id, confirmed=True)
        except (SymlinkError, OSError) as exc:
            show_error(self, "Link not removed", str(exc))
        self.ctx.data_changed.emit()

    def recreate(self) -> None:
        link = self._link()
        if not link:
            return
        status = self.ctx.symlinks.validate(link.id)
        if status == "ok":
            QMessageBox.information(self, "Link is fine", "This link is valid; nothing to recreate.")
            self.ctx.data_changed.emit()
            return
        plan = self.ctx.symlinks.plan_recreate(link.id)
        dlg = SymlinkConfirmDialog(self, self.ctx.symlinks, plan, editable_destination=False,
                                   title="Recreate symlink")
        if dlg.exec():
            try:
                self.ctx.symlinks.execute(dlg.plan, confirmed=True, replace_existing_symlink=dlg.replace_existing)
                self.ctx.status.emit(f"Recreated {plan.destination}")
            except (SymlinkError, OSError) as exc:
                show_error(self, "Link not recreated", str(exc))
        self.ctx.data_changed.emit()
