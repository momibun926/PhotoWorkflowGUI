"""アプリの起動処理。QApplication を作り、メインウィンドウを表示する。"""

import argparse
import logging
import sys
from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtWidgets import QApplication

from photoworkflow_gui import __version__
from photoworkflow_gui.core.app_paths import is_frozen
from photoworkflow_gui.core.first_run import create_config_if_missing
from photoworkflow_gui.core.logging_config import DEFAULT_LOG_FILE, setup_logging

APP_NAME = "PhotoWorkflow"
#: アプリのアイコン（タイトルバーとタスクバー）。元の図は app_icon.svg
ICON_DIR = Path(__file__).resolve().parent / "resources"

logger = logging.getLogger(__name__)


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="PhotoWorkflow", description="写真整理ワークフロー（GUI 版）")
    parser.add_argument("--config", type=Path, help="config.json のパス（省略するとアプリのフォルダから探す）")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser.parse_known_args(list(argv))[0]


def app_icon():
    """アプリのアイコン。Windows 用の .ico（大きさ違いが入っている）があればそれを使う。"""
    from PySide6.QtGui import QIcon

    for name in ("app_icon.ico", "app_icon.png"):
        path = ICON_DIR / name
        if path.is_file():
            return QIcon(str(path))
    return QIcon()


def _set_windows_app_id() -> None:
    """Windows のタスクバーに Python ではなくこのアプリのアイコンを出すため、アプリの ID を決める。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PhotoWorkflow.GUI")
    except Exception:  # noqa: BLE001  アイコンの見た目だけなので、失敗しても続ける
        logger.debug("AppUserModelID を設定できませんでした", exc_info=True)


def _create_first_config() -> Optional[str]:
    """ZIP 版をはじめて起動したとき、config.json を作る。ログ欄に出す案内の文を返す（作らなければ None）。"""
    from PySide6.QtCore import QStandardPaths

    pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
    try:
        created = create_config_if_missing(Path(pictures) if pictures else Path.home() / "Pictures")
    except (OSError, ValueError) as e:
        logger.error("設定ファイルを作れませんでした: %s", e)
        return None
    if created is None:
        return None
    return ("はじめての起動なので、設定ファイルを作りました。各カードを開いて自分の写真のフォルダを選び、"
            "上の「名前を付けて保存…」で保存すると、次から選び直さずに使えます。")


def main(argv: Optional[Sequence[str]] = None) -> int:
    """GUI を起動し、ウィンドウが閉じられたら終了コードを返す。"""
    argv = list(argv) if argv is not None else sys.argv
    args = parse_args(argv[1:])

    # 画面のライブラリは、設定の読み込みより後に読み込む（--version だけのときに Qt を起動しないため）
    from photoworkflow_gui.ui import preferences, theme
    from photoworkflow_gui.ui.main_window import MainWindow
    from photoworkflow_gui.ui.runner import QtLogHandler

    # 地図（QtWebEngine）は QApplication を作る前に読み込んでおく必要がある
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401
    except ImportError:
        logger.warning("QtWebEngine を読み込めません（手動GPS付与の地図が使えません）")

    _set_windows_app_id()
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())
    # 配色: 環境変数 PHOTOWORKFLOW_THEME → メニューで選んで覚えた配色 → classic
    theme.set_theme(theme.initial_theme(preferences.saved_theme()))
    theme.apply(app)

    window = MainWindow(config_path=args.config, load_config=False)
    # 詳細（INFO 以上）は photo_organizer.log に、WARNING 以上はログ欄にも出す（CUI 版と同じ方針）
    setup_logging(DEFAULT_LOG_FILE, console_handler=QtLogHandler(window.sink))
    logger.info("PhotoWorkflow GUI v%s を起動", __version__)
    welcome = _create_first_config() if is_frozen() and args.config is None else None
    window.load_config(args.config)
    if welcome:
        window.log_panel.add(welcome)
    window.show()
    return app.exec()
