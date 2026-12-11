"""画面の色と共通のスタイル。

配色は基本の配色（BASE）と、配色ごとの違い（THEMES）で書く。起動時の配色は環境変数 PHOTOWORKFLOW_THEME、
なければメニュー「表示 > 配色」で選んで覚えた配色（既定は classic）。実行中は set_theme() で切り替え、
個別に色を設定している画面は notifier.changed を受けて塗り直す。
色はここで決め、ほかのファイルには直接書かない（tests/test_theme.py で確かめる）。
状態は 完了=緑・要確認=黄・未実行=灰・失敗=赤 のバッジで出す。
"""

import os
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor

#: 基本の配色（classic）。どの配色もこの全部のキーを持つ。値は色（#rrggbb）か、(文字色, 背景色)
BASE = dict(
    # 文字と線
    INK="#111827", MUTE="#4b5563", SUBTLE="#6b7280", LINE="#dde1e6", FIELD_LINE="#c7ccd4",
    # 地の色
    BG="#eef0f3", PAGE="#f7f8fa", CARD="#ffffff", SIDE="#fafbfc", RULE="#e3e6ea",
    # 差し色（操作の色）。ACCENT_TEXT は差し色の文字、HEADER_BG はカードの見出しの行の地
    ACCENT="#1d4ed8", ACCENT_DARK="#1e3a8a", ACCENT_SOFT="#eff4ff", ON_ACCENT="#ffffff",
    ACCENT_TEXT="#1d4ed8", HEADER_BG="#fafbfc",
    NUMBER="#9ca3af", DISABLED_FG="#9ca3af", DISABLED_BG="#e5e7eb",
    # 状態
    RED="#b91c1c", WARN_FG="#92400e", WARN_BG="#fef3c7", CHANGED_BG="#fffbeb", CHANGED_LINE="#d97706",
    # ログ（下の黒い欄）と、詳しいログ（地の色が CARD）
    LOG_BG="#111827", LOG_TEXT="#e5e7eb", LOG_WARN="#fcd34d", LOG_ERROR="#fca5a5",
    LOG_BUTTON="#1f2937", LOG_BUTTON_LINE="#374151",
    LOG_VIEW_WARN="#b06000", LOG_VIEW_OK="#1e7e34",
    # 状態のバッジとバー
    BADGE_IDLE=("#374151", "#e5e7eb"), BADGE_RUNNING=("#1e3a8a", "#dbeafe"),
    BADGE_DONE=("#166534", "#dcfce7"), BADGE_FAILED=("#991b1b", "#fee2e2"),
    BAR_DONE="#16a34a", BAR_FAILED="#dc2626", BAR_TRACK="#e3e6ea",
    # 手動GPS: サムネイルの GPS のバッジ（地の色。文字は白）と、プレビューの写真の背景
    GPS_YES="#166534", GPS_NO="#b45309", GPS_BADGE_TEXT="#ffffff", PREVIEW_BG="#111111",
)

