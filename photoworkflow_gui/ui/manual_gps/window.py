"""手動GPS付与の地図のウィンドウ（メイン画面の 3「地図で開く」で開く）。"""

from typing import Any, Optional

from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMainWindow, QMessageBox, QWidget

from photoworkflow_gui.ui import theme
from photoworkflow_gui.ui.manual_gps.panel import ManualGpsPanel


class MapWindow(QMainWindow):
    """手動GPS付与の画面（ManualGpsPanel）を入れたウィンドウ。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("手動GPS情報付与")
        self.setStyleSheet(theme.STYLESHEET)
        self.panel = ManualGpsPanel()
        self.panel.setContentsMargins(12, 12, 12, 12)
        self.setCentralWidget(self.panel)
        self.resize(1400, 900)

    def open_folder(self, folder: str, config: Any, only_missing: bool) -> None:
        self.setWindowTitle(f"手動GPS情報付与 - {folder}")
        self.panel.load_folder(folder, config, only_missing=only_missing)
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.panel.writer and self.panel.writer.isRunning():
            QMessageBox.information(self, "書き込み中", "書き込みが終わるまでお待ちください。")
            event.ignore()
            return
        self.panel.stop_loading()
        event.accept()
