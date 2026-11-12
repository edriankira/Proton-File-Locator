"""Shared layout for dialogs: padded body with a heading."""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QFormLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget


def dialog_layout(dialog: QDialog, title: str, subtitle: str = "") -> QVBoxLayout:
    lay = QVBoxLayout(dialog)
    lay.setContentsMargins(26, 22, 26, 20)
    lay.setSpacing(14)
    t = QLabel(title)
    t.setObjectName("dialogTitle")
    t.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    lay.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("muted")
        s.setWordWrap(True)
        s.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        lay.addWidget(s)
    return lay


def form_row(form: QFormLayout, label: str, field: QWidget) -> None:
    lbl = QLabel(label)
    lbl.setObjectName("muted")
    form.addRow(lbl, field)


def new_form() -> QFormLayout:
    form = QFormLayout()
    form.setHorizontalSpacing(18)
    form.setVerticalSpacing(10)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    return form


def fit_height(dialog: QDialog) -> None:
    """Size the dialog to its content (word-wrapped labels make Qt's initial guess too short)."""
    dialog.layout().activate()
    width = max(dialog.minimumWidth(), dialog.sizeHint().width())
    dialog.resize(width, max(dialog.layout().heightForWidth(width), dialog.sizeHint().height()))
