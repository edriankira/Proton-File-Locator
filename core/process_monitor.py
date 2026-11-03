"""Detect running Proton games and map them to their prefixes.

A process is attributed to a prefix only when its own environment says so
(``STEAM_COMPAT_DATA_PATH``), which Proton sets for every process it starts.
Processes merely mentioning ``compatdata`` on the command line are not
attributed, because helper tools (and this app) can do that too.
Reading another process's environment only works for processes owned by the
same user, which is the normal case on a Steam Deck.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from typing import Callable

import psutil

from utils.logger import get_logger

log = get_logger("process_monitor")


@dataclass
class RunningGame:
    prefix_path: str
    app_id: str | None
    pids: set[int] = field(default_factory=set)
    exe_names: set[str] = field(default_factory=set)


def find_running_games() -> dict[str, RunningGame]:
    """Map realpath(prefix dir) -> RunningGame for every Proton process visible to us."""
    games: dict[str, RunningGame] = {}
    my_uid = os.getuid()
    for proc in psutil.process_iter(["pid", "name", "uids"]):
        try:
            uids = proc.info.get("uids")
            if uids is not None and uids.real != my_uid:
                continue
            env = proc.environ()
        except (psutil.Error, OSError):
            continue
        compat = env.get("STEAM_COMPAT_DATA_PATH")
        if not compat:
            continue
        key = os.path.realpath(compat)
        game = games.setdefault(key, RunningGame(key, env.get("SteamAppId") or env.get("SteamGameId")))
        game.pids.add(proc.info["pid"])
        if proc.info.get("name"):
            game.exe_names.add(proc.info["name"])
    return games


class ProcessMonitor:
    """Polls for Proton games starting and stopping."""

    def __init__(
        self,
        on_start: Callable[[RunningGame], None],
        on_stop: Callable[[RunningGame], None],
        poll_seconds: float = 5.0,
        finder: Callable[[], dict[str, RunningGame]] = find_running_games,
    ):
        self.on_start = on_start
        self.on_stop = on_stop
        self.poll_seconds = poll_seconds
        self.finder = finder
        self.running: dict[str, RunningGame] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def poll_once(self) -> None:
        current = self.finder()
        for key, game in current.items():
            if key not in self.running:
                log.info("Game started in prefix %s (pids %s)", key, sorted(game.pids))
                self.on_start(game)
        for key, game in self.running.items():
            if key not in current:
                log.info("Game exited in prefix %s", key)
                self.on_stop(game)
        self.running = current

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll_once()
            except Exception:  # keep monitoring alive whatever happens
                log.exception("Process poll failed")
            self._stop.wait(self.poll_seconds)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="process-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=self.poll_seconds + 1)
        self._thread = None

    def is_running(self, prefix_path: str) -> bool:
        return os.path.realpath(prefix_path) in self.running
