"""画面を止めずに、時間のかかる処理を別スレッドで1回動かす（アプリの別スレッドはすべてこれを使う）。

処理（core・application）は普通の関数のままにし、ここが QThread で回して結果を Qt のシグナルに変える。

使い方:
    task = BackgroundTask(lambda: 数える(), parent=self)
    task.done.connect(結果を受け取る)      # 戻り値
    task.failed.connect(理由を受け取る)    # 例外の文字列
    task.finished.connect(後片付け)        # done / failed のどちらの後にも届く
    task.start()

途中の知らせや中止が要る処理は、TaskControl を受け取る関数にして controlled=True で渡す。
    def 読み込む(control):
        for ...:
            if control.cancelled: break
            control.report(何か)             # → task.progress
    task = BackgroundTask(読み込む, parent=self, controlled=True)
    task.cancel()                           # control.cancelled が True になる

処理の表示（core/events.StepEvents）を受け取るなら sink を渡す。動いている間だけ console の受け手になる。

finished のあと、BackgroundTask は自分を消す（deleteLater）。使う側は finished で参照を捨てる。
"""

import logging
from typing import Any, Callable, Optional

from PySide6.QtCore import QCoreApplication, QElapsedTimer, QObject, Qt, QThread, Signal, Slot

from photoworkflow_gui.core import console

logger = logging.getLogger(__name__)


class TaskControl:
    """別スレッドの処理から、途中の知らせ（report）と中止の確認（cancelled）をするための窓口。"""

    def __init__(self, report: Callable[[Any], None]) -> None:
        self._report = report
        self._cancelled = False

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def cancel(self) -> None:
        self._cancelled = True

    def report(self, value: Any) -> None:
        """途中の知らせを画面へ送る（BackgroundTask.progress になる）。"""
        self._report(value)


class _Worker(QObject):
    """別スレッドで func を動かす係。結果・エラー・進み具合をシグナルで画面のスレッドへ渡す。"""
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object)
    finished = Signal()

    def __init__(self, func: Callable[..., Any], controlled: bool, sink: Any) -> None:
        super().__init__()
        self.func = func
        self.controlled = controlled
        self.sink = sink
        self.control = TaskControl(self.progress.emit)

    @Slot()
    def run(self) -> None:
        """func を実行する（別スレッドで呼ばれる）。sink があれば、その間の表示を画面へ流す。"""
        if self.sink is not None:
            console.set_sink(self.sink)
        try:
            self.done.emit(self.func(self.control) if self.controlled else self.func())
        except Exception as e:  # noqa: BLE001  画面側で理由を扱う
            logger.debug("別スレッドの処理でエラー", exc_info=True)
            self.failed.emit(str(e))
        finally:
            if self.sink is not None:
                console.set_sink(None)
            self.finished.emit()


class BackgroundTask(QObject):
    """func を別スレッドで1回動かす。結果は done / failed、どちらの後にも finished が届く。

    Args:
        func: 動かす関数。controlled なら TaskControl を1つ受け取る
        parent: 親（画面）
        controlled: func に TaskControl を渡す（途中の知らせ・中止）
        sink: 動いている間、console の受け手にするもの（events.StepEvents）
    """

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object)
    finished = Signal()

    def __init__(self, func: Callable[..., Any], parent: Optional[QObject] = None, *,
                 controlled: bool = False, sink: Any = None) -> None:
        """func: 別スレッドで動かす処理。controlled なら止めるための control を引数に渡す。
        sink: 処理中の表示（console）を受け取る先。
        """
        super().__init__(parent)
        self._thread = QThread(self)
        self._worker = _Worker(func, controlled, sink)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.done.connect(self.done)
        self._worker.failed.connect(self.failed)
        self._worker.progress.connect(self.progress)
        # 終わったらスレッドを止める（画面側が wait で待っているときも止まるよう、動いたスレッドで止める）
        self._worker.finished.connect(self._thread.quit, Qt.ConnectionType.DirectConnection)
        # worker は deleteLater しない（スレッドの終わりと画面側の削除がぶつかるため）。
        # 親を持たないので、BackgroundTask の Python 側の参照がなくなったときに消える
        self._thread.finished.connect(self._on_thread_finished)
        self._running = False

    def start(self) -> None:
        self._running = True
        self._thread.start()

    def is_running(self) -> bool:
        return self._running

    def cancel(self) -> None:
        """中止を頼む（controlled の処理が control.cancelled を見て止まる）。"""
        self._worker.control.cancel()

    def wait(self, msecs: int = 30000) -> bool:
        """終わって結果が届くまで待つ（テストと、閉じるとき用）。終わっていれば True。"""
        timer = QElapsedTimer()
        timer.start()
        while self._running and timer.elapsed() < msecs:
            self._thread.wait(20)
            QCoreApplication.processEvents()
        return not self._running

    @Slot()
    def _on_thread_finished(self) -> None:
        self._running = False
        self.finished.emit()
        self.deleteLater()
