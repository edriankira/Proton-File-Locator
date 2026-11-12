"""Watchdog-based monitoring of selected Proton prefixes and user-added folders."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from watchdog.observers import Observer

from core.prefix_scanner import DRIVE_C_REL, USER_REL
from monitoring.event_handler import DebouncedPrefixHandler
from utils.logger import get_logger

log = get_logger("filesystem_watcher")


class FilesystemWatcher:
    """Watches prefixes and calls ``on_changes(prefix_id, paths)`` after a quiet period.

    The callback runs on the watcher's own thread.
    """

    def __init__(self, on_changes: Callable[[int, set[str]], None], debounce_seconds: float = 5.0,
                 scope: str = "user"):
        self.on_changes = on_changes
        self.debounce_seconds = debounce_seconds
        self.scope = scope
        self._observer = Observer()
        self._handlers: dict[int, tuple[DebouncedPrefixHandler, object]] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._observer.start()
        self._stop.clear()
        self._thread = threading.Thread(target=self._debounce_loop, name="fs-debounce", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._observer.stop()
            self._observer.join(timeout=3)
        except RuntimeError:
            pass
        if self._thread:
            self._thread.join(timeout=3)

    def watch(self, prefix_id: int, prefix_path: str, kind: str = "proton") -> bool:
        if kind == "folder":
            root = Path(prefix_path)
        else:
            root = Path(prefix_path) / (DRIVE_C_REL if self.scope == "drive_c" else USER_REL)
        with self._lock:
            if prefix_id in self._handlers:
                return True
            if not root.is_dir():
                log.warning("Cannot watch %s: folder missing", root)
                return False
            handler = DebouncedPrefixHandler(prefix_id)
            try:
                watch = self._observer.schedule(handler, str(root), recursive=True)
            except OSError as exc:
                # Typically inotify watch limit (fs.inotify.max_user_watches).
                log.error("Cannot watch %s: %s", root, exc)
                return False
            self._handlers[prefix_id] = (handler, watch)
            log.info("Watching %s", root)
            return True

    def unwatch(self, prefix_id: int) -> None:
        with self._lock:
            entry = self._handlers.pop(prefix_id, None)
        if entry:
            try:
                self._observer.unschedule(entry[1])
            except (KeyError, ValueError):
                pass

    def watched_ids(self) -> set[int]:
        with self._lock:
            return set(self._handlers)

    def _debounce_loop(self) -> None:
        while not self._stop.wait(1.0):
            with self._lock:
                handlers = list(self._handlers.items())
            for prefix_id, (handler, _) in handlers:
                paths = handler.drain(self.debounce_seconds)
                if paths:
                    try:
                        self.on_changes(prefix_id, paths)
                    except Exception:
                        log.exception("Change callback failed for prefix %s", prefix_id)
