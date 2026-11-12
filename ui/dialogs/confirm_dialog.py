"""Generic explicit-confirmation dialog."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QWidget

from ui.dialogs.base import dialog_layout, fit_height


class ConfirmDialog(QDialog):
    """Shows a message, optional details, and (optionally) an "I understand" checkbox
    that must be ticked before the confirm button is enabled."""

    def __init__(self, parent: QWidget | None, title: str, message: str, details: str = "",
                 confirm_text: str = "Confirm", danger: bool = False, require_ack: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(660)
        lay = dialog_layout(self, title)
        msg = QLabel(message)
        msg.setWordWrap(True)
        lay.addWidget(msg)
        if details:
            box = QPlainTextEdit(details)
            box.setReadOnly(True)
            box.setMinimumHeight(120)
            box.setMaximumHeight(220)
            lay.addWidget(box)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = buttons.addButton(confirm_text, QDialogButtonBox.AcceptRole)
        self.ok.setProperty("kind", "danger" if danger else "primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        if require_ack:
            self.ack = QCheckBox(require_ack)
            self.ack.toggled.connect(self.ok.setEnabled)
            self.ok.setEnabled(False)
            lay.addWidget(self.ack)
        lay.addStretch(1)
        lay.addWidget(buttons)
        buttons.button(QDialogButtonBox.Cancel).setDefault(True)
        fit_height(self)


def confirm(parent: QWidget | None, title: str, message: str, details: str = "",
            confirm_text: str = "Confirm", danger: bool = False, require_ack: str | None = None) -> bool:
    return ConfirmDialog(parent, title, message, details, confirm_text, danger, require_ack).exec() == QDialog.Accepted
