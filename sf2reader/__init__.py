"""SF2 读取器核心包：解析 / 导出 / 编辑 / 合成，纯 Python 无 GUI 依赖。"""
from .parser import SoundFont, open_soundfont
from .units import describe_generator, effective_generators
from .export import batch_export, export_file, export_text, preset_rows
from .edit import EditSession
from .writer import make_backup, save_soundfont

__version__ = "1.1.2"
__all__ = [
    "SoundFont", "open_soundfont", "batch_export", "export_file",
    "export_text", "preset_rows", "EditSession", "save_soundfont",
    "make_backup", "describe_generator", "effective_generators",
    "__version__",
]
