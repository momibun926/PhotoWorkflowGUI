"""フレームの見た目が見本画像と変わっていないことを確かめる（フレームの処理を作り替えるときの安全網）。

見本画像は tests/fixtures/expected/。違ったときは、作った画像と違う点を赤くした画像を
pytest の一時フォルダに保存し、そのパスをエラーに出す。見た目を意図して変えたときは
python tools/update_frame_references.py で見本を作り直す。
"""

import pytest
from PIL import Image

from frame_references import CASES, compare, expected_path, render_case


@pytest.mark.parametrize("case", CASES, ids=[c.name for c in CASES])
def test_frame_matches_reference(case, tmp_path):
    expected_file = expected_path(case)
    assert expected_file.is_file(), f"見本画像がありません: {expected_file}（tools/update_frame_references.py で作る）"
    actual = render_case(case)
    with Image.open(expected_file) as expected:
        ok, message, overlay = compare(actual, expected)
    if not ok:
        actual.save(tmp_path / f"{case.name}_actual.png")
        overlay.save(tmp_path / f"{case.name}_diff.png")
    assert ok, f"{case.name}: {message}。作った画像と違う点: {tmp_path}"


def test_compare_detects_moved_photo():
    """比べ方そのものの確認: 写真が数ピクセルずれれば見本と合わない。"""
    case = CASES[0]
    image = render_case(case)
    shifted = Image.new("RGB", image.size, image.getpixel((0, 0)))
    shifted.paste(image, (4, 0))
    assert compare(image, image)[0]
    assert not compare(shifted, image)[0]
