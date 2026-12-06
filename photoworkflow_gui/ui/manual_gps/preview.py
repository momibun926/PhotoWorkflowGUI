"""写真を大きく表示し、撮影情報（EXIF）を並べるダイアログ（手動GPS付与でダブルクリックしたとき）。"""

import os
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from photoworkflow_gui.core.exiftool_client import ExifToolClient
from photoworkflow_gui.ui import theme
from photoworkflow_gui.ui.manual_gps.workers import apply_orientation, target_extensions

EXIF_TAGS = ["Model", "LensID", "LensModel", "ExposureTime", "FNumber",
             "ISO", "FocalLength", "DateTimeOriginal", "ImageSize"]


def format_technical_terms(text: str) -> str:
    """カメラ・レンズ名の表記ゆれを直す（例: Z50_2 → Z50II）。"""
    if not text:
        return ""
    return (text.replace("Z50_2", "Z50II").replace("Z50 2", "Z50II").replace("Z50ii", "Z50II")
            .replace("dx", "DX").replace("vr", "VR"))


class PreviewDialog(QDialog):
    def __init__(self, path: str, config: Any = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.path = path
        self.config = config
        self.setWindowTitle(f"プレビュー: {os.path.basename(path)}")
        layout = QHBoxLayout(self)
        self.image_label = QLabel("読み込み中...")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setStyleSheet("background-color: #111111;")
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
        et = ExifToolClient(config=self.config)
        self._load_image(et)
        self._load_exif(et)

    def _load_exif(self, et: ExifToolClient) -> None:
        try:
            res = et.get_tags_text(Path(self.path), EXIF_TAGS)
            rows = []
            for line in res.strip().split("\n"):
                if ":" in line:
                    key, val = line.split(":", 1)
                    rows.append(f"<b style='color:{theme.MUTE.name()};'>{key.strip()}</b><br>"
                                f"{format_technical_terms(val.strip())}")
            self.exif_label.setText("<br><br>".join(rows) or "EXIF 情報が見つかりませんでした。")
        except Exception as e:  # noqa: BLE001
            self.exif_label.setText(f"EXIF 取得エラー: {e}")

    def _load_image(self, et: ExifToolClient) -> None:
        try:
            res = et.run_raw(["-Orientation", "-n", "-S", self.path])
            orientation = int(res.split(": ")[1]) if "Orientation:" in res else 1
            _, raw_exts = target_extensions(self.config)
            if os.path.splitext(self.path)[1].lower() in raw_exts:
                data = (et.get_binary_tag(Path(self.path), "JpgFromRaw")
                        or et.get_binary_tag(Path(self.path), "PreviewImage"))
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
