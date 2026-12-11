"""メイン画面の部品（MainCards・PresetsController）を、MainWindow なしで確かめる。"""

from PySide6.QtWidgets import QComboBox, QMainWindow, QWidget

from photoworkflow_gui.application.session import CONFIG_ITEM, AppSession
from photoworkflow_gui.core.steps import STEPS
from photoworkflow_gui.ui.log_panel import LogPanel
from photoworkflow_gui.ui.main_cards import MainCards
from photoworkflow_gui.ui.main_presets import PresetsController
from photoworkflow_gui.ui.main_window import MainWindow


def test_main_window_has_no_mixins():
    assert MainWindow.__bases__ == (QMainWindow,)


def test_main_cards_calls_given_functions(qtbot):
    calls = []
    parts = MainCards(None, open_card=lambda key: calls.append(("open_card", key)),
                      show_frame_preview=lambda: calls.append("preview"),
                      open_tsv=lambda: calls.append("tsv"),
                      open_exif_folder=lambda: calls.append("folder"))
    for card in parts.cards.values():
        qtbot.addWidget(card)

    assert list(parts.cards) == [s.key for s in STEPS]
    parts.missing_link.setEnabled(True)
    parts.missing_link.click()
    parts.open_tsv_button.setEnabled(True)
    parts.open_tsv_button.click()
    parts.open_exif_folder_button.setEnabled(True)
    parts.open_exif_folder_button.click()
    assert calls == [("open_card", "manual_gps"), "tsv", "folder"]


def test_presets_controller_without_config(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    combo = QComboBox(parent)
    log = LogPanel(parent)
    presets = PresetsController(AppSession(), parent, log, combo,
                                is_running=lambda: False, current_values=dict,
                                has_unsaved_changes=lambda: False, load_saved_values=lambda: None,
                                refresh_summaries=lambda: None)

    presets.fill_combo()
    assert combo.count() == 1 and combo.itemText(0) == "（設定なし）"
    assert not presets.select(None)  # 設定がなければ切り替えない
    assert not presets.save_as()
    assert CONFIG_ITEM not in [combo.itemText(i) for i in range(combo.count())]
