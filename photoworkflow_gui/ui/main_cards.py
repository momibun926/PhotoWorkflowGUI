"""メイン画面の6枚のカードの中身（入力欄・まとめの項目・カードの中のボタン）。

MainCards は設定を読むたびに作り直す（コピー先の数が設定で変わるため）。カードの中のボタンが
押されたときの処理は、作るときに渡す関数（MainWindow のもの）を呼ぶ。カードを並べる・値を入れる・
実行する、は main_window.py にある。
"""

from typing import Any, Callable, Dict, List, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QPushButton,
    QRadioButton,
    QWidget,
)

from photoworkflow_gui.core.folder_flow import copy_target_fields
from photoworkflow_gui.core.frame_catalog import FrameCatalog
from photoworkflow_gui.core.steps import STEPS, StepInfo
from photoworkflow_gui.ui.fields import CheckField, ChoiceField, FolderField, TextField
from photoworkflow_gui.ui.step_card import StepCard


class MainCards:
    """6枚のカードと、カードの中の部品（位置情報なしへのリンク、対象の写真、5 のボタン）。

    Args:
        config: 読んだ設定（コピー先の欄を config.json の書き方に合わせるため）。読めていなければ None
        open_card: 「位置情報なし → 手動で付ける」で、そのカードを開く
        show_frame_preview: 6 の「プレビュー」
        open_tsv / open_exif_folder: 5 の「TSV を開く」「フォルダを開く」
    """

    def __init__(self, config: Any, open_card: Callable[[str], None], show_frame_preview: Callable[[], Any],
                 open_tsv: Callable[[], None], open_exif_folder: Callable[[], None]) -> None:
        self.config = config
        self._open_card = open_card
        self._show_frame_preview = show_frame_preview
        self._open_tsv = open_tsv
        self._open_exif_folder = open_exif_folder
        builders = {
            "gpx_import": self._card_gpx_import,
            "gps_tag": self._card_gps_tag,
            "manual_gps": self._card_manual_gps,
            "copy": self._card_copy,
            "exif_export": self._card_exif_export,
            "frame": self._card_frame,
        }
        self.cards: Dict[str, StepCard] = {step.key: builders[step.key](step) for step in STEPS}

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
        self.missing_link.clicked.connect(lambda: self._open_card("manual_gps"))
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

    def _copy_target_fields(self) -> List[Tuple[str, str]]:
        """JPEG の追加のコピー先の欄（ラベル, キー）。config.json の書き方に合わせる。"""
        return copy_target_fields(self.config)

    def _card_exif_export(self, step: StepInfo) -> StepCard:
        card = StepCard(step)
        card.add_field(FolderField("元フォルダ", "directories.to_note"))
        card.add_hint("出力先: 元フォルダ\\exif_data（TSV と写真ごとの .exif）")
        card.add_kv("written", "書き出した写真")
        buttons = QWidget()
        box = QHBoxLayout(buttons)
        box.setContentsMargins(0, 4, 0, 0)
        self.open_tsv_button = QPushButton("TSV を開く")
        self.open_tsv_button.clicked.connect(lambda: self._open_tsv())
        self.open_exif_folder_button = QPushButton("フォルダを開く")
        self.open_exif_folder_button.clicked.connect(lambda: self._open_exif_folder())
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
        preview.clicked.connect(lambda: self._show_frame_preview())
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
