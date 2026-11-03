"""Symlink preview + mandatory confirmation dialog."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from managers.symlink_manager import SymlinkManager, SymlinkPlan
from ui.theme import COLORS
from ui.widgets import path_label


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
        self.setMinimumWidth(760)

        lay = QVBoxLayout(self)
        intro = QLabel(
            "Review this operation. A symbolic link will be created at the destination, "
            "pointing to the original save folder. The original folder is not moved or modified.\n"
            "A symlink is NOT a backup — use the Backup Manager for real copies."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)

        form = QFormLayout()
        self.game = QLabel(plan.game_name or "-")
        self.proton = QLabel(plan.proton_id or "-")
        self.source = path_label(str(plan.source))
        self.link_type = QLabel(plan.link_type)
        self.dest = QLineEdit(str(plan.destination))
        self.dest.setReadOnly(not editable_destination)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        browse.setEnabled(editable_destination)
        dest_row = QHBoxLayout()
        dest_row.addWidget(self.dest, 1)
        dest_row.addWidget(browse)
        form.addRow("Game:", self.game)
        form.addRow("Proton ID:", self.proton)
        form.addRow("Original directory:", self.source)
        form.addRow("Link destination:", dest_row)
        form.addRow("Link type:", self.link_type)
        lay.addLayout(form)

        self.status = path_label()
        self.status.setObjectName("")
        lay.addWidget(self.status)

        self.replace = QCheckBox("Replace the existing symlink at the destination (only the link is replaced)")
        self.replace.toggled.connect(self._update_buttons)
        lay.addWidget(self.replace)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = buttons.addButton("Create symlink", QDialogButtonBox.AcceptRole)
        self.ok.setProperty("accent", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self.dest.editingFinished.connect(self._replan)
        self._render()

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
        lines = []
        for e in p.errors:
            lines.append(f"<span style='color:{COLORS['danger']}'>✖ {e}</span>")
        for c in p.conflicts:
            lines.append(f"<span style='color:{COLORS['warn']}'>⚠ Conflict: {c}</span>")
        for w in p.warnings:
            lines.append(f"<span style='color:{COLORS['warn']}'>⚠ {w}</span>")
        if p.parents_to_create:
            lines.append("Folders that will be created: " + ", ".join(str(x) for x in p.parents_to_create))
        if not lines:
            lines.append(f"<span style='color:{COLORS['ok']}'>✔ No conflicts detected.</span>")
        self.status.setText("<br>".join(lines))
        self.replace.setVisible(p.existing_symlink)
        if not p.existing_symlink:
            self.replace.setChecked(False)
        self._update_buttons()

    def _update_buttons(self) -> None:
        p = self.plan
        self.ok.setEnabled(p.can_execute and (not p.existing_symlink or self.replace.isChecked()))
