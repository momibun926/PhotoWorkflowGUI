"""写真の読み込み（サムネイルと GPS の有無）と、GPS の書き込みを別スレッドで行う。

処理そのもの（exiftool での読み取り・書き込み）は core/manual_gps にあり、ここは別スレッドで呼んで
結果を Qt のシグナルにするだけ。CUI 版の manual_gps_tagger.py の LoadWorker / WriteWorker がもと。
"""

import logging
import os
from pathlib import Path
from typing import Any, List, Optional

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QImage, QTransform

from photoworkflow_gui.core import manual_gps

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

    def run(self) -> None:
        try:
            files = manual_gps.list_photos(Path(self.directory), self.config)
            total = len(files)
            if total == 0:
                logger.info("手動GPS付与: 対象の写真がありません: %s", self.directory)
                self.finished_loading.emit(0)
                return
            scanner = manual_gps.GpsScanner(Path(self.directory), self.config)
            for i, f in enumerate(files):
                if not self._is_running:
                    logger.info("手動GPS付与: 読み込みを中止")
                    break
                photo = scanner.photo(f)
                try:
                    qimg = self.load_thumbnail(os.path.join(self.directory, f), photo.orientation)
                except Exception as e:  # noqa: BLE001 1枚の失敗で全体を止めない
                    logger.error("サムネイル読み込みエラー (%s): %s", f, e)
                    qimg = None
                gps_info = {"state": photo.state, "lat": photo.lat, "lng": photo.lng}
                self.progress.emit(i + 1, total, f, qimg, gps_info)

            if scanner.fallback_count:
                logger.warning("一括取得で見つからず個別に再取得したファイル: %d/%d 件",
                               scanner.fallback_count, total)
            self.finished_loading.emit(total)
        except Exception as e:  # noqa: BLE001
            logger.error("手動GPS付与の読み込みエラー: %s", e, exc_info=True)
            self.finished_loading.emit(0)

    def stop(self) -> None:
        """読み込みを止める（次の1枚に進む前に止まる）。"""
        self._is_running = False

    def load_thumbnail(self, path: str, orientation: int) -> Optional[QImage]:
        qimg: Optional[QImage] = None
        if manual_gps.is_raw(path, self.config):
            # RAW は QImage で開けないため、埋め込みのプレビュー画像を使う
            data = manual_gps.embedded_preview(Path(path), self.config)
            qimg = QImage.fromData(data) if data else None
        else:
            qimg = QImage(path)
        if qimg is None or qimg.isNull():
            return None
        qimg = apply_orientation(qimg, orientation)
        return qimg.scaled(self.thumb_size, self.thumb_size, Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)


class WriteWorker(QThread):
    """選んだ写真に GPS 座標を書き込む（core/manual_gps.write_gps を別スレッドで呼ぶ）。"""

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
        self.config = config
        self.result: Optional[manual_gps.ManualGpsResult] = None

    def run(self) -> None:
        def on_file(current: int, total: int, path: str, ok: bool) -> None:
            self.progress.emit(current, total, os.path.basename(path))
            self.file_done.emit(path, ok)

        self.result = manual_gps.write_gps(self.paths, self.lat, self.lng, self.config, on_file=on_file)
        self.finished_writing.emit(self.result.written, len(self.paths))
