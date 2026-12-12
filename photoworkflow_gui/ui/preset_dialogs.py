"""「名前を付けて保存」と「設定の管理」の画面（画面レイアウトの SaveDialog / Presets に合わせている）。"""

from pathlib import Path
from typing import Iterable, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from photoworkflow_gui.core.presets import CATEGORIES, Preset, PresetError, PresetStore
from photoworkflow_gui.ui import theme

class SaveDialog(QDialog):
    """今の設定に名前を付けて保存する。"""

    def __init__(self, existing: Iterable[str], name: str = "", memo: str = "",
                 include: Optional[Iterable[str]] = None, startup: bool = False,
                 parent: Optional[QWidget] = None) -> None:
        """existing: 今ある設定の名前（同じ名前の確認に使う）。name 〜 startup は欄の初めの値。"""
        super().__init__(parent)
        self.setWindowTitle("名前を付けて保存")
        self.setMinimumWidth(540)
        self.existing = set(existing)

        title = QLabel("今の設定を名前を付けて保存")
        title.setObjectName("dialogTitle")
        self.name_edit = QLineEdit(name)
        self.name_edit.setAccessibleName("設定の名前")
        self.memo_edit = QLineEdit(memo)
        self.memo_edit.setAccessibleName("メモ")

        group = QGroupBox("保存する内容")
        group_box = QVBoxLayout(group)
        include = set(include if include is not None else CATEGORIES)
        self.category_checks = {}
        for key, text in CATEGORIES.items():
            check = QCheckBox(text)
            check.setChecked(key in include)
            check.toggled.connect(self._update)
            group_box.addWidget(check)
            self.category_checks[key] = check
        self.startup_check = QCheckBox("起動したときにこの設定を使う")
        self.startup_check.setChecked(startup)

        self.overwrite_note = QLabel("同じ名前の設定があります。保存すると上書きされます。")
        self.overwrite_note.setObjectName("overwriteNote")
        self.name_edit.textChanged.connect(self._update)

        cancel = QPushButton("キャンセル")
        cancel.clicked.connect(self.reject)
        self.save_button = QPushButton("保存")
        self.save_button.setObjectName("primaryButton")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_button)

        box = QVBoxLayout(self)
        box.setContentsMargins(24, 24, 24, 24)
        box.setSpacing(12)
        box.addWidget(title)
        for label, edit in (("設定の名前", self.name_edit), ("メモ（任意）", self.memo_edit)):
            lab = QLabel(label)
            lab.setProperty("class", "fieldLabel")
            box.addWidget(lab)
            box.addWidget(edit)
        box.addWidget(group)
        box.addWidget(self.startup_check)
        box.addWidget(self.overwrite_note)
        box.addLayout(buttons)
        self._update()

    def _update(self) -> None:
        name = self.name_edit.text().strip()
        self.overwrite_note.setVisible(name in self.existing)
        self.save_button.setEnabled(bool(name) and any(c.isChecked() for c in self.category_checks.values()))

    def name(self) -> str:
        return self.name_edit.text().strip()

    def memo(self) -> str:
        return self.memo_edit.text().strip()

    def include(self) -> List[str]:
        return [k for k, c in self.category_checks.items() if c.isChecked()]

    def startup(self) -> bool:
        return self.startup_check.isChecked()


