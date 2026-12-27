"""SF2 读取器入口。用法：python main.py [文件.sf2]"""
import os
import sys

from PySide6.QtCore import QLocale, QSettings
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from sf2reader.gui.main_window import MainWindow
from sf2reader.i18n import LANGUAGES, detect_language, set_language, tr


def main() -> int:
    app = QApplication(sys.argv)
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
