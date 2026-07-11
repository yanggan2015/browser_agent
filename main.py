"""
可控浏览器 — 程序入口

启动桌面应用：左侧嵌入式浏览器，右侧命令行终端。
"""

import sys

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow


def main() -> None:
    """应用程序入口"""
    app = QApplication(sys.argv)
    app.setApplicationName("可控浏览器")
    app.setOrganizationName("BrowserAgent")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
