"""画面を止めずに、時間のかかる処理を別スレッドで1回動かす。

使い方:
    task = BackgroundTask(lambda: 数える(), parent=self)
    task.done.connect(結果を受け取る)      # 戻り値
    task.failed.connect(理由を受け取る)    # 例外の文字列
    task.start()
"""

from typing import Any, Callable, Optional

from PySide6.QtCore import QCoreApplication, QElapsedTimer, QObject, Qt, QThread, Signal, Slot


class _Worker(QObject):
    done = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, func: Callable[[], Any]) -> None:
        super().__init__()
        self.func = func

    @Slot()
    def run(self) -> None:
        try:
            self.done.emit(self.func())
        except Exception as e:  # noqa: BLE001  画面側で理由を扱う
            self.failed.emit(str(e))
        finally:
            self.finished.emit()


class BackgroundTask(QObject):
    """func を別スレッドで1回動かす。結果は done / failed、どちらの後にも finished が届く。"""

    done = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, func: Callable[[], Any], parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._thread = QThread(self)
        self._worker = _Worker(func)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.done.connect(self.done)
        self._worker.failed.connect(self.failed)
        # 終わったらスレッドを止める（画面側が wait で待っているときも止まるよう、動いたスレッドで止める）
        self._worker.finished.connect(self._thread.quit, Qt.ConnectionType.DirectConnection)
        self._thread.finished.connect(self._on_thread_finished)
        self._running = False

    def start(self) -> None:
        self._running = True
        self._thread.start()

    def is_running(self) -> bool:
        return self._running

    def wait(self, msecs: int = 30000) -> None:
        """終わって結果が届くまで待つ（テストと、閉じるとき用）。"""
        timer = QElapsedTimer()
        timer.start()
        while self._running and timer.elapsed() < msecs:
            self._thread.wait(20)
            QCoreApplication.processEvents()

    @Slot()
    def _on_thread_finished(self) -> None:
        self._worker.deleteLater()
        self._running = False
        self.finished.emit()
        self.deleteLater()
