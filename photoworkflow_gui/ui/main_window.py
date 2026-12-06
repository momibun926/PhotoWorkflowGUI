"""メインウィンドウ。

左にステップの一覧、右に選んだステップの画面、下にログを置く。
今はまだ各ステップの画面は中身のない仮の画面。
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDockWidget,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPlainTextEdit,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from photoworkflow_gui import __version__
from photoworkflow_gui.core.steps import STEPS, StepInfo


class StepPage(QWidget):
    """1つのステップの仮の画面。名前と説明だけを表示する。"""

    def __init__(self, step: StepInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.step = step

        title = QLabel(f"{step.number}. {step.label}")
        font = title.font()
        font.setPointSize(font.pointSize() + 6)
        font.setBold(True)
        title.setFont(font)

        target = QLabel(f"対象: {step.target}")
        description = QLabel(step.description)
        description.setWordWrap(True)
        placeholder = QLabel("（この画面はこれから作ります）")
        placeholder.setEnabled(False)

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(target)
        layout.addWidget(description)
        layout.addSpacing(12)
        layout.addWidget(placeholder)
        layout.addStretch(1)


class MainWindow(QMainWindow):
    """アプリのメインウィンドウ。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"PhotoWorkflow {__version__}")
        self.resize(1100, 720)

        # 左: ステップの一覧
        self.step_list = QListWidget()
        for step in STEPS:
            item = QListWidgetItem(f"{step.number}  {step.label}")
            item.setData(Qt.ItemDataRole.UserRole, step.key)
            self.step_list.addItem(item)

        # 右: ステップごとの画面
        self.pages = QStackedWidget()
        for step in STEPS:
            self.pages.addWidget(StepPage(step))

        self.step_list.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.step_list.setCurrentRow(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.step_list)
        splitter.addWidget(self.pages)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([240, 860])
        self.setCentralWidget(splitter)

        # 下: ログ（処理の進み具合をここに出す予定）
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        log_dock = QDockWidget("ログ", self)
        log_dock.setObjectName("logDock")
        log_dock.setWidget(self.log_view)
        log_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, log_dock)

        self.statusBar().showMessage("準備完了")

    def append_log(self, message: str) -> None:
        """ログ欄に1行追加する。"""
        self.log_view.appendPlainText(message)
