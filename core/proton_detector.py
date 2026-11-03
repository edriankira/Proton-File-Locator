"""Locate Steam installations, Steam libraries and Proton prefixes.

Nothing here is hardcoded to a single location: the default SteamOS path is
just the first candidate, and libraries are read from ``libraryfolders.vdf``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from core.vdf import parse_text_vdf
from utils.logger import get_logger

log = get_logger("proton_detector")

DEFAULT_STEAM_ROOTS = (
    "~/.local/share/Steam",
    "~/.steam/steam",
    "~/.steam/root",
    "~/.var/app/com.valvesoftware.Steam/.local/share/Steam",  # Flatpak Steam
)


@dataclass(frozen=True)
class DetectedPrefix:
    proton_id: str
    prefix_path: Path       # .../compatdata/<id>
    library_path: Path | None  # .../steamapps, if known

    @property
    def pfx(self) -> Path:
        return self.prefix_path / "pfx"


def _dedupe(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    out = []
    for p in paths:
        key = os.path.realpath(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def find_steam_roots(extra_roots: list[str] | None = None) -> list[Path]:
    """Return existing Steam root dirs (folders containing ``steamapps``)."""
    candidates = [Path(os.path.expanduser(p)) for p in DEFAULT_STEAM_ROOTS]
    candidates += [Path(os.path.expanduser(p)) for p in (extra_roots or [])]
    return _dedupe([p for p in candidates if (p / "steamapps").is_dir()])


def parse_library_folders(vdf_path: Path) -> list[Path]:
    """Read library paths from a ``libraryfolders.vdf`` file."""
    try:
        data = parse_text_vdf(vdf_path.read_text(encoding="utf-8", errors="replace"))
    except OSError as exc:
        log.warning("Cannot read %s: %s", vdf_path, exc)
        return []
    section = data.get("libraryfolders") or data.get("LibraryFolders") or {}
    libs = []
    for value in section.values():
        # New format: {"path": "..."}; old format: "1" -> "/path".
        path = value.get("path") if isinstance(value, dict) else value
        if isinstance(path, str) and path.startswith("/"):
            libs.append(Path(path))
    return libs


def find_library_dirs(extra_roots: list[str] | None = None) -> list[Path]:
    """Return every ``steamapps`` directory across all known Steam libraries."""
    dirs: list[Path] = []
    for root in find_steam_roots(extra_roots):
        dirs.append(root / "steamapps")
        vdf = root / "steamapps" / "libraryfolders.vdf"
        for lib in parse_library_folders(vdf) if vdf.is_file() else []:
            dirs.append(lib / "steamapps")
    # Extra roots may point directly at a library rather than a Steam install.
    for extra in extra_roots or []:
        p = Path(os.path.expanduser(extra))
        if p.name == "steamapps":
            dirs.append(p)
    return _dedupe([d for d in dirs if d.is_dir()])


def is_prefix_dir(path: Path) -> bool:
    return (path / "pfx").is_dir()


def prefixes_in_compatdata(compatdata: Path, library: Path | None) -> list[DetectedPrefix]:
    found = []
    try:
        entries = sorted(compatdata.iterdir())
    except OSError as exc:
        log.warning("Cannot list %s: %s", compatdata, exc)
        return found
    for entry in entries:
        if entry.is_dir() and not entry.is_symlink() and is_prefix_dir(entry):
            found.append(DetectedPrefix(entry.name, entry, library))
    return found


def resolve_manual_dir(path: Path) -> list[DetectedPrefix]:
    """Accept a compatdata folder, a single prefix folder, or a ``pfx`` folder."""
    path = Path(os.path.expanduser(str(path)))
    if not path.is_dir():
        return []
    if path.name == "pfx" and (path / "drive_c").is_dir():
        return [DetectedPrefix(path.parent.name, path.parent, None)]
    if is_prefix_dir(path):
        return [DetectedPrefix(path.name, path, None)]
    return prefixes_in_compatdata(path, None)


def discover_prefixes(
    extra_roots: list[str] | None = None, manual_dirs: list[str] | None = None
) -> list[DetectedPrefix]:
    prefixes: list[DetectedPrefix] = []
    for lib in find_library_dirs(extra_roots):
        compat = lib / "compatdata"
        if compat.is_dir():
            prefixes += prefixes_in_compatdata(compat, lib)
    for manual in manual_dirs or []:
        prefixes += resolve_manual_dir(Path(manual))

    seen: set[str] = set()
    unique = []
    for p in prefixes:
        key = os.path.realpath(p.prefix_path)
        if key not in seen:
            seen.add(key)
            unique.append(p)
    log.info("Discovered %d Proton prefixes", len(unique))
    return unique
