import os
import struct

from core.file_classifier import Category, FileClassifier
from core.game_identifier import read_shortcuts
from core.prefix_scanner import PrefixScanner
from core.proton_detector import discover_prefixes, resolve_manual_dir
from managers.save_manager import SaveManager
from managers.scan_manager import ScanManager
from tests.conftest import STEAMUSER, write


def test_discovers_prefixes_from_library(steam):
    found = discover_prefixes([str(steam)])
    ids = sorted(p.proton_id for p in found)
    assert "123456" in ids and "3000000001" in ids


def test_manual_dir_variants(steam):
    compat = steam / "steamapps/compatdata"
    assert {p.proton_id for p in resolve_manual_dir(compat)} >= {"123456", "3000000001"}
    assert [p.proton_id for p in resolve_manual_dir(compat / "123456")] == ["123456"]
    assert [p.proton_id for p in resolve_manual_dir(compat / "123456" / "pfx")] == ["123456"]
    assert resolve_manual_dir(steam / "nope") == []


def test_scanner_records_files_and_dirs(steam):
    prefix = steam / "steamapps/compatdata/123456"
    result = PrefixScanner().scan(prefix)
    rel = f"{STEAMUSER}/AppData/Local/ExistingFolder/settings.ini"
    assert rel in result.entries
    assert not result.entries[rel].is_dir
    assert result.entries[f"{STEAMUSER}/AppData/Local/ExistingFolder"].is_dir


def test_scanner_survives_symlink_loops_and_does_not_escape(steam, tmp_path):
    prefix = steam / "steamapps/compatdata/123456"
    local = prefix / STEAMUSER / "AppData/Local"
    os.symlink(local, local / "loop")                      # loop back into itself
    outside = tmp_path / "outside"
    write(outside / "secret.txt")
    os.symlink(outside, local / "escape")                  # points outside the prefix
    os.symlink(tmp_path / "missing", local / "broken")     # broken link

    result = PrefixScanner().scan(prefix)
    assert result.entries[f"{STEAMUSER}/AppData/Local/loop"].is_symlink
    assert not any("secret.txt" in k for k in result.entries)
    assert f"{STEAMUSER}/AppData/Local/escape" in result.skipped_symlinks


def test_baseline_then_changes(db, settings, steam):
    scans = ScanManager(db, settings)
    prefixes = {p.proton_id: p for p in scans.refresh_prefixes()}
    p = prefixes["123456"]
    assert p.game_name == "Test Game"

    first = scans.scan_prefix(p.id)
    assert first.is_baseline

    user = steam / "steamapps/compatdata/123456" / STEAMUSER
    write(user / "AppData/Local/MyNewGame/SaveData/save01.dat", b"1")
    write(user / "AppData/Local/MyNewGame/SaveData/profile.dat", b"2")
    write(user / "AppData/Local/ExistingFolder/settings.ini", "a=22")

    second = scans.scan_prefix(p.id)
    assert not second.is_baseline
    assert f"{STEAMUSER}/AppData/Local/MyNewGame" in second.changes.top_level_new_dirs()
    assert sorted(os.path.basename(f) for f in second.changes.new_files) == ["profile.dat", "save01.dat"]
    assert second.changes.modified == [f"{STEAMUSER}/AppData/Local/ExistingFolder/settings.ini"]

    stored = db.scan_changes([second.scan_id])
    assert {c.change_type for c in stored} == {"new_dir", "new_file", "modified"}

    # Nothing changed -> empty change set.
    assert scans.scan_prefix(p.id).changes.is_empty

    # Candidate folders flag the new save folder.
    cands = SaveManager(db, settings).candidate_folders(p.id)
    new = [c for c in cands if c.is_new]
    assert new and new[0].display_path == "AppData/Local/MyNewGame/SaveData"
    assert new[0].category == Category.SAVE
    assert new[0].file_count == 2


