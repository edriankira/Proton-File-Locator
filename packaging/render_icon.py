"""Render the SVG app icon to a 256px PNG (AppImage launchers expect a PNG)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QGuiApplication, QIcon  # noqa: E402

app = QGuiApplication([])
QIcon(sys.argv[1]).pixmap(256, 256).save(sys.argv[2], "PNG")
