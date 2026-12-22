"""SQLite access layer.

A single connection is shared between the GUI thread and background workers,
guarded by a re-entrant lock. Schema changes are applied from numbered SQL
files in ``database/migrations`` and tracked with ``PRAGMA user_version``.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

from database.models import (
    Backup,
    ProtonPrefix,
    SaveLocation,
    ScanChange,
    ScanHistory,
    Symlink,
    from_row,
)
from utils.logger import get_logger

log = get_logger("database")

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_MIGRATION_RE = re.compile(r"^(\d+)_.*\.sql$")


class Database:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
        self.migrate()

    # ------------------------------------------------------------------ core

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, tuple(params))

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchall()

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchone()

    def schema_version(self) -> int:
        return self.query_one("PRAGMA user_version")[0]

    def migrate(self) -> None:
        migrations = []
        for f in MIGRATIONS_DIR.iterdir():
            m = _MIGRATION_RE.match(f.name)
            if m:
                migrations.append((int(m.group(1)), f))
        migrations.sort()
        current = self.schema_version()
        for version, f in migrations:
            if version <= current:
                continue
            log.info("Applying migration %s", f.name)
            with self._lock:
                # executescript commits implicitly, so wrap it in an explicit transaction.
                self._conn.executescript(
                    f"BEGIN;\n{f.read_text(encoding='utf-8')}\nPRAGMA user_version = {version};\nCOMMIT;"
                )

    # -------------------------------------------------------------- settings

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.query_one("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(row["value"]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )

    # -------------------------------------------------------------- prefixes

    def upsert_prefix(
        self, proton_id: str, prefix_path: str, library_path: str | None,
        game_name: str | None, name_source: str | None, install_dir: str | None = None,
    ) -> ProtonPrefix:
        now = time.time()
        with self._lock:
            row = self.query_one("SELECT * FROM proton_prefixes WHERE prefix_path = ?", (prefix_path,))
            if row is None:
                self.execute(
                    "INSERT INTO proton_prefixes(proton_id, prefix_path, library_path, game_name, "
                    "name_source, first_seen, install_dir) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (proton_id, prefix_path, library_path, game_name, name_source, now, install_dir),
                )
            else:
                # Never overwrite a name the user chose.
                if row["name_source"] != "user" and game_name:
                    self.execute(
                        "UPDATE proton_prefixes SET game_name = ?, name_source = ? WHERE id = ?",
                        (game_name, name_source, row["id"]),
                    )
                self.execute(
                    "UPDATE proton_prefixes SET present = 1, library_path = ?, "
                    "install_dir = COALESCE(?, install_dir) WHERE id = ?",
                    (library_path, install_dir, row["id"]),
                )
            return self.get_prefix_by_path(prefix_path)

    def mark_missing_prefixes(self, present_paths: set[str]) -> None:
        """Flag discovered prefixes that disappeared. User-added folders are checked on disk instead."""
        with self._lock:
            for row in self.query("SELECT id, prefix_path, kind FROM proton_prefixes"):
                if row["kind"] == "folder":
                    present = Path(row["prefix_path"]).is_dir()
                else:
                    present = row["prefix_path"] in present_paths
                self.execute("UPDATE proton_prefixes SET present = ? WHERE id = ?", (int(present), row["id"]))

    def add_folder_location(self, path: str, label: str | None) -> ProtonPrefix:
        """Register an arbitrary folder to scan like a prefix."""
        with self._lock:
            existing = self.get_prefix_by_path(path)
            if existing is not None:
                raise ValueError("This folder is already in the list." if existing.kind == "folder"
                                 else "This folder is already listed as a Proton prefix.")
            self.execute(
                "INSERT INTO proton_prefixes(proton_id, prefix_path, game_name, name_source, first_seen, kind) "
                "VALUES ('', ?, ?, ?, ?, 'folder')",
                (path, label, "user" if label else None, time.time()),
            )
            return self.get_prefix_by_path(path)

    def remove_location(self, prefix_id: int) -> None:
        """Forget a user-added folder and its scan data. Never touches files on disk."""
        self.execute("DELETE FROM proton_prefixes WHERE id = ? AND kind = 'folder'", (prefix_id,))

    def get_prefix(self, prefix_id: int) -> ProtonPrefix | None:
        return from_row(ProtonPrefix, self.query_one("SELECT * FROM proton_prefixes WHERE id = ?", (prefix_id,)))

    def get_prefix_by_path(self, prefix_path: str) -> ProtonPrefix | None:
        return from_row(
            ProtonPrefix, self.query_one("SELECT * FROM proton_prefixes WHERE prefix_path = ?", (prefix_path,))
        )

    def list_prefixes(self, include_missing: bool = False, kind: str | None = None) -> list[ProtonPrefix]:
        """All scan locations; ``kind`` limits to 'proton' prefixes or user-added 'folder's."""
        sql, where, params = "SELECT * FROM proton_prefixes", [], []
        if not include_missing:
            where.append("present = 1")
        if kind:
            where.append("kind = ?")
            params.append(kind)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY COALESCE(game_name, proton_id) COLLATE NOCASE"
        return [from_row(ProtonPrefix, r) for r in self.query(sql, params)]

    def rename_prefix(self, prefix_id: int, name: str | None) -> None:
        name = (name or "").strip() or None
        self.execute(
            "UPDATE proton_prefixes SET game_name = ?, name_source = ? WHERE id = ?",
            (name, "user" if name else None, prefix_id),
        )

    def set_prefix_monitored(self, prefix_id: int, monitored: bool) -> None:
        self.execute("UPDATE proton_prefixes SET monitored = ? WHERE id = ?", (int(monitored), prefix_id))

    # ---------------------------------------------------------- scanned files

    def load_snapshot(self, prefix_id: int) -> dict[str, sqlite3.Row]:
        rows = self.query(
            "SELECT * FROM scanned_files WHERE prefix_id = ? AND status = 'present'", (prefix_id,)
        )
        return {r["relative_path"]: r for r in rows}

    def present_files(self, prefix_id: int | None = None) -> list[sqlite3.Row]:
        if prefix_id is None:
            return self.query("SELECT * FROM scanned_files WHERE status = 'present'")
        return self.query(
            "SELECT * FROM scanned_files WHERE prefix_id = ? AND status = 'present'", (prefix_id,)
        )

    # ------------------------------------------------------------ scan history

    def list_scan_history(self, prefix_id: int | None = None, limit: int = 200) -> list[ScanHistory]:
        if prefix_id is None:
            rows = self.query("SELECT * FROM scan_history ORDER BY scan_date DESC LIMIT ?", (limit,))
        else:
            rows = self.query(
                "SELECT * FROM scan_history WHERE prefix_id = ? ORDER BY scan_date DESC LIMIT ?",
                (prefix_id, limit),
            )
        return [from_row(ScanHistory, r) for r in rows]

    def latest_scan_ids(self) -> list[int]:
        """The most recent non-baseline scan with changes, per prefix."""
        rows = self.query(
            "SELECT MAX(id) AS id FROM scan_history WHERE is_baseline = 0 AND "
            "(new_files + new_dirs + modified_files + deleted_files + renamed_files) > 0 "
            "GROUP BY prefix_id"
        )
        return [r["id"] for r in rows]

    def scan_changes(self, scan_ids: list[int]) -> list[ScanChange]:
        if not scan_ids:
            return []
        marks = ",".join("?" * len(scan_ids))
        rows = self.query(f"SELECT * FROM scan_changes WHERE scan_id IN ({marks}) ORDER BY id", scan_ids)
        return [from_row(ScanChange, r) for r in rows]

    def clear_recent_changes(self) -> int:
        """Forget all recorded changes and return how many scans had any. Never touches files on disk.

        Scan rows are kept so baselines and the last scan time stay correct.
        """
        with self.transaction() as conn:
            conn.execute("DELETE FROM scan_changes")
            return conn.execute(
                "UPDATE scan_history SET new_files = 0, new_dirs = 0, modified_files = 0, deleted_files = 0, "
                "renamed_files = 0 WHERE is_baseline = 0 AND "
                "(new_files + new_dirs + modified_files + deleted_files + renamed_files) > 0"
            ).rowcount

    def last_scan_time(self) -> float | None:
        row = self.query_one("SELECT MAX(scan_date) AS t FROM scan_history")
        return row["t"] if row else None

    # ---------------------------------------------------------- save locations

    def add_save_location(self, prefix_id: int, folder_path: str, category: str, label: str | None) -> SaveLocation:
        with self._lock:
            self.execute(
                "INSERT INTO save_locations(prefix_id, folder_path, label, category, user_confirmed, created_at) "
                "VALUES (?, ?, ?, ?, 1, ?) ON CONFLICT(folder_path) DO UPDATE SET "
                "category = excluded.category, label = COALESCE(excluded.label, save_locations.label)",
                (prefix_id, folder_path, label, category, time.time()),
            )
            return from_row(
                SaveLocation,
                self.query_one("SELECT * FROM save_locations WHERE folder_path = ?", (folder_path,)),
            )

    def get_save_location(self, location_id: int) -> SaveLocation | None:
        return from_row(SaveLocation, self.query_one("SELECT * FROM save_locations WHERE id = ?", (location_id,)))

    def list_save_locations(self, prefix_id: int | None = None) -> list[SaveLocation]:
        if prefix_id is None:
            rows = self.query("SELECT * FROM save_locations ORDER BY created_at")
        else:
            rows = self.query("SELECT * FROM save_locations WHERE prefix_id = ? ORDER BY created_at", (prefix_id,))
        return [from_row(SaveLocation, r) for r in rows]

    def update_save_location(self, location_id: int, category: str, label: str | None) -> None:
        self.execute(
            "UPDATE save_locations SET category = ?, label = ? WHERE id = ?", (category, label, location_id)
        )

    def delete_save_location(self, location_id: int) -> None:
        self.execute("DELETE FROM save_locations WHERE id = ?", (location_id,))

    # ---------------------------------------------------------------- symlinks

    def add_symlink(self, save_location_id: int | None, source: str, destination: str) -> Symlink:
        now = time.time()
        with self._lock:
            # A destination can only hold one link; retire older records for it.
            self.execute(
                "UPDATE symlinks SET status = 'removed' WHERE destination_path = ? AND status != 'removed'",
                (destination,),
            )
            cur = self.execute(
                "INSERT INTO symlinks(save_location_id, source_path, destination_path, status, created_at, "
                "last_validated) VALUES (?, ?, ?, 'ok', ?, ?)",
                (save_location_id, source, destination, now, now),
            )
            return self.get_symlink(cur.lastrowid)

    def get_symlink(self, link_id: int) -> Symlink | None:
        return from_row(Symlink, self.query_one("SELECT * FROM symlinks WHERE id = ?", (link_id,)))

    def list_symlinks(self, include_removed: bool = False) -> list[Symlink]:
        sql = "SELECT * FROM symlinks"
        if not include_removed:
            sql += " WHERE status != 'removed'"
        return [from_row(Symlink, r) for r in self.query(sql + " ORDER BY created_at")]

    def update_symlink_status(self, link_id: int, status: str) -> None:
        self.execute(
            "UPDATE symlinks SET status = ?, last_validated = ? WHERE id = ?", (status, time.time(), link_id)
        )

    # ----------------------------------------------------------------- backups

    def add_backup(
        self, save_location_id: int | None, source: str, backup_path: str, size: int,
        file_count: int, kind: str, status: str, note: str | None,
    ) -> Backup:
        cur = self.execute(
            "INSERT INTO backups(save_location_id, source_path, backup_path, backup_date, backup_size, "
            "file_count, kind, status, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (save_location_id, source, backup_path, time.time(), size, file_count, kind, status, note),
        )
        return self.get_backup(cur.lastrowid)

    def get_backup(self, backup_id: int) -> Backup | None:
        return from_row(Backup, self.query_one("SELECT * FROM backups WHERE id = ?", (backup_id,)))

    def list_backups(self, save_location_id: int | None = None, include_deleted: bool = False) -> list[Backup]:
        sql, params = "SELECT * FROM backups WHERE 1=1", []
        if save_location_id is not None:
            sql += " AND save_location_id = ?"
            params.append(save_location_id)
        if not include_deleted:
            sql += " AND status != 'deleted'"
        return [from_row(Backup, r) for r in self.query(sql + " ORDER BY backup_date DESC", params)]

    def update_backup_status(self, backup_id: int, status: str, note: str | None = None) -> None:
        if note is None:
            self.execute("UPDATE backups SET status = ? WHERE id = ?", (status, backup_id))
        else:
            self.execute("UPDATE backups SET status = ?, note = ? WHERE id = ?", (status, note, backup_id))
