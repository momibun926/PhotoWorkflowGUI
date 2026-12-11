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
