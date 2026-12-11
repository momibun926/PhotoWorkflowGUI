"""保存した設定（presets フォルダ）の切り替え・保存・管理（MainWindow 用）。"""

from typing import Any, Dict, Optional

from PySide6.QtCore import Slot
from PySide6.QtWidgets import QMessageBox

from photoworkflow_gui.application.session import CONFIG_ITEM
from photoworkflow_gui.core.presets import Preset, PresetError
from photoworkflow_gui.ui.log_panel import WARNING
from photoworkflow_gui.ui.preset_dialogs import PresetsDialog, SaveDialog


class PresetsMixin:
    """上部の「設定」「保存」「名前を付けて保存…」「設定の管理…」。状態は self.session（AppSession）が持つ。"""

    def _announce_startup_preset(self) -> None:
        if self.session.current_preset is not None:
            self.log_panel.add(f"起動時に使う設定「{self.session.current_preset.name}」を使います")
        self._fill_preset_combo()

    def _fill_preset_combo(self) -> None:
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        if self.session.config is None:
            self.preset_combo.addItem("（設定なし）", None)
            self.preset_combo.blockSignals(False)
            return
        self.preset_combo.addItem(CONFIG_ITEM, None)
        for name in self.session.preset_names():
            self.preset_combo.addItem(name, name)
        current = self.session.current_preset.name if self.session.current_preset else None
        self.preset_combo.setCurrentIndex(max(self.preset_combo.findData(current), 0))
        self.preset_combo.blockSignals(False)

    def current_name(self) -> str:
        """使っている設定の名前（保存した設定を使っていなければ CONFIG_ITEM）。"""
        return self.session.current_name()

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
        if self.runner.is_running() or self.session.store is None:
            self._fill_preset_combo()
            return False
        if ask and self.has_unsaved_changes():
            answer = QMessageBox.question(self, "設定の切り替え",
                                          "保存していない変更があります。捨てて切り替えますか？")
            if answer != QMessageBox.StandardButton.Yes:
                self._fill_preset_combo()
                return False
        self.session.select_preset(name)
        self._fill_preset_combo()
        self._load_saved_values()
        self.log_panel.add(f"設定を「{self.current_name()}」に切り替えました")
        self.refresh_summaries()
        return True

    @Slot()
    def save_preset(self) -> bool:
        """今の設定に上書き保存する。config.json の値を使っているときは、名前を付けて保存。"""
        if self.session.current_preset is None:
            return self.save_preset_as()
        return self._stored(lambda: self.session.save_preset(self.current_values()))

    @Slot()
    def save_preset_as(self, dialog: Optional[SaveDialog] = None) -> bool:
        """名前を付けて保存する。dialog を渡すとそれを使う（テスト用）。"""
        if self.session.store is None:
            return False
        cur = self.session.current_preset
        if dialog is None:
            dialog = SaveDialog(self.session.preset_names(), name=cur.name if cur else "",
                                memo=cur.memo if cur else "", include=cur.include if cur else None,
                                startup=cur.startup if cur else False, parent=self)
            if dialog.exec() != SaveDialog.DialogCode.Accepted:
                return False
        return self._stored(lambda: self.session.save_preset_as(
            self.current_values(), dialog.name(), memo=dialog.memo(), include=dialog.include(),
            startup=dialog.startup()))

    def _stored(self, save) -> bool:
        try:
            preset: Preset = save()
        except (PresetError, OSError, ValueError) as e:
            QMessageBox.warning(self, "保存", f"設定を保存できませんでした: {e}")
            return False
        self.log_panel.add(f"設定「{preset.name}」を保存しました（{preset.path}）")
        self._fill_preset_combo()
        self._load_saved_values()
        return True

    @Slot()
    def manage_presets(self) -> None:
        if self.session.store is None:
            return
        cur = self.session.current_preset
        dialog = PresetsDialog(self.session.store, cur.name if cur else None, self)
        dialog.changed.connect(self._on_presets_changed)
        dialog.exec()

    @Slot(str, str)
    def _on_presets_changed(self, old: str, new: str) -> None:
        if self.session.presets_changed(old, new):
            # 使っていた設定を削除した
            self.log_panel.add(f"使っていた設定「{old}」を削除したので、{CONFIG_ITEM}に戻しました", WARNING)
            self._load_saved_values()
        self._fill_preset_combo()
