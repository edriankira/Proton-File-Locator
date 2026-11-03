"""Main window: sidebar navigation + stacked pages."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow, QProgressBar, QPushButton,
    QStackedWidget, QWidget,
)

from core.settings import AppSettings
from database.database import Database
from ui.backup_manager_view import BackupManagerView
from ui.context import AppContext
from ui.dashboard import DashboardView
from ui.detected_files import DetectedFilesView
from ui.dialogs.report_dialogs import SessionReportDialog
from ui.proton_library import ProtonLibraryView
from ui.save_manager_view import SaveManagerView
from ui.settings_view import SettingsView
from ui.symlink_manager_view import SymlinkManagerView
from utils.logger import get_logger

log = get_logger("ui.main_window")

PAGES = [
    ("dashboard", "Dashboard", DashboardView),
    ("library", "Proton Library", ProtonLibraryView),
    ("detected", "Detected Files", DetectedFilesView),
    ("saves", "Save Manager", SaveManagerView),
    ("symlinks", "Symlink Manager", SymlinkManagerView),
    ("backups", "Backup Manager", BackupManagerView),
    ("settings", "Settings", SettingsView),
]


class MainWindow(QMainWindow):
    def __init__(self, db: Database, settings: AppSettings, log_file: Path):
        super().__init__()
        self.setWindowTitle("Proton File Locator")
        self.resize(1280, 800)  # Steam Deck native resolution
        self.ctx = AppContext(db, settings)
        self.ctx.log_file = log_file

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(220)
        self.sidebar.setIconSize(QSize(0, 0))
        self.stack = QStackedWidget()
        self.views: dict[str, QWidget] = {}
        for key, title, cls in PAGES:
            view = cls(self.ctx)
            self.views[key] = view
            self.stack.addWidget(view)
            it = QListWidgetItem(title)
            it.setData(Qt.UserRole, key)
            self.sidebar.addItem(it)
        self.sidebar.currentRowChanged.connect(self._page_changed)

        central = QWidget()
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.sidebar)
        page_wrap = QWidget()
        pw = QHBoxLayout(page_wrap)
        pw.setContentsMargins(16, 16, 16, 8)
        pw.addWidget(self.stack)
        lay.addWidget(page_wrap, 1)
        self.setCentralWidget(central)

        # Status bar with busy indicator and cancel.
        self.status_label = QLabel("Ready")
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setMaximumWidth(160)
        self.busy.hide()
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.hide()
        self.cancel_btn.clicked.connect(self.ctx.cancel_all)
        sb = self.statusBar()
        sb.addWidget(self.status_label, 1)
        sb.addPermanentWidget(self.busy)
        sb.addPermanentWidget(self.cancel_btn)

        self.ctx.status.connect(self.status_label.setText)
        self.ctx.busy_changed.connect(self._busy_changed)
        self.ctx.data_changed.connect(self._refresh_current)
        self.ctx.navigate.connect(self.go)
        self.ctx.auto_scan.connect(self._on_auto_scan)
        self.ctx.game_started.connect(self._on_game_started)
        self.ctx.session_finished.connect(self._on_session_finished)
        self.ctx.monitor_error.connect(lambda m: self.status_label.setText(m))

        self.sidebar.setCurrentRow(0)
        # Initial prefix discovery in the background (no scanning until asked).
        self.ctx.run("Discovering Proton prefixes", self.ctx.scans.refresh_prefixes,
                     on_result=lambda ps: self.ctx.status.emit(f"Found {len(ps)} Proton prefixes"))
        self.ctx.monitor.apply_settings()

    def go(self, key: str) -> None:
        for i in range(self.sidebar.count()):
            if self.sidebar.item(i).data(Qt.UserRole) == key:
                self.sidebar.setCurrentRow(i)
                return

    def _page_changed(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        self._refresh_current()

    def _refresh_current(self) -> None:
        view = self.stack.currentWidget()
        if hasattr(view, "refresh"):
            view.refresh()

    def _busy_changed(self) -> None:
        busy = bool(self.ctx.tasks)
        self.busy.setVisible(busy)
        self.cancel_btn.setVisible(busy)
        if not busy and self.status_label.text().endswith("…"):
            self.status_label.setText("Ready")

    # ------------------------------------------------------- monitoring events

    def _on_auto_scan(self, report) -> None:
        if not report.changes.is_empty:
            self.ctx.status.emit(f"{report.prefix.display_name}: {report.changes.summary()} ({report.prefix.proton_id})")
        self.ctx.data_changed.emit()

    def _on_game_started(self, prefix, game) -> None:
        self.ctx.status.emit(f"Game started: {prefix.display_name} ({prefix.proton_id}) – watching for new files")

    def _on_session_finished(self, report) -> None:
        self.ctx.data_changed.emit()
        if report.changes.is_empty:
            self.ctx.status.emit(f"{report.prefix.display_name} exited – no file changes")
            return
        touched = report.changes.new_files + report.changes.modified
        cands = [c for c in self.ctx.saves.candidate_folders(report.prefix.id)
                 if c.is_new or any(p.startswith(c.relative_path + "/") for p in touched)]
        suggestions = [f"{c.display_path}  ({c.category.value}, {c.confidence}%)" for c in cands[:10]]
        dlg = SessionReportDialog(self, report.prefix.display_name, report.changes, suggestions)
        if dlg.exec():
            self.views["detected"].show_candidates(report.prefix.id)
            self.go("detected")

    def closeEvent(self, event) -> None:
        self.ctx.cancel_all()
        self.ctx.monitor.stop()
        self.ctx.pool.waitForDone(5000)
        super().closeEvent(event)

