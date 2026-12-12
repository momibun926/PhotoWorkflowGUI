"""ステップを別スレッドで実行し、表示を画面へ流す。

処理（core/workflow.run_step）は時間がかかるため、画面が固まらないよう BackgroundTask で動かす。
処理の表示と結果（core/events.StepEvents）は Qt のシグナルになり、画面側のスレッドで受け取る。
"""

import logging

from PySide6.QtCore import QObject, Signal, Slot

from photoworkflow_gui.core.events import Level, StepResult
from photoworkflow_gui.core.steps import StepInfo
from photoworkflow_gui.core.workflow import WorkflowContext, run_step
from photoworkflow_gui.ui.background import BackgroundTask

logger = logging.getLogger(__name__)


class SignalSink(QObject):
    """処理の表示と結果を Qt のシグナルに変える（events.StepEvents の受け手）。"""

    line_written = Signal(str)
    notice_posted = Signal(str, str)   # (info / warning / error, 文)
    progress_changed = Signal(str, int, int, str)
    progress_ended = Signal(str)
    result_reported = Signal(object)   # StepResult
    log_record = Signal(str, str)   # (warning / error, 文)

    def line(self, text: str) -> None:
        self.line_written.emit(text)

    def notice(self, level: Level, text: str) -> None:
        self.notice_posted.emit(Level(level).value, text)

    def progress(self, label: str, current: int, total: int, name: str) -> None:
        self.progress_changed.emit(label, current, total, name)

    def progress_end(self, label: str) -> None:
        self.progress_ended.emit(label)

    def result(self, result: StepResult) -> None:
        self.result_reported.emit(result)


class QtLogHandler(logging.Handler):
    """ログ（WARNING 以上）を画面のログ欄へ流す。"""

    def __init__(self, sink: SignalSink) -> None:
        super().__init__()
        self._sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        """警告以上のログを、画面のスレッドへシグナルで渡す。"""
        try:
            text = self.format(record)
        except Exception:  # noqa: BLE001 ログの失敗で処理を止めない
            self.handleError(record)
            return
        level = "error" if record.levelno >= logging.ERROR else "warning"
        self._sink.log_record.emit(level, text)


class StepRunner(QObject):
    """ステップを1つずつ別スレッド（BackgroundTask）で実行する。実行中に次の実行はできない。"""

    started = Signal(object)            # StepInfo
    finished = Signal(object, bool)     # StepInfo, 成功したか

    def __init__(self, sink: SignalSink, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.sink = sink
        self._task: BackgroundTask | None = None
        self._step: StepInfo | None = None
        self._ok = False

    def is_running(self) -> bool:
        return self._task is not None

    def start(self, ctx: WorkflowContext, step: StepInfo) -> bool:
        """実行を始める。既に実行中なら何もせず False。"""
        if self.is_running():
            return False

        def work() -> bool:
            try:
                return run_step(ctx, step)
            except Exception:  # noqa: BLE001 run_step の外で起きた想定外のエラー
                logger.error("%s: 予期しないエラー", step.key, exc_info=True)
                return False

        self._step = step
        self._ok = False
        self._task = BackgroundTask(work, self, sink=self.sink)
        self._task.done.connect(self._on_done)
        self._task.finished.connect(self._on_finished)
        self._task.start()
        self.started.emit(step)
        return True

    def wait(self, msecs: int = 30000) -> bool:
        """実行が終わるまで待つ（アプリを閉じるとき用）。"""
        return self._task.wait(msecs) if self._task is not None else True

    @Slot(object)
    def _on_done(self, ok: object) -> None:
        self._ok = bool(ok)

    @Slot()
    def _on_finished(self) -> None:
        step, ok = self._step, self._ok
        self._task = self._step = None
        self.finished.emit(step, ok)
