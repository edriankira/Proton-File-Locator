"""Discovers prefixes, runs scans and persists results and change history."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from core.change_detector import ChangeSet, Snapshot, compare, snapshot_from_entries
from core.file_classifier import FileClassifier
from core.game_identifier import GameIdentifier
from core.prefix_scanner import PrefixScanner
from core.proton_detector import discover_prefixes, find_library_dirs
from core.settings import AppSettings
from database.database import Database
from database.models import ProtonPrefix
from utils.filesystem import file_sha256
from utils.logger import get_logger

log = get_logger("scan_manager")


@dataclass
class ScanReport:
    prefix: ProtonPrefix
    scan_id: int
    is_baseline: bool
    changes: ChangeSet
    total_entries: int
    duration: float
    errors: list[str] = field(default_factory=list)


def _row_snapshot(rows: dict) -> dict[str, Snapshot]:
    return {
        k: Snapshot(bool(r["is_dir"]), r["file_size"], r["modified_time"], r["inode"]) for k, r in rows.items()
    }


class ScanManager:
    def __init__(self, db: Database, settings: AppSettings):
        self.db = db
        self.settings = settings
        # One scan per prefix at a time (manual, watcher and game-exit scans can overlap).
        self._prefix_locks: dict[int, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    @property
    def classifier(self) -> FileClassifier:
        return FileClassifier(self.settings.extra_save_extensions)

    def _lock_for(self, prefix_id: int) -> threading.Lock:
        with self._locks_guard:
            return self._prefix_locks.setdefault(prefix_id, threading.Lock())

    # ------------------------------------------------------------ discovery

    def refresh_prefixes(self) -> list[ProtonPrefix]:
        detected = discover_prefixes(self.settings.steam_roots, self.settings.manual_prefix_dirs)
        identifier = GameIdentifier()
        identifier.load(find_library_dirs(self.settings.steam_roots), self.settings.steam_roots)
        paths = set()
        for d in detected:
            name, source = identifier.identify(d.proton_id)
            self.db.upsert_prefix(
                d.proton_id, str(d.prefix_path), str(d.library_path) if d.library_path else None, name, source
            )
            paths.add(str(d.prefix_path))
        self.db.mark_missing_prefixes(paths)
        return self.db.list_prefixes()

    # ----------------------------------------------------------------- scans

    def snapshot(self, prefix_id: int) -> dict[str, Snapshot]:
        return _row_snapshot(self.db.load_snapshot(prefix_id))

    def scan_prefix(
        self,
        prefix_id: int,
        trigger: str = "manual",
        cancel_event: threading.Event | None = None,
        progress: Callable[[int, str], None] | None = None,
    ) -> ScanReport:
        with self._lock_for(prefix_id):
            return self._scan_locked(prefix_id, trigger, cancel_event, progress)

    def _scan_locked(self, prefix_id, trigger, cancel_event, progress) -> ScanReport:
        prefix = self.db.get_prefix(prefix_id)
        if prefix is None:
            raise ValueError(f"Unknown prefix id {prefix_id}")
        prefix_path = Path(prefix.prefix_path)
        if not prefix_path.is_dir():
            raise FileNotFoundError(f"Prefix folder no longer exists: {prefix_path}")

        started = time.time()
        previous_rows = self.db.load_snapshot(prefix_id)
        is_baseline = self.db.query_one(
            "SELECT 1 FROM scan_history WHERE prefix_id = ? LIMIT 1", (prefix_id,)
        ) is None

        scanner = PrefixScanner(
            scope=self.settings.scan_scope,
            follow_internal_symlinks=self.settings.follow_internal_symlinks,
            ignore_patterns=self.settings.ignore_patterns,
            cancel_event=cancel_event,
            progress=progress,
        )
        result = scanner.scan(prefix_path)
        changes = compare(_row_snapshot(previous_rows), snapshot_from_entries(result.entries))

        classifier = self.classifier
        hashes: dict[str, str] = {}
        if self.settings.hash_changed_files and not is_baseline:
            limit = self.settings.hash_max_mb * 1024 * 1024
            for rel in changes.new_files + changes.modified + [new for _, new in changes.renamed]:
                entry = result.entries[rel]
                if not entry.is_symlink and entry.size <= limit:
                    try:
                        hashes[rel] = file_sha256(prefix_path / rel)
                    except OSError as exc:
                        result.errors.append(f"hash {rel}: {exc}")

        now = time.time()
        changed_paths = set(changes.new_files) | set(changes.new_dirs) | set(changes.modified)
        renamed_first_seen = {
            new: previous_rows[old]["first_seen"] for old, new in changes.renamed
        }
        changed_paths |= set(renamed_first_seen)
        deleted_paths = set(changes.deleted_files) | set(changes.deleted_dirs) | {o for o, _ in changes.renamed}

        def file_row(rel: str):
            e = result.entries[rel]
            first_seen = renamed_first_seen.get(rel)
            if first_seen is None and rel in previous_rows:
                first_seen = previous_rows[rel]["first_seen"]
            return (
                prefix_id, str(prefix_path / rel), rel, int(e.is_dir), e.size, e.mtime, e.inode,
                hashes.get(rel), classifier.classify(rel, e.is_dir).category.value,
                first_seen or now, now,
            )

        upsert_sql = (
            "INSERT INTO scanned_files(prefix_id, file_path, relative_path, is_dir, file_size, modified_time, "
            "inode, file_hash, file_type, first_seen, last_seen, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'present') "
            "ON CONFLICT(prefix_id, relative_path) DO UPDATE SET file_path = excluded.file_path, "
            "is_dir = excluded.is_dir, file_size = excluded.file_size, modified_time = excluded.modified_time, "
            "inode = excluded.inode, file_hash = COALESCE(excluded.file_hash, scanned_files.file_hash), "
            "file_type = excluded.file_type, first_seen = excluded.first_seen, "
            "last_seen = excluded.last_seen, status = 'present'"
        )
        # Baseline: every path is new, write them all. Later scans only touch changed rows.
        rows_to_write = result.entries.keys() if is_baseline else changed_paths

        latest_mtime = max((e.mtime for e in result.entries.values() if not e.is_dir), default=None)
        duration = time.time() - started

        with self.db.transaction() as conn:
            conn.executemany(upsert_sql, [file_row(rel) for rel in rows_to_write])
            conn.executemany(
                "UPDATE scanned_files SET status = 'deleted', last_seen = ? WHERE prefix_id = ? AND relative_path = ?",
                [(now, prefix_id, rel) for rel in deleted_paths],
            )
            conn.execute(
                "UPDATE scanned_files SET last_seen = ? WHERE prefix_id = ? AND status = 'present'", (now, prefix_id)
            )
            cur = conn.execute(
                "INSERT INTO scan_history(prefix_id, scan_date, trigger, is_baseline, total_files, new_files, "
                "new_dirs, modified_files, deleted_files, renamed_files, duration) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    prefix_id, now, trigger, int(is_baseline), len(result.entries),
                    0 if is_baseline else len(changes.new_files),
                    0 if is_baseline else len(changes.new_dirs),
                    len(changes.modified), len(changes.deleted_files) + len(changes.deleted_dirs),
                    len(changes.renamed), duration,
                ),
            )
            scan_id = cur.lastrowid
            if not is_baseline:
                conn.executemany(
                    "INSERT INTO scan_changes(scan_id, prefix_id, change_type, relative_path, old_relative_path, "
                    "is_dir, file_size, category) VALUES (?,?,?,?,?,?,?,?)",
                    self._change_rows(scan_id, prefix_id, changes, result.entries, previous_rows, classifier),
                )
            conn.execute(
                "UPDATE proton_prefixes SET last_scanned = ?, file_count = ?, "
                "last_modified = COALESCE(?, last_modified) WHERE id = ?",
                (now, sum(1 for e in result.entries.values() if not e.is_dir), latest_mtime, prefix_id),
            )

        log.info(
            "Scan of %s (%s): %s%s", prefix.proton_id, trigger,
            "baseline, " if is_baseline else "", changes.summary(),
        )
        if result.errors:
            log.warning("Scan of %s had %d unreadable paths", prefix.proton_id, len(result.errors))
        return ScanReport(
            self.db.get_prefix(prefix_id), scan_id, is_baseline, changes, len(result.entries), duration, result.errors
        )

    @staticmethod
    def _change_rows(scan_id, prefix_id, changes, entries, previous_rows, classifier):
        def cat(rel, is_dir):
            return classifier.classify(rel, is_dir).category.value

        for rel in changes.new_dirs:
            yield (scan_id, prefix_id, "new_dir", rel, None, 1, None, cat(rel, True))
        for rel in changes.new_files:
            yield (scan_id, prefix_id, "new_file", rel, None, 0, entries[rel].size, cat(rel, False))
        for rel in changes.modified:
            yield (scan_id, prefix_id, "modified", rel, None, 0, entries[rel].size, cat(rel, False))
        for old, new in changes.renamed:
            yield (scan_id, prefix_id, "renamed", new, old, 0, entries[new].size, cat(new, False))
        for rel in changes.deleted_files:
            yield (scan_id, prefix_id, "deleted", rel, None, 0, previous_rows[rel]["file_size"], cat(rel, False))
        for rel in changes.deleted_dirs:
            yield (scan_id, prefix_id, "deleted_dir", rel, None, 1, None, cat(rel, True))

    def scan_all(
        self,
        trigger: str = "manual",
        cancel_event: threading.Event | None = None,
        progress: Callable[[str], None] | None = None,
    ) -> list[ScanReport]:
        reports = []
        for prefix in self.db.list_prefixes():
            if cancel_event is not None and cancel_event.is_set():
                break
            if progress:
                progress(f"Scanning {prefix.display_name}…")
            try:
                reports.append(self.scan_prefix(prefix.id, trigger, cancel_event))
            except FileNotFoundError as exc:
                log.warning("%s", exc)
        return reports