#: 配色ごとの、基本の配色との違い
#: 差し色の文字（ACCENT_TEXT）とカードの見出しの地（HEADER_BG）は、書かなければ ACCENT と SIDE に合わせる
THEMES = {
    # いまの配色（画面レイアウトの配色）
    "classic": {},
    # A: スレートとインディゴ（白基調で青紫を差し色に）
    "indigo": dict(
        INK="#0f172a", MUTE="#475569", SUBTLE="#64748b", LINE="#e2e8f0", FIELD_LINE="#cbd5e1",
        BG="#f1f5f9", PAGE="#f8fafc", SIDE="#f8fafc", RULE="#e2e8f0",
        ACCENT="#4f46e5", ACCENT_DARK="#3730a3", ACCENT_SOFT="#eef2ff",
        NUMBER="#94a3b8", DISABLED_FG="#94a3b8", DISABLED_BG="#e2e8f0",
        RED="#be123c",
        LOG_BG="#0f172a", LOG_TEXT="#e2e8f0", LOG_ERROR="#fda4af", LOG_BUTTON="#1e293b", LOG_BUTTON_LINE="#334155",
        BADGE_IDLE=("#334155", "#e2e8f0"), BADGE_RUNNING=("#3730a3", "#e0e7ff"),
        BADGE_DONE=("#047857", "#d1fae5"), BADGE_FAILED=("#9f1239", "#ffe4e6"),
        BAR_DONE="#10b981", BAR_FAILED="#e11d48", BAR_TRACK="#e2e8f0",
    ),
    # B: ニュートラルなグレーとティール（落ち着いた緑青を1色だけ）
    "teal": dict(
        INK="#18181b", MUTE="#52525b", SUBTLE="#71717a", LINE="#e4e4e7", FIELD_LINE="#d4d4d8",
        BG="#f4f4f5", PAGE="#fafafa", SIDE="#fafafa", RULE="#e4e4e7",
        ACCENT="#0f766e", ACCENT_DARK="#115e59", ACCENT_SOFT="#f0fdfa",
        NUMBER="#a1a1aa", DISABLED_FG="#a1a1aa", DISABLED_BG="#e4e4e7",
        LOG_BG="#18181b", LOG_TEXT="#e4e4e7", LOG_BUTTON="#27272a", LOG_BUTTON_LINE="#3f3f46",
        BADGE_IDLE=("#3f3f46", "#e4e4e7"), BADGE_RUNNING=("#115e59", "#ccfbf1"),
        BAR_DONE="#14b8a6", BAR_TRACK="#e4e4e7",
    ),
    # C: 落ち着いたダーク（グラファイトに明るい青）
    "dark": dict(
        INK="#e6e8ec", MUTE="#a3a9b5", SUBTLE="#8a91a0", LINE="#2b303b", FIELD_LINE="#3b4250",
        BG="#0e1116", PAGE="#13161c", CARD="#1a1e26", SIDE="#1e232c", RULE="#2b303b",
        ACCENT="#3f6fdc", ACCENT_DARK="#345dc0", ACCENT_SOFT="#1f2b44",
        ACCENT_TEXT="#8fb0ff", HEADER_BG="#20252f",
        NUMBER="#5c6372", DISABLED_FG="#5c6372", DISABLED_BG="#262b35",
        RED="#f87171", WARN_FG="#fbbf24", WARN_BG="#3a2e12", CHANGED_BG="#2a2414", CHANGED_LINE="#d9a13b",
        LOG_BG="#0b0d11", LOG_TEXT="#d6d9df", LOG_BUTTON="#1a1e26", LOG_BUTTON_LINE="#323846",
        LOG_VIEW_WARN="#fbbf24", LOG_VIEW_OK="#4ade80",
        BADGE_IDLE=("#c3c8d2", "#2a2f3a"), BADGE_RUNNING=("#bcd0ff", "#1f2b44"),
        BADGE_DONE=("#86efac", "#14301f"), BADGE_FAILED=("#fca5a5", "#3b1717"),
        BAR_DONE="#22c55e", BAR_FAILED="#ef4444", BAR_TRACK="#2b303b",
    ),
    # D: あたたかいグレーとテラコッタ（写真のプリントのような温かみ）
    "terracotta": dict(
        INK="#1c1917", MUTE="#57534e", SUBTLE="#78716c", LINE="#e7e2dc", FIELD_LINE="#d6d0c8",
        BG="#f3f0ec", PAGE="#faf8f5", SIDE="#fbf9f6", RULE="#ebe5de",
        ACCENT="#c2410c", ACCENT_DARK="#9a3412", ACCENT_SOFT="#fff4ec",
        NUMBER="#a8a29e", DISABLED_FG="#a8a29e", DISABLED_BG="#ebe5de",
        LOG_BG="#1c1917", LOG_TEXT="#e7e5e4", LOG_BUTTON="#292524", LOG_BUTTON_LINE="#44403c",
        BADGE_IDLE=("#44403c", "#ebe5de"), BADGE_RUNNING=("#9a3412", "#ffedd5"),
        BAR_TRACK="#ebe5de",
    ),
}

