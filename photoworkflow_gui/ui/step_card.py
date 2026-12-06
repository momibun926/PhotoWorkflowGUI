"""メイン画面のステップのカード1枚。

左: 番号・名前・実行ボタン / 中央: 入力欄 / 右: 状態（バッジ・バー・件数のまとめ）。
画面レイアウト「写真整理ワークフロー 画面レイアウト」のメイン画面の1段に合わせている。
"""

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from photoworkflow_gui.core.steps import StepInfo
from photoworkflow_gui.ui import theme
from photoworkflow_gui.ui.fields import Field, FolderField, TextField

#: 状態ごとのバッジの文字（done は時刻を付ける）
STATE_TEXT = {"idle": "未実行", "running": "実行中…", "done": "完了", "attention": "完了（要確認あり）",
              "failed": "失敗"}


def _label(text: str = "", cls: str = "", wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(wrap)
    if cls:
        label.setProperty("class", cls)
    return label


class StepCard(QFrame):
    """ステップのカード。run_requested は実行ボタンが押されたとき。"""

    run_requested = Signal()
    fields_changed = Signal()

    def __init__(self, step: StepInfo, run_text: str = "実行", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.step = step
        self.state = "idle"
        self.run_text = run_text
        self.fields: List[Field] = []
        self.kv: Dict[str, QLabel] = {}
        self.setObjectName("stepCard")
        self.setAccessibleName(f"{step.number} {step.short_label}")

        # 左: 番号・名前・実行ボタン
        left = QWidget()
        left.setObjectName("cardLeft")
        left.setFixedWidth(210)
        number = QLabel(str(step.number))
        number.setObjectName("stepNumber")
        title = QLabel(step.short_label)
        title.setObjectName("stepTitle")
        title.setWordWrap(True)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(number, 0, Qt.AlignmentFlag.AlignBaseline)
        head.addWidget(title, 1, Qt.AlignmentFlag.AlignBaseline)
        self.run_button = QPushButton(run_text)
        self.run_button.setObjectName("runButton")
        self.run_button.clicked.connect(self.run_requested)
        left_box = QVBoxLayout(left)
        left_box.setContentsMargins(16, 16, 16, 16)
        left_box.setSpacing(10)
        left_box.addLayout(head)
        left_box.addWidget(self.run_button)
        left_box.addStretch(1)

        # 中央: 入力欄
        middle = QWidget()
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(8)
        self.grid.setColumnMinimumWidth(0, 140)
        self.grid.setColumnStretch(1, 1)
        self.notice = _label("", "notice", wrap=True)
        self.notice.hide()
        middle_box = QVBoxLayout(middle)
        middle_box.setContentsMargins(16, 16, 16, 16)
        middle_box.setSpacing(8)
        middle_box.addLayout(self.grid)
        middle_box.addWidget(self.notice)
        middle_box.addStretch(1)
        self._row = 0

        # 右: 状態
        side = QWidget()
        side.setObjectName("cardSide")
        side.setFixedWidth(300)
        self.badge = QLabel()
        self.badge.setObjectName("badge")
        status_row = QHBoxLayout()
        status_row.addWidget(_label("状態", "sideLabel"))
        status_row.addStretch(1)
        status_row.addWidget(self.badge)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.progress_label = _label("", "hint")
        self.progress_label.hide()
        self.side_box = QVBoxLayout(side)
        self.side_box.setContentsMargins(16, 16, 16, 16)
        self.side_box.setSpacing(6)
        self.side_box.addLayout(status_row)
        self.side_box.addWidget(self.bar)
        self.side_box.addWidget(self.progress_label)
        self.kv_box = QVBoxLayout()
        self.kv_box.setSpacing(0)
        self.side_box.addLayout(self.kv_box)
        self.side_box.addStretch(1)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(left)
        layout.addWidget(middle, 1)
        layout.addWidget(side)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

        self.set_state("idle")
        self.set_next(False)

    # ---- 入力欄 ----
    def add_field(self, field: Field) -> Field:
        """入力欄を1行足す。保存した値と違うときは、下に「保存した値に戻す」を出す。"""
        row = self._row
        if isinstance(field, FolderField):
            self.grid.addWidget(_label(field.label, "fieldLabel"), row, 0)
            self.grid.addWidget(field.edit, row, 1)
            self.grid.addWidget(field.browse, row, 2)
        elif isinstance(field, TextField):
            self.grid.addWidget(_label(field.label, "fieldLabel"), row, 0)
            box = QHBoxLayout()
            box.addWidget(field.edit)
            if field.hint:
                box.addWidget(_label(field.hint, "hint"))
            box.addStretch(1)
            self.grid.addLayout(box, row, 1, 1, 2)
        elif field.label and field.widgets and not field.widgets[0].inherits("QCheckBox"):
            self.grid.addWidget(_label(field.label, "fieldLabel"), row, 0)
            box = QHBoxLayout()
            for w in field.widgets:
                box.addWidget(w)
            box.addStretch(1)
            self.grid.addLayout(box, row, 1, 1, 2)
        else:
            box = QHBoxLayout()
            for w in field.widgets:
                box.addWidget(w)
            box.addStretch(1)
            self.grid.addLayout(box, row, 1, 1, 2)

        # 保存した値と違うときの注意と、戻すボタン
        note = _label("", "changedNote")
        back = QPushButton("保存した値に戻す")
        back.setMaximumHeight(26)
        back.clicked.connect(field.revert)
        note_box = QHBoxLayout()
        note_box.setContentsMargins(0, 0, 0, 0)
        note_box.addWidget(note)
        note_box.addWidget(back)
        note_box.addStretch(1)
        note_widget = QWidget()
        note_widget.setLayout(note_box)
        note_widget.hide()
        self.grid.addWidget(note_widget, row + 1, 1, 1, 2)
        self._row += 2

        def refresh() -> None:
            changed = field.is_changed()
            note_widget.setVisible(changed and field.key is not None)
            if changed:
                saved = field.saved
                if isinstance(saved, bool):
                    saved = "オン" if saved else "オフ"
                note.setText(f"保存した設定（{saved if saved not in (None, '') else '空'}）から変更しています")
            self.fields_changed.emit()

        field.changed.connect(refresh)
        field._card_refresh = refresh  # load() のあとに呼ぶため
        self.fields.append(field)
        return field

    def add_hint(self, text: str) -> QLabel:
        """入力欄の下に説明を1行足す。"""
        label = _label(text, "hint", wrap=True)
        self.grid.addWidget(label, self._row, 1, 1, 2)
        self._row += 1
        return label

    def add_widget_row(self, label: str, widget: QWidget) -> None:
        """入力欄以外のもの（ラジオボタンなど）を1行足す。"""
        if label:
            self.grid.addWidget(_label(label, "fieldLabel"), self._row, 0)
        self.grid.addWidget(widget, self._row, 1, 1, 2)
        self._row += 1

    def load_fields(self, values: Dict[str, object]) -> None:
        """保存した値を入力欄に入れる（values は key → 値）。"""
        for field in self.fields:
            if field.key is not None:
                field.load(values.get(field.key))
                field._card_refresh()

    def overrides(self) -> Dict[str, object]:
        """このカードで実行するときに使う値（key → 値）。"""
        return {f.key: f.value() for f in self.fields if f.key is not None}

    def has_changes(self) -> bool:
        return any(f.is_changed() for f in self.fields)

    def set_notice(self, text: Optional[str]) -> None:
        self.notice.setText(text or "")
        self.notice.setVisible(bool(text))

    # ---- 右: まとめ ----
    def add_kv(self, name: str, label: str, value: str = "–") -> QLabel:
        """まとめの1行（名前と数）を足す。"""
        row = QFrame()
        row.setProperty("class", "kvRule")
        box = QHBoxLayout(row)
        box.setContentsMargins(0, 3, 0, 3)
        box.addWidget(QLabel(label))
        box.addStretch(1)
        value_label = _label(value, "kvValue")
        value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(value_label)
        self.kv_box.addWidget(row)
        self.kv[name] = value_label
        return value_label

    def add_kv_widget(self, label: str, widget: QWidget) -> None:
        """まとめの1行の値の代わりにボタンなどを置く。"""
        row = QHBoxLayout()
        row.setContentsMargins(0, 3, 0, 3)
        row.addWidget(QLabel(label))
        row.addStretch(1)
        row.addWidget(widget)
        self.kv_box.addLayout(row)

    def add_side_widget(self, widget: QWidget) -> None:
        self.kv_box.addWidget(widget)

    def set_kv(self, name: str, value: str) -> None:
        if name in self.kv:
            self.kv[name].setText(value)

    # ---- 状態 ----
    def set_state(self, state: str, when: str = "") -> None:
        """状態（idle / running / done / attention / failed）を出す。"""
        self.state = state
        fg, bg = theme.BADGES[state]
        text = STATE_TEXT[state]
        if state == "done" and when:
            text = f"完了 {when}"
        self.badge.setText(text)
        self.badge.setStyleSheet(f"color: {fg}; background: {bg};")
        self.bar.setStyleSheet(theme.bar_style(state))
        if state == "running":
            self.bar.setMaximum(0)  # 件数が分かるまでは動くだけのバー
            self.progress_label.setText("")
        else:
            self.bar.setMaximum(100)
            self.bar.setValue(0 if state == "idle" else 100)
            self.progress_label.hide()
        # 実行し終えたカードは「もう一度実行」に
        done = state in ("done", "attention")
        self.run_button.setText("もう一度実行" if done and self.run_text == "実行" else self.run_text)
        self.run_button.setProperty("ghost", done)
        self.run_button.style().unpolish(self.run_button)
        self.run_button.style().polish(self.run_button)

    def show_progress(self, label: str, current: int, total: int, name: str) -> None:
        self.bar.setMaximum(max(total, 1))
        self.bar.setValue(current)
        self.progress_label.setText(f"{label} {current}/{total}　{name}")
        self.progress_label.show()

    def set_next(self, is_next: bool) -> None:
        """次に実行するカードとして青い枠で目立たせる。"""
        self.setProperty("next", is_next)
        self.style().unpolish(self)
        self.style().polish(self)
        for child in self.findChildren(QLabel):
            if child.objectName() == "stepNumber":
                child.style().unpolish(child)
                child.style().polish(child)
