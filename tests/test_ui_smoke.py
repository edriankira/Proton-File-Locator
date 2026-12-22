"""Offscreen GUI smoke tests: pages build and the symlink dialog gates confirmation."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from managers.save_manager import SaveManager  # noqa: E402
from managers.scan_manager import ScanManager  # noqa: E402
from managers.symlink_manager import SymlinkManager  # noqa: E402
from tests.conftest import STEAMUSER, write  # noqa: E402


@pytest.fixture(scope="module")
def app():
    from ui.theme import apply_theme
    a = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    apply_theme(a, "dark")
    return a


@pytest.fixture
def location(db, settings, steam):
    scans = ScanManager(db, settings)
    p = {x.proton_id: x for x in scans.refresh_prefixes()}["123456"]
    scans.scan_prefix(p.id)
    folder = steam / "steamapps/compatdata/123456" / STEAMUSER / "AppData/Local/MyGame/SaveData"
    write(folder / "save01.dat", b"x")
    scans.scan_prefix(p.id)
    return SaveManager(db, settings).mark_folder(p.id, str(folder), "save", "SaveData")


def test_all_pages_render(app, db, settings, location, tmp_path):
    from ui.main_window import MainWindow
    w = MainWindow(db, settings, tmp_path / "log")
    try:
        for key in w.views:
            w.go(key)
            app.processEvents()
        assert w.views["saves"].table.proxy.rowCount() == 1
        w.views["detected"].tabs.setCurrentIndex(1)
        app.processEvents()
        assert w.views["detected"].cand_table.proxy.rowCount() >= 1
        assert w.minimumSizeHint().width() <= 1280  # fits the Steam Deck screen
    finally:
        w.close()
        w.ctx.pool.waitForDone(5000)


def test_symlink_dialog_gating(app, db, settings, location, tmp_path):
    from ui.dialogs.symlink_dialog import SymlinkConfirmDialog
    mgr = SymlinkManager(db, settings)

    dlg = SymlinkConfirmDialog(None, mgr, mgr.plan_for_location(location))
    assert dlg.ok.isEnabled()
    assert not (tmp_path / "links").exists()  # showing the dialog writes nothing

    # Existing real directory -> cannot confirm.
    (tmp_path / "taken").mkdir()
    dlg.dest.setText(str(tmp_path / "taken"))
    dlg._replan()
    assert not dlg.ok.isEnabled()

    # Existing symlink -> requires the explicit replace checkbox.
    os.symlink(tmp_path / "taken", tmp_path / "oldlink")
    dlg.dest.setText(str(tmp_path / "oldlink"))
    dlg._replan()
    assert not dlg.ok.isEnabled()
    dlg.replace.setChecked(True)
    assert dlg.ok.isEnabled() and dlg.replace_existing


def test_ctrl_d_clears_recent_changes_only_on_dashboard(app, db, settings, location, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from ui.main_window import MainWindow
    w = MainWindow(db, settings, tmp_path / "log")
    try:
        w.show()
        w.activateWindow()
        QTest.qWaitForWindowActive(w)
        recent = w.views["dashboard"].recent.proxy
        last_scan = db.last_scan_time()
        assert recent.rowCount() == 1

        w.go("settings")
        QTest.keyClick(w, Qt.Key_D, Qt.ControlModifier)
        assert db.latest_scan_ids()  # other pages ignore the shortcut

        w.go("dashboard")
        QTest.keyClick(w, Qt.Key_D, Qt.ControlModifier)
        assert recent.rowCount() == 0
        assert not db.query("SELECT 1 FROM scan_changes")
        assert db.last_scan_time() == last_scan
        assert not ScanManager(db, settings).scan_prefix(location.prefix_id).is_baseline
        assert os.path.exists(os.path.join(location.folder_path, "save01.dat"))
    finally:
        w.close()
        w.ctx.pool.waitForDone(5000)


def test_clear_button_asks_first(app, db, settings, location, tmp_path, monkeypatch):
    from ui import dashboard
    from ui.main_window import MainWindow
    w = MainWindow(db, settings, tmp_path / "log")
    try:
        view = w.views["dashboard"]
        assert view.clear_btn.isEnabled()
        monkeypatch.setattr(dashboard, "confirm", lambda *a, **k: False)
        view.clear_btn.click()
        assert view.recent.proxy.rowCount() == 1
        monkeypatch.setattr(dashboard, "confirm", lambda *a, **k: True)
        view.clear_btn.click()
        assert view.recent.proxy.rowCount() == 0
        assert not view.clear_btn.isEnabled()
    finally:
        w.close()
        w.ctx.pool.waitForDone(5000)
