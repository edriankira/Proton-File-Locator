"""Dashboard: counts and recent scan activity."""

from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QLabel, QVBoxLayout, QWidget

from ui.context import AppContext
from ui.widgets import DataTable, StatCard, button, button_row, item, page_header
from utils.filesystem import format_ts


class DashboardView(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.addWidget(page_header(
            "Dashboard",
            "Workflow: scan to record a baseline → play your game → scan again → review new files "
            "under Detected Files → mark real save folders → link and back them up.",
        ))

        grid = QGridLayout()
        self.cards = {
            "prefixes": StatCard("Proton prefixes"),
            "saves": StatCard("Save folders"),
            "configs": StatCard("Config folders"),
            "links": StatCard("Symlinks"),
            "backups": StatCard("Backups"),
            "last": StatCard("Last scan"),
        }
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, i // 3, i % 3)
        lay.addLayout(grid)

        lay.addLayout(button_row(
            button("Scan all prefixes", self.scan_all, accent=True),
            button("Review detected files", lambda: ctx.navigate.emit("detected")),
            button("Save Manager", lambda: ctx.navigate.emit("saves")),
        ))

        self.monitor_label = QLabel()
        self.monitor_label.setObjectName("muted")
        lay.addWidget(self.monitor_label)

        lay.addWidget(QLabel("<b>Recent scans with changes</b>"))
        self.recent = DataTable(["Date", "Game", "Proton ID", "Trigger", "New", "Modified", "Deleted"], stretch_column=1)
        lay.addWidget(self.recent, 1)

    def scan_all(self) -> None:
        def work(progress, cancel_event):
            self.ctx.scans.refresh_prefixes()
            return self.ctx.scans.scan_all("manual", cancel_event, progress)

        def done(reports):
            changed = [r for r in reports if not r.changes.is_empty and not r.is_baseline]
            baselines = sum(r.is_baseline for r in reports)
            self.ctx.status.emit(
                f"Scanned {len(reports)} prefixes: {len(changed)} with changes, {baselines} new baselines"
            )

        self.ctx.run("Scanning all prefixes", work, on_result=done, with_progress=True, cancellable=True)

    def refresh(self) -> None:
        db = self.ctx.db
        locs = db.list_save_locations()
        self.cards["prefixes"].set(len(db.list_prefixes()))
        self.cards["saves"].set(sum(1 for l in locs if l.category == "save"))
        self.cards["configs"].set(sum(1 for l in locs if l.category == "config"))
        self.cards["links"].set(len(db.list_symlinks()))
        self.cards["backups"].set(len(db.list_backups()))
        last = db.last_scan_time()
        self.cards["last"].set(format_ts(last)[5:16] if last else "never")

        s = self.ctx.settings
        modes = []
        if s.auto_monitor:
            modes.append("automatic folder monitoring")
        if s.process_monitor:
            modes.append("game launch/exit monitoring")
        self.monitor_label.setText(
            "Active: " + " and ".join(modes) if modes else "Monitoring is off (manual scanning). Enable it in Settings."
        )

        prefixes = {p.id: p for p in db.list_prefixes(include_missing=True)}
        rows = []
        for h in db.list_scan_history(limit=300):
            if h.is_baseline or not (h.new_files + h.new_dirs + h.modified_files + h.deleted_files + h.renamed_files):
                continue
            p = prefixes.get(h.prefix_id)
            rows.append((h, [
                item(format_ts(h.scan_date), h.scan_date),
                item(p.display_name if p else "?"),
                item(p.proton_id if p else "?"),
                item(h.trigger),
                item(h.new_files + h.new_dirs, h.new_files + h.new_dirs),
                item(h.modified_files, h.modified_files),
                item(h.deleted_files, h.deleted_files),
            ]))
            if len(rows) >= 50:
                break
        self.recent.set_rows(rows)
        self.recent.resize_columns()
