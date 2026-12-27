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
    "group_bg": "#f1ece2", "chip": "#efe9de",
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
    "group_bg": "#332c24", "chip": "#362f27",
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
QWidget {{ color: {p['ink']};
    font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    font-size: 13px; }}
QMainWindow, QDialog, QMessageBox, QInputDialog {{ background: {p['bg']}; }}
QFrame#card {{ background: {p['card']}; border: 1px solid {p['line']}; border-radius: 14px; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: 18px; font-weight: 600; }}
QLabel#hero {{ font-size: 30px; font-weight: 600; }}
QLabel#muted {{ color: {p['muted']}; }}
QLineEdit, QSpinBox, QComboBox {{ background: {p['chip']}; border: 1px solid transparent;
    border-radius: 9px; padding: 6px 10px; selection-background-color: {p['accent']}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {p['accent']}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QComboBox QAbstractItemView {{ background: {p['surface']}; border: 1px solid {p['line']};
    selection-background-color: {p['accent_soft']}; selection-color: {p['ink']};
    padding: 4px; outline: none; }}
QPushButton {{ background: {p['chip']}; border: none; border-radius: 9px; padding: 7px 16px; }}
QPushButton:hover {{ background: {p['accent_soft']}; }}
QTreeWidget, QListWidget, QTextBrowser, QScrollArea {{ background: transparent;
    border: none; outline: none; }}
QTreeWidget::item, QListWidget::item {{ padding: 6px; }}
QListWidget::item {{ border-radius: 8px; }}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: {p['chip']}; }}
QTreeWidget::item:selected, QListWidget::item:selected {{
    background: {p['accent_soft']}; color: {p['ink']}; }}
QTreeWidget#presets::item, QTreeWidget#presets::item:hover,
QTreeWidget#presets::item:selected {{ background: transparent; padding: 0; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: transparent; border: none;
    border-bottom: 1px solid {p['line']}; padding: 7px; color: {p['muted']}; }}
QMenuBar {{ background: {p['bg']}; }}
QMenuBar::item {{ padding: 5px 10px; background: transparent; border-radius: 7px; }}
QMenuBar::item:selected {{ background: {p['chip']}; }}
QMenu {{ background: {p['surface']}; border: 1px solid {p['line']}; padding: 6px; }}
QMenu::item {{ padding: 7px 24px; border-radius: 7px; }}
QMenu::item:selected {{ background: {p['accent_soft']}; }}
QMenu::item:disabled {{ color: {p['muted']}; }}
QMenu::separator {{ height: 1px; background: {p['line']}; margin: 5px 8px; }}
QStatusBar {{ background: {p['bg']}; color: {p['muted']}; }}
QSlider {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; background: {p['line']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {p['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -5px 0;
    background: {p['accent']}; border-radius: 7px; }}
QSplitter::handle {{ background: transparent; width: 10px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle {{ background: {p['scroll']}; border-radius: 2px;
    min-height: 30px; min-width: 30px; }}
QScrollBar::handle:hover {{ background: {p['accent']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QCheckBox {{ spacing: 7px; background: transparent; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border-radius: 5px;
    background: {p['chip']}; border: 1px solid {p['line2']}; }}
QCheckBox::indicator:checked {{ background: {p['accent']}; border-color: {p['accent']}; }}
QDockWidget::title {{ background: {p['bg']}; padding: 8px 10px; }}
QToolTip {{ background: {p['surface']}; border: 1px solid {p['line']}; padding: 4px 8px; }}
"""
