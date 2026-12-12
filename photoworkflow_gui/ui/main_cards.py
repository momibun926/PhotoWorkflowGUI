"""メイン画面の6枚のカード。ステップの宣言（application/steps.py）から汎用に組み立てる。

MainCards は設定を読むたびに作り直す（コピー先の数が設定で変わるため）。宣言に名前で書かれた
画面だけの部品（位置情報なしへのリンク、対象の写真、5 のボタン、6 のプレビュー）はここで作り、
押されたときは作るときに渡した関数（MainWindow のもの）を呼ぶ。カードを並べる・値を入れる・
実行する、は main_window.py にある。
"""

from typing import Any, Callable, Dict, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QPushButton,
    QRadioButton,
    QWidget,
)

from photoworkflow_gui.application.steps import (
    CHECK, CHOICE, DEFINITIONS, FOLDER, TEXT, ConfigFields, FieldSpec, Hint, PartRow, StepDefinition,
)
from photoworkflow_gui.ui.fields import CheckField, ChoiceField, Field, FolderField, TextField
from photoworkflow_gui.ui.step_card import StepCard


def make_field(spec: FieldSpec) -> Field:
    """欄の宣言から入力欄を作る。"""
    if spec.kind == FOLDER:
        return FolderField(spec.label, spec.key)
    if spec.kind == TEXT:
        return TextField(spec.label, spec.key, hint=spec.hint, **({"width": spec.width} if spec.width else {}))
    if spec.kind == CHOICE:
        return ChoiceField(spec.label, spec.key, spec.choices(), **({"width": spec.width} if spec.width else {}))
    if spec.kind == CHECK:
        return CheckField(spec.label, spec.key)
    raise ValueError(f"知らない欄の種類です: {spec.kind}")


class MainCards:
    """6枚のカードと、カードの中の部品（位置情報なしへのリンク、対象の写真、5 のボタン）。

    Args:
        config: 読んだ設定（コピー先の欄を config.json の書き方に合わせるため）。読めていなければ None
        open_card: 「位置情報なし → 手動で付ける」で、そのカードを開く
        show_frame_preview: 6 の「プレビュー」
        open_tsv / open_exif_folder: 5 の「TSV を開く」「フォルダを開く」
        definitions: ステップの宣言（テストで差し替える）
    """

    def __init__(self, config: Any, open_card: Callable[[str], None], show_frame_preview: Callable[[], Any],
                 open_tsv: Callable[[], None], open_exif_folder: Callable[[], None],
                 definitions: Sequence[StepDefinition] = DEFINITIONS) -> None:
        """カードを作るための設定と、カードの中のボタンから呼ぶ処理を受け取る。"""
        self.config = config
        self._open_card = open_card
        self._show_frame_preview = show_frame_preview
        self._open_tsv = open_tsv
        self._open_exif_folder = open_exif_folder
        self._parts: Dict[str, Callable[[], QWidget]] = {
            "missing_link": self._part_missing_link,
            "manual_target": self._part_manual_target,
            "exif_buttons": self._part_exif_buttons,
            "frame_preview": self._part_frame_preview,
        }
        self.cards: Dict[str, StepCard] = {d.key: self._build(d) for d in definitions}

    def _build(self, definition: StepDefinition) -> StepCard:
        """ステップの定義から、カード（欄・説明・部品・状態の欄）を1枚作る。"""
        card = StepCard(definition.info, run_text=definition.run_text)
        for item in definition.items:
            if isinstance(item, FieldSpec):
                self._add_field(card, item)
            elif isinstance(item, ConfigFields):
                for spec in item.make(self.config):
                    self._add_field(card, spec)
            elif isinstance(item, Hint):
                card.add_hint(item.text)
            elif isinstance(item, PartRow):
                card.add_widget_row(item.label, self._parts[item.part]())
        for s in definition.summary:
            if s.part:
                card.add_kv_widget(s.label, self._parts[s.part]())
            else:
                card.add_kv(s.name, s.label, s.initial)
        if definition.side_part:
            card.add_side_widget(self._parts[definition.side_part]())
        return card

    def _add_field(self, card: StepCard, spec: FieldSpec) -> None:
        field = make_field(spec)
        if spec.part:
            field.widgets.append(self._parts[spec.part]())
        card.add_field(field)

    # ---- 画面だけの部品 ----
    def _part_missing_link(self) -> QWidget:
        self.missing_link = QPushButton("–")
        self.missing_link.setObjectName("linkButton")
        self.missing_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.missing_link.clicked.connect(lambda: self._open_card("manual_gps"))
        return self.missing_link

    def _part_manual_target(self) -> QWidget:
        """手動GPS情報付与の「対象」（すべて / 位置情報なし）のラジオボタン。"""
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
        return target

    def _part_exif_buttons(self) -> QWidget:
        """EXIF抽出・書き出しの「TSV を開く」「フォルダを開く」ボタン。"""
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
        return buttons

    def _part_frame_preview(self) -> QWidget:
        preview = QPushButton("プレビュー")
        preview.setToolTip("元フォルダの写真に、選んだフレームを付けた見た目を見る（ファイルは作りません）")
        preview.clicked.connect(lambda: self._show_frame_preview())
        return preview
