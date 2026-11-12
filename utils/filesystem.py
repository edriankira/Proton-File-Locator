"""Read-only filesystem helpers shared by scanners and managers."""

from __future__ import annotations

import hashlib
import os
import re
import stat
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class FolderStats:
    file_count: int = 0
    dir_count: int = 0
    total_size: int = 0
    latest_mtime: float = 0.0


def folder_stats(path: Path) -> FolderStats:
    """Walk a folder without following symlinks and total up its contents."""
    stats = FolderStats()
    stack = [str(path)]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    stats.latest_mtime = max(stats.latest_mtime, st.st_mtime)
                    if stat.S_ISDIR(st.st_mode):
                        stats.dir_count += 1
                        stack.append(entry.path)
                    elif stat.S_ISREG(st.st_mode):
                        stats.file_count += 1
                        stats.total_size += st.st_size
        except OSError:
            continue
    return stats


def file_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def human_size(num: float | int | None) -> str:
    if num is None:
        return "-"
    num = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024 or unit == "TB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} TB"


def format_ts(ts: float | None) -> str:
    if not ts:
        return "-"
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


_UNSAFE = re.compile(r"[^\w\-. ()\[\]]+")


def safe_name(name: str, fallback: str = "unnamed") -> str:
    """Make a string safe to use as a single path component."""
    cleaned = _UNSAFE.sub("_", name).strip(" .")
    return cleaned[:120] or fallback


def format_when(ts: float | None) -> str:
    """Compact, human-friendly timestamp: 'just now', '12 min ago', 'Today 17:19', '3 Nov 2026'."""
    if not ts:
        return "never"
    dt = datetime.fromtimestamp(ts)
    now = datetime.now()
    delta = (now - dt).total_seconds()
    if 0 <= delta < 60:
        return "just now"
    if 0 <= delta < 3600:
        return f"{int(delta // 60)} min ago"
    days = (now.date() - dt.date()).days
    if days == 0:
        return f"Today {dt:%H:%M}"
    if days == 1:
        return f"Yesterday {dt:%H:%M}"
    if dt.year == now.year:
        return f"{dt.day} {dt:%b} {dt:%H:%M}"
    return f"{dt.day} {dt:%b %Y}"
