import os
from pathlib import Path

import pytest

from managers.save_manager import SaveManager
from managers.scan_manager import ScanManager
from managers.symlink_manager import SymlinkError, SymlinkManager
from tests.conftest import STEAMUSER, write


@pytest.fixture
def location(db, settings, steam):
    scans = ScanManager(db, settings)
    p = {x.proton_id: x for x in scans.refresh_prefixes()}["123456"]
    folder = steam / "steamapps/compatdata/123456" / STEAMUSER / "AppData/Local/MyGame/SaveData"
    write(folder / "save01.dat", b"precious")
    return SaveManager(db, settings).mark_folder(p.id, str(folder), "save", "SaveData")


def test_requires_confirmation(db, settings, location):
    mgr = SymlinkManager(db, settings)
    plan = mgr.plan_for_location(location)
    with pytest.raises(SymlinkError):
        mgr.execute(plan, confirmed=False)
    assert not plan.destination.exists() and not plan.destination.is_symlink()


def test_create_validate_remove(db, settings, location):
    mgr = SymlinkManager(db, settings)
    plan = mgr.plan_for_location(location)
    assert plan.can_execute and plan.parents_to_create  # links/Test Game must be created
    assert plan.game_name == "Test Game" and plan.proton_id == "123456"
    link = mgr.execute(plan, confirmed=True)
    dest = Path(link.destination_path)
    assert dest.is_symlink()
    assert (dest / "save01.dat").read_bytes() == b"precious"
    assert mgr.validate(link.id) == "ok"

    # Planning again reports it's already linked.
    assert mgr.plan_for_location(location).already_linked

    mgr.remove(link.id, confirmed=True)
    assert not dest.is_symlink()
    assert (Path(location.folder_path) / "save01.dat").read_bytes() == b"precious"


def test_never_overwrites_existing_dir_or_file(db, settings, location, tmp_path):
    mgr = SymlinkManager(db, settings)
    dest_dir = tmp_path / "existing_dir"
    write(dest_dir / "keep.txt", b"keep")
    plan = mgr.plan_for_location(location, dest_dir)
    assert not plan.can_execute and plan.errors
    with pytest.raises(SymlinkError):
        mgr.execute(plan, confirmed=True)
    assert (dest_dir / "keep.txt").read_bytes() == b"keep"

    dest_file = write(tmp_path / "existing_file", b"keep")
    with pytest.raises(SymlinkError):
        mgr.execute(mgr.plan_for_location(location, dest_file), confirmed=True)
    assert dest_file.read_bytes() == b"keep"


def test_existing_symlink_needs_approval(db, settings, location, tmp_path):
    mgr = SymlinkManager(db, settings)
    other = tmp_path / "other"
    other.mkdir()
    dest = tmp_path / "dest"
    os.symlink(other, dest)
    plan = mgr.plan_for_location(location, dest)
    assert plan.existing_symlink and plan.can_execute
    with pytest.raises(SymlinkError):
        mgr.execute(plan, confirmed=True)
    assert os.readlink(dest) == str(other)
    mgr.execute(plan, confirmed=True, replace_existing_symlink=True)
    assert os.path.realpath(dest) == os.path.realpath(location.folder_path)
    assert other.is_dir()  # old target untouched


def test_broken_link_detection_and_recreate(db, settings, location, tmp_path):
    mgr = SymlinkManager(db, settings)
    link = mgr.execute(mgr.plan_for_location(location), confirmed=True)
    os.unlink(link.destination_path)
    assert mgr.validate(link.id) == "missing"
    plan = mgr.plan_recreate(link.id)
    assert plan.can_execute
    mgr.execute(plan, confirmed=True)

    src = Path(location.folder_path)
    moved = src.with_name("moved")
    src.rename(moved)
    assert mgr.validate(link.id) == "broken"
    moved.rename(src)


def test_remove_refuses_real_directory(db, settings, location):
    mgr = SymlinkManager(db, settings)
    link = mgr.execute(mgr.plan_for_location(location), confirmed=True)
    dest = Path(link.destination_path)
    os.unlink(dest)
    write(dest / "user_file.txt", b"mine")
    assert mgr.validate(link.id) == "not_a_link"
    with pytest.raises(SymlinkError):
        mgr.remove(link.id, confirmed=True)
    assert (dest / "user_file.txt").exists()


def test_rejects_loops_and_destinations_in_prefix(db, settings, location, steam):
    mgr = SymlinkManager(db, settings)
    inside_source = Path(location.folder_path) / "link"
    assert mgr.plan_for_location(location, inside_source).errors
    in_prefix = steam / "steamapps/compatdata/123456" / STEAMUSER / "Documents/link"
    assert mgr.plan_for_location(location, in_prefix).errors
    assert mgr.plan_for_location(location, "relative/path").errors


def test_missing_source(db, settings, location, tmp_path):
    mgr = SymlinkManager(db, settings)
    plan = mgr.plan(tmp_path / "does-not-exist", tmp_path / "d")
    assert any("does not exist" in e for e in plan.errors)
