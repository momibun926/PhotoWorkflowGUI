"""フレームの配置: 余白を決め、エリアを作り、ブロックの部品（文字・ロゴ・アイコン）の位置を決める。

描かずに「位置付きの部品の一覧」（FrameLayout）を返すので、配置だけをテストできる。描くのは
frame_processor.ImageProcessor.compose()。

段階:
  1. 基準の長さ（scale）: 比率で書いた長さの基準。long_side は写真の長辺、display は表示先で横写真と
     同じ大きさに見えるよう決める
  2. 余白（margins）: 上下左右の長さ（auto はそこに置く部品がちょうど入る幅）に、比率をそろえる分
     （margins.aspect）を足す
  3. エリア: top / bottom は写真の上と下の余白（キャンバスの幅いっぱい）、left / right は写真の左と右の
     余白（写真の上端から下端まで）
  4. 並べる: ブロックごとに部品を縦に積み、エリアの中で置く。辺に沿った向きは anchor（写真の端が基準）、
     余白の幅の向きは top / bottom なら valign、left / right なら align で決める。文字は常に横書き
  5. 確かめる: ブロックがエリアからはみ出していれば、warnings に知らせる
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Mapping, Optional, Tuple, Union

from PIL import Image, ImageDraw, ImageFont

from . import constants
from .frame_spec import SIDE_AREAS, Beside, Block, FrameSpec, LogoItem, TextItem, parse_aspect, to_px

SIDES = ("top", "bottom", "left", "right")
AREA_NAMES = {"top": "上", "bottom": "下", "left": "左", "right": "右"}


class _Blank(dict):
    """テンプレートの値が無いとき（余白だけを求めるとき）に、どの項目も空にする。"""

    def __missing__(self, key: str) -> str:
        return ""

#: scale.basis: display で、収束しないときに打ち切る繰り返し回数
SCALE_MAX_ITER = 30

Font = Union[ImageFont.FreeTypeFont, ImageFont.ImageFont]


@dataclass(frozen=True)
class PlacedText:
    """置き場所が決まった文字1行（x, y は ImageDraw.text に渡す位置。行の左上）。"""
    x: int
    y: int
    text: str
    font: Font
    color: str


@dataclass(frozen=True)
class PlacedLogo:
    """置き場所が決まったロゴ（x, y は画像の左上）。"""
    x: int
    y: int
    image: Image.Image     # 大きさをそろえた RGBA の画像


@dataclass(frozen=True)
class PlacedIcon:
    """置き場所が決まったアイコン（x, y は左上、height は高さ。幅は height から決まる）。"""
    x: int
    y: int
    height: int
    color: str
    kind: str = "location"


@dataclass(frozen=True)
class PlacedRotated:
    """回したブロック。parts を大きさ size の横書きの画像に描き、angle（90 は左、270 は右）へ回して (x, y) に貼る。

    parts の座標は、回す前の画像の左上が原点。
    """

    x: int
    y: int
    angle: int
    size: Tuple[int, int]
    parts: Tuple[Union[PlacedText, PlacedLogo, PlacedIcon], ...]

    @property
    def outer_size(self) -> Tuple[int, int]:
        """回した後の大きさ。"""
        return self.size[1], self.size[0]


Part = Union[PlacedText, PlacedLogo, PlacedIcon, PlacedRotated]


@dataclass
class FrameLayout:
    """配置の結果。"""

    canvas_size: Tuple[int, int]
    image_box: Tuple[int, int, int, int]     # 写真の (left, top, right, bottom)
    margins: Dict[str, int]
    reference: int                           # 比率で書いた長さの基準（px）
    parts: List[Part] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)   # 余白からはみ出したブロックなど

    def texts(self) -> List[PlacedText]:
        """回していない文字。"""
        return [p for p in self.parts if isinstance(p, PlacedText)]

    def rotated(self) -> List[PlacedRotated]:
        return [p for p in self.parts if isinstance(p, PlacedRotated)]


@dataclass
class _Row:
    """ブロックの中の1つの部品の、縦に積んだときの大きさ。"""

    y_rel: int
    top: int
    bottom: int
    width: int
    text: str = ""
    font: Optional[Font] = None
    color: str = ""
    logo: Optional[Image.Image] = None


#: (フォントの名前, 大きさ px) → フォント
FontLoader = Callable[[str, int], Font]
#: (ロゴの指定, メーカー名) → ロゴの画像（RGBA）。無ければ None
LogoLoader = Callable[[LogoItem, str], Optional[Image.Image]]


class FrameLayouter:
    """FrameSpec に従って、部品の位置を決める。"""

    def __init__(self, spec: FrameSpec, font: FontLoader, logo: LogoLoader) -> None:
        self.spec = spec
        self._font = font
        self._logo = logo
        self._draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    # ---- 1. 基準の長さ ----
    def reference(self, w: int, h: int, values: Optional[Mapping[str, str]] = None, make: str = "") -> int:
        """比率で書いた長さ（文字の大きさ・余白・行間・ロゴ）の基準（px）。

        display の考え方:
            note などは画像を記事の幅に合わせて縮小し、縦長の画像は scale.display_box の枠に収まるよう
            さらに小さく表示する。そこで、出来上がるキャンバスの表示上の大きさ
                D = max(キャンバス幅, キャンバス高さ × display_box)
            が、写真の幅が基準の長さと同じ横写真のキャンバス幅と同じになるよう基準を決める。
            横写真ではこれは写真の幅（= 長辺）になる。余白も基準に比例して変わるため、少しずつ近づけて求める。
        """
        long_side = max(w, h)
        if self.spec.scale.basis != "display":
            return long_side
        box = parse_aspect(self.spec.scale.display_box or constants.DEFAULT_DISPLAY_BOX)
        ref = float(w)
        for _ in range(SCALE_MAX_ITER):
            m = self.margins(w, h, ref, values=values, make=make)
            canvas_w = w + m["left"] + m["right"]
            canvas_h = h + m["top"] + m["bottom"]
            shown = max(canvas_w, canvas_h * box) if box else canvas_w
            base = self.margins(w, h, ref, apply_aspect=False, values=values, make=make)
            plain_w = ref + base["left"] + base["right"]
            new_ref = shown * ref / plain_w
            if abs(new_ref - ref) < 0.5:
                ref = new_ref
                break
            ref = new_ref
        return max(1, int(round(ref)))

    # ---- 2. 余白 ----
    def margins(self, w: int, h: int, reference: float, apply_aspect: bool = True,
                values: Optional[Mapping[str, str]] = None, make: str = "") -> Dict[str, int]:
        """上下左右の余白（px）。auto の辺は、そこに置く部品がちょうど入る幅にする（values はテンプレートの値。
        無ければ項目を空として求める）。margins.aspect があれば、その比率になるよう余白を足す。"""
        spec = self.spec.margins
        m = {k: self._auto_margin(k, reference, values if values is not None else _Blank(), make)
             if spec.is_auto(k) else to_px(getattr(spec, k), reference) for k in SIDES}
        aspect = spec.aspect
        target = aspect.target(h > w) if (aspect is not None and apply_aspect) else None
        if target:
            cw = w + m["left"] + m["right"]
            ch = h + m["top"] + m["bottom"]
            if cw / ch < target:
                # 横幅が足りない → 左右に均等に足す
                extra = round(ch * target) - cw
                m["left"] += extra // 2
                m["right"] += extra - extra // 2
            elif cw / ch > target:
                # 高さが足りない → fill に従って上下に足す
                extra = round(cw / target) - ch
                if aspect.fill == "bottom":
                    m["bottom"] += extra
                elif aspect.fill == "top":
                    m["top"] += extra
                else:
                    m["top"] += extra // 2
                    m["bottom"] += extra - extra // 2
        return m

    # ---- 3・4. エリアと並べ方 ----
    def layout(self, w: int, h: int, values: Mapping[str, str], make: str = "") -> FrameLayout:
        """写真の大きさ (w, h) と、テンプレートに入れる値 values から、部品の位置を決める。"""
        ref = self.reference(w, h, values, make)
        m = self.margins(w, h, ref, values=values, make=make)
        canvas = (w + m["left"] + m["right"], h + m["top"] + m["bottom"])
        image_box = (m["left"], m["top"], m["left"] + w, m["top"] + h)
        result = FrameLayout(canvas, image_box, m, ref)
        # エリアの (left, top, right, bottom)。角は top / bottom に含める
        areas = {
            "top": (0, 0, canvas[0], image_box[1]),
            "bottom": (0, image_box[3], canvas[0], canvas[1]),
            "left": (0, image_box[1], image_box[0], image_box[3]),
            "right": (image_box[2], image_box[1], canvas[0], image_box[3]),
        }
        for number, block in enumerate(self.spec.blocks, 1):
            parts = self._place_block(block, areas[block.area], image_box, ref, values, make)
            result.parts += parts
            warning = self._check_fits(number, block, parts, areas[block.area])
            if warning:
                result.warnings.append(warning)
        # ロゴ・アイコンを先に、文字を後に描く（文字が前面に来るように）
        result.parts.sort(key=lambda p: isinstance(p, PlacedText))
        return result

    def _auto_margin(self, side: str, ref: float, values: Mapping[str, str], make: str) -> int:
        """auto の余白: side のエリアに置くブロックが、余白の幅の向きにちょうど入る長さ（外側に padding を空ける）。"""
        padding = to_px(self.spec.margins.padding, ref)
        need = 0
        for block in self.spec.blocks:
            if block.area != side:
                continue
            rows = self._rows(block, ref, values, make)
            if not rows:
                continue
            offset = to_px(block.offset, ref)
            block_top = min(r.top for r in rows)
            block_bottom = max(r.bottom for r in rows)
            if side in SIDE_AREAS and block.rotate:
                size = block_bottom - block_top          # 回すと、行の積み重ねの高さが余白の幅の向きになる
                align = block.align
            elif side in SIDE_AREAS:
                size = max(r.width for r in rows) + self._beside_width(block, rows, ref, values)
                align = block.align
            else:
                size = block_bottom - block_top
                align = block.valign
                if align == "start":
                    # start は1行目の行の上端を基準に置くので、下側は行の上端からの長さで測る
                    size = block_bottom
            if align == "center":
                need = max(need, size + 2 * (padding + abs(offset)))
            else:
                need = max(need, offset + size + padding)
        return need

    def _beside_width(self, block: Block, rows: List[_Row], ref: float, values: Mapping[str, str]) -> int:
        """ブロックの横に置くアイコンと、文字との間隔の幅（出さないときは 0）。"""
        beside = block.beside
        if beside is None or not beside.when.format_map(values).strip():
            return 0
        icon_h, _ = self._icon_box(rows[0], beside)
        if icon_h <= 2:
            return 0
        return to_px(beside.gap, ref) + int(icon_h * 4 * 0.72) // 4

    def _icon_box(self, row: _Row, beside: Beside) -> Tuple[int, float]:
        """横のアイコンの (高さ, 縦の中心の y（ブロックの1行目の原点から測る）)。

        アイコンは1行目（地名）にそろえる。文字の行なら、大文字の上端〜ベースライン（"H" の大きさ）を
        基準にし、その高さの scale 倍の大きさで、その真ん中に中心を合わせる。ロゴの行ならロゴの高さが基準。
        """
        if row.font is not None:
            _, top, _, bottom = self._draw.textbbox((0, row.y_rel), "H", font=row.font)
        else:
            top, bottom = row.top, row.bottom
        return int((bottom - top) * beside.scale), (top + bottom) / 2

    @staticmethod
    def _check_fits(number: int, block: Block, parts: List[Part], area: Tuple[int, int, int, int]) -> str:
        """ブロックの部品がエリアからはみ出していれば、その説明（収まっていれば空）。"""
        if not parts:
            return ""
        boxes = [_box(p) for p in parts]
        over = {
            "上": area[1] - min(b[1] for b in boxes),
            "下": max(b[3] for b in boxes) - area[3],
            "左": area[0] - min(b[0] for b in boxes),
            "右": max(b[2] for b in boxes) - area[2],
        }
        worst = max(over, key=lambda k: over[k])
        if over[worst] <= 0:
            return ""
        side = AREA_NAMES[block.area]
        return (f"{number}番目のブロック（{side}の余白）が余白から{worst}へ {over[worst]}px はみ出しています。"
                f"margins.{block.area} を広げるか auto にするか、文字を小さくしてください")

    def _rows(self, block: Block, ref: float, values: Mapping[str, str], make: str) -> List[_Row]:
        """ブロックの部品を上から順に並べ、行ごとの大きさと縦の位置（ブロックの上端からの距離）を求める。

        空の行は skip_if_empty なら詰める。ロゴが見つからない部品は飛ばす。
        """
        rows: List[_Row] = []
        y_rel = 0
        for item in block.items:
            if isinstance(item, TextItem):
                text = item.text.format_map(values).strip()
                if not text and item.skip_if_empty:
                    continue
                font = self._font(item.font, to_px(item.size, ref))
            else:
                logo = self._logo(item, make)
                if logo is None:
                    continue
            if rows:
                spacing = item.spacing if item.spacing is not None else block.spacing
                y_rel += to_px(spacing, ref) if spacing is not None else 0
            if isinstance(item, TextItem):
                color = self.spec.color(item.color)
                if block.fit == "ink":
                    # 実際の文字の上端〜下端（文字の中身で変わる）
                    left, top, right, bottom = self._draw.textbbox((0, y_rel), text, font=font)
                    width = self._draw.textbbox((0, 0), text, font=font)[2] if text else 0
                    if not text:
                        top = bottom = y_rel
                else:
                    # 行の上端・下端は "Hg" の大きさで決める（文字の中身で行の位置がずれないように）
                    _, top, _, bottom = self._draw.textbbox((0, y_rel), "Hg", font=font)
                    width = int(self._draw.textlength(text, font=font)) if text else 0
                rows.append(_Row(y_rel, top, bottom, width, text=text, font=font, color=color))
            else:
                logo_h = to_px(item.height, ref)
                if logo_h <= 0:
                    continue
                logo_w = max(1, int(logo.width * (logo_h / logo.height)))
                image = logo.resize((logo_w, logo_h), Image.Resampling.LANCZOS)
                if item.opacity < 1.0:
                    alpha = image.getchannel("A").point(lambda a: int(a * max(item.opacity, 0.0)))
                    image.putalpha(alpha)
                rows.append(_Row(y_rel, y_rel, y_rel + logo_h, logo_w, logo=image))
        return rows

    def _place_block(self, block: Block, area: Tuple[int, int, int, int], image_box: Tuple[int, int, int, int],
                     ref: int, values: Mapping[str, str], make: str) -> List[Part]:
        """ブロック1つをエリアの中に置き、置いた部品（文字・ロゴ・アイコン）の一覧を返す。

        area はエリアの範囲、image_box は写真の範囲（anchor の基準）、ref は比率で書いた長さの基準。
        rotate のブロックは横書きで組んでから回し、回した後の大きさで置く。
        """
        rows = self._rows(block, ref, values, make)
        if not rows:
            return []
        block_top = min(r.top for r in rows)
        block_bottom = max(r.bottom for r in rows)
        block_h = block_bottom - block_top
        offset = to_px(block.offset, ref)
        inset = to_px(block.inset, ref)

        if block.rotate:
            # 横書きで組んでから回す。行は anchor の側（90 なら回す前の右端、270 なら左端が上に来る）にそろえる
            flip = {"start": "end", "end": "start", "center": "center"}
            local_align = flip[block.anchor] if block.rotate == 90 else block.anchor
            text_w = max(r.width for r in rows)
            beside_w = self._beside_width(block, rows, ref, values)
            text_l = 0 if local_align == "start" else beside_w
            inner = self._arrange(block, rows, -block_top,
                                  lambda w: self._along(local_align, w, text_l, text_l + text_w, 0),
                                  local_align, ref, values)
            size = (text_w + beside_w, block_h)
            outer_w, outer_h = size[1], size[0]
            y = self._along(block.anchor, outer_h, image_box[1], image_box[3], inset)
            x = self._across(block.align, outer_w, area[0], area[2], offset)
            return [PlacedRotated(x, y, block.rotate, size, tuple(inner))]

        if block.area in SIDE_AREAS:
            # 縦は辺に沿った位置（写真の上端・下端が基準）、横は余白の中の位置
            base_y = self._along(block.anchor, block_h, image_box[1], image_box[3], inset) - block_top
            h_align = block.align

            def x_of(width: int) -> int:
                return self._across(block.align, width, area[0], area[2], offset)
        else:
            # 縦は余白の中の位置、横は辺に沿った位置（写真の左端・右端が基準）
            base_y = self._across(block.valign, block_h, area[1], area[3], offset) - block_top
            if block.valign == "start":
                # start は1行目の行の上端（文字の上端ではない）を余白の上端から offset に置く
                base_y = area[1] + offset
            h_align = block.anchor

            def x_of(width: int) -> int:
                return self._along(block.anchor, width, image_box[0], image_box[2], inset)

        return self._arrange(block, rows, base_y, x_of, h_align, ref, values)

    def _arrange(self, block: Block, rows: List[_Row], base_y: int, x_of: Callable[[int], int], h_align: str,
                 ref: float, values: Mapping[str, str]) -> List[Part]:
        """行を並べ（幅 w の行の左端は x_of(w)）、横のアイコンを足す。base_y は1行目の原点の y。
        h_align は行のそろえ方（アイコンを左右のどちらに置くかに使う）。"""
        text_w = max(r.width for r in rows)
        text_l = x_of(text_w)
        parts: List[Part] = []
        for r in rows:
            x = x_of(r.width)
            if r.logo is not None:
                parts.append(PlacedLogo(x, base_y + r.y_rel, r.logo))
            elif r.text:
                parts.append(PlacedText(x, base_y + r.y_rel, r.text, r.font, r.color))

        beside = block.beside
        if beside is not None and beside.when.format_map(values).strip():
            icon_h, center = self._icon_box(rows[0], beside)
            if icon_h > 2:
                gap = to_px(beside.gap, ref)
                icon_w = int(icon_h * 4 * 0.72) // 4   # _location_pin と同じ幅
                # 行を左にそろえたブロックは右に、それ以外は左に置く
                x = text_l + text_w + gap if h_align == "start" else text_l - gap - icon_w
                color = self.spec.color(beside.color) if beside.color else rows[0].color or "#000000"
                parts.append(PlacedIcon(int(x), base_y + round(center - icon_h / 2), icon_h, color, beside.icon))
        return parts

    @staticmethod
    def _along(anchor: str, size: int, start: int, end: int, inset: int) -> int:
        """辺に沿った位置。写真の端 start〜end の中で、anchor に置いたときの先頭の座標。"""
        if anchor == "end":
            return end - inset - size
        if anchor == "center":
            return start + (end - start - size) // 2
        return start + inset

    @staticmethod
    def _across(align: str, size: int, start: int, end: int, offset: int) -> int:
        """余白の幅の向きの位置。余白 start〜end の中で、align に置いたときの先頭の座標。"""
        if align == "start":
            return start + offset
        if align == "end":
            return end - offset - size
        return start + (end - start - size) // 2 + offset


def _box(part: Part) -> Tuple[int, int, int, int]:
    """部品が実際に描かれる範囲 (left, top, right, bottom)。"""
    if isinstance(part, PlacedText):
        left, top, right, bottom = part.font.getbbox(part.text)
        return part.x + left, part.y + top, part.x + right, part.y + bottom
    if isinstance(part, PlacedLogo):
        return part.x, part.y, part.x + part.image.width, part.y + part.image.height
    if isinstance(part, PlacedRotated):
        w, h = part.outer_size
        return part.x, part.y, part.x + w, part.y + h
    return part.x, part.y, part.x + int(part.height * 4 * 0.72) // 4, part.y + part.height
