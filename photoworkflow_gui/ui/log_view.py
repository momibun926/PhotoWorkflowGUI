"""ログ欄。処理の表示（ANSI の色付き）を色付きの文字にして並べる。"""

import html
import re

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QWidget

from photoworkflow_gui.ui import theme

_ANSI_RE = re.compile(r"\033\[([0-9;]*)m")

#: core/console の色（SGR コード）→ 画面の色
_SGR_COLORS = {
    "31": theme.RED.name(),        # エラー
    "33": "#b06000",               # 警告（白地で読める濃い黄）
    "32": "#1e7e34",               # 完了
    "36": theme.INK.name(),        # 見出し・バー
    "90": theme.MUTE.name(),       # 区切り線・注記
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
                styles.append(f"color:{_SGR_COLORS[code]}")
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
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(5000)
        self._last_blank = True

    def append_line(self, text: str) -> None:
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
