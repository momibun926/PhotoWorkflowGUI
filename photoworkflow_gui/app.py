"""アプリの起動処理。QApplication を作り、メインウィンドウを表示する。"""

import sys
from typing import Optional, Sequence

from PySide6.QtWidgets import QApplication

from photoworkflow_gui import __version__
from photoworkflow_gui.ui.main_window import MainWindow

APP_NAME = "PhotoWorkflow"


def main(argv: Optional[Sequence[str]] = None) -> int:
    """GUI を起動し、ウィンドウが閉じられたら終了コードを返す。"""
    app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)

    window = MainWindow()
    window.show()
    return app.exec()
