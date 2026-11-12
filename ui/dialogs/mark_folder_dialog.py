"""Ask the user how to classify a folder they want to manage."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QDialogButtonBox, QLabel, QLineEdit, QRadioButton, QVBoxLayout, QWidget,
)

from managers.save_manager import USER_CATEGORIES
from ui.dialogs.base import dialog_layout, fit_height, form_row, new_form
from ui.widgets import card, path_label

LABELS = {"save": "Game Save", "config": "Configuration", "profile": "Profile", "files": "Files",
          "other": "Other"}
HINTS = {
    "save": "Game progress. The folder you most want backed up.",
    "config": "Settings, key bindings and graphics options.",
    "profile": "Player or account data.",
    "files": "Documents, media, downloads or other files you want to keep track of.",
    "other": "Anything else worth keeping track of.",
}


class MarkFolderDialog(QDialog):
    def __init__(self, parent: QWidget | None, folder: str, game: str, suggested: str = "save",
                 label: str = "", info: str = "", owner_label: str = "Game"):
        super().__init__(parent)
        self.setWindowTitle("Manage this folder")
        self.setMinimumWidth(680)
        lay = dialog_layout(self, "Manage this folder", "It will appear in Managed Folders, ready to link and "
                                                        "back up. Nothing on disk changes.")
        form = new_form()
        form_row(form, owner_label, QLabel(f"<b>{game}</b>"))
        form_row(form, "Folder", path_label(folder))
        if info:
            form_row(form, "Detected as", path_label(info))
        self.label = QLineEdit(label)
        self.label.setPlaceholderText("Short name, used for link and backup folder names")
        form_row(form, "Name", self.label)
        lay.addLayout(form)

        options, ol = card(QVBoxLayout, 14)
        ol.setSpacing(2)
        self.group = QButtonGroup(self)
        for cat in USER_CATEGORIES:
            rb = QRadioButton(LABELS[cat])
            rb.setProperty("category", cat)
            rb.setChecked(cat == suggested)
            self.group.addButton(rb)
            ol.addWidget(rb)
            hint = QLabel(HINTS[cat])
            hint.setObjectName("optionHint")
            hint.setContentsMargins(32, 0, 0, 8)
            ol.addWidget(hint)
        lay.addWidget(options)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        ok = buttons.addButton("Add to Managed Folders", QDialogButtonBox.AcceptRole)
        ok.setProperty("kind", "primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addStretch(1)
        lay.addWidget(buttons)
        fit_height(self)

    @property
    def category(self) -> str:
        return self.group.checkedButton().property("category")

    @property
    def label_text(self) -> str | None:
        return self.label.text().strip() or None