class PresetsDialog(QDialog):
    """保存した設定の一覧。名前を変更・複製・削除・ファイルから読み込む・起動時に使う。"""

    #: 一覧が変わった（メイン画面の設定の選択肢を作り直すため）。(名前を変えた設定の古い名前, 新しい名前)
    changed = Signal(str, str)

    def __init__(self, store: PresetStore, current: Optional[str], parent: Optional[QWidget] = None) -> None:
        """store: 保存した設定の置き場、current: 今使っている設定の名前。"""
        super().__init__(parent)
        self.store = store
        self.current = current
        self.setWindowTitle("設定の管理")
        self.setMinimumWidth(720)

        title = QLabel("設定の管理")
        title.setObjectName("dialogTitle")
        import_button = QPushButton("ファイルから読み込む…")
        import_button.clicked.connect(self._import)
        head = QHBoxLayout()
        head.addWidget(title, 1)
        head.addWidget(import_button)

        self.list_frame = QFrame()
        self.list_frame.setObjectName("presetList")
        self.list_box = QVBoxLayout(self.list_frame)
        self.list_box.setContentsMargins(0, 0, 0, 0)
        self.list_box.setSpacing(0)

        note = QLabel("保存した設定は、config.json と同じ場所の presets フォルダに 1 つずつファイルとして置きます。"
                      "別の PC へコピーしても使えます。")
        note.setWordWrap(True)
        note.setProperty("class", "fieldLabel")
        close = QPushButton("閉じる")
        close.setObjectName("primaryButton")
        close.clicked.connect(self.accept)
        foot = QHBoxLayout()
        foot.addStretch(1)
        foot.addWidget(close)

        box = QVBoxLayout(self)
        box.setContentsMargins(24, 22, 24, 22)
        box.setSpacing(14)
        box.addLayout(head)
        box.addWidget(self.list_frame)
        box.addWidget(note)
        box.addLayout(foot)
        self.refresh()

    def refresh(self) -> None:
        """設定の一覧を作り直す。"""
        while self.list_box.count():
            item = self.list_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        presets = self.store.list()
        if not presets:
            empty = QLabel("保存した設定はまだありません。メイン画面の「名前を付けて保存…」で作れます。")
            empty.setContentsMargins(14, 12, 14, 12)
            self.list_box.addWidget(empty)
        for preset in presets:
            self.list_box.addWidget(self._row(preset))

    def _row(self, preset: Preset) -> QFrame:
        """設定1つの行（名前・印・メモ・保存日時・ボタン）を作る。"""
        row = QFrame()
        row.setObjectName("presetRow")
        row.setProperty("current", preset.name == self.current)
        text = f"<b style='font-size:15px'>{_esc(preset.name)}</b>"
        if preset.name == self.current:
            text += _tag("使用中", theme.ACCENT_TEXT.name())
        if preset.startup:
            text += _tag("起動時に使う", theme.BADGES["done"][0])
        name = QLabel(text)
        sub = QLabel(" ・ ".join(x for x in (preset.memo, preset.saved_label()) if x))
        sub.setProperty("class", "hint")
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(name)
        texts.addWidget(sub)

        startup = QPushButton("起動時に使わない" if preset.startup else "起動時に使う")
        startup.clicked.connect(lambda: self._toggle_startup(preset))
        rename = QPushButton("名前を変更")
        rename.clicked.connect(lambda: self._rename(preset))
        dup = QPushButton("複製")
        dup.clicked.connect(lambda: self._run(lambda: self.store.duplicate(preset.name)))
        delete = QPushButton("削除")
        delete.setObjectName("dangerButton")
        delete.clicked.connect(lambda: self._delete(preset))

        box = QHBoxLayout(row)
        box.setContentsMargins(14, 10, 14, 10)
        box.addLayout(texts, 1)
        for b in (startup, rename, dup, delete):
            box.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _run(self, action, old: str = "", new: str = "") -> bool:
        """action を実行し、成功したら一覧を作り直して changed(old, new) を送る。失敗したら知らせて False。"""
        try:
            action()
        except (PresetError, OSError) as e:
            QMessageBox.warning(self, "設定の管理", str(e))
            return False
        self.refresh()
        self.changed.emit(old, new)
        return True

    def _toggle_startup(self, preset: Preset) -> None:
        self._run(lambda: self.store.set_startup(None if preset.startup else preset.name))

    def _rename(self, preset: Preset) -> None:
        """新しい名前を聞いて、設定の名前を変える。"""
        new, ok = QInputDialog.getText(self, "名前を変更", "新しい名前", text=preset.name)
        new = new.strip()
        if not ok or not new or new == preset.name:
            return
        if self._run(lambda: self.store.rename(preset.name, new), preset.name, new) and self.current == preset.name:
            self.current = new
            self.refresh()

    def _delete(self, preset: Preset) -> None:
        answer = QMessageBox.question(self, "削除", f"「{preset.name}」を削除しますか？")
        if answer == QMessageBox.StandardButton.Yes:
            self._run(lambda: self.store.delete(preset.name), preset.name, "")

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "設定ファイルを読み込む", "", "設定ファイル (*.json)")
        if path:
            self._run(lambda: self.store.import_file(Path(path)))


def _tag(text: str, color: str) -> str:
    """設定の名前の後ろに付ける小さな印（使用中・起動時に使う）。"""
    return f"　<span style='font-size:12px;color:{color}'>{text}</span>"


def _esc(text: str) -> str:
    import html

    return html.escape(text)
