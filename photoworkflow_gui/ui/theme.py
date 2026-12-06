"""画面の色と共通のスタイル。画面レイアウト「写真整理ワークフロー 画面レイアウト」の配色に合わせる。

灰色の地に白いカード、操作の色は青。状態は 完了=緑・要確認=黄・未実行=灰・失敗=赤 のバッジで出す。
"""

from PySide6.QtGui import QColor

INK = QColor("#111827")
MUTE = QColor("#4b5563")
SUBTLE = QColor("#6b7280")
LINE = QColor("#dde1e6")
FIELD_LINE = QColor("#c7ccd4")
BG = QColor("#eef0f3")
PAGE = QColor("#f7f8fa")
CARD = QColor("#ffffff")
SIDE = QColor("#fafbfc")
BLUE = QColor("#1d4ed8")
BLUE_DARK = QColor("#1e3a8a")
BLUE_SOFT = QColor("#eff4ff")
RED = QColor("#b91c1c")
CHANGED_BG = QColor("#fffbeb")
CHANGED_LINE = QColor("#d97706")
LOG_BG = QColor("#111827")
LOG_TEXT = QColor("#e5e7eb")
LOG_WARN = QColor("#fcd34d")
LOG_ERROR = QColor("#fca5a5")

#: 状態バッジ（文字色, 背景色）
BADGES = {
    "idle": ("#374151", "#e5e7eb"),
    "running": ("#1e3a8a", "#dbeafe"),
    "done": ("#166534", "#dcfce7"),
    "attention": ("#92400e", "#fef3c7"),
    "failed": ("#991b1b", "#fee2e2"),
}
#: 状態ごとのバーの色
BAR_COLORS = {"idle": BLUE.name(), "running": BLUE.name(), "done": "#16a34a",
              "attention": "#16a34a", "failed": "#dc2626"}

FONT_FAMILY = '"Yu Gothic UI", "Meiryo UI", "Noto Sans JP", sans-serif'

STYLESHEET = f"""
QWidget {{
    color: {INK.name()};
    font-family: {FONT_FAMILY};
    font-size: 13px;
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
    color: #92400e;
    background: #fef3c7;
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
QFrame#stepCard[next="true"] {{
    border: 2px solid {BLUE.name()};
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
    color: #92400e;
    background: #fef3c7;
    font-size: 11px;
    font-weight: 700;
    padding: 1px 8px;
    border-radius: 9px;
}}
QLabel#stepNumber {{
    font-family: Inter, "Segoe UI", sans-serif;
    font-size: 20px;
    font-weight: 700;
    color: #9ca3af;
}}
QFrame#stepCard[next="true"] QLabel#stepNumber {{
    color: {BLUE.name()};
}}
QPushButton#stepTitle {{
    font-size: 15px;
    font-weight: 700;
    border: none;
    background: transparent;
    text-align: left;
    padding: 0;
}}
QLabel.fieldLabel, QLabel.sideLabel {{
    color: {MUTE.name()};
}}
QLabel.hint {{
    color: {SUBTLE.name()};
    font-size: 12px;
}}
QLabel.changedNote {{
    color: #92400e;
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
    border-top: 1px dashed #e3e6ea;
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
    color: #9ca3af;
}}
QPushButton {{
    min-height: 32px;
    padding: 0 12px;
    border: 1px solid {FIELD_LINE.name()};
    border-radius: 6px;
    background: {CARD.name()};
}}
QPushButton:hover {{
    border-color: {BLUE.name()};
}}
QPushButton:disabled {{
    color: #9ca3af;
    border-color: #e3e6ea;
}}
QPushButton#primaryButton {{
    background: {BLUE.name()};
    border-color: {BLUE.name()};
    color: #ffffff;
}}
QPushButton#primaryButton:disabled {{
    background: #e5e7eb;
    border-color: #e5e7eb;
    color: #9ca3af;
}}
QPushButton#runButton {{
    min-height: 34px;
    border: none;
    border-radius: 8px;
    background: {BLUE.name()};
    color: #ffffff;
    font-size: 14px;
    font-weight: 700;
}}
QPushButton#runButton:hover {{
    background: {BLUE_DARK.name()};
}}
QPushButton#runButton[ghost="true"] {{
    background: {CARD.name()};
    color: {BLUE.name()};
    border: 1.5px solid {BLUE.name()};
}}
QPushButton#runButton:disabled {{
    background: #e5e7eb;
    color: #9ca3af;
    border: none;
}}
QPushButton#linkButton {{
    border: none;
    background: transparent;
    color: {BLUE.name()};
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
    border: 1.5px solid {BLUE.name()};
    background: {BLUE_SOFT.name()};
    font-weight: 700;
}}
QProgressBar {{
    border: none;
    border-radius: 4px;
    background: #e3e6ea;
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
    background: #1f2937;
    color: {LOG_TEXT.name()};
    border-color: #374151;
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
    background: {BLUE_SOFT.name()};
    border: 2px solid {BLUE.name()};
    color: {INK.name()};
}}
QLabel#coordLabel {{
    font-family: Consolas, monospace;
    font-size: 15px;
    font-weight: 700;
}}
"""


def bar_style(state: str) -> str:
    """状態ごとのバーの色（QProgressBar に個別に設定する）。"""
    return f"QProgressBar::chunk {{ background: {BAR_COLORS.get(state, BLUE.name())}; border-radius: 4px; }}"
