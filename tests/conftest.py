"""テスト共通の準備（CUI 版の tests/conftest.py をもとにしている）。

exiftool を使うテストには @requires_exiftool を付ける。exiftool が見つからない環境では自動でスキップする。
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

# 画面を出さずに Qt を動かす
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# テスト環境（コンテナなど）でも地図（QtWebEngine）を作れるように
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
import PySide6.QtWebEngineWidgets  # noqa: E402,F401  QApplication を作る前に読み込む必要がある

ROOT = Path(__file__).resolve().parent.parent
FRAMES = ROOT / "frames"  # 同梱のフレーム（利用者が好みで変えてよい）
FIXTURES = ROOT / "tests" / "fixtures"  # テスト用に固定したフレーム
sys.path.insert(0, str(ROOT))

EXIFTOOL = shutil.which("exiftool") or shutil.which("exiftool.exe")


@pytest.fixture(autouse=True)
def _isolated_preferences(tmp_path_factory):
    """画面の好み（配色など）は、テストごとの一時フォルダに書く（利用者の設定を変えないように）。"""
    from PySide6.QtCore import QSettings

    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path_factory.mktemp("prefs")))
    yield


@pytest.fixture(autouse=True)
def _restore_theme():
    """配色を切り替えたテストのあとで、元の配色に戻す。"""
    from photoworkflow_gui.ui import theme

    before = theme.THEME_NAME
    yield
    if theme.THEME_NAME != before:
        theme.set_theme(before)
requires_exiftool = pytest.mark.skipif(EXIFTOOL is None, reason="exiftool が見つからない")


@pytest.fixture
def make_config(tmp_path):
    """tmp_path に config.json を作って ConfigManager を返す。extra でキーを追加・上書きできる。"""
    from photoworkflow_gui.core.config_manager import ConfigManager

    def _make(**extra):
        data = {
            "directories": {
                "base": str(tmp_path / "base"),
                "from_camera": str(tmp_path / "from_camera"),
                "to_note": str(tmp_path / "to_note"),
            },
            "external_tools": {"exiftool": EXIFTOOL or "exiftool", "flame_config": str(FIXTURES / "standard.yaml")},
        }
        data.update(extra)
        path = tmp_path / "config.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return ConfigManager(path)

    return _make


def write_jpeg(path: Path, size=(600, 400), color=(30, 90, 160), mode="RGB", icc_profile=None, **exif):
    """JPEG を作る。exif にタグを渡すと exiftool で書き込む（例: Model="NIKON Z 6_3"）。"""
    from PIL import Image

    img = Image.new(mode, size, color if mode == "RGB" else 128)
    options = {"icc_profile": icc_profile} if icc_profile else {}
    img.save(path, "JPEG", **options)
    if exif:
        # 引数はファイル（-@）で渡す。Windows の exiftool はコマンドラインの日本語のファイル名を読めないため
        args = ["-q", "-overwrite_original"] + [f"-{k}={v}" for k, v in exif.items()] + [str(path)]
        # （引数ファイル自体は、名前に日本語を含まない一時フォルダに置く）
        fd, argfile = tempfile.mkstemp(suffix=".args")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(args) + "\n")
        try:
            subprocess.run([EXIFTOOL, "-charset", "filename=utf8", "-@", argfile], check=True)
        finally:
            os.remove(argfile)
    return path


@pytest.fixture
def sample_meta():
    from photoworkflow_gui.core.exif_utils import PhotoMetadata

    return PhotoMetadata(
        camera="Z 6III", lens="Z 24-70mm f/4 S", focal_length="35", iso="200", f_number="4.0",
        shutter="1/250", exposure_bias="+0.3", exposure_mode="A", picture_control="Standard",
        white_balance="Auto", color_temperature="(5500K)",
    )
