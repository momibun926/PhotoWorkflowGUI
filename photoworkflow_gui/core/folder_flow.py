"""フォルダの流れ（説明用の図）に出すフォルダを、欄の値から組み立てる。

図を描くのは画面（ui/folder_flow.py）で、ここは「どのフォルダからどこへ」を決めるだけ。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .frame_catalog import output_dir_name


@dataclass
class FlowValues:
    """図に出すフォルダ。メイン画面の各カードの欄の値から作る。"""

    gpx_source: str = ""
    from_camera: str = ""
    base: str = ""
    to_note: str = ""
    targets: List[Tuple[str, str]] = field(default_factory=list)  # (名前, パス)
    trash_sources: bool = True
    frame_source: str = ""
    frame_dir_name: str = ""
    exif_source: str = ""


def copy_target_fields(config: Any) -> List[Tuple[str, str]]:
    """JPEG の追加のコピー先の欄（ラベル, キー）。config.json の書き方（copy_targets か旧形式）に合わせる。"""
    if config is None:
        return []
    targets = config.config.get("copy_targets")
    if isinstance(targets, list):
        single = len(targets) == 1
        return [("JPEGバックアップ" if single else f"JPEGバックアップ（{t.get('name', i + 1)}）",
                 f"copy_targets.{i}.path") for i, t in enumerate(targets) if isinstance(t, dict)]
    if (config.config.get("directories") or {}).get("to_amazon_jpeg"):
        return [("JPEGバックアップ", "directories.to_amazon_jpeg")]
    return []


def target_name(label: str) -> str:
    """欄のラベルから、図に出すコピー先の名前を作る（"JPEGバックアップ（amazon）" → "バックアップ amazon"）。"""
    return label.replace("JPEGバックアップ", "バックアップ").replace("（", " ").replace("）", "").strip()


def build_flow_values(values: Dict[str, Dict[str, Any]], config: Optional[Any] = None) -> FlowValues:
    """カードごとの欄の値（カードの key → {設定キー: 値}）から、図に出すフォルダを集める。"""

    def get(card: str, key: str, default: Any = "") -> Any:
        value = values.get(card, {}).get(key)
        return default if value is None or value == "" else value

    targets = [(target_name(label), str(get("copy", key))) for label, key in copy_target_fields(config)]
    frame = get("frame", "external_tools.flame_config")
    dir_name = ""
    if frame and config is not None:
        dir_name = output_dir_name(config.resolve_frame(frame))
    return FlowValues(
        gpx_source=str(get("gpx_import", "gpx_import.source_dir")),
        from_camera=str(get("copy", "directories.from_camera")),
        base=str(get("copy", "directories.base")),
        to_note=str(get("copy", "directories.to_note")),
        targets=targets,
        trash_sources=bool(get("copy", "copy.trash_sources", True)),
        frame_source=str(get("frame", "directories.to_note")),
        frame_dir_name=dir_name,
        exif_source=str(get("exif_export", "directories.to_note")),
    )
