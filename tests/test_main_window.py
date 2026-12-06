"""メインウィンドウの確認: 路線図での切り替え、設定の読み込み、ステップの実行。"""

import json

from PySide6.QtCore import QPoint, Qt

from photoworkflow_gui.core.steps import STEPS
from photoworkflow_gui.ui.main_window import MainWindow


def _write_config(tmp_path, **dirs):
    data = {
        "directories": {
            "base": str(tmp_path / "base"),
            "from_camera": str(tmp_path / "from_camera"),
            "to_note": str(tmp_path / "to_note"),
            **dirs,
        },
        "external_tools": {"exiftool": "exiftool", "flame_config": "standard.yaml"},
        "copy_targets": [],
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_main_window_shows_all_steps(qtbot):
    window = MainWindow(load_config=False)
    qtbot.addWidget(window)

    assert len(STEPS) == 6
    assert window.pages.count() == len(STEPS)
    assert window.current_step().key == "gpx_import"


def test_select_step_switches_page(qtbot):
    window = MainWindow(load_config=False)
    qtbot.addWidget(window)

    window.select_step(5)
    assert window.route_map.current_index() == 5
    assert window.current_step().key == "frame"


def test_click_station_on_route_map(qtbot):
    window = MainWindow(load_config=False)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    center = window.route_map.station_center(3).toPoint()
    qtbot.mouseClick(window.route_map, Qt.MouseButton.LeftButton, pos=QPoint(center))
    assert window.current_step().key == "copy"


def test_missing_config_disables_run(qtbot, tmp_path):
    window = MainWindow(config_path=tmp_path / "nothing.json")
    qtbot.addWidget(window)

    assert window.ctx is None
    assert "見つかりません" in window.log_view.toPlainText()
    assert all(not p.run_button.isEnabled() for p in window.step_pages.values())


def test_config_loaded_counts_and_buttons(qtbot, tmp_path):
    (tmp_path / "from_camera").mkdir()
    (tmp_path / "from_camera" / "a.jpg").write_bytes(b"")
    (tmp_path / "from_camera" / "b.nef").write_bytes(b"")
    (tmp_path / "from_camera" / "c.gpx").write_text("")
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)

    assert window.ctx is not None
    assert "JPEG 1・RAW 1・GPX 1" in window.counts_label.text()
    assert window.step_pages["copy"].run_button.isEnabled()
    # 手動GPS付与は「写真を読み込む」ボタンになる
    assert window.step_pages["manual_gps"].run_button.isEnabled()
    assert window.step_pages["manual_gps"].run_button.text() == "写真を読み込む"


def test_steps_needing_source_are_disabled_without_from_camera(qtbot, tmp_path):
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)

    assert not window.step_pages["gps_tag"].run_button.isEnabled()
    assert window.step_pages["exif_export"].run_button.isEnabled()
    assert "単独で実行できます" in window.counts_label.text()


def test_run_step_in_thread_shows_output_in_log(qtbot, tmp_path):
    """GPX取り込み（source_dir 未設定なら何もしない）を実行し、表示がログ欄に出ることを確かめる。"""
    (tmp_path / "from_camera").mkdir()
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    step = STEPS[0]

    with qtbot.waitSignal(window.runner.finished, timeout=10000) as blocker:
        assert window.run_step(step)
        assert not window.step_pages["copy"].run_button.isEnabled()  # 実行中は他も押せない
    finished_step, ok = blocker.args
    assert finished_step.key == "gpx_import"
    text = window.log_view.toPlainText()
    assert "【開始】GPX取り込み" in text
    assert window.step_pages["gpx_import"].status_label.text() in ("完了", "失敗")
    assert window.step_pages["copy"].run_button.isEnabled()


def test_append_log(qtbot):
    window = MainWindow(load_config=False)
    qtbot.addWidget(window)

    window.append_log("テスト")
    assert "テスト" in window.log_view.toPlainText()
