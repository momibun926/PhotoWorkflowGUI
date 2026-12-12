"""ワークフローの実行（画面に依存しない部分）。

CUI 版の main.py のうち、設定の読み込み・ステップの実行・ファイルの数え直しを、
input() やメニューを使わずに呼べる形にしたもの。画面（ui/）からはここだけを呼ぶ。

各ステップの表示（見出し・進み具合・まとめ）は core/console.py を通して出る。
画面に流すには、実行の前に console.set_sink() で出力先を設定しておく。
"""

import copy
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional

from . import console
from .config_manager import ConfigManager, _to_namespace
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


def load_config(config_path: Optional[Path] = None) -> ConfigManager:
    """config.json を読む。

    Args:
        config_path: 設定ファイル。None なら CUI 版と同じくアプリのフォルダ → カレントディレクトリの順に探す
    Raises:
        ConfigError: 設定ファイルがない・形式が正しくない・必要なキーがない
    """
    try:
        return ConfigManager(config_path)
    except (FileNotFoundError, ValueError) as e:
        raise ConfigError(str(e)) from e


def load_context(config_path: Optional[Path] = None) -> WorkflowContext:
    """config.json を読んで実行の状態を作る（ConfigError は load_config と同じ）。"""
    return context_from_config(load_config(config_path))


#: 画面で変えられる設定のうち、config.json に元々なくてもよいもの（GUI 版で足した設定）の既定値
GUI_DEFAULTS: Dict[str, Any] = {
    "copy.trash_sources": True,   # 写真整理・コピーのあと、コピーできた元のファイルをゴミ箱へ移すか
}


def config_value(config: ConfigManager, key: str) -> Any:
    """ドット区切りのキーの値。copy_targets.<番号>.path のようにリストの位置も指定できる。"""
    value: Any = config.config
    try:
        for k in key.split("."):
            value = value[int(k)] if isinstance(value, list) else value[k]
        return value
    except (KeyError, IndexError, TypeError, ValueError):
        return GUI_DEFAULTS.get(key)


def with_overrides(config: ConfigManager, overrides: Mapping[str, Any]) -> ConfigManager:
    """設定の一部を画面で変えた値に置き換えた写しを作る（元の設定もファイルも変えない）。

    Args:
        overrides: ドット区切りのキー → 値（例: {"directories.to_note": "D:/blog"}）
    """
    new = copy.copy(config)
    data = copy.deepcopy(config.config)
    for key, value in overrides.items():
        parts = key.split(".")
        node: Any = data
        for k in parts[:-1]:
            if isinstance(node, list):
                node = node[int(k)]
            else:
                node = node.setdefault(k, {})
        last = parts[-1]
        if isinstance(node, list):
            node[int(last)] = value
        else:
            node[last] = value
    new.config = data
    new.namespace = _to_namespace(data)
    return new


def context_from_config(config: ConfigManager, scan_files: bool = True) -> WorkflowContext:
    """設定から実行の状態を作る。

    Args:
        scan_files: True なら取り込み元フォルダのファイルを分類する。実行できるかを調べるだけなら
            False にする（フォルダに数千枚あると時間がかかるため。run_step は実行の直前に分類し直す）
    Raises:
        ConfigError: 必要なキーがない
    """
    try:
        from_camera_dir = config.get_directory("from_camera")
        to_note_dir = config.get_directory("to_note")
        base_dir = config.get_directory("base")
        flame_config = config.get("external_tools.flame_config")
        if not flame_config:
            raise KeyError("external_tools.flame_config")
        # 相対パスはカレントディレクトリではなく config.json のフォルダ / アプリの frames/ 基準で解決する
        flame_yaml = config.resolve_frame(flame_config)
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
    if scan_files:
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
    """写真整理・コピーのステップ。copy.trash_sources が無ければ、元のファイルをゴミ箱へ移す。"""
    trash = config_value(ctx.config, "copy.trash_sources")
    return copy_and_organize_photos(
        jpeg_files=ctx.jpeg_files,
        nef_files=ctx.nef_files,
        to_note_dir=ctx.to_note_dir,
        copy_targets=ctx.copy_target_dirs,
        base_dir=ctx.base_dir,
        config=ctx.config,
        trash_sources=bool(True if trash is None else trash),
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


# ------------------------------------------------------------------
# 画面のまとめ欄に出す数（実行しなくても数えられるもの）
# ------------------------------------------------------------------
@dataclass(frozen=True)
class GpxSummary:
    """フォルダにある GPX の数と、いちばん新しいもの。"""

    count: int = 0
    latest_name: str = ""
    latest_date: str = ""


def gpx_summary(folder: Path, config: Optional[ConfigManager] = None) -> GpxSummary:
    """folder（取り込み先）にある GPX を数える。新しさはファイルの更新日時で決める。"""
    if not folder.is_dir():
        return GpxSummary()
    exts = config.get_file_extensions()["gpx"] if config is not None else {".gpx"}
    files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts]
    if not files:
        return GpxSummary()
    latest = max(files, key=lambda p: p.stat().st_mtime)
    date = datetime.fromtimestamp(latest.stat().st_mtime).strftime("%Y-%m-%d")
    return GpxSummary(count=len(files), latest_name=latest.name, latest_date=date)


@dataclass(frozen=True)
class GpsSummary:
    """フォルダの写真のうち、位置情報があるもの・ないもの。"""

    total: int = 0
    with_gps: int = 0
    without_gps: int = 0
    unknown: int = 0


def gps_summary(folder: Path, config: Optional[ConfigManager] = None) -> GpsSummary:
    """folder の写真（JPEG・RAW）の位置情報の有無を exiftool でまとめて調べる。写真が多いと数秒かかる。"""
    from .exiftool_client import ExifToolClient

    if not folder.is_dir():
        return GpsSummary()
    if config is not None:
        ext_map = config.get_file_extensions()
        exts = set(ext_map["jpeg"]) | set(ext_map["raw"])
    else:
        from . import constants

        exts = set(constants.JPEG_EXTENSIONS) | set(constants.RAW_EXTENSIONS)
    names = [p.name.lower() for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts]
    if not names:
        return GpsSummary()
    meta = ExifToolClient(config=config).get_gps_orientation_batch(
        folder, extensions=sorted(e.lstrip(".") for e in exts))
    with_gps = without = unknown = 0
    for name in names:
        m = meta.get(name)
        if m is None:
            unknown += 1
        elif m.get("lat") is not None and m.get("lng") is not None:
            with_gps += 1
        else:
            without += 1
    return GpsSummary(total=len(names), with_gps=with_gps, without_gps=without, unknown=unknown)
