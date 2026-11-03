"""Fusion-based light/dark themes with touch-friendly sizing for Steam Deck."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

DARK = {
    "window": "#1b1f24", "base": "#23282f", "alt": "#2a3038", "text": "#e6e9ee", "muted": "#9aa4b1",
    "button": "#2f3640", "highlight": "#3d8bfd", "border": "#3a424d", "sidebar": "#15181c",
    "danger": "#e5534b", "ok": "#3fb950", "warn": "#d29922",
}
LIGHT = {
    "window": "#f4f5f7", "base": "#ffffff", "alt": "#eef0f3", "text": "#1d2127", "muted": "#5d6773",
    "button": "#e4e7eb", "highlight": "#1f6feb", "border": "#c9ced6", "sidebar": "#e6e9ee",
    "danger": "#cf222e", "ok": "#1a7f37", "warn": "#9a6700",
}

COLORS: dict[str, str] = dict(DARK)


def apply_theme(app: QApplication, theme: str) -> None:
    app.setStyle("Fusion")
    if theme == "system":
        scheme = app.styleHints().colorScheme()
        from PySide6.QtCore import Qt
        theme = "dark" if scheme == Qt.ColorScheme.Dark else "light"
    c = DARK if theme == "dark" else LIGHT
    COLORS.clear()
    COLORS.update(c)

    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(c["window"]))
    pal.setColor(QPalette.WindowText, QColor(c["text"]))
    pal.setColor(QPalette.Base, QColor(c["base"]))
    pal.setColor(QPalette.AlternateBase, QColor(c["alt"]))
    pal.setColor(QPalette.Text, QColor(c["text"]))
    pal.setColor(QPalette.Button, QColor(c["button"]))
    pal.setColor(QPalette.ButtonText, QColor(c["text"]))
    pal.setColor(QPalette.Highlight, QColor(c["highlight"]))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor(c["base"]))
    pal.setColor(QPalette.ToolTipText, QColor(c["text"]))
    pal.setColor(QPalette.PlaceholderText, QColor(c["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(c["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(c["muted"]))
    app.setPalette(pal)

    font = QFont(app.font())
    font.setPointSize(11)
    app.setFont(font)

    app.setStyleSheet(f"""
        QPushButton {{ padding: 8px 14px; min-height: 26px; border-radius: 6px;
                      border: 1px solid {c['border']}; background: {c['button']}; }}
        QPushButton:hover {{ border-color: {c['highlight']}; }}
        QPushButton:disabled {{ color: {c['muted']}; }}
        QPushButton[accent="true"] {{ background: {c['highlight']}; color: white; border: none; }}
        QPushButton[danger="true"] {{ background: {c['danger']}; color: white; border: none; }}
        QLineEdit, QComboBox, QSpinBox {{ padding: 6px; min-height: 24px; border-radius: 5px;
                      border: 1px solid {c['border']}; background: {c['base']}; }}
        QTableView, QTreeView, QListWidget, QTextEdit, QPlainTextEdit {{
                      border: 1px solid {c['border']}; border-radius: 6px; background: {c['base']}; }}
        QTableView::item, QTreeView::item {{ padding: 4px; }}
        QHeaderView::section {{ padding: 6px; background: {c['alt']}; border: none;
                      border-bottom: 1px solid {c['border']}; font-weight: bold; }}
        QListWidget#sidebar {{ background: {c['sidebar']}; border: none; font-size: 13pt; outline: 0; }}
        QListWidget#sidebar::item {{ padding: 14px 16px; border-radius: 6px; margin: 2px 6px; }}
        QListWidget#sidebar::item:selected {{ background: {c['highlight']}; color: white; }}
        QFrame#card {{ background: {c['base']}; border: 1px solid {c['border']}; border-radius: 10px; }}
        QLabel#cardValue {{ font-size: 24pt; font-weight: bold; }}
        QLabel#cardTitle {{ color: {c['muted']}; }}
        QLabel#pageTitle {{ font-size: 17pt; font-weight: bold; }}
        QLabel#muted {{ color: {c['muted']}; }}
        QTabBar::tab {{ padding: 10px 18px; }}
        QCheckBox {{ spacing: 8px; min-height: 26px; }}
        QScrollBar:vertical {{ width: 16px; }}
        QScrollBar:horizontal {{ height: 16px; }}
    """)
