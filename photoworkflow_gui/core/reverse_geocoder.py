"""逆ジオコーディング: 写真の緯度経度から、おおよその地名（例: "Chiba, Choshi"）を求める。

OpenStreetMap の Nominatim（https://nominatim.openstreetmap.org/）を使う。利用規約に合わせて
  - 1秒に1回までしか問い合わせない
  - アプリ名の User-Agent を付ける
  - 結果をファイルにキャッシュし、同じ場所（おおよそ 100m 四方）は2回目から問い合わせない
ようにしている。ネットワークにつながらない・地名が無い（海の上など）ときは "" を返し、
フレームでは地名の行と位置のアイコンを出さない。
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "PhotoWorkflowGUI/1.0 (+https://github.com/momibun926/photoworkflowgui)"
#: 問い合わせの最短間隔（秒）。Nominatim の利用規約は 1秒に1回まで
MIN_INTERVAL = 1.1
TIMEOUT = 10
#: キャッシュのキーにする緯度経度の小数点以下の桁数（3桁 ≒ 100m）
CACHE_DIGITS = 3
#: zoom=10 は市区町村の単位
DEFAULT_ZOOM = 10
DEFAULT_FORMAT = "{prefecture}, {city}"

#: 都道府県名から取り除く語（"Chiba Prefecture" → "Chiba"）
_PREFECTURE_SUFFIXES = (" Prefecture",)
#: 市区町村名に使う address の項目（先にあるものを優先）
_CITY_KEYS = ("city", "town", "village", "municipality", "city_district", "suburb", "county")


class ReverseGeocoder:
    """緯度経度 → 地名。結果は cache_file に保存し、次回以降も使う。"""

    def __init__(self, cache_file: Optional[Path] = None, language: str = "en",
                 fmt: str = DEFAULT_FORMAT, zoom: int = DEFAULT_ZOOM, enabled: bool = True) -> None:
        """cache_file: 調べた地名を覚えておくファイル（None なら覚えない）、language: 地名の言語、
        fmt: 地名の書き方、zoom: 地名の細かさ、enabled: False なら問い合わせない。
        """
        self.cache_file = Path(cache_file) if cache_file else None
        self.language = language or "en"
        self.fmt = fmt or DEFAULT_FORMAT
        self.zoom = int(zoom or DEFAULT_ZOOM)
        self.enabled = enabled
        self._cache: Dict[str, Dict[str, str]] = self._load_cache()
        self._last_request = 0.0
        self._lock = threading.Lock()
        # ネットワークにつながらないとわかったら、その後は問い合わせない（1枚ごとに待たないため）
        self._offline = False

    # ---- キャッシュ ----
    def _load_cache(self) -> Dict[str, Dict[str, str]]:
        """地名のキャッシュを読む。無い・壊れているときは空から始める。"""
        if not self.cache_file or not self.cache_file.is_file():
            return {}
        try:
            data = json.loads(self.cache_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError) as e:
            logger.warning("地名のキャッシュを読めません（作り直します）: %s", e)
            return {}

    def _save_cache(self) -> None:
        """地名のキャッシュを保存する。保存できなくても処理は続ける。"""
        if not self.cache_file:
            return
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            self.cache_file.write_text(json.dumps(self._cache, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as e:
            logger.warning("地名のキャッシュを保存できません: %s", e)

    def _key(self, lat: float, lon: float) -> str:
        return f"{self.language}:{self.zoom}:{lat:.{CACHE_DIGITS}f},{lon:.{CACHE_DIGITS}f}"

    # ---- 問い合わせ ----
    def lookup(self, lat: Optional[float], lon: Optional[float]) -> str:
        """地名の文字列（fmt で整形）。わからなければ ""。"""
        parts = self.lookup_parts(lat, lon)
        if not parts:
            return ""
        return format_place(self.fmt, parts)

    def lookup_parts(self, lat: Optional[float], lon: Optional[float]) -> Dict[str, str]:
        """{prefecture, city, country, name} の辞書。わからなければ {}。"""
        if lat is None or lon is None or not self.enabled:
            return {}
        key = self._key(lat, lon)
        with self._lock:
            if key in self._cache:
                return self._cache[key]
            if self._offline:
                return {}
            data = self._request(lat, lon)
            if data is None:
                return {}
            parts = parse_nominatim(data)
            # 地名が無い場所（海の上など）も覚えておき、次回は問い合わせない
            self._cache[key] = parts
            self._save_cache()
            return parts

    def _request(self, lat: float, lon: float) -> Optional[Dict[str, Any]]:
        """OpenStreetMap（Nominatim）に緯度経度の地名を問い合わせる。

        利用規約に合わせて、問い合わせの間隔を MIN_INTERVAL 秒以上空ける。失敗したら、その後は問い合わせない。
        """
        wait = MIN_INTERVAL - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        query = urllib.parse.urlencode({
            "format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lon:.6f}",
            "zoom": self.zoom, "accept-language": self.language,
        })
        req = urllib.request.Request(f"{NOMINATIM_URL}?{query}", headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as e:
            self._offline = True
            logger.warning("地名を取得できませんでした（この後の写真は地名なしで作ります）: %s", e)
            return None
        finally:
            self._last_request = time.monotonic()


def parse_nominatim(data: Dict[str, Any]) -> Dict[str, str]:
    """Nominatim の reverse の結果から {prefecture, city, country, name} を取り出す。

    例（accept-language=en, zoom=10）:
        銚子   address={"city": "Choshi", "province": "Chiba Prefecture", ...}
        渋谷   address={"city": "Shibuya", ...}, display_name="Shibuya, Tokyo, Japan"（東京は province が無い）
        軽井沢 address={"town": "Karuizawa", "county": "Kitasaku County", "province": "Nagano Prefecture", ...}
    """
    if not isinstance(data, dict) or "error" in data:
        return {}
    address = data.get("address") or {}
    if not isinstance(address, dict):
        address = {}
    display = [p.strip() for p in str(data.get("display_name") or "").split(",") if p.strip()]

    prefecture = address.get("province") or address.get("state") or ""
    if not prefecture and len(display) >= 3:
        # 東京都のように province が無いときは、表示名の国名の1つ前（"Shibuya, Tokyo, Japan" → "Tokyo"）
        prefecture = display[-2]
    for suffix in _PREFECTURE_SUFFIXES:
        if prefecture.endswith(suffix):
            prefecture = prefecture[: -len(suffix)]

    city = next((address[k] for k in _CITY_KEYS if address.get(k)), "") or str(data.get("name") or "")
    if city == prefecture:
        city = ""
    return {
        "prefecture": str(prefecture).strip(),
        "city": str(city).strip(),
        "country": str(address.get("country") or "").strip(),
        "name": str(data.get("name") or "").strip(),
    }


def format_place(fmt: str, parts: Dict[str, str]) -> str:
    """"{prefecture}, {city}" のような書式に当てはめる。空の項目の前後の区切り（", "）は取り除く。"""
    class _Blank(dict):
        """無いキーを空の文字にする辞書（書き方の {city} などが無い場所でもエラーにしない）。"""
        def __missing__(self, key):
            return ""

    text = str(fmt).format_map(_Blank(parts))
    pieces = [p.strip() for p in text.split(",")]
    return ", ".join(p for p in pieces if p)
