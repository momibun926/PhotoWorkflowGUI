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
FRAMES = ["standard.yaml", "black.yaml", "top_bottom.yaml", "custom_example.yaml", "right_bottom.yaml",
          "left_right.yaml", "top_bottom_left.yaml", "vertical_sides.yaml"]


def _box(part):
    from photoworkflow_gui.core.frame_layout import _box as box

    return box(part)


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


@pytest.mark.parametrize("frame", ["top_bottom.yaml", "top_bottom_left.yaml"])
@pytest.mark.parametrize("size", [(1500, 1000), (1000, 1500)])
def test_location_icon_lines_up_with_the_location_row(frame, size):
    """位置のアイコンは、地名の行の文字（大文字の上端〜ベースライン）と縦の中心がそろう。"""
    layout = ImageProcessor(FIXTURES / frame).layout(size, META)
    icon = [p for p in layout.parts if isinstance(p, PlacedIcon)][0]
    row = [p for p in layout.texts() if p.text == "Chiba, Choshi"][0]
    _, top, _, bottom = row.font.getbbox("H")
    text_center = row.y + (top + bottom) / 2
    assert abs(icon.y + icon.height / 2 - text_center) <= 1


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


def _ink(part):
    left, top, right, bottom = part.font.getbbox(part.text)
    return part.x + left, part.y + top, part.x + right, part.y + bottom


def _write(tmp_path, frame, edit):
    import yaml

    data = yaml.safe_load((FIXTURES / frame).read_text(encoding="utf-8"))
    edit(data)
    path = tmp_path / "t.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


@pytest.mark.parametrize("size", [(1500, 1000), (1000, 1500)])
def test_side_areas_stay_beside_the_photo(size):
    """left / right のブロックは、写真の横の余白の中（写真の上端〜下端）に収まる。"""
    for frame in ("right_bottom.yaml", "left_right.yaml", "top_bottom_left.yaml"):
        processor = ImageProcessor(FIXTURES / frame)
        layout = processor.layout(size, META)
        left, top, right, bottom = layout.image_box
        side = {b.area for b in processor.spec.blocks}
        for part in layout.texts():
            box = _ink(part)
            if box[2] <= left:
                assert "left" in side
            elif box[0] >= right:
                assert "right" in side
            else:
                continue
            assert top <= box[1] and box[3] <= bottom, (frame, part.text, box, layout.image_box)


def test_side_anchor_start_and_end_follow_the_photo_edges(tmp_path):
    """right の anchor: start は写真の上端に、end は写真の下端に、文字の上端・下端をそろえる（fit: ink）。"""
    def edit(d):
        for block in d["blocks"]:
            if block["area"] == "right":
                block["fit"] = "ink"
    layout = ImageProcessor(_write(tmp_path, "right_bottom.yaml", edit)).layout((1500, 1000), META)
    right = [p for p in layout.texts() if p.x >= layout.image_box[2]]
    first = min(right, key=lambda p: p.y)
    last = max(right, key=lambda p: p.y)
    assert _ink(first)[1] == layout.image_box[1]
    assert _ink(last)[3] == layout.image_box[3]


def test_side_align_moves_rows_across_the_margin(tmp_path):
    """align は余白の中の横の位置。start は余白の左端から offset、end は右端から offset、center は中央。"""
    def with_align(align):
        def edit(d):
            for block in d["blocks"]:
                if block["area"] == "right":
                    block["align"] = align
                    block["offset"] = 0.02
        layout = ImageProcessor(_write(tmp_path, "left_right.yaml", edit)).layout((1500, 1000), META)
        return layout, [p for p in layout.texts() if p.x >= layout.image_box[2]]

    layout, rows = with_align("start")
    offset = int(layout.reference * 0.02)
    assert {p.x for p in rows} == {layout.image_box[2] + offset}
    layout, rows = with_align("end")
    assert {p.x + int(p.font.getlength(p.text)) for p in rows} == {layout.canvas_size[0] - offset}
    layout, rows = with_align("center")
    margin_center = (layout.image_box[2] + layout.canvas_size[0]) / 2 + offset
    for p in rows:
        assert abs(p.x + p.font.getlength(p.text) / 2 - margin_center) <= 1


