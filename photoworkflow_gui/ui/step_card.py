"""メイン画面のステップのカード1枚。

見出しの行（開閉・番号・名前・ひとこと・状態・実行ボタン）はいつも見え、
入力欄と件数のまとめは開いたときだけ見える（6枚を1画面に収めるため）。
"""

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QToolButton,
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


def _field_label(text: str) -> QLabel:
    """入力欄の左のラベル。右寄せにして入力欄に近づける。"""
    label = _label(text, "fieldLabel")
    label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return label


class StepCard(QFrame):
    """ステップのカード。run_requested は実行ボタンが押されたとき。"""

    run_requested = Signal()
    fields_changed = Signal()

    def __init__(self, step: StepInfo, run_text: str = "実行", parent: Optional[QWidget] = None) -> None:
        """step: ステップの番号・名前など、run_text: 実行ボタンの文字。"""
        super().__init__(parent)
        self.step = step
        self.state = "idle"
        self.run_text = run_text
        self.fields: List[Field] = []
        self.kv: Dict[str, QLabel] = {}
        self._kv_labels: Dict[str, str] = {}
        self.setObjectName("stepCard")
        self.setAccessibleName(f"{step.number} {step.short_label}")

        # 見出しの行（いつも見える）: 開閉・番号・名前・ひとこと・状態・実行ボタン
        header = QWidget()
        header.setObjectName("cardHeader")
        header.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.header = header
        self.toggle_button = QToolButton()
        self.toggle_button.setObjectName("cardToggle")
        self.toggle_button.setAutoRaise(True)
        self.toggle_button.setAccessibleName("詳しく表示")
        self.toggle_button.clicked.connect(self._toggle)
        number = QLabel(str(step.number))
        number.setObjectName("stepNumber")
        self.title_button = QPushButton(step.short_label)
        self.title_button.setObjectName("stepTitle")
        self.title_button.setFlat(True)
        self.title_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title_button.clicked.connect(self._toggle)
        self.changed_mark = _label("変更あり", "changedMark")
        self.changed_mark.hide()
        self.summary = _label("", "summary")
        self.summary.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.badge = QLabel()
        self.badge.setObjectName("badge")
        self.run_button = QPushButton(run_text)
        self.run_button.setObjectName("runButton")
        self.run_button.setFixedWidth(150)
        self.run_button.clicked.connect(self.run_requested)
        head = QHBoxLayout(header)
        head.setContentsMargins(10, 8, 12, 8)
        head.setSpacing(10)
        head.addWidget(self.toggle_button)
        head.addWidget(number)
        head.addWidget(self.title_button)
        head.addWidget(self.changed_mark)
        head.addWidget(self.summary, 1)
        head.addWidget(self.badge)
        head.addWidget(self.run_button)

        # 開いたときだけ見える部分。中央: 入力欄 / 右: 進み具合と件数
        self.body = QWidget()
        self.body.setObjectName("cardBody")
        middle = QWidget()
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(6)
        self.grid.setColumnMinimumWidth(0, 140)  # どのカードもラベルの右端（入力欄の左端）をそろえる
        self.grid.setColumnStretch(1, 1)
        self.notice = _label("", "notice", wrap=True)
        self.notice.hide()
        middle_box = QVBoxLayout(middle)
        middle_box.setContentsMargins(16, 10, 16, 12)
        middle_box.setSpacing(6)
        middle_box.addLayout(self.grid)
        middle_box.addWidget(self.notice)
        middle_box.addStretch(1)
        self._row = 0

        side = QWidget()
        side.setObjectName("cardSide")
        side.setFixedWidth(300)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.progress_label = _label("", "hint")
        self.progress_label.hide()
        self.side_box = QVBoxLayout(side)
        self.side_box.setContentsMargins(16, 10, 16, 12)
        self.side_box.setSpacing(4)
        self.side_box.addWidget(self.bar)
        self.side_box.addWidget(self.progress_label)
        self.kv_box = QVBoxLayout()
        self.kv_box.setSpacing(0)
        self.side_box.addLayout(self.kv_box)
        self.side_box.addStretch(1)

        body_box = QHBoxLayout(self.body)
        body_box.setContentsMargins(0, 0, 0, 0)
        body_box.setSpacing(0)
        body_box.addWidget(middle, 1)
        body_box.addWidget(side)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(header)
        layout.addWidget(self.body)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.expanded = True
        self.set_expanded(False)
        self.fields_changed.connect(self._update_changed_mark)

        self.set_state("idle")
        theme.notifier.changed.connect(self._on_theme_changed)

    # ---- 開閉 ----
    def _toggle(self) -> None:
        self.set_expanded(not self.expanded)

    def set_expanded(self, expanded: bool) -> None:
        """カードを開く・たたむ。"""
        if expanded == self.expanded:
            return
        self.expanded = expanded
        self.body.setVisible(expanded)
        # 開いているときは見出しの下の角を丸めない（スタイルで使う）
        self.header.setProperty("expanded", expanded)
        self.header.style().unpolish(self.header)
        self.header.style().polish(self.header)
        self.toggle_button.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.toggle_button.setToolTip("たたむ" if expanded else "開いて入力欄を表示")
        self._update_summary()

    def _update_changed_mark(self) -> None:
        self.changed_mark.setVisible(self.has_changes())

    def _update_summary(self) -> None:
        """見出しの行のひとこと。実行中は進み具合、実行できないときは理由、ほかは件数のまとめ。"""
        color = theme.MUTE.name()
        if self.state == "running" and self.progress_label.text():
            text = self.progress_label.text()
        elif self.notice.text():
            text, color = self.notice.text(), theme.RED.name()
        else:
            parts = [f"{self._kv_labels[k]} {v.text()}" for k, v in self.kv.items()
                     if v.text() not in ("", "–")]
            text = "　".join(parts[:3])
        self.summary.setText(text)
        self.summary.setToolTip(text)
        self.summary.setStyleSheet(f"color: {color};")

    # ---- 入力欄 ----
    def add_field(self, field: Field) -> Field:
        """入力欄を1行足す。保存した値と違うときは、下に「保存した値に戻す」を出す。"""
        row = self._row
        if isinstance(field, FolderField):
            self.grid.addWidget(_field_label(field.label), row, 0)
            self.grid.addWidget(field.edit, row, 1)
            self.grid.addWidget(field.browse, row, 2)
        elif isinstance(field, TextField):
            self.grid.addWidget(_field_label(field.label), row, 0)
            box = QHBoxLayout()
            box.addWidget(field.edit)
            if field.hint:
                box.addWidget(_label(field.hint, "hint"))
            box.addStretch(1)
            self.grid.addLayout(box, row, 1, 1, 2)
        elif field.label and field.widgets and not field.widgets[0].inherits("QCheckBox"):
            self.grid.addWidget(_field_label(field.label), row, 0)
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
        back.setObjectName("smallButton")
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
            """欄が保存した値から変わっていれば、その下に「変更しています」を出す。"""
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
            self.grid.addWidget(_field_label(label), self._row, 0)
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
        self._update_summary()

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
        self._kv_labels[name] = label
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

    def _apply_state_colors(self) -> None:
        """状態のバッジとバーの色（今の配色）。"""
        fg, bg = theme.BADGES[self.state]
        self.badge.setStyleSheet(f"color: {fg}; background: {bg};")
        self.bar.setStyleSheet(theme.bar_style(self.state))

    @Slot()
    def _on_theme_changed(self) -> None:
        """配色を切り替えたら、個別に色を付けている部品を塗り直す。"""
        self._apply_state_colors()
        self._update_summary()

    def set_kv(self, name: str, value: str) -> None:
        if name in self.kv:
            self.kv[name].setText(value)
            self._update_summary()

    # ---- 状態 ----
    def set_state(self, state: str, when: str = "") -> None:
        """状態（idle / running / done / attention / failed）を出す。"""
        self.state = state
        text = STATE_TEXT[state]
        if state == "done" and when:
            text = f"完了 {when}"
        self.badge.setText(text)
        self._apply_state_colors()
        if state == "running":
            self.bar.setMaximum(0)  # 件数が分かるまでは動くだけのバー
            self.progress_label.setText("")
        else:
            self.bar.setMaximum(100)
            self.bar.setValue(0 if state == "idle" else 100)
            self.progress_label.setText("")
            self.progress_label.hide()
        # 実行し終えたカードは「もう一度実行」に
        done = state in ("done", "attention")
        self.run_button.setText("もう一度実行" if done and self.run_text == "実行" else self.run_text)
        self.run_button.setProperty("ghost", done)
        self.run_button.style().unpolish(self.run_button)
        self.run_button.style().polish(self.run_button)
        self._update_summary()

    def show_progress(self, label: str, current: int, total: int, name: str) -> None:
        self.bar.setMaximum(max(total, 1))
        self.bar.setValue(current)
        self.progress_label.setText(f"{label} {current}/{total}　{name}")
        self.progress_label.show()
        self._update_summary()
