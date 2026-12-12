"""手動GPS情報付与の処理（写真の位置情報の読み取りと、選んだ位置の書き込み）。

画面（ui/manual_gps）は、ここの関数を別スレッドで呼び、結果を表示するだけにする。
exiftool を直接呼ぶのはこのモジュールで、画面は exiftool を知らなくてよい。
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from . import constants
from .events import ManualGpsResult
from .exiftool_client import ExifToolClient

logger = logging.getLogger(__name__)

# 読み込み時に判定した GPS の状態
#   yes     : GPS 情報あり（書き込み不要）
#   no      : GPS 情報なし（手動で付与が必要）
#   unknown : 読み取りに失敗して判定できなかった
GPS_YES, GPS_NO, GPS_UNKNOWN = "yes", "no", "unknown"

#: 撮影情報の表示に出すタグ
EXIF_TAGS = ["Model", "LensID", "LensModel", "ExposureTime", "FNumber",
             "ISO", "FocalLength", "DateTimeOriginal", "ImageSize"]


@dataclass(frozen=True)
class PhotoGps:
    """写真1枚の位置情報の状態。"""

    name: str
    state: str = GPS_UNKNOWN
    lat: Optional[float] = None
    lng: Optional[float] = None
    orientation: int = 1   # EXIF の Orientation（サムネイルを回すため）

    @property
    def coords(self) -> Optional[Tuple[float, float]]:
        return (self.lat, self.lng) if self.state == GPS_YES else None


def target_extensions(config: Any) -> Tuple[Set[str], Set[str]]:
    """対象の拡張子（JPEG, RAW）。config.json の file_types に従い、なければ既定値。"""
    if config is not None:
        ext_map = config.get_file_extensions()
        return set(ext_map["jpeg"]), set(ext_map["raw"])
    return set(constants.JPEG_EXTENSIONS), set(constants.RAW_EXTENSIONS)


def is_raw(path: str, config: Any = None) -> bool:
    return os.path.splitext(path)[1].lower() in target_extensions(config)[1]


def to_gps_info(meta: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """exiftool の取得結果を GPS 状態の辞書にする。"""
    if meta is None:
        return {"state": GPS_UNKNOWN, "lat": None, "lng": None}
    lat, lng = meta.get("lat"), meta.get("lng")
    if lat is not None and lng is not None:
        return {"state": GPS_YES, "lat": lat, "lng": lng}
    return {"state": GPS_NO, "lat": None, "lng": None}


def list_photos(directory: Path, config: Any = None) -> List[str]:
    """フォルダ直下の対象の写真（JPEG・RAW）のファイル名を、名前順に返す。"""
    jpeg_exts, raw_exts = target_extensions(config)
    valid = jpeg_exts | raw_exts
    return sorted(f for f in os.listdir(directory) if os.path.splitext(f)[1].lower() in valid)


class GpsScanner:
    """フォルダの写真の位置情報を読む。最初にフォルダ単位でまとめて読み、漏れた写真だけ1枚ずつ読み直す。"""

    def __init__(self, directory: Path, config: Any = None) -> None:
        """directory の写真の位置情報と向きを、exiftool でまとめて読んでおく。"""
        self.directory = Path(directory)
        self.config = config
        self.et = ExifToolClient(config=config)
        self.fallback_count = 0
        jpeg_exts, raw_exts = target_extensions(config)
        # ファイルごとに exiftool を起動すると遅いため、フォルダ単位で1回にまとめて取得する
        self._batch = self.et.get_gps_orientation_batch(
            self.directory, extensions=sorted(e.lstrip(".") for e in jpeg_exts | raw_exts))

    def photo(self, name: str) -> PhotoGps:
        """写真1枚の位置情報。まとめて読んだ結果に無ければ（「GPSなし」と誤表示しないよう）個別に読み直す。"""
        meta = self._batch.get(name.lower())
        if meta is None:
            self.fallback_count += 1
            meta = self.et.get_gps_orientation(self.directory / name)
        info = to_gps_info(meta)
        orientation = meta.get("orientation", 1) if meta else 1
        return PhotoGps(name, info["state"], info["lat"], info["lng"], orientation or 1)


def embedded_preview(path: Path, config: Any = None, tags: Sequence[str] = ("PreviewImage",),
                     use_rawpy: bool = True) -> Optional[bytes]:
    """RAW に埋め込まれたプレビュー画像（JPEG のデータ）。tags の順に exiftool で探し、なければ rawpy で取り出す。"""
    et = ExifToolClient(config=config)
    for tag in tags:
        try:
            data = et.get_binary_tag(Path(path), tag, timeout=5)
            if data:
                return data
        except Exception as e:  # noqa: BLE001  1つのタグが取れなくても次を試す
            logger.debug("プレビュー抽出失敗 (exiftool %s): %s", tag, e)
    if not use_rawpy:
        return None
    try:
        import rawpy  # 使うときだけ読み込む（入っていなくても他は動くように）

        with rawpy.imread(str(path)) as raw:
            thumb = raw.extract_thumb()
            if thumb.format == rawpy.ThumbFormat.JPEG:
                return bytes(thumb.data)
    except Exception as e:  # noqa: BLE001
        logger.debug("プレビュー抽出失敗 (rawpy): %s", e)
    return None


def read_orientation(path: Path, config: Any = None) -> int:
    """EXIF の Orientation（読めなければ 1）。"""
    res = ExifToolClient(config=config).run_raw(["-Orientation", "-n", "-S", str(path)])
    try:
        return int(res.split(": ")[1]) if "Orientation:" in res else 1
    except (IndexError, ValueError):
        return 1


def format_technical_terms(text: str) -> str:
    """カメラ・レンズ名の表記ゆれを直す（例: Z50_2 → Z50II）。"""
    if not text:
        return ""
    return (text.replace("Z50_2", "Z50II").replace("Z50 2", "Z50II").replace("Z50ii", "Z50II")
            .replace("dx", "DX").replace("vr", "VR"))


def exif_rows(path: Path, config: Any = None) -> List[Tuple[str, str]]:
    """撮影情報の表示用に (タグ名, 値) を並べる。"""
    text = ExifToolClient(config=config).get_tags_text(Path(path), EXIF_TAGS)
    rows = []
    for line in text.strip().split("\n"):
        if ":" in line:
            key, val = line.split(":", 1)
            rows.append((key.strip(), format_technical_terms(val.strip())))
    return rows


OnWrite = Callable[[int, int, str, bool], None]


def write_gps(paths: Sequence[str], lat: float, lng: float, config: Any = None,
              on_file: Optional[OnWrite] = None) -> ManualGpsResult:
    """選んだ写真に位置情報を書き込む。1枚ごとに on_file(何件目, 全体, パス, 成功したか) を呼ぶ。"""
    et = ExifToolClient(config=config)
    total = len(paths)
    logger.info("GPS書込開始: %d ファイル, lat=%.6f, lng=%.6f", total, lat, lng)
    written: List[str] = []
    failed: List[str] = []
    for i, path in enumerate(paths):
        ok = et.write_gps(Path(path), lat, lng, timeout=10)
        (written if ok else failed).append(path)
        if not ok:
            logger.warning("GPS書込失敗: %s", os.path.basename(path))
        if on_file is not None:
            on_file(i + 1, total, path, ok)
    logger.info("GPS書込完了: %d/%d ファイル", len(written), total)
    return ManualGpsResult(written=len(written), failed=len(failed), lat=lat, lng=lng)
