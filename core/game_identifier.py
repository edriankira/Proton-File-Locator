"""Offline game-name lookup for Proton IDs.

Steam games: ``steamapps/appmanifest_<id>.acf``.
Non-Steam shortcuts: ``userdata/<user>/config/shortcuts.vdf`` (binary VDF);
their compatdata folder is named after the unsigned 32-bit shortcut appid.

Unknown IDs simply stay unnamed; the user can rename them.
"""

from __future__ import annotations

from pathlib import Path

from core.proton_detector import find_steam_roots
from core.vdf import parse_binary_vdf, parse_text_vdf
from utils.logger import get_logger

log = get_logger("game_identifier")


class GameIdentifier:
    def __init__(self) -> None:
        self.steam_names: dict[str, str] = {}
        self.shortcut_names: dict[str, str] = {}

    def load(self, library_dirs: list[Path], extra_roots: list[str] | None = None) -> None:
        for lib in library_dirs:
            self.steam_names.update(read_app_manifests(lib))
        for root in find_steam_roots(extra_roots):
            for shortcuts in (root / "userdata").glob("*/config/shortcuts.vdf"):
                self.shortcut_names.update(read_shortcuts(shortcuts))

    def identify(self, proton_id: str) -> tuple[str | None, str | None]:
        """Return (name, source) where source is 'steam', 'shortcut' or None."""
        if proton_id in self.steam_names:
            return self.steam_names[proton_id], "steam"
        if proton_id in self.shortcut_names:
            return self.shortcut_names[proton_id], "shortcut"
        return None, None


def read_app_manifests(steamapps: Path) -> dict[str, str]:
    names = {}
    for acf in steamapps.glob("appmanifest_*.acf"):
        try:
            state = parse_text_vdf(acf.read_text(encoding="utf-8", errors="replace")).get("AppState", {})
        except OSError:
            continue
        appid, name = state.get("appid"), state.get("name")
        if appid and name:
            names[str(appid)] = name
    return names


def read_shortcuts(path: Path) -> dict[str, str]:
    try:
        data = parse_binary_vdf(path.read_bytes())
    except (OSError, ValueError, IndexError) as exc:
        log.warning("Cannot parse %s: %s", path, exc)
        return {}
    names = {}
    for entry in (data.get("shortcuts") or {}).values():
        if not isinstance(entry, dict):
            continue
        appid = entry.get("appid", entry.get("AppId"))
        name = entry.get("AppName", entry.get("appname"))
        if isinstance(appid, int) and name:
            names[str(appid & 0xFFFFFFFF)] = name
    return names
