"""フレームの設定（frame_spec.py）の読み込み・チェックと、フォントの一覧（font_catalog.py）。"""

import copy

import pytest
import yaml

from conftest import FIXTURES, FRAMES, ROOT
from photoworkflow_gui.core.font_catalog import FontCatalog, split_family_style, weight_from_style
from photoworkflow_gui.core.frame_spec import (
    FrameSpecError, LogoItem, TextItem, load_frame_spec, parse_aspect, parse_frame_spec, to_px,
)

BASE = yaml.safe_load((FIXTURES / "top_bottom.yaml").read_text(encoding="utf-8"))


def _parse(edit):
    data = copy.deepcopy(BASE)
    edit(data)
    return parse_frame_spec(data, "t.yaml")


@pytest.mark.parametrize("name", ["standard.yaml", "black.yaml", "top_bottom.yaml", "custom_example.yaml"])
def test_bundled_frames_are_valid(name):
    spec = load_frame_spec(FRAMES / name)
    assert spec.name and spec.output.dir.startswith("processed_photos_")
    # 同梱のフォントがすべて fonts/ にある
    catalog = FontCatalog([ROOT / "fonts"])
    for ref in spec.fonts.values():
        assert catalog.find(ref.family, ref.weight) is not None, ref


def test_structure_of_bundled_frame():
    spec = load_frame_spec(FIXTURES / "standard.yaml")
    assert spec.name == "Standard"
    assert isinstance(spec.blocks[0].items[0], LogoItem)
    assert isinstance(spec.blocks[1].items[0], TextItem)
    assert spec.uses("camera") and not spec.uses("location")


def test_legacy_format_is_rejected(tmp_path):
    legacy = {"fonts": {"bold": ["x.ttf"]}, "layout": {"top": "{camera}", "bottom": ""}, "output": {"dir_name": "x"}}
    with pytest.raises(FrameSpecError, match="古い書き方"):
        parse_frame_spec(legacy, "old.yaml")


@pytest.mark.parametrize("edit, message", [
    (lambda d: d.update(colour="red"), "知らないキー"),
    (lambda d: d["blocks"][0].update(aling="start"), "知らないキー"),
    (lambda d: d["blocks"][0].update(anchor="left"), "anchor"),
    (lambda d: d["blocks"][0].update(area="middle"), "area"),
    (lambda d: d["blocks"][0].update(align="start"), "valign で書きます"),
    (lambda d: d["blocks"][0].update(area="left", valign="start"), "align で書きます"),
    (lambda d: d["blocks"][0].update(area="right", align="left"), "align"),
    (lambda d: d["blocks"][0]["items"][0].update(size="auto"), "長さ"),
    (lambda d: d["margins"].update(top="wide"), "auto"),
    (lambda d: d["blocks"][0].update(rotate=90), "left / right"),
    (lambda d: d["blocks"][0].update(area="left", rotate=45), "rotate"),
    (lambda d: d["blocks"][0]["items"][0].update(font="bold"), "fonts にないフォント"),
    (lambda d: d["blocks"][0]["items"][0].update(color="red"), "colors にない色"),
    (lambda d: d["blocks"][0]["items"][0].update(size="12pt"), "長さ"),
    (lambda d: d["blocks"][2].pop("spacing"), "spacing"),
    (lambda d: d["margins"].update(aspect={"ratio": "1:1", "fill": "left"}), "fill"),
    (lambda d: d["output"].pop("dir"), "dir"),
    (lambda d: d["fonts"]["regular"].update(weight=0), "weight"),
    (lambda d: d.update(scale={"basis": "width"}), "scale.basis"),
    (lambda d: d.update(blocks=[]), "blocks"),
])
def test_errors(edit, message):
    with pytest.raises(FrameSpecError, match=message):
        _parse(edit)


def test_side_area_block():
    spec = _parse(lambda d: d["blocks"][0].update(area="right", align="end", anchor="end"))
    block = spec.blocks[0]
    assert (block.area, block.anchor, block.align, block.valign) == ("right", "end", "end", "center")


