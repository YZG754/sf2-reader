"""Windows 原生窗口外观：DWM 标题栏随应用主题变色。

只用系统原生边框/标题栏（不做自绘标题栏）。Windows 上通过 ctypes 调
dwmapi.DwmSetWindowAttribute：
- DWMWA_USE_IMMERSIVE_DARK_MODE (20，旧版 19)：深色标题栏开关
- DWMWA_BORDER_COLOR (34) / CAPTION_COLOR (35) / TEXT_COLOR (36)：
  Win11 起支持，颜色取主题调色板；Win10 上调用失败则忽略
- DWMWA_SYSTEMBACKDROP_TYPE (38)：可选 Mica 背景（DWMSBT_MAINWINDOW=2），
  由视图菜单开关控制，默认关（不与暖白/暖灰调色板打架）
非 Windows 平台全部 no-op。任务栏跳转列表（最近文件）用
PySide6.QtWinExtras.QWinJumpList（若可用），不可用时静默跳过。
"""
from __future__ import annotations

import os
import sys

IS_WINDOWS = sys.platform == "win32"

_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
_DWMWA_BORDER_COLOR = 34
_DWMWA_CAPTION_COLOR = 35
_DWMWA_TEXT_COLOR = 36
_DWMWA_SYSTEMBACKDROP_TYPE = 38
_DWMSBT_NONE = 1
_DWMSBT_MAINWINDOW = 2     # Mica

_dwmapi = None
if IS_WINDOWS:
    try:
        import ctypes
        _dwmapi = ctypes.WinDLL("dwmapi")
        _dwmapi.DwmSetWindowAttribute.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        _dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
    except Exception:
        _dwmapi = None


def available() -> bool:
    return _dwmapi is not None


def _colorref(hex_color: str) -> int:
    """'#rrggbb' → COLORREF (0x00BBGGRR)。"""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return r | (g << 8) | (b << 16)


def _set_attr(hwnd: int, attr: int, value) -> bool:
    import ctypes
    if isinstance(value, bool) or isinstance(value, int):
        data = ctypes.c_int(int(value))
    else:
        data = value
    try:
        result = _dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), attr, ctypes.byref(data),
            ctypes.sizeof(data))
    except Exception:
        return False
    return result == 0     # S_OK


def apply_window_theme(window, pal: dict, dark: bool,
                       mica: bool = False) -> bool:
    """把原生标题栏/边框颜色同步到应用主题。主题切换时重复调用即可。
    返回是否真的调用了 DWM（非 Windows / 无句柄时 False）。"""
    if not available():
        return False
    try:
        hwnd = int(window.winId())
    except Exception:
        return False
    if not hwnd:
        return False
    # 深色模式（新旧属性号都试，Win10 1809–19041 用 19）
    if not _set_attr(hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE, dark):
        _set_attr(hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, dark)
    # Win11 标题栏/文字/边框色（Win10 失败忽略，靠上面的深色开关）
    _set_attr(hwnd, _DWMWA_CAPTION_COLOR, _colorref(pal["bg"]))
    _set_attr(hwnd, _DWMWA_TEXT_COLOR, _colorref(pal["ink"]))
    _set_attr(hwnd, _DWMWA_BORDER_COLOR, _colorref(pal["line"]))
    # Mica 背景（Win11 22H2+，失败忽略）
    _set_attr(hwnd, _DWMWA_SYSTEMBACKDROP_TYPE,
              _DWMSBT_MAINWINDOW if mica else _DWMSBT_NONE)
    return True


def update_jump_list(recent_files) -> bool:
    """任务栏跳转列表：最近打开的 .sf2（右键任务栏图标可见）。
    优先 QWinJumpList；PySide6 6.x 已无 QtWinExtras，此时用
    shell32.SHAddToRecentDocs 把文件登记进系统最近文档，
    Windows 会自动在跳转列表的「最近」里显示。非 Windows 静默跳过。"""
    if not IS_WINDOWS:
        return False
    try:
        from PySide6.QtWinExtras import (QWinJumpList, QWinJumpListCategory,
                                         QWinJumpListItem)
    except Exception:
        try:
            import ctypes
            shell32 = ctypes.windll.shell32
            for path in recent_files[:10]:
                if os.path.isfile(path):
                    # SHARD_PATHW = 0x00000003
                    shell32.SHAddToRecentDocs(0x00000003, path)
            return True
        except Exception:
            return False
    try:
        jump = QWinJumpList()
        jump.recent().setVisible(True)
        category = QWinJumpListCategory()
        for path in recent_files[:10]:
            if not os.path.isfile(path):
                continue
            item = QWinJumpListItem(QWinJumpListItem.Link)
            item.setFilePath(sys.executable)
            item.setArguments([path] if getattr(sys, "frozen", False)
                              else [os.path.abspath(sys.argv[0]), path])
            item.setTitle(os.path.basename(path))
            item.setDescription(path)
            category.addItem(item)
        if category.items():
            jump.addCategory(category)
        return True
    except Exception:
        return False


def set_app_user_model_id(app_id: str = "YZG754.SF2Reader.1") -> bool:
    """Windows 任务栏分组/图标归属（Alt+Tab 与任务栏显示应用图标）。"""
    if not IS_WINDOWS:
        return False
    try:
        import ctypes
        result = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            app_id)
        return result == 0
    except Exception:
        return False