def test_side_area_beside_icon_goes_right_of_start_aligned_rows(tmp_path):
    def edit(d):
        d["blocks"][0]["beside"] = {"icon": "location", "when": "{location}"}
    layout = ImageProcessor(_write(tmp_path, "right_bottom.yaml", edit)).layout((1500, 1000), META)
    icon = [p for p in layout.parts if isinstance(p, PlacedIcon)][0]
    rows = [p for p in layout.texts() if p.x >= layout.image_box[2] and p.y < layout.image_box[1] + 100]
    assert icon.x > max(p.x + p.font.getlength(p.text) for p in rows)


# ---- 余白の auto と、はみ出しの警告（J4） ----
def test_bundled_frames_have_no_warnings():
    for frame in FRAMES:
        for size in [(1500, 1000), (1000, 1500)]:
            assert ImageProcessor(FIXTURES / frame).layout(size, META).warnings == [], (frame, size)


def _right_width(layout):
    texts = [p for p in layout.texts() if p.x >= layout.image_box[2]]
    return max(_ink(p)[2] for p in texts)


def test_auto_side_margin_fits_the_longest_row(tmp_path):
    from dataclasses import replace

    p = ImageProcessor(_write(tmp_path, "right_bottom.yaml", lambda d: d["margins"].update(right="auto")))
    short = p.layout((1500, 1000), META)
    long = p.layout((1500, 1000), replace(META, lens="NIKKOR Z 180-600mm f/5.6-6.3 VR"))
    assert short.warnings == [] and long.warnings == []
    assert long.margins["right"] > short.margins["right"]
    padding = int(short.reference * 0.02)
    for layout in (short, long):
        # 一番長い行の右に padding だけ空く（文字の幅の測り方の違いで数 px ずれる）
        assert abs(layout.canvas_size[0] - _right_width(layout) - padding) <= 3


def test_auto_top_and_bottom_margins(tmp_path):
    def edit(d):
        d["margins"].update(top="auto", bottom="auto", padding="20px")
    layout = ImageProcessor(_write(tmp_path, "top_bottom.yaml", edit)).layout((1500, 1000), META)
    assert layout.warnings == []
    top_texts = [_ink(p) for p in layout.texts() if p.y < layout.image_box[1]]
    # 行の高さ（fit: line）+ 上下の padding
    assert min(b[1] for b in top_texts) >= 20 - 2
    assert layout.image_box[1] - max(b[3] for b in top_texts) >= 20 - 2
    assert layout.margins["top"] < ImageProcessor(FIXTURES / "top_bottom.yaml").layout((1500, 1000), META).margins["top"]


def test_auto_margin_without_blocks_is_zero(tmp_path):
    layout = ImageProcessor(_write(tmp_path, "right_bottom.yaml", lambda d: d["margins"].update(left="auto"))) \
        .layout((1500, 1000), META)
    assert layout.margins["left"] == 0 and layout.image_box[0] == 0


def test_auto_margin_with_display_scale_converges(tmp_path):
    p = ImageProcessor(_write(tmp_path, "top_bottom_left.yaml", lambda d: d["margins"].update(left="auto")))
    for size in [(1500, 1000), (1000, 1500)]:
        layout = p.layout(size, META)
        assert layout.warnings == []
        assert all(_ink(t)[0] >= 0 for t in layout.texts())


def test_auto_side_margin_counts_the_beside_icon(tmp_path):
    def edit(d):
        d["margins"].update(right="auto")
        # 1行目は写真の上端にそろえた大きな文字なので、行の高さに収まる大きさにする（大きいと上にはみ出す）
        d["blocks"][0]["beside"] = {"icon": "location", "when": "{location}", "scale": 1.0}
    layout = ImageProcessor(_write(tmp_path, "right_bottom.yaml", edit)).layout((1500, 1000), META)
    assert layout.warnings == []
    icon = [p for p in layout.parts if isinstance(p, PlacedIcon)][0]
    assert icon.x + int(icon.height * 0.72) <= layout.canvas_size[0]


