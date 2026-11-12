"""Plain dataclasses mirroring the database rows."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, fields
from typing import TypeVar

T = TypeVar("T")


def from_row(cls: type[T], row: sqlite3.Row | None) -> T | None:
    if row is None:
        return None
    keys = set(row.keys())
    return cls(**{f.name: row[f.name] for f in fields(cls) if f.name in keys})


@dataclass
class ProtonPrefix:
    id: int
    proton_id: str
    prefix_path: str
    library_path: str | None
    game_name: str | None
    name_source: str | None
    first_seen: float
    last_scanned: float | None
    last_modified: float | None
    file_count: int
    monitored: int
    present: int
    install_dir: str | None = None
    kind: str = "proton"  # 'proton' (discovered prefix) or 'folder' (added by the user)

    @property
    def is_folder(self) -> bool:
        return self.kind == "folder"

    @property
    def display_name(self) -> str:
        if self.game_name:
            return self.game_name
        if self.is_folder:
            return self.prefix_path.rstrip("/").rsplit("/", 1)[-1] or self.prefix_path
        return f"Unknown ({self.proton_id})"

    @property
    def install_folder_name(self) -> str | None:
        return self.install_dir.rstrip("/").rsplit("/", 1)[-1] if self.install_dir else None


@dataclass
class ScannedFile:
    id: int
    prefix_id: int
    file_path: str
    relative_path: str
    is_dir: int
    file_size: int
    modified_time: float
    inode: int | None
    file_hash: str | None
    file_type: str | None
    first_seen: float
    last_seen: float
    status: str


@dataclass
class SaveLocation:
    id: int
    prefix_id: int
    folder_path: str
    label: str | None
    category: str
    user_confirmed: int
    created_at: float


@dataclass
class Symlink:
    id: int
    save_location_id: int | None
    source_path: str
    destination_path: str
    status: str
    created_at: float
    last_validated: float | None


@dataclass
class Backup:
    id: int
    save_location_id: int | None
    source_path: str
    backup_path: str
    backup_date: float
    backup_size: int
    file_count: int
    kind: str
    status: str
    note: str | None


@dataclass
class ScanHistory:
    id: int
    prefix_id: int
    scan_date: float
    trigger: str
    is_baseline: int
    total_files: int
    new_files: int
    new_dirs: int
    modified_files: int
    deleted_files: int
    renamed_files: int
    duration: float


@dataclass
class ScanChange:
    id: int
    scan_id: int
    prefix_id: int
    change_type: str
    relative_path: str
    old_relative_path: str | None
    is_dir: int
    file_size: int | None
    category: str | None
