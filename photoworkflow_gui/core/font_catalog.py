"""フォントの一覧（fonts/ フォルダ）と、ファミリー名 + 太さからのフォントの読み込み。

fonts/ の中の .ttf / .otf / .ttc を、サブフォルダも含めて探す。フォントの中に書かれたファミリー名と
スタイル名（Light・Regular・Bold など）でまとめるので、ファイル名やフォルダの分け方は自由。
フォントを足すときはファイルを置くだけでよい。読めないファイルは飛ばしてログに残す。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from PIL import ImageFont

from .config_manager import APP_DIR

logger = logging.getLogger(__name__)

FONT_DIR_NAME = "fonts"
FONT_EXTENSIONS = (".ttf", ".otf", ".ttc")

#: スタイル名の言葉 → 太さ（CSS の font-weight と同じ数）
_WEIGHTS = {
    "thin": 100, "hairline": 100, "extralight": 200, "ultralight": 200, "light": 300, "book": 400,
    "regular": 400, "normal": 400, "medium": 500, "semibold": 600, "demibold": 600, "bold": 700,
    "extrabold": 800, "ultrabold": 800, "heavy": 900, "black": 900,
}


def weight_from_style(style: str) -> int:
    """スタイル名（"Light"・"SemiBold Italic"・"Extra Light" など）から太さを決める。わからなければ 400。"""
    words = [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", style)]
    # 2語の組み合わせ（Semi Bold・Extra Light）を先に見る
    for first, second in zip(words, words[1:]):
        if first + second in _WEIGHTS:
            return _WEIGHTS[first + second]
    for word in words:
        if word in _WEIGHTS:
            return _WEIGHTS[word]
    return 400


def split_family_style(family: str, style: str) -> Tuple[str, str]:
    """古い書き方のフォントは、太さがファミリー名に入っている（"M PLUS 1p Light" + "Regular"）。
    そのときは太さの言葉をスタイル名へ移して、ほかの太さと同じファミリーにまとめる。"""
    if style.lower() not in ("regular", "italic", "normal", "oblique"):
        return family, style
    words = family.split()
    for n in (2, 1):  # "Extra Light" のような2語を先に見る
        if len(words) <= n:
            continue
        tail = "".join(words[-n:]).lower()
        if tail in _WEIGHTS and tail not in ("regular", "normal"):
            weight = " ".join(words[-n:])
            rest = " ".join(words[:-n])
            return rest, weight if style.lower() in ("regular", "normal") else f"{weight} {style}"
    return family, style


def _key(family: str) -> str:
    """ファミリー名の比べ方（大文字小文字と空白を区別しない）。"""
    return family.lower().replace(" ", "")


@dataclass(frozen=True)
class FontFace:
    """フォントのファイル1つ。"""

    family: str
    style: str
    weight: int
    path: Path
    italic: bool = False


class FontCatalog:
    """フォントの一覧。dirs を順に探す（同じファミリー・太さなら先のフォルダのものを使う）。"""

    def __init__(self, dirs: Optional[Iterable[Path]] = None) -> None:
        self.dirs = [Path(d) for d in (dirs if dirs is not None else [APP_DIR / FONT_DIR_NAME])]
        self._faces: Optional[List[FontFace]] = None

    @property
    def faces(self) -> List[FontFace]:
        if self._faces is None:
            self._faces = list(_scan(tuple(self.dirs)))
        return self._faces

    def families(self) -> List[str]:
        """ファミリー名の一覧（名前順）。"""
        return sorted({f.family for f in self.faces}, key=str.lower)

    def find(self, family: str, weight: int = 400) -> Optional[FontFace]:
        """ファミリーの中で、太さがいちばん近いもの（斜体でないものを優先）。ファミリーが無ければ None。"""
        faces = [f for f in self.faces if _key(f.family) == _key(family)]
        if not faces:
            return None
        return min(faces, key=lambda f: (f.italic, abs(f.weight - weight), f.weight))


@lru_cache(maxsize=16)
def _scan(dirs: Tuple[Path, ...]) -> Tuple[FontFace, ...]:
    """フォルダの中のフォントを読み、ファミリー名・太さ・斜体で一覧にする。

    同じファミリー・太さ・斜体のものが複数あれば、先に見つかったもの（フォルダの順・ファイル名の順）を使う。
    """
    faces: List[FontFace] = []
    seen: Dict[Tuple[str, int, bool], Path] = {}
    for folder in dirs:
        if not folder.is_dir():
            continue
        for path in sorted(p for p in folder.rglob("*") if p.suffix.lower() in FONT_EXTENSIONS and p.is_file()):
            try:
                family, style = ImageFont.truetype(str(path), 12).getname()
            except OSError as e:
                logger.warning("フォントを読めないため飛ばします: %s (%s)", path, e)
                continue
            family, style = split_family_style(family or path.stem, style or "Regular")
            italic = "italic" in style.lower() or "oblique" in style.lower()
            face = FontFace(family, style, weight_from_style(style), path, italic)
            key = (_key(family), face.weight, italic)
            if key in seen:
                continue
            seen[key] = path
            faces.append(face)
    return tuple(faces)


@lru_cache(maxsize=128)
def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    """フォントを読む（同じフォント・大きさを写真ごとに読み直さないよう覚えておく）。

    文字の並べ方は、どの環境でも Pillow の基本の方式（BASIC）にそろえる。
    libraqm がある環境（Linux など）では既定が RAQM になり、Windows と文字の位置が少し変わるため。
    """
    return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.BASIC)
