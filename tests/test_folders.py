"""User-added folders: scanned and managed like Proton prefixes, with general file types."""

import pytest

from core.file_classifier import Category, FileClassifier
from managers.backup_manager import BackupManager
from managers.save_manager import SaveManager
from managers.scan_manager import ScanManager
from tests.conftest import write


@pytest.fixture
def docs(tmp_path):
    root = tmp_path / "Documents"
    write(root / "notes.txt", "hello")
    write(root / "Photos/2026/beach.jpg", b"\xff\xd8")
    write(root / "Photos/2026/sunset.png", b"\x89PNG")
    write(root / "Photos/2026/info.json", "{}")
    return root


def test_add_scan_and_detect_changes(db, settings, docs):
    scans = ScanManager(db, settings)
    loc = scans.add_folder(str(docs))
    assert loc.is_folder and loc.display_name == "Documents"
    assert scans.scan_prefix(loc.id).is_baseline

    write(docs / "Downloads/game.zip", b"PK")
    (docs / "notes.txt").write_text("changed!")
    (docs / "Photos/2026/sunset.png").unlink()
    report = scans.scan_prefix(loc.id)
    assert report.changes.new_files == ["Downloads/game.zip"]
    assert report.changes.new_dirs == ["Downloads"]
    assert report.changes.modified == ["notes.txt"]
    assert report.changes.deleted_files == ["Photos/2026/sunset.png"]


def test_general_candidates_use_majority_type(db, settings, docs):
    scans = ScanManager(db, settings)
    loc = scans.add_folder(str(docs))
    scans.scan_prefix(loc.id)
    cands = {c.display_path: c for c in SaveManager(db, settings).candidate_folders(loc.id)}
    # Two images beat one JSON file, unlike in Proton prefixes where config would win.
    assert cands["Photos/2026"].category == Category.IMAGE
    assert cands["Photos/2026"].suggested_user_category == "files"
    # Files at the root belong to the folder itself.
    assert cands["(top level)"].category == Category.DOCUMENT
    assert cands["(top level)"].absolute_path == str(docs)


def test_classifier_general_types_and_prefix_only_rules():
    c = FileClassifier()
    assert c.classify("Movies/clip.mkv").category == Category.VIDEO
    assert c.classify("Music/song.flac").category == Category.AUDIO
    assert c.classify("roms/game.iso").category == Category.ARCHIVE
    assert c.classify("tools/setup.exe").category == Category.EXECUTABLE
    # Wine/Windows rules must not hide ordinary folders outside a prefix.
    assert c.classify("Desktop/todo.txt").category == Category.DOCUMENT
    assert c.classify("pfx/drive_c/users/steamuser/Desktop/todo.txt").category == Category.SYSTEM
    # Game-save rules still help in arbitrary folders (e.g. a non-Steam game install).
    assert c.classify("MyGame/Saved/SaveGames/0.sav").category == Category.UNREAL
    assert c.anchor_folder("MyGame/Saved/SaveGames/0.sav") == "MyGame/Saved/SaveGames"


def test_own_backup_folder_is_skipped_and_allowed(db, settings, tmp_path):
    home = tmp_path / "home"
    write(home / "Games/MyGame/save1.sav", b"s")
    settings.backup_root = str(home / "ProtonSaveBackups")
    settings.symlink_root = str(home / "ProtonSaves")
    write(home / "ProtonSaveBackups/old/backup.bin", b"x")

    scans = ScanManager(db, settings)
    loc = scans.add_folder(str(home))
    report = scans.scan_prefix(loc.id)
    assert not any(p.startswith("ProtonSaveBackups") for p in report.changes.new_files)
    assert "ProtonSaveBackups" not in {r["relative_path"] for r in db.present_files(loc.id)}

    # A backup root inside a user folder is fine (only Proton prefixes are off-limits).
    managed = SaveManager(db, settings).mark_folder(loc.id, str(home / "Games/MyGame"), "save")
    backup = BackupManager(db, settings).create_backup(managed.id)
    assert (tmp_path / "home/ProtonSaveBackups").exists() and backup.status == "ok"


def test_add_folder_validation(db, settings, docs, tmp_path):
    scans = ScanManager(db, settings)
    with pytest.raises(ValueError):
        scans.add_folder("/proc")
    with pytest.raises(FileNotFoundError):
        scans.add_folder(str(tmp_path / "missing"))
    with pytest.raises(ValueError):
        scans.add_folder("relative/path")
    scans.add_folder(str(docs))
    with pytest.raises(ValueError):
        scans.add_folder(str(docs))  # duplicate


def test_folders_survive_prefix_refresh_and_removal_keeps_files(db, settings, docs):
    scans = ScanManager(db, settings)
    loc = scans.add_folder(str(docs))
    scans.scan_prefix(loc.id)
    proton = scans.refresh_prefixes()
    assert all(not p.is_folder for p in proton)
    assert db.get_prefix(loc.id).present == 1  # discovery must not hide user folders

    scans.remove_folder(loc.id)
    assert db.get_prefix(loc.id) is None
    assert (docs / "notes.txt").exists()
    with pytest.raises(ValueError):
        scans.remove_folder(proton[0].id)  # Proton prefixes cannot be removed


def test_watcher_watches_folder_root(db, settings, docs):
    from monitoring.filesystem_watcher import FilesystemWatcher
    calls = []
    w = FilesystemWatcher(lambda pid, paths: calls.append(paths), debounce_seconds=0.3)
    w.start()
    try:
        assert w.watch(7, str(docs), kind="folder")
        write(docs / "new.txt", "x")
        import time
        end = time.time() + 5
        while not calls and time.time() < end:
            time.sleep(0.05)
        assert calls and any(p.endswith("new.txt") for p in calls[0])
    finally:
        w.stop()
