"""Read-only metadata scanner for a Proton prefix or any other folder.

The scanner never opens files for writing and never changes timestamps.
Symlinks are recorded as entries; they are only descended into when they
resolve to a directory inside the same prefix, and every directory is visited
at most once (tracked by device+inode), so symlink loops cannot recurse.
"""

from __future__ import annotations

import fnmatch
import os
import stat
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from utils.logger import get_logger
from utils.path_validator import is_within

log = get_logger("prefix_scanner")

USER_REL = Path("pfx/drive_c/users")
STEAMUSER_REL = Path("pfx/drive_c/users/steamuser")
DRIVE_C_REL = Path("pfx/drive_c")
EXCLUDED_IN_DRIVE_C = {"windows"}

# Scanned first so the most interesting locations show up early in progress.
PRIORITY_DIRS = ("AppData/Local", "AppData/LocalLow", "AppData/Roaming", "Documents", "Saved Games")


class ScanCancelled(Exception):
    pass


@dataclass(frozen=True)
class FileEntry:
    relative_path: str   # relative to the prefix dir (compatdata/<id>)
    is_dir: bool
    size: int
    mtime: float
    inode: int
    is_symlink: bool = False


@dataclass
class ScanResult:
    entries: dict[str, FileEntry]
    errors: list[str]
    skipped_symlinks: list[str]


class PrefixScanner:
    def __init__(
        self,
        scope: str = "user",
        follow_internal_symlinks: bool = True,
        ignore_patterns: list[str] | None = None,
        cancel_event: threading.Event | None = None,
        progress: Callable[[int, str], None] | None = None,
        exclude_dirs: list[str] | None = None,
    ):
        """scope: 'user' (drive_c/users), 'drive_c' (all but drive_c/windows) or 'folder' (whole tree).

        ``exclude_dirs`` are skipped wherever they appear (e.g. this app's own backup folder).
        """
        self.scope = scope
        self.exclude_dirs = {os.path.realpath(d) for d in (exclude_dirs or [])}
        self.follow_internal_symlinks = follow_internal_symlinks
        self.ignore_patterns = ignore_patterns or []
        self.cancel_event = cancel_event
        self.progress = progress

    def scan_roots(self, prefix_path: Path) -> list[Path]:
        if self.scope == "folder":
            return [prefix_path]
        if self.scope == "drive_c":
            return [prefix_path / DRIVE_C_REL]
        roots = [prefix_path / STEAMUSER_REL / d for d in PRIORITY_DIRS]
        roots.append(prefix_path / USER_REL)
        return roots

    def _ignored(self, rel: str, name: str) -> bool:
        if self.scope == "drive_c":
            parts = Path(rel).parts
            if len(parts) == 3 and parts[2].lower() in EXCLUDED_IN_DRIVE_C:
                return True
        return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(name, p) for p in self.ignore_patterns)

    def scan(self, prefix_path: Path) -> ScanResult:
        prefix_path = Path(prefix_path)
        entries: dict[str, FileEntry] = {}
        errors: list[str] = []
        skipped: list[str] = []
        visited: set[tuple[int, int]] = set()
        count = 0

        def walk(directory: Path) -> None:
            nonlocal count
            stack = [directory]
            while stack:
                if self.cancel_event is not None and self.cancel_event.is_set():
                    raise ScanCancelled()
                current = stack.pop()
                try:
                    st_dir = current.stat()
                except OSError as exc:
                    errors.append(f"{current}: {exc}")
                    continue
                key = (st_dir.st_dev, st_dir.st_ino)
                if key in visited:
                    continue
                visited.add(key)
                try:
                    it = os.scandir(current)
                except OSError as exc:
                    errors.append(f"{current}: {exc}")
                    continue
                with it:
                    for entry in it:
                        rel = os.path.relpath(entry.path, prefix_path)
                        if rel in entries or self._ignored(rel, entry.name):
                            continue
                        try:
                            st = entry.stat(follow_symlinks=False)
                        except OSError as exc:
                            errors.append(f"{entry.path}: {exc}")
                            continue
                        if stat.S_ISLNK(st.st_mode):
                            entries[rel] = FileEntry(rel, False, 0, st.st_mtime, st.st_ino, True)
                            target = Path(entry.path)
                            if (
                                self.follow_internal_symlinks
                                and target.is_dir()
                                and is_within(target, prefix_path)
                            ):
                                stack.append(target)
                            else:
                                skipped.append(rel)
                            continue
                        is_dir = stat.S_ISDIR(st.st_mode)
                        if not is_dir and not stat.S_ISREG(st.st_mode):
                            continue  # sockets, fifos, devices
                        if is_dir and self.exclude_dirs and os.path.realpath(entry.path) in self.exclude_dirs:
                            continue
                        entries[rel] = FileEntry(rel, is_dir, 0 if is_dir else st.st_size, st.st_mtime, st.st_ino)
                        count += 1
                        if is_dir:
                            stack.append(Path(entry.path))
                        if self.progress and count % 500 == 0:
                            self.progress(count, rel)

        for root in self.scan_roots(prefix_path):
            if root.is_dir() and not root.is_symlink():
                walk(root)
        if self.progress:
            self.progress(count, "")
        log.debug("Scanned %s: %d entries, %d errors", prefix_path, len(entries), len(errors))
        return ScanResult(entries, errors, skipped)
