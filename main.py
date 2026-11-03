#!/usr/bin/env python3
"""Proton File Locator - entry point.

    python main.py                      # launch the GUI
    python main.py --cli prefixes       # list detected Proton prefixes
    python main.py --cli scan [--prefix 123456]
    python main.py --cli candidates [--prefix 123456]
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.file_classifier import user_relative  # noqa: E402
from core.settings import AppSettings  # noqa: E402
from database.database import Database  # noqa: E402
from utils.filesystem import format_ts, human_size  # noqa: E402
from utils.logger import setup_logging  # noqa: E402

APP_NAME = "Proton File Locator"
DEFAULT_DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "proton-file-locator"


def run_cli(db: Database, settings: AppSettings, command: str, proton_id: str | None) -> int:
    from managers.save_manager import SaveManager
    from managers.scan_manager import ScanManager

    scans = ScanManager(db, settings)
    prefixes = scans.refresh_prefixes()
    if proton_id:
        prefixes = [p for p in prefixes if p.proton_id == proton_id]
        if not prefixes:
            print(f"No prefix with Proton ID {proton_id}", file=sys.stderr)
            return 1

    if command == "prefixes":
        for p in prefixes:
            print(f"{p.proton_id:>12}  {p.display_name:<40} {p.prefix_path}")
        print(f"{len(prefixes)} prefixes")
    elif command == "scan":
        for p in prefixes:
            r = scans.scan_prefix(p.id, "cli")
            tag = "baseline" if r.is_baseline else r.changes.summary()
            print(f"{p.proton_id:>12}  {p.display_name:<40} {r.total_entries:>7} entries  {tag}")
            if not r.is_baseline:
                for d in r.changes.top_level_new_dirs():
                    print(f"{'':14}NEW DIRECTORY: {user_relative(d)}/")
                for f in r.changes.new_files[:50]:
                    print(f"{'':14}NEW FILE: {user_relative(f)}")
                for f in r.changes.modified[:50]:
                    print(f"{'':14}MODIFIED: {user_relative(f)}")
                for f in r.changes.deleted_files[:50]:
                    print(f"{'':14}DELETED: {user_relative(f)}")
    elif command == "candidates":
        sm = SaveManager(db, settings)
        for p in prefixes:
            for c in sm.candidate_folders(p.id):
                flag = "NEW " if c.is_new else "    "
                print(f"{flag}{c.proton_id:>12} {c.category.value:<8} {c.confidence:>3}% "
                      f"{c.file_count:>5} files {human_size(c.total_size):>9}  "
                      f"{format_ts(c.last_modified)}  {c.display_path}")
    return 0


def run_gui(db: Database, settings: AppSettings, log_file: Path) -> int:
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from ui.main_window import MainWindow
    from ui.theme import apply_theme

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("proton-file-locator")
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "assets/icons/proton-file-locator.svg")))
    apply_theme(app, settings.theme)
    window = MainWindow(db, settings, log_file)
    window.show()
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR,
                        help="where the database and logs are stored")
    parser.add_argument("--cli", choices=["prefixes", "scan", "candidates"], help="run without the GUI")
    parser.add_argument("--prefix", help="limit CLI commands to one Proton ID")
    args = parser.parse_args()

    log_file = setup_logging(args.data_dir / "logs")
    db = Database(args.data_dir / "proton-file-locator.sqlite3")
    settings = AppSettings.load(db)
    try:
        if args.cli:
            return run_cli(db, settings, args.cli, args.prefix)
        return run_gui(db, settings, log_file)
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
