"""Candidate save-folder discovery and user-confirmed save locations."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from core.file_classifier import (
    GENERAL_TYPES, INTERESTING, INTERESTING_GENERAL, NOISE, PRIORITY, Category, FileClassifier, user_relative,
)
from core.settings import AppSettings
from database.database import Database
from database.models import SaveLocation
from utils.logger import get_logger
from utils.path_validator import is_within

log = get_logger("save_manager")

USER_CATEGORIES = ("save", "config", "profile", "files", "other")
_SUGGESTED_USER_CATEGORY = {
    Category.SAVE: "save", Category.UNREAL: "save", Category.UNITY: "save",
    Category.PROFILE: "profile", Category.CONFIG: "config", Category.DATABASE: "other",
    **{c: "files" for c in GENERAL_TYPES},
}


@dataclass
class CandidateFolder:
    prefix_id: int
    proton_id: str
    game_name: str
    relative_path: str        # relative to the prefix dir
    absolute_path: str
    category: Category
    confidence: int
    file_count: int
    total_size: int
    last_modified: float
    first_seen: float
    is_new: bool              # created after the prefix's baseline scan
    reasons: list[str] = field(default_factory=list)
    category_counts: dict[str, int] = field(default_factory=dict)
    marked_as: str | None = None
    location_kind: str = "proton"

    @property
    def display_path(self) -> str:
        if not self.relative_path:
            return "(top level)"
        return user_relative(self.relative_path)

    @property
    def suggested_user_category(self) -> str:
        return _SUGGESTED_USER_CATEGORY.get(self.category, "other")


class SaveManager:
    def __init__(self, db: Database, settings: AppSettings):
        self.db = db
        self.settings = settings

    def candidate_folders(self, prefix_id: int | None = None, include_uninteresting: bool = False) -> list[CandidateFolder]:
        classifier = FileClassifier(self.settings.extra_save_extensions)
        prefixes = {p.id: p for p in self.db.list_prefixes()}
        baselines = {
            r["prefix_id"]: r["t"]
            for r in self.db.query("SELECT prefix_id, MIN(scan_date) AS t FROM scan_history GROUP BY prefix_id")
        }
        marked = {loc.folder_path: loc.category for loc in self.db.list_save_locations()}

        groups: dict[tuple[int, str], list] = defaultdict(list)
        for row in self.db.present_files(prefix_id):
            if row["is_dir"] or row["prefix_id"] not in prefixes:
                continue
            anchor = classifier.anchor_folder(row["relative_path"])
            # Files at the root of a user-added folder belong to the folder itself ("").
            if anchor or prefixes[row["prefix_id"]].is_folder:
                groups[(row["prefix_id"], anchor)].append(row)

        candidates = []
        for (pid, anchor), rows in groups.items():
            prefix = prefixes[pid]
            counts: Counter[Category] = Counter()
            best_conf: dict[Category, int] = {}
            reasons: dict[Category, str] = {}
            for r in rows:
                c = classifier.classify(r["relative_path"])
                counts[c.category] += 1
                if c.confidence >= best_conf.get(c.category, -1):
                    best_conf[c.category] = c.confidence
                    reasons[c.category] = c.reason
            if prefix.is_folder:
                # General folders: what most files are (ignoring noise), ties broken by PRIORITY.
                meaningful = [c for c in PRIORITY if counts[c] and c not in NOISE]
                dominant = (max(meaningful, key=lambda c: (counts[c], -PRIORITY.index(c))) if meaningful
                            else next(cat for cat in PRIORITY if counts[cat]))
                interesting = INTERESTING_GENERAL
            else:
                dominant = next(cat for cat in PRIORITY if counts[cat])
                interesting = INTERESTING
            if dominant not in interesting and not include_uninteresting:
                continue
            first_seen = min(r["first_seen"] for r in rows)
            baseline = baselines.get(pid)
            abs_path = str(Path(prefix.prefix_path) / anchor)
            candidates.append(CandidateFolder(
                prefix_id=pid,
                proton_id=prefix.proton_id,
                game_name=prefix.display_name,
                relative_path=anchor,
                absolute_path=abs_path,
                category=dominant,
                confidence=best_conf[dominant],
                file_count=len(rows),
                total_size=sum(r["file_size"] for r in rows),
                last_modified=max(r["modified_time"] for r in rows),
                first_seen=first_seen,
                is_new=baseline is not None and first_seen > baseline,
                reasons=[reasons[c] for c in PRIORITY if c in reasons],
                category_counts={c.value: n for c, n in counts.items()},
                marked_as=marked.get(abs_path),
                location_kind=prefix.kind,
            ))
        candidates.sort(key=lambda c: (not c.is_new, -c.confidence, -c.last_modified))
        return candidates

    def mark_folder(self, prefix_id: int, folder_path: str, category: str, label: str | None = None) -> SaveLocation:
        if category not in USER_CATEGORIES:
            raise ValueError(f"Invalid category {category!r}")
        prefix = self.db.get_prefix(prefix_id)
        if prefix is None:
            raise ValueError("Unknown prefix")
        folder = Path(folder_path)
        if not folder.is_dir():
            raise FileNotFoundError(f"Folder does not exist: {folder}")
        if not is_within(folder, prefix.prefix_path):
            raise ValueError("Folder is not inside the selected Proton prefix")
        loc = self.db.add_save_location(prefix_id, str(folder), category, label or folder.name)
        log.info("Marked %s as %s (prefix %s)", folder, category, prefix.proton_id)
        return loc

    def unmark(self, location_id: int) -> None:
        """Forget a save location. Never touches files on disk."""
        self.db.delete_save_location(location_id)
        log.info("Unmarked save location %s", location_id)

    def locations(self) -> list[SaveLocation]:
        return self.db.list_save_locations()
