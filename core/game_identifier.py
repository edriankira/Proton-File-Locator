"""Offline game-name lookup for Proton IDs.

Steam games: ``steamapps/appmanifest_<id>.acf``.
Non-Steam shortcuts: ``userdata/<user>/config/shortcuts.vdf`` (binary VDF);
their compatdata folder is named after the unsigned 32-bit shortcut appid.

Besides the name, each source tells us where the game is installed, which
helps tell apart shortcuts that are all called "Game.exe".

Unknown IDs simply stay unnamed; the user can rename them.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

from core.proton_detector import find_steam_roots
from core.vdf import parse_binary_vdf, parse_text_vdf
from utils.logger import get_logger

log = get_logger("game_identifier")

# Folder names that say nothing about which game it is; we step up past them.
_GENERIC_DIRS = re.compile(
    r"^(bin|bin32|bin64|binaries|win32|win64|x86|x64|x86_64|game|games|build|builds|data|app|release|"
    r"windows|windowsnoeditor|shipping|rj\d+|v?\d+([._]\d+)*)$",
    re.IGNORECASE,
)


class GameIdentifier:
    def __init__(self) -> None:
        self.steam_names: dict[str, str] = {}
        self.shortcut_names: dict[str, str] = {}
        self.install_dirs: dict[str, str] = {}

    def load(self, library_dirs: list[Path], extra_roots: list[str] | None = None) -> None:
        for lib in library_dirs:
            for appid, name, folder in _manifest_entries(lib):
                self.steam_names[appid] = name
                if folder:
                    self.install_dirs[appid] = folder
        for root in find_steam_roots(extra_roots):
            for shortcuts in (root / "userdata").glob("*/config/shortcuts.vdf"):
                for appid, name, folder in _shortcut_entries(shortcuts):
                    self.shortcut_names[appid] = name
                    if folder:
                        self.install_dirs[appid] = folder

    def identify(self, proton_id: str) -> tuple[str | None, str | None]:
        """Return (name, source) where source is 'steam', 'shortcut' or None."""
        if proton_id in self.steam_names:
            return self.steam_names[proton_id], "steam"
        if proton_id in self.shortcut_names:
            return self.shortcut_names[proton_id], "shortcut"
        return None, None

    def install_dir(self, proton_id: str) -> str | None:
        return self.install_dirs.get(proton_id)


def game_folder_from_exe(exe: str) -> str | None:
    """The folder that identifies a game, given its executable path.

    Usually the exe's parent; generic names like ``bin`` or ``Win64`` are skipped.
    System launchers (``/usr/bin/flatpak`` etc.) have no meaningful folder.
    """
    exe = exe.strip().strip('"')
    if not exe.startswith("/") or exe.startswith(("/usr/", "/bin/", "/opt/", "/app/")):
        return None
    folder = Path(exe).parent
    while _GENERIC_DIRS.match(folder.name) and folder.parent != folder and folder.parent != Path.home():
        folder = folder.parent
    return str(folder)


def _manifest_entries(steamapps: Path) -> Iterator[tuple[str, str, str | None]]:
    for acf in steamapps.glob("appmanifest_*.acf"):
        try:
            state = parse_text_vdf(acf.read_text(encoding="utf-8", errors="replace")).get("AppState", {})
        except OSError:
            continue
        appid, name, installdir = state.get("appid"), state.get("name"), state.get("installdir")
        if appid and name:
            folder = str(steamapps / "common" / installdir) if installdir else None
            yield str(appid), name, folder


def _shortcut_entries(path: Path) -> Iterator[tuple[str, str, str | None]]:
    try:
        data = parse_binary_vdf(path.read_bytes())
    except (OSError, ValueError, IndexError) as exc:
        log.warning("Cannot parse %s: %s", path, exc)
        return
    for entry in (data.get("shortcuts") or {}).values():
        if not isinstance(entry, dict):
            continue
        appid = entry.get("appid", entry.get("AppId"))
        name = entry.get("AppName", entry.get("appname"))
        exe = entry.get("Exe", entry.get("exe")) or ""
        if isinstance(appid, int) and name:
            yield str(appid & 0xFFFFFFFF), name, game_folder_from_exe(exe) if isinstance(exe, str) else None


def read_app_manifests(steamapps: Path) -> dict[str, str]:
    return {appid: name for appid, name, _ in _manifest_entries(steamapps)}


def read_shortcuts(path: Path) -> dict[str, str]:
    return {appid: name for appid, name, _ in _shortcut_entries(path)}
