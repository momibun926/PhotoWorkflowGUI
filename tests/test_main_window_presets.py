"""メイン画面の設定の保存・切り替え。"""

import json

from test_main_window import _write_config

from photoworkflow_gui.core.presets import Preset, PresetStore
from photoworkflow_gui.application.session import CONFIG_ITEM
from photoworkflow_gui.ui.main_window import MainWindow
from photoworkflow_gui.ui.preset_dialogs import SaveDialog


def _window(qtbot, tmp_path):
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    window.wait_for_scan()
    return window


def test_save_as_creates_preset_and_selects_it(qtbot, tmp_path):
    window = _window(qtbot, tmp_path)
    assert window.preset_combo.currentText() == CONFIG_ITEM
    assert not window.save_button.isEnabled()

    exif = window.cards["exif_export"]
    exif.fields[0].set_value(str(tmp_path / "blog"))
    assert window.save_button.isEnabled()

    dialog = SaveDialog([], name="ブログ用", memo="ブログの写真")
    qtbot.addWidget(dialog)
    assert window.save_preset_as(dialog)

    files = list((tmp_path / "presets").glob("*.json"))
    assert len(files) == 1
    data = json.loads(files[0].read_text(encoding="utf-8"))
    assert data["name"] == "ブログ用"
    assert data["values"]["exif_export"][exif.fields[0].key] == str(tmp_path / "blog")

    # 保存したので「変更あり」は消え、選択欄はその設定になる
    assert window.preset_combo.currentText() == "ブログ用"
    assert not window.unsaved_badge.isVisibleTo(window)
    assert not window.save_button.isEnabled()
    # config.json は書き換えない
    assert str(tmp_path / "blog") not in (tmp_path / "config.json").read_text(encoding="utf-8")


def test_switching_preset_loads_values(qtbot, tmp_path):
    window = _window(qtbot, tmp_path)
    blog = str(tmp_path / "blog")
    key = window.cards["exif_export"].fields[0].key
    PresetStore(tmp_path / "presets").save(Preset(name="ブログ用", values={"exif_export": {key: blog}}))
    window.presets.fill_combo()

    assert window.select_preset("ブログ用")
    assert window.cards["exif_export"].fields[0].value() == blog
    assert not window.cards["exif_export"].fields[0].is_changed()

    assert window.select_preset(None)
    assert window.cards["exif_export"].fields[0].value() != blog
    assert window.preset_combo.currentText() == CONFIG_ITEM


def test_overwrite_current_preset(qtbot, tmp_path):
    window = _window(qtbot, tmp_path)
    PresetStore(tmp_path / "presets").save(Preset(name="A"))
    window.presets.fill_combo()
    window.select_preset("A")

    field = window.cards["exif_export"].fields[0]
    field.set_value(str(tmp_path / "other"))
    assert window.save_preset()
    saved = PresetStore(tmp_path / "presets").find("A")
    # JSON の文字列にすると Windows のパスの \ が \\ になるので、値そのものを比べる
    assert str(tmp_path / "other") in [v for card in saved.values.values() for v in card.values()]
    assert not field.is_changed()


def test_startup_preset_is_used(qtbot, tmp_path):
    config = _write_config(tmp_path)
    blog = str(tmp_path / "blog")
    PresetStore(tmp_path / "presets").save(
        Preset(name="いつもの", startup=True, values={"frame": {"directories.to_note": blog}}))

    window = MainWindow(config_path=config)
    qtbot.addWidget(window)
    window.wait_for_scan()
    assert window.preset_combo.currentText() == "いつもの"
    assert window.cards["frame"].overrides()["directories.to_note"] == blog
    assert "いつもの" in window.log_panel.text()


def test_deleting_current_preset_falls_back(qtbot, tmp_path):
    window = _window(qtbot, tmp_path)
    store = PresetStore(tmp_path / "presets")
    store.save(Preset(name="A"))
    window.presets.fill_combo()
    window.select_preset("A")
    store.delete("A")
    window.presets.on_presets_changed("A", "")
    assert window.current_preset is None
    assert window.preset_combo.currentText() == CONFIG_ITEM
