"""ターミナル（CUI・コマンドライン）への表示。console の受け手のうち、ターミナルに描く側。

console は表示の中身（見出し・まとめ・進み具合の数）を決め、出力先が GUI（console.set_sink）なら
events.StepEvents へ流し、そうでなければここでターミナルに描く。ターミナルだけの事情
（1行の上書き・端末の幅・1枚ごとに1行の表示・上書き中の行とほかの表示の調整）はここに閉じ込める。
"""

from __future__ import annotations

import shutil
import sys
from typing import TYPE_CHECKING, Optional

from . import console

if TYPE_CHECKING:
    from .console import Progress

#: 進み具合のバーの幅（文字数）
BAR_WIDTH = 20


def is_tty() -> bool:
    """標準出力が画面（対話端末）か。ファイルなどに出力しているときは False。"""
    try:
        return sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False


def terminal_width() -> int:
    return shutil.get_terminal_size((100, 24)).columns


def write(text: str, end: str = "\n") -> None:
    """そのまま表示する（console の見出し・まとめなど）。"""
    print(text, end=end, flush=True)


def print_line(text: str, active: Optional["Progress"] = None) -> None:
    """1行表示する。上書き中の進み具合の行（active）があれば、消してから表示して描き直す。"""
    if active is not None:
        active.clear()
    print(text, flush=True)
    if active is not None:
        active.redraw()


class ProgressView:
    """写真1枚ごとの進み具合をターミナルに描く。

    per_file なら1枚ごとに1行、そうでなければ1行を上書きする（バー・件数・残り時間・今のファイル名）。
    """

    def __init__(self, progress: "Progress", per_file: bool) -> None:
        self.p = progress
        self.per_file = per_file
        self._drawn = 0         # 上書き表示で、今の行に書いた幅

    def item(self, name: str, status: str, problem: bool) -> None:
        """1件終わったとき。1件ずつ表示する設定なら1行出し、そうでなければ進み具合の行を描き直す（問題があれば上に1行出す）。"""
        if self.per_file:
            line = self._per_file_line(name, status)
            print(console.paint(line, "warning") if problem else line, flush=True)
            return
        if problem:
            self.note(console.paint(f"  [警告] {name}: {status}", "warning"))
        self._draw()

    def note(self, text: str) -> None:
        self.clear()
        print(text, flush=True)
        if not self.per_file and self.p.current:
            self._draw()

    def finish(self, detail: str, style: str) -> None:
        """すべて終わったとき。最後の進み具合の行に「完了」を書いて改行する。"""
        if self.per_file:
            print(console.paint(f"  {self.p.label}: {self.p.current}/{self.p.total} 件 完了（{detail}）", style),
                  flush=True)
            return
        self._draw(final=f"完了（{detail}）", final_style=style)
        print(flush=True)
        self._drawn = 0

    def abort(self, elapsed: str) -> None:
        """途中で止めたとき。最後の進み具合の行に「中断」を書いて改行する。"""
        if self.per_file:
            print(console.paint(f"  {self.p.label}: {self.p.current}/{self.p.total} 件で中断（{elapsed}）", "error"),
                  flush=True)
            return
        self._draw(final=f"中断（{elapsed}）", final_style="error")
        print(flush=True)
        self._drawn = 0

    def clear(self) -> None:
        """上書き中の行を消す（その後に別の行を表示するため）。"""
        if not self.per_file and self._drawn:
            print("\r" + " " * self._drawn + "\r", end="", flush=True)
            self._drawn = 0

    def redraw(self) -> None:
        if not self.per_file and self.p.current:
            self._draw()

    # --- 内部 ---
    def _per_file_line(self, name: str, status: str) -> str:
        p = self.p
        width = len(str(p.total))
        return (f"  [{p.current:>{width}}/{p.total}] {p.percent():3d}%  "
                f"{console._pad(name, p.name_width)}  {console._pad(p.label, console.LABEL_WIDTH)}  {status}")

    def _draw(self, final: str = "", final_style: str = "success") -> None:
        """進み具合の行（見出し・バー・割合・件数・残り時間・ファイル名）を、同じ行に上書きして描く。"""
        p = self.p
        filled = int(BAR_WIDTH * p.percent() / 100)
        bar = "#" * filled + "-" * (BAR_WIDTH - filled)
        width = len(str(p.total))
        head = f"  {console._pad(p.label, console.LABEL_WIDTH)}  "
        parts = [f"{head}[{bar}] {p.percent():3d}%  {p.current:>{width}}/{p.total}"]
        if final:
            parts.append(final)
        else:
            remaining = p.remaining()
            if remaining:
                parts.append(remaining)
            parts.append(p.last_name)
        # 幅は色を付ける前の文字で合わせ、はみ出す分を切ってから色を付ける
        line = console._fit("  ".join(parts), terminal_width() - 1)
        shown = console._pad(line, self._drawn)
        if console.color_enabled():
            shown = self._colorize(shown, head, bar, final, final_style)
        print("\r" + shown, end="", flush=True)
        self._drawn = max(console.display_width(line), self._drawn)

    @staticmethod
    def _colorize(line: str, head: str, bar: str, final: str, final_style: str) -> str:
        """進み具合の行に色を付ける。バーは実行中はシアン、終わったら完了・中断の色。"""
        bar_text = f"[{bar}]"
        if line.startswith(head + bar_text):
            line = head + console.paint(bar_text, final_style if final else "bar") + line[len(head + bar_text):]
        if final and final in line:
            line = line.replace(final, console.paint(final, final_style), 1)
        return line
