"""Automatic monitoring (mode B) and game launch/exit monitoring (mode C).

Neither mode ever creates symlinks or backups; they only scan and report.
Callbacks run on background threads; the UI marshals them to the GUI thread.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Callable

from core.change_detector import ChangeSet, compare
from core.process_monitor import ProcessMonitor, RunningGame
from database.models import ProtonPrefix
from managers.scan_manager import ScanManager, ScanReport
from monitoring.filesystem_watcher import FilesystemWatcher
from utils.logger import get_logger

log = get_logger("monitor_service")

GAME_EXIT_SETTLE_SECONDS = 3.0


@dataclass
class SessionReport:
    prefix: ProtonPrefix
    started: float
    ended: float
    changes: ChangeSet
    exe_names: list[str]


class MonitorService:
    def __init__(
        self,
        scan_manager: ScanManager,
        on_scan: Callable[[ScanReport], None] = lambda r: None,
        on_game_started: Callable[[ProtonPrefix, RunningGame], None] = lambda p, g: None,
        on_session_finished: Callable[[SessionReport], None] = lambda r: None,
        on_error: Callable[[str], None] = lambda m: None,
    ):
        self.scans = scan_manager
        self.db = scan_manager.db
        self.on_scan = on_scan
        self.on_game_started = on_game_started
        self.on_session_finished = on_session_finished
        self.on_error = on_error

        self.watcher: FilesystemWatcher | None = None
        self.process_monitor: ProcessMonitor | None = None
        self._sessions: dict[int, tuple[float, dict, bool]] = {}  # prefix_id -> (start, snapshot, temp_watch)
        self._stop = threading.Event()
        self._reconcile_thread: threading.Thread | None = None

    @property
    def settings(self):
        return self.scans.settings

    # ------------------------------------------------------------ lifecycle

    def apply_settings(self) -> None:
        """(Re)start the services that the current settings ask for."""
        self.stop()
        self._stop.clear()
        s = self.settings
        if s.auto_monitor or s.process_monitor:
            self.watcher = FilesystemWatcher(self._on_fs_changes, s.debounce_seconds, s.scan_scope)
            self.watcher.start()
        if s.auto_monitor:
            for prefix in self.db.list_prefixes():
                if prefix.monitored:
                    self.watcher.watch(prefix.id, prefix.prefix_path, prefix.kind)
            self._reconcile_thread = threading.Thread(target=self._reconcile_loop, name="reconcile", daemon=True)
            self._reconcile_thread.start()
        if s.process_monitor:
            self.process_monitor = ProcessMonitor(self._game_started, self._game_stopped, s.process_poll_seconds)
            self.process_monitor.start()
        log.info("Monitoring: auto=%s process=%s", s.auto_monitor, s.process_monitor)

    def stop(self) -> None:
        self._stop.set()
        if self.process_monitor:
            self.process_monitor.stop()
            self.process_monitor = None
        if self.watcher:
            self.watcher.stop()
            self.watcher = None
        if self._reconcile_thread:
            self._reconcile_thread.join(timeout=2)
            self._reconcile_thread = None

    def set_monitored(self, prefix: ProtonPrefix, monitored: bool) -> None:
        self.db.set_prefix_monitored(prefix.id, monitored)
        if self.watcher and self.settings.auto_monitor:
            if monitored:
                self.watcher.watch(prefix.id, prefix.prefix_path, prefix.kind)
            elif prefix.id not in self._sessions:
                self.watcher.unwatch(prefix.id)

    def is_game_running(self, prefix_path: str) -> bool:
        return bool(self.process_monitor and self.process_monitor.is_running(prefix_path))

    # ------------------------------------------------------------- scanning

    def _scan(self, prefix_id: int, trigger: str) -> ScanReport | None:
        try:
            report = self.scans.scan_prefix(prefix_id, trigger)
        except Exception as exc:
            log.exception("Automatic scan failed")
            self.on_error(f"Automatic scan failed: {exc}")
            return None
        self.on_scan(report)
        return report

    def _on_fs_changes(self, prefix_id: int, paths: set[str]) -> None:
        log.debug("Prefix %s: %d paths changed, rescanning", prefix_id, len(paths))
        self._scan(prefix_id, "watcher")

    def _reconcile_loop(self) -> None:
        while not self._stop.wait(max(1, self.settings.reconcile_minutes) * 60):
            for prefix in self.db.list_prefixes():
                if prefix.monitored and not self._stop.is_set():
                    self._scan(prefix.id, "reconcile")

    # --------------------------------------------------------- game events

    def _prefix_for(self, game: RunningGame) -> ProtonPrefix | None:
        for _ in range(2):
            for prefix in self.db.list_prefixes():
                if os.path.realpath(prefix.prefix_path) == game.prefix_path:
                    return prefix
            # New non-Steam game: its prefix may have just been created.
            self.scans.refresh_prefixes()
        return None

    def _game_started(self, game: RunningGame) -> None:
        prefix = self._prefix_for(game)
        if prefix is None:
            log.info("Running Proton game in %s does not match a known prefix; ignoring", game.prefix_path)
            return
        if prefix.last_scanned is None:
            # No baseline yet: take one now. Files the game already wrote will be in it.
            self._scan(prefix.id, "game_start")
        snapshot = self.scans.snapshot(prefix.id)
        temp_watch = False
        if self.watcher and prefix.id not in self.watcher.watched_ids():
            temp_watch = self.watcher.watch(prefix.id, prefix.prefix_path, prefix.kind)
        self._sessions[prefix.id] = (time.time(), snapshot, temp_watch)
        self.on_game_started(prefix, game)

    def _game_stopped(self, game: RunningGame) -> None:
        prefix = self._prefix_for(game)
        if prefix is None or prefix.id not in self._sessions:
            return
        started, before, temp_watch = self._sessions.pop(prefix.id)
        if temp_watch and self.watcher and not prefix.monitored:
            self.watcher.unwatch(prefix.id)
        time.sleep(GAME_EXIT_SETTLE_SECONDS)  # let wineserver flush and exit
        if self._scan(prefix.id, "game_exit") is None:
            return
        changes = compare(before, self.scans.snapshot(prefix.id))
        self.on_session_finished(
            SessionReport(self.db.get_prefix(prefix.id), started, time.time(), changes, sorted(game.exe_names))
        )
