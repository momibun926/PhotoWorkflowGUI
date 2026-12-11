"""フレームの見た目の比較テスト（test_frame_references.py）で使う、見本画像の作り方。

tests/fixtures/ に固定したフレームで、決まった写真と撮影データからフレーム付きの画像を作る。
見本画像は tests/fixtures/expected/ に PNG で置く。作り直すときは次を実行する。

    python tools/update_frame_references.py

見本画像は、フレームの処理を作り替える前（J1）の見た目を写したもの。作り替えた後も同じ見た目に
なることを確かめるために使うので、見た目を意図して変えたときだけ作り直す。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple

from PIL import Image, ImageChops, ImageDraw

FIXTURES = Path(__file__).resolve().parent / "fixtures"
EXPECTED_DIR = FIXTURES / "expected"

# 比べるときに許す違い。フォントの描画（アンチエイリアス）は環境でわずかに変わることがあるため、
# 色の差が PIXEL_TOLERANCE 以下の点は同じとみなし、それを超える点が全体の MAX_DIFF_RATIO までなら合格にする
PIXEL_TOLERANCE = 48
MAX_DIFF_RATIO = 0.001


@dataclass(frozen=True)
class Case:
    """見本画像1枚分の条件。"""

    name: str                        # 見本画像のファイル名（拡張子なし）
    frame: str                       # tests/fixtures/ のフレームの YAML
    size: Tuple[int, int]            # 写真の大きさ（幅, 高さ）
    meta: Dict[str, object] = field(default_factory=dict)  # 撮影データの上書き


NIKON = dict(
    camera="Z 6III", lens="NIKKOR Z 24-70mm f/4 S", focal_length="35", iso="200", f_number="4.0",
    shutter="1/250", exposure_bias="+0.3", exposure_mode="A", picture_control="Standard",
    white_balance="Auto", color_temperature="(5500K)", style="Standard", make="NIKON CORPORATION",
    date_taken="2026:12:24 10:15:30",
)
PIXEL = dict(
    camera="Pixel 9", lens="", focal_length="6.9", focal_length_35mm="24", iso="50", f_number="1.7",
    shutter="1/1000", exposure_bias="0", exposure_mode="Auto", picture_control="", white_balance="Auto",
    color_temperature="", scene="Standard", processing="HDR+", style="Standard (HDR+)", make="Google",
    date_taken="2026:12:24 10:15:30",
)

LANDSCAPE = (1500, 1000)
PORTRAIT = (1000, 1500)

CASES: List[Case] = []
for _frame in ("standard", "black", "custom_example"):
    CASES += [
        Case(f"{_frame}_landscape", f"{_frame}.yaml", LANDSCAPE, NIKON),
        Case(f"{_frame}_portrait", f"{_frame}.yaml", PORTRAIT, NIKON),
    ]
CASES += [
    Case("standard_pixel", "standard.yaml", LANDSCAPE, PIXEL),           # ロゴなし・35mm換算・撮影処理
    Case("top_bottom_landscape", "top_bottom.yaml", LANDSCAPE, {**NIKON, "location": "Chiba, Choshi"}),
    Case("top_bottom_portrait", "top_bottom.yaml", PORTRAIT, {**NIKON, "location": "Chiba, Choshi"}),
    Case("top_bottom_no_gps", "top_bottom.yaml", LANDSCAPE, NIKON),      # 地名とアイコンを出さない
]
# 左右の余白に置くフレーム（J3 で追加）
for _frame in ("right_bottom", "left_right", "top_bottom_left", "vertical_sides"):
    CASES += [
        Case(f"{_frame}_landscape", f"{_frame}.yaml", LANDSCAPE, {**NIKON, "location": "Chiba, Choshi"}),
        Case(f"{_frame}_portrait", f"{_frame}.yaml", PORTRAIT, {**NIKON, "location": "Chiba, Choshi"}),
    ]


def sample_photo(size: Tuple[int, int]) -> Image.Image:
    """決まった模様の写真（毎回同じ画素になる）。写真の位置がずれれば見本と合わなくなる。"""
    w, h = size
    img = Image.new("RGB", size, (96, 120, 150))
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, h * 2 // 3, w, h), fill=(70, 90, 60))
    draw.ellipse((w // 8, h // 8, w // 8 + h // 4, h // 8 + h // 4), fill=(235, 220, 170))
    draw.rectangle((0, 0, w - 1, h - 1), outline=(250, 250, 250), width=4)  # 写真の縁
    return img


def render_case(case: Case) -> Image.Image:
    """case の条件でフレーム付きの画像を作る（地名は調べず、case の値をそのまま使う）。"""
    from photoworkflow_gui.core.exif_utils import PhotoMetadata
    from photoworkflow_gui.core.frame_processor import ImageProcessor

    base = dict(camera="", lens="", focal_length="", iso="", f_number="", shutter="", exposure_bias="",
                exposure_mode="", picture_control="", white_balance="", color_temperature="")
    base.update(case.meta)
    processor = ImageProcessor(FIXTURES / case.frame)
    return processor.compose(sample_photo(case.size), PhotoMetadata(**base), case.name)


def expected_path(case: Case) -> Path:
    return EXPECTED_DIR / f"{case.name}.png"


def compare(actual: Image.Image, expected: Image.Image) -> Tuple[bool, str, Image.Image]:
    """2枚を比べ、(合格か, 説明, 違う点を赤くした画像) を返す。"""
    if actual.size != expected.size:
        return False, f"大きさが違います: {actual.size}（見本は {expected.size}）", actual
    diff = ImageChops.difference(actual.convert("RGB"), expected.convert("RGB")).convert("L")
    mask = diff.point(lambda v: 255 if v > PIXEL_TOLERANCE else 0)
    count = mask.histogram()[255]
    total = actual.size[0] * actual.size[1]
    ratio = count / total
    overlay = actual.convert("RGB").copy()
    overlay.paste((255, 0, 0), mask=mask)
    ok = ratio <= MAX_DIFF_RATIO
    return ok, f"違う点 {count} 個（全体の {ratio:.4%}、許容 {MAX_DIFF_RATIO:.2%}）", overlay