def test_warns_when_a_block_overflows_its_margin(tmp_path):
    p = ImageProcessor(_write(tmp_path, "right_bottom.yaml", lambda d: d["margins"].update(right=0.05)))
    warnings = p.layout((1500, 1000), META).warnings
    assert len(warnings) == 2
    assert "1番目のブロック（右の余白）" in warnings[0] and "右へ" in warnings[0]
    assert "margins.right" in warnings[0]


def test_warns_when_rows_are_taller_than_the_photo(tmp_path):
    def edit(d):
        d["blocks"][2]["spacing"] = 0.3     # 右の5行が写真の高さに入らない
    warnings = ImageProcessor(_write(tmp_path, "left_right.yaml", edit)).layout((1500, 1000), META).warnings
    assert len(warnings) == 1 and "3番目のブロック（右の余白）" in warnings[0]


# ---- 回したブロック（J5） ----
def test_rotated_blocks_are_turned_and_follow_the_photo_edges():
    layout = ImageProcessor(FIXTURES / "vertical_sides.yaml").layout((1500, 1000), META)
    left, right = sorted(layout.rotated(), key=lambda p: p.x)
    assert (left.angle, right.angle) == (90, 270)
    # 回した後の大きさは、幅と高さが入れ替わる
    assert left.outer_size == (left.size[1], left.size[0])
    assert left.size[0] > left.size[1]                       # 横書きで組んだときは横長
    # 左は anchor: end（写真の下端にそろえる）、右は anchor: start（写真の上端にそろえる）
    assert left.y + left.outer_size[1] == layout.image_box[3]
    assert right.y == layout.image_box[1]
    # 余白の中に入り、写真に重ならない
    assert left.x >= 0 and left.x + left.outer_size[0] <= layout.image_box[0]
    assert right.x >= layout.image_box[2] and right.x + right.outer_size[0] <= layout.canvas_size[0]
    assert [t.text for t in left.parts] == ["Z 6III", "NIKKOR Z 24-70mm f/4 S"]


def test_rotated_rows_line_up_on_the_anchor_side(tmp_path):
    """90 で回すと回す前の右端が上に来るので、anchor: start なら行を回す前の右にそろえる。"""
    def edit(d):
        d["blocks"][0]["anchor"] = "start"
    layout = ImageProcessor(_write(tmp_path, "vertical_sides.yaml", edit)).layout((1500, 1000), META)
    left = min(layout.rotated(), key=lambda p: p.x)
    ends = {t.x + int(t.font.getlength(t.text)) for t in left.parts}
    assert ends == {left.size[0]}
    assert left.y == layout.image_box[1]
    right_270 = max(layout.rotated(), key=lambda p: p.x)
    assert {t.x for t in right_270.parts} == {0}            # 270 で anchor: start は回す前の左にそろえる


def test_auto_margin_of_rotated_block_is_its_line_height():
    layout = ImageProcessor(FIXTURES / "vertical_sides.yaml").layout((1500, 1000), META)
    padding = int(layout.reference * 0.025)
    right = max(layout.rotated(), key=lambda p: p.x)
    assert layout.margins["right"] == right.size[1] + 2 * padding
    assert layout.warnings == []


def test_warns_when_rotated_text_is_longer_than_the_photo(tmp_path):
    def edit(d):
        d["blocks"][1]["items"][0]["size"] = 0.05
    warnings = ImageProcessor(_write(tmp_path, "vertical_sides.yaml", edit)).layout((1500, 1000), META).warnings
    assert len(warnings) == 1 and "2番目のブロック（右の余白）" in warnings[0] and "下へ" in warnings[0]
