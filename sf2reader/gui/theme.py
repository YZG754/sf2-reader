"""主题：浅色暖白 / 深色暖灰，黄铜点缀。简洁但精致，两套同一气质。"""
from __future__ import annotations

LIGHT = {
    "bg": "#f7f4ee", "surface": "#fbf9f5", "card": "#fbf9f5",
    "input": "#ffffff", "ink": "#26221d", "muted": "#8a8175",
    "faint": "#6f6657", "line": "#e3ddd2", "line2": "#ddd5c6",
    "accent": "#b07d2b", "accent_dark": "#9a6c24", "accent_text": "#8a5f1d",
    "accent_soft": "#e8dcc4", "pressed": "#f3ecdd", "header": "#f1ece2",
    "white_key": "#ffffff", "white_key_off": "#efe9df",
    "black_key": "#2e2a25", "black_key_off": "#a79c8c",
    "black_key_edge": "#1c1915", "roll_black_row": "#f1ece2",
    "roll_bar": "#cfc6b4", "loop": "#3f7d6b", "scroll": "#d8cfbc",
    "group_bg": "#f1ece2",
}

DARK = {
    "bg": "#211d18", "surface": "#2a251f", "card": "#2a251f",
    "input": "#332c24", "ink": "#ece5d8", "muted": "#a89c8a",
    "faint": "#c4b8a4", "line": "#453c30", "line2": "#524739",
    "accent": "#c9973f", "accent_dark": "#b07d2b", "accent_text": "#e0b45f",
    "accent_soft": "#4a3d26", "pressed": "#3d3428", "header": "#332c24",
    "white_key": "#e8e0d0", "white_key_off": "#8d8271",
    "black_key": "#171410", "black_key_off": "#5d5546",
    "black_key_edge": "#0d0b09", "roll_black_row": "#2f2921",
    "roll_bar": "#5a4f3c", "loop": "#5fae97", "scroll": "#524739",
    "group_bg": "#332c24",
}

_current = dict(LIGHT)
_name = "light"


def set_theme(name: str) -> dict:
    global _current, _name
    _name = "dark" if name == "dark" else "light"
    _current = dict(DARK if _name == "dark" else LIGHT)
    return _current


def palette() -> dict:
    return _current


def theme_name() -> str:
    return _name


def build_style(p: dict) -> str:
    return f"""
QMainWindow, QWidget {{ background: {p['bg']}; color: {p['ink']};
    font-family: "Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    font-size: 13px; }}
QFrame#card {{ background: {p['card']}; border: 1px solid {p['line']}; border-radius: 10px; }}
QLabel#title {{ font-size: 16px; font-weight: 600; }}
QLabel#muted {{ color: {p['muted']}; }}
QLineEdit, QSpinBox, QComboBox {{ background: {p['input']}; border: 1px solid {p['line2']};
    border-radius: 7px; padding: 5px 9px; color: {p['ink']}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {p['accent']}; }}
QComboBox QAbstractItemView {{ background: {p['surface']}; color: {p['ink']};
    selection-background-color: {p['accent_soft']}; border: 1px solid {p['line']}; }}
QPushButton {{ background: {p['input']}; border: 1px solid {p['line2']}; border-radius: 7px;
    padding: 6px 14px; color: {p['ink']}; }}
QPushButton:hover {{ border-color: {p['accent']}; color: {p['accent_text']}; }}
QPushButton:pressed {{ background: {p['pressed']}; }}
QPushButton:checked {{ background: {p['accent_soft']}; border-color: {p['accent']};
    color: {p['accent_text']}; font-weight: 600; }}
QPushButton#primary {{ background: {p['accent']}; border-color: {p['accent']}; color: #ffffff; }}
QPushButton#primary:hover {{ background: {p['accent_dark']}; color: #ffffff; }}
QPushButton:disabled {{ color: {p['muted']}; }}
QTableWidget, QTreeWidget, QListWidget, QTextBrowser {{ background: {p['surface']};
    border: 1px solid {p['line']}; border-radius: 10px; outline: none; color: {p['ink']}; }}
QTableWidget::item, QTreeWidget::item, QListWidget::item {{ padding: 4px 6px; }}
QTableWidget::item:selected, QTreeWidget::item:selected,
QListWidget::item:selected {{ background: {p['accent_soft']}; color: {p['ink']}; }}
QHeaderView::section {{ background: {p['header']}; border: none;
    border-bottom: 1px solid {p['line']}; padding: 6px; color: {p['faint']}; }}
QTabWidget::pane {{ border: 1px solid {p['line']}; border-radius: 10px;
    background: {p['surface']}; top: -1px; }}
QTabBar::tab {{ background: transparent; border: none; padding: 7px 16px;
    color: {p['muted']}; }}
QTabBar::tab:selected {{ color: {p['ink']}; font-weight: 600;
    border-bottom: 2px solid {p['accent']}; }}
QMenuBar {{ background: {p['bg']}; border-bottom: 1px solid {p['line']}; color: {p['ink']}; }}
QMenuBar::item:selected {{ background: {p['accent_soft']}; border-radius: 5px; }}
QMenu {{ background: {p['surface']}; border: 1px solid {p['line']}; border-radius: 8px;
    padding: 4px; color: {p['ink']}; }}
QMenu::item {{ padding: 5px 22px; border-radius: 5px; }}
QMenu::item:selected {{ background: {p['accent_soft']}; }}
QMenu::separator {{ height: 1px; background: {p['line']}; margin: 4px 8px; }}
QStatusBar {{ background: {p['bg']}; color: {p['muted']};
    border-top: 1px solid {p['line']}; }}
QSlider::groove:horizontal {{ height: 4px; background: {p['line']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -5px 0;
    background: {p['accent']}; border-radius: 7px; }}
QSplitter::handle {{ background: transparent; width: 8px; }}
QScrollBar:vertical {{ background: transparent; width: 9px; }}
QScrollBar::handle:vertical {{ background: {p['scroll']}; border-radius: 4px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 9px; }}
QScrollBar::handle:horizontal {{ background: {p['scroll']}; border-radius: 4px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QCheckBox {{ color: {p['ink']}; spacing: 6px; }}
QDockWidget {{ color: {p['ink']}; titlebar-close-icon: none; }}
QDockWidget::title {{ background: {p['header']}; padding: 6px 10px;
    border-bottom: 1px solid {p['line']}; }}
QDialog {{ background: {p['bg']}; }}
QToolTip {{ background: {p['surface']}; color: {p['ink']};
    border: 1px solid {p['line']}; }}
"""