def test_rename_detected(db, settings, steam):
    scans = ScanManager(db, settings)
    p = {x.proton_id: x for x in scans.refresh_prefixes()}["123456"]
    user = steam / "steamapps/compatdata/123456" / STEAMUSER
    f = write(user / "Saved Games/G/slot1.sav", b"data")
    scans.scan_prefix(p.id)
    f.rename(f.with_name("slot2.sav"))
    report = scans.scan_prefix(p.id)
    assert len(report.changes.renamed) == 1
    assert report.changes.renamed[0][1].endswith("slot2.sav")
    assert not report.changes.new_files and not report.changes.deleted_files


def test_classifier_rules():
    c = FileClassifier(["xyz"])
    u = STEAMUSER
    assert c.classify(f"{u}/AppData/Local/Game/Saved/SaveGames/0.sav").category == Category.UNREAL
    assert c.classify(f"{u}/AppData/Local/Game/Saved/Config/Windows/Game.ini").category == Category.CONFIG
    assert c.classify(f"{u}/AppData/LocalLow/Studio/Prod/data").category == Category.UNITY
    assert c.classify(f"{u}/AppData/LocalLow/Studio/Prod/Player.log").category == Category.LOG
    assert c.classify(f"{u}/AppData/Roaming/G/saves/slot1").category == Category.SAVE   # extensionless
    assert c.classify(f"{u}/AppData/Local/Microsoft/x.dat").category == Category.SYSTEM
    assert c.classify(f"{u}/AppData/Local/G/shadercache/a.bin").category == Category.CACHE
    assert c.classify(f"{u}/AppData/Local/G/thing.xyz").category == Category.SAVE
    assert c.classify(f"{u}/AppData/Local/G/opts.ini").category == Category.CONFIG
    assert c.classify(f"{u}/AppData/Local/G/world.sqlite").category == Category.DATABASE
    assert c.anchor_folder(f"{u}/AppData/Local/G/Saved/SaveGames/sub/0.sav") == f"{u}/AppData/Local/G/Saved/SaveGames"
    assert c.anchor_folder(f"{u}/AppData/LocalLow/Studio/Prod/a/b.json") == f"{u}/AppData/LocalLow/Studio/Prod"
    assert c.anchor_folder(f"{u}/Documents/My Games/Game/Saves/x.sav") == f"{u}/Documents/My Games/Game/Saves"
    assert c.anchor_folder(f"{u}/Saved Games/Game/x.sav") == f"{u}/Saved Games/Game"


def test_shortcuts_vdf(tmp_path):
    def s(t, k, v):
        return bytes([t]) + k.encode() + b"\0" + v
    entry = s(2, "appid", struct.pack("<i", -1294967295)) + s(1, "AppName", b"My Shortcut\0") + b"\x08"
    data = b"\x00shortcuts\x00" + b"\x000\x00" + entry + b"\x08\x08"
    p = write(tmp_path / "shortcuts.vdf", data)
    assert read_shortcuts(p) == {str(-1294967295 & 0xFFFFFFFF): "My Shortcut"}


def test_game_folder_from_exe():
    from core.game_identifier import game_folder_from_exe
    assert game_folder_from_exe('"/home/deck/Games/Cool Game v1.2/Game.exe"') == "/home/deck/Games/Cool Game v1.2"
    # Generic folders (build output, numbered IDs, bin/Win64) are skipped.
    assert game_folder_from_exe("/home/deck/Games/Cool Game/Binaries/Win64/cool.exe") == "/home/deck/Games/Cool Game"
    assert game_folder_from_exe("/home/deck/Games/Fever ver 1.0.3/RJ01248879/x.exe") == "/home/deck/Games/Fever ver 1.0.3"
    # System launchers say nothing about the game.
    assert game_folder_from_exe('"/usr/bin/flatpak"') is None
    assert game_folder_from_exe("") is None


def test_install_dir_stored(db, settings, steam):
    write(steam / "steamapps/appmanifest_123456.acf",
          '"AppState"\n{\n\t"appid"\t\t"123456"\n\t"name"\t\t"Test Game"\n\t"installdir"\t\t"TestGame"\n}\n')
    p = {x.proton_id: x for x in ScanManager(db, settings).refresh_prefixes()}["123456"]
    assert p.install_dir == str(steam / "steamapps/common/TestGame")
    assert p.install_folder_name == "TestGame"
    assert db.schema_version() >= 2
