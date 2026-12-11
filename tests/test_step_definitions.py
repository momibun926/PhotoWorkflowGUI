"""ステップの宣言（application/steps.py）: 欄・まとめ・結果の出し方。Qt なしで確かめる。"""

from types import SimpleNamespace

import pytest

from photoworkflow_gui.application.steps import (
    DEFINITIONS, FOLDER, FieldSpec, Outcome, StepDefinition, count, definition,
)
from photoworkflow_gui.core.events import (
    CopyResult, ExifExportResult, FrameResult, GpsTagResult, GpxImportResult, StepResult,
)
from photoworkflow_gui.core.steps import STEPS


def test_definitions_follow_steps():
    assert [d.info for d in DEFINITIONS] == list(STEPS)
    assert definition("frame").run_text == "実行"
    assert definition("manual_gps").run_text == "地図で開く"
    with pytest.raises(KeyError):
        definition("nothing")


@pytest.mark.parametrize("d", DEFINITIONS, ids=lambda d: d.key)
def test_field_keys_and_summary_names_are_unique(d: StepDefinition):
    keys = [f.key for f in d.fields(None)]
    assert len(keys) == len(set(keys))
    names = [s.name for s in d.summary]
    assert len(names) == len(set(names))


def test_copy_fields_follow_config():
    config = SimpleNamespace(config={"copy_targets": [{"name": "amazon", "path": "a"}, {"name": "nas", "path": "b"}]})
    fields = definition("copy").fields(config)
    assert [f.key for f in fields] == [
        "directories.from_camera", "directories.base", "copy_targets.0.path", "copy_targets.1.path",
        "directories.to_note", "copy.trash_sources"]
    assert fields[2] == FieldSpec(FOLDER, "JPEGバックアップ（amazon）", "copy_targets.0.path")
    assert len(definition("copy").fields(None)) == 4


def test_frame_choices_come_from_catalog():
    choices = definition("frame").fields(None)[1].choices()
    assert ("Standard（standard.yaml）", "standard.yaml") in choices


def test_outcome_values_match_summary_names():
    results = {
        "gpx_import": GpxImportResult(new=3),
        "gps_tag": GpsTagResult(updated=1, not_tagged=2, reasons={"GPX の範囲外": 2}),
        "copy": CopyResult(jpeg_copied=1200, jpeg_total=1200, raw_copied=3, raw_total=4, trash_sources=False),
        "exif_export": ExifExportResult(written=5),
        "frame": FrameResult(created=2, skipped=1),
    }
    for key, result in results.items():
        d = definition(key)
        outcome = d.describe(result)
        assert set(outcome.values) <= {s.name for s in d.summary}, key
        assert outcome.detail, key


def test_outcomes():
    assert definition("gpx_import").describe(GpxImportResult(new=3)).detail == "（新規 3 件）"
    gps = definition("gps_tag").describe(GpsTagResult(not_tagged=2, reasons={"GPX の範囲外": 2}))
    assert gps.warnings == ("2 枚に位置情報を付けられませんでした（GPX の範囲外 2）",)
    copy = definition("copy").describe(CopyResult(jpeg_copied=1200, jpeg_total=1200, trash_sources=False))
    assert copy.values["jpeg"] == "1,200 / 1,200"
    assert copy.values["trashed"] == "残しました"
    frame = definition("frame").describe(FrameResult(created=2, skipped=1))
    assert frame == Outcome({"created": "2", "skipped": "1"}, "（新しく作成 2）")


def test_describe_ignores_missing_or_other_results():
    assert definition("frame").describe(None) == Outcome()
    assert definition("frame").describe(CopyResult()) == Outcome()
    assert definition("manual_gps").describe(StepResult()) == Outcome()


def test_count():
    assert count(2567) == "2,567"
    assert count(None) == "–"


def test_font_choices_come_from_fonts_folder():
    from photoworkflow_gui.application.steps import FRAME_FONT

    fields = definition("frame").fields(None)
    font = next(f for f in fields if f.key == "frame.font")
    choices = font.choices()
    assert choices[0] == FRAME_FONT == ("フレームのまま", "")
    assert ("Rubik", "Rubik") in choices and ("Sofia Sans", "Sofia Sans") in choices
