"""ワークフローの実行（画面に依存しない部分）。

CUI 版の main.py のうち、設定の読み込み・ステップの実行・ファイルの数え直しを、
input() やメニューを使わずに呼べる形にしたもの。画面（ui/）からはここだけを呼ぶ。

各ステップの表示（見出し・進み具合・まとめ）は core/console.py を通して出る。
画面に流すには、実行の前に console.set_sink() で出力先を設定しておく。
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import console
from .config_manager import ConfigManager
from .exif_exporter import export_exif
from .frame_processor import run_frame_processing
from .gps_tagger import apply_gps_tags
from .gpx_importer import run_gpx_import
from .logging_config import ON_SCREEN
from .photo_copier import categorize_files, copy_and_organize_photos
from .steps import StepInfo

logger = logging.getLogger(__name__)

#: EXIF抽出・書き出しの TSV のファイル名（CUI 版と同じ）
EXIF_TSV_NAME = "exif_list.tsv"


class ConfigError(Exception):
    """設定（config.json）を読めない・足りないキーがある。メッセージはそのまま画面に出せる文。"""


@dataclass
class WorkflowContext:
    """各ステップが共有する実行時の状態（CUI 版の WorkflowContext と同じ）。"""

    config: ConfigManager
    from_camera_dir: Path
    to_note_dir: Path
    copy_target_dirs: List[Path]
    base_dir: Path
    flame_yaml: str
    jpeg_files: List[Path] = field(default_factory=list)
    nef_files: List[Path] = field(default_factory=list)
    gpx_files: List[Path] = field(default_factory=list)

    @property
    def config_path(self) -> Path:
        return Path(self.config.config_path)


@dataclass(frozen=True)
class SourceCounts:
    """取り込み元フォルダ（from_camera）にあるファイルの数。"""

    exists: bool
    jpeg: int = 0
    raw: int = 0
    gpx: int = 0


def load_context(config_path: Optional[Path] = None) -> WorkflowContext:
    """config.json を読んで実行の状態を作る。

    Args:
        config_path: 設定ファイル。None なら CUI 版と同じくアプリのフォルダ → カレントディレクトリの順に探す
    Raises:
        ConfigError: 設定ファイルがない・形式が正しくない・必要なキーがない
    """
    try:
        config = ConfigManager(config_path)
    except (FileNotFoundError, ValueError) as e:
        raise ConfigError(str(e)) from e

    try:
        from_camera_dir = config.get_directory("from_camera")
        to_note_dir = config.get_directory("to_note")
        base_dir = config.get_directory("base")
        flame_config = config.get("external_tools.flame_config")
        if not flame_config:
            raise KeyError("external_tools.flame_config")
        # 相対パスはカレントディレクトリではなく config.json / アプリのフォルダ基準で解決する
        flame_yaml = config.resolve_path(flame_config)
        copy_target_dirs = [Path(t["path"]) for t in config.get_copy_targets()]
    except KeyError as e:
        raise ConfigError(f"設定キーが不足しています: {e}") from e

    ctx = WorkflowContext(
        config=config,
        from_camera_dir=from_camera_dir,
        to_note_dir=to_note_dir,
        copy_target_dirs=copy_target_dirs,
        base_dir=base_dir,
        flame_yaml=str(flame_yaml),
    )
    refresh_files(ctx)
    return ctx


def refresh_files(ctx: WorkflowContext) -> SourceCounts:
    """取り込み元フォルダのファイルを分類し直し、件数を返す。

    ステップを実行するとファイルが増減する（例: 写真整理・コピーで元ファイルがゴミ箱へ移る）ため、
    件数の表示やステップの実行の前に毎回呼ぶ。
    """
    if ctx.from_camera_dir.exists():
        ctx.jpeg_files, ctx.nef_files, ctx.gpx_files = categorize_files(ctx.from_camera_dir, config=ctx.config)
    else:
        ctx.jpeg_files, ctx.nef_files, ctx.gpx_files = [], [], []
    return SourceCounts(
        exists=ctx.from_camera_dir.exists(),
        jpeg=len(ctx.jpeg_files),
        raw=len(ctx.nef_files),
        gpx=len(ctx.gpx_files),
    )


def is_enabled(ctx: WorkflowContext, step: StepInfo) -> bool:
    """config.json の steps で有効になっているか。"""
    return bool(ctx.config.get_enabled_steps().get(step.key, True))


def cannot_run_reason(ctx: WorkflowContext, step: StepInfo) -> Optional[str]:
    """ステップを実行できない理由。実行できるなら None。"""
    if step.key not in ACTIONS and step.key not in SCREEN_STEPS:
        return f"{step.label} は、まだ GUI 版に移していません。"
    if not is_enabled(ctx, step):
        return f"{step.label} は config.json の steps で無効になっています。"
    if step.requires_source and not ctx.from_camera_dir.exists():
        return f"取り込み元フォルダがありません: {ctx.from_camera_dir}"
    return None


# ------------------------------------------------------------------
# 各ステップの処理（CUI 版の step_* と同じ）
# ------------------------------------------------------------------
def _step_gpx_import(ctx: WorkflowContext) -> bool:
    return run_gpx_import(ctx.from_camera_dir, config=ctx.config)


def _step_gps_tag(ctx: WorkflowContext) -> bool:
    return apply_gps_tags(ctx.from_camera_dir, ctx.gpx_files, config=ctx.config)


def _step_copy(ctx: WorkflowContext) -> bool:
    return copy_and_organize_photos(
        jpeg_files=ctx.jpeg_files,
        nef_files=ctx.nef_files,
        to_note_dir=ctx.to_note_dir,
        copy_targets=ctx.copy_target_dirs,
        base_dir=ctx.base_dir,
        config=ctx.config,
    )


def _step_exif_export(ctx: WorkflowContext) -> bool:
    return bool(export_exif(ctx.to_note_dir, tsv_filename=EXIF_TSV_NAME, config=ctx.config))


def _step_frame(ctx: WorkflowContext) -> bool:
    return run_frame_processing(target_dir=ctx.to_note_dir, yaml_config=ctx.flame_yaml, app_config=ctx.config)


#: 処理ではなく画面で操作するステップ（手動GPS情報付与は地図の画面で行う）。run_step では実行しない
SCREEN_STEPS = frozenset({"manual_gps"})

#: key → 処理
ACTIONS: Dict[str, Callable[[WorkflowContext], bool]] = {
    "gpx_import": _step_gpx_import,
    "gps_tag": _step_gps_tag,
    "copy": _step_copy,
    "exif_export": _step_exif_export,
    "frame": _step_frame,
}


def run_step(ctx: WorkflowContext, step: StepInfo) -> bool:
    """1つのステップを実行し、成功したかを返す。

    実行できないとき（未対応・無効・取り込み元なし）は、理由を表示して False を返す。
    ステップの中で予期しない例外が起きても、ここで受け止めて「失敗」として扱う。
    """
    reason = cannot_run_reason(ctx, step)
    if not reason and step.key in SCREEN_STEPS:
        reason = f"{step.label} は画面で操作します。"
    if reason:
        console.error(reason)
        logger.info("%s: 実行しない（%s）", step.key, reason)
        return False

    # ステップを実行するとファイルが増減するため、実行直前に分類を取り直す
    refresh_files(ctx)
    logger.info("%s 開始（GUI）", step.key)
    try:
        ok = bool(ACTIONS[step.key](ctx))
    except Exception as e:
        console.error(f"{step.label} の実行中にエラーが発生しました: {e}", blank_line_before=True)
        logger.error("%s: 予期しないエラー", step.key, exc_info=True, extra=ON_SCREEN)
        ok = False

    status = "完了" if ok else "失敗"
    console.message(f"{step.label}: {status}")
    logger.info("%s %s（GUI）", step.key, status)
    return ok
