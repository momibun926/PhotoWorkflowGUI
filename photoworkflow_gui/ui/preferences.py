"""画面の好み（メニューで選んだ配色など）を覚えておく。

config.json や保存した設定とは別に、利用者ごとの設定ファイル（INI 形式）に書く。
Windows では %APPDATA%\\PhotoWorkflow\\PhotoWorkflowGUI.ini。
"""

from typing import Optional

from PySide6.QtCore import QSettings

ORGANIZATION = "PhotoWorkflow"
APPLICATION = "PhotoWorkflowGUI"
THEME_KEY = "view/theme"


def settings() -> QSettings:
    return QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, ORGANIZATION, APPLICATION)


def saved_theme() -> Optional[str]:
    """メニューで選んで覚えた配色の名前。まだ選んでいなければ None。"""
    value = settings().value(THEME_KEY)
    return str(value) if value else None


def save_theme(name: str) -> None:
    store = settings()
    store.setValue(THEME_KEY, name)
    store.sync()
