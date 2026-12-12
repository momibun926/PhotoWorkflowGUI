"""ログ欄。処理の表示（ANSI の色付き）を色付きの文字にして並べる。"""

import html
import re
from collections import deque
from typing import Deque

from PySide6.QtCore import Slot
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QWidget

from photoworkflow_gui.ui import theme

#: ログ欄に残す行数
MAX_LINES = 5000

_ANSI_RE = re.compile(r"\033\[([0-9;]*)m")

#: core/console の色（SGR コード）→ 配色の色の名前
_SGR_COLORS = {
    "31": "RED",            # エラー
    "33": "LOG_VIEW_WARN",  # 警告
    "32": "LOG_VIEW_OK",    # 完了
    "36": "INK",            # 見出し・バー
    "90": "MUTE",           # 区切り線・注記
}


def ansi_to_html(text: str) -> str:
    """ANSI の色付き文字列を HTML にする。"""
    out = []
    pos = 0
    open_span = False
    for m in _ANSI_RE.finditer(text):
        out.append(html.escape(text[pos:m.start()]))
        pos = m.end()
        if open_span:
            out.append("</span>")
            open_span = False
        codes = [c for c in m.group(1).split(";") if c]
        if not codes or codes == ["0"]:
            continue
        styles = []
        for code in codes:
            if code == "1":
                styles.append("font-weight:700")
            elif code in _SGR_COLORS:
                styles.append(f"color:{theme.P[_SGR_COLORS[code]]}")
        if styles:
            out.append(f'<span style="{";".join(styles)}">')
            open_span = True
    out.append(html.escape(text[pos:]))
    if open_span:
        out.append("</span>")
    return _keep_spaces("".join(out))


def _keep_spaces(markup: str) -> str:
    """字下げや桁そろえの空白を残す（HTML では続く空白が1つにまとまるため）。タグの中は変えない。"""
    parts = re.split(r"(<[^>]*>)", markup)
    return "".join(p if p.startswith("<") else p.replace(" ", "&nbsp;") for p in parts)


class LogView(QPlainTextEdit):
    """読み取り専用のログ欄。空行は2行以上続けない。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        """読み取り専用で、MAX_LINES 行を超えたら古い行から消す。"""
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(MAX_LINES)
        self._last_blank = True
        # 配色を切り替えたときに並べ直すため、受け取った行を覚えておく
        self._lines: Deque[str] = deque(maxlen=MAX_LINES)
        theme.notifier.changed.connect(self._on_theme_changed)

    def append_line(self, text: str) -> None:
        self._lines.append(text)
        self._show(text)

    @Slot()
    def _on_theme_changed(self) -> None:
        self.clear()
        self._last_blank = True
        for text in self._lines:
            self._show(text)

    def _show(self, text: str) -> None:
        """1行を色付きで足す。空行は続けて出さない。"""
        plain = _ANSI_RE.sub("", text)
        if not plain.strip():
            if self._last_blank:
                return
            self._last_blank = True
            self.appendPlainText("")
        else:
            self._last_blank = False
            self.appendHtml(ansi_to_html(text))
        self.moveCursor(QTextCursor.MoveOperation.End)
