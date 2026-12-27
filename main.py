"""SF2 读取器入口。用法：python main.py [文件.sf2]"""
import sys

from PySide6.QtWidgets import QApplication

from sf2reader.gui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("SF2 读取器")
    path = sys.argv[1] if len(sys.argv) > 1 else None
    window = MainWindow(path)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
