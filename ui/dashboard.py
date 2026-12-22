"""Dashboard: counts, guided workflow and recent scan activity."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ui.context import AppContext
from ui.dialogs.confirm_dialog import confirm
from ui.widgets import DataTable, StatCard, button, card, item, page_header, section_title
from utils.filesystem import format_when

STEPS = [
    ("Scan", "Record a baseline of your games and folders."),
    ("Use", "Play a game or work with your files as usual."),
    ("Review", "Rescan, then check new folders in Detected Files."),
    ("Protect", "Manage the folder, then link and back it up."),
]


class DashboardView(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        lay.addWidget(page_header(
            "Dashboard", "Find where games and apps keep their files, track any folder, and keep it all safe.",
            [button("Scan everything", self.scan_all, "primary", "scan")],
        ))

        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards = {
            "prefixes": StatCard("Proton prefixes", "library", "accent"),
            "folders": StatCard("Your folders", "folder", "warn"),
            "managed": StatCard("Managed folders", "save", "ok"),
            "links": StatCard("Symlinks", "link", "accent"),
            "backups": StatCard("Backups", "backup", "ok"),
            "last": StatCard("Last scan", "clock", "muted"),
        }
        for i, c in enumerate(self.cards.values()):
            grid.addWidget(c, i // 3, i % 3)
        lay.addLayout(grid)

        steps_card, sl = card(QHBoxLayout)
        sl.setSpacing(18)
        self.step_labels = []
        for n, (title, text) in enumerate(STEPS, 1):
            col = QHBoxLayout()
            col.setSpacing(10)
            num = QLabel(str(n))
            num.setObjectName("stepNum")
            num.setAlignment(Qt.AlignCenter)
            col.addWidget(num, 0, Qt.AlignTop)
            t = QVBoxLayout()
            t.setSpacing(2)
            head = QLabel(f"<b>{title}</b>")
            body = QLabel(text)
            body.setObjectName("muted")
            body.setWordWrap(True)
            t.addWidget(head)
            t.addWidget(body)
            t.addStretch(1)
            col.addLayout(t, 1)
            sl.addLayout(col, 1)
        lay.addWidget(steps_card)

        activity, al = card()
        head = QHBoxLayout()
        head.addWidget(section_title("Recent changes"))
        head.addStretch(1)
        head.addWidget(button("Review detected files", lambda: ctx.navigate.emit("detected"), "ghost", "search"))
        self.clear_btn = button("Clear", self.confirm_clear_recent, "ghost", "trash")
        head.addWidget(self.clear_btn)
        al.addLayout(head)
        self.recent = DataTable(
            ["Location", "When", "Trigger", "New", "Modified", "Deleted"], stretch_column=0,
            widths={1: 150, 2: 110, 3: 80, 4: 90, 5: 80},
            empty_text="No changes detected yet. Scan, play a game or use your files, then scan again.",
            sort=(1, Qt.DescendingOrder),
        )
        self.recent.setStyleSheet("QTableView { border: none; }")
        self.recent.doubleClicked.connect(lambda _: ctx.navigate.emit("detected"))
        al.addWidget(self.recent)
        lay.addWidget(activity, 1)

        # Hidden shortcut that skips the confirmation. Qt only fires it while this page is the visible one.
        self.clear_shortcut = QShortcut(QKeySequence("Ctrl+D"), self)
        self.clear_shortcut.setAutoRepeat(False)
        self.clear_shortcut.activated.connect(self.clear_recent)

    def confirm_clear_recent(self) -> None:
        if confirm(self, "Clear recent changes?",
                   "This removes the recorded changes here, in Detected Files and in each scan history. "
                   "Your games, saves and backups are not touched. This cannot be undone.",
                   confirm_text="Clear changes", danger=True):
            self.clear_recent()

    def clear_recent(self) -> None:
        if self.ctx.db.clear_recent_changes():
            self.ctx.notify.emit("Recent changes cleared", "success")
            self.ctx.data_changed.emit()

    def scan_all(self) -> None:
        def work(progress, cancel_event):
            self.ctx.scans.refresh_prefixes()
            return self.ctx.scans.scan_all("manual", cancel_event, progress)

        def done(reports):
            changed = [r for r in reports if not r.changes.is_empty and not r.is_baseline]
            baselines = sum(r.is_baseline for r in reports)
            self.ctx.notify.emit(
                f"Scanned {len(reports)} prefixes · {len(changed)} with changes · {baselines} new baselines",
                "success",
            )

        self.ctx.run("Scanning all prefixes", work, on_result=done, with_progress=True, cancellable=True)

    def refresh(self) -> None:
        db = self.ctx.db
        locs = db.list_save_locations()
        self.cards["prefixes"].set(len(db.list_prefixes(kind="proton")))
        self.cards["folders"].set(len(db.list_prefixes(kind="folder")))
        self.cards["managed"].set(len(locs))
        self.cards["links"].set(len(db.list_symlinks()))
        self.cards["backups"].set(len(db.list_backups()))
        self.cards["last"].set(format_when(db.last_scan_time()))

        prefixes = {p.id: p for p in db.list_prefixes(include_missing=True)}
        rows = []
        for h in db.list_scan_history(limit=300):
            new = h.new_files + h.new_dirs
            if h.is_baseline or not (new + h.modified_files + h.deleted_files + h.renamed_files):
                continue
            p = prefixes.get(h.prefix_id)
            rows.append((h, [
                item(p.display_name if p else "?", bold=True),
                item(format_when(h.scan_date), h.scan_date),
                item(h.trigger, chip="muted"),
                item(f"+{new}" if new else "", new, chip="ok"),
                item(h.modified_files or "", h.modified_files, chip="warn"),
                item(h.deleted_files or "", h.deleted_files, chip="danger"),
            ]))
            if len(rows) >= 50:
                break
        self.recent.set_rows(rows)
        self.clear_btn.setEnabled(bool(rows))
