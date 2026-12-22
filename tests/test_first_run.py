"""ZIP 版（exe）のための、フォルダの場所と、はじめて起動したときの設定ファイル。"""

import json
import sys
from pathlib import Path

from conftest import ROOT

from photoworkflow_gui.core import app_paths, config_manager
from photoworkflow_gui.core.config_manager import ConfigManager
from photoworkflow_gui.core.first_run import BUNDLED_EXIFTOOL, create_config_if_missing


def _app(tmp_path: Path) -> Path:
    app = tmp_path / "app"
    (app / "exiftool").mkdir(parents=True)
    (app / "exiftool" / "exiftool.exe").write_bytes(b"")
    (app / "config.example.json").write_bytes((ROOT / "config.example.json").read_bytes())
    return app


def test_dirs_from_source():
    assert app_paths.find_app_dir() == ROOT
    assert app_paths.find_data_dir() == ROOT


def test_dirs_when_frozen(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "PhotoWorkflow.exe"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert app_paths.find_app_dir() == tmp_path.resolve()
    assert app_paths.find_data_dir() == tmp_path / "Roaming" / "PhotoWorkflow"


def test_creates_config_that_loads_and_uses_bundled_exiftool(tmp_path, monkeypatch):
    app, data, pictures = _app(tmp_path), tmp_path / "data", tmp_path / "ピクチャ"
    monkeypatch.setattr(config_manager, "APP_DIR", app)
    monkeypatch.setattr(config_manager, "DATA_DIR", data)

    path = create_config_if_missing(pictures, app, data)

    assert path == data / "config.json"
    config = ConfigManager()  # 場所を指定しなくても見つかる
    assert config.config_path == path
    assert config.get_directory("from_camera") == pictures / "PhotoWorkflow" / "from_camera"
    assert config.get_copy_targets() == []
    assert config.get_tool_path("exiftool") == app / BUNDLED_EXIFTOOL
    assert not pictures.exists()


def test_keeps_existing_config(tmp_path):
    app, data = _app(tmp_path), tmp_path / "data"
    data.mkdir()
    (data / "config.json").write_text("{}", encoding="utf-8")
    assert create_config_if_missing(tmp_path, app, data) is None
    assert (data / "config.json").read_text(encoding="utf-8") == "{}"


def test_does_not_shadow_config_next_to_the_app(tmp_path):
    app, data = _app(tmp_path), tmp_path / "data"
    (app / "config.json").write_text("{}", encoding="utf-8")
    assert create_config_if_missing(tmp_path, app, data) is None
    assert not data.exists()


def test_bare_exiftool_name_is_left_to_path_lookup(tmp_path, monkeypatch, make_config):
    """アプリのフォルダに exiftool という「フォルダ」があっても、"exiftool" は PATH から探す名前のまま。"""
    monkeypatch.setattr(config_manager, "APP_DIR", _app(tmp_path))
    config = make_config(external_tools={"exiftool": "exiftool", "flame_config": "standard.yaml"})
    assert json.loads(config.config_path.read_text(encoding="utf-8"))["external_tools"]["exiftool"] == "exiftool"
    assert config.get_tool_path("exiftool") == Path("exiftool")
