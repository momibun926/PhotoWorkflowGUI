"""メイン画面の下のログ欄（黒地）と、詳しいログのウィンドウ。

ログ欄には、ステップごとの結果（いつ・どのステップ・どうなったか）と、警告・エラーだけを出す。
処理中の表示はすべて「ログを開く」の詳しいログに出す。
"""

import html
from datetime import datetime
from typing import List, Optional, Tuple

from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from photoworkflow_gui.ui import theme
from photoworkflow_gui.ui.log_view import LogView

INFO, WARNING, ERROR = "info", "warning", "error"
_COLORS = {INFO: theme.LOG_TEXT.name(), WARNING: theme.LOG_WARN.name(), ERROR: theme.LOG_ERROR.name()}


class LogPanel(QFrame):
    """結果と警告・エラーだけを並べるログ欄。「警告・エラーだけ」で絞り込める。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("logPanel")
        self.setAccessibleName("ログ")
        self.entries: List[Tuple[str, str]] = []   # (level, text)

        title = QLabel("ログ")
        self.all_button = QPushButton("すべて")
        self.problems_button = QPushButton("警告・エラーだけ")
        for b in (self.all_button, self.problems_button):
            b.setCheckable(True)
        self.all_button.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.all_button)
        group.addButton(self.problems_button)
        group.buttonToggled.connect(lambda *_: self._render())
        head = QHBoxLayout()
        head.addWidget(title, 1)
        head.addWidget(self.all_button)
        head.addWidget(self.problems_button)

        self.view = QPlainTextEdit()
        self.view.setObjectName("summaryLog")
        self.view.setReadOnly(True)
        self.view.setMinimumHeight(120)

        box = QVBoxLayout(self)
        box.setContentsMargins(16, 12, 16, 12)
        box.addLayout(head)
        box.addWidget(self.view)

    def add(self, text: str, level: str = INFO, when: Optional[datetime] = None) -> None:
        """1行足す。先頭に時刻を付ける。"""
        stamp = (when or datetime.now()).strftime("%H:%M:%S")
        self.entries.append((level, f"{stamp}　{text}"))
        if self._visible(level):
            self._append(level, self.entries[-1][1])

    def text(self) -> str:
        return self.view.toPlainText()

    def _visible(self, level: str) -> bool:
        return not self.problems_button.isChecked() or level in (WARNING, ERROR)

    def _append(self, level: str, text: str) -> None:
        self.view.appendHtml(f'<span style="color:{_COLORS[level]}">{html.escape(text)}</span>')

    def _render(self) -> None:
        self.view.clear()
        for level, text in self.entries:
            if self._visible(level):
                self._append(level, text)


class DetailLogDialog(QDialog):
    """処理中の表示をすべて並べる詳しいログ（「ログを開く」）。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("詳しいログ")
        self.resize(900, 600)
        self.view = LogView()
        self.view.setObjectName("detailLog")
        note = QLabel("処理中の表示をすべて並べています。ファイルにも photo_organizer.log として残ります。")
        note.setProperty("class", "hint")
        box = QVBoxLayout(self)
        box.addWidget(note)
        box.addWidget(self.view)
