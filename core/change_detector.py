"""Compare two scans of the same prefix."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Protocol


class EntryLike(Protocol):
    is_dir: bool | int
    size: int
    mtime: float
    inode: int | None


@dataclass
class Snapshot:
    """Minimal per-path metadata used for comparison."""
    is_dir: bool
    size: int
    mtime: float
    inode: int | None


@dataclass
class ChangeSet:
    new_files: list[str] = field(default_factory=list)
    new_dirs: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted_files: list[str] = field(default_factory=list)
    deleted_dirs: list[str] = field(default_factory=list)
    renamed: list[tuple[str, str]] = field(default_factory=list)  # (old, new)

    @property
    def is_empty(self) -> bool:
        return not (
            self.new_files or self.new_dirs or self.modified
            or self.deleted_files or self.deleted_dirs or self.renamed
        )

    def top_level_new_dirs(self) -> list[str]:
        """New directories whose parent already existed (collapses deep trees)."""
        new = set(self.new_dirs)
        return sorted(d for d in self.new_dirs if (d.rsplit("/", 1)[0] if "/" in d else "") not in new)

    def summary(self) -> str:
        return (
            f"{len(self.new_files)} new files, {len(self.new_dirs)} new folders, "
            f"{len(self.modified)} modified, {len(self.deleted_files)} deleted, {len(self.renamed)} renamed"
        )


def compare(previous: Mapping[str, Snapshot], current: Mapping[str, Snapshot]) -> ChangeSet:
    """Metadata-only diff. A file is modified if its size or mtime changed.

    Renames are detected when a deleted path and a new path share an inode
    and size (same filesystem, content not rewritten).
    """
    changes = ChangeSet()
    prev_keys, cur_keys = set(previous), set(current)

    added = cur_keys - prev_keys
    removed = prev_keys - cur_keys

    for path in sorted(cur_keys & prev_keys):
        old, new = previous[path], current[path]
        if bool(old.is_dir) != bool(new.is_dir):
            # Type changed: report as delete + create.
            removed.add(path)
            added.add(path)
            continue
        if not new.is_dir and (old.size != new.size or abs(old.mtime - new.mtime) > 1e-6):
            changes.modified.append(path)

    # Rename detection for files only (dir renames show as delete+new trees).
    removed_by_inode: dict[tuple[int, int], str] = {}
    for path in removed:
        old = previous[path]
        if not old.is_dir and old.inode:
            removed_by_inode[(old.inode, old.size)] = path
    renamed_new: set[str] = set()
    renamed_old: set[str] = set()
    for path in sorted(added):
        new = current[path]
        if new.is_dir or not new.inode:
            continue
        old_path = removed_by_inode.get((new.inode, new.size))
        if old_path and old_path not in renamed_old:
            changes.renamed.append((old_path, path))
            renamed_new.add(path)
            renamed_old.add(old_path)

    for path in sorted(added - renamed_new):
        (changes.new_dirs if current[path].is_dir else changes.new_files).append(path)
    for path in sorted(removed - renamed_old):
        (changes.deleted_dirs if previous[path].is_dir else changes.deleted_files).append(path)
    return changes


def snapshot_from_entries(entries: Mapping[str, EntryLike]) -> dict[str, Snapshot]:
    return {k: Snapshot(bool(e.is_dir), e.size, e.mtime, e.inode) for k, e in entries.items()}
