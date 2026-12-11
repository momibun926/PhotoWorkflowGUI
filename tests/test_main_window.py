"""メイン画面の確認: 6枚のカード、設定の読み込み、欄の変更、ステップの実行。"""

import json

from conftest import requires_exiftool, write_jpeg

from photoworkflow_gui.core.steps import STEPS
from photoworkflow_gui.ui.main_window import MainWindow


def _write_config(tmp_path, **extra):
    data = {
        "directories": {
            "base": str(tmp_path / "base"),
            "from_camera": str(tmp_path / "from_camera"),
            "to_note": str(tmp_path / "to_note"),
        },
        "external_tools": {"exiftool": "exiftool", "flame_config": "standard.yaml"},
        "copy_targets": [{"name": "to_amazon", "path": str(tmp_path / "to_amazon")}],
    }
    data.update(extra)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_six_cards_in_order(qtbot):
    window = MainWindow(load_config=False)
    qtbot.addWidget(window)

    assert list(window.cards) == [s.key for s in STEPS]
    titles = [c.step.short_label for c in window.cards.values()]
    assert titles == ["位置情報ファイル取り込み", "位置情報書き込み", "手動GPS情報付与",
                      "写真整理・コピー", "EXIF抽出・書き出し", "フレーム付与"]
    assert window.cards["manual_gps"].run_button.text() == "地図で開く"


def test_missing_config_disables_run(qtbot, tmp_path):
    window = MainWindow(config_path=tmp_path / "nothing.json")
    qtbot.addWidget(window)

    assert window.config is None
    assert "見つかりません" in window.log_panel.text()
    assert all(not c.run_button.isEnabled() for c in window.cards.values())


def test_fields_show_config_values_and_changes(qtbot, tmp_path):
    (tmp_path / "from_camera").mkdir()
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    window.wait_for_scan()

    copy = window.cards["copy"]
    values = copy.overrides()
    assert values["directories.from_camera"] == str(tmp_path / "from_camera")
    assert values["copy_targets.0.path"] == str(tmp_path / "to_amazon")
    assert values["copy.trash_sources"] is True
    assert not window.unsaved_badge.isVisibleTo(window)

    # 5 の元フォルダだけを変えると、そのカードだけが変わり「変更あり」になる
    exif = window.cards["exif_export"]
    exif.fields[0].set_value(str(tmp_path / "blog"))
    assert exif.fields[0].is_changed()
    assert window.unsaved_badge.isVisibleTo(window)
    assert window.cards["frame"].overrides()["directories.to_note"] == str(tmp_path / "to_note")
    exif.fields[0].revert()
    assert not window.unsaved_badge.isVisibleTo(window)


def test_steps_needing_source_are_disabled_without_from_camera(qtbot, tmp_path):
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)

    assert not window.cards["gps_tag"].run_button.isEnabled()
    assert "取り込み元フォルダがありません" in window.cards["gps_tag"].notice.text()
    assert window.cards["exif_export"].run_button.isEnabled()


@requires_exiftool
def test_run_copy_keeps_sources_when_chosen(qtbot, tmp_path):
    src = tmp_path / "from_camera"
    src.mkdir()
    write_jpeg(src / "a.jpg", DateTimeOriginal="2026:12:01 10:00:00")
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    window.wait_for_scan()

    card = window.cards["copy"]
    card.fields[-1].set_value(False)   # コピー後の元ファイル: そのまま残す
    with qtbot.waitSignal(window.runner.finished, timeout=20000):
        assert window.run_step("copy")
        assert not window.cards["frame"].run_button.isEnabled()  # 実行中は他を押せない

    assert (tmp_path / "to_note" / "a.jpg").exists()
    assert (tmp_path / "to_amazon" / "a.jpg").exists()
    assert (src / "a.jpg").exists()   # 残っている
    assert card.state == "done"
    assert card.kv["jpeg"].text() == "1 / 1"
    assert card.kv["trashed"].text() == "残しました"
    assert "[4] 写真整理・コピー" in window.log_panel.text() and "完了（JPEG 1・RAW 0）" in window.log_panel.text()
    assert "【開始】写真整理・コピー" in window.detail_dialog.view.toPlainText()
    assert card.run_button.text() == "もう一度実行"


