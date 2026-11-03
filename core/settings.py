"""User-configurable settings, persisted in the database ``settings`` table."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from database.database import Database

HOME = Path.home()


@dataclass
class AppSettings:
    # Extra Steam installation roots (folders that contain ``steamapps``).
    steam_roots: list[str] = field(default_factory=list)
    # Manually added folders: a compatdata dir, a single prefix, or a pfx dir.
    manual_prefix_dirs: list[str] = field(default_factory=list)
    # Where symlinks are created by default.
    symlink_root: str = str(HOME / "ProtonSaves")
    # Where real backup copies go. Kept separate from symlink_root on purpose.
    backup_root: str = str(HOME / "ProtonSaveBackups")
    # 'user' = drive_c/users only, 'drive_c' = all of drive_c except drive_c/windows.
    scan_scope: str = "user"
    # Follow symlinks during scans, but only if they stay inside the prefix.
    follow_internal_symlinks: bool = True
    hash_changed_files: bool = False
    hash_max_mb: int = 64
    auto_monitor: bool = False
    debounce_seconds: int = 5
    reconcile_minutes: int = 15
    process_monitor: bool = False
    process_poll_seconds: int = 5
    extra_save_extensions: list[str] = field(default_factory=list)
    ignore_patterns: list[str] = field(default_factory=list)
    # Number of manual backups to keep per save folder; 0 = keep all.
    backup_retention: int = 10
    theme: str = "dark"  # 'dark' | 'light' | 'system'

    @classmethod
    def load(cls, db: Database) -> "AppSettings":
        stored = db.get_setting("app_settings", {}) or {}
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in stored.items() if k in known})

    def save(self, db: Database) -> None:
        db.set_setting("app_settings", asdict(self))
