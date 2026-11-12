"""Create, validate and remove symlinks to save folders.

Workflow: ``plan()`` validates and describes the operation without touching
the disk; the UI shows the plan to the user; only ``execute(plan,
confirmed=True)`` writes anything, and it re-validates first.

Safety rules:
* existing files/directories at the destination are never overwritten;
* an existing symlink is only replaced with explicit approval;
* removal only ever unlinks a symlink, never its target.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from core.settings import AppSettings
from database.database import Database
from database.models import SaveLocation, Symlink
from utils.filesystem import safe_name
from utils.logger import get_logger
from utils.path_validator import describe_existing, is_within, real

log = get_logger("symlink_manager")

LINK_TYPE = "Directory symbolic link"


class SymlinkError(Exception):
    pass


@dataclass
class SymlinkPlan:
    source: Path
    destination: Path
    game_name: str
    proton_id: str
    save_location_id: int | None
    prefix_path: Path | None = None
    link_type: str = LINK_TYPE
    errors: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    existing_symlink: bool = False   # destination is a symlink that could be replaced with approval
    already_linked: bool = False     # destination already points at source
    parents_to_create: list[Path] = field(default_factory=list)

    @property
    def can_execute(self) -> bool:
        return not self.errors and not self.already_linked


class SymlinkManager:
    def __init__(self, db: Database, settings: AppSettings):
        self.db = db
        self.settings = settings

    # ------------------------------------------------------------- planning

    def default_destination(self, location: SaveLocation) -> Path:
        prefix = self.db.get_prefix(location.prefix_id)
        game = safe_name(prefix.display_name if prefix else "Unknown")
        label = safe_name(location.label or Path(location.folder_path).name)
        return Path(self.settings.symlink_root).expanduser() / game / label

    def plan_for_location(self, location: SaveLocation, destination: Path | str | None = None) -> SymlinkPlan:
        prefix = self.db.get_prefix(location.prefix_id)
        return self.plan(
            Path(location.folder_path),
            Path(destination) if destination else self.default_destination(location),
            game_name=prefix.display_name if prefix else "Unknown",
            proton_id=prefix.proton_id if prefix else "?",
            save_location_id=location.id,
            prefix_path=Path(prefix.prefix_path) if prefix else None,
        )

    def plan(
        self, source: Path, destination: Path, game_name: str = "", proton_id: str = "",
        save_location_id: int | None = None, prefix_path: Path | None = None,
    ) -> SymlinkPlan:
        source = Path(os.path.expanduser(str(source)))
        destination = Path(os.path.expanduser(str(destination)))
        plan = SymlinkPlan(source, destination, game_name, proton_id, save_location_id, prefix_path)

        if not source.is_absolute() or not destination.is_absolute():
            plan.errors.append("Source and destination must be absolute paths.")
            return plan
        if not source.exists():
            plan.errors.append(f"Source folder does not exist: {source}")
        elif not source.is_dir():
            plan.errors.append(f"Source is not a folder: {source}")
        if source.is_symlink():
            plan.warnings.append("The source itself is a symlink; the new link will point at the symlink path.")

        if is_within(destination, source):
            plan.errors.append("Destination is inside the source folder (would create a loop).")
        elif source.exists() and is_within(source, destination):
            plan.errors.append("Source is inside the destination path.")
        if prefix_path is not None and is_within(destination.parent, prefix_path):
            plan.errors.append("Destination is inside the scanned location (Proton prefix or folder); "
                               "links must be created outside it.")

        existing = describe_existing(destination)
        if existing:
            if destination.is_symlink():
                if real(destination) == real(source) and destination.exists():
                    plan.already_linked = True
                    plan.conflicts.append("Destination already links to this source; nothing to do.")
                else:
                    plan.existing_symlink = True
                    plan.conflicts.append(
                        f"Destination is an existing {existing}. It will only be replaced if you approve."
                    )
            else:
                plan.errors.append(f"Destination is an {existing}; it will never be overwritten.")

        # Walk up to find which parents are missing, and reject non-directory parents.
        parent = destination.parent
        missing = []
        while not parent.exists():
            if parent.is_symlink():
                plan.errors.append(f"Destination parent is a broken symlink: {parent}")
                break
            missing.append(parent)
            if parent.parent == parent:
                break
            parent = parent.parent
        if parent.exists() and not parent.is_dir():
            plan.errors.append(f"Destination parent is not a folder: {parent}")
        elif parent.exists() and not os.access(parent, os.W_OK):
            plan.errors.append(f"No write permission in {parent}")
        plan.parents_to_create = list(reversed(missing))
        return plan

    # ------------------------------------------------------------ execution

    def execute(self, plan: SymlinkPlan, confirmed: bool, replace_existing_symlink: bool = False) -> Symlink:
        if not confirmed:
            raise SymlinkError("Symlink creation requires explicit user confirmation.")
        # Re-validate: the filesystem may have changed since the plan was shown.
        fresh = self.plan(
            plan.source, plan.destination, plan.game_name, plan.proton_id, plan.save_location_id, plan.prefix_path
        )
        if fresh.errors:
            raise SymlinkError("; ".join(fresh.errors))
        if fresh.already_linked:
            raise SymlinkError("Destination already links to this source.")
        if fresh.existing_symlink:
            if not replace_existing_symlink:
                raise SymlinkError("Destination is an existing symlink and replacement was not approved.")
            if not fresh.destination.is_symlink():
                raise SymlinkError("Destination changed and is no longer a symlink; refusing to touch it.")
            os.unlink(fresh.destination)
            log.info("Removed existing symlink %s (approved replacement)", fresh.destination)

        try:
            for parent in fresh.parents_to_create:
                parent.mkdir(exist_ok=True)
                log.info("Created folder %s", parent)
            os.symlink(fresh.source, fresh.destination, target_is_directory=True)
        except OSError as exc:
            log.error("Symlink %s -> %s failed: %s", fresh.destination, fresh.source, exc)
            raise SymlinkError(f"Could not create symlink: {exc}") from exc

        log.info("Created symlink %s -> %s", fresh.destination, fresh.source)
        return self.db.add_symlink(plan.save_location_id, str(fresh.source), str(fresh.destination))

    # ----------------------------------------------------------- management

    @staticmethod
    def check_status(source: str, destination: str) -> str:
        dest = Path(destination)
        if not dest.is_symlink():
            return "not_a_link" if dest.exists() else "missing"
        if os.path.realpath(dest) != os.path.realpath(source):
            return "changed"
        if not dest.exists():
            return "broken"
        return "ok"

    def validate(self, link_id: int) -> str:
        link = self.db.get_symlink(link_id)
        if link is None:
            raise SymlinkError("Unknown symlink")
        status = self.check_status(link.source_path, link.destination_path)
        self.db.update_symlink_status(link_id, status)
        return status

    def validate_all(self) -> dict[int, str]:
        return {link.id: self.validate(link.id) for link in self.db.list_symlinks()}

    def remove(self, link_id: int, confirmed: bool) -> None:
        """Unlink the symlink only. The original save folder is never touched."""
        if not confirmed:
            raise SymlinkError("Removing a symlink requires explicit user confirmation.")
        link = self.db.get_symlink(link_id)
        if link is None:
            raise SymlinkError("Unknown symlink")
        dest = Path(link.destination_path)
        if dest.is_symlink():
            os.unlink(dest)  # removes the link entry itself, not the target
            log.info("Removed symlink %s (target %s left untouched)", dest, link.source_path)
        elif dest.exists():
            raise SymlinkError(
                f"{dest} is no longer a symlink (it is a real file or folder). It will not be removed."
            )
        self.db.update_symlink_status(link_id, "removed")

    def plan_recreate(self, link_id: int) -> SymlinkPlan:
        link = self.db.get_symlink(link_id)
        if link is None:
            raise SymlinkError("Unknown symlink")
        location = self.db.get_save_location(link.save_location_id) if link.save_location_id else None
        prefix = self.db.get_prefix(location.prefix_id) if location else None
        return self.plan(
            Path(link.source_path), Path(link.destination_path),
            game_name=prefix.display_name if prefix else "",
            proton_id=prefix.proton_id if prefix else "",
            save_location_id=link.save_location_id,
            prefix_path=Path(prefix.prefix_path) if prefix else None,
        )
