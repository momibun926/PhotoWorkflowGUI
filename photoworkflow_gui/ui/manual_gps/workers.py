"""写真の読み込み（サムネイルと GPS の有無）と、GPS の書き込みを別スレッドで行う。

CUI 版の manual_gps_tagger.py の LoadWorker / WriteWorker を PySide6 に移したもの。
"""

import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QImage, QTransform

from photoworkflow_gui.core import constants
from photoworkflow_gui.core.exiftool_client import ExifToolClient

logger = logging.getLogger(__name__)

# 読み込み時に判定した GPS の状態
#   yes     : GPS 情報あり（書き込み不要）
#   no      : GPS 情報なし（手動で付与が必要）
#   unknown : 読み取りに失敗して判定できなかった
GPS_YES, GPS_NO, GPS_UNKNOWN = "yes", "no", "unknown"


def target_extensions(config: Any) -> Tuple[Set[str], Set[str]]:
    """対象の拡張子（JPEG, RAW）。config.json の file_types に従い、なければ既定値。"""
    if config is not None:
        ext_map = config.get_file_extensions()
        return set(ext_map["jpeg"]), set(ext_map["raw"])
    return set(constants.JPEG_EXTENSIONS), set(constants.RAW_EXTENSIONS)


def to_gps_info(meta: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """exiftool の取得結果を GPS 状態の辞書にする。"""
    if meta is None:
        return {"state": GPS_UNKNOWN, "lat": None, "lng": None}
    lat, lng = meta.get("lat"), meta.get("lng")
    if lat is not None and lng is not None:
        return {"state": GPS_YES, "lat": lat, "lng": lng}
    return {"state": GPS_NO, "lat": None, "lng": None}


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


class LoadWorker(QThread):
    """フォルダの写真を読み込み、1枚ずつサムネイルと GPS の有無を知らせる。"""

    # (何件目, 全体の件数, ファイル名, サムネイル QImage または None, GPS 情報の辞書)
    progress = Signal(int, int, str, object, object)
    # 読み込んだ件数
    finished_loading = Signal(int)

    def __init__(self, directory: str, thumb_size: int, config: Any = None) -> None:
        super().__init__()
        self.directory = directory
        self.thumb_size = thumb_size
        self.config = config
        self._is_running = True
        self.jpeg_exts, self.raw_exts = target_extensions(config)
        self.et = ExifToolClient(config=config)

    def is_raw(self, path: str) -> bool:
        return os.path.splitext(path)[1].lower() in self.raw_exts

    def run(self) -> None:
        try:
            valid_exts = self.jpeg_exts | self.raw_exts
            files = sorted(f for f in os.listdir(self.directory) if os.path.splitext(f)[1].lower() in valid_exts)
            total = len(files)
            if total == 0:
                logger.info("手動GPS付与: 対象の写真がありません: %s", self.directory)
                self.finished_loading.emit(0)
                return

            # ファイルごとに exiftool を起動すると遅いため、フォルダ単位で1回にまとめて取得する
            meta_dict = self.et.get_gps_orientation_batch(
                Path(self.directory), extensions=sorted(e.lstrip(".") for e in valid_exts),
            )
            fallback_count = 0
            for i, f in enumerate(files):
                if not self._is_running:
                    logger.info("手動GPS付与: 読み込みを中止")
                    break
                full_path = os.path.join(self.directory, f)
                # 一括取得で漏れたファイルは「GPSなし」と誤表示しないよう、個別に取り直す
                meta = meta_dict.get(f.lower())
                if meta is None:
                    fallback_count += 1
                    meta = self.et.get_gps_orientation(Path(full_path))
                gps_info = to_gps_info(meta)
                orientation = meta.get("orientation", 1) if meta else 1
                try:
                    qimg = self.load_thumbnail(full_path, orientation)
                except Exception as e:  # noqa: BLE001 1枚の失敗で全体を止めない
                    logger.error("サムネイル読み込みエラー (%s): %s", f, e)
                    qimg = None
                self.progress.emit(i + 1, total, f, qimg, gps_info)

            if fallback_count:
                logger.warning("一括取得で見つからず個別に再取得したファイル: %d/%d 件", fallback_count, total)
            self.finished_loading.emit(total)
        except Exception as e:  # noqa: BLE001
            logger.error("手動GPS付与の読み込みエラー: %s", e, exc_info=True)
            self.finished_loading.emit(0)

    def stop(self) -> None:
        """読み込みを止める（次の1枚に進む前に止まる）。"""
        self._is_running = False

    def load_thumbnail(self, path: str, orientation: int) -> Optional[QImage]:
        raw = self.is_raw(path)
        qimg: Optional[QImage] = None
        if raw:
            # RAW は QImage で開けないため、埋め込みのプレビュー画像を使う
            qimg = self.extract_thumb_fast(path)
        else:
            qimg = QImage(path)
        if qimg is not None and not qimg.isNull():
            qimg = apply_orientation(qimg, orientation)
            return qimg.scaled(self.thumb_size, self.thumb_size, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
        if raw:
            return self.extract_thumb_fallback(path)
        return None

    def extract_thumb_fast(self, path: str) -> Optional[QImage]:
        """exiftool で RAW の埋め込みプレビューを取り出す。"""
        try:
            data = self.et.get_binary_tag(Path(path), "PreviewImage", timeout=5)
            if data:
                qimg = QImage.fromData(data)
                if not qimg.isNull():
                    return qimg
        except Exception as e:  # noqa: BLE001
            logger.debug("サムネイル抽出失敗 (exiftool): %s", e)
        return None

    def extract_thumb_fallback(self, path: str) -> Optional[QImage]:
        """rawpy で RAW のサムネイルを取り出す（exiftool で取れなかったとき）。"""
        try:
            import rawpy  # 使うときだけ読み込む（入っていなくても他は動くように）

            with rawpy.imread(path) as raw:
                thumb = raw.extract_thumb()
                if thumb.format == rawpy.ThumbFormat.JPEG:
                    return QImage.fromData(thumb.data)
        except Exception as e:  # noqa: BLE001
            logger.debug("サムネイル抽出失敗 (rawpy): %s", e)
        return None


class WriteWorker(QThread):
    """選んだ写真に GPS 座標を書き込む。"""

    # (何件目, 全体の件数, ファイル名)
    progress = Signal(int, int, str)
    # (ファイルのパス, 成功したか)
    file_done = Signal(str, bool)
    # (成功した件数, 全体の件数)
    finished_writing = Signal(int, int)

    def __init__(self, paths: List[str], lat: float, lng: float, config: Any = None) -> None:
        super().__init__()
        self.paths = list(paths)
        self.lat = lat
        self.lng = lng
        self.et = ExifToolClient(config=config)
        logger.info("GPS書込開始: %d ファイル, lat=%.6f, lng=%.6f", len(self.paths), lat, lng)

    def run(self) -> None:
        total = len(self.paths)
        success = 0
        for i, path in enumerate(self.paths):
            name = os.path.basename(path)
            self.progress.emit(i + 1, total, name)
            ok = self.et.write_gps(Path(path), self.lat, self.lng, timeout=10)
            if ok:
                success += 1
            else:
                logger.warning("GPS書込失敗: %s", name)
            self.file_done.emit(path, ok)
        logger.info("GPS書込完了: %d/%d ファイル", success, total)
        self.finished_writing.emit(success, total)
