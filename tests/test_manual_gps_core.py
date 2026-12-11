"""手動GPS情報付与の処理（core/manual_gps）。画面なしで呼べる。"""

from unittest import mock

from conftest import requires_exiftool, write_jpeg
from photoworkflow_gui.core import manual_gps
from photoworkflow_gui.core.events import ManualGpsResult
from photoworkflow_gui.core.exiftool_client import ExifToolClient


def test_list_photos_only_targets(tmp_path):
    for name in ["b.JPG", "a.nef", "c.txt", "d.gpx"]:
        (tmp_path / name).write_bytes(b"")
    assert manual_gps.list_photos(tmp_path) == ["a.nef", "b.JPG"]


def test_to_gps_info():
    assert manual_gps.to_gps_info(None)["state"] == manual_gps.GPS_UNKNOWN
    assert manual_gps.to_gps_info({"lat": None, "lng": None})["state"] == manual_gps.GPS_NO
    assert manual_gps.to_gps_info({"lat": 35.0, "lng": 139.0}) == {"state": "yes", "lat": 35.0, "lng": 139.0}


def test_format_technical_terms():
    assert manual_gps.format_technical_terms("NIKON Z50_2") == "NIKON Z50II"
    assert manual_gps.format_technical_terms("") == ""


def test_write_gps_reports_each_file_and_result(tmp_path):
    calls = []
    with mock.patch.object(ExifToolClient, "write_gps", side_effect=[True, False, True]):
        result = manual_gps.write_gps(["a.jpg", "b.jpg", "c.jpg"], 35.0, 139.0,
                                      on_file=lambda *args: calls.append(args))
    assert result == ManualGpsResult(written=2, failed=1, lat=35.0, lng=139.0)
    assert result.attention
    assert calls == [(1, 3, "a.jpg", True), (2, 3, "b.jpg", False), (3, 3, "c.jpg", True)]


@requires_exiftool
def test_scan_and_write_with_exiftool(tmp_path, make_config):
    config = make_config()
    write_jpeg(tmp_path / "a.jpg")
    write_jpeg(tmp_path / "b.jpg", GPSLatitude="35.0", GPSLatitudeRef="N", GPSLongitude="139.0", GPSLongitudeRef="E")
    scanner = manual_gps.GpsScanner(tmp_path, config)
    assert scanner.photo("a.jpg").state == manual_gps.GPS_NO
    b = scanner.photo("b.jpg")
    assert b.state == manual_gps.GPS_YES and b.coords == (35.0, 139.0)

    result = manual_gps.write_gps([str(tmp_path / "a.jpg")], 36.5, 140.25, config)
    assert result.written == 1 and not result.attention
    assert manual_gps.GpsScanner(tmp_path, config).photo("a.jpg").coords == (36.5, 140.25)
    assert ("Model" not in dict(manual_gps.exif_rows(tmp_path / "a.jpg", config)))  # 書いていないタグは出ない
