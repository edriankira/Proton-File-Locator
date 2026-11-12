"""Symlink preview + mandatory confirmation dialog."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout,
    QWidget,
)

from managers.symlink_manager import SymlinkManager, SymlinkPlan
from ui.dialogs.base import dialog_layout, fit_height, form_row, new_form
from ui.theme import COLORS, rgba
from ui.widgets import button, path_label


class SymlinkConfirmDialog(QDialog):
    """Shows every detail of the pending operation. Nothing is written until the
    user presses "Create symlink"; the caller then runs ``execute(confirmed=True)``.
    """

    def __init__(self, parent: QWidget | None, manager: SymlinkManager, plan: SymlinkPlan,
                 editable_destination: bool = True, title: str = "Create symlink"):
        super().__init__(parent)
        self.manager = manager
        self.plan = plan
        self.setWindowTitle(title)
        self.setMinimumWidth(780)

        lay = dialog_layout(
            self, title,
            "A link to the save folder will be created at the destination. The original folder is not moved "
            "or modified. A symlink is not a backup — use Backups for real copies.",
        )

        form = new_form()
        form_row(form, "Game", QLabel(f"<b>{plan.game_name or '–'}</b>  ·  Proton ID {plan.proton_id or '–'}"))
        form_row(form, "Original folder", path_label(str(plan.source)))
        self.dest = QLineEdit(str(plan.destination))
        self.dest.setReadOnly(not editable_destination)
        dest_row = QHBoxLayout()
        dest_row.addWidget(self.dest, 1)
        browse = button("Browse…", self._browse, icon_name="folder")
        browse.setEnabled(editable_destination)
        dest_row.addWidget(browse)
        form_row(form, "Link location", dest_row)
        form_row(form, "Link type", QLabel(plan.link_type))
        lay.addLayout(form)

        self.callout = QFrame()
        self.callout.setObjectName("callout")
        cl = QVBoxLayout(self.callout)
        cl.setContentsMargins(14, 10, 14, 10)
        self.status = path_label()
        self.status.setObjectName("")
        cl.addWidget(self.status)
        lay.addWidget(self.callout)

        self.replace = QCheckBox("Replace the existing symlink (only the link is replaced, never a folder)")
        self.replace.toggled.connect(self._update_buttons)
        lay.addWidget(self.replace)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = buttons.addButton("Create symlink", QDialogButtonBox.AcceptRole)
        self.ok.setProperty("kind", "primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addStretch(1)
        lay.addWidget(buttons)

        self.dest.editingFinished.connect(self._replan)
        self._render()
        fit_height(self)

    @property
    def replace_existing(self) -> bool:
        return self.plan.existing_symlink and self.replace.isChecked()

    def _browse(self) -> None:
        start = str(Path(self.dest.text()).parent)
        folder = QFileDialog.getExistingDirectory(self, "Choose the folder that will contain the link", start)
        if folder:
            self.dest.setText(str(Path(folder) / Path(self.dest.text()).name))
            self._replan()

    def _replan(self) -> None:
        p = self.plan
        self.plan = self.manager.plan(p.source, Path(self.dest.text().strip()), p.game_name, p.proton_id,
                                      p.save_location_id, p.prefix_path)
        self._render()

    def _render(self) -> None:
        p = self.plan
        lines = [f"✖  {e}" for e in p.errors]
        lines += [f"⚠  {c}" for c in p.conflicts]
        lines += [f"⚠  {w}" for w in p.warnings]
        if p.errors:
            tone = "danger"
        elif p.conflicts or p.warnings:
            tone = "warn"
        else:
            tone = "ok"
            lines.append("✔  Ready — no conflicts at the destination.")
        if p.parents_to_create:
            lines.append(f"New folder(s) will be created up to {p.parents_to_create[-1]}")
        self.status.setText("\n".join(lines))
        color = COLORS[tone]
        self.status.setStyleSheet(f"color: {color};")
        self.callout.setStyleSheet(
            f"QFrame#callout {{ background: {rgba(color, .10)}; border: 1px solid {rgba(color, .35)}; }}")
        self.replace.setVisible(p.existing_symlink)
        if not p.existing_symlink:
            self.replace.setChecked(False)
        self._update_buttons()

    def _update_buttons(self) -> None:
        p = self.plan
        self.ok.setEnabled(p.can_execute and (not p.existing_symlink or self.replace.isChecked()))
