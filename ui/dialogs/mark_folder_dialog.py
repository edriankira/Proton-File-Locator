"""Ask the user how to classify a folder they want to manage."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QRadioButton,
    QVBoxLayout, QWidget,
)

from managers.save_manager import USER_CATEGORIES

LABELS = {"save": "Game Save", "config": "Configuration", "profile": "Profile", "other": "Other"}


class MarkFolderDialog(QDialog):
    def __init__(self, parent: QWidget | None, folder: str, game: str, suggested: str = "save",
                 label: str = "", info: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Manage this folder")
        self.setMinimumWidth(620)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        path = QLabel(folder)
        path.setWordWrap(True)
        form.addRow("Folder:", path)
        form.addRow("Game:", QLabel(game))
        if info:
            i = QLabel(info)
            i.setWordWrap(True)
            i.setObjectName("muted")
            form.addRow("Detection:", i)
        self.label = QLineEdit(label)
        self.label.setPlaceholderText("Short name, used for link and backup folder names")
        form.addRow("Label:", self.label)
        lay.addLayout(form)

        self.group = QButtonGroup(self)
        for cat in USER_CATEGORIES:
            rb = QRadioButton(LABELS[cat])
            rb.setProperty("category", cat)
            rb.setChecked(cat == suggested)
            self.group.addButton(rb)
            lay.addWidget(rb)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    @property
    def category(self) -> str:
        return self.group.checkedButton().property("category")

    @property
    def label_text(self) -> str | None:
        return self.label.text().strip() or None
