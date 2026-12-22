"""Settings page."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QMessageBox, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from core.proton_detector import find_library_dirs
from ui.context import AppContext
from ui.theme import apply_theme
from ui.widgets import button, button_row, card, page_header, path_label, section_title
from utils.path_validator import paths_overlap


class PathListEditor(QWidget):
    def __init__(self, hint: str, empty: str):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.list = QListWidget()
        self.list.setFixedHeight(92)
        self.list.setToolTip(empty)
        lay.addWidget(self.list)
        lay.addLayout(button_row(
            button("Add folder…", lambda: self._add(hint), icon_name="plus"),
            button("Remove", lambda: [self.list.takeItem(self.list.row(i)) for i in self.list.selectedItems()],
                   "ghost", "x"),
        ))

    def _add(self, hint: str) -> None:
        folder = QFileDialog.getExistingDirectory(self, hint, str(Path.home()))
        if folder and folder not in self.values():
            self.list.addItem(folder)

    def values(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]

    def set_values(self, values: list[str]) -> None:
        self.list.clear()
        self.list.addItems(values)


def path_picker(edit: QLineEdit, title: str) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addWidget(edit, 1)

    def pick():
        folder = QFileDialog.getExistingDirectory(None, title, edit.text() or str(Path.home()))
        if folder:
            edit.setText(folder)

    row.addWidget(button("Browse…", pick, icon_name="folder"))
    return row


def spin(lo: int, hi: int, suffix: str = "") -> QSpinBox:
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setSuffix(suffix)
    s.setFixedWidth(200)
    # Qt ignores the stylesheet's left padding on spin boxes; inset the text to line up with other inputs.
    s.lineEdit().setTextMargins(9, 0, 0, 0)
    return s


def section(title: str, subtitle: str = "") -> tuple[QWidget, QFormLayout]:
    frame, lay = card()
    lay.setSpacing(10)
    lay.addWidget(section_title(title))
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("muted")
        s.setWordWrap(True)
        lay.addWidget(s)
    form = QFormLayout()
    form.setLabelAlignment(Qt.AlignLeft)
    form.setHorizontalSpacing(18)
    form.setVerticalSpacing(12)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    lay.addLayout(form)
    return frame, form


class SettingsView(QWidget):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)
        outer.addWidget(page_header(
            "Settings", "Where to look for games, where links and backups go, and how scanning works.",
            [button("Revert", self.refresh, "ghost", "restore"),
             button("Save settings", self.save, "primary", "check")],
        ))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(14)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        frame, f = section("Steam libraries", "Libraries are read from Steam automatically. "
                                              "Add folders only if a game lives somewhere unusual.")
        self.detected = path_label()
        f.addRow("Detected", self.detected)
        self.steam_roots = PathListEditor("Choose a Steam folder (containing steamapps) or a steamapps folder",
                                          "Extra Steam folders")
        f.addRow("Extra Steam folders", self.steam_roots)
        self.manual_dirs = PathListEditor("Choose a compatdata folder, a prefix folder, or a pfx folder",
                                          "Extra prefix folders")
        f.addRow("Extra prefix folders", self.manual_dirs)
        lay.addWidget(frame)

        frame, f = section("Links and backups", "Kept in separate folders so a backup can never end up "
                                                "inside a game prefix through a symlink.")
        self.symlink_root = QLineEdit()
        f.addRow("Symlink folder", path_picker(self.symlink_root, "Symlink folder"))
        self.backup_root = QLineEdit()
        f.addRow("Backup folder", path_picker(self.backup_root, "Backup folder"))
        self.retention = spin(0, 1000, " backups")
        self.retention.setSpecialValueText("Keep all")
        f.addRow("Keep per folder", self.retention)
        lay.addWidget(frame)

        frame, f = section("Scanning")
        self.scope = QComboBox()
        self.scope.addItem("User folders only (recommended)", "user")
        self.scope.addItem("All of drive_c except Windows (slower)", "drive_c")
        f.addRow("Scope", self.scope)
        self.follow = QCheckBox("Follow symlinks that stay inside the prefix")
        f.addRow("", self.follow)
        hr = QHBoxLayout()
        hr.setSpacing(12)
        self.hash = QCheckBox("SHA-256 for new and changed files, up to")
        self.hash_max = spin(1, 4096, " MB")
        hr.addWidget(self.hash)
        hr.addWidget(self.hash_max)
        hr.addStretch(1)
        f.addRow("Hashing", hr)
        self.extra_exts = QLineEdit()
        self.extra_exts.setPlaceholderText(".slot, .prof")
        f.addRow("Extra save extensions", self.extra_exts)
        self.ignore = QLineEdit()
        self.ignore.setPlaceholderText("*.tmp, */ShaderCache/*")
        f.addRow("Ignore patterns", self.ignore)
        lay.addWidget(frame)

        frame, f = section("Monitoring", "Monitoring only scans and reports. It never links or copies anything.")
        self.auto = QCheckBox("Watch prefixes marked “Watch” in the Proton Library")
        f.addRow("Folder changes", self.auto)
        self.debounce = spin(1, 300, " s")
        f.addRow("Wait for quiet", self.debounce)
        self.reconcile = spin(1, 1440, " min")
        f.addRow("Full rescan every", self.reconcile)
        self.process = QCheckBox("Report new files when a game closes")
        f.addRow("Game sessions", self.process)
        self.poll = spin(1, 120, " s")
        f.addRow("Check for games every", self.poll)
        lay.addWidget(frame)

        frame, f = section("Appearance")
        self.theme = QComboBox()
        for label, value in (("Dark", "dark"), ("Light", "light"), ("Follow system", "system")):
            self.theme.addItem(label, value)
        f.addRow("Theme", self.theme)
        lay.addWidget(frame)

        frame, f = section("About")
        self.paths = path_label()
        f.addRow("Data", self.paths)
        lay.addWidget(frame)
        lay.addStretch(1)

    def refresh(self) -> None:
        s = self.ctx.settings
        libs = find_library_dirs(s.steam_roots)
        self.detected.setText("\n".join(str(lib) for lib in libs) or "None found — add your Steam folder below.")
        self.steam_roots.set_values(s.steam_roots)
        self.manual_dirs.set_values(s.manual_prefix_dirs)
        self.symlink_root.setText(s.symlink_root)
        self.backup_root.setText(s.backup_root)
        self.retention.setValue(s.backup_retention)
        self.scope.setCurrentIndex(max(self.scope.findData(s.scan_scope), 0))
        self.follow.setChecked(s.follow_internal_symlinks)
        self.hash.setChecked(s.hash_changed_files)
        self.hash_max.setValue(s.hash_max_mb)
        self.extra_exts.setText(", ".join(s.extra_save_extensions))
        self.ignore.setText(", ".join(s.ignore_patterns))
        self.auto.setChecked(s.auto_monitor)
        self.debounce.setValue(s.debounce_seconds)
        self.reconcile.setValue(s.reconcile_minutes)
        self.process.setChecked(s.process_monitor)
        self.poll.setValue(s.process_poll_seconds)
        self.theme.setCurrentIndex(max(self.theme.findData(s.theme), 0))
        self.paths.setText(f"Database: {self.ctx.db.path}\nLog: {getattr(self.ctx, 'log_file', '')}")

    def save(self) -> None:
        symlink_root = self.symlink_root.text().strip()
        backup_root = self.backup_root.text().strip()
        if not symlink_root or not backup_root:
            QMessageBox.warning(self, "Missing folder", "Symlink and backup folders are required.")
            return
        if paths_overlap(Path(symlink_root).expanduser(), Path(backup_root).expanduser()):
            QMessageBox.warning(
                self, "Folders overlap",
                "The backup folder must not contain (or be inside) the symlink folder: a backup written "
                "through a symlink would end up inside the game's prefix.",
            )
            return

        s = self.ctx.settings
        roots_changed = (self.steam_roots.values() != s.steam_roots or self.manual_dirs.values() != s.manual_prefix_dirs)
        theme_changed = self.theme.currentData() != s.theme
        scope_changed = self.scope.currentData() != s.scan_scope
        s.steam_roots = self.steam_roots.values()
        s.manual_prefix_dirs = self.manual_dirs.values()
        s.symlink_root = symlink_root
        s.backup_root = backup_root
        s.backup_retention = self.retention.value()
        s.scan_scope = self.scope.currentData()
        s.follow_internal_symlinks = self.follow.isChecked()
        s.hash_changed_files = self.hash.isChecked()
        s.hash_max_mb = self.hash_max.value()
        s.extra_save_extensions = [e.strip() for e in self.extra_exts.text().split(",") if e.strip()]
        s.ignore_patterns = [p.strip() for p in self.ignore.text().split(",") if p.strip()]
        s.auto_monitor = self.auto.isChecked()
        s.debounce_seconds = self.debounce.value()
        s.reconcile_minutes = self.reconcile.value()
        s.process_monitor = self.process.isChecked()
        s.process_poll_seconds = self.poll.value()
        s.theme = self.theme.currentData()
        self.ctx.save_settings()

        self.ctx.monitor.apply_settings()
        if theme_changed:
            apply_theme(QApplication.instance(), s.theme)
            self.ctx.theme_changed.emit()
        if roots_changed:
            self.ctx.run("Discovering Proton prefixes", self.ctx.scans.refresh_prefixes)
        self.ctx.notify.emit(
            "Settings saved" + (" · the next scan will report newly in-scope files as new" if scope_changed else ""),
            "success",
        )
        self.ctx.data_changed.emit()
