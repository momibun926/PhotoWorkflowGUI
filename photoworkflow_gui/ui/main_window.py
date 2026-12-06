"""メインウィンドウ。

画面設計（gui-design/photo-workflow-map.html）に合わせ、
上に路線図（6つのステップを駅として並べたもの）、その下に選んだ駅の画面、
いちばん下にログを置く。駅の画面の「実行」で、その駅の処理を別スレッドで動かす。
"""

import logging
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import Qt, QUrl, Slot
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from photoworkflow_gui import __version__
from photoworkflow_gui.core.steps import FROM_CAMERA, STEPS, StepInfo
from photoworkflow_gui.core.workflow import (
    SCREEN_STEPS,
    ConfigError,
    SourceCounts,
    WorkflowContext,
    cannot_run_reason,
    load_context,
    refresh_files,
)
from photoworkflow_gui.ui import theme
from photoworkflow_gui.ui.log_view import LogView
from photoworkflow_gui.ui.manual_gps import ManualGpsPanel
from photoworkflow_gui.ui.route_map import RouteMap
from photoworkflow_gui.ui.runner import SignalSink, StepRunner

logger = logging.getLogger(__name__)


def _label(text: str, object_name: str = "", wrap: bool = True) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(wrap)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    if object_name:
        label.setObjectName(object_name)
    return label


class StepPage(QWidget):
    """1つの駅（ステップ）の画面。設計の説明と、実行ボタン・進み具合を出す。"""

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

        # 実行ボタンと状態
        self.run_button = QPushButton("実行")
        self.run_button.setObjectName("runButton")
        self.run_button.setMinimumWidth(120)
        self.status_label = _label("", "statusLabel", wrap=False)
        run_box = QVBoxLayout()
        run_box.setSpacing(4)
        run_box.addWidget(self.run_button, 0, Qt.AlignmentFlag.AlignRight)
        run_box.addWidget(self.status_label, 0, Qt.AlignmentFlag.AlignRight)

        header = QHBoxLayout()
        header.setSpacing(14)
        header.addWidget(number, 0, Qt.AlignmentFlag.AlignTop)
        header.addLayout(title_box, 1)
        header.addLayout(run_box)

        # 実行できない理由（未対応・取り込み元なし など）
        self.notice = _label("", "notice")
        self.notice.hide()

        # 進み具合
        self.progress_label = _label("", wrap=False)
        self.progress_label.setProperty("class", "mute")
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(8)
        progress_box = QVBoxLayout()
        progress_box.setSpacing(2)
        progress_box.addWidget(self.progress_label)
        progress_box.addWidget(self.progress_bar)
        self.progress_widget = QWidget()
        self.progress_widget.setLayout(progress_box)
        progress_box.setContentsMargins(0, 0, 0, 0)
        self.progress_widget.hide()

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

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(12)
        layout.addWidget(rule)
        layout.addLayout(header)
        layout.addWidget(self.notice)
        layout.addWidget(self.progress_widget)
        self.panel_slot = QVBoxLayout()
        layout.addLayout(self.panel_slot)
        layout.addLayout(grid)
        layout.addStretch(1)

    def add_panel(self, widget: QWidget) -> None:
        """駅の操作画面（手動GPS付与の地図など）を、説明の上に置く。"""
        self.panel_slot.addWidget(widget)

    def set_notice(self, text: Optional[str]) -> None:
        self.notice.setText(text or "")
        self.notice.setVisible(bool(text))

    def set_status(self, text: str, alert: bool = False) -> None:
        self.status_label.setText(text)
        self.status_label.setProperty("alert", alert)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def show_progress(self, label: str, current: int, total: int, name: str) -> None:
        self.progress_widget.show()
        percent = int(current * 100 / total) if total else 100
        self.progress_label.setText(f"{label}　{current}/{total} 件（{percent}%）　{name}")
        self.progress_bar.setMaximum(max(total, 1))
        self.progress_bar.setValue(current)


