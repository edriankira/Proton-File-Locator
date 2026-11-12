"""Real backup copies of save folders (a symlink is not a backup).

Backups are copied to a hidden ``.partial_*`` folder first and renamed into
place only after the copy and manifest succeed, so an interrupted backup never
looks complete. Each backup carries a manifest with sizes and SHA-256 hashes
for later validation.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from core.settings import AppSettings
from database.database import Database
from database.models import Backup, SaveLocation
from utils.filesystem import file_sha256, safe_name
from utils.logger import get_logger
from utils.path_validator import is_within, paths_overlap

log = get_logger("backup_manager")

MANIFEST_NAME = ".pfl-manifest.json"


class BackupError(Exception):
    pass


@dataclass
class RestoreResult:
    restored_to: Path
    safety_backup: Backup | None


def _tree_state(root: Path) -> dict[str, tuple[int, float]]:
    """(size, mtime) of every regular file below root, without following symlinks."""
    state = {}
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        for name in filenames:
            p = Path(dirpath) / name
            try:
                st = p.lstat()
            except OSError:
                continue
            state[str(p.relative_to(root))] = (st.st_size, st.st_mtime)
    return state


def _write_manifest(backup_dir: Path, source: Path) -> tuple[int, int]:
    files = {}
    total = 0
    for dirpath, _dirnames, filenames in os.walk(backup_dir, followlinks=False):
        for name in filenames:
            p = Path(dirpath) / name
            if p.is_symlink():
                files[str(p.relative_to(backup_dir))] = {"symlink": os.readlink(p)}
                continue
            size = p.stat().st_size
            total += size
            files[str(p.relative_to(backup_dir))] = {"size": size, "sha256": file_sha256(p)}
    manifest = {"source": str(source), "created": time.time(), "files": files}
    (backup_dir / MANIFEST_NAME).write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return total, len(files)


class BackupManager:
    def __init__(self, db: Database, settings: AppSettings):
        self.db = db
        self.settings = settings

    @property
    def backup_root(self) -> Path:
        return Path(self.settings.backup_root).expanduser()

    def _check_backup_root(self, source: Path) -> None:
        root = self.backup_root
        if paths_overlap(root, source):
            raise BackupError("The backup folder overlaps the save folder. Choose a different backup location.")
        # Only Proton prefixes are off-limits; a user-added folder (even ~) may contain the
        # backup folder, which scans skip.
        for prefix in self.db.list_prefixes(include_missing=True, kind="proton"):
            if is_within(root, prefix.prefix_path):
                raise BackupError(
                    f"The backup folder resolves inside a Proton prefix ({prefix.prefix_path}). "
                    "Backups must be stored outside game prefixes."
                )

    def backup_dir_for(self, location: SaveLocation) -> Path:
        prefix = self.db.get_prefix(location.prefix_id)
        game = safe_name(prefix.display_name if prefix else "Unknown")
        label = safe_name(location.label or Path(location.folder_path).name)
        return self.backup_root / game / label

    # ----------------------------------------------------------- create

    def create_backup(self, location_id: int, kind: str = "manual", note: str | None = None) -> Backup:
        location = self.db.get_save_location(location_id)
        if location is None:
            raise BackupError("Unknown save location")
        source = Path(location.folder_path)
        return self._backup_path(source, self.backup_dir_for(location), location.id, kind, note)

    def _backup_path(self, source: Path, parent: Path, location_id: int | None, kind: str, note: str | None) -> Backup:
        if not source.is_dir():
            raise BackupError(f"Save folder does not exist: {source}")
        self._check_backup_root(source)

        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        base = f"{'pre_restore' if kind == 'pre_restore' else 'backup'}_{stamp}"
        dest = parent / base
        n = 2
        while dest.exists() or dest.is_symlink():
            dest = parent / f"{base}_{n}"
            n += 1
        partial = parent / f".partial_{dest.name}"

        parent.mkdir(parents=True, exist_ok=True)
        before = _tree_state(source)
        try:
            shutil.copytree(source, partial, symlinks=True)
            size, count = _write_manifest(partial, source)
            os.rename(partial, dest)
        except OSError as exc:
            if partial.exists():
                shutil.rmtree(partial, ignore_errors=True)  # only our own incomplete copy
            log.error("Backup of %s failed: %s", source, exc)
            raise BackupError(f"Backup failed: {exc}") from exc

        stable = _tree_state(source) == before
        status = "ok" if stable else "unstable"
        if not stable:
            note = ((note + " ") if note else "") + "Files changed during backup; the game may have been running."
            log.warning("Source %s changed during backup %s", source, dest)
        log.info("Created %s backup %s (%d files, %d bytes)", kind, dest, count, size)
        return self.db.add_backup(location_id, str(source), str(dest), size, count, kind, status, note)

    # --------------------------------------------------------- validate

    def validate_backup(self, backup_id: int) -> list[str]:
        """Return a list of problems (empty = valid) and store the resulting status."""
        backup = self.db.get_backup(backup_id)
        if backup is None:
            raise BackupError("Unknown backup")
        path = Path(backup.backup_path)
        problems: list[str] = []
        if not path.is_dir():
            self.db.update_backup_status(backup_id, "missing")
            return [f"Backup folder is missing: {path}"]
        try:
            manifest = json.loads((path / MANIFEST_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            self.db.update_backup_status(backup_id, "invalid")
            return [f"Manifest unreadable: {exc}"]
        for rel, info in manifest.get("files", {}).items():
            p = path / rel
            if "symlink" in info:
                if not p.is_symlink():
                    problems.append(f"Missing symlink {rel}")
                continue
            if not p.is_file():
                problems.append(f"Missing file {rel}")
            elif p.stat().st_size != info["size"]:
                problems.append(f"Size mismatch {rel}")
            elif file_sha256(p) != info["sha256"]:
                problems.append(f"Checksum mismatch {rel}")
        if problems:
            self.db.update_backup_status(backup_id, "invalid")
        elif backup.status in ("invalid", "missing"):
            self.db.update_backup_status(backup_id, "ok")
        return problems

    # ---------------------------------------------------------- restore

    def restore_backup(self, backup_id: int, confirmed: bool) -> RestoreResult:
        if not confirmed:
            raise BackupError("Restoring a backup requires explicit user confirmation.")
        backup = self.db.get_backup(backup_id)
        if backup is None:
            raise BackupError("Unknown backup")
        problems = self.validate_backup(backup_id)
        if problems:
            raise BackupError("Backup failed validation: " + "; ".join(problems[:5]))

        target = Path(backup.source_path)
        if target.is_symlink():
            raise BackupError(f"Restore target is a symlink, refusing to restore through it: {target}")
        if target.exists() and not target.is_dir():
            raise BackupError(f"Restore target exists and is not a folder: {target}")

        safety = None
        if target.exists():
            # Always back up the current state first, and make sure that backup is good.
            location = self.db.get_save_location(backup.save_location_id) if backup.save_location_id else None
            parent = self.backup_dir_for(location) if location else Path(backup.backup_path).parent
            safety = self._backup_path(target, parent, backup.save_location_id, "pre_restore",
                                       f"Automatic backup before restoring #{backup.id}")
            if self.validate_backup(safety.id):
                raise BackupError("Safety backup of the current save failed validation; restore aborted.")

        stamp = datetime.now().strftime("%Y%m%d%H%M%S")
        staging = target.parent / f".{target.name}.pfl_restore_{stamp}"
        old = target.parent / f".{target.name}.pfl_old_{stamp}"
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copytree(backup.backup_path, staging, symlinks=True,
                            ignore=lambda d, names: [MANIFEST_NAME] if Path(d) == Path(backup.backup_path) else [])
        except OSError as exc:
            shutil.rmtree(staging, ignore_errors=True)
            raise BackupError(f"Could not copy backup: {exc}") from exc

        try:
            if target.exists():
                os.rename(target, old)
            os.rename(staging, target)
        except OSError as exc:
            if old.exists() and not target.exists():
                os.rename(old, target)  # roll back
            shutil.rmtree(staging, ignore_errors=True)
            raise BackupError(f"Could not swap in restored files: {exc}") from exc

        if old.exists():
            # The previous contents are preserved in the validated safety backup.
            shutil.rmtree(old)
        log.info("Restored backup %s to %s (safety backup: %s)",
                 backup.backup_path, target, safety.backup_path if safety else "none")
        return RestoreResult(target, safety)

    # ----------------------------------------------------------- delete

    def delete_backup(self, backup_id: int, confirmed: bool) -> None:
        if not confirmed:
            raise BackupError("Deleting a backup requires explicit user confirmation.")
        backup = self.db.get_backup(backup_id)
        if backup is None:
            raise BackupError("Unknown backup")
        path = Path(backup.backup_path)
        if path.is_symlink():
            raise BackupError("Backup path is a symlink; refusing to delete.")
        if path.exists():
            if not (path / MANIFEST_NAME).is_file():
                raise BackupError("Folder has no backup manifest; refusing to delete something we did not create.")
            if not is_within(path, self.backup_root):
                log.warning("Deleting backup outside current backup root: %s", path)
            shutil.rmtree(path)
            log.info("Deleted backup %s", path)
        self.db.update_backup_status(backup_id, "deleted")

    def retention_candidates(self, location_id: int) -> list[Backup]:
        """Manual backups beyond the retention limit, oldest first. Nothing is deleted here."""
        keep = self.settings.backup_retention
        if keep <= 0:
            return []
        manual = [b for b in self.db.list_backups(location_id) if b.kind == "manual"]  # newest first
        return list(reversed(manual[keep:]))
