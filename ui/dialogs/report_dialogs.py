"""Scan history and game-session report dialogs."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QWidget

from core.change_detector import ChangeSet
from core.file_classifier import user_relative
from database.models import ScanHistory
from ui.dialogs.base import dialog_layout
from ui.widgets import DataTable, item
from utils.filesystem import format_ts


class ScanHistoryDialog(QDialog):
    def __init__(self, parent: QWidget | None, title: str, history: list[ScanHistory]):
        super().__init__(parent)
        self.setWindowTitle(f"Scan history – {title}")
        self.resize(980, 520)
        table = DataTable(["Date", "Trigger", "Entries", "New files", "New folders", "Modified",
                           "Deleted", "Renamed", "Duration"], stretch_column=0,
                          widths={1: 100, 2: 80, 3: 90, 4: 100, 5: 90, 6: 80, 7: 90, 8: 90},
                          empty_text="This prefix has not been scanned yet.", sort=(0, Qt.DescendingOrder))
        table.set_rows([
            (h, [
                item(format_ts(h.scan_date), h.scan_date),
                item("baseline" if h.is_baseline else h.trigger, chip="accent" if h.is_baseline else "muted"),
                item(h.total_files, h.total_files), item(h.new_files, h.new_files),
                item(h.new_dirs, h.new_dirs), item(h.modified_files, h.modified_files),
                item(h.deleted_files, h.deleted_files), item(h.renamed_files, h.renamed_files),
                item(f"{h.duration:.2f}s", h.duration),
            ]) for h in history
        ])
        lay = dialog_layout(self, f"Scan history — {title}")
        lay.addWidget(table)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


def format_changes(changes: ChangeSet, limit: int = 200) -> str:
    out = []

    def section(title: str, paths: list[str], suffix: str = "") -> None:
        if paths:
            out.append(f"{title}:")
            out.extend(f"  {user_relative(p)}{suffix}" for p in paths[:limit])
            if len(paths) > limit:
                out.append(f"  … and {len(paths) - limit} more")
            out.append("")

    section("NEW DIRECTORIES", changes.top_level_new_dirs(), "/")
    section("NEW FILES", changes.new_files)
    section("MODIFIED FILES", changes.modified)
    if changes.renamed:
        out.append("RENAMED:")
        out.extend(f"  {user_relative(o)} -> {user_relative(n)}" for o, n in changes.renamed[:limit])
        out.append("")
    section("DELETED FILES", changes.deleted_files)
    section("DELETED DIRECTORIES", changes.deleted_dirs, "/")
    return "\n".join(out) or "No changes."


class SessionReportDialog(QDialog):
    """Shown after a monitored game exits."""

    def __init__(self, parent: QWidget | None, game: str, changes: ChangeSet, suggestions: list[str]):
        super().__init__(parent)
        self.setWindowTitle(f"Game session finished – {game}")
        self.resize(900, 600)
        lay = dialog_layout(self, f"{game} closed", f"Changes during this session: {changes.summary()}.")
        if suggestions:
            s = QLabel("Possible save folders (review them under Detected Files → Candidate Folders):\n  "
                       + "\n  ".join(suggestions))
            s.setWordWrap(True)
            lay.addWidget(s)
        text = QPlainTextEdit(format_changes(changes))
        text.setReadOnly(True)
        lay.addWidget(text, 1)
        note = QLabel("Nothing was linked or copied automatically.")
        note.setObjectName("muted")
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        self.review = bb.addButton("Review candidate folders", QDialogButtonBox.AcceptRole)
        self.review.setProperty("kind", "primary")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
