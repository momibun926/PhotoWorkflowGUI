"""逆ジオコーディング（緯度経度 → おおよその地名）。ネットワークには接続しない。"""

import json
from unittest import mock

import pytest

from photoworkflow_gui.core import reverse_geocoder
from photoworkflow_gui.core.reverse_geocoder import ReverseGeocoder, format_place, parse_nominatim

# Nominatim の実際の応答（accept-language=en, zoom=10）から必要な部分を抜き出したもの
CHOSHI = {"name": "Choshi", "display_name": "Choshi, Chiba Prefecture, Japan",
          "address": {"city": "Choshi", "province": "Chiba Prefecture", "country": "Japan", "country_code": "jp"}}
SHIBUYA = {"name": "Shibuya", "display_name": "Shibuya, Tokyo, Japan",
           "address": {"city": "Shibuya", "country": "Japan", "country_code": "jp"}}
KARUIZAWA = {"name": "Karuizawa", "display_name": "Karuizawa, Kitasaku County, Nagano Prefecture, Japan",
             "address": {"town": "Karuizawa", "county": "Kitasaku County", "province": "Nagano Prefecture",
                         "country": "Japan"}}


@pytest.mark.parametrize("data, expected", [
    (CHOSHI, "Chiba, Choshi"),
    (SHIBUYA, "Tokyo, Shibuya"),        # 東京は province が無いので表示名から
    (KARUIZAWA, "Nagano, Karuizawa"),   # 町は town
])
def test_parse_nominatim(data, expected):
    assert format_place("{prefecture}, {city}", parse_nominatim(data)) == expected


def test_parse_nominatim_no_place():
    assert parse_nominatim({"error": "Unable to geocode"}) == {}


def test_format_place_drops_empty_parts():
    assert format_place("{prefecture}, {city}", {"prefecture": "Tokyo", "city": ""}) == "Tokyo"
    assert format_place("{city}", {"city": "Choshi"}) == "Choshi"


class _Resp:
    def __init__(self, data):
        self._data = json.dumps(data).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_lookup_uses_cache_file(tmp_path, monkeypatch):
    monkeypatch.setattr(reverse_geocoder, "MIN_INTERVAL", 0)
    cache = tmp_path / "cache.json"
    with mock.patch("urllib.request.urlopen", return_value=_Resp(CHOSHI)) as urlopen:
        g = ReverseGeocoder(cache_file=cache)
        assert g.lookup(35.7347, 140.8267) == "Chiba, Choshi"
        # 近く（100m 以内）は問い合わせない
        assert g.lookup(35.73471, 140.82672) == "Chiba, Choshi"
        assert urlopen.call_count == 1
        request = urlopen.call_args[0][0]
        assert "PhotoWorkflowGUI" in request.get_header("User-agent")
    # 次に起動したときはファイルから読む
    with mock.patch("urllib.request.urlopen", side_effect=AssertionError("問い合わせないはず")):
        assert ReverseGeocoder(cache_file=cache).lookup(35.7347, 140.8267) == "Chiba, Choshi"


def test_lookup_offline_returns_empty_and_stops_asking(tmp_path, monkeypatch):
    import urllib.error

    monkeypatch.setattr(reverse_geocoder, "MIN_INTERVAL", 0)
    with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")) as urlopen:
        g = ReverseGeocoder(cache_file=tmp_path / "c.json")
        assert g.lookup(35.0, 139.0) == ""
        assert g.lookup(36.0, 140.0) == ""
        assert urlopen.call_count == 1


def test_lookup_without_gps():
    with mock.patch("urllib.request.urlopen", side_effect=AssertionError):
        assert ReverseGeocoder().lookup(None, None) == ""
