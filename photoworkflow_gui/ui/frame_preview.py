"""フレームのプレビュー。

選んだ写真（なければ見本の画像）に、選んだフレームを付けた見た目を表示する。
画像はメモリの中で作るだけで、ファイルには保存しない。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageOps
from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from photoworkflow_gui.core import constants
from photoworkflow_gui.core.exif_utils import ExifReader, PhotoMetadata, path_key
from photoworkflow_gui.core.frame_processor import ImageProcessor
from photoworkflow_gui.ui.background import BackgroundTask

#: プレビューで作る画像の長辺（px）。余白や文字は長辺に合わせて決まるので、小さくしても見た目は同じ
PREVIEW_LONG_SIDE = 1600
#: 写真の選択肢の「見本の画像」
SAMPLE = ""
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
            meta = processor.with_location(meta)
    img.thumbnail((PREVIEW_LONG_SIDE, PREVIEW_LONG_SIDE))
    return processor.compose(img, meta, photo.name if photo else "sample"), note


def to_qimage(img: Image.Image) -> QImage:
    data = img.convert("RGB").tobytes("raw", "RGB")
    qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format.Format_RGB888)
    return qimg.copy()  # data が消えても使えるように複製する


class FramePreviewDialog(QDialog):
    """フレームのプレビュー。「このフレームを使う」で 6 フレーム付与のカードの欄に入れる。"""

    use_frame = Signal(object)   # フレームの設定（カードの欄の値）

    def __init__(self, options: Sequence[Tuple[str, Any]], frame: Any, folder: Optional[Path],
                 config: Any = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("フレームのプレビュー")
        self.setObjectName("previewDialog")
        self.config = config
        self._task: Optional[BackgroundTask] = None
        self._pending = False
        self._pixmap: Optional[QPixmap] = None

        title = QLabel("フレームのプレビュー")
        title.setObjectName("dialogTitle")
        lead = QLabel("写真にフレームを付けた見た目です。ファイルは作りません。")
        lead.setProperty("class", "lead")

        self.frame_combo = QComboBox()
        self.frame_combo.setAccessibleName("フレーム")
        for text, value in options:
            self.frame_combo.addItem(text, value)
        index = self.frame_combo.findData(frame)
        if index < 0 and frame:
            self.frame_combo.addItem(str(frame), frame)
            index = self.frame_combo.count() - 1
        self.frame_combo.setCurrentIndex(max(index, 0))

        self.photo_combo = QComboBox()
        self.photo_combo.setAccessibleName("写真")
        self.photo_combo.setMinimumWidth(280)
        photos = photo_files(folder, config)
        for photo in photos:
            self.photo_combo.addItem(photo.name, str(photo))
        self.photo_combo.addItem("見本の画像", SAMPLE)
        browse = QPushButton("ほかの写真…")
        browse.clicked.connect(self._browse)
        self.folder = folder

        controls = QHBoxLayout()
        controls.setSpacing(8)
        for label, widget in (("フレーム", self.frame_combo), ("写真", self.photo_combo)):
            lab = QLabel(label)
            lab.setProperty("class", "lead")
            controls.addWidget(lab)
            controls.addWidget(widget)
        controls.addWidget(browse)
        controls.addStretch(1)

        self.image = QLabel("作成中…")
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setMinimumSize(640, 440)
        self.image.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.image.setObjectName("previewImage")
        self.note = QLabel("")
        self.note.setProperty("class", "smallMute")

        self.use_button = QPushButton("このフレームを使う")
        self.use_button.setObjectName("primaryButton")
        self.use_button.setToolTip("6 フレーム付与のカードの「フレーム」をこれにします（保存はしません）")
        self.use_button.clicked.connect(self._use)
        close = QPushButton("閉じる")
        close.clicked.connect(self.close)
        buttons = QHBoxLayout()
        buttons.addWidget(self.note, 1)
        buttons.addWidget(close)
        buttons.addWidget(self.use_button)

        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        box.setSpacing(10)
        box.addWidget(title)
        box.addWidget(lead)
        box.addLayout(controls)
        box.addWidget(self.image, 1)
        box.addLayout(buttons)
        self.resize(980, 760)

        self.frame_combo.currentIndexChanged.connect(self.refresh)
        self.photo_combo.currentIndexChanged.connect(self.refresh)
        self.refresh()

    # ---- 選んだもの ----
    def frame_value(self) -> Any:
        return self.frame_combo.currentData()

    def yaml_path(self) -> Path:
        value = self.frame_value()
        if self.config is not None:
            return Path(self.config.resolve_frame(value))
        from photoworkflow_gui.core.frame_catalog import FrameCatalog

        return FrameCatalog().resolve(value)

    def photo(self) -> Optional[Path]:
        value = self.photo_combo.currentData()
        return Path(value) if value else None

    # ---- 作成 ----
    @Slot()
    def refresh(self) -> None:
        """今の選択でプレビューを作り直す。作成中なら、終わってからもう一度作る。"""
        if self.is_busy():
            self._pending = True
            return
        self.image.setText("作成中…")
        self.note.setText("")
        yaml_path, photo, config = self.yaml_path(), self.photo(), self.config

        def render():
            img, note = render_preview(yaml_path, photo, config)
            return to_qimage(img), note

        self._task = BackgroundTask(render, self)
        self._task.done.connect(lambda result: self._show(*result))
        self._task.failed.connect(self._failed)
        self._task.finished.connect(self._on_finished)
        self._task.start()

    def is_busy(self) -> bool:
        return self._task is not None

    def wait(self, ms: int = 30000) -> None:
        """テスト用: 作成が終わるまで待つ（作り直しの予約があれば、それも）。"""
        while self._task is not None:
            self._task.wait(ms)

    @Slot()
    def _on_finished(self) -> None:
        self._task = None
        if self._pending:
            self._pending = False
            self.refresh()

    @Slot(object, str)
    def _show(self, qimage: QImage, note: str) -> None:
        self._pixmap = QPixmap.fromImage(qimage)
        self._fit()
        self.note.setText(note)

    @Slot(str)
    def _failed(self, message: str) -> None:
        self._pixmap = None
        self.image.setPixmap(QPixmap())
        self.image.setText(f"プレビューを作れませんでした:\n{message}")

    def _fit(self) -> None:
        if self._pixmap is None:
            return
        size = self.image.size()
        self.image.setPixmap(self._pixmap.scaled(size.width() - 16, size.height() - 16,
                                                 Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._task is not None:
            self._task.wait(10000)
        super().closeEvent(event)

    # ---- 操作 ----
    @Slot()
    def _browse(self) -> None:
        start = str(self.folder) if self.folder else ""
        name, _ = QFileDialog.getOpenFileName(self, "写真を選ぶ", start, "写真 (*.jpg *.jpeg *.png)")
        if not name:
            return
        index = self.photo_combo.findData(name)
        if index < 0:
            self.photo_combo.insertItem(0, Path(name).name, name)
            index = 0
        self.photo_combo.setCurrentIndex(index)

    @Slot()
    def _use(self) -> None:
        self.use_frame.emit(self.frame_value())
        self.close()
