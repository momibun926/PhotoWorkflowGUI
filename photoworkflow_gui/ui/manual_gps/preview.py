"""写真を大きく表示し、撮影情報（EXIF）を並べるダイアログ（手動GPS付与でダブルクリックしたとき）。"""

import os
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from photoworkflow_gui.core import manual_gps
from photoworkflow_gui.ui import theme
from photoworkflow_gui.ui.manual_gps.workers import apply_orientation


class PreviewDialog(QDialog):
    """写真を大きく表示し、横に撮影情報（EXIF）を並べるウィンドウ。"""
    def __init__(self, path: str, config: Any = None, parent: Optional[QWidget] = None) -> None:
        """path: 表示する写真、config: 設定（exiftool のパスと RAW の拡張子に使う）。"""
        super().__init__(parent)
        self.path = path
        self.config = config
        self.setWindowTitle(f"プレビュー: {os.path.basename(path)}")
        layout = QHBoxLayout(self)
        self.image_label = QLabel("読み込み中...")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setStyleSheet(f"background-color: {theme.P['PREVIEW_BG']};")
        layout.addWidget(self.image_label, 4)
        info = QFrame()
        info.setFixedWidth(300)
        info_box = QVBoxLayout(info)
        title = QLabel("撮影情報（EXIF）")
        title.setStyleSheet("font-weight: 700; font-size: 16px;")
        info_box.addWidget(title)
        self.exif_label = QLabel("取得中...")
        self.exif_label.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.exif_label.setWordWrap(True)
        self.exif_label.setTextFormat(Qt.TextFormat.RichText)
        info_box.addWidget(self.exif_label)
        info_box.addStretch()
        layout.addWidget(info)
        self.resize(1200, 800)
        # 表示の大きさが決まってから読み込む
        QTimer.singleShot(100, self.load_content)

    def load_content(self) -> None:
        self._load_image()
        self._load_exif()

    def _load_exif(self) -> None:
        try:
            rows = [f"<b style='color:{theme.MUTE.name()};'>{key}</b><br>{val}"
                    for key, val in manual_gps.exif_rows(Path(self.path), self.config)]
            self.exif_label.setText("<br><br>".join(rows) or "EXIF 情報が見つかりませんでした。")
        except Exception as e:  # noqa: BLE001
            self.exif_label.setText(f"EXIF 取得エラー: {e}")

    def _load_image(self) -> None:
        """写真を向きを直して表示する。RAW は埋め込みの JPEG を使う。"""
        try:
            orientation = manual_gps.read_orientation(Path(self.path), self.config)
            if manual_gps.is_raw(self.path, self.config):
                data = manual_gps.embedded_preview(Path(self.path), self.config,
                                                   tags=("JpgFromRaw", "PreviewImage"), use_rawpy=False)
                img = QImage.fromData(data) if data else QImage()
            else:
                img = QImage(self.path)
            if img.isNull():
                raise ValueError("画像を開けません")
            pix = QPixmap.fromImage(apply_orientation(img, orientation))
            self.image_label.setPixmap(pix.scaled(self.image_label.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                  Qt.TransformationMode.SmoothTransformation))
        except Exception:  # noqa: BLE001
            self.image_label.setText("プレビューに失敗しました。")
