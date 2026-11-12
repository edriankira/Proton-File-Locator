"""Light/dark themes with touch-friendly sizing for Steam Deck."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from ui.icons import icon_file

DARK = {
    "bg": "#0f1116", "surface": "#171a21", "surface2": "#1f232c", "surface3": "#272c37",
    "border": "#2a303c", "text": "#e8eaf0", "muted": "#8a93a6", "accent": "#5b8cff",
    "accent_hover": "#7aa2ff", "on_accent": "#ffffff",
    "ok": "#3ecf8e", "warn": "#f5a524", "danger": "#f0566a", "info": "#5b8cff",
}
LIGHT = {
    "bg": "#f3f4f7", "surface": "#ffffff", "surface2": "#f1f3f6", "surface3": "#e7eaf0",
    "border": "#dfe3ea", "text": "#161a22", "muted": "#5d6678", "accent": "#2f6bff",
    "accent_hover": "#1f57e0", "on_accent": "#ffffff",
    "ok": "#13a36b", "warn": "#c27c00", "danger": "#d92d43", "info": "#2f6bff",
}

# Live palette shared by widgets; aliases keep older color names working.
COLORS: dict[str, str] = {}


def _set_colors(c: dict[str, str]) -> None:
    COLORS.clear()
    COLORS.update(c)
    COLORS["highlight"] = c["accent"]
    COLORS["base"] = c["surface"]


_set_colors(DARK)


def rgba(hex_color: str, alpha: float) -> str:
    q = QColor(hex_color)
    return f"rgba({q.red()}, {q.green()}, {q.blue()}, {int(alpha * 255)})"


def apply_theme(app: QApplication, theme: str) -> None:
    app.setStyle("Fusion")
    if theme == "system":
        theme = "dark" if app.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"
    c = DARK if theme == "dark" else LIGHT
    _set_colors(c)

    pal = QPalette()
    for role, key in (
        (QPalette.Window, "bg"), (QPalette.WindowText, "text"), (QPalette.Base, "surface"),
        (QPalette.AlternateBase, "surface2"), (QPalette.Text, "text"), (QPalette.Button, "surface2"),
        (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"), (QPalette.ToolTipBase, "surface3"),
        (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "muted"), (QPalette.Link, "accent"),
    ):
        pal.setColor(role, QColor(c[key]))
    pal.setColor(QPalette.HighlightedText, QColor(c["on_accent"]))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, role, QColor(c["muted"]))
    app.setPalette(pal)

    font = QFont(app.font())
    font.setPointSize(11)
    app.setFont(font)

    down = icon_file("chevron-down", c["muted"])
    up = icon_file("chevron-up", c["muted"])
    check = icon_file("check", c["on_accent"])

    app.setStyleSheet(f"""
        QMainWindow, QDialog {{ background: {c['bg']}; }}
        QToolTip {{ background: {c['surface3']}; color: {c['text']}; border: 1px solid {c['border']};
                    border-radius: 6px; padding: 6px 8px; }}

        /* Buttons */
        QPushButton {{ padding: 8px 16px; min-height: 24px; border-radius: 8px; font-weight: 600;
                       border: 1px solid {c['border']}; background: {c['surface2']}; color: {c['text']}; }}
        QPushButton:hover {{ background: {c['surface3']}; }}
        QPushButton:pressed {{ background: {c['border']}; }}
        QPushButton:disabled {{ color: {c['muted']}; background: {c['surface']}; border-color: {c['surface2']}; }}
        QPushButton:focus {{ border-color: {c['accent']}; }}
        QPushButton[kind="primary"], QPushButton[accent="true"] {{
            background: {c['accent']}; color: {c['on_accent']}; border: 1px solid {c['accent']}; }}
        QPushButton[kind="primary"]:hover, QPushButton[accent="true"]:hover {{ background: {c['accent_hover']}; }}
        QPushButton[kind="primary"]:disabled {{ background: {rgba(c['accent'], .35)}; border-color: transparent;
            color: {rgba(c['on_accent'], .7)}; }}
        QPushButton[kind="danger"], QPushButton[danger="true"] {{
            background: {rgba(c['danger'], .12)}; color: {c['danger']}; border: 1px solid {rgba(c['danger'], .35)}; }}
        QPushButton[kind="danger"]:hover, QPushButton[danger="true"]:hover {{ background: {rgba(c['danger'], .22)}; }}
        QPushButton[kind="danger"]:disabled {{ color: {rgba(c['danger'], .45)}; background: transparent;
            border-color: {rgba(c['danger'], .15)}; }}
        QPushButton[kind="ghost"] {{ background: transparent; border-color: transparent; }}
        QPushButton[kind="ghost"]:hover {{ background: {c['surface2']}; }}
        QPushButton::menu-indicator {{ image: none; width: 0; }}

        /* Inputs */
        QLineEdit, QComboBox, QSpinBox {{ padding: 7px 10px; min-height: 22px; border-radius: 8px;
            border: 1px solid {c['border']}; background: {c['surface']}; color: {c['text']};
            selection-background-color: {c['accent']}; }}
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {c['accent']}; }}
        QComboBox::drop-down {{ border: none; width: 28px; }}
        QComboBox::down-arrow {{ image: url("{down}"); width: 14px; height: 14px; }}
        QComboBox QAbstractItemView {{ background: {c['surface2']}; border: 1px solid {c['border']};
            border-radius: 8px; padding: 4px; outline: 0; selection-background-color: {c['accent']}; }}
        QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 0 8px; border-radius: 6px; }}
        QSpinBox {{ padding-right: 30px; }}
        QSpinBox::up-button, QSpinBox::down-button {{ width: 26px; border: none; background: transparent;
            subcontrol-origin: border; }}
        QSpinBox::up-button {{ subcontrol-position: top right; }}
        QSpinBox::down-button {{ subcontrol-position: bottom right; }}
        QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {c['surface3']}; border-radius: 6px; }}
        QSpinBox::up-arrow {{ image: url("{up}"); width: 12px; height: 12px; }}
        QSpinBox::down-arrow {{ image: url("{down}"); width: 12px; height: 12px; }}
        QCheckBox, QRadioButton {{ spacing: 10px; min-height: 28px; }}
        QCheckBox::indicator, QRadioButton::indicator {{ width: 20px; height: 20px; border: 2px solid {c['border']};
            background: {c['surface']}; }}
        QCheckBox::indicator {{ border-radius: 6px; }}
        QRadioButton::indicator {{ border-radius: 11px; }}
        QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {c['accent']}; }}
        QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; image: url("{check}"); }}
        QRadioButton::indicator:checked {{ border-color: {c['accent']}; background: qradialgradient(cx:0.5, cy:0.5,
            radius:0.5, fx:0.5, fy:0.5, stop:0 {c['accent']}, stop:0.5 {c['accent']}, stop:0.56 {c['surface']},
            stop:1 {c['surface']}); }}

        /* Tables, lists, text */
        QTableView, QTreeView, QListWidget, QPlainTextEdit, QTextEdit {{
            background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 12px;
            selection-background-color: {rgba(c['accent'], .22)}; selection-color: {c['text']};
            alternate-background-color: {c['surface']}; outline: 0; }}
        QTableView {{ gridline-color: transparent; padding: 2px 6px; }}
        QTableView::item {{ padding: 0 8px; border-bottom: 1px solid {c['surface2']}; }}
        QTableView::item:selected {{ background: {rgba(c['accent'], .22)}; color: {c['text']}; }}
        QTreeView::item {{ min-height: 30px; }}
        QTreeView::item:selected, QListWidget::item:selected {{ background: {rgba(c['accent'], .22)};
            color: {c['text']}; border-radius: 6px; }}
        QListWidget::item {{ min-height: 30px; padding: 0 8px; }}
        QHeaderView {{ background: transparent; border: none; }}
        QHeaderView::section {{ background: {c['surface']}; color: {c['muted']}; border: none;
            border-bottom: 1px solid {c['border']}; padding: 10px 8px; font-weight: 600; font-size: 9.5pt; }}
        QHeaderView::section:hover {{ color: {c['text']}; }}
        QHeaderView::up-arrow, QHeaderView::down-arrow {{ width: 10px; height: 10px; }}
        QHeaderView::down-arrow {{ image: url("{down}"); }}
        QHeaderView::up-arrow {{ image: url("{up}"); }}
        QTableCornerButton::section {{ background: {c['surface']}; border: none; }}

        /* Scrollbars */
        QScrollBar:vertical {{ background: transparent; width: 12px; margin: 4px 2px; }}
        QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px 4px; }}
        QScrollBar::handle {{ background: {c['surface3']}; border-radius: 4px; min-height: 40px; min-width: 40px; }}
        QScrollBar::handle:hover {{ background: {c['muted']}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

        /* Segmented tabs */
        QTabWidget::pane {{ border: none; }}
        QTabBar {{ qproperty-drawBase: 0; }}
        QTabBar::tab {{ background: {c['surface']}; color: {c['muted']}; padding: 9px 20px; margin-right: 4px;
            border: 1px solid {c['border']}; border-radius: 9px; font-weight: 600; }}
        QTabBar::tab:selected {{ background: {rgba(c['accent'], .16)}; color: {c['accent']};
            border-color: {rgba(c['accent'], .5)}; }}
        QTabBar::tab:hover:!selected {{ color: {c['text']}; }}

        /* Menus */
        QMenu {{ background: {c['surface2']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 6px; }}
        QMenu::item {{ padding: 9px 22px 9px 12px; border-radius: 6px; }}
        QMenu::item:selected {{ background: {c['surface3']}; }}
        QMenu::icon {{ padding-left: 8px; }}
        QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 6px; }}

        /* App chrome */
        QFrame#sidebar {{ background: {c['surface']}; border-right: 1px solid {c['border']}; }}
        QLabel#appName {{ font-size: 13pt; font-weight: 700; }}
        QLabel#appTag {{ color: {c['muted']}; font-size: 9.5pt; }}
        QListWidget#nav {{ background: transparent; border: none; font-size: 11.5pt; }}
        QListWidget#nav::item {{ min-height: 44px; padding-left: 10px; margin: 2px 0; border-radius: 10px;
            color: {c['muted']}; }}
        QListWidget#nav::item:hover {{ background: {c['surface2']}; color: {c['text']}; }}
        QListWidget#nav::item:selected {{ background: {rgba(c['accent'], .16)}; color: {c['accent']}; }}
        QFrame#card {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 14px; }}
        QFrame#detail {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 14px; }}
        QLabel#pageTitle {{ font-size: 19pt; font-weight: 700; }}
        QLabel#dialogTitle {{ font-size: 15pt; font-weight: 700; }}
        QFrame#callout {{ border-radius: 10px; }}
        QLabel#optionHint {{ color: {c['muted']}; }}
        QLabel#sectionTitle {{ font-size: 12.5pt; font-weight: 700; }}
        QLabel#cardValue {{ font-size: 22pt; font-weight: 700; }}
        QLabel#cardTitle, QLabel#muted {{ color: {c['muted']}; }}
        QLabel#detailTitle {{ font-size: 12.5pt; font-weight: 700; }}
        QLabel#stepNum {{ background: {rgba(c['accent'], .16)}; color: {c['accent']}; border-radius: 15px;
            font-weight: 700; min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px; }}
        QLabel#pill {{ border-radius: 11px; padding: 3px 10px; font-weight: 600; font-size: 9.5pt; }}
        QFrame#toast {{ background: {c['surface3']}; border: 1px solid {c['border']}; border-radius: 12px; }}
        QStatusBar {{ background: {c['surface']}; border-top: 1px solid {c['border']}; color: {c['muted']}; }}
        QStatusBar::item {{ border: none; }}
        QProgressBar {{ background: {c['surface2']}; border: none; border-radius: 3px; max-height: 6px; }}
        QProgressBar::chunk {{ background: {c['accent']}; border-radius: 3px; }}
        QScrollArea {{ background: transparent; border: none; }}
        QScrollArea > QWidget > QWidget {{ background: transparent; }}
    """)
