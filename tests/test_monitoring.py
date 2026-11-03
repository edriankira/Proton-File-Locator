import os
import threading
import time

from core.process_monitor import ProcessMonitor, RunningGame
from managers.scan_manager import ScanManager
from monitoring import monitor_service
from monitoring.filesystem_watcher import FilesystemWatcher
from monitoring.monitor_service import MonitorService
from tests.conftest import STEAMUSER, write


def wait_for(cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_watcher_debounces_changes(steam):
    prefix = steam / "steamapps/compatdata/123456"
    calls = []
    watcher = FilesystemWatcher(lambda pid, paths: calls.append((pid, paths)), debounce_seconds=0.5)
    watcher.start()
    try:
        assert watcher.watch(1, str(prefix))
        for i in range(5):
            write(prefix / STEAMUSER / f"AppData/Local/G/save{i}.sav", b"x")
        assert wait_for(lambda: calls)
        time.sleep(1.5)
        assert len(calls) == 1  # five writes, one callback
        pid, paths = calls[0]
        assert pid == 1 and any(p.endswith("save4.sav") for p in paths)
    finally:
        watcher.stop()


def test_process_monitor_start_stop():
    state = {}
    started, stopped = [], []
    pm = ProcessMonitor(started.append, stopped.append, finder=lambda: dict(state))
    pm.poll_once()
    state["/p"] = RunningGame("/p", "1", {10})
    pm.poll_once()
    pm.poll_once()
    assert [g.prefix_path for g in started] == ["/p"] and not stopped
    assert pm.is_running("/p")
    state.clear()
    pm.poll_once()
    assert [g.prefix_path for g in stopped] == ["/p"]


def test_game_session_reports_new_files(db, settings, steam, monkeypatch):
    monkeypatch.setattr(monitor_service, "GAME_EXIT_SETTLE_SECONDS", 0)
    scans = ScanManager(db, settings)
    prefix = {p.proton_id: p for p in scans.refresh_prefixes()}["123456"]
    scans.scan_prefix(prefix.id)  # baseline

    sessions = []
    done = threading.Event()
    svc = MonitorService(scans, on_session_finished=lambda r: (sessions.append(r), done.set()))
    game = RunningGame(os.path.realpath(prefix.prefix_path), "123456", {42}, {"Game.exe"})

    svc._game_started(game)
    write(steam / "steamapps/compatdata/123456" / STEAMUSER / "AppData/Local/NewGame/Saves/slot1.sav", b"s")
    svc._game_stopped(game)

    assert done.is_set()
    changes = sessions[0].changes
    assert any(p.endswith("slot1.sav") for p in changes.new_files)
    assert f"{STEAMUSER}/AppData/Local/NewGame" in changes.top_level_new_dirs()
    # Nothing is linked or backed up automatically.
    assert db.list_symlinks() == [] and db.list_backups() == []


def test_unknown_prefix_is_ignored(db, settings, steam, tmp_path):
    scans = ScanManager(db, settings)
    scans.refresh_prefixes()
    started = []
    svc = MonitorService(scans, on_game_started=lambda p, g: started.append(p))
    svc._game_started(RunningGame(str(tmp_path / "not-a-prefix"), None, {1}))
    assert started == []
