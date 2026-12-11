"""配色（ui/theme.py）: 基本の配色と違いの書き方、色を theme の外に直接書いていないこと。"""

import re
from pathlib import Path

import pytest

from photoworkflow_gui.ui import theme

UI_DIR = Path(theme.__file__).resolve().parent
HEX = re.compile(r"^#[0-9a-f]{6}$")
#: theme.py の外で色を直接書いていないかを調べる形（#rrggbb・#rgb・数で作る QColor・色の名前）
LITERAL_COLOR = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|QColor\(\s*\d|GlobalColor\.(?!transparent)\w+"
                           r"|[\"'](white|black|red|blue|green|gray|grey)[\"']")


@pytest.mark.parametrize("name", list(theme.THEMES))
def test_every_theme_has_every_color(name):
    colors = theme.palette(name)
    assert set(colors) == set(theme.BASE)
    for key, value in colors.items():
        values = value if isinstance(value, tuple) else (value,)
        assert all(HEX.match(v) for v in values), (name, key, value)
        assert isinstance(value, tuple) == isinstance(theme.BASE[key], tuple), (name, key)


@pytest.mark.parametrize("name", list(theme.THEMES))
def test_theme_differences_use_known_names(name):
    assert set(theme.THEMES[name]) <= set(theme.BASE), set(theme.THEMES[name]) - set(theme.BASE)


def test_unknown_color_name_is_an_error(monkeypatch):
    monkeypatch.setitem(theme.THEMES, "broken", {"BLUE": "#000000"})
    with pytest.raises(KeyError, match="BLUE"):
        theme.palette("broken")


def test_follow_keys():
    """差し色の文字と見出しの地は、書かなければ差し色とサイドの地に合わせる。"""
    indigo = theme.palette("indigo")
    assert indigo["ACCENT_TEXT"] == indigo["ACCENT"] == "#4f46e5"
    assert indigo["HEADER_BG"] == indigo["SIDE"]
    dark = theme.palette("dark")
    assert dark["ACCENT_TEXT"] == "#8fb0ff" != dark["ACCENT"]


def test_classic_is_the_base():
    assert theme.palette("classic") == {**theme.BASE, "ACCENT_TEXT": theme.BASE["ACCENT"],
                                        "HEADER_BG": theme.BASE["SIDE"]}


def test_no_color_literals_outside_theme():
    found = []
    for path in sorted(UI_DIR.rglob("*.py")):
        if path.name == "theme.py":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if LITERAL_COLOR.search(line.split("#  ")[0]):
                found.append(f"{path.relative_to(UI_DIR)}:{number}: {line.strip()}")
    assert not found, "色は theme.py に書いてください:\n" + "\n".join(found)


def test_old_blue_names_are_gone():
    assert not hasattr(theme, "BLUE")
    assert theme.ACCENT.name() == theme.P["ACCENT"]


# ---- 実行中の切り替え（K） ----
def test_set_theme_updates_colors_in_place():
    ink = theme.INK
    palette = theme.P
    theme.set_theme("dark")
    assert theme.THEME_NAME == "dark"
    assert theme.INK is ink and ink.name() == "#e6e8ec"      # 同じ QColor の値が入れ替わる
    assert theme.P is palette and palette["CARD"] == "#1a1e26"
    assert theme.BADGES["done"] == ("#86efac", "#14301f")
    assert "#1a1e26" in theme.STYLESHEET
    theme.set_theme("classic")
    assert ink.name() == "#111827" and "#1a1e26" not in theme.STYLESHEET


@pytest.mark.parametrize("name", list(theme.THEMES))
def test_stylesheet_after_switch_has_no_old_colors(name):
    theme.set_theme(name)
    sheet = theme.STYLESHEET
    assert sheet == theme.stylesheet()
    assert theme.P["CARD"] in sheet and theme.P["ACCENT"] in sheet


def test_unknown_theme_is_an_error():
    with pytest.raises(KeyError):
        theme.set_theme("purple")


def test_initial_theme(monkeypatch):
    monkeypatch.delenv(theme.THEME_ENV, raising=False)
    assert theme.initial_theme(None) == "classic"
    assert theme.initial_theme("teal") == "teal"
    assert theme.initial_theme("nope") == "classic"
    monkeypatch.setenv(theme.THEME_ENV, "dark")
    assert theme.initial_theme("teal") == "dark"          # 環境変数が優先
    monkeypatch.setenv(theme.THEME_ENV, "nope")
    assert theme.initial_theme("teal") == "teal"


def test_notifier_tells_the_new_name():
    got = []
    theme.notifier.changed.connect(got.append)
    try:
        theme.set_theme("indigo")
    finally:
        theme.notifier.changed.disconnect(got.append)
    assert got == ["indigo"]


def test_menu_switches_theme_and_repaints(qtbot, tmp_path):
    from PySide6.QtWidgets import QApplication

    from photoworkflow_gui.ui import preferences
    from photoworkflow_gui.ui.log_panel import WARNING
    from test_main_window import _write_config

    from photoworkflow_gui.ui.main_window import MainWindow

    window = MainWindow(config_path=_write_config(tmp_path))
    qtbot.addWidget(window)
    window.log_panel.add("注意", WARNING)
    card = next(iter(window.cards.values()))
    assert window.theme_actions["classic"].isChecked()

    window.theme_actions["dark"].trigger()
    assert theme.THEME_NAME == "dark"
    assert window.theme_actions["dark"].isChecked()
    assert QApplication.instance().styleSheet() == theme.STYLESHEET
    assert preferences.saved_theme() == "dark"
    # 個別に色を付けている部品も塗り直す
    assert theme.BADGES["idle"][1] in card.badge.styleSheet()
    assert theme.P["LOG_WARN"] in window.log_panel.view.document().toHtml()


def test_detail_log_and_flow_dialog_repaint(qtbot):
    from photoworkflow_gui.core.folder_flow import FlowValues
    from photoworkflow_gui.ui.folder_flow import CHANGED, FolderFlowDialog, box_style
    from photoworkflow_gui.ui.log_view import LogView

    view = LogView()
    qtbot.addWidget(view)
    view.append_line("\033[36m見出し\033[0m")
    theme.set_theme("dark")
    assert theme.P["INK"] in view.document().toHtml()      # 前の行も新しい色で並べ直す
    assert view.toPlainText() == "見出し"

    dialog = FolderFlowDialog(FlowValues(), "既定")
    qtbot.addWidget(dialog)
    theme.set_theme("terracotta")
    assert box_style(CHANGED)[1] == theme.P["ACCENT"] == "#c2410c"
    assert "#c2410c" in dialog._swatches[1][0].styleSheet()