class MainWindow(QMainWindow):
    """アプリのメインウィンドウ。"""

    def __init__(self, config_path: Optional[Path] = None, parent: Optional[QWidget] = None,
                 load_config: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"PhotoWorkflow {__version__}")
        self.resize(1200, 860)
        self.setStyleSheet(theme.STYLESHEET)

        self.ctx: Optional[WorkflowContext] = None
        self.config_error: Optional[str] = None
        self._running_step: Optional[StepInfo] = None

        # 処理の表示の受け口と、実行役
        self.sink = SignalSink(self)
        self.runner = StepRunner(self.sink, self)

        # 上: 路線図と、取り込み元の件数
        self.route_map = RouteMap(STEPS)
        self.counts_label = _label("", "countsLabel", wrap=False)

        # 中: 駅ごとの画面
        self.pages = QStackedWidget()
        self.step_pages: Dict[str, StepPage] = {}
        self.manual_gps_panel = ManualGpsPanel()
        self.manual_gps_panel.written.connect(self._on_gps_written)
        for step in STEPS:
            page = StepPage(step)
            if step.key == "manual_gps":
                # 手動GPS付与は処理を流すのではなく、地図の画面で操作する
                page.run_button.setText("写真を読み込む")
                page.run_button.clicked.connect(self.load_manual_gps)
                page.add_panel(self.manual_gps_panel)
            else:
                page.run_button.clicked.connect(lambda _=False, s=step: self.run_step(s))
            self.step_pages[step.key] = page
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setWidget(page)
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
        map_box.setContentsMargins(16, 8, 16, 0)
        map_box.setSpacing(4)
        map_box.addWidget(self.counts_label)
        map_box.addWidget(self.route_map)
        layout.addLayout(map_box)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(central)

        # 下: ログ
        self.log_view = LogView()
        log_dock = QDockWidget("ログ", self)
        log_dock.setObjectName("logDock")
        log_dock.setWidget(self.log_view)
        log_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, log_dock)
        self.resizeDocks([log_dock], [220], Qt.Orientation.Vertical)

        self.sink.line_written.connect(self.log_view.append_line)
        self.sink.progress_changed.connect(self._on_progress)
        self.runner.started.connect(self._on_step_started)
        self.runner.finished.connect(self._on_step_finished)

        self._build_menu()
        self.statusBar().showMessage("準備完了")

        if load_config:
            self.load_config(config_path)
        else:
            self._update_controls()

    # ---- メニュー ----
    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("ファイル(&F)")
        self.open_config_action = QAction("設定ファイルを開く(&O)...", self)
        self.open_config_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_config_action.triggered.connect(self._choose_config)
        file_menu.addAction(self.open_config_action)
        self.reload_action = QAction("設定を読み直す(&R)", self)
        self.reload_action.setShortcut(QKeySequence.StandardKey.Refresh)
        self.reload_action.triggered.connect(lambda: self.load_config(self._config_path()))
        file_menu.addAction(self.reload_action)
        open_folder = QAction("取り込み元フォルダを開く(&F)", self)
        open_folder.triggered.connect(self._open_from_camera)
        file_menu.addAction(open_folder)
        file_menu.addSeparator()
        quit_action = QAction("終了(&X)", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

    def _config_path(self) -> Optional[Path]:
        return self.ctx.config_path if self.ctx is not None else None

    @Slot()
    def _choose_config(self) -> None:
        start = str(self._config_path().parent) if self._config_path() else ""
        path, _ = QFileDialog.getOpenFileName(self, "設定ファイルを開く", start, "設定ファイル (*.json)")
        if path:
            self.load_config(Path(path))

    @Slot()
    def _open_from_camera(self) -> None:
        if self.ctx is not None and self.ctx.from_camera_dir.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ctx.from_camera_dir)))

    # ---- 設定と件数 ----
    def load_config(self, config_path: Optional[Path] = None) -> bool:
        """config.json を読む。読めなければ理由をログ欄と画面に出し、実行できない状態にする。"""
        if self.runner.is_running():
            return False
        try:
            self.ctx = load_context(config_path)
            self.config_error = None
            self.append_log(f"設定ファイルを読みました: {self.ctx.config_path}")
            logger.info("設定ファイルを読み込み: %s", self.ctx.config_path)
        except ConfigError as e:
            self.ctx = None
            self.config_error = str(e)
            self.append_log(f"[エラー] {e}")
            logger.warning("設定読み込みエラー: %s", e, extra={"shown_on_screen": True})
        self.refresh_counts()
        return self.ctx is not None

    def refresh_counts(self) -> None:
        """取り込み元の件数を数え直し、見出しと実行ボタンを更新する。"""
        if self.ctx is None:
            self.counts_label.setText("設定ファイル（config.json）が読めていません。ファイル → 設定ファイルを開く で選んでください。")
            self.statusBar().showMessage("設定ファイルなし")
        else:
            counts = refresh_files(self.ctx)
            self.counts_label.setText(self._counts_text(counts))
            self.statusBar().showMessage(f"設定: {self.ctx.config_path}")
        self._update_controls()

    def _counts_text(self, counts: SourceCounts) -> str:
        assert self.ctx is not None
        if not counts.exists:
            return f"取り込み元 {self.ctx.from_camera_dir} はありません（5・6 は単独で実行できます）"
        return f"取り込み元 {self.ctx.from_camera_dir}　JPEG {counts.jpeg}・RAW {counts.raw}・GPX {counts.gpx}"

    def _update_controls(self) -> None:
        running = self.runner.is_running()
        self.open_config_action.setEnabled(not running)
        self.reload_action.setEnabled(not running)
        for step in STEPS:
            page = self.step_pages[step.key]
            if self.ctx is None:
                reason = self.config_error or "設定ファイルが読めていません。"
            else:
                reason = cannot_run_reason(self.ctx, step)
            page.set_notice(reason)
            page.run_button.setEnabled(not running and reason is None)

    # ---- 実行 ----
    def run_step(self, step: StepInfo) -> bool:
        """駅の処理を実行する。実行を始められなければ False。"""
        if self.ctx is None or self.runner.is_running():
            return False
        if cannot_run_reason(self.ctx, step):
            return False
        return self.runner.start(self.ctx, step)

    @Slot()
    def load_manual_gps(self) -> bool:
        """手動GPS付与の画面に、取り込み元の写真を読み込む。"""
        if self.ctx is None or self.runner.is_running():
            return False
        if cannot_run_reason(self.ctx, self.step_pages["manual_gps"].step):
            return False
        self.manual_gps_panel.load_folder(str(self.ctx.from_camera_dir), self.ctx.config)
        logger.info("手動GPS付与: 読み込み %s", self.ctx.from_camera_dir)
        return True

    @Slot(int, int)
    def _on_gps_written(self, success: int, total: int) -> None:
        self.append_log(f" -> 手動GPS付与: {total} 枚中 {success} 枚に位置を書き込みました")
        self.refresh_counts()

    @Slot(object)
    def _on_step_started(self, step: StepInfo) -> None:
        self._running_step = step
        page = self.step_pages[step.key]
        page.set_status("実行中…")
        page.progress_widget.hide()
        self.statusBar().showMessage(f"{step.label} を実行中…")
        self._update_controls()

    @Slot(str, int, int, str)
    def _on_progress(self, label: str, current: int, total: int, name: str) -> None:
        if self._running_step is not None:
            self.step_pages[self._running_step.key].show_progress(label, current, total, name)

    @Slot(object, bool)
    def _on_step_finished(self, step: StepInfo, ok: bool) -> None:
        self._running_step = None
        page = self.step_pages[step.key]
        page.set_status("完了" if ok else "失敗", alert=not ok)
        self.statusBar().showMessage(f"{step.label}: {'完了' if ok else '失敗'}")
        self.refresh_counts()

    # ---- その他 ----
    def current_step(self) -> StepInfo:
        """選んでいる駅のステップ。"""
        return STEPS[self.pages.currentIndex()]

    def select_step(self, index: int) -> None:
        """駅を選ぶ（路線図をクリックしたのと同じ）。"""
        self.route_map.set_current_index(index)

    def append_log(self, message: str) -> None:
        """ログ欄に1行追加する。"""
        self.log_view.append_line(message)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.runner.is_running():
            answer = QMessageBox.question(
                self, "実行中です",
                "処理の途中です。終わるまで待ってから閉じます。よろしいですか？",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.runner.wait(10 * 60 * 1000)
        self.manual_gps_panel.shutdown()
        event.accept()
