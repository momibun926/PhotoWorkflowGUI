"""アプリのフォルダと、利用者ごとのファイルを置くフォルダの場所。

ソースから動かすときと、PyInstaller で作った exe（ZIP 版）とで場所が変わるため、ここで1度だけ決める。

  - APP_DIR: アプリのフォルダ。frames/・fonts/・logos/ がある。
    ソースなら main.py のある場所、ZIP 版なら PhotoWorkflow.exe のある場所
  - DATA_DIR: アプリが作るファイル（config.json・ログなど）の置き場所。
    ソースなら APP_DIR と同じ、ZIP 版なら %APPDATA%\\PhotoWorkflow
    （新しい版のフォルダに入れ替えても、設定が残るように）
"""

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    """PyInstaller で作った exe として動いているか。"""
    return bool(getattr(sys, "frozen", False))


def find_app_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def find_data_dir() -> Path:
    if not is_frozen():
        return find_app_dir()
    appdata = os.environ.get("APPDATA")
    return (Path(appdata) if appdata else Path.home() / "AppData" / "Roaming") / "PhotoWorkflow"


APP_DIR: Path = find_app_dir()
DATA_DIR: Path = find_data_dir()