def test_rotate():
    spec = _parse(lambda d: d["blocks"][0].update(area="left", rotate=270))
    assert spec.blocks[0].rotate == 270 and spec.blocks[1].rotate == 0


def test_auto_margins():
    spec = _parse(lambda d: d["margins"].update(right="auto", bottom="auto", padding="12px"))
    assert spec.margins.is_auto("right") and spec.margins.is_auto("bottom") and not spec.margins.is_auto("top")
    assert spec.margins.padding == "12px"
    assert _parse(lambda d: None).margins.padding == 0.02


def test_px_and_ratio_lengths():
    spec = _parse(lambda d: d["margins"].update(top="80px"))
    assert spec.margins.top == "80px"
    assert to_px("80px", 1000) == 80
    assert to_px(" 80PX ".strip(), 1000) == 80
    assert to_px(0.02, 1000) == 20
    assert to_px(0, 1000) == 0


@pytest.mark.parametrize("value, expected", [("4:5", 0.8), ("1:1", 1.0), (1.5, 1.5), ("1.25", 1.25), (None, None),
                                             ("", None)])
def test_parse_aspect(value, expected):
    assert parse_aspect(value) == expected


def test_color_names_and_literals():
    spec = _parse(lambda d: d["blocks"][0]["items"][0].update(color="#FF0000"))
    assert spec.color("#FF0000") == "#FF0000"
    assert spec.color("main") == "#242203"


@pytest.mark.parametrize("style, weight", [
    ("Light", 300), ("Regular", 400), ("Bold", 700), ("SemiBold", 600), ("Extra Light", 200),
    ("Black Italic", 900), ("Medium", 500), ("Thin", 100), ("Something", 400),
])
def test_weight_from_style(style, weight):
    assert weight_from_style(style) == weight


def test_font_catalog_lists_bundled_fonts(tmp_path):
    catalog = FontCatalog([ROOT / "fonts"])
    assert {"Rubik", "Sofia Sans"} <= set(catalog.families())
    assert catalog.find("Sofia Sans", 300).path.name == "SofiaSans-Light.ttf"
    assert catalog.find("sofiasans", 900).path.name == "SofiaSans-Regular.ttf"  # いちばん近い太さ
    assert catalog.find("No Such Font") is None


@pytest.mark.parametrize("family, style, expected", [
    ("M PLUS 1p Light", "Regular", ("M PLUS 1p", "Light")),
    ("Foo Extra Light", "Italic", ("Foo", "Extra Light Italic")),
    ("Inter", "Light", ("Inter", "Light")),
    ("Sofia Sans", "Regular", ("Sofia Sans", "Regular")),
    ("Black", "Regular", ("Black", "Regular")),  # ファミリー名が太さの言葉だけなら変えない
])
def test_split_family_style(family, style, expected):
    assert split_family_style(family, style) == expected


def test_font_catalog_bundled_families():
    """同梱のフォントは、太さごとにファミリーが分かれず1つにまとまる。"""
    catalog = FontCatalog([ROOT / "fonts"])
    assert set(catalog.families()) == {
        "Fraunces", "Inter", "JetBrains Mono", "Lora", "M PLUS 1p", "Outfit", "Rubik", "Sofia Sans"}
    assert catalog.find("M PLUS 1p", 300).path.name == "MPLUS1p-Light.ttf"
    assert catalog.find("Lora", 300).path.name == "Lora-Regular.ttf"  # Light が無ければいちばん近い太さ


def test_font_catalog_skips_unreadable_files(tmp_path, caplog):
    folder = tmp_path / "fonts"
    folder.mkdir()
    (folder / "broken.ttf").write_bytes(b"not a font")
    assert FontCatalog([folder]).faces == []
    assert any("broken.ttf" in r.getMessage() for r in caplog.records)


def test_with_font_family_keeps_weights():
    spec = load_frame_spec(FIXTURES / "custom_example.yaml")
    changed = spec.with_font_family("Rubik")
    assert {n: (r.family, r.weight) for n, r in changed.fonts.items()} == \
        {n: ("Rubik", r.weight) for n, r in spec.fonts.items()}
    assert spec.fonts["bold"].family == "Sofia Sans"       # 元は変わらない
