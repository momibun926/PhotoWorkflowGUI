"""フレームの配置（frame_layout.py）: 描かずに、部品の位置を座標で確かめる。"""

import pytest

from conftest import FIXTURES
from photoworkflow_gui.core.exif_utils import PhotoMetadata
from photoworkflow_gui.core.frame_layout import PlacedIcon, PlacedLogo, PlacedText
from photoworkflow_gui.core.frame_processor import ImageProcessor

META = PhotoMetadata(camera="Z 6III", lens="NIKKOR Z 24-70mm f/4 S", focal_length="35", iso="200", f_number="4.0",
                     shutter="1/250", exposure_bias="+0.3", exposure_mode="A", picture_control="Standard",
                     white_balance="Auto", color_temperature="", style="Standard", make="NIKON CORPORATION",
                     date_taken="2026:12:24 10:15:30", location="Chiba, Choshi")
FRAMES = ["standard.yaml", "black.yaml", "top_bottom.yaml", "custom_example.yaml"]


def _box(part):
    if isinstance(part, PlacedText):
        return part.font.getbbox(part.text)[0] + part.x, part.font.getbbox(part.text)[1] + part.y, \
            part.font.getbbox(part.text)[2] + part.x, part.font.getbbox(part.text)[3] + part.y
    if isinstance(part, PlacedLogo):
        return part.x, part.y, part.x + part.image.width, part.y + part.image.height
    return part.x, part.y, part.x + int(part.height * 0.72), part.y + part.height


def _overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


@pytest.mark.parametrize("frame", FRAMES)
@pytest.mark.parametrize("size", [(1500, 1000), (1000, 1500)])
def test_parts_stay_in_canvas_and_off_the_photo(frame, size):
    layout = ImageProcessor(FIXTURES / frame).layout(size, META)
    w, h = layout.canvas_size
    assert layout.parts
    for part in layout.parts:
        box = _box(part)
        assert 0 <= box[0] and 0 <= box[1] and box[2] <= w and box[3] <= h, (part, layout.canvas_size)
        assert not _overlaps(box, layout.image_box), part


def test_top_bottom_rows_line_up_left_and_right():
    """fit: line では、左右のブロックの行の高さがフォントで決まるので、行がそろう。"""
    layout = ImageProcessor(FIXTURES / "top_bottom.yaml").layout((1500, 1000), META)
    bottom = [p for p in layout.texts() if p.y > layout.image_box[3]]
    left = sorted(p.y for p in bottom if p.x < 750)
    right = sorted(p.y for p in bottom if p.x >= 750)
    assert left == right and len(left) == 2


def test_top_bottom_icon_only_with_location():
    p = ImageProcessor(FIXTURES / "top_bottom.yaml")
    from dataclasses import replace

    assert any(isinstance(x, PlacedIcon) for x in p.layout((1500, 1000), META).parts)
    assert not any(isinstance(x, PlacedIcon) for x in p.layout((1500, 1000), replace(META, location="")).parts)


def test_logo_is_placed_for_known_maker_only():
    from dataclasses import replace

    p = ImageProcessor(FIXTURES / "standard.yaml")
    assert any(isinstance(x, PlacedLogo) for x in p.layout((1500, 1000), META).parts)
    assert not any(isinstance(x, PlacedLogo) for x in p.layout((1500, 1000), replace(META, make="Canon")).parts)


def test_anchor_end_is_right_aligned():
    layout = ImageProcessor(FIXTURES / "top_bottom.yaml").layout((1500, 1000), META)
    right_top = [p for p in layout.texts() if p.y < layout.image_box[1] and p.x > 750][0]
    right_edge = right_top.x + int(right_top.font.getlength(right_top.text))
    inset = int(layout.reference * 0.006)
    assert right_edge == layout.image_box[2] - inset


def test_skip_if_empty_closes_the_gap(tmp_path):
    import yaml

    data = yaml.safe_load((FIXTURES / "top_bottom.yaml").read_text(encoding="utf-8"))
    data["blocks"][3]["items"][0]["skip_if_empty"] = True
    path = tmp_path / "t.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    from dataclasses import replace

    p = ImageProcessor(path)
    with_loc = [x for x in p.layout((1500, 1000), META).texts() if x.text == "2026.12.24"][0]
    without = [x for x in p.layout((1500, 1000), replace(META, location="")).texts() if x.text == "2026.12.24"][0]
    assert without.y != with_loc.y   # 地名の行を詰めたので、撮影日の行が中央へ動く
