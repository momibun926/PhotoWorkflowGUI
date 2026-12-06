"""メインウィンドウが起動し、路線図から駅を切り替えられることの確認。"""

from PySide6.QtCore import QPoint, Qt

from photoworkflow_gui.core.steps import STEPS
from photoworkflow_gui.ui.main_window import MainWindow


def test_main_window_shows_all_steps(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    assert len(STEPS) == 6
    assert window.pages.count() == len(STEPS)
    assert window.current_step().key == "gpx_import"


def test_select_step_switches_page(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    window.select_step(5)
    assert window.route_map.current_index() == 5
    assert window.current_step().key == "frame"


def test_click_station_on_route_map(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    center = window.route_map.station_center(3).toPoint()
    qtbot.mouseClick(window.route_map, Qt.MouseButton.LeftButton, pos=QPoint(center))
    assert window.current_step().key == "copy"


def test_append_log(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    window.append_log("テスト")
    assert "テスト" in window.log_view.toPlainText()
