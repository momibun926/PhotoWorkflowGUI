"""保存した設定（presets フォルダ）の切り替え・保存・管理。

MainWindow が1つ持つ。状態は AppSession が持ち、ここは上部の「設定」の選択欄・確認・保存の
画面を受け持つ。画面の残り（欄の値・要約・実行中か）は、作るときに渡す関数で読み書きする。
"""

from typing import Any, Callable, Dict, Optional

from PySide6.QtWidgets import QComboBox, QMessageBox, QWidget

from photoworkflow_gui.application.session import CONFIG_ITEM, AppSession
from photoworkflow_gui.core.presets import Preset, PresetError
from photoworkflow_gui.ui.log_panel import WARNING, LogPanel
from photoworkflow_gui.ui.preset_dialogs import PresetsDialog, SaveDialog

Values = Dict[str, Dict[str, Any]]


class PresetsController:
    """上部の「設定」「保存」「名前を付けて保存…」「設定の管理…」。

    Args:
        session: アプリの状態
        parent: 確認や保存の画面の親
        log_panel: 切り替え・保存をここに書く
        combo: 「設定」の選択欄
        is_running: 実行中なら True（実行中は切り替えない）
        current_values: 今の欄の値（カード → 設定のキー → 値）
        has_unsaved_changes: 保存していない変更があれば True
        load_saved_values: 切り替え・保存のあと、欄に値を入れ直す
        refresh_summaries: 切り替えのあと、カードのまとめを読み直す
    """

    def __init__(self, session: AppSession, parent: QWidget, log_panel: LogPanel, combo: QComboBox, *,
                 is_running: Callable[[], bool], current_values: Callable[[], Values],
                 has_unsaved_changes: Callable[[], bool], load_saved_values: Callable[[], None],
                 refresh_summaries: Callable[[], None]) -> None:
        """メイン画面の部品と、メイン画面の状態を聞く・変えるための処理を受け取る。"""
        self.session = session
        self.parent = parent
        self.log_panel = log_panel
        self.combo = combo
        self._is_running = is_running
        self._current_values = current_values
        self._has_unsaved_changes = has_unsaved_changes
        self._load_saved_values = load_saved_values
        self._refresh_summaries = refresh_summaries
        combo.activated.connect(self._on_chosen)

    def announce_startup_preset(self) -> None:
        if self.session.current_preset is not None:
            self.log_panel.add(f"起動時に使う設定「{self.session.current_preset.name}」を使います")
        self.fill_combo()

    def fill_combo(self) -> None:
        """設定の選択肢を作り直し、今の設定を選ぶ（選び直しの通知は出さない）。"""
        combo = self.combo
        combo.blockSignals(True)
        combo.clear()
        if self.session.config is None:
            combo.addItem("（設定なし）", None)
            combo.blockSignals(False)
            return
        combo.addItem(CONFIG_ITEM, None)
        for name in self.session.preset_names():
            combo.addItem(name, name)
        current = self.session.current_preset.name if self.session.current_preset else None
        combo.setCurrentIndex(max(combo.findData(current), 0))
        combo.blockSignals(False)

    def _on_chosen(self, index: int) -> None:
        self.select(self.combo.itemData(index))

    def select(self, name: Optional[str], ask: bool = True) -> bool:
        """設定を切り替える（None なら config.json の値）。変更中なら、捨ててよいか聞く。"""
        if self._is_running() or self.session.store is None:
            self.fill_combo()
            return False
        if ask and self._has_unsaved_changes():
            answer = QMessageBox.question(self.parent, "設定の切り替え",
                                          "保存していない変更があります。捨てて切り替えますか？")
            if answer != QMessageBox.StandardButton.Yes:
                self.fill_combo()
                return False
        self.session.select_preset(name)
        self.fill_combo()
        self._load_saved_values()
        self.log_panel.add(f"設定を「{self.session.current_name()}」に切り替えました")
        self._refresh_summaries()
        return True

    def save(self) -> bool:
        """今の設定に上書き保存する。config.json の値を使っているときは、名前を付けて保存。"""
        if self.session.current_preset is None:
            return self.save_as()
        return self._stored(lambda: self.session.save_preset(self._current_values()))

    def save_as(self, dialog: Optional[SaveDialog] = None) -> bool:
        """名前を付けて保存する。dialog を渡すとそれを使う（テスト用）。"""
        if self.session.store is None:
            return False
        cur = self.session.current_preset
        if dialog is None:
            dialog = SaveDialog(self.session.preset_names(), name=cur.name if cur else "",
                                memo=cur.memo if cur else "", include=cur.include if cur else None,
                                startup=cur.startup if cur else False, parent=self.parent)
            if dialog.exec() != SaveDialog.DialogCode.Accepted:
                return False
        return self._stored(lambda: self.session.save_preset_as(
            self._current_values(), dialog.name(), memo=dialog.memo(), include=dialog.include(),
            startup=dialog.startup()))

    def _stored(self, save: Callable[[], Preset]) -> bool:
        """save を呼んで設定を保存する。保存できたら選択肢と欄の「保存した値」を読み直す。失敗したら知らせて False。"""
        try:
            preset = save()
        except (PresetError, OSError, ValueError) as e:
            QMessageBox.warning(self.parent, "保存", f"設定を保存できませんでした: {e}")
            return False
        self.log_panel.add(f"設定「{preset.name}」を保存しました（{preset.path}）")
        self.fill_combo()
        self._load_saved_values()
        return True

    def manage(self) -> None:
        if self.session.store is None:
            return
        cur = self.session.current_preset
        dialog = PresetsDialog(self.session.store, cur.name if cur else None, self.parent)
        dialog.changed.connect(self.on_presets_changed)
        dialog.exec()

    def on_presets_changed(self, old: str, new: str) -> None:
        """設定の管理で名前を変えた・削除したとき。"""
        if self.session.presets_changed(old, new):
            # 使っていた設定を削除した
            self.log_panel.add(f"使っていた設定「{old}」を削除したので、{CONFIG_ITEM}に戻しました", WARNING)
            self._load_saved_values()
        self.fill_combo()
