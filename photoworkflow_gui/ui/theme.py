"""画面の色と共通のスタイル。画面設計（路線図）の配色に合わせる。

白地に黒、分かれ道と確認には信号の赤、補足はグレー。
"""

from PySide6.QtGui import QColor

INK = QColor("#111111")
MUTE = QColor("#5f6368")
LINE = QColor("#d9d9d9")
RED = QColor("#e4002b")
BG = QColor("#ffffff")
ZONE_FROM_CAMERA = QColor("#f3f3f3")
ZONE_TO_NOTE = QColor("#fdecef")

FONT_FAMILY = '"Yu Gothic UI", "Meiryo UI", "Noto Sans JP", sans-serif'

STYLESHEET = f"""
QMainWindow, QWidget#central, QWidget#stepPage, QScrollArea, QScrollArea > QWidget > QWidget {{
    background: {BG.name()};
}}
QWidget {{
    color: {INK.name()};
    font-family: {FONT_FAMILY};
}}
QWidget#topRule {{
    background: {INK.name()};
}}
QLabel.mute {{
    color: {MUTE.name()};
}}
QLabel#stepNumber {{
    font-size: 44px;
    font-weight: 800;
}}
QLabel#stepTitle {{
    font-size: 22px;
    font-weight: 700;
}}
QLabel#termLabel {{
    color: {MUTE.name()};
    font-size: 12px;
    font-weight: 700;
}}
QLabel#guiPlan {{
    border-style: solid;
    border-color: {INK.name()};
    border-width: 0px 0px 0px 3px;
    padding-left: 8px;
}}
QLabel#alert {{
    color: {RED.name()};
}}
QLabel#statusLabel[alert="true"], QLabel#notice {{
    color: {RED.name()};
}}
QLabel#countsLabel {{
    color: {MUTE.name()};
}}
QPushButton#runButton {{
    background: {INK.name()};
    color: {BG.name()};
    border: none;
    border-radius: 3px;
    padding: 8px 18px;
    font-weight: 700;
}}
QPushButton#runButton:hover {{
    background: {RED.name()};
}}
QPushButton#runButton:disabled {{
    background: {LINE.name()};
    color: {MUTE.name()};
}}
QProgressBar {{
    border: 1px solid {LINE.name()};
    border-radius: 2px;
    background: {BG.name()};
}}
QProgressBar::chunk {{
    background: {INK.name()};
}}
QLabel#coordLabel {{
    font-family: Consolas, monospace;
    font-size: 15px;
    font-weight: 700;
}}
QListWidget#thumbList {{
    background: {ZONE_FROM_CAMERA.name()};
    border: 1px solid {LINE.name()};
}}
QListWidget#thumbList::item:selected {{
    background: {ZONE_TO_NOTE.name()};
    border: 2px solid {RED.name()};
    color: {INK.name()};
}}
QPushButton {{
    border: 1px solid {INK.name()};
    border-radius: 3px;
    padding: 6px 12px;
    background: {BG.name()};
}}
QPushButton:disabled {{
    border-color: {LINE.name()};
    color: {MUTE.name()};
}}
QFrame#cardRule {{
    background: {INK.name()};
    max-height: 3px;
    min-height: 3px;
}}
QPlainTextEdit {{
    background: {BG.name()};
    border: 1px solid {LINE.name()};
    font-family: Consolas, "BIZ UDGothic", monospace;
}}
QDockWidget::title {{
    background: {BG.name()};
    border-top: 3px solid {INK.name()};
    padding: 6px 4px;
    font-weight: 700;
}}
QStatusBar {{
    background: {BG.name()};
    border-top: 1px solid {LINE.name()};
}}
"""
