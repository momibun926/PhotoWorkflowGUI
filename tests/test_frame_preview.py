"""フレームのプレビュー。"""

from conftest import requires_exiftool, write_jpeg
from test_main_window import _write_config

from photoworkflow_gui.core.config_manager import APP_DIR
from photoworkflow_gui.core.frame_preview import render_preview
from photoworkflow_gui.ui.main_window import MainWindow


def test_render_sample_adds_frame():
    img, note = render_preview(APP_DIR / "frames" / "standard.yaml", None)
    assert "見本" in note
    assert img.height > 1000  # 見本 1500x1000 に余白が付く


def test_preview_note_tells_overflow(tmp_path):
    import yaml

    from conftest import FIXTURES

    data = yaml.safe_load((FIXTURES / "right_bottom.yaml").read_text(encoding="utf-8"))
    data["margins"]["right"] = 0.05
    path = tmp_path / "narrow.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    _, note = render_preview(path, None)
    assert "見本" in note and "はみ出しています" in note


@requires_exiftool
def test_preview_uses_photos_and_writes_nothing(qtbot, tmp_path):
    note_dir = tmp_path / "to_note"
    note_dir.mkdir()
    write_jpeg(note_dir / "a.jpg", size=(900, 600), Model="TEST CAM", ISO=400)
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    window.wait_for_scan()

    dialog = window.show_frame_preview()
    assert dialog.photo().name == "a.jpg"
    dialog.wait()
    assert dialog._pixmap is not None and not dialog._pixmap.isNull()
    assert sorted(p.name for p in note_dir.iterdir()) == ["a.jpg"]  # ファイルは作らない

    # 別のフレームを選んで「このフレームを使う」→ カードの欄が変わる
    dialog.frame_combo.setCurrentIndex(dialog.frame_combo.findData("black.yaml"))
    dialog.wait()
    dialog.use_button.click()
    frame_field = next(f for f in window.cards["frame"].fields if f.key == "external_tools.flame_config")
    assert frame_field.value() == "black.yaml"
    assert frame_field.is_changed()


@requires_exiftool
def test_preview_uses_the_card_font(qtbot, tmp_path):
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    window.wait_for_scan()
    card = window.cards["frame"]
    font = next(f for f in card.fields if f.key == "frame.font")
    assert font.value() == ""                       # 既定は「フレームのまま」
    font.set_value("Sofia Sans")
    dialog = window.show_frame_preview()
    dialog.wait()
    assert dialog.config.get("frame.font") == "Sofia Sans"
    assert window.config.get("frame.font") is None  # 元の設定は変えない
