"""画面（コンソール）への表示をまとめたモジュール。

処理を行う関数は画面に直接 print せず、各ステップの入口（apply_gps_tags など）が
ここの関数を使って表示する。表示の形（区切り線・見出し・進み具合・まとめ）を全ステップでそろえるため、
また将来メニューを専用のウィンドウにする場合に、処理の関数をそのまま使えるようにするため。

写真1枚ごとの進み具合は Progress で表示する。表示の形は2通り:
  - 1行を上書き（既定）: 進み具合のバー・件数・残り時間・今のファイル名を1行で更新する。
    警告やエラーはその場で1行ずつ残す。
  - 1枚ごとに1行: 処理した写真を1行ずつ表示する（config.json の display.per_file を true）。
画面ではなくファイルなどに出力しているとき（タスクスケジューラ等）は、上書きができないため
自動で「1枚ごとに1行」にする。

文字の色（config.json の display.color）:
  - auto（既定）: 画面（対話端末）に表示しているときだけ色を付ける。ファイルなどに出力しているとき、
    環境変数 NO_COLOR があるとき、TERM=dumb のときは付けない
  - always: いつも付ける / never: 付けない
ターミナルに描く部分（1行の上書き・端末の幅・1枚ごとに1行）は terminal.py にある。
GUI 版では set_sink() で出力先（events.StepEvents）を渡すと、行の表示と写真1枚ごとの進み具合が
画面へ流れる（ターミナルには出さない）。色の ANSI コードはそのまま渡すので、受け取る側で色に直す。
警告・エラー（warning / error）は行の表示に加えて notice として、ステップの結果は result() で
型の付いた形（events.StepResult）のまま渡す。受け取る側は表示の文字列を読み解かなくてよい。

色は ANSI のエスケープコードで付ける（追加のパッケージは不要）。Windows では Windows 10 以降の
コンソールの色表示（仮想ターミナル処理）を最初に色を使うときに有効にし、有効にできなければ色なしにする。
"""

import os
import re
import sys
import time
import unicodedata
from typing import Callable, Iterable, Optional

from .events import Level, StepEvents, StepResult

RULE = "=" * 50
#: 一覧に表示するファイル名の最大件数（多すぎると画面が流れてしまうため。全件はログに残す）
MAX_LIST = 20
#: 1枚ごとに1行の表示で、ファイル名の欄の最大幅（これより長い名前は欄からはみ出して表示する）
MAX_NAME_WIDTH = 30
#: 処理の名前（"JPEG をコピー" など）の欄の幅。段階が変わっても、バーや件数の位置をそろえるため
LABEL_WIDTH = 18

_per_file = False


#: 表示の出力先の型（以前の名前。events.StepEvents と同じ）
ConsoleSink = StepEvents

#: 表示の出力先。None ならターミナル（print）
_sink: Optional[StepEvents] = None


def set_sink(sink: Optional[StepEvents]) -> None:
    """表示の出力先を変える。None でターミナルに戻す。"""
    global _sink, _color_enabled
    _sink = sink
    _color_enabled = None


#: ステップの結果を受け取る関数（CLI が使う）。出力先（sink）とは別に、ターミナルに表示しているときも届く
_result_listener: Optional[Callable[[StepResult], None]] = None


def set_result_listener(listener: Optional[Callable[[StepResult], None]]) -> None:
    """ステップの結果を受け取る関数を設定する。None で外す。"""
    global _result_listener
    _result_listener = listener


def result(value: StepResult) -> None:
    """ステップの結果を出力先（GUI のまとめ欄）と、結果を受け取る関数（CLI）へ渡す。

    ターミナルには何も表示しない（まとめは item で表示済み）。
    """
    if _result_listener is not None:
        _result_listener(value)
    if _sink is not None and hasattr(_sink, "result"):
        _sink.result(value)


def _notice(level: Level, text: str) -> None:
    if _sink is not None and hasattr(_sink, "notice"):
        _sink.notice(level, text)


