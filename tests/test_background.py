"""別スレッドの処理（BackgroundTask）: 結果・エラー・途中の知らせ・中止・処理の表示の受け手。"""

import threading

from photoworkflow_gui.core import console
from photoworkflow_gui.ui.background import BackgroundTask


def _run(qtbot, task):
    with qtbot.waitSignal(task.finished, timeout=10000):
        task.start()


def test_done_and_finished(qtbot):
    got = []
    task = BackgroundTask(lambda: threading.current_thread() is not threading.main_thread())
    task.done.connect(got.append)
    _run(qtbot, task)
    assert got == [True]


def test_failed(qtbot):
    def broken():
        raise ValueError("こわれた")

    got = []
    task = BackgroundTask(broken)
    task.failed.connect(got.append)
    _run(qtbot, task)
    assert got == ["こわれた"]


def test_progress_and_cancel(qtbot):
    started = threading.Event()
    go = threading.Event()

    def work(control):
        control.report(1)
        started.set()
        go.wait(5)
        if control.cancelled:
            return "中止"
        control.report(2)
        return "最後まで"

    progress, done = [], []
    task = BackgroundTask(work, controlled=True)
    task.progress.connect(progress.append)
    task.done.connect(done.append)
    with qtbot.waitSignal(task.finished, timeout=10000):
        task.start()
        assert started.wait(5)
        task.cancel()
        go.set()
    assert progress == [1]
    assert done == ["中止"]


def test_sink_receives_console_output(qtbot):
    class Sink:
        def __init__(self):
            self.lines = []

        def line(self, text):
            self.lines.append(text)

        def notice(self, level, text):
            pass

        def progress(self, *args):
            pass

        def progress_end(self, label):
            pass

        def result(self, result):
            pass

    sink = Sink()
    task = BackgroundTask(lambda: console.message("こんにちは"), sink=sink)
    _run(qtbot, task)
    assert any("こんにちは" in line for line in sink.lines)
    assert console._sink is None  # 終わったら受け手を外す