#: 書かなければほかのキーに合わせるもの（キー → 合わせる先）
FOLLOWS = {"ACCENT_TEXT": "ACCENT", "HEADER_BG": "SIDE"}


def palette(name: str) -> dict:
    """配色 name の全部の色（基本の配色に違いを重ねたもの）。知らない名前は KeyError。"""
    diff = THEMES[name]
    unknown = set(diff) - set(BASE)
    if unknown:
        raise KeyError(f"配色 {name} に知らない色の名前があります: {', '.join(sorted(unknown))}")
    colors = {**BASE, **diff}
    for key, source in FOLLOWS.items():
        if key not in diff:
            colors[key] = colors[source]
    return colors


#: 配色の候補（名前 → 全部の色）
PALETTES = {name: palette(name) for name in THEMES}

DEFAULT_THEME = "classic"
#: 配色の表示名（メニューに出す）
THEME_LABELS = {"classic": "Classic（白と青）", "indigo": "Indigo", "teal": "Teal", "dark": "Dark",
                "terracotta": "Terracotta"}
#: 起動時の配色を決める環境変数（メニューで選んだ配色より優先する）
THEME_ENV = "PHOTOWORKFLOW_THEME"

#: 今の配色の名前と、全部の色。配色を切り替えると、中身をその場で入れ替える（同じ dict のまま）
THEME_NAME = DEFAULT_THEME
P: dict = {}

#: よく使う色（QColor）。配色を切り替えると、同じ QColor の値を入れ替える
_COLOR_KEYS = ("INK", "MUTE", "SUBTLE", "LINE", "FIELD_LINE", "BG", "PAGE", "CARD", "SIDE", "ACCENT",
               "ACCENT_DARK", "ACCENT_SOFT", "ACCENT_TEXT", "RED", "CHANGED_BG", "CHANGED_LINE",
               "LOG_BG", "LOG_TEXT", "LOG_WARN", "LOG_ERROR")
INK = QColor()
MUTE = QColor()
SUBTLE = QColor()
LINE = QColor()
FIELD_LINE = QColor()
BG = QColor()
PAGE = QColor()
CARD = QColor()
SIDE = QColor()
ACCENT = QColor()  # 操作の色
ACCENT_DARK = QColor()
ACCENT_SOFT = QColor()
ACCENT_TEXT = QColor()
RED = QColor()
CHANGED_BG = QColor()
CHANGED_LINE = QColor()
LOG_BG = QColor()
LOG_TEXT = QColor()
LOG_WARN = QColor()
LOG_ERROR = QColor()

#: 状態バッジ（文字色, 背景色）
BADGES: dict = {}
#: 状態ごとのバーの色
BAR_COLORS: dict = {}

#: チェックボックスのチェック印（白）。スタイルシートの url() は / 区切りで書く
CHECK_MARK = (Path(__file__).resolve().parent.parent / "resources" / "check.svg").as_posix()

FONT_FAMILY = '"Yu Gothic UI", "Meiryo UI", "Noto Sans JP", sans-serif'