@requires_exiftool
def test_run_exif_export_with_changed_folder(qtbot, tmp_path):
    blog = tmp_path / "blog"
    blog.mkdir()
    write_jpeg(blog / "x.jpg", Model="NIKON Z 6_3")
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    window.wait_for_scan()

    card = window.cards["exif_export"]
    card.fields[0].set_value(str(blog))
    with qtbot.waitSignal(window.runner.finished, timeout=20000):
        assert window.run_step("exif_export")
    assert (blog / "exif_data" / "exif_list.tsv").exists()
    assert card.kv["written"].text() == "1"
    assert window.open_tsv_button.isEnabled()


@requires_exiftool
def test_gps_counts_shown_for_cards_2_and_3(qtbot, tmp_path):
    src = tmp_path / "from_camera"
    src.mkdir()
    write_jpeg(src / "a.jpg")
    write_jpeg(src / "b.jpg", GPSLatitude="35.0", GPSLatitudeRef="N", GPSLongitude="135.0", GPSLongitudeRef="E")
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: window.cards["gps_tag"].kv["targets"].text() == "2", timeout=20000)

    assert window.cards["gps_tag"].kv["with"].text() == "1"
    assert window.missing_link.text() == "1 → 手動で付ける"
    assert window.target_missing.text() == "位置情報なし（1）"
    assert window.cards["manual_gps"].kv["remaining"].text() == "1"


def test_cards_start_folded(qtbot, tmp_path):
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    window.wait_for_scan()

    assert not any(c.expanded for c in window.cards.values())
    copy = window.cards["copy"]
    assert not copy.expanded
    copy.toggle_button.click()
    assert copy.expanded
    # たたんだカードでも、変えた欄があれば見出しに「変更あり」を出す
    frame = window.cards["frame"]
    frame.fields[0].set_value(str(tmp_path / "x"))
    assert frame.changed_mark.isVisibleTo(frame)
    # 実行できない理由は、たたんだままでも見出しの行に出る
    assert "取り込み元フォルダがありません" in window.cards["gps_tag"].summary.text()


def test_app_icon_files_exist(qtbot):
    from photoworkflow_gui.app import ICON_DIR, app_icon

    for name in ("app_icon.svg", "app_icon.png", "app_icon.ico"):
        assert (ICON_DIR / name).is_file()
    assert not app_icon().isNull()


def _finish_step(qtbot, window, key, result, notices=(), ok=True):
    """ステップを実行せずに、処理から届く notice と result を流して、終わったときの画面を作る。"""
    from photoworkflow_gui.core.steps import step_by_key

    step = step_by_key(key)
    window._on_step_started(step)
    for level, text in notices:
        window.sink.notice(level, text)
    if result is not None:
        window.sink.result(result)
    window._on_step_finished(step, ok)
    return window.cards[key]


def test_result_fills_card_and_log(qtbot, tmp_path):
    from photoworkflow_gui.core.events import CopyResult, FrameResult, Level

    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)

    card = _finish_step(qtbot, window, "frame", FrameResult(created=3, skipped=2),
                        notices=[(Level.WARNING, "ロゴが見つかりません")])
    assert card.state == "done"
    assert card.kv["created"].text() == "3" and card.kv["skipped"].text() == "2"
    log = window.log_panel.text()
    assert "[6] [警告] ロゴが見つかりません" in log
    assert "完了（新しく作成 3）" in log

    card = _finish_step(qtbot, window, "copy", CopyResult(jpeg_copied=1, jpeg_total=1, unknown_date=2))
    assert card.state == "attention"
    assert card.kv["unknown"].text() == "2"
    assert isinstance(window.results["copy"], CopyResult)


def test_failed_step_and_error_notice(qtbot, tmp_path):
    from photoworkflow_gui.core.events import Level

    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    card = _finish_step(qtbot, window, "gps_tag", None, notices=[(Level.ERROR, "書き込めませんでした")], ok=False)
    assert card.state == "failed"
    assert "[2] [エラー] 書き込めませんでした" in window.log_panel.text()


def test_last_gpx_import_result_is_shown_in_summary(qtbot, tmp_path):
    from photoworkflow_gui.core.events import GpxImportResult

    src = tmp_path / "from_camera"
    src.mkdir()
    (src / "t.gpx").write_text("<gpx/>", encoding="utf-8")
    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    card = _finish_step(qtbot, window, "gpx_import", GpxImportResult(new=1))
    window.wait_for_scan()
    assert card.kv["files"].text() == "1 件（新規 1）"
