"""保存した設定（presets フォルダ）の読み書き。"""

import json

import pytest

from photoworkflow_gui.core.presets import Preset, PresetError, PresetStore, category_of, filtered_values


def test_save_list_and_overwrite(tmp_path):
    store = PresetStore(tmp_path / "presets")
    store.save(Preset(name="ブログ用（京都旅行）", memo="メモ",
                      values={"exif_export": {"directories.to_note": "D:/blog"}}))
    store.save(Preset(name="いつもの取り込み"))
    assert [p.name for p in store.list()] == ["いつもの取り込み", "ブログ用（京都旅行）"]

    store.save(Preset(name="ブログ用（京都旅行）", memo="新しいメモ"))
    assert len(store.list()) == 2
    assert store.find("ブログ用（京都旅行）").memo == "新しいメモ"


def test_names_with_unsafe_characters(tmp_path):
    store = PresetStore(tmp_path)
    p = store.save(Preset(name='a/b:c*?'))
    assert p.path.name == "a_b_c__.json"
    assert store.find('a/b:c*?') is not None


def test_startup_is_only_one(tmp_path):
    store = PresetStore(tmp_path)
    store.save(Preset(name="A", startup=True))
    store.save(Preset(name="B", startup=True))
    assert store.startup().name == "B"
    assert not store.find("A").startup
    store.set_startup(None)
    assert store.startup() is None


def test_rename_duplicate_delete(tmp_path):
    store = PresetStore(tmp_path)
    store.save(Preset(name="A", values={"frame": {"frame.overwrite_existing": True}}))
    store.save(Preset(name="B"))
    with pytest.raises(PresetError):
        store.rename("A", "B")
    store.rename("A", "C")
    assert [p.name for p in store.list()] == ["B", "C"]
    dup = store.duplicate("C")
    assert dup.name == "C のコピー" and dup.values == {"frame": {"frame.overwrite_existing": True}}
    store.delete("B")
    assert [p.name for p in store.list()] == ["C", "C のコピー"]


def test_import_file_and_broken_file(tmp_path):
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"name": "持ってきた", "startup": True, "values": {}}), encoding="utf-8")
    store = PresetStore(tmp_path / "presets")
    p = store.import_file(other)
    assert p.name == "持ってきた" and not p.startup
    (tmp_path / "presets" / "broken.json").write_text("{", encoding="utf-8")
    assert [p.name for p in store.list()] == ["持ってきた"]
    with pytest.raises(PresetError):
        store.import_file(tmp_path / "presets" / "broken.json")


def test_categories_filter():
    assert category_of("directories.to_note") == "folders"
    assert category_of("copy_targets.0.path") == "folders"
    assert category_of("gpx_import.source_dir") == "folders"
    assert category_of("gps.camera_clock_offset") == "gps"
    assert category_of("copy.trash_sources") == "copy"
    assert category_of("external_tools.flame_config") == "frame"
    values = {"gps_tag": {"directories.from_camera": "x", "gps.camera_clock_offset": "+00:00:10"}}
    assert filtered_values(values, ["gps"]) == {"gps_tag": {"gps.camera_clock_offset": "+00:00:10"}}
