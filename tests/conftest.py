import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.settings import AppSettings  # noqa: E402
from database.database import Database  # noqa: E402

STEAMUSER = "pfx/drive_c/users/steamuser"


def write(path: Path, data: bytes | str = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode()
    path.write_bytes(data)
    return path


@pytest.fixture
def steam(tmp_path):
    """A fake Steam install with one library and two prefixes."""
    root = tmp_path / "Steam"
    steamapps = root / "steamapps"
    compat = steamapps / "compatdata"
    for pid in ("123456", "3000000001"):
        user = compat / pid / STEAMUSER
        for d in ("AppData/Local", "AppData/LocalLow", "AppData/Roaming", "Documents", "Saved Games"):
            (user / d).mkdir(parents=True)
    write(compat / "123456" / STEAMUSER / "AppData/Local/ExistingFolder/settings.ini", "a=1")
    write(steamapps / "appmanifest_123456.acf", '"AppState"\n{\n\t"appid"\t\t"123456"\n\t"name"\t\t"Test Game"\n}\n')
    write(steamapps / "libraryfolders.vdf", f'"libraryfolders"\n{{\n\t"0"\n\t{{\n\t\t"path"\t\t"{root}"\n\t}}\n}}\n')
    return root


@pytest.fixture
def db():
    d = Database(":memory:")
    yield d
    d.close()


@pytest.fixture
def settings(tmp_path, steam):
    return AppSettings(
        steam_roots=[str(steam)],
        symlink_root=str(tmp_path / "links"),
        backup_root=str(tmp_path / "backups"),
    )


@pytest.fixture(autouse=True)
def isolate_from_real_steam(monkeypatch):
    """Never let tests discover the real Steam install on this machine."""
    import core.proton_detector as pd
    monkeypatch.setattr(pd, "DEFAULT_STEAM_ROOTS", ())
