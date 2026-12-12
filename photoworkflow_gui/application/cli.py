"""コマンドラインからステップを実行する（画面なし）。

    python -m photoworkflow_gui steps [--json]
    python -m photoworkflow_gui run <ステップ|all> [--config PATH] [--preset 名前] [--set キー=値 ...] [--json]

画面と同じ AppSession・ステップの宣言・処理（core/workflow）を使う。欄の値は、画面と同じく
config.json の値に保存した設定（--preset、省略すると「起動時に使う」設定）を重ね、さらに --set で上書きする。
config.json は書き換えない。

終了コード: 0 = 成功、1 = 要確認あり、2 = 失敗、3 = 設定エラー（設定が読めない・知らないステップやキー）。
--json を付けると、結果を JSON にして標準出力へ出す（途中の表示は標準エラー出力へ）。
Qt（PySide6）は使わない。
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, TextIO

from photoworkflow_gui import __version__
from photoworkflow_gui.application.session import CONFIG_ITEM, AppSession
from photoworkflow_gui.application.steps import DEFINITIONS, Outcome, StepDefinition, definition
from photoworkflow_gui.core import console
from photoworkflow_gui.core.events import StepResult
from photoworkflow_gui.core.workflow import SCREEN_STEPS, is_enabled, run_step

logger = logging.getLogger(__name__)

#: 終了コード
EXIT_OK = 0
EXIT_ATTENTION = 1
EXIT_FAILED = 2
EXIT_CONFIG = 3

#: このコマンドで始まるときは CLI（それ以外は画面を開く）
COMMANDS = ("run", "steps")

#: ステップの結果の状態
DONE, ATTENTION, FAILED, SKIPPED = "done", "attention", "failed", "skipped"
_EXIT_BY_STATUS = {DONE: EXIT_OK, SKIPPED: EXIT_OK, ATTENTION: EXIT_ATTENTION, FAILED: EXIT_FAILED}


class CliError(Exception):
    """設定エラー（終了コード 3）。"""


@dataclasses.dataclass
class StepReport:
    """1つのステップを実行した結果。"""

    key: str
    status: str
    reason: str = ""
    result: Optional[StepResult] = None
    outcome: Outcome = dataclasses.field(default_factory=Outcome)

    def to_json(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {"step": self.key, "status": self.status}
        if self.reason:
            data["reason"] = self.reason
        if self.result is not None:
            data["result"] = {"type": type(self.result).__name__, **dataclasses.asdict(self.result)}
        return data


# ------------------------------------------------------------------
# 引数
# ------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    """コマンドラインの引数の解析器を作る（steps と run の2つのサブコマンド）。"""
    parser = argparse.ArgumentParser(
        prog="python -m photoworkflow_gui",
        description="写真整理ワークフローのステップを、画面を開かずに実行する",
        epilog="終了コード: 0 = 成功、1 = 要確認あり、2 = 失敗、3 = 設定エラー",
    )
    parser.add_argument("--version", action="version", version=f"PhotoWorkflow {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    steps = sub.add_parser("steps", help="ステップと、--set で変えられる欄の一覧")
    steps.add_argument("--config", type=Path, help="config.json のパス（コピー先の欄を出すため。省略可）")
    steps.add_argument("--json", action="store_true", help="JSON で出す")

    run = sub.add_parser("run", help="ステップを実行する")
    run.add_argument("step", help="ステップの key（steps で一覧を見る）か all（有効なステップを順に）")
    run.add_argument("--config", type=Path, help="config.json のパス（省略するとアプリのフォルダから探す）")
    run.add_argument("--preset", help="使う保存した設定の名前（省略すると「起動時に使う」設定）。"
                                      f"「{CONFIG_ITEM}」を使うなら --no-preset")
    run.add_argument("--no-preset", action="store_true", help="保存した設定を使わず、config.json の値だけを使う")
    run.add_argument("--set", action="append", default=[], metavar="キー=値",
                     help="欄の値を上書きする（例: --set directories.to_note=D:\\note）。何度でも書ける")
    run.add_argument("--json", action="store_true", help="結果を JSON で標準出力へ出す")
    return parser


def parse_value(text: str) -> Any:
    """--set の値。true / false はオン・オフ、それ以外は文字のまま（フォルダのパスを崩さないため）。"""
    lowered = text.strip().lower()
    if lowered in ("true", "on", "yes"):
        return True
    if lowered in ("false", "off", "no"):
        return False
    return text


def parse_sets(items: Sequence[str], known: Sequence[str]) -> Dict[str, Any]:
    """--set キー=値 の並びを辞書にする。知らないキーは CliError。"""
    values: Dict[str, Any] = {}
    for item in items:
        key, sep, value = item.partition("=")
        key = key.strip()
        if not sep or not key:
            raise CliError(f"--set は キー=値 の形で書いてください: {item}")
        if key not in known:
            raise CliError(f"知らないキーです: {key}（steps で一覧を見られます）")
        values[key] = parse_value(value)
    return values


# ------------------------------------------------------------------
# steps
# ------------------------------------------------------------------
def describe_steps(config: Any = None) -> List[Dict[str, Any]]:
    """ステップと欄の一覧（steps --json の中身）。"""
    out = []
    for d in DEFINITIONS:
        out.append({
            "step": d.key,
            "number": d.info.number,
            "label": d.info.short_label,
            "runs_on_screen": d.key in SCREEN_STEPS,
            "fields": [{"key": f.key, "label": f.label, "kind": f.kind,
                        **({"options": [v for _, v in f.choices()]} if f.options is not None else {})}
                       for f in d.fields(config)],
        })
    return out


def _text(value: Any) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


def _print_steps(steps: List[Dict[str, Any]], out: TextIO) -> None:
    for s in steps:
        note = "（画面で操作します。CLI では実行できません）" if s["runs_on_screen"] else ""
        print(f"{s['step']:<12} {s['number']}. {s['label']}{note}", file=out)
        for f in s["fields"]:
            options = f"  [{' / '.join(map(_text, f['options']))}]" if "options" in f else ""
            print(f"    {f['key']:<32} {f['label']}{options}", file=out)


# ------------------------------------------------------------------
# run
# ------------------------------------------------------------------
def _open_session(args: argparse.Namespace) -> AppSession:
    """config.json を読み、--preset / --no-preset に合わせて使う設定を選んだセッションを返す。

    設定ファイルが読めない・保存した設定が無いときは CliError。
    """
    session = AppSession()
    if not session.load_config(args.config):
        raise CliError(session.config_error or "設定ファイルが読めません。")
    if args.no_preset:
        session.select_preset(None)
    elif args.preset:
        if args.preset not in session.preset_names():
            names = "、".join(session.preset_names()) or "なし"
            raise CliError(f"保存した設定「{args.preset}」がありません（あるもの: {names}）")
        session.select_preset(args.preset)
    return session


def _targets(name: str) -> List[StepDefinition]:
    """run のステップ名から、実行するステップの定義の一覧を返す。all はすべて（有効かどうかは実行時に見る）。"""
    if name == "all":
        return list(DEFINITIONS)
    try:
        return [definition(name)]
    except KeyError:
        keys = "、".join(d.key for d in DEFINITIONS)
        raise CliError(f"知らないステップです: {name}（{keys}、all のどれか）") from None


def step_values(session: AppSession, d: StepDefinition, sets: Dict[str, Any]) -> Dict[str, Any]:
    """ステップを実行するときの欄の値（保存した値に --set を重ねる）。"""
    values = session.saved_values(d.key, [f.key for f in d.fields(session.config)])
    values.update(sets)
    return values


def run_one(session: AppSession, d: StepDefinition, sets: Dict[str, Any]) -> StepReport:
    """1つのステップを実行する。"""
    if d.key in SCREEN_STEPS:
        return StepReport(d.key, FAILED, f"{d.info.label} は画面で操作します。")
    check = session.check(d.key, step_values(session, d, sets))
    if not check.ok:
        return StepReport(d.key, FAILED, check.reason or "実行できません。")

    results: List[StepResult] = []
    console.set_result_listener(results.append)
    try:
        ok = run_step(check.context, d.info)
    finally:
        console.set_result_listener(None)
    result = results[-1] if results else None
    session.record_result(d.key, result)
    if not ok:
        return StepReport(d.key, FAILED, result=result)
    status = ATTENTION if result is not None and result.attention else DONE
    return StepReport(d.key, status, result=result, outcome=d.describe(result))


def run_steps(session: AppSession, targets: List[StepDefinition], sets: Dict[str, Any],
              all_steps: bool) -> List[StepReport]:
    """ステップを順に実行する。all のときは、無効なステップと画面で操作するステップを飛ばし、
    失敗すると全体を中断するステップ（2 位置情報書き込み）が失敗したらそこで止める。"""
    reports: List[StepReport] = []
    for d in targets:
        if all_steps:
            if d.key in SCREEN_STEPS:
                reports.append(StepReport(d.key, SKIPPED, "画面で操作するステップです。"))
                continue
            check = session.check(d.key, step_values(session, d, sets))
            if check.context is not None and not is_enabled(check.context, d.info):
                reports.append(StepReport(d.key, SKIPPED, "config.json の steps で無効です。"))
                continue
        report = run_one(session, d, sets)
        reports.append(report)
        if all_steps and report.status == FAILED and d.info.abort_on_failure:
            logger.info("%s が失敗したため、残りのステップを中断", d.key)
            break
    return reports


def exit_code(reports: Sequence[StepReport]) -> int:
    return max((_EXIT_BY_STATUS[r.status] for r in reports), default=EXIT_OK)


_STATUS_WORDS = {DONE: "完了", ATTENTION: "完了（要確認あり）", FAILED: "失敗", SKIPPED: "飛ばしました"}


def _print_reports(reports: Sequence[StepReport], out: TextIO) -> None:
    """ステップごとの結果を1行ずつ（警告があればその下に）表示する。"""
    print("", file=out)
    for r in reports:
        d = definition(r.key)
        line = f"[{d.info.number}] {d.info.short_label}: {_STATUS_WORDS[r.status]}{r.outcome.detail}"
        if r.reason:
            line += f" … {r.reason}"
        print(line, file=out)
        for warning in r.outcome.warnings:
            print(f"    [警告] {warning}", file=out)


# ------------------------------------------------------------------
# 入口
# ------------------------------------------------------------------
def main(argv: Optional[Sequence[str]] = None, stdout: Optional[TextIO] = None,
         stderr: Optional[TextIO] = None, log_to_file: bool = True) -> int:
    """CLI の入口。終了コードを返す。argv はプログラム名を除いた引数。

    log_to_file: 画面版と同じログファイル（photo_organizer.log）にも書く（テストでは False）
    """
    if stdout is None:
        stdout = _utf8_when_piped(sys.stdout)
    if stderr is None:
        stderr = _utf8_when_piped(sys.stderr)
    args = build_parser().parse_args(list(argv) if argv is not None else sys.argv[1:])
    try:
        if args.command == "steps":
            return _steps(args, stdout)
        return _run(args, stdout, stderr, log_to_file)
    except CliError as e:
        print(f"[エラー] {e}", file=stderr)
        return EXIT_CONFIG


def _utf8_when_piped(stream: TextIO) -> TextIO:
    """ファイルや他のプログラムへ出すときは UTF-8 にする（Windows の既定の文字コードでは日本語を書けないことがあるため）。"""
    if not stream.isatty() and hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8")
    return stream


def _steps(args: argparse.Namespace, stdout: TextIO) -> int:
    """steps サブコマンド: ステップと --set で変えられる欄の一覧を、文字か JSON で出す。"""
    config = None
    if args.config is not None:
        session = AppSession()
        if not session.load_config(args.config):
            raise CliError(session.config_error or "設定ファイルが読めません。")
        config = session.config
    steps = describe_steps(config)
    if args.json:
        json.dump(steps, stdout, ensure_ascii=False, indent=2)
        print(file=stdout)
    else:
        _print_steps(steps, stdout)
    return EXIT_OK


def _run(args: argparse.Namespace, stdout: TextIO, stderr: TextIO, log_to_file: bool) -> int:
    """run サブコマンド: ステップを実行し、終了コードを返す。

    --json のときは途中の表示を標準エラー出力へ回し、標準出力には結果の JSON だけを出す。
    """
    from photoworkflow_gui.core.logging_config import DEFAULT_LOG_FILE, setup_logging

    targets = _targets(args.step)
    # 途中の表示は、--json のときは標準エラー出力へ（標準出力は JSON だけにする）
    display = stderr if args.json else stdout
    with contextlib.redirect_stdout(display):
        if log_to_file:
            setup_logging(DEFAULT_LOG_FILE, console_handler=logging.StreamHandler(display))
        logger.info("PhotoWorkflow CLI v%s: run %s", __version__, args.step)
        session = _open_session(args)
        known = sorted({f.key for d in DEFINITIONS for f in d.fields(session.config)})
        sets = parse_sets(args.set, known)
        config = session.config
        console.configure(per_file=bool(config.get("display.per_file", False)),
                          color=config.get("display.color", "auto"))
        print(f"設定: {session.current_name()}（{session.config_path}）")
        reports = run_steps(session, targets, sets, all_steps=args.step == "all")
        _print_reports(reports, display)
    code = exit_code(reports)
    if args.json:
        json.dump({"preset": session.current_name(), "exit_code": code,
                   "steps": [r.to_json() for r in reports]}, stdout, ensure_ascii=False, indent=2)
        print(file=stdout)
    return code


def wants_cli(argv: Sequence[str]) -> bool:
    """引数が CLI のコマンドで始まるか（argv はプログラム名を除いたもの）。"""
    return bool(argv) and argv[0] in COMMANDS
