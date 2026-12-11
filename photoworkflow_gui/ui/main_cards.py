"""メイン画面の6枚のカードの中身（入力欄・まとめの項目・カードの中のボタン）。

MainWindow が受け継いで使う。カードを並べる・値を入れる・実行する、は main_window.py にある。
"""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QUrl, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QPushButton,
    QRadioButton,
    QWidget,
)

from photoworkflow_gui.core.events import ExifExportResult
from photoworkflow_gui.core.frame_catalog import FrameCatalog
from photoworkflow_gui.core.steps import StepInfo
from photoworkflow_gui.core.workflow import EXIF_TSV_NAME
from photoworkflow_gui.ui.fields import CheckField, ChoiceField, FolderField, TextField
from photoworkflow_gui.ui.step_card import StepCard


class CardsMixin:
    """6枚のカードを作る（MainWindow 用）。"""

    def _card_gpx_import(self, step: StepInfo) -> StepCard:
        card = StepCard(step)
        card.add_field(FolderField("取り込み元", "gpx_import.source_dir"))
        card.add_field(FolderField("保存先", "directories.from_camera"))
        card.add_kv("files", "位置情報ファイル数")
        card.add_kv("latest", "最新のファイル")
        card.add_kv("date", "最新の日付")
        return card

    def _card_gps_tag(self, step: StepInfo) -> StepCard:
        card = StepCard(step)
        card.add_field(FolderField("フォルダ", "directories.from_camera"))
        card.add_field(TextField("時計のずれ補正", "gps.camera_clock_offset", hint="GPS時刻 − カメラ時刻"))
        card.add_kv("targets", "対象ファイル数")
        card.add_kv("with", "位置情報あり")
        self.missing_link = QPushButton("–")
        self.missing_link.setObjectName("linkButton")
        self.missing_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.missing_link.clicked.connect(lambda: self.open_card("manual_gps"))
        card.add_kv_widget("位置情報なし", self.missing_link)
        return card

    def _card_manual_gps(self, step: StepInfo) -> StepCard:
        card = StepCard(step, run_text="地図で開く")
        card.add_field(FolderField("フォルダ", "directories.from_camera"))
        target = QWidget()
        box = QHBoxLayout(target)
        box.setContentsMargins(0, 0, 0, 0)
        self.target_all = QRadioButton("すべて")
        self.target_missing = QRadioButton("位置情報なし")
        self.target_missing.setChecked(True)
        group = QButtonGroup(target)
        group.addButton(self.target_all)
        group.addButton(self.target_missing)
        box.addWidget(self.target_all)
        box.addWidget(self.target_missing)
        box.addStretch(1)
        card.add_widget_row("対象の写真", target)
        card.add_kv("tagged", "地図で付けた写真", "0")
        card.add_kv("remaining", "残り（位置情報なし）")
        return card

    def _card_copy(self, step: StepInfo) -> StepCard:
        card = StepCard(step)
        card.add_field(FolderField("元フォルダ", "directories.from_camera"))
        card.add_field(FolderField("RAW 保存先", "directories.base"))
        card.add_hint("保存先の下に 年\\月\\年月日 のフォルダを作ります")
        for label, key in self._copy_target_fields():
            card.add_field(FolderField(label, key))
        card.add_field(FolderField("note", "directories.to_note"))
        card.add_field(ChoiceField("コピー後の元ファイル", "copy.trash_sources",
                                   [("ゴミ箱へ移す", True), ("そのまま残す", False)], width=200))
        card.add_kv("jpeg", "JPEG コピー")
        card.add_kv("raw", "RAW コピー")
        card.add_kv("unknown", "撮影日なし（unknown）")
        card.add_kv("trashed", "ゴミ箱へ移した元")
        return card

    def _copy_target_fields(self):
        """JPEG の追加のコピー先の欄（ラベル, キー）。config.json の書き方に合わせる。"""
        if self.config is None:
            return []
        targets = self.config.config.get("copy_targets")
        if isinstance(targets, list):
            single = len(targets) == 1
            return [("JPEGバックアップ" if single else f"JPEGバックアップ（{t.get('name', i + 1)}）",
                     f"copy_targets.{i}.path") for i, t in enumerate(targets) if isinstance(t, dict)]
        if (self.config.config.get("directories") or {}).get("to_amazon_jpeg"):
            return [("JPEGバックアップ", "directories.to_amazon_jpeg")]
        return []

    def _card_exif_export(self, step: StepInfo) -> StepCard:
        card = StepCard(step)
        card.add_field(FolderField("元フォルダ", "directories.to_note"))
        card.add_hint("出力先: 元フォルダ\\exif_data（TSV と写真ごとの .exif）")
        card.add_kv("written", "書き出した写真")
        buttons = QWidget()
        box = QHBoxLayout(buttons)
        box.setContentsMargins(0, 4, 0, 0)
        self.open_tsv_button = QPushButton("TSV を開く")
        self.open_tsv_button.clicked.connect(self._open_tsv)
        self.open_exif_folder_button = QPushButton("フォルダを開く")
        self.open_exif_folder_button.clicked.connect(self._open_exif_folder)
        box.addWidget(self.open_tsv_button)
        box.addWidget(self.open_exif_folder_button)
        box.addStretch(1)
        card.add_side_widget(buttons)
        return card

    def _card_frame(self, step: StepInfo) -> StepCard:
        card = StepCard(step)
        card.add_field(FolderField("元フォルダ", "directories.to_note"))
        frame = ChoiceField("フレーム", "external_tools.flame_config", self._frame_options())
        preview = QPushButton("プレビュー")
        preview.setToolTip("元フォルダの写真に、選んだフレームを付けた見た目を見る（ファイルは作りません）")
        preview.clicked.connect(lambda: self.show_frame_preview())
        frame.widgets.append(preview)
        card.add_field(frame)
        card.add_field(CheckField("作成済みの写真も作り直す", "frame.overwrite_existing"))
        card.add_kv("created", "新しく作成")
        card.add_kv("skipped", "作成済みで飛ばした")
        return card

    @staticmethod
    def _frame_options():
        """フレームの選択肢（アプリの frames/ にあるレイアウト YAML）。"""
        return FrameCatalog().options()

    # ---- 5 のボタン ----
    def _exif_dir(self) -> Path:
        folder = self.cards["exif_export"].overrides().get("directories.to_note") or ""
        return Path(folder) / "exif_data"

    def _exif_result(self) -> Optional[ExifExportResult]:
        """最後に実行した 5 EXIF抽出・書き出しの結果。まだ実行していなければ None。"""
        last = self.results.get("exif_export")
        return last if isinstance(last, ExifExportResult) else None

    @Slot()
    def _open_tsv(self) -> None:
        last = self._exif_result()
        tsv = Path(last.tsv_path if last and last.tsv_path else self._exif_dir() / EXIF_TSV_NAME)
        if tsv.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(tsv)))

    @Slot()
    def _open_exif_folder(self) -> None:
        last = self._exif_result()
        folder = Path(last.output_dir if last and last.output_dir else self._exif_dir())
        if not folder.is_dir():
            folder = folder.parent
        if folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
