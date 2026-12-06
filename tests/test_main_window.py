"""メインウィンドウが起動し、ステップを切り替えられることの確認。"""

from photoworkflow_gui.core.steps import STEPS
from photoworkflow_gui.ui.main_window import MainWindow


def test_main_window_shows_all_steps(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    assert window.step_list.count() == len(STEPS) == 6
    assert window.pages.count() == len(STEPS)
    assert window.pages.currentIndex() == 0


def test_selecting_step_switches_page(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    window.step_list.setCurrentRow(5)
    assert window.pages.currentIndex() == 5
    assert window.pages.currentWidget().step.key == "frame"


def test_append_log(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    window.append_log("テスト")
    assert "テスト" in window.log_view.toPlainText()