def _out(text: str = "", end: str = "\n") -> None:
    """1行を表示する。出力先（sink）があればそこへ、なければ print する。"""
    if _sink is not None:
        # 先頭・末尾の改行は空行として渡す（ログ欄で区切りに見えるように）
        for part in text.split("\n"):
            _sink.line(part)
        return
    terminal.write(text, end)

#: display.color に書ける値
COLOR_MODES = ("auto", "always", "never")
_color_mode = "auto"
#: 色を付けるかどうかの判定結果（最初に色を使うときに決める。configure で色の設定を変えると決め直す）
_color_enabled: Optional[bool] = None

# 役割ごとの色（ANSI の SGR コード）。黒背景・白背景のどちらでも読めるよう、標準の8色だけを使う
_STYLES = {
    "error": "31",        # 赤: エラー・失敗・中断
    "warning": "33",      # 黄: 警告・要確認・無効な入力
    "success": "32",      # 緑: 完了
    "heading": "1;36",    # シアン（太字）: 見出し
    "key": "1;36",        # シアン（太字）: メニューの番号
    "muted": "90",        # 灰色: 区切り線・注記・実行できない項目
    "bar": "36",          # シアン: 実行中の進み具合のバー
}
_RESET = "\033[0m"
_ANSI_RE = re.compile(r"\033\[[0-9;]*m")


def configure(per_file: bool = False, color: Optional[str] = None) -> None:
    """表示の形を決める。per_file=True なら1枚ごとに1行。

    color は "auto" / "always" / "never"（display.color）。None なら色の設定は変えない
    （EXIF抽出を単独で実行したときなど、per_file だけを設定し直す呼び出しがあるため）。
    知らない値は "auto" として扱う（設定の検証は config_manager で行う）。
    """
    global _per_file, _color_mode, _color_enabled
    _per_file = bool(per_file)
    if color is not None:
        mode = str(color).strip().lower()
        _color_mode = mode if mode in COLOR_MODES else "auto"
        _color_enabled = None


def color_enabled() -> bool:
    """文字に色を付けるか。"""
    global _color_enabled
    if _color_enabled is None:
        _color_enabled = _decide_color()
    return _color_enabled


def _decide_color() -> bool:
    """端末に色（ANSI コード）を付けるかを決める。

    画面へ流すときは常に付ける。auto のときは NO_COLOR・TERM=dumb・端末でない出力先なら付けない。
    """
    if _sink is not None:
        return True  # 画面側で ANSI コードを色に直す
    if _color_mode == "never":
        return False
    if _color_mode == "auto":
        if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
            return False
        try:
            if not sys.stdout.isatty():
                return False
        except (AttributeError, ValueError):
            return False
    return _enable_windows_vt()


def _enable_windows_vt() -> bool:
    """Windows のコンソールで ANSI のエスケープコードを使えるようにする。Windows 以外は何もしない。

    Windows Terminal はもともと使えるが、従来のコンソール（conhost）では
    ENABLE_VIRTUAL_TERMINAL_PROCESSING を立てる必要がある。立てられなければ False（色なし）。
    """
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = wintypes.DWORD()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            # コンソールではない（always でファイルに出しているときなど）。色のコードはそのまま出す
            return _color_mode == "always"
        enable_vt = 0x0004  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        if mode.value & enable_vt:
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | enable_vt))
    except Exception:
        return False


def paint(text: str, style: str) -> str:
    """text に役割（"error" / "warning" / "success" / "heading" / "key" / "muted" / "bar"）の色を付ける。

    色を付けない設定・環境では text をそのまま返す。
    """
    code = _STYLES.get(style)
    if not text or code is None or not color_enabled():
        return text
    return f"\033[{code}m{text}{_RESET}"


def strip_color(text: str) -> str:
    """色のコードを取り除く。"""
    return _ANSI_RE.sub("", text)


def per_file_mode() -> bool:
    """1枚ごとに1行で表示するか。画面（対話端末）でなければ常に True。"""
    return _per_file or not terminal.is_tty()


