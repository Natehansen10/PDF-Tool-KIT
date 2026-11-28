"""
theme.py

A single shared visual theme for the whole app - clean, light, generous
whitespace, one accent color. Applied once at startup (see main.py) via
a Qt stylesheet, so every widget in every panel looks consistent without
each file re-inventing colors and paddings.

Widgets opt into specific looks via objectName, e.g.:
    button.setObjectName("primaryButton")
    button.setObjectName("secondaryButton")
    frame.setObjectName("card")
"""

from PySide6.QtGui import QFont

BG_WINDOW = "#F5F5F7"
BG_SIDEBAR = "#FBFBFD"
BG_CARD = "#FFFFFF"
BG_HOVER = "#F0F0F2"
BORDER = "#E2E2E6"
BORDER_STRONG = "#D0D0D6"
TEXT_PRIMARY = "#1D1D1F"
TEXT_SECONDARY = "#6E6E73"
TEXT_ON_ACCENT = "#FFFFFF"
ACCENT = "#0A84FF"
ACCENT_HOVER = "#3A9BFF"
ACCENT_PRESSED = "#0060D0"
ACCENT_SOFT = "#E8F2FF"
DANGER = "#E0342A"
SUCCESS = "#1F9D55"

FONT_FAMILY = "Segoe UI"

STYLESHEET = f"""
QWidget {{
    background: {BG_WINDOW};
    color: {TEXT_PRIMARY};
    font-family: "{FONT_FAMILY}";
    font-size: 13px;
}}

QMainWindow, QDialog {{
    background: {BG_WINDOW};
}}

/* --- Sidebar --- */

QWidget#sidebar {{
    background: {BG_SIDEBAR};
    border-right: 1px solid {BORDER};
}}

QLabel#sidebarHeading {{
    color: {TEXT_SECONDARY};
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.5px;
    padding: 4px 20px;
}}

QListWidget#sidebarList {{
    border: none;
    background: transparent;
    font-size: 13.5px;
    outline: none;
    padding: 4px 10px;
}}

QListWidget#sidebarList::item {{
    padding: 9px 12px;
    border-radius: 8px;
    margin: 1px 0px;
    color: {TEXT_PRIMARY};
}}

QListWidget#sidebarList::item:hover {{
    background: {BG_HOVER};
}}

QListWidget#sidebarList::item:selected {{
    background: {ACCENT_SOFT};
    color: {ACCENT_PRESSED};
    font-weight: 600;
}}

/* --- Toolbar --- */

QToolBar {{
    background: {BG_SIDEBAR};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 6px 10px;
    spacing: 4px;
}}

QToolBar QToolButton {{
    background: transparent;
    color: {TEXT_PRIMARY};
    border: none;
    border-radius: 6px;
    padding: 6px 10px;
}}

QToolBar QToolButton:hover {{
    background: {BG_HOVER};
}}

QToolBar QToolButton:pressed {{
    background: {BORDER};
}}

QToolBar QLabel {{
    color: {TEXT_SECONDARY};
    background: transparent;
    padding: 0 2px;
}}

QToolBar QSpinBox {{
    background: {BG_CARD};
    border: 1px solid {BORDER_STRONG};
    border-radius: 6px;
    padding: 3px 6px;
    min-width: 40px;
}}

/* --- Status bar --- */

QStatusBar {{
    background: {BG_SIDEBAR};
    border-top: 1px solid {BORDER};
    color: {TEXT_SECONDARY};
    font-size: 12px;
}}

/* --- Buttons --- */

QPushButton {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 7px 14px;
}}

QPushButton:hover {{
    background: {BG_HOVER};
}}

QPushButton:pressed {{
    background: {BORDER};
}}

QPushButton:disabled {{
    color: {TEXT_SECONDARY};
    background: {BG_WINDOW};
    border-color: {BORDER};
}}

QPushButton#primaryButton {{
    background: {ACCENT};
    color: {TEXT_ON_ACCENT};
    border: none;
    font-weight: 600;
    padding: 9px 16px;
}}

QPushButton#primaryButton:hover {{
    background: {ACCENT_HOVER};
}}

QPushButton#primaryButton:pressed {{
    background: {ACCENT_PRESSED};
}}

QPushButton#primaryButton:disabled {{
    background: {BORDER};
    color: {TEXT_SECONDARY};
}}

/* --- Inputs / lists / text areas --- */

QLineEdit, QSpinBox {{
    background: {BG_CARD};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: {ACCENT};
}}

QLineEdit:focus, QSpinBox:focus {{
    border: 1px solid {ACCENT};
}}

QListWidget, QTextEdit {{
    background: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 4px;
}}

QListWidget::item {{
    padding: 6px 8px;
    border-radius: 6px;
}}

QListWidget::item:selected {{
    background: {ACCENT_SOFT};
    color: {ACCENT_PRESSED};
}}

QTextEdit {{
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    color: {TEXT_PRIMARY};
}}

QLabel#summaryLabel {{
    color: {TEXT_SECONDARY};
    padding: 2px 2px;
}}

/* --- Scrollbars --- */

QScrollBar:vertical {{
    background: transparent;
    width: 12px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {BORDER_STRONG};
    border-radius: 5px;
    min-height: 24px;
}}

QScrollBar::handle:vertical:hover {{
    background: {TEXT_SECONDARY};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 12px;
    margin: 2px;
}}

QScrollBar::handle:horizontal {{
    background: {BORDER_STRONG};
    border-radius: 5px;
    min-width: 24px;
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

/* --- Viewer --- */

QScrollArea#viewerScrollArea {{
    background: {BG_WINDOW};
    border: none;
}}

QWidget#pageContainer {{
    background: {BG_WINDOW};
}}

QLabel#pageLabel {{
    background: white;
    border: 1px solid {BORDER};
}}

QLabel#placeholderLabel {{
    color: {TEXT_SECONDARY};
    font-size: 14px;
}}
"""


def apply_theme(app):
    app.setStyleSheet(STYLESHEET)
    font = QFont(FONT_FAMILY, 10)
    app.setFont(font)
