"""Symlink Manager: view, validate, remove and recreate links."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QMessageBox, QVBoxLayout, QWidget

from managers.symlink_manager import SymlinkError
from ui.context import AppContext
from ui.dialogs.confirm_dialog import confirm
from ui.dialogs.symlink_dialog import SymlinkConfirmDialog
from ui.widgets import DataTable, DetailPanel, button, item, open_folder, page_header, show_error
from utils.filesystem import format_when

STATUS_TEXT = {
    "ok": ("Working", "ok"),
    "broken": ("Broken", "danger"),
    "missing": ("Link missing", "warn"),
    "changed": ("Points elsewhere", "warn"),
    "not_a_link": ("Replaced", "danger"),
    "removed": ("Removed", "muted"),
}
STATUS_HELP = {
    "ok": "The link works.",
    "broken": "The original save folder no longer exists. Recreate the link once it is back.",
    "missing": "The link was deleted outside this app. You can recreate it.",
    "changed": "The link now points somewhere else. Recreate to point it back (requires approval).",
    "not_a_link": "A real folder now sits at the link location. It will never be touched; resolve it manually.",
    "removed": "Removed by you. The original save folder was not touched.",
}


class SymlinkManagerView(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(page_header(
            "Symlinks",
            "Links created by this app. Removing a link deletes only the link — never the save folder it points to.",
            [button("Check all links", self.validate_all, "primary", "shield")],
        ))
        row = QHBoxLayout()
        self.show_removed = QCheckBox("Show removed links")
        self.show_removed.toggled.connect(self.refresh)
        row.addWidget(self.show_removed)
        row.addStretch(1)
        lay.addLayout(row)

        self.table = DataTable(
            ["Game", "Status", "Link location", "Points to", "Checked"],
            stretch_column=2, widths={0: 200, 1: 150, 3: 280, 4: 140},
            empty_text="No symlinks yet.\nCreate one from Managed Folders.",
            sort=(0, Qt.AscendingOrder),
        )
        self.table.selection_changed.connect(self._selection_changed)
        lay.addWidget(self.table, 1)

        self.recreate_btn = button("Recreate…", self.recreate, icon_name="refresh")
        self.remove_btn = button("Remove link…", self.remove, "danger", "trash")
        self.detail = DetailPanel("Select a link.", [
            button("Open link folder", self.open_destination, icon_name="folder"),
            button("Open original", self.open_source, icon_name="save"),
            self.recreate_btn, self.remove_btn,
        ])
        lay.addWidget(self.detail)
        t = self.table
        t.add_menu_action("Open link folder", self.open_destination, "folder")
        t.add_menu_action("Open original", self.open_source, "save")
        t.add_menu_action("Recreate…", self.recreate, "refresh")
        t.add_menu_separator()
        t.add_menu_action("Remove link…", self.remove, "trash")

    def refresh(self) -> None:
        db = self.ctx.db
        rows = []
        for link in db.list_symlinks(include_removed=self.show_removed.isChecked()):
            loc = db.get_save_location(link.save_location_id) if link.save_location_id else None
            prefix = db.get_prefix(loc.prefix_id) if loc else None
            text, tone = STATUS_TEXT.get(link.status, (link.status, "muted"))
            rows.append((link, [
                item(prefix.display_name if prefix else "–", bold=True),
                item(text, chip=tone),
                item(link.destination_path),
                item(link.source_path, color="muted"),
                item(format_when(link.last_validated), link.last_validated or 0, color="muted"),
            ]))
        self.table.set_rows(rows)

    def _selection_changed(self) -> None:
        link = self.table.selected_payload()
        if link is None:
            self.detail.clear()
            return
        text, _ = STATUS_TEXT.get(link.status, (link.status, None))
        self.detail.show_item(
            f"{Path(link.destination_path).name} · {text}",
            f"{link.destination_path}  →  {link.source_path}",
            STATUS_HELP.get(link.status, ""),
        )
        self.recreate_btn.setEnabled(link.status in ("broken", "missing", "changed", "removed"))
        self.remove_btn.setEnabled(link.status != "removed")

    def _link(self):
        return self.table.selected_payload()

    def validate_all(self) -> None:
        results = self.ctx.symlinks.validate_all()
        bad = sum(1 for s in results.values() if s != "ok")
        if bad:
            self.ctx.notify.emit(f"Checked {len(results)} links · {bad} need attention", "warn")
        else:
            self.ctx.notify.emit(f"All {len(results)} links are working", "success")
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
            self.ctx.notify.emit("Link removed. Your save folder was not touched.", "success")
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
                self.ctx.notify.emit(f"Recreated {plan.destination.name}", "success")
            except (SymlinkError, OSError) as exc:
                show_error(self, "Link not recreated", str(exc))
        self.ctx.data_changed.emit()
