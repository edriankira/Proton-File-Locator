from pathlib import Path

import pytest

from managers.backup_manager import MANIFEST_NAME, BackupError, BackupManager
from managers.save_manager import SaveManager
from managers.scan_manager import ScanManager
from tests.conftest import STEAMUSER, write


@pytest.fixture
def location(db, settings, steam):
    scans = ScanManager(db, settings)
    p = {x.proton_id: x for x in scans.refresh_prefixes()}["123456"]
    folder = steam / "steamapps/compatdata/123456" / STEAMUSER / "AppData/Local/MyGame/SaveData"
    write(folder / "save01.dat", b"v1")
    write(folder / "sub/profile.dat", b"profile")
    return SaveManager(db, settings).mark_folder(p.id, str(folder), "save", "SaveData")


def test_create_and_validate(db, settings, location, tmp_path):
    mgr = BackupManager(db, settings)
    b = mgr.create_backup(location.id)
    path = Path(b.backup_path)
    assert path.is_relative_to(tmp_path / "backups" / "Test Game" / "SaveData")
    assert path.name.startswith("backup_")
    assert (path / "save01.dat").read_bytes() == b"v1"
    assert (path / MANIFEST_NAME).is_file()
    assert b.file_count == 2 and b.backup_size == len(b"v1") + len(b"profile")
    assert b.status == "ok"
    assert mgr.validate_backup(b.id) == []
    assert not list(path.parent.glob(".partial_*"))

    (path / "save01.dat").write_bytes(b"corrupted!")
    assert mgr.validate_backup(b.id)
    assert db.get_backup(b.id).status == "invalid"


def test_restore_creates_safety_backup(db, settings, location):
    mgr = BackupManager(db, settings)
    b = mgr.create_backup(location.id)
    src = Path(location.folder_path)
    (src / "save01.dat").write_bytes(b"v2")
    write(src / "new_after_backup.dat", b"n")

    with pytest.raises(BackupError):
        mgr.restore_backup(b.id, confirmed=False)
    assert (src / "save01.dat").read_bytes() == b"v2"

    result = mgr.restore_backup(b.id, confirmed=True)
    assert (src / "save01.dat").read_bytes() == b"v1"
    assert not (src / "new_after_backup.dat").exists()
    assert not (src / MANIFEST_NAME).exists()
    assert result.safety_backup is not None and result.safety_backup.kind == "pre_restore"
    safety = Path(result.safety_backup.backup_path)
    assert (safety / "save01.dat").read_bytes() == b"v2"
    assert (safety / "new_after_backup.dat").exists()
    # No leftover staging folders next to the save folder.
    assert not [p for p in src.parent.iterdir() if ".pfl_" in p.name]


def test_restore_refuses_invalid_backup(db, settings, location):
    mgr = BackupManager(db, settings)
    b = mgr.create_backup(location.id)
    (Path(b.backup_path) / "save01.dat").unlink()
    src = Path(location.folder_path)
    with pytest.raises(BackupError):
        mgr.restore_backup(b.id, confirmed=True)
    assert (src / "save01.dat").read_bytes() == b"v1"


def test_delete_requires_confirmation_and_manifest(db, settings, location):
    mgr = BackupManager(db, settings)
    b = mgr.create_backup(location.id)
    with pytest.raises(BackupError):
        mgr.delete_backup(b.id, confirmed=False)
    assert Path(b.backup_path).exists()
    (Path(b.backup_path) / MANIFEST_NAME).unlink()
    with pytest.raises(BackupError):
        mgr.delete_backup(b.id, confirmed=True)
    assert Path(b.backup_path).exists()


def test_delete(db, settings, location):
    mgr = BackupManager(db, settings)
    b = mgr.create_backup(location.id)
    mgr.delete_backup(b.id, confirmed=True)
    assert not Path(b.backup_path).exists()
    assert Path(location.folder_path, "save01.dat").exists()
    assert db.get_backup(b.id).status == "deleted"


def test_backup_root_inside_prefix_rejected(db, settings, location, steam):
    settings.backup_root = str(steam / "steamapps/compatdata/123456/backups")
    with pytest.raises(BackupError):
        BackupManager(db, settings).create_backup(location.id)


def test_backup_root_overlapping_source_rejected(db, settings, location):
    settings.backup_root = str(Path(location.folder_path) / "bk")
    with pytest.raises(BackupError):
        BackupManager(db, settings).create_backup(location.id)


def test_retention_candidates(db, settings, location):
    settings.backup_retention = 2
    mgr = BackupManager(db, settings)
    ids = [mgr.create_backup(location.id).id for _ in range(4)]
    cands = mgr.retention_candidates(location.id)
    assert [c.id for c in cands] == ids[:2]  # oldest two, nothing deleted yet
    assert all(Path(c.backup_path).exists() for c in cands)
