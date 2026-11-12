"""Shared application state handed to every view."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QObject, QThreadPool, Signal

from core.settings import AppSettings
from database.database import Database
from managers.backup_manager import BackupManager
from managers.save_manager import SaveManager
from managers.scan_manager import ScanManager
from managers.symlink_manager import SymlinkManager
from monitoring.monitor_service import MonitorService
from ui.workers import Worker


class AppContext(QObject):
    data_changed = Signal()
    status = Signal(str)
    notify = Signal(str, str)           # message, tone: 'success' | 'error' | 'info' | 'warn'
    theme_changed = Signal()
    busy_changed = Signal()
    # Monitoring events, re-emitted on the GUI thread.
    auto_scan = Signal(object)          # ScanReport
    game_started = Signal(object, object)  # ProtonPrefix, RunningGame
    session_finished = Signal(object)   # SessionReport
    monitor_error = Signal(str)
    navigate = Signal(str)

    def __init__(self, db: Database, settings: AppSettings):
        super().__init__()
        self.db = db
        self.settings = settings
        self.scans = ScanManager(db, settings)
        self.saves = SaveManager(db, settings)
        self.symlinks = SymlinkManager(db, settings)
        self.backups = BackupManager(db, settings)
        self.monitor = MonitorService(
            self.scans,
            on_scan=self.auto_scan.emit,
            on_game_started=self.game_started.emit,
            on_session_finished=self.session_finished.emit,
            on_error=self.monitor_error.emit,
        )
        self.pool = QThreadPool.globalInstance()
        self.tasks: dict[Worker, str] = {}

    def run(
        self, label: str, fn: Callable[..., Any], *args,
        on_result: Callable[[Any], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        with_progress: bool = False, cancellable: bool = False, refresh: bool = True, **kwargs,
    ) -> Worker:
        """Run ``fn`` in the background. Results/errors are delivered on the GUI thread."""
        worker = Worker(fn, *args, with_progress=with_progress, cancellable=cancellable, **kwargs)
        self.tasks[worker] = label
        if on_result:
            worker.signals.result.connect(on_result)
        worker.signals.error.connect(on_error or (lambda msg: self.notify.emit(f"{label} failed: {msg}", "error")))
        worker.signals.progress.connect(self.status.emit)

        def done() -> None:
            self.tasks.pop(worker, None)
            self.busy_changed.emit()
            if refresh:
                self.data_changed.emit()

        worker.signals.finished.connect(done)
        self.pool.start(worker)
        self.status.emit(f"{label}…")
        self.busy_changed.emit()
        return worker

    def cancel_all(self) -> None:
        for worker in list(self.tasks):
            worker.cancel_event.set()

    def save_settings(self) -> None:
        self.settings.save(self.db)
