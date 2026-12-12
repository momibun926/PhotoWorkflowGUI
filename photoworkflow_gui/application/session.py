"""アプリの状態（読んだ設定・選んでいる保存した設定・ステップの結果）と、その操作。

画面（MainWindow）はこの AppSession を1つ持ち、操作（設定を読む・保存した設定を切り替える・
実行できるか調べる・結果を覚える）はここを呼ぶ。画面はダイアログや表示だけを受け持つ。
Qt を使わないので、画面なしでテストでき、将来の CLI からも同じように使える。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

from photoworkflow_gui.core.config_manager import ConfigManager
from photoworkflow_gui.core.events import ManualGpsResult, StepResult
from photoworkflow_gui.core.presets import PRESETS_DIR_NAME, Preset, PresetStore, filtered_values
from photoworkflow_gui.core.steps import step_by_key
from photoworkflow_gui.core.workflow import (
    ConfigError,
    WorkflowContext,
    cannot_run_reason,
    config_value,
    context_from_config,
    load_config,
    with_overrides,
)

logger = logging.getLogger(__name__)

#: 保存した設定を使わず、config.json の値をそのまま使うときの名前
CONFIG_ITEM = "config.json の値"

#: カードごとの欄の値（カードの key → 設定のキー → 値）
CardValues = Dict[str, Dict[str, Any]]


@dataclass(frozen=True)
class RunCheck:
    """ステップを実行できるか。実行できるなら reason は None で、context に実行の状態が入る。"""

    context: Optional[WorkflowContext]
    reason: Optional[str]

    @property
    def ok(self) -> bool:
        return self.context is not None and self.reason is None


class AppSession:
    """アプリの状態と操作。画面に依存しない。"""

    def __init__(self) -> None:
        """設定はまだ読まない。load_config を呼んでから使う。"""
        self.config: Optional[ConfigManager] = None
        self.config_error: Optional[str] = None
        self.store: Optional[PresetStore] = None
        self.current_preset: Optional[Preset] = None
        #: 最後に実行したときの、ステップごとの結果（key → StepResult）
        self.results: Dict[str, StepResult] = {}
        #: 手動GPS情報付与で、地図を開いてから書き込んだ写真の数
        self.manual_gps_written = 0

    # ------------------------------------------------------------------
    # 設定ファイル
    # ------------------------------------------------------------------
    def load_config(self, config_path: Optional[Path] = None) -> bool:
        """config.json を読み、その隣の presets フォルダを開いて、起動時に使う設定を選ぶ。

        読めなければ config は None になり、理由が config_error に入る。
        """
        try:
            self.config = load_config(config_path)
            self.config_error = None
            logger.info("設定ファイルを読み込み: %s", self.config.config_path)
        except ConfigError as e:
            self.config = None
            self.config_error = str(e)
            logger.warning("設定読み込みエラー: %s", e, extra={"shown_on_screen": True})
        self.results = {}
        self.manual_gps_written = 0
        self.store = PresetStore(Path(self.config.config_path).parent / PRESETS_DIR_NAME) if self.config else None
        self.current_preset = self.store.startup() if self.store else None
        return self.config is not None

    @property
    def config_path(self) -> Optional[Path]:
        return Path(self.config.config_path) if self.config is not None else None

    def unavailable_reason(self) -> Optional[str]:
        """設定が読めていないときの理由。読めていれば None。"""
        if self.config is None:
            return self.config_error or "設定ファイルが読めていません。"
        return None

    # ------------------------------------------------------------------
    # 欄の値
    # ------------------------------------------------------------------
    def saved_values(self, card: str, keys: Iterable[str]) -> Dict[str, Any]:
        """カードの欄の「保存した値」。config.json の値に、選んでいる保存した設定の値を重ねる。"""
        if self.config is None:
            return {}
        values = {key: config_value(self.config, key) for key in keys}
        if self.current_preset is not None:
            values.update(self.current_preset.values.get(card, {}))
        return values

    # ------------------------------------------------------------------
    # 保存した設定（presets）
    # ------------------------------------------------------------------
    def current_name(self) -> str:
        """使っている設定の名前（保存した設定を使っていなければ CONFIG_ITEM）。"""
        return self.current_preset.name if self.current_preset else CONFIG_ITEM

    def preset_names(self) -> List[str]:
        return [p.name for p in self.store.list()] if self.store else []

    def select_preset(self, name: Optional[str]) -> bool:
        """保存した設定を切り替える（None なら config.json の値）。切り替えられなければ False。"""
        if self.store is None:
            return False
        self.current_preset = self.store.find(name) if name else None
        return True

    def save_preset(self, values: CardValues) -> Preset:
        """今の欄の値で、使っている設定に上書き保存する。

        Raises:
            ValueError: 保存した設定を使っていない（名前を付けて保存する必要がある）
            PresetError, OSError: 保存できなかった
        """
        if self.current_preset is None:
            raise ValueError("保存した設定を使っていません。名前を付けて保存してください。")
        preset = self.current_preset
        preset.values = filtered_values(values, preset.include)
        return self._store(preset)

    def save_preset_as(self, values: CardValues, name: str, memo: str = "", include: Optional[List[str]] = None,
                       startup: bool = False) -> Preset:
        """名前を付けて保存し、その設定を使う。

        Raises:
            PresetError, OSError: 保存できなかった
        """
        if self.store is None:
            raise ValueError("設定ファイルが読めていないため保存できません。")
        kwargs = {"include": include} if include is not None else {}
        preset = Preset(name=name, memo=memo, startup=startup, **kwargs)
        preset.values = filtered_values(values, preset.include)
        return self._store(preset)

    def _store(self, preset: Preset) -> Preset:
        assert self.store is not None
        self.current_preset = self.store.save(preset)
        return self.current_preset

    def presets_changed(self, old: str, new: str) -> bool:
        """「設定の管理」で名前を変えた・削除したあとに呼ぶ。使っていた設定が消えたら True（config.json の値に戻した）。"""
        if self.store is None or self.current_preset is None:
            return False
        if old == self.current_preset.name:
            found = self.store.find(new) if new else None
            self.current_preset = found
            return found is None
        self.current_preset = self.store.find(self.current_preset.name) or self.current_preset
        return False

    # ------------------------------------------------------------------
    # 実行できるか・結果
    # ------------------------------------------------------------------
    def check(self, step_key: str, overrides: Mapping[str, Any]) -> RunCheck:
        """欄の値（overrides）でステップを実行できるか調べる。

        ファイルの分類はしない（欄に1文字打つたびに呼ばれるため）。実行するときは run_step が分類し直す。
        """
        reason = self.unavailable_reason()
        if reason or self.config is None:
            return RunCheck(None, reason)
        try:
            ctx = context_from_config(with_overrides(self.config, overrides), scan_files=False)
        except ConfigError as e:
            return RunCheck(None, str(e))
        return RunCheck(ctx, cannot_run_reason(ctx, step_by_key(step_key)))

    def record_result(self, step_key: str, result: Optional[StepResult]) -> None:
        if result is not None:
            self.results[step_key] = result

    def record_manual_gps(self, result: ManualGpsResult) -> int:
        """手動GPS情報付与の書き込みを覚え、地図を開いてから書き込んだ写真の合計を返す。"""
        self.results["manual_gps"] = result
        self.manual_gps_written += result.written
        return self.manual_gps_written

    def last_result(self, step_key: str, kind: type) -> Optional[Any]:
        """最後に実行したときの結果（型が kind のときだけ）。"""
        result = self.results.get(step_key)
        return result if isinstance(result, kind) else None

