"""SF2 读取器入口。用法：python main.py [文件.sf2]"""
import sys

from PySide6.QtCore import QLocale, QSettings, Qt
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication

from sf2reader.gui import win_native
from sf2reader.gui.main_window import MainWindow
from sf2reader.i18n import LANGUAGES, detect_language, set_language, tr


def main() -> int:
    # 高 DPI：不取整缩放因子（配合打包清单里的 Per-Monitor V2）
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    # 后台解析/渲染是纯 Python 线程，缩短 GIL 切换间隔让 UI 更跟手
    sys.setswitchinterval(0.002)
    win_native.set_app_user_model_id()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")     # 控件外观统一；窗口边框/标题栏用系统原生
    app.setOrganizationName("YZG754")
    app.setApplicationName("SF2Reader")
    saved = QSettings("YZG754", "SF2Reader").value("language", "")
    set_language(saved if saved in LANGUAGES
                 else detect_language(QLocale.system().name()))
    app.setApplicationDisplayName(tr("app_name"))
    icon = MainWindow._icon_path()
    if icon:
        app.setWindowIcon(QIcon(icon))
    path = sys.argv[1] if len(sys.argv) > 1 else None
    window = MainWindow(path)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