# ------------------------------------------------------------------
# 見出し・まとめ
# ------------------------------------------------------------------
def step_start(title: str, blank_line_before: bool = True) -> float:
    """ステップの開始の見出し。終了の見出しでかかった時間を出すため、開始時刻を返す。"""
    _out(("\n" if blank_line_before else "") + paint(RULE, "muted"))
    _out(paint(f" 【開始】{title}", "heading"))
    _out(paint(RULE, "muted"))
    return time.monotonic()


def step_end(title: str, started: Optional[float] = None, blank_line_before: bool = True) -> None:
    """ステップの終了の見出し。started（step_start の戻り値）があれば、かかった時間を付ける。"""
    if blank_line_before:
        _out("\n")
    _out(paint(RULE, "muted"))
    suffix = f"（所要 {format_duration(time.monotonic() - started)}）" if started is not None else ""
    _out(paint(f" 【終了】{title}{suffix}", "heading"))
    _out(paint(RULE, "muted"))


def summary_start() -> None:
    _out("\n")
    _out(paint(" 【処理のサマリー】", "heading"))


def item(text: str) -> None:
    """サマリーの1項目（・で始まる行）。"""
    _out(f"    ・{text}")


def sub_item(text: str) -> None:
    """サマリーの項目の内訳（* で始まる行）。"""
    _out(f"       * {text}")


def file_names(names: Iterable[str], limit: int = MAX_LIST) -> None:
    """ファイル名の一覧。limit 件を超える分は件数だけ表示する。"""
    names = list(names)
    for name in names[:limit]:
        _out(f"         - {name}")
    if len(names) > limit:
        _out(paint(f"         ...ほか {len(names) - limit} 件（全件はログに記録）", "muted"))


def message(text: str) -> None:
    """処理中のお知らせ（" -> " で始まる行）。"""
    _print_line(f" -> {text}")


def error(text: str, blank_line_before: bool = False) -> None:
    """ステップ全体のエラー。画面ではログ欄にも出る。"""
    _print_line(("\n" if blank_line_before else "") + paint(f" -> [エラー] {text}", "error"))
    _notice(Level.ERROR, text)


def warning(text: str) -> None:
    """ステップ全体の警告。画面ではログ欄にも出る。"""
    _print_line(paint(f" -> [警告] {text}", "warning"))
    _notice(Level.WARNING, text)


def format_duration(seconds: float) -> str:
    """経過時間を "12秒" / "1分05秒" / "1時間02分" の形にする。"""
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds}秒"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}分{sec:02d}秒"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}時間{minutes:02d}分"


# ------------------------------------------------------------------
# 写真1枚ごとの進み具合
# ------------------------------------------------------------------
def display_width(text: str) -> int:
    """画面上の幅（全角文字は2として数える。色のコードは数えない）。"""
    text = strip_color(text)
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def _fit(text: str, width: int) -> str:
    """画面上の幅が width を超えないよう末尾を切る。"""
    out, used = [], 0
    for ch in text:
        w = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if used + w > width:
            break
        out.append(ch)
        used += w
    return "".join(out)


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - display_width(text))


class _SinkView:
    """写真1枚ごとの進み具合を、出力先（GUI など、events.StepEvents）へ流す。"""

    def __init__(self, progress: "Progress", sink: StepEvents) -> None:
        self.p = progress
        self.sink = sink

    def item(self, name: str, status: str, problem: bool) -> None:
        if problem:
            self.sink.line(paint(f"  [警告] {name}: {status}", "warning"))
        self.sink.progress(self.p.label, self.p.current, self.p.total, name)

    def note(self, text: str) -> None:
        self.sink.line(text)

    def finish(self, detail: str, style: str) -> None:
        self.sink.line(paint(f"  {self.p.label}: {self.p.current}/{self.p.total} 件 完了（{detail}）", style))
        self.sink.progress_end(self.p.label)

    def abort(self, elapsed: str) -> None:
        self.sink.line(paint(f"  {self.p.label}: {self.p.current}/{self.p.total} 件で中断（{elapsed}）", "error"))
        self.sink.progress_end(self.p.label)

    def clear(self) -> None:
        """上書きする行は無い。"""

    def redraw(self) -> None:
        """上書きする行は無い。"""


