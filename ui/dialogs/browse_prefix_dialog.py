"""Read-only browser for a prefix's contents."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QDir
from PySide6.QtWidgets import (
    QDialog, QFileSystemModel, QHBoxLayout, QHeaderView, QPushButton, QTreeView, QWidget,
)

from core.prefix_scanner import STEAMUSER_REL
from ui.dialogs.base import dialog_layout
from ui.widgets import path_label


class BrowsePrefixDialog(QDialog):
    """Tree view of the prefix. ``selected_folder`` is set if the user picks
    "Manage selected folder…"."""

    def __init__(self, parent: QWidget | None, prefix_path: str, title: str, subtitle: str = ""):
        super().__init__(parent)
        self.setWindowTitle(f"Browse – {title}")
        self.resize(1000, 640)
        self.selected_folder: str | None = None

        root = Path(prefix_path) / STEAMUSER_REL
        if not root.is_dir():
            root = Path(prefix_path)

        self.model = QFileSystemModel(self)
        self.model.setReadOnly(True)  # no renames/drag-drop through the view
        self.model.setFilter(QDir.AllEntries | QDir.NoDotAndDotDot | QDir.Hidden)
        self.model.setRootPath(str(root))

        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setRootIndex(self.model.index(str(root)))
        self.tree.setSortingEnabled(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.selectionModel().selectionChanged.connect(self._update)

        self.path_label = path_label(str(root))

        self.manage = QPushButton("Manage selected folder…")
        self.manage.setProperty("kind", "primary")
        self.manage.setEnabled(False)
        self.manage.clicked.connect(self._choose)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)

        lay = dialog_layout(self, title, subtitle or "Read-only view. Select a folder and choose "
                                                     "“Manage selected folder…”.")
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.path_label)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.manage)
        row.addWidget(close)
        lay.addLayout(row)

    def _current(self) -> Path | None:
        idx = self.tree.currentIndex()
        return Path(self.model.filePath(idx)) if idx.isValid() else None

    def _update(self) -> None:
        p = self._current()
        self.path_label.setText(str(p) if p else "")
        self.manage.setEnabled(bool(p and p.is_dir()))

    def _choose(self) -> None:
        p = self._current()
        if p and p.is_dir():
            self.selected_folder = str(p)
            self.accept()
