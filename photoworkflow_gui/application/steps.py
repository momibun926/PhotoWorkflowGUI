"""6つのステップの宣言（カードの欄・まとめの項目・結果の出し方）。

ステップ1つ = 表示情報（core/steps.StepInfo）+ 欄 + まとめ + 結果の出し方、をここに並べる。
画面（ui/main_cards.py）はこれを見てカードを組み立て、ステップの結果もここで決めた形で出す。
将来の CLI も同じ宣言を使う（欄の一覧・結果のまとめ）。Qt（PySide6）は使わない。

処理そのもの（実行）は core/workflow.ACTIONS にある。手動 GPS の「対象の写真」のような画面だけの
部品は名前（part）で書き、画面の側で部品を作る。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

from photoworkflow_gui.core.events import (
    CopyResult, ExifExportResult, FrameResult, GpsTagResult, GpxImportResult, StepResult,
)
from photoworkflow_gui.core.folder_flow import copy_target_fields
from photoworkflow_gui.core.font_catalog import FontCatalog
from photoworkflow_gui.core.frame_catalog import FrameCatalog
from photoworkflow_gui.core.steps import STEPS, StepInfo

#: 欄の種類
FOLDER = "folder"
TEXT = "text"
CHOICE = "choice"
CHECK = "check"

Options = Sequence[Tuple[str, Any]]


def count(value: Any) -> str:
    """件数を 2,567 の形にする。数でなければ「–」。"""
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return "–"


# ------------------------------------------------------------------
# 欄・まとめの宣言
# ------------------------------------------------------------------
@dataclass(frozen=True)
class FieldSpec:
    """入力欄1つ。key は config.json のキー（保存した設定と、実行するときの上書きに使う）。

    Attributes:
        kind: FOLDER / TEXT / CHOICE / CHECK
        hint: TEXT の右に添える説明
        options: CHOICE の選択肢 (表示, 値)。関数なら、カードを作るたびに呼ぶ
        width: TEXT / CHOICE の幅
        part: 欄の右に並べる、画面だけの部品の名前（6 の「プレビュー」など）
    """

    kind: str
    label: str
    key: str
    hint: str = ""
    options: Union[Options, Callable[[], Options], None] = None
    width: Optional[int] = None
    part: Optional[str] = None

    def choices(self) -> List[Tuple[str, Any]]:
        options = self.options() if callable(self.options) else self.options
        return list(options or [])


@dataclass(frozen=True)
class Hint:
    """欄の下に添える説明1行。"""

    text: str


@dataclass(frozen=True)
class PartRow:
    """欄の並びに置く、画面だけの部品（3 の「対象の写真」など）。"""

    part: str
    label: str = ""


@dataclass(frozen=True)
class ConfigFields:
    """設定によって数が変わる欄（4 の追加のコピー先）。make(config) が欄の並びを返す。"""

    make: Callable[[Any], List[FieldSpec]]


Item = Union[FieldSpec, Hint, PartRow, ConfigFields]


@dataclass(frozen=True)
class SummaryItem:
    """まとめの1行。part を書くと、値の代わりに画面だけの部品（ボタンなど）を置く。"""

    name: str
    label: str
    initial: str = "–"
    part: Optional[str] = None


@dataclass(frozen=True)
class Outcome:
    """ステップの結果を画面に出す形。

    Attributes:
        values: まとめの値（SummaryItem.name → 表示）
        detail: ログ欄の「完了」に添える補足（「（新規 3 件）」など）
        warnings: ログ欄に出す警告
    """

    values: Dict[str, str] = field(default_factory=dict)
    detail: str = ""
    warnings: Tuple[str, ...] = ()


@dataclass(frozen=True)
class StepDefinition:
    """ステップ1つの宣言。

    Attributes:
        info: 表示情報（番号・名前・説明）
        items: 欄の並び（上から）
        summary: まとめの並び（上から）
        side_part: まとめの下に置く、画面だけの部品（5 の「TSV を開く」など）
        run_text: 実行ボタンの文字
        outcome: 結果を画面に出す形にする。結果がない・型が違うときは呼ばない
        result_type: このステップの結果の型
    """

    info: StepInfo
    items: Tuple[Item, ...]
    summary: Tuple[SummaryItem, ...] = ()
    side_part: Optional[str] = None
    run_text: str = "実行"
    outcome: Optional[Callable[[Any], Outcome]] = None
    result_type: Optional[type] = None

    @property
    def key(self) -> str:
        return self.info.key

    def fields(self, config: Any) -> List[FieldSpec]:
        """欄（設定によって変わるものも広げたもの）。"""
        result: List[FieldSpec] = []
        for item in self.items:
            if isinstance(item, FieldSpec):
                result.append(item)
            elif isinstance(item, ConfigFields):
                result.extend(item.make(config))
        return result

    def describe(self, result: Optional[StepResult]) -> Outcome:
        """結果を画面に出す形にする。結果がない・型が違うときは空。"""
        if result is None or self.outcome is None:
            return Outcome()
        if self.result_type is not None and not isinstance(result, self.result_type):
            return Outcome()
        return self.outcome(result)


# ------------------------------------------------------------------
# 結果の出し方
# ------------------------------------------------------------------
def _gpx_import(r: GpxImportResult) -> Outcome:
    return Outcome(detail=f"（新規 {r.new} 件）")


def _gps_tag(r: GpsTagResult) -> Outcome:
    warnings: Tuple[str, ...] = ()
    if r.not_tagged:
        reasons = "、".join(f"{k} {v}" for k, v in r.reasons.items())
        warnings = (f"{count(r.not_tagged)} 枚に位置情報を付けられませんでした"
                    + (f"（{reasons}）" if reasons else ""),)
    return Outcome(detail=f"（{count(r.with_gps)} / {count(r.with_gps + r.not_tagged)}）", warnings=warnings)


def _copy(r: CopyResult) -> Outcome:
    """写真整理・コピーの結果を、カードの欄とログの一言にする。"""
    return Outcome(
        values={
            "jpeg": f"{count(r.jpeg_copied)} / {count(r.jpeg_total)}",
            "raw": f"{count(r.raw_copied)} / {count(r.raw_total)}",
            "unknown": count(r.unknown_date),
            "trashed": count(r.trashed) if r.trash_sources else "残しました",
        },
        detail=f"（JPEG {count(r.jpeg_copied)}・RAW {count(r.raw_copied)}）",
    )


def _exif_export(r: ExifExportResult) -> Outcome:
    return Outcome(values={"written": count(r.written)}, detail=f"（{count(r.written)} 枚）")


def _frame(r: FrameResult) -> Outcome:
    return Outcome(values={"created": count(r.created), "skipped": count(r.skipped)},
                   detail=f"（新しく作成 {count(r.created)}）")


def _copy_targets(config: Any) -> List[FieldSpec]:
    return [FieldSpec(FOLDER, label, key) for label, key in copy_target_fields(config)]


def frame_options() -> List[Tuple[str, str]]:
    """フレームの選択肢（アプリの frames/ にあるレイアウト YAML）。"""
    return FrameCatalog().options()


#: 「フォント」欄の、フレームに書かれたフォントのまま使う選択肢
FRAME_FONT = ("フレームのまま", "")


def font_options() -> List[Tuple[str, str]]:
    """フォントの選択肢（フレームのまま + アプリの fonts/ にあるフォントのファミリー）。"""
    return [FRAME_FONT] + [(family, family) for family in FontCatalog().families()]


# ------------------------------------------------------------------
# 6つのステップ
# ------------------------------------------------------------------
def _info(key: str) -> StepInfo:
    return next(s for s in STEPS if s.key == key)


DEFINITIONS: Tuple[StepDefinition, ...] = (
    StepDefinition(
        _info("gpx_import"),
        items=(
            FieldSpec(FOLDER, "取り込み元", "gpx_import.source_dir"),
            FieldSpec(FOLDER, "保存先", "directories.from_camera"),
        ),
        summary=(
            SummaryItem("files", "位置情報ファイル数"),
            SummaryItem("latest", "最新のファイル"),
            SummaryItem("date", "最新の日付"),
        ),
        outcome=_gpx_import, result_type=GpxImportResult,
    ),
    StepDefinition(
        _info("gps_tag"),
        items=(
            FieldSpec(FOLDER, "フォルダ", "directories.from_camera"),
            FieldSpec(TEXT, "時計のずれ補正", "gps.camera_clock_offset", hint="GPS時刻 − カメラ時刻"),
        ),
        summary=(
            SummaryItem("targets", "対象ファイル数"),
            SummaryItem("with", "位置情報あり"),
            SummaryItem("without", "位置情報なし", part="missing_link"),
        ),
        outcome=_gps_tag, result_type=GpsTagResult,
    ),
    StepDefinition(
        _info("manual_gps"),
        items=(
            FieldSpec(FOLDER, "フォルダ", "directories.from_camera"),
            PartRow("manual_target", "対象の写真"),
        ),
        summary=(
            SummaryItem("tagged", "地図で付けた写真", "0"),
            SummaryItem("remaining", "残り（位置情報なし）"),
        ),
        run_text="地図で開く",
    ),
    StepDefinition(
        _info("copy"),
        items=(
            FieldSpec(FOLDER, "元フォルダ", "directories.from_camera"),
            FieldSpec(FOLDER, "RAW 保存先", "directories.base"),
            Hint("保存先の下に 年\\月\\年月日 のフォルダを作ります"),
            ConfigFields(_copy_targets),
            FieldSpec(FOLDER, "note", "directories.to_note"),
            FieldSpec(CHOICE, "コピー後の元ファイル", "copy.trash_sources",
                      options=(("ゴミ箱へ移す", True), ("そのまま残す", False)), width=200),
        ),
        summary=(
            SummaryItem("jpeg", "JPEG コピー"),
            SummaryItem("raw", "RAW コピー"),
            SummaryItem("unknown", "撮影日なし（unknown）"),
            SummaryItem("trashed", "ゴミ箱へ移した元"),
        ),
        outcome=_copy, result_type=CopyResult,
    ),
    StepDefinition(
        _info("exif_export"),
        items=(
            FieldSpec(FOLDER, "元フォルダ", "directories.to_note"),
            Hint("出力先: 元フォルダ\\exif_data（TSV と写真ごとの .exif）"),
        ),
        summary=(SummaryItem("written", "書き出した写真"),),
        side_part="exif_buttons",
        outcome=_exif_export, result_type=ExifExportResult,
    ),
    StepDefinition(
        _info("frame"),
        items=(
            FieldSpec(FOLDER, "元フォルダ", "directories.to_note"),
            FieldSpec(CHOICE, "フレーム", "external_tools.flame_config", options=frame_options,
                      part="frame_preview"),
            FieldSpec(CHOICE, "フォント", "frame.font", options=font_options),
            FieldSpec(CHECK, "作成済みの写真も作り直す", "frame.overwrite_existing"),
        ),
        summary=(
            SummaryItem("created", "新しく作成"),
            SummaryItem("skipped", "作成済みで飛ばした"),
        ),
        outcome=_frame, result_type=FrameResult,
    ),
)


def definition(key: str) -> StepDefinition:
    """key からステップの宣言を探す。見つからなければ KeyError。"""
    for d in DEFINITIONS:
        if d.key == key:
            return d
    raise KeyError(key)
