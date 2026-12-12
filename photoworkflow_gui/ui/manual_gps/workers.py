"""写真の読み込み（サムネイルと GPS の有無）と、GPS の書き込みを別スレッドで行う。

処理そのもの（exiftool での読み取り・書き込み）は core/manual_gps にあり、ここは BackgroundTask で
動かす関数（途中の知らせを control.report で送る）を持つだけ。CUI 版の manual_gps_tagger.py の
LoadWorker / WriteWorker がもと。
"""

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QTransform

from photoworkflow_gui.core import manual_gps
from photoworkflow_gui.ui.background import TaskControl

logger = logging.getLogger(__name__)


def apply_orientation(qimg: QImage, orientation: int) -> QImage:
    """Exif の Orientation に合わせて画像を回す。"""
    if orientation <= 1:
        return qimg
    transform = QTransform()
    if orientation == 3:
        transform.rotate(180)
    elif orientation == 6:
        transform.rotate(90)
    elif orientation == 8:
        transform.rotate(270)
    elif orientation == 2:
        transform.scale(-1, 1)
    elif orientation == 4:
        transform.scale(1, -1)
    elif orientation == 5:
        transform.rotate(90).scale(-1, 1)
    elif orientation == 7:
        transform.rotate(270).scale(-1, 1)
    return qimg.transformed(transform, Qt.TransformationMode.SmoothTransformation)


@dataclass(frozen=True)
class LoadedPhoto:
    """読み込んだ写真1枚（load_photos の途中の知らせ）。"""

    current: int
    total: int
    filename: str
    image: Optional[QImage]
    gps: Dict[str, Any]   # state / lat / lng


@dataclass(frozen=True)
class WrittenPhoto:
    """書き込んだ写真1枚（write_photos の途中の知らせ）。"""

    current: int
    total: int
    path: str
    ok: bool


def load_photos(control: TaskControl, directory: str, thumb_size: int, config: Any = None) -> int:
    """フォルダの写真を読み込み、1枚ずつサムネイルと GPS の有無を知らせる（LoadedPhoto）。読み込んだ件数を返す。

    BackgroundTask(..., controlled=True) で別スレッドで動かす。control.cancelled なら次の1枚に進む前に止まる。
    """
    try:
        files = manual_gps.list_photos(Path(directory), config)
        total = len(files)
        if total == 0:
            logger.info("手動GPS付与: 対象の写真がありません: %s", directory)
            return 0
        scanner = manual_gps.GpsScanner(Path(directory), config)
        for i, f in enumerate(files):
            if control.cancelled:
                logger.info("手動GPS付与: 読み込みを中止")
                break
            photo = scanner.photo(f)
            try:
                qimg = load_thumbnail(os.path.join(directory, f), photo.orientation, thumb_size, config)
            except Exception as e:  # noqa: BLE001 1枚の失敗で全体を止めない
                logger.error("サムネイル読み込みエラー (%s): %s", f, e)
                qimg = None
            control.report(LoadedPhoto(i + 1, total, f, qimg,
                                       {"state": photo.state, "lat": photo.lat, "lng": photo.lng}))

        if scanner.fallback_count:
            logger.warning("一括取得で見つからず個別に再取得したファイル: %d/%d 件",
                           scanner.fallback_count, total)
        return total
    except Exception as e:  # noqa: BLE001
        logger.error("手動GPS付与の読み込みエラー: %s", e, exc_info=True)
        return 0


def load_thumbnail(path: str, orientation: int, thumb_size: int, config: Any = None) -> Optional[QImage]:
    """一覧に出すサムネイルを作る。RAW は埋め込みのプレビュー画像を使い、向きを直して thumb_size に縮める。開けなければ None。"""
    qimg: Optional[QImage] = None
    if manual_gps.is_raw(path, config):
        # RAW は QImage で開けないため、埋め込みのプレビュー画像を使う
        data = manual_gps.embedded_preview(Path(path), config)
        qimg = QImage.fromData(data) if data else None
    else:
        qimg = QImage(path)
    if qimg is None or qimg.isNull():
        return None
    qimg = apply_orientation(qimg, orientation)
    return qimg.scaled(thumb_size, thumb_size, Qt.AspectRatioMode.KeepAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)


def write_photos(control: TaskControl, paths: List[str], lat: float, lng: float,
                 config: Any = None) -> manual_gps.ManualGpsResult:
    """選んだ写真に GPS 座標を書き込む（core/manual_gps.write_gps）。1枚ごとに WrittenPhoto を知らせる。"""
    def on_file(current: int, total: int, path: str, ok: bool) -> None:
        control.report(WrittenPhoto(current, total, path, ok))

    return manual_gps.write_gps(list(paths), lat, lng, config, on_file=on_file)
