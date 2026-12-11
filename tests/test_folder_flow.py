"""フォルダの流れ（説明用の画面）。"""

import os

from test_main_window import _write_config

from photoworkflow_gui.ui.folder_flow import FlowCanvas, FlowValues
from photoworkflow_gui.ui.main_window import MainWindow


def test_flow_shows_current_field_values(qtbot, tmp_path):
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    window.wait_for_scan()
    assert window.flow_button.isEnabled()

    window.cards["exif_export"].fields[0].set_value(str(tmp_path / "blog"))
    values = window.flow_values()
    assert values.from_camera == str(tmp_path / "from_camera")
    assert values.targets == [("バックアップ", str(tmp_path / "to_amazon"))]
    assert values.exif_source == str(tmp_path / "blog")
    assert values.frame_dir_name  # standard.yaml の output.dir_name

    dialog = window.show_folder_flow()
    qtbot.addWidget(dialog)
    text = " ".join(dialog.canvas.box_titles())
    assert str(tmp_path / "to_amazon") in text
    assert os.path.join(str(tmp_path / "blog"), "exif_data") in text
    assert "ゴミ箱" in text


def test_flow_without_trash(qtbot):
    canvas = FlowCanvas(FlowValues(from_camera="C:/a", to_note="C:/n", base="C:/b", trash_sources=False))
    qtbot.addWidget(canvas)
    text = " ".join(canvas.box_titles())
    assert "そのまま残す" in text
    assert "④ の note 用と同じフォルダ" in text


def test_build_flow_values_from_card_values(make_config):
    from photoworkflow_gui.core.folder_flow import build_flow_values, copy_target_fields, target_name

    config = make_config(copy_targets=[{"name": "amazon", "path": "C:/a"}, {"name": "nas", "path": "C:/n"}],
                         external_tools={"exiftool": "exiftool", "flame_config": "standard.yaml"})
    assert copy_target_fields(config) == [("JPEGバックアップ（amazon）", "copy_targets.0.path"),
                                          ("JPEGバックアップ（nas）", "copy_targets.1.path")]
    assert target_name("JPEGバックアップ（amazon）") == "バックアップ amazon"
    values = build_flow_values({
        "copy": {"directories.from_camera": "C:/cam", "copy_targets.0.path": "D:/amz", "copy.trash_sources": False},
        "frame": {"directories.to_note": "C:/note", "external_tools.flame_config": "standard.yaml"},
    }, config)
    assert values.from_camera == "C:/cam"
    assert values.targets == [("バックアップ amazon", "D:/amz"), ("バックアップ nas", "")]
    assert values.trash_sources is False
    assert values.frame_source == "C:/note"
    assert values.frame_dir_name == "processed_photos_standard"
