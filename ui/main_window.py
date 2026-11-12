"""Main window: sidebar navigation + stacked pages."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow, QProgressBar, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from core.settings import AppSettings
from database.database import Database
from ui.backup_manager_view import BackupManagerView
from ui.context import AppContext
from ui.dashboard import DashboardView
from ui.detected_files import DetectedFilesView
from ui.folders_view import FoldersView
from ui.dialogs.report_dialogs import SessionReportDialog
from ui.icons import icon, pixmap
from ui.proton_library import ProtonLibraryView
from ui.save_manager_view import SaveManagerView
from ui.settings_view import SettingsView
from ui.symlink_manager_view import SymlinkManagerView
from ui.theme import COLORS
from ui.widgets import Toast
from utils.logger import get_logger

log = get_logger("ui.main_window")

PAGES = [
    ("dashboard", "Dashboard", "dashboard", DashboardView),
    ("library", "Proton Library", "library", ProtonLibraryView),
    ("folders", "Folders", "folder", FoldersView),
    ("detected", "Detected Files", "search", DetectedFilesView),
    ("saves", "Managed Folders", "save", SaveManagerView),
    ("symlinks", "Symlinks", "link", SymlinkManagerView),
    ("backups", "Backups", "backup", BackupManagerView),
    ("settings", "Settings", "settings", SettingsView),
]


class MainWindow(QMainWindow):
    def __init__(self, db: Database, settings: AppSettings, log_file: Path):
        super().__init__()
        self.setWindowTitle("Proton File Locator")
        self.resize(1280, 800)  # Steam Deck native resolution
        self.ctx = AppContext(db, settings)
        self.ctx.log_file = log_file

        # ---- sidebar
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(228)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(14, 18, 14, 14)
        sl.setSpacing(4)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        self.logo = QLabel()
        self.logo.setFixedSize(38, 38)
        self.logo.setAlignment(Qt.AlignCenter)
        brand.addWidget(self.logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        app_name = QLabel("Proton")
        app_name.setObjectName("appName")
        tag = QLabel("File Locator")
        tag.setObjectName("appTag")
        names.addWidget(app_name)
        names.addWidget(tag)
        brand.addLayout(names, 1)
        sl.addLayout(brand)
        sl.addSpacing(18)

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setIconSize(QSize(20, 20))
        self.nav.setFocusPolicy(Qt.NoFocus)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sl.addWidget(self.nav, 1)

        self.monitor_badge = QLabel()
        self.monitor_badge.setObjectName("muted")
        self.monitor_badge.setWordWrap(True)
        sl.addWidget(self.monitor_badge)

        # ---- pages
        self.stack = QStackedWidget()
        self.views: dict[str, QWidget] = {}
        for key, title, icon_name, cls in PAGES:
            view = cls(self.ctx)
            self.views[key] = view
            self.stack.addWidget(view)
            it = QListWidgetItem(title)
            it.setData(Qt.UserRole, key)
            it.setData(Qt.UserRole + 1, icon_name)
            self.nav.addItem(it)
        self.nav.currentRowChanged.connect(self._page_changed)

        page_wrap = QWidget()
        pw = QVBoxLayout(page_wrap)
        pw.setContentsMargins(26, 22, 26, 16)
        pw.addWidget(self.stack)

        central = QWidget()
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(sidebar)
        lay.addWidget(page_wrap, 1)
        self.setCentralWidget(central)
        self.toast = Toast(central, page_wrap)

        # ---- status bar: activity text, progress, cancel
        self.status_label = QLabel("Ready")
        self.status_label.setContentsMargins(14, 0, 0, 0)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setFixedWidth(140)
        self.busy.setTextVisible(False)
        self.busy.hide()
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setProperty("kind", "ghost")
        self.cancel_btn.hide()
        self.cancel_btn.clicked.connect(self.ctx.cancel_all)
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        sb.addWidget(self.status_label, 1)
        sb.addPermanentWidget(self.busy)
        sb.addPermanentWidget(self.cancel_btn)

        self.ctx.status.connect(self.status_label.setText)
        self.ctx.notify.connect(self.toast.show_message)
        self.ctx.busy_changed.connect(self._busy_changed)
        self.ctx.data_changed.connect(self._refresh_current)
        self.ctx.navigate.connect(self.go)
        self.ctx.theme_changed.connect(self.retint)
        self.ctx.auto_scan.connect(self._on_auto_scan)
        self.ctx.game_started.connect(self._on_game_started)
        self.ctx.session_finished.connect(self._on_session_finished)
        self.ctx.monitor_error.connect(lambda m: self.ctx.notify.emit(m, "error"))

        self.retint()
        self.nav.setCurrentRow(0)
        # Initial prefix discovery in the background (no scanning until asked).
        self.ctx.run("Discovering Proton prefixes", self.ctx.scans.refresh_prefixes,
                     on_result=lambda ps: self.ctx.status.emit(f"{len(ps)} Proton prefixes found"))
        self.ctx.monitor.apply_settings()
        self._update_monitor_badge()

    # ------------------------------------------------------------ chrome

    def retint(self) -> None:
        """Re-color theme-dependent icons."""
        from ui.widgets import retint_icons
        self.logo.setPixmap(pixmap("logo", COLORS["on_accent"], 22))
        self.logo.setStyleSheet(f"background: {COLORS['accent']}; border-radius: 10px;")
        for i in range(self.nav.count()):
            it = self.nav.item(i)
            it.setIcon(icon(it.data(Qt.UserRole + 1), COLORS["muted"], 20))
        self._update_nav_icons()
        retint_icons(self)

    def _update_nav_icons(self) -> None:
        cur = self.nav.currentRow()
        for i in range(self.nav.count()):
            it = self.nav.item(i)
            color = COLORS["accent"] if i == cur else COLORS["muted"]
            it.setIcon(icon(it.data(Qt.UserRole + 1), color, 20))

    def _update_monitor_badge(self) -> None:
        s = self.ctx.settings
        if s.auto_monitor or s.process_monitor:
            parts = (["folders"] if s.auto_monitor else []) + (["game sessions"] if s.process_monitor else [])
            self.monitor_badge.setText(f"<span style='color:{COLORS['ok']}'>●</span>  Watching {' & '.join(parts)}")
        else:
            self.monitor_badge.setText(f"<span style='color:{COLORS['muted']}'>●</span>  Monitoring off")

    def go(self, key: str) -> None:
        for i in range(self.nav.count()):
            if self.nav.item(i).data(Qt.UserRole) == key:
                self.nav.setCurrentRow(i)
                return

    def _page_changed(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        self._update_nav_icons()
        self._refresh_current()

    def _refresh_current(self) -> None:
        self._update_monitor_badge()
        view = self.stack.currentWidget()
        if hasattr(view, "refresh"):
            view.refresh()

    def _busy_changed(self) -> None:
        busy = bool(self.ctx.tasks)
        self.busy.setVisible(busy)
        self.cancel_btn.setVisible(busy)
        if not busy and self.status_label.text().endswith("…"):
            self.status_label.setText("Ready")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.toast.isVisible():
            self.toast.reposition()

    # ------------------------------------------------------- monitoring events

    def _on_auto_scan(self, report) -> None:
        if not report.changes.is_empty:
            self.ctx.notify.emit(f"{report.prefix.display_name}: {report.changes.summary()}", "info")
        self.ctx.data_changed.emit()

    def _on_game_started(self, prefix, game) -> None:
        self.ctx.notify.emit(f"{prefix.display_name} started — watching for new files", "info")

    def _on_session_finished(self, report) -> None:
        self.ctx.data_changed.emit()
        if report.changes.is_empty:
            self.ctx.notify.emit(f"{report.prefix.display_name} exited — no file changes", "info")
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
