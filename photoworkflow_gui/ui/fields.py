"""カードの入力欄（フォルダ・文字・選択・チェック）。

どの欄も config.json の1つのキー（key）と結びつき、保存した値（saved）と違うと黄色く目立たせる。
画面で変えた値は、そのカードを実行するときだけ使う（config.json は書き換えない）。
"""

from typing import Any, List, Optional, Sequence, Tuple

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QLineEdit, QPushButton, QWidget


def _set_changed(widget: QWidget, changed: bool) -> None:
    widget.setProperty("changed", changed)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class Field(QObject):
    """入力欄1つ。label と、行に並べるウィジェット（widgets）を持つ。"""

    changed = Signal()

    def __init__(self, label: str, key: Optional[str]) -> None:
        super().__init__()
        self.label = label
        self.key = key
        self.saved: Any = None
        self.widgets: List[QWidget] = []

    # サブクラスで実装する
    def value(self) -> Any:
        raise NotImplementedError

    def set_value(self, value: Any) -> None:
        raise NotImplementedError

    def main_widget(self) -> QWidget:
        return self.widgets[0]

    def load(self, saved: Any) -> None:
        """保存した値を読み込み、欄にも入れる。"""
        self.saved = saved
        self.set_value(saved)
        if saved is None:
            # config.json に書かれていない値は、欄の既定（空・オフ）を保存した値とみなす
            self.saved = self.value()
        self._refresh()

    def is_changed(self) -> bool:
        return self.key is not None and _normalize(self.value()) != _normalize(self.saved)

    def revert(self) -> None:
        self.set_value(self.saved)

    def _refresh(self) -> None:
        _set_changed(self.main_widget(), self.is_changed())

    def _on_edit(self, *_: Any) -> None:
        self._refresh()
        self.changed.emit()


def _normalize(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return value


class FolderField(Field):
    """フォルダの欄と「参照…」ボタン。"""

    def __init__(self, label: str, key: Optional[str], parent: Optional[QWidget] = None) -> None:
        """フォルダの欄（入力欄と「参照…」ボタン）を作る。"""
        super().__init__(label, key)
        self.edit = QLineEdit(parent)
        self.edit.setAccessibleName(label)
        self.browse = QPushButton("参照…", parent)
        self.browse.clicked.connect(self._choose)
        self.edit.textChanged.connect(self._on_edit)
        self.widgets = [self.edit, self.browse]

    def value(self) -> str:
        return self.edit.text().strip()

    def set_value(self, value: Any) -> None:
        self.edit.setText("" if value is None else str(value))

    def _choose(self) -> None:
        path = QFileDialog.getExistingDirectory(self.edit, self.label, self.value())
        if path:
            self.set_value(path.replace("/", "\\") if "\\" in self.value() else path)


class TextField(Field):
    """1行の文字の欄（右に説明を添えられる）。"""

    def __init__(self, label: str, key: Optional[str], hint: str = "", width: int = 160) -> None:
        """文字の欄を作る。hint は欄の下に出す説明、width は欄の最大の幅。"""
        super().__init__(label, key)
        self.edit = QLineEdit()
        self.edit.setAccessibleName(label)
        self.edit.setMaximumWidth(width)
        self.edit.textChanged.connect(self._on_edit)
        self.hint = hint
        self.widgets = [self.edit]

    def value(self) -> str:
        return self.edit.text().strip()

    def set_value(self, value: Any) -> None:
        self.edit.setText("" if value is None else str(value))


class ChoiceField(Field):
    """選択の欄。options は (表示, 値) の並び。"""

    def __init__(self, label: str, key: Optional[str], options: Sequence[Tuple[str, Any]], width: int = 240) -> None:
        """選択肢の欄を作る。options は（表示する文字, 値）の並び。"""
        super().__init__(label, key)
        self.combo = QComboBox()
        self.combo.setAccessibleName(label)
        self.combo.setMaximumWidth(width)
        self.set_options(options)
        self.combo.currentIndexChanged.connect(self._on_edit)
        self.widgets = [self.combo]

    def set_options(self, options: Sequence[Tuple[str, Any]]) -> None:
        self.combo.blockSignals(True)
        self.combo.clear()
        for text, value in options:
            self.combo.addItem(text, value)
        self.combo.blockSignals(False)

    def value(self) -> Any:
        return self.combo.currentData()

    def set_value(self, value: Any) -> None:
        index = self.combo.findData(value)
        if index < 0 and value is not None:
            # 一覧にない値（config.json に書かれた別のファイルなど）もそのまま選べるようにする
            self.combo.addItem(str(value), value)
            index = self.combo.count() - 1
        self.combo.setCurrentIndex(max(index, 0))


class CheckField(Field):
    """チェックボックスの欄。"""

    def __init__(self, text: str, key: Optional[str]) -> None:
        super().__init__(text, key)
        self.check = QCheckBox(text)
        self.check.toggled.connect(self._on_edit)
        self.widgets = [self.check]

    def value(self) -> bool:
        return self.check.isChecked()

    def set_value(self, value: Any) -> None:
        self.check.setChecked(bool(value))
