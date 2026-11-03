"""Heuristic classification of files found in a Proton prefix.

Classification looks at the folder structure first and the extension second,
because many games use extensionless or custom-format save files. Results are
suggestions with a confidence score; nothing is treated as a save until the
user confirms it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import PurePosixPath


class Category(str, Enum):
    SAVE = "save"
    CONFIG = "config"
    DATABASE = "database"
    UNITY = "unity"
    UNREAL = "unreal"
    PROFILE = "profile"
    LOG = "log"
    CACHE = "cache"
    SYSTEM = "system"
    UNKNOWN = "unknown"


# Categories that make a folder worth suggesting to the user.
INTERESTING = {Category.SAVE, Category.CONFIG, Category.DATABASE, Category.UNITY, Category.UNREAL, Category.PROFILE}
# When a folder mixes categories, the earliest one in this list wins.
PRIORITY = [Category.SAVE, Category.UNREAL, Category.UNITY, Category.PROFILE, Category.DATABASE,
            Category.CONFIG, Category.UNKNOWN, Category.LOG, Category.CACHE, Category.SYSTEM]

USER_PREFIX = ("pfx", "drive_c", "users", "steamuser")

SAVE_EXTS = {".sav", ".save", ".savegame", ".sv", ".sl2", ".es3", ".savedata", ".rpgsave", ".gamesave"}
AMBIGUOUS_SAVE_EXTS = {".dat", ".bin", ".bak"}
CONFIG_EXTS = {".ini", ".cfg", ".conf", ".config", ".json", ".xml", ".yaml", ".yml", ".toml", ".vdf", ".properties"}
DB_EXTS = {".db", ".sqlite", ".sqlite3", ".db3", ".ldb", ".mdb"}
LOG_EXTS = {".log", ".dmp", ".mdmp"}
CACHE_EXTS = {".tmp", ".cache", ".temp"}

SAVE_DIRS = {"save", "saves", "savegame", "savegames", "savedata", "save data", "savefiles",
             "saved games", "gamesaves", "game saves", "userdata", "slots"}
PROFILE_DIRS = {"profile", "profiles", "player", "players", "account", "accounts", "characters"}
CONFIG_DIRS = {"config", "configs", "settings", "preferences", "options"}
LOG_DIRS = {"logs", "log", "crashes", "crashreports", "crashdumps", "crash reports"}
CACHE_DIRS = {"cache", "caches", "shadercache", "gpucache", "code cache", "webcache", "d3dscache",
              "dxcache", "pipelinecache", "htmlcache", "cef", "temp", "tmp", "nvidia", "shader cache",
              "dxvk", "vkd3d-proton", "mesa_shader_cache", "gl_cache", "vulkan"}
# Paths (relative to steamuser, lowercase) that are Wine/Windows plumbing.
SYSTEM_PATHS = {("appdata", "local", "microsoft"), ("appdata", "roaming", "microsoft"),
                ("appdata", "locallow", "microsoft"), ("appdata", "local", "temp"),
                ("appdata", "local", "crashdumps"), ("appdata", "roaming", "wine"),
                ("appdata", "local", "openal"), ("appdata", "local", "steam"),
                ("appdata", "locallow", "unity"), ("appdata", "roaming", "openal"),
                ("temp",), ("desktop",), ("start menu",), ("favorites",), ("links",),
                ("contacts",), ("searches",), ("cookies",)}


@dataclass(frozen=True)
class Classification:
    category: Category
    confidence: int  # 0-100
    reason: str


def user_relative(relative_path: str) -> str:
    """Strip ``pfx/drive_c/users/steamuser/`` for display and matching."""
    parts = PurePosixPath(relative_path).parts
    if parts[:4] == USER_PREFIX:
        return "/".join(parts[4:])
    if parts[:2] == ("pfx", "drive_c"):
        return "C:/" + "/".join(parts[2:])
    return relative_path


def _ext(name: str) -> str:
    dot = name.rfind(".")
    return name[dot:].lower() if dot > 0 else ""


class FileClassifier:
    def __init__(self, extra_save_extensions: list[str] | None = None):
        self.extra_save_exts = {
            (e if e.startswith(".") else f".{e}").lower() for e in (extra_save_extensions or []) if e.strip()
        }

    def classify(self, relative_path: str, is_dir: bool = False) -> Classification:
        parts = PurePosixPath(user_relative(relative_path)).parts
        lower = [p.lower() for p in parts]
        dirs = lower if is_dir else lower[:-1]
        name = lower[-1] if lower else ""
        ext = "" if is_dir else _ext(name)

        for sys_path in SYSTEM_PATHS:
            if tuple(lower[: len(sys_path)]) == sys_path:
                return Classification(Category.SYSTEM, 80, "Wine/Windows system folder")
        if lower[:1] == ["c:"] and len(lower) > 1 and lower[1] in {"windows", "programdata", "users"}:
            return Classification(Category.SYSTEM, 60, "Windows system folder")

        if ext in self.extra_save_exts:
            return Classification(Category.SAVE, 90, f"user-defined save extension {ext}")
        if any(d in CACHE_DIRS for d in dirs) or ext in CACHE_EXTS:
            return Classification(Category.CACHE, 70, "cache/temporary location")
        if ext in LOG_EXTS or any(d in LOG_DIRS for d in dirs):
            return Classification(Category.LOG, 75, "log or crash dump")

        # Unreal Engine: <Game>/Saved/SaveGames and <Game>/Saved/Config
        for i, d in enumerate(dirs[:-1]):
            if d == "saved" and dirs[i + 1] == "savegames":
                return Classification(Category.UNREAL, 95, "Unreal Engine Saved/SaveGames")
            if d == "saved" and dirs[i + 1] == "config":
                return Classification(Category.CONFIG, 85, "Unreal Engine Saved/Config")

        in_save_dir = any(d in SAVE_DIRS for d in dirs)
        if ext in SAVE_EXTS:
            return Classification(Category.SAVE, 90, f"save file extension {ext}")
        if in_save_dir:
            if ext in CONFIG_EXTS:
                return Classification(Category.SAVE, 75, "data file inside a save folder")
            return Classification(Category.SAVE, 80 if not ext else 70, "file inside a save folder")

        if any(d in PROFILE_DIRS for d in dirs):
            return Classification(Category.PROFILE, 60, "inside a profile folder")

        # Unity: AppData/LocalLow/<Company>/<Product>/...
        if len(lower) >= 4 and lower[0] == "appdata" and lower[1] == "locallow":
            if ext in CONFIG_EXTS and name not in {"prefs"}:
                return Classification(Category.UNITY, 65, "Unity persistent data (config-like)")
            return Classification(Category.UNITY, 70, "Unity persistent data folder")

        if ext in DB_EXTS:
            return Classification(Category.DATABASE, 70, f"database file {ext}")
        if ext in CONFIG_EXTS or any(d in CONFIG_DIRS for d in dirs):
            return Classification(Category.CONFIG, 65, "configuration file")
        if ext in AMBIGUOUS_SAVE_EXTS:
            return Classification(Category.SAVE, 45, f"possible save data ({ext})")
        if lower[:2] in (["documents", "my games"],) or lower[:1] == ["saved games"]:
            return Classification(Category.SAVE, 55, "inside Documents/My Games or Saved Games")
        return Classification(Category.UNKNOWN, 0, "no matching rule")

    def anchor_folder(self, relative_path: str) -> str:
        """The folder a user would most likely want to manage for this file.

        Returned relative to the prefix dir (same form as ``relative_path``).
        """
        full = PurePosixPath(relative_path).parts
        user_parts = PurePosixPath(user_relative(relative_path)).parts
        offset = len(full) - len(user_parts) if full[:4] == USER_PREFIX else None
        dirs = full[:-1]

        def cut(n_user_parts: int) -> str:
            return "/".join(full[: offset + n_user_parts])

        if offset is not None:
            lower = [p.lower() for p in user_parts[:-1]]
            for i, d in enumerate(lower[:-1]):
                if d == "saved" and lower[i + 1] in {"savegames", "config"}:
                    return cut(i + 2)
            for i, d in enumerate(lower):
                if d in SAVE_DIRS and not (i == 0 and d == "saved games"):
                    return cut(i + 1)
            if len(lower) >= 4 and lower[:2] == ["appdata", "locallow"]:
                return cut(4)
            if len(lower) >= 3 and lower[:2] == ["documents", "my games"]:
                return cut(3)
            if len(lower) >= 2 and lower[0] == "saved games":
                return cut(2)
        return "/".join(dirs)
