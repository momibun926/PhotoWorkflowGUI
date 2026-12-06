"""保存した設定（presets フォルダ）の切り替え・保存・管理（MainWindow 用）。"""

from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import Slot
from PySide6.QtWidgets import QMessageBox

from photoworkflow_gui.core.presets import (
    PRESETS_DIR_NAME,
    Preset,
    PresetError,
    PresetStore,
    filtered_values,
)
from photoworkflow_gui.ui.log_panel import WARNING
from photoworkflow_gui.ui.preset_dialogs import PresetsDialog, SaveDialog

#: 設定の選択肢の先頭（保存した設定を使わず、config.json の値をそのまま使う）
CONFIG_ITEM = "config.json の値"


class PresetsMixin:
    """上部の「設定」「保存」「名前を付けて保存…」「設定の管理…」。"""

    def _open_preset_store(self) -> None:
        """config.json の隣の presets フォルダを開き、起動時に使う設定を選ぶ。"""
        self.store = PresetStore(Path(self.config.config_path).parent / PRESETS_DIR_NAME) if self.config else None
        self.current_preset = self.store.startup() if self.store else None
        if self.current_preset is not None:
            self.log_panel.add(f"起動時に使う設定「{self.current_preset.name}」を使います")
        self._fill_preset_combo()

    def _fill_preset_combo(self) -> None:
        self.preset_combo.clear()
        if self.config is None:
            self.preset_combo.addItem("（設定なし）", None)
            return
        self.preset_combo.addItem(CONFIG_ITEM, None)
        for preset in self.store.list() if self.store else []:
            self.preset_combo.addItem(preset.name, preset.name)
        current = self.current_preset.name if self.current_preset else None
        self.preset_combo.setCurrentIndex(max(self.preset_combo.findData(current), 0))

    def current_name(self) -> str:
        """使っている設定の名前（保存した設定を使っていなければ CONFIG_ITEM）。"""
        return self.current_preset.name if self.current_preset else CONFIG_ITEM

    def current_values(self) -> Dict[str, Dict[str, Any]]:
        """今の欄の値（カード → 設定のキー → 値）。"""
        return {key: card.overrides() for key, card in self.cards.items()}

    def has_unsaved_changes(self) -> bool:
        return any(c.has_changes() for c in self.cards.values())

    @Slot(int)
    def _on_preset_chosen(self, index: int) -> None:
        self.select_preset(self.preset_combo.itemData(index))

    def select_preset(self, name: Optional[str], ask: bool = True) -> bool:
        """設定を切り替える（None なら config.json の値）。変更中なら、捨ててよいか聞く。"""
        if self.runner.is_running() or self.store is None:
            self._fill_preset_combo()
            return False
        if ask and self.has_unsaved_changes():
            answer = QMessageBox.question(self, "設定の切り替え",
                                          "保存していない変更があります。捨てて切り替えますか？")
            if answer != QMessageBox.StandardButton.Yes:
                self._fill_preset_combo()
                return False
        self.current_preset = self.store.find(name) if name else None
        self._fill_preset_combo()
        self._load_saved_values()
        self.log_panel.add(f"設定を「{self.current_name()}」に切り替えました")
        self.refresh_summaries()
        return True

    @Slot()
    def save_preset(self) -> bool:
        """今の設定に上書き保存する。config.json の値を使っているときは、名前を付けて保存。"""
        if self.current_preset is None:
            return self.save_preset_as()
        preset = self.current_preset
        preset.values = filtered_values(self.current_values(), preset.include)
        return self._store_preset(preset)

    @Slot()
    def save_preset_as(self, dialog: Optional[SaveDialog] = None) -> bool:
        """名前を付けて保存する。dialog を渡すとそれを使う（テスト用）。"""
        if self.store is None:
            return False
        cur = self.current_preset
        if dialog is None:
            dialog = SaveDialog([p.name for p in self.store.list()], name=cur.name if cur else "",
                                memo=cur.memo if cur else "", include=cur.include if cur else None,
                                startup=cur.startup if cur else False, parent=self)
            if dialog.exec() != SaveDialog.DialogCode.Accepted:
                return False
        preset = Preset(name=dialog.name(), memo=dialog.memo(), include=dialog.include(), startup=dialog.startup(),
                        values=filtered_values(self.current_values(), dialog.include()))
        return self._store_preset(preset)

    def _store_preset(self, preset: Preset) -> bool:
        try:
            self.current_preset = self.store.save(preset)
        except (PresetError, OSError) as e:
            QMessageBox.warning(self, "保存", f"設定を保存できませんでした: {e}")
            return False
        self.log_panel.add(f"設定「{preset.name}」を保存しました（{preset.path}）")
        self._fill_preset_combo()
        self._load_saved_values()
        return True

    @Slot()
    def manage_presets(self) -> None:
        if self.store is None:
            return
        dialog = PresetsDialog(self.store, self.current_preset.name if self.current_preset else None, self)
        dialog.changed.connect(self._on_presets_changed)
        dialog.exec()

    @Slot(str, str)
    def _on_presets_changed(self, old: str, new: str) -> None:
        if self.current_preset is not None and old == self.current_preset.name:
            # 使っている設定の名前を変えた・削除した
            found = self.store.find(new) if new else None
            if found is None:
                self.log_panel.add(f"使っていた設定「{old}」を削除したので、{CONFIG_ITEM}に戻しました", WARNING)
                self.current_preset = None
                self._load_saved_values()
            else:
                self.current_preset = found
        elif self.current_preset is not None:
            self.current_preset = self.store.find(self.current_preset.name) or self.current_preset
        self._fill_preset_combo()
