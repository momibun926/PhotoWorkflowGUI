"""はじめて起動したときに config.json を作る（ZIP 版だけ）。

ソースから使うときは、利用者が config.example.json をコピーして書き換える。
ZIP 版では JSON を手で書かなくても始められるように、雛形から作ってアプリのデータフォルダに置く。
"""

import json
import logging
from pathlib import Path
from typing import Optional

from .app_paths import APP_DIR, DATA_DIR

logger = logging.getLogger(__name__)

CONFIG_NAME = "config.json"
EXAMPLE_NAME = "config.example.json"
#: ZIP 版に同梱した ExifTool（アプリのフォルダからの相対パス。アプリのフォルダを移しても動くように）
BUNDLED_EXIFTOOL = "exiftool/exiftool.exe"


def create_config_if_missing(pictures: Path, app_dir: Path = APP_DIR, data_dir: Path = DATA_DIR) -> Optional[Path]:
    """config.json がどこにも無ければ、雛形から data_dir に作ってパスを返す。すでにあれば何もせず None。

    写真のフォルダは「ピクチャ」（pictures）の PhotoWorkflow の下にする。フォルダ自体は作らない
    （多くの人は画面で自分のフォルダを選ぶため）。

    Raises:
        OSError, ValueError: 雛形を読めない・書き込めない場合
    """
    target = data_dir / CONFIG_NAME
    if target.exists() or (app_dir / CONFIG_NAME).exists():
        return None

    data = json.loads((app_dir / EXAMPLE_NAME).read_text(encoding="utf-8"))
    data["_comment"] = "はじめて起動したときに作られた設定。Windows のパスは \\\\ と2つ重ねて書く。"
    root = pictures / "PhotoWorkflow"
    data["directories"].update(
        base=str(root / "RAW"), from_camera=str(root / "from_camera"), to_note=str(root / "to_note"))
    data["copy_targets"] = []
    data["external_tools"]["exiftool"] = BUNDLED_EXIFTOOL
    data["external_tools"]["_comment_exiftool"] = (
        "exiftool の実行ファイル。相対パスはアプリのフォルダ基準（同梱のもの）。別のものを使うならフルパスで書く")
    data["gpx_import"]["source_dir"] = ""

    data_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    logger.info("設定ファイルを作成: %s", target)
    return target