def stylesheet() -> str:
    """今の配色のスタイルシート。"""
    return f"""
QWidget {{
    color: {INK.name()};
    font-family: {FONT_FAMILY};
    font-size: 13px;
}}
QMenuBar, QMenu, QAbstractItemView, QToolTip {{
    background: {CARD.name()};
    color: {INK.name()};
    selection-background-color: {ACCENT_SOFT.name()};
    selection-color: {INK.name()};
}}
QMenuBar::item:selected, QMenu::item:selected {{
    background: {ACCENT_SOFT.name()};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle {{
    background: {P['NUMBER']};
    border-radius: 3px;
    min-height: 30px;
    min-width: 30px;
}}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: none;
    width: 0;
    height: 0;
}}
QDialog, QMessageBox, QInputDialog {{
    background: {CARD.name()};
}}
QRadioButton::indicator {{
    width: 14px;
    height: 14px;
}}
/* チェックボックスは、入っている＝差し色で塗りつぶして白いチェック、入っていない＝枠だけ、と形と色の両方で分かるようにする */
QCheckBox {{
    spacing: 8px;
}}
QCheckBox:checked {{
    font-weight: 700;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 2px solid {SUBTLE.name()};
    border-radius: 4px;
    background: {CARD.name()};
}}
QCheckBox::indicator:hover {{
    border-color: {ACCENT.name()};
}}
QCheckBox::indicator:checked {{
    border-color: {ACCENT.name()};
    background: {ACCENT.name()};
    image: url("{CHECK_MARK}");
}}
QCheckBox::indicator:checked:hover {{
    border-color: {ACCENT_DARK.name()};
    background: {ACCENT_DARK.name()};
}}
QCheckBox::indicator:disabled {{
    border-color: {P['RULE']};
    background: {P['DISABLED_BG']};
}}
QCheckBox::indicator:checked:disabled {{
    border-color: {P['DISABLED_FG']};
    background: {P['DISABLED_FG']};
}}
QCheckBox:disabled {{
    color: {P['DISABLED_FG']};
}}
QMainWindow, QWidget#central {{
    background: {BG.name()};
}}
QScrollArea#mainScroll, QWidget#page {{
    background: {PAGE.name()};
}}
QWidget#header {{
    background: {CARD.name()};
    border-bottom: 1px solid {LINE.name()};
}}
QLabel#appTitle {{
    font-size: 20px;
    font-weight: 700;
}}
QLabel#unsavedBadge {{
    color: {P['WARN_FG']};
    background: {P['WARN_BG']};
    border-radius: 9px;
    padding: 2px 10px;
    font-size: 12px;
    font-weight: 700;
}}
QFrame#stepCard {{
    background: {CARD.name()};
    border: 1px solid {LINE.name()};
    border-radius: 10px;
}}
QWidget#cardBody {{
    border-top: 1px solid {BG.name()};
}}
QWidget#cardSide {{
    background: {SIDE.name()};
    border-left: 1px solid {BG.name()};
    border-bottom-right-radius: 10px;
}}
QToolButton#cardToggle {{
    border: none;
    padding: 2px;
}}
QLabel.summary {{
    color: {MUTE.name()};
    font-size: 12px;
}}
QLabel.changedMark {{
    color: {P['WARN_FG']};
    background: {P['WARN_BG']};
    font-size: 11px;
    font-weight: 700;
    padding: 1px 8px;
    border-radius: 9px;
}}
QWidget#cardHeader {{
    background: {P['HEADER_BG']};
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
}}
QWidget#cardHeader[expanded="false"] {{
    border-bottom-left-radius: 9px;
    border-bottom-right-radius: 9px;
}}
QLabel#stepNumber {{
    font-family: Inter, "Segoe UI", sans-serif;
    font-size: 15px;
    font-weight: 700;
    color: {P['ON_ACCENT']};
    background: {ACCENT.name()};
    border-radius: 8px;
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    qproperty-alignment: AlignCenter;
}}
QPushButton#stepTitle {{
    font-size: 15px;
    font-weight: 700;
    border: none;
    background: transparent;
    text-align: left;
    padding: 0;
}}
QLabel.fieldLabel {{
    color: {MUTE.name()};
}}
QLabel.hint {{
    color: {SUBTLE.name()};
    font-size: 12px;
}}
QLabel.changedNote {{
    color: {P['WARN_FG']};
    font-size: 12px;
}}
QLabel.notice {{
    color: {RED.name()};
    font-size: 12px;
}}
QLabel.kvValue {{
    font-family: Inter, "Segoe UI", "Yu Gothic UI", sans-serif;
    font-size: 14px;
    font-weight: 700;
}}
QFrame.kvRule {{
    border-top: 1px dashed {P['RULE']};
}}
QLabel#badge {{
    border-radius: 9px;
    padding: 2px 10px;
    font-size: 12px;
    font-weight: 700;
}}
QLineEdit, QComboBox {{
    min-height: 32px;
    border: 1px solid {FIELD_LINE.name()};
    border-radius: 6px;
    padding: 0 10px;
    background: {CARD.name()};
}}
QLineEdit[changed="true"], QComboBox[changed="true"] {{
    border-color: {CHANGED_LINE.name()};
    background: {CHANGED_BG.name()};
}}
QLineEdit:disabled, QComboBox:disabled {{
    color: {P['DISABLED_FG']};
}}
QPushButton {{
    min-height: 32px;
    padding: 0 12px;
    border: 1px solid {FIELD_LINE.name()};
    border-radius: 6px;
    background: {CARD.name()};
}}
QPushButton#smallButton {{
    min-height: 24px;
    max-height: 24px;
    padding: 0 10px;
    font-size: 12px;
}}
QPushButton:hover {{
    border-color: {ACCENT.name()};
}}
QPushButton:disabled {{
    color: {P['DISABLED_FG']};
    border-color: {P['RULE']};
}}
QPushButton#primaryButton {{
    background: {ACCENT.name()};
    border-color: {ACCENT.name()};
    color: {P['ON_ACCENT']};
}}
QPushButton#primaryButton:disabled {{
    background: {P['DISABLED_BG']};
    border-color: {P['DISABLED_BG']};
    color: {P['DISABLED_FG']};
}}
QPushButton#runButton {{
    min-height: 34px;
    border: none;
    border-radius: 8px;
    background: {ACCENT.name()};
    color: {P['ON_ACCENT']};
    font-size: 14px;
    font-weight: 700;
}}
QPushButton#runButton:hover {{
    background: {ACCENT_DARK.name()};
}}
QPushButton#runButton[ghost="true"] {{
    background: {CARD.name()};
    color: {ACCENT_TEXT.name()};
    border: 1.5px solid {ACCENT.name()};
}}
QPushButton#runButton:disabled {{
    background: {P['DISABLED_BG']};
    color: {P['DISABLED_FG']};
    border: none;
}}
QPushButton#linkButton {{
    border: none;
    background: transparent;
    color: {ACCENT_TEXT.name()};
    font-family: Inter, "Segoe UI", sans-serif;
    font-size: 14px;
    font-weight: 700;
    padding: 0;
    min-height: 0;
    text-align: right;
}}
QRadioButton {{
    min-height: 32px;
    padding: 0 10px;
    border: 1px solid {FIELD_LINE.name()};
    border-radius: 6px;
}}
QRadioButton:checked {{
    border: 1.5px solid {ACCENT.name()};
    background: {ACCENT_SOFT.name()};
    font-weight: 700;
}}
QProgressBar {{
    border: none;
    border-radius: 4px;
    background: {P['BAR_TRACK']};
    max-height: 8px;
    min-height: 8px;
}}
QFrame#logPanel {{
    background: {LOG_BG.name()};
    border-radius: 10px;
}}
QFrame#logPanel QLabel {{
    color: {LOG_TEXT.name()};
    font-weight: 700;
}}
QFrame#logPanel QPushButton {{
    min-height: 26px;
    background: {P['LOG_BUTTON']};
    color: {LOG_TEXT.name()};
    border-color: {P['LOG_BUTTON_LINE']};
    font-size: 12px;
}}
QFrame#logPanel QPushButton:checked {{
    border-color: {LOG_WARN.name()};
}}
QPlainTextEdit#summaryLog {{
    background: {LOG_BG.name()};
    color: {LOG_TEXT.name()};
    border: none;
    font-family: Consolas, "BIZ UDGothic", monospace;
    font-size: 12.5px;
}}
QPlainTextEdit#detailLog {{
    background: {CARD.name()};
    border: 1px solid {LINE.name()};
    font-family: Consolas, "BIZ UDGothic", monospace;
}}
QListWidget#thumbList {{
    background: {PAGE.name()};
    border: 1px solid {LINE.name()};
    border-radius: 6px;
}}
QListWidget#thumbList::item:selected {{
    background: {ACCENT_SOFT.name()};
    border: 2px solid {ACCENT.name()};
    color: {INK.name()};
}}
/* ---- ダイアログ（名前を付けて保存・設定の管理・フォルダの流れ・フレームのプレビュー） ---- */
QDialog#flowDialog, QDialog#flowDialog QScrollArea, QWidget#flowPage, QDialog#previewDialog {{
    background: {PAGE.name()};
    border: none;
}}
QLabel#dialogTitle {{
    font-size: 20px;
    font-weight: 700;
}}
QDialog#flowDialog QLabel#dialogTitle {{
    font-size: 24px;
}}
QLabel.lead {{
    color: {MUTE.name()};
}}
QLabel.smallMute {{
    color: {MUTE.name()};
    font-size: 12px;
}}
QLabel#previewImage {{
    background: {BG.name()};
    border: 1px solid {LINE.name()};
    border-radius: 8px;
}}
QLabel#overwriteNote {{
    color: {P['WARN_FG']};
    background: {P['WARN_BG']};
    border-radius: 6px;
    padding: 8px 12px;
}}
QFrame#presetRow {{
    border-bottom: 1px solid {BG.name()};
}}
QFrame#presetRow[current="true"] {{
    background: {ACCENT_SOFT.name()};
}}
QFrame#presetList {{
    border: 1px solid {LINE.name()};
    border-radius: 8px;
}}
QPushButton#dangerButton {{
    color: {RED.name()};
}}
QGroupBox {{
    border: 1px solid {LINE.name()};
    border-radius: 8px;
    margin-top: 10px;
    padding: 10px 14px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: {MUTE.name()};
}}
QLabel#coordLabel {{
    font-family: Consolas, monospace;
    font-size: 15px;
    font-weight: 700;
}}
"""


