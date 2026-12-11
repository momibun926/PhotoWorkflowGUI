"""コマンドライン（python -m photoworkflow_gui run / steps）。画面なしで、画面と同じ設定・処理を使う。"""

import io
import json
import subprocess
import sys

from conftest import ROOT, requires_exiftool, write_jpeg

from photoworkflow_gui.application import cli
from photoworkflow_gui.application.session import AppSession


def _config(tmp_path, **extra):
    data = {
        "directories": {
            "base": str(tmp_path / "base"),
            "from_camera": str(tmp_path / "from_camera"),
            "to_note": str(tmp_path / "to_note"),
        },
        "external_tools": {"exiftool": "exiftool", "flame_config": "standard.yaml"},
        "copy_targets": [{"name": "to_amazon", "path": str(tmp_path / "to_amazon")}],
    }
    data.update(extra)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def _main(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(argv), stdout=out, stderr=err, log_to_file=False)
    return code, out.getvalue(), err.getvalue()


def test_wants_cli():
    assert cli.wants_cli(["run", "frame"])
    assert cli.wants_cli(["steps"])
    assert not cli.wants_cli([])
    assert not cli.wants_cli(["--config", "x.json"])


def test_steps_json_lists_fields(tmp_path):
    code, out, _ = _main("steps", "--json", "--config", str(_config(tmp_path)))
    assert code == cli.EXIT_OK
    steps = {s["step"]: s for s in json.loads(out)}
    assert list(steps) == ["gpx_import", "gps_tag", "manual_gps", "copy", "exif_export", "frame"]
    assert steps["manual_gps"]["runs_on_screen"]
    copy_keys = [f["key"] for f in steps["copy"]["fields"]]
    assert "copy_targets.0.path" in copy_keys   # 設定のコピー先の欄も出る
    frame = {f["key"]: f for f in steps["frame"]["fields"]}
    assert "standard.yaml" in frame["external_tools.flame_config"]["options"]


def test_steps_text():
    code, out, _ = _main("steps")
    assert code == cli.EXIT_OK
    assert "frame" in out and "external_tools.flame_config" in out


def test_config_errors_exit_3(tmp_path):
    code, _, err = _main("run", "frame", "--config", str(tmp_path / "nothing.json"))
    assert code == cli.EXIT_CONFIG and "[エラー]" in err
    path = _config(tmp_path)
    assert _main("run", "nothing", "--config", str(path))[0] == cli.EXIT_CONFIG
    code, _, err = _main("run", "frame", "--config", str(path), "--set", "frame.nothing=1")
    assert code == cli.EXIT_CONFIG and "知らないキー" in err
    code, _, err = _main("run", "frame", "--config", str(path), "--preset", "ない設定")
    assert code == cli.EXIT_CONFIG and "ない設定" in err


def test_parse_value():
    assert cli.parse_value("false") is False
    assert cli.parse_value("TRUE") is True
    assert cli.parse_value("D:\\note") == "D:\\note"


def test_manual_gps_cannot_run(tmp_path):
    (tmp_path / "from_camera").mkdir()
    code, out, _ = _main("run", "manual_gps", "--config", str(_config(tmp_path)), "--json")
    assert code == cli.EXIT_FAILED
    assert json.loads(out)["steps"][0]["status"] == "failed"


def test_run_copy_with_set_and_json(tmp_path):
    src = tmp_path / "from_camera"
    src.mkdir()
    write_jpeg(src / "a.jpg")
    code, out, err = _main("run", "copy", "--config", str(_config(tmp_path)),
                           "--set", "copy.trash_sources=false", "--json")
    assert code == cli.EXIT_OK, err
    report = json.loads(out)
    assert report["exit_code"] == 0
    step = report["steps"][0]
    assert step["status"] == "done"
    assert step["result"]["type"] == "CopyResult"
    assert step["result"]["jpeg_copied"] == 1
    assert step["result"]["trash_sources"] is False
    assert (tmp_path / "to_note" / "a.jpg").exists()
    assert (src / "a.jpg").exists()   # 残っている
    assert "写真整理・コピー" in err  # 途中の表示は標準エラー出力へ


