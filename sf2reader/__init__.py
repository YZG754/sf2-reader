"""SF2 读取器核心包：解析 / 导出 / 编辑 / 合成，纯 Python 无 GUI 依赖。"""
from .parser import SoundFont, open_soundfont
from .export import batch_export, export_file, export_text, preset_rows
from .edit import EditSession
from .writer import save_soundfont

__version__ = "0.1.0"
__all__ = [
    "SoundFont", "open_soundfont", "batch_export", "export_file",
    "export_text", "preset_rows", "EditSession", "save_soundfont",
    "__version__",
]
