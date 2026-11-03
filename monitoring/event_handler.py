"""Watchdog event handler that coalesces filesystem events per prefix."""

from __future__ import annotations

import threading
import time

from watchdog.events import FileSystemEvent, FileSystemEventHandler


class DebouncedPrefixHandler(FileSystemEventHandler):
    """Collects changed paths for one prefix; ``drain()`` returns them once quiet.

    Read-only "opened"/"closed_no_write" events are ignored.
    """

    IGNORED_EVENTS = {"opened", "closed_no_write"}

    def __init__(self, prefix_id: int):
        super().__init__()
        self.prefix_id = prefix_id
        self._lock = threading.Lock()
        self._paths: set[str] = set()
        self._last_event = 0.0

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.event_type in self.IGNORED_EVENTS:
            return
        with self._lock:
            self._paths.add(event.src_path if isinstance(event.src_path, str) else event.src_path.decode())
            dest = getattr(event, "dest_path", "")
            if dest:
                self._paths.add(dest if isinstance(dest, str) else dest.decode())
            self._last_event = time.monotonic()

    def drain(self, quiet_seconds: float) -> set[str] | None:
        """Return pending paths if no event arrived for ``quiet_seconds``, else None."""
        with self._lock:
            if not self._paths or time.monotonic() - self._last_event < quiet_seconds:
                return None
            paths, self._paths = self._paths, set()
            return paths