def test_run_uses_preset_values(tmp_path):
    path = _config(tmp_path)
    src, other = tmp_path / "from_camera", tmp_path / "other_note"
    src.mkdir()
    write_jpeg(src / "a.jpg")
    session = AppSession()
    assert session.load_config(path)
    session.save_preset_as({"copy": {"directories.to_note": str(other), "copy.trash_sources": False}}, "ブログ用")

    code, out, err = _main("run", "copy", "--config", str(path), "--preset", "ブログ用", "--json")
    assert code == cli.EXIT_OK, err
    assert json.loads(out)["preset"] == "ブログ用"
    assert (other / "a.jpg").exists()
    assert (src / "a.jpg").exists()


def test_run_all_skips_screen_and_disabled_steps(tmp_path):
    path = _config(tmp_path, steps={"gpx_import": False, "gps_tag": False, "exif_export": False, "frame": False})
    (tmp_path / "from_camera").mkdir()
    code, out, err = _main("run", "all", "--config", str(path), "--json")
    statuses = {s["step"]: s["status"] for s in json.loads(out)["steps"]}
    assert statuses == {"gpx_import": "skipped", "gps_tag": "skipped", "manual_gps": "skipped",
                        "copy": "done", "exif_export": "skipped", "frame": "skipped"}, err
    assert code == cli.EXIT_OK


def test_exit_code_order():
    reports = [cli.StepReport("copy", cli.DONE), cli.StepReport("frame", cli.ATTENTION)]
    assert cli.exit_code(reports) == cli.EXIT_ATTENTION
    assert cli.exit_code(reports + [cli.StepReport("gps_tag", cli.FAILED)]) == cli.EXIT_FAILED
    assert cli.exit_code([]) == cli.EXIT_OK


@requires_exiftool
def test_module_runs_frame_without_qt(tmp_path):
    """python -m photoworkflow_gui run frame は Qt を読み込まずに動く。"""
    note = tmp_path / "to_note"
    note.mkdir()
    write_jpeg(note / "x.jpg", Model="NIKON Z 6_3")
    code = (
        "import runpy, sys\n"
        f"sys.argv = ['photoworkflow_gui', 'run', 'frame', '--config', {str(_config(tmp_path))!r}, '--json']\n"
        "try:\n"
        "    runpy.run_module('photoworkflow_gui', run_name='__main__')\n"
        "except SystemExit as e:\n"
        "    print('EXIT', e.code, file=sys.stderr)\n"
        "    print('QT', sorted(m for m in sys.modules if m.startswith('PySide6')), file=sys.stderr)\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert "EXIT 0" in out.stderr, out.stderr
    assert "QT []" in out.stderr
    report = json.loads(out.stdout)
    assert report["steps"][0]["result"]["created"] == 1
    assert list((note).glob("processed_photos_*/*.jpg"))


def test_steps_json_lists_font_field(tmp_path):
    code, out, _ = _main("steps", "--json", "--config", str(_config(tmp_path)))
    assert code == cli.EXIT_OK
    frame = next(s for s in json.loads(out) if s["step"] == "frame")
    fonts = next(f for f in frame["fields"] if f["key"] == "frame.font")
    assert "Rubik" in fonts["options"]


@requires_exiftool
def test_run_frame_with_font(tmp_path):
    from PIL import Image

    note = tmp_path / "to_note"
    note.mkdir()
    write_jpeg(note / "x.jpg", Model="NIKON Z 6_3")
    outputs = {}
    for font in ("", "Sofia Sans"):       # standard.yaml は Rubik
        code, _, err = _main("run", "frame", "--config", str(_config(tmp_path)), "--set", f"frame.font={font}",
                             "--set", "frame.overwrite_existing=true")
        assert code == cli.EXIT_OK, err
        made = next(note.glob("processed_photos_*/*.jpg"))
        with Image.open(made) as img:
            outputs[font] = img.tobytes()
    assert outputs[""] != outputs["Sofia Sans"]   # 文字のフォントが変わる