class _Notifier(QObject):
    """配色を切り替えたことを知らせる。個別に色を設定している画面は changed を受けて塗り直す。"""

    changed = Signal(str)   # 新しい配色の名前


#: 配色の切り替えの知らせ。theme.notifier.changed.connect(self.on_theme_changed) のように使う
notifier = _Notifier()


def _load(name: str) -> None:
    """配色 name を今の配色にする（P・よく使う色・バッジ・バー・スタイルシートを入れ替える）。"""
    global THEME_NAME, STYLESHEET
    colors = palette(name)
    THEME_NAME = name
    P.clear()
    P.update(colors)
    for key in _COLOR_KEYS:
        globals()[key].setRgba(QColor(P[key]).rgba())
    BADGES.clear()
    BADGES.update(idle=P["BADGE_IDLE"], running=P["BADGE_RUNNING"], done=P["BADGE_DONE"],
                  attention=(P["WARN_FG"], P["WARN_BG"]), failed=P["BADGE_FAILED"])
    BAR_COLORS.clear()
    BAR_COLORS.update(idle=P["ACCENT"], running=P["ACCENT"], done=P["BAR_DONE"], attention=P["BAR_DONE"],
                      failed=P["BAR_FAILED"])
    STYLESHEET = stylesheet()


def initial_theme(saved: Optional[str] = None) -> str:
    """起動時の配色。環境変数 PHOTOWORKFLOW_THEME → メニューで選んで覚えた配色（saved）→ classic の順。"""
    for name in (os.environ.get(THEME_ENV), saved):
        if name in PALETTES:
            return name
    return DEFAULT_THEME


def apply(app) -> None:
    """アプリ全体（メイン画面・ダイアログ・地図のウィンドウ）に今の配色を当てる。"""
    app.setStyle("Fusion")  # Windows の標準の見た目だと、ダークの配色が一部に効かないため
    app.setStyleSheet(STYLESHEET)


def set_theme(name: str, app=None) -> None:
    """配色を name に切り替える。app を渡せばアプリ全体のスタイルシートも当て直し、notifier.changed を出す。

    Raises:
        KeyError: 知らない配色の名前
    """
    if name not in PALETTES:
        raise KeyError(f"知らない配色です: {name}（{', '.join(PALETTES)}）")
    _load(name)
    if app is not None:
        app.setStyleSheet(STYLESHEET)
    notifier.changed.emit(name)


def bar_style(state: str) -> str:
    """状態ごとのバーの色（QProgressBar に個別に設定する）。"""
    return f"QProgressBar::chunk {{ background: {BAR_COLORS.get(state, ACCENT.name())}; border-radius: 4px; }}"


STYLESHEET = ""
_load(initial_theme())
