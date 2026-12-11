"""ステップの進み具合と結果を、画面（や将来の CLI）へ型の付いた形で渡すための定義。

処理（core）は表示の文字列を組み立てるだけでなく、次のものを StepEvents の受け手へ渡す。

- notice: ステップ全体のお知らせ・警告・エラー（画面のログ欄に出すもの）
- progress / progress_end: 写真1枚ごとの進み具合
- result: ステップの結果（StepResult）。画面のまとめ欄と、状態（完了・要確認）の判断に使う

受け手は console.set_sink() で設定する。受け手が無いとき（ターミナル）は、これまでどおり print する。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Protocol, runtime_checkable


class Level(str, Enum):
    """お知らせの種類。"""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


# ------------------------------------------------------------------
# ステップの結果
# ------------------------------------------------------------------
@dataclass(frozen=True)
class StepResult:
    """ステップの結果の共通部分。attention が True なら「完了（要確認あり）」として扱う。"""

    @property
    def attention(self) -> bool:
        return False


@dataclass(frozen=True)
class GpxImportResult(StepResult):
    """1 位置情報ファイル取り込み。"""

    new: int = 0          # 新しく取り込んだ GPX
    failed: int = 0       # コピーできなかった GPX
    conflicts: int = 0    # 同じ名前で中身の違う GPX（取り込まずに残した）

    @property
    def attention(self) -> bool:
        return self.conflicts > 0


@dataclass(frozen=True)
class GpsTagResult(StepResult):
    """2 位置情報書き込み。"""

    updated: int = 0           # 位置情報を書き込んだ写真
    skipped_existing: int = 0  # 位置情報が既にあり、書き換えなかった写真
    not_tagged: int = 0        # 位置情報を付けられなかった写真
    error_files: int = 0       # 書き込みでエラーになった写真
    reasons: Dict[str, int] = field(default_factory=dict)  # 付けられなかった理由 → 枚数

    @property
    def with_gps(self) -> int:
        """位置情報が入っている写真（書き込んだ + 既にあった）。"""
        return self.updated + self.skipped_existing

    @property
    def attention(self) -> bool:
        return bool(self.not_tagged or self.error_files)


@dataclass(frozen=True)
class ManualGpsResult(StepResult):
    """3 手動GPS情報付与（地図で選んだ位置の書き込み1回分）。"""

    written: int = 0     # 書き込めた写真
    failed: int = 0      # 書き込めなかった写真
    lat: float = 0.0     # 書き込んだ位置
    lng: float = 0.0

    @property
    def attention(self) -> bool:
        return self.failed > 0


@dataclass(frozen=True)
class CopyResult(StepResult):
    """4 写真整理・コピー。"""

    jpeg_copied: int = 0
    jpeg_total: int = 0
    raw_copied: int = 0
    raw_total: int = 0
    unknown_date: int = 0     # 撮影日がわからず base/unknown へ入れた RAW
    failed: int = 0           # コピーできなかったファイル
    trashed: int = 0          # ゴミ箱へ移した元ファイル
    trash_failed: int = 0     # ゴミ箱へ移せなかった元ファイル
    trash_sources: bool = True  # 元ファイルをゴミ箱へ移す設定だったか

    @property
    def attention(self) -> bool:
        return bool(self.unknown_date or self.trash_failed)


@dataclass(frozen=True)
class ExifExportResult(StepResult):
    """5 EXIF抽出・書き出し。"""

    read: int = 0         # 読み取った写真
    written: int = 0      # 書き出した個別ファイル（.exif）
    output_dir: str = ""  # 書き出したフォルダ
    tsv_path: str = ""    # 一覧（TSV）のパス


@dataclass(frozen=True)
class FrameResult(StepResult):
    """6 フレーム付与。"""

    created: int = 0   # 新しく作ったフレーム付き画像
    skipped: int = 0   # 作成済みで飛ばした写真


# ------------------------------------------------------------------
# 受け手
# ------------------------------------------------------------------
@runtime_checkable
class StepEvents(Protocol):
    """処理の表示と結果の受け手。画面（ui/runner.SignalSink）や、テストの記録用のものがある。"""

    def line(self, text: str) -> None:
        """詳しい表示の1行。text には色の ANSI コードが入っていることがある。"""

    def notice(self, level: Level, text: str) -> None:
        """ステップ全体のお知らせ・警告・エラー（画面のログ欄に出すもの）。text に色は付かない。"""

    def progress(self, label: str, current: int, total: int, name: str) -> None:
        """写真1枚ごとの進み具合（label の処理で current/total 件目、name は今のファイル名）。"""

    def progress_end(self, label: str) -> None:
        """label の処理が終わった（完了・中断どちらも）。"""

    def result(self, result: StepResult) -> None:
        """ステップの結果。"""