class Progress:
    """写真1枚ごとの進み具合を表示する。

        with Progress("JPEG をコピー", total=len(files), names=[f.name for f in files]) as progress:
            for f in files:
                ...
                progress.item(f.name)                                       # 正常に終わった
                progress.item(f.name, "失敗（ディスクがいっぱい）", problem=True)  # 問題があった
        # with を抜けると完了の行を表示する（途中で例外が起きたら「中断」と表示する）

    problem=True の写真は、1行を上書きする表示でも警告としてその場に1行残す。
    件数や時間はここで数え、描き方は受け手に任せる: 出力先（set_sink）があればそこへ流し（_SinkView）、
    なければターミナルに描く（terminal.ProgressView）。
    """

    #: 表示中の Progress（ログの表示で上書き中の行を消すため。logging_config から参照する）
    active: Optional["Progress"] = None

    def __init__(self, label: str, total: int, names: Iterable[str] = ()) -> None:
        """label: 進み具合の見出し、total: 全件数、names: 表示するファイル名（名前の列の幅をそろえるため）。"""
        self.label = label
        self.total = total
        self.current = 0
        self.problems = 0
        self.started = time.monotonic()
        self.per_file = per_file_mode()
        widest = max((display_width(n) for n in names), default=0)
        self.name_width = min(widest, MAX_NAME_WIDTH)
        self.last_name = ""
        self.sink = _sink
        self.view = _SinkView(self, _sink) if _sink is not None else terminal.ProgressView(self, self.per_file)
        Progress.active = self

    # --- 呼び出し側が使うメソッド ---
    def item(self, name: str, status: str = "完了", problem: bool = False) -> None:
        """1枚の処理が終わった。"""
        self.current += 1
        self.last_name = name
        if problem:
            self.problems += 1
        self.view.item(name, status, problem)

    def note(self, text: str) -> None:
        """写真1枚に結びつかないお知らせを、その場に1行残す。"""
        self.view.note(text)

    def finish(self) -> None:
        """完了の行を表示する。"""
        elapsed = format_duration(time.monotonic() - self.started)
        # 問題（失敗・スキップなど）があった写真の数も書き、「全部うまくいった」と誤解されないようにする
        detail = f"{elapsed}、うち要確認 {self.problems} 件" if self.problems else elapsed
        # 要確認の写真があれば黄、なければ緑
        self.view.finish(detail, "warning" if self.problems else "success")
        if Progress.active is self:
            Progress.active = None

    def abort(self) -> None:
        """途中で止まったことを表示する（例外や Ctrl+C のとき）。"""
        self.view.abort(format_duration(time.monotonic() - self.started))
        if Progress.active is self:
            Progress.active = None

    def __enter__(self) -> "Progress":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is None:
            self.finish()
        else:
            self.abort()

    # --- ログの表示との調整（logging_config から呼ぶ） ---
    def clear(self) -> None:
        """上書き中の行を消す（その後に別の行を表示するため）。"""
        self.view.clear()

    def redraw(self) -> None:
        self.view.redraw()

    # --- 受け手が使う数 ---
    def percent(self) -> int:
        return int(self.current * 100 / self.total) if self.total else 100

    def remaining(self) -> str:
        """残り時間のめやす（"残り 約1分05秒"）。まだ分からなければ空。"""
        elapsed = time.monotonic() - self.started
        if self.current == 0 or self.current >= self.total or elapsed < 1:
            return ""
        return f"残り 約{format_duration(elapsed / self.current * (self.total - self.current))}"


def _print_line(text: str) -> None:
    """上書き中の進み具合の行があれば消してから1行表示する。"""
    if _sink is not None:
        _out(text)
        return
    terminal.print_line(text, Progress.active)


from . import terminal  # noqa: E402  terminal は console の関数を使うので、最後に読み込む
