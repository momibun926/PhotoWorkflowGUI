"""メインウィンドウ。

画面設計（gui-design/photo-workflow-map.html）に合わせ、
上に路線図（6つのステップを駅として並べたもの）、その下に選んだ駅の画面、
いちばん下にログを置く。各駅の画面は、今はまだ設計の説明を出すだけの仮の画面。
"""

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDockWidget,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from photoworkflow_gui import __version__
from photoworkflow_gui.core.steps import FROM_CAMERA, STEPS, StepInfo
from photoworkflow_gui.ui import theme
from photoworkflow_gui.ui.route_map import RouteMap


def _label(text: str, object_name: str = "", wrap: bool = True) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(wrap)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    if object_name:
        label.setObjectName(object_name)
    return label


class StepPage(QWidget):
    """1つの駅（ステップ）の画面。今は設計のカードと同じ説明を出す。"""

    def __init__(self, step: StepInfo, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.step = step
        self.setObjectName("stepPage")

        rule = QFrame()
        rule.setObjectName("cardRule")

        number = _label(str(step.number), "stepNumber", wrap=False)
        title = _label(step.label, "stepTitle")
        zone_text = "取り込み元 from_camera" if step.target == FROM_CAMERA else step.target
        zone = _label(f"対象: {zone_text}")
        zone.setProperty("class", "mute")
        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        title_box.addWidget(title)
        title_box.addWidget(zone)
        header = QHBoxLayout()
        header.setSpacing(14)
        header.addWidget(number, 0, Qt.AlignmentFlag.AlignTop)
        header.addLayout(title_box, 1)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        grid.setColumnMinimumWidth(0, 90)
        grid.setColumnStretch(1, 1)
        rows = [
            ("入力", _label(step.inputs)),
            ("出力", _label(step.outputs)),
            ("分かれ道", _label("\n".join(f"・{b}" for b in step.branches))),
            ("実行前の確認", _label("あり（進む・スキップ・中断）" if step.confirm else "なし",
                                  "alert" if step.confirm else "")),
            ("GUI では", _label(step.gui_plan, "guiPlan")),
        ]
        for row, (term, value) in enumerate(rows):
            grid.addWidget(_label(term, "termLabel", wrap=False), row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(value, row, 1)

        placeholder = _label("この駅の操作画面はこれから作ります。")
        placeholder.setProperty("class", "mute")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(12)
        layout.addWidget(rule)
        layout.addLayout(header)
        layout.addLayout(grid)
        layout.addSpacing(8)
        layout.addWidget(placeholder)
        layout.addStretch(1)


class MainWindow(QMainWindow):
    """アプリのメインウィンドウ。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"PhotoWorkflow {__version__}")
        self.resize(1200, 820)
        self.setStyleSheet(theme.STYLESHEET)

        # 上: 路線図
        self.route_map = RouteMap(STEPS)

        # 中: 駅ごとの画面
        self.pages = QStackedWidget()
        for step in STEPS:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setWidget(StepPage(step))
            self.pages.addWidget(scroll)
        self.route_map.station_selected.connect(self.pages.setCurrentIndex)

        top_rule = QWidget()
        top_rule.setObjectName("topRule")
        top_rule.setFixedHeight(10)

        central = QWidget()
        central.setObjectName("central")
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(top_rule)
        map_box = QVBoxLayout()
        map_box.setContentsMargins(16, 12, 16, 0)
        map_box.addWidget(self.route_map)
        layout.addLayout(map_box)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(central)

        # 下: ログ（処理の進み具合をここに出す予定）
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        log_dock = QDockWidget("ログ", self)
        log_dock.setObjectName("logDock")
        log_dock.setWidget(self.log_view)
        log_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, log_dock)
        self.resizeDocks([log_dock], [160], Qt.Orientation.Vertical)

        self.statusBar().showMessage("準備完了")

    def current_step(self) -> StepInfo:
        """選んでいる駅のステップ。"""
        return STEPS[self.pages.currentIndex()]

    def select_step(self, index: int) -> None:
        """駅を選ぶ（路線図をクリックしたのと同じ）。"""
        self.route_map.set_current_index(index)

    def append_log(self, message: str) -> None:
        """ログ欄に1行追加する。"""
        self.log_view.appendPlainText(message)
