"""NX Studio の編集ファイル（.nksc）から、現像で加えた露出補正を読む。

NX Studio で露出補正をかけて書き出しても、JPEG の EXIF（露出補正）は撮影時の値のままになる。補正の量は、
RAW の近くに作られる編集ファイル（例: DSC_0001.NEF.nksc）の nikon::ExposureSettings の Gain にだけ残る。

.nksc は、RAW の保存先（directories.base）の 年/月/年月日 フォルダの下から、サブフォルダも含めて探す。
.nksc に残るのは最後の編集なので、書き出したあとに補正を変えると JPEG の明るさとは食い違う。
"""

import logging
import math
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from . import constants
from .photo_copier import UNKNOWN_DATE_DIR, raw_destination

logger = logging.getLogger(__name__)

NKSC_SUFFIX = ".nksc"
_NINE_EDITS_TAG = "{http://ns.nikon.com/nine/1.0/}NineEdits"
_EXPOSURE_FILTER_ID = "nikon::ExposureSettings"
#: NX Studio の露出補正の範囲（±5EV）。これを超える値は EV ではないとみなして使わない
_MAX_GAIN = 5.0
#: NX Studio が書き出しのとき、同じ名前を避けるためにファイル名の後ろに付ける番号（"_01" など）
_EXPORT_NUMBER = re.compile(r"_\d{2,3}$")


def is_exported_by_nx_studio(software: str) -> bool:
    """EXIF の Software から、NX Studio が書き出した写真かを判断する（カメラが作った JPEG は対象にしない）。"""
    return "nx studio" in software.lower()


def read_exposure_gain(path: Path) -> Optional[float]:
    """.nksc の露出補正（EV）を返す。補正が無効なら 0.0、読めなければ None。"""
    try:
        edits = ET.parse(path).getroot().find(f".//{_NINE_EDITS_TAG}")
        if edits is None or not (edits.text or "").strip():
            return 0.0
        # NineEdits の中身は、文字列としてエスケープされた別の XML
        for item in ET.fromstring(edits.text.strip()).iter("filter"):
            if item.get("id") != _EXPOSURE_FILTER_ID:
                continue
            if not (_is_true(item.findtext("active")) and _is_true(item.findtext("parameters/ApplyGain"))):
                return 0.0
            gain = float(item.findtext("parameters/Gain") or 0)
            if not math.isfinite(gain) or abs(gain) > _MAX_GAIN:
                raise ValueError(f"Gain の値が範囲外です: {gain}")
            return gain
        return 0.0
    except (OSError, ET.ParseError, ValueError) as e:
        logger.warning("NX Studio の編集ファイルを読めません (%s): %s", path.name, e)
        return None


def _is_true(text: Optional[str]) -> bool:
    return (text or "").strip().lower() == "true"


class ExposureGainFinder:
    """書き出した JPEG に対応する .nksc を探し、現像での露出補正を返す。フォルダの中身は1回だけ調べて覚えておく。"""

    def __init__(self, base_dir: Path, raw_extensions: Iterable[str] = constants.RAW_EXTENSIONS) -> None:
        self.base_dir = Path(base_dir)
        self._raw_extensions = {e.lower() for e in raw_extensions}
        self._indexes: Dict[Path, Dict[str, List[Path]]] = {}

    def gain(self, photo: Path, date_taken: str) -> float:
        """写真 photo（撮影日時 date_taken は EXIF の書き方）の現像での露出補正。分からなければ 0.0。"""
        nksc = self.find(photo, date_taken)
        if nksc is None:
            logger.info("NX Studio の編集ファイル（.nksc）が見つかりません: %s", photo.name)
            return 0.0
        return read_exposure_gain(nksc) or 0.0

    def find(self, photo: Path, date_taken: str) -> Optional[Path]:
        """photo に対応する .nksc。撮影日のフォルダ → 撮影月のフォルダ → unknown の順に探す。"""
        stem = photo.stem.lower()
        # 元の名前が数字で終わることもあるので、番号を外すのはそのままの名前で見つからないときだけ
        names = list(dict.fromkeys([stem, _EXPORT_NUMBER.sub("", stem)]))
        for folder in self._folders(date_taken):
            index = self._index(folder)
            for name in names:
                found = index.get(name, [])
                if len(found) == 1:
                    return found[0]
                if found:
                    logger.warning("NX Studio の編集ファイルが複数あるため、現像の露出補正を表示しません: %s（%s）",
                                   photo.name, "、".join(str(p) for p in found))
                    return None
        return None

    def _folders(self, date_taken: str) -> List[Path]:
        day = raw_destination(self.base_dir, date_taken[:10].replace(":", ""))
        # 月のフォルダも探すのは、日付のフォルダの名前を変えている場合のため
        return ([day, day.parent] if day else []) + [self.base_dir / UNKNOWN_DATE_DIR]

    def _index(self, folder: Path) -> Dict[str, List[Path]]:
        """folder の下の RAW の .nksc を、RAW の名前（拡張子なし・小文字）で引ける表にする。"""
        if folder not in self._indexes:
            index: Dict[str, List[Path]] = {}
            for root, _, files in os.walk(folder):
                for name in files:
                    path = Path(root, name)
                    raw = Path(path.stem)  # "DSC_0001.NEF.nksc" → "DSC_0001.NEF"
                    if path.suffix.lower() == NKSC_SUFFIX and raw.suffix.lower() in self._raw_extensions:
                        index.setdefault(raw.stem.lower(), []).append(path)
            self._indexes[folder] = index
        return self._indexes[folder]
