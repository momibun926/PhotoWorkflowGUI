"""NX Studio の編集ファイル（.nksc）から、現像の露出補正を読んでフレームに出す。"""

from html import escape
from pathlib import Path

import pytest
from conftest import requires_exiftool, write_jpeg

from photoworkflow_gui.core.exif_utils import PhotoMetadata
from photoworkflow_gui.core.frame_processor import ImageProcessor
from photoworkflow_gui.core.nx_studio import ExposureGainFinder, is_exported_by_nx_studio, read_exposure_gain

TAKEN = "2026:12:22 07:13:32"


def _write_nksc(path: Path, gain="1", active="true", apply_gain="true") -> Path:
    edits = (f'<userData><filter id="nikon::Brightness"><active>true</active></filter>'
             f'<filter id="nikon::ExposureSettings"><active>{active}</active><parameters>'
             f'<ApplyGain>{apply_gain}</ApplyGain><Gain>{gain}</Gain></parameters></filter></userData>')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description xmlns:nine="http://ns.nikon.com/nine/1.0/">'
        f'<nine:NineEdits>{escape(edits)}</nine:NineEdits></rdf:Description></rdf:RDF></x:xmpmeta>', encoding="utf-8")
    return path


@pytest.mark.parametrize("options, expected", [
    ({"gain": "1"}, 1.0),
    ({"gain": "-0.67"}, -0.67),
    ({"gain": "0"}, 0.0),
    ({"active": "false"}, 0.0),
    ({"apply_gain": "false"}, 0.0),
    ({"gain": "100"}, None),   # EV とは考えられない値
    ({"gain": "nan"}, None),
    ({"gain": "abc"}, None),
])
def test_read_exposure_gain(tmp_path, options, expected):
    assert read_exposure_gain(_write_nksc(tmp_path / "a.NEF.nksc", **options)) == expected


def test_read_exposure_gain_broken_file(tmp_path):
    path = tmp_path / "a.NEF.nksc"
    path.write_text("<broken", encoding="utf-8")
    assert read_exposure_gain(path) is None


@pytest.mark.parametrize("software, expected", [("NX Studio 1.10 W", True), ("Ver.01.11", False), ("", False)])
def test_is_exported_by_nx_studio(software, expected):
    assert is_exported_by_nx_studio(software) is expected


def test_find_prefers_the_name_as_is(tmp_path):
    """元の名前が _数字 で終わっていても、そのままの名前を優先する。"""
    params = tmp_path / "2026" / "12" / "20261222" / "NKSC_PARAM"
    short = _write_nksc(params / "TRIP.NEF.nksc")
    numbered = _write_nksc(params / "TRIP_01.NEF.nksc")
    _write_nksc(params / "OTHER.JPG.nksc")  # RAW の編集ではないもの
    finder = ExposureGainFinder(tmp_path)
    assert finder.find(Path("TRIP_01.JPG"), TAKEN) == numbered
    assert finder.find(Path("trip_01_01.jpg"), TAKEN) == numbered
    assert finder.find(Path("TRIP_02.JPG"), TAKEN) == short
    assert finder.find(Path("OTHER.JPG"), TAKEN) is None


def test_find_folders(tmp_path):
    renamed = _write_nksc(tmp_path / "2026" / "12" / "旅行" / "A.NEF.nksc")
    unknown = _write_nksc(tmp_path / "unknown" / "B.NEF.nksc")
    _write_nksc(tmp_path / "2025" / "12" / "20251222" / "C.NEF.nksc")
    finder = ExposureGainFinder(tmp_path)
    assert finder.find(Path("A.JPG"), TAKEN) == renamed
    assert finder.find(Path("B.JPG"), "") == unknown
    assert finder.find(Path("C.JPG"), TAKEN) is None  # 別の年の同じ名前とは取り違えない


def test_find_ignores_ambiguous(tmp_path):
    day = tmp_path / "2026" / "12" / "20261222"
    _write_nksc(day / "x" / "A.NEF.nksc", gain="1")
    _write_nksc(day / "y" / "A.NEF.nksc", gain="2")
    assert ExposureGainFinder(tmp_path).gain(Path("A.JPG"), TAKEN) == 0.0


def _frame(tmp_path) -> Path:
    path = tmp_path / "f.yaml"
    path.write_text(
        'version: 2\nname: t\nbackground: "#FFFFFF"\nfonts: {r: {family: Sofia Sans, weight: 300}}\ncolors: {m: "#000000"}\n'
        'margins: {top: 0.1, bottom: 0.1, left: 0.1, right: 0.1}\nblocks:\n  - area: bottom\n    anchor: start\n'
        '    items: [{text: "{exposure_bias_text}", font: r, size: 0.02, color: m}]\n'
        'output: {dir: out, prefix: F_, quality: 90}\n', encoding="utf-8")
    return path


@pytest.mark.parametrize("bias, gain, software, text", [
    ("0.0", "1", "NX Studio 1.10 W", "0.0EV (+1.0EV)"),
    ("+0.3", "1", "NX Studio 1.10 W", "+0.3EV (+1.3EV)"),
    ("+1.0", "-1", "NX Studio 1.10 W", "+1.0EV (0.0EV)"),
    ("+0.3", "0", "NX Studio 1.10 W", "+0.3EV"),
    ("0.0", "1", "Ver.01.11", "0.0EV"),  # カメラが作った JPEG には、同じ名前の .nksc があっても付けない
])
def test_exposure_bias_text(tmp_path, make_config, bias, gain, software, text):
    _write_nksc(tmp_path / "base" / "2026" / "12" / "20261222" / "NKSC_PARAM" / "A.NEF.nksc", gain=gain)
    processor = ImageProcessor(_frame(tmp_path), app_config=make_config())
    meta = PhotoMetadata(camera="C", lens="L", focal_length="35", iso="100", f_number="4", shutter="1/250",
                         exposure_bias=bias, exposure_mode="A", picture_control="-", white_balance="Auto",
                         color_temperature="", software=software, date_taken=TAKEN)
    meta = processor.with_exposure_total(Path("A.JPG"), meta)
    assert processor.template_values(meta)["exposure_bias_text"] == text


@requires_exiftool
def test_run_reads_nksc(tmp_path, make_config, monkeypatch):
    _write_nksc(tmp_path / "base" / "2026" / "12" / "20261222" / "NKSC_PARAM" / "A.NEF.nksc")
    note = tmp_path / "to_note"
    note.mkdir()
    write_jpeg(note / "A_01.jpg", Software="NX Studio 1.10 W", DateTimeOriginal=TAKEN, ExposureCompensation="0.3")
    processor = ImageProcessor(_frame(tmp_path), app_config=make_config())
    texts = []
    original = processor.template_values
    monkeypatch.setattr(processor, "template_values",
                        lambda meta: texts.append(original(meta)["exposure_bias_text"]) or original(meta))
    assert processor.run(note, workers=1) == 1
    assert texts[0] == "+0.3EV (+1.3EV)"
