"""フレームのプレビューの画像を作る（ファイルには保存しない）。

選んだ写真（なければ見本の画像）に、選んだフレームを付けた画像をメモリの中で作る。
画面（ui/frame_preview.py）はこれを別スレッドで呼んで表示するだけ。本番のフレーム付与と同じ
ImageProcessor.compose() を使うので、プレビューと仕上がりの見た目は同じになる。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageOps

from . import constants
from .exif_utils import ExifReader, PhotoMetadata, path_key
from .frame_processor import ImageProcessor

#: プレビューで作る画像の長辺（px）。余白や文字は長辺に合わせて決まるので、小さくしても見た目は同じ
PREVIEW_LONG_SIDE = 1600
#: 見本の画像に付ける撮影データ
SAMPLE_META = PhotoMetadata(
    camera="CAMERA", lens="24-70mm f/2.8", focal_length="50", iso="200", f_number="5.6", shutter="1/250",
    exposure_bias="0", exposure_mode="A", picture_control="Standard", white_balance="Auto",
    color_temperature="", style="Standard", date_taken="2026:12:24 10:00:00", location="Chiba, Choshi",
)


def sample_image(size: Tuple[int, int] = (1500, 1000)) -> Image.Image:
    """写真がないときに使う見本の画像（空と地面のような2色のグラデーション）。"""
    w, h = size
    img = Image.new("RGB", size)
    draw = ImageDraw.Draw(img)
    horizon = int(h * 0.62)
    for y in range(h):
        if y < horizon:
            t = y / horizon
            color = (int(120 + 90 * t), int(160 + 60 * t), int(215 + 25 * t))
        else:
            t = (y - horizon) / (h - horizon)
            color = (int(90 - 40 * t), int(120 - 50 * t), int(80 - 40 * t))
        draw.line([(0, y), (w, y)], fill=color)
    return img


def photo_files(folder: Optional[Path], config: Any = None) -> List[Path]:
    """フォルダ直下の、フレームを付けられる写真（JPEG・PNG）。"""
    if folder is None or not folder.is_dir():
        return []
    extensions = set(constants.JPEG_EXTENSIONS)
    if config is not None:
        try:
            extensions = set(config.get_file_extensions()["jpeg"])
        except Exception:  # noqa: BLE001  設定が読めなければ既定の拡張子
            pass
    extensions |= constants.FRAME_EXTRA_EXTENSIONS
    return sorted(f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in extensions)


def render_preview(yaml_path: Path, photo: Optional[Path], config: Any = None) -> Tuple[Image.Image, str]:
    """プレビューの画像と、ひとこと（撮影データが読めなかった など）を返す。"""
    processor = ImageProcessor(yaml_path, app_config=config)
    note = ""
    if photo is None:
        img, meta = sample_image(), SAMPLE_META
        note = "見本の画像に、仮の撮影データで表示しています。"
    else:
        with Image.open(photo) as opened:
            img = ImageOps.exif_transpose(opened).convert("RGB")
        meta = ExifReader(config=config).get_photo_metadata_batch([photo]).get(path_key(photo))
        if meta is None:
            meta = SAMPLE_META
            note = "撮影データを読めなかったので、仮の撮影データで表示しています。"
        else:
            # {location} を使うフレームなら、位置情報から地名を調べる（使わないフレームでは何もしない）
            meta = processor.with_location(processor.with_exposure_total(photo, meta))
    img.thumbnail((PREVIEW_LONG_SIDE, PREVIEW_LONG_SIDE))
    image, warnings = processor.compose_checked(img, meta, photo.name if photo else "sample")
    # 余白からはみ出したブロックがあれば、ひとことに添える
    note = " ".join([note] + warnings).strip()
    return image, note
