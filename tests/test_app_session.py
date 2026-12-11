"""アプリの状態（AppSession）。画面なしで、設定の読み込み・保存した設定・実行できるかの判定を確かめる。"""

from unittest import mock

from photoworkflow_gui.application.session import CONFIG_ITEM, AppSession
from photoworkflow_gui.core import workflow
from photoworkflow_gui.core.events import GpxImportResult, ManualGpsResult
from photoworkflow_gui.core.presets import Preset, PresetStore


def _session(make_config, tmp_path, **extra):
    config = make_config(**extra)
    session = AppSession()
    assert session.load_config(config.config_path)
    return session


def test_missing_config(tmp_path):
    session = AppSession()
    assert not session.load_config(tmp_path / "nothing.json")
    assert session.config is None and "見つかりません" in session.config_error
    assert session.unavailable_reason() == session.config_error
    check = session.check("frame", {})
    assert not check.ok and check.reason == session.config_error


def test_saved_values_overlay_preset(make_config, tmp_path):
    session = _session(make_config, tmp_path)
    keys = ["directories.to_note", "copy.trash_sources"]
    assert session.saved_values("exif_export", keys) == {
        "directories.to_note": str(tmp_path / "to_note"), "copy.trash_sources": True}
    PresetStore(tmp_path / "presets").save(Preset(name="ブログ", values={"exif_export": {"directories.to_note": "D:/blog"}}))
    assert session.preset_names() == ["ブログ"]
    assert session.select_preset("ブログ") and session.current_name() == "ブログ"
    assert session.saved_values("exif_export", keys)["directories.to_note"] == "D:/blog"
    assert session.saved_values("frame", keys)["directories.to_note"] == str(tmp_path / "to_note")
    session.select_preset(None)
    assert session.current_name() == CONFIG_ITEM


def test_startup_preset_is_selected_on_load(make_config, tmp_path):
    make_config()
    PresetStore(tmp_path / "presets").save(Preset(name="いつもの", startup=True))
    session = AppSession()
    session.load_config(tmp_path / "config.json")
    assert session.current_name() == "いつもの"


def test_save_and_rename_presets(make_config, tmp_path):
    session = _session(make_config, tmp_path)
    values = {"exif_export": {"directories.to_note": "D:/blog"}, "frame": {"frame.overwrite_existing": True}}
    preset = session.save_preset_as(values, "A", include=["folders"])
    assert session.current_preset is preset and preset.path.is_file()
    assert preset.values == {"exif_export": {"directories.to_note": "D:/blog"}}   # 区分 folders の値だけ
    session.save_preset({"exif_export": {"directories.to_note": "E:/new"}})
    assert PresetStore(tmp_path / "presets").find("A").values["exif_export"]["directories.to_note"] == "E:/new"

    store = session.store
    store.save(Preset(name="B"))
    assert not session.presets_changed("B", "")     # 使っていない設定の変更
    store.delete("A")
    assert session.presets_changed("A", "")         # 使っていた設定を削除した → config.json の値へ
    assert session.current_preset is None


def test_check_does_not_scan_files(make_config, tmp_path):
    """実行できるかの判定では、取り込み元のファイルを分類しない（欄に1文字打つたびに呼ばれるため）。"""
    (tmp_path / "from_camera").mkdir()
    session = _session(make_config, tmp_path)
    with mock.patch.object(workflow, "categorize_files", side_effect=AssertionError("scanned")):
        check = session.check("copy", {})
        assert check.ok
        missing = session.check("copy", {"directories.from_camera": str(tmp_path / "none")})
    assert not missing.ok and "取り込み元フォルダがありません" in missing.reason
    assert session.check("exif_export", {"directories.from_camera": str(tmp_path / "none")}).ok


def test_results_are_kept_per_step(make_config, tmp_path):
    session = _session(make_config, tmp_path)
    session.record_result("gpx_import", GpxImportResult(new=2))
    session.record_result("frame", None)
    assert session.last_result("gpx_import", GpxImportResult).new == 2
    assert session.last_result("gpx_import", ManualGpsResult) is None
    assert "frame" not in session.results
    assert session.record_manual_gps(ManualGpsResult(written=2, failed=1)) == 2
    assert session.record_manual_gps(ManualGpsResult(written=3)) == 5
    session.load_config(session.config_path)   # 設定を読み直すと結果は消える
    assert session.results == {} and session.manual_gps_written == 0
