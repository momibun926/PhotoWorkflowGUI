"""フレームのレイアウト設定（frames/*.yaml）の型と読み込み。

書き方は「余白」と「どのエリアに何を置くか（blocks）」だけで表す（version: 2）。

    version: 2
    name: Top Bottom                       # 画面の選択肢に出す名前
    scale: {basis: display, display_box: "18:28"}
    background: "#FFFFFF"
    fonts:                                 # 名前 → ファミリー名 + 太さ（fonts/ フォルダのフォントから探す）
      text: {family: Sofia Sans, weight: 300}
    colors: {main: "#242203"}
    margins: {top: 0.065, bottom: 0.13, left: 0.04, right: 0.04}
    blocks:
      - area: top                          # top / bottom / left / right
        anchor: start                      # 辺に沿った位置: start / center / end
        items:
          - {text: "{camera}", font: text, size: 0.024, color: main}
    output: {dir: processed_photos_top_bottom, prefix: Frame_, quality: 100}

決まり:
  - 1つのことは1通りにしか書けない。知らないキーはエラーにする（打ち間違いが黙って無視されないように）
  - 位置で変わる既定値（「1行目は太字」など）は作らない
  - 長さは「数値（基準の長さに対する比率）」か "80px" の2通りだけ

エリア:
  - top / bottom は写真の上と下の余白。キャンバスの幅いっぱいで、角もこちらに含む
  - left / right は写真の左と右の余白。写真の上端から下端まで（角は含まない）
  - anchor は辺に沿った位置で、写真の端が基準。top / bottom では start が左、left / right では start が上
  - 余白の幅の向きの位置は、top / bottom では valign（縦）、left / right では align（横）で決める
  - 文字はどのエリアでも横書き。ただし left / right のブロックは rotate: 90 / 270 で回して縦に置ける
    （90 は左へ回して下から上へ読む、270 は右へ回して上から下へ読む）

余白の auto:
  - margins の top / bottom / left / right に auto と書くと、その余白はそこに置いた部品がちょうど入る幅になる
    （部品の外側に margins.padding の距離を空ける）。写真ごとに文字の長さが違えば、余白も写真ごとに変わる
  - auto ではない余白から部品がはみ出すときは、配置の結果（FrameLayout.warnings）で知らせる

古い書き方（version が無いもの）は読まない。開いたときは、見本の場所を添えたエラーにする。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from . import constants

VERSION = 2

#: 長さ。数値は基準の長さ（写真の長辺、または scale.basis: display の値）に対する比率、"80px" はピクセル数
Length = Union[float, int, str]

#: 余白の長さの代わりに書くと、置いた部品がちょうど入る幅にする
AUTO = "auto"
#: auto の余白で、部品の外側に空ける距離の既定値
DEFAULT_PADDING = 0.02

AREAS = ("top", "bottom", "left", "right")
SIDE_AREAS = ("left", "right")
ANCHORS = ("start", "center", "end")
VALIGNS = ("center", "start", "end")
ALIGNS = ("center", "start", "end")
FITS = ("line", "ink")
BASES = ("long_side", "display")
FILLS = ("center", "top", "bottom")
SHOW_EQUIVALENT = ("crop", "always", "never")
ICONS = ("location",)
ROTATES = (0, 90, 270)


class FrameSpecError(ValueError):
    """フレームの設定の書き方が正しくない。"""


def to_px(value: Length, reference: float) -> int:
    """長さをピクセル数にする。数値は reference に対する比率、"80px" はピクセル数。"""
    if isinstance(value, str):
        return int(float(value.strip().lower()[:-2]))
    return int(reference * float(value))


def parse_aspect(value: Any) -> Optional[float]:
    """"4:5" や 1.5 を 幅/高さ の比にする。未指定は None。"""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if ":" in text:
        w_str, h_str = text.split(":", 1)
        return float(w_str) / float(h_str)
    return float(text)


# ------------------------------------------------------------------
# 型
# ------------------------------------------------------------------
@dataclass(frozen=True)
class FontRef:
    """フォントの指定（ファミリー名 + 太さ 100〜900）。"""

    family: str
    weight: int = 400


@dataclass(frozen=True)
class Scale:
    """比率で書いた長さの基準。long_side: 写真の長辺 / display: note などで縦写真も横写真と同じ大きさに見せる。"""

    basis: str = "long_side"
    display_box: Optional[str] = None


@dataclass(frozen=True)
class Aspect:
    """キャンバスの比率をそろえるために余白を足す。portrait は縦写真だけ別の比率にするとき。"""

    ratio: Optional[str] = None
    portrait: Optional[str] = None
    fill: str = "center"    # 高さを足すときの配分: center / top / bottom

    def target(self, portrait: bool) -> Optional[float]:
        return parse_aspect(self.portrait if portrait and self.portrait is not None else self.ratio)


@dataclass(frozen=True)
class Margins:
    """上下左右の余白。長さか auto（置いた部品がちょうど入る幅）。"""

    top: Length = 0
    bottom: Length = 0
    left: Length = 0
    right: Length = 0
    aspect: Optional[Aspect] = None
    padding: Length = DEFAULT_PADDING    # auto の余白で、部品の外側に空ける距離

    def is_auto(self, side: str) -> bool:
        return getattr(self, side) == AUTO


@dataclass(frozen=True)
class TextItem:
    """文字1行。text は {camera} などの項目を使えるテンプレート。"""

    text: str
    font: str
    size: Length
    color: str
    spacing: Optional[Length] = None   # 前の行の上端からこの行の上端までの距離（省略はブロックの spacing）
    skip_if_empty: bool = False        # 文字が空なら行を詰める（既定は場所を空けたまま）


@dataclass(frozen=True)
class LogoItem:
    """メーカーのロゴ。dir の中から、メーカー名に合うファイルを選ぶ（makers → メーカー名.png → fallback）。"""

    height: Length
    dir: str = "logos"
    makers: Mapping[str, str] = field(default_factory=dict)
    fallback: Optional[str] = None
    opacity: float = 1.0
    spacing: Optional[Length] = None


Item = Union[TextItem, LogoItem]


@dataclass(frozen=True)
class Beside:
    """ブロックの横に置く部品（今は位置のアイコンだけ）。when の文字が空なら出さない。

    アイコンは1行目の文字と同じ高さ（縦の中心が1行目の文字の中心）に置く。
    """

    icon: str = "location"
    when: str = ""
    scale: float = 1.9                 # 1行目の文字の高さ（大文字の上端〜ベースライン）に対する大きさ
    gap: Length = 0.008                # 文字との間隔
    color: Optional[str] = None        # 省略すると1行目の色


@dataclass(frozen=True)
class Block:
    """エリアに置く、部品（文字・ロゴ）のまとまり。

    Attributes:
        area: top / bottom（写真の上下の余白）/ left / right（写真の左右の余白）
        anchor: 辺に沿った位置。写真の端が基準。top / bottom では start（左）/ center / end（右）、
                left / right では start（上）/ center / end（下）
        inset: 基準の端からの距離
        valign: top / bottom の余白の中の縦の位置。center / start（余白の上端から offset）/ end（下端から offset）
        align: left / right の余白の中の横の位置。center / start（余白の左端から offset）/ end（右端から offset）。
               行もこの向きにそろえる
        fit: ブロックの縦の大きさをどう測るか。line: フォントの行の高さ（左右のブロックの行がそろう）/
             ink: 実際の文字の上端〜下端
        offset: 余白の幅の向きのずれ（center なら下 / 右へ、start なら上端 / 左端から、end なら下端 / 右端から）
        spacing: 行の上端から次の行の上端までの距離（部品ごとの spacing が優先）
        rotate: left / right のブロックだけ。90（左へ回す。下から上へ読む）/ 270（右へ回す。上から下へ読む）。
                横書きで組んでから回し、回した後の大きさで anchor と align に置く。行は anchor の側にそろう
    """

    area: str
    anchor: str
    items: Tuple[Item, ...]
    inset: Length = 0
    valign: str = "center"
    align: str = "center"
    fit: str = "line"
    offset: Length = 0
    spacing: Optional[Length] = None
    beside: Optional[Beside] = None
    rotate: int = 0


@dataclass(frozen=True)
class Output:
    """書き出し先のフォルダ（dir）・ファイル名の頭（prefix）・JPEG の画質（quality）と色の間引き（subsampling）。"""
    dir: str
    prefix: str = "Frame_"
    quality: int = constants.JPEG_QUALITY
    subsampling: int = constants.JPEG_SUBSAMPLING


@dataclass(frozen=True)
class FocalLength:
    """{focal_length_text} の書き方。"""

    show_equivalent: str = constants.FOCAL_LENGTH_SHOW_EQUIVALENT
    equivalent_format: str = constants.FOCAL_LENGTH_EQUIVALENT_FORMAT
    equivalent_35mm: Tuple[str, ...] = ()


@dataclass(frozen=True)
class DateFormat:
    """{date}（撮影日）の書き方。format は strftime の書式。"""
    format: str = constants.DATE_DISPLAY_FORMAT


@dataclass(frozen=True)
class Location:
    """{location}（GPS から調べた地名）。"""

    enabled: bool = True
    format: str = constants.LOCATION_FORMAT
    language: str = constants.LOCATION_LANGUAGE
    zoom: int = constants.LOCATION_ZOOM
    cache_file: Optional[str] = constants.LOCATION_CACHE_FILE


@dataclass(frozen=True)
class FrameSpec:
    """フレームのレイアウト設定1つ。"""

    name: str
    background: str
    fonts: Mapping[str, FontRef]
    colors: Mapping[str, str]
    margins: Margins
    blocks: Tuple[Block, ...]
    output: Output
    scale: Scale = Scale()
    focal_length: FocalLength = FocalLength()
    date: DateFormat = DateFormat()
    location: Location = Location()
    path: Optional[Path] = None

    def color(self, name: str) -> str:
        """色の名前（colors のキー）か、"#RRGGBB" などの色そのもの。"""
        return self.colors.get(name, name)

    def texts(self) -> List[str]:
        """テンプレートの文字すべて（{location} を使うかを調べるため）。"""
        out: List[str] = []
        for block in self.blocks:
            out += [item.text for item in block.items if isinstance(item, TextItem)]
            if block.beside is not None:
                out.append(block.beside.when)
        return out

    def uses(self, key: str) -> bool:
        return any("{" + key + "}" in t for t in self.texts())

    def with_font_family(self, family: str) -> "FrameSpec":
        """フォントのファミリーをすべて family にした写し（太さはそのまま）。画面の「フォント」欄で使う。"""
        from dataclasses import replace

        fonts = {name: FontRef(family, ref.weight) for name, ref in self.fonts.items()}
        return replace(self, fonts=fonts)


# ------------------------------------------------------------------
# 読み込み
# ------------------------------------------------------------------
class _Reader:
    """辞書を型に読み替える。知らないキー・型の違い・選択肢にない値は FrameSpecError。"""

    def __init__(self, source: str) -> None:
        self.source = source

    def fail(self, where: str, message: str) -> FrameSpecError:
        return FrameSpecError(f"{self.source} の {where}: {message}")

    def mapping(self, value: Any, where: str, keys: Sequence[str], required: Sequence[str] = ()) -> Dict[str, Any]:
        """辞書であること、知らないキーが無いこと、必須のキーがあることを確かめて返す。"""
        if not isinstance(value, dict):
            raise self.fail(where, "キーと値の形（key: value）で書いてください")
        unknown = [k for k in value if k not in keys]
        if unknown:
            raise self.fail(where, f"知らないキーです: {', '.join(map(str, unknown))}（使えるもの: {', '.join(keys)}）")
        missing = [k for k in required if k not in value]
        if missing:
            raise self.fail(where, f"{', '.join(missing)} がありません")
        return value

    def choice(self, value: Any, where: str, choices: Sequence[str]) -> str:
        if value not in choices:
            raise self.fail(where, f"{' / '.join(choices)} のどれかです（今の値: {value!r}）")
        return str(value)

    def length(self, value: Any, where: str, allow_auto: bool = False) -> Length:
        """長さ（数値か "80px"）を確かめて返す。allow_auto のときは、エラーの案内に auto も出す。"""
        hint = "長さは数値（比率）か \"80px\"" + ("、auto" if allow_auto else "") + " で書いてください"
        if isinstance(value, bool):
            raise self.fail(where, hint)
        if isinstance(value, (int, float)):
            return value
        if isinstance(value, str) and value.strip().lower().endswith("px"):
            try:
                float(value.strip()[:-2])
            except ValueError:
                pass
            else:
                return value.strip()
        raise self.fail(where, f"{hint}（今の値: {value!r}）")

    def optional_length(self, value: Any, where: str) -> Optional[Length]:
        return None if value is None else self.length(value, where)

    def text(self, value: Any, where: str) -> str:
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise self.fail(where, "文字で書いてください")
        return str(value)

    def number(self, value: Any, where: str) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise self.fail(where, "数値で書いてください")
        return float(value)

    def boolean(self, value: Any, where: str) -> bool:
        if not isinstance(value, bool):
            raise self.fail(where, "true か false で書いてください")
        return value


def is_legacy(data: Any) -> bool:
    """古い書き方（version: 2 が無い）か。"""
    return not isinstance(data, dict) or data.get("version") != VERSION


def parse_frame_spec(data: Any, source: str = "フレームの設定", path: Optional[Path] = None) -> FrameSpec:
    """YAML を読んだ辞書を FrameSpec にする。書き方が正しくなければ FrameSpecError。"""
    r = _Reader(source)
    if is_legacy(data):
        raise FrameSpecError(
            f"{source} は古い書き方のフレーム設定です。version: 2 の書き方で書き直してください"
            f"（見本はアプリの frames/ フォルダにあります）"
        )
    top = r.mapping(data, "全体", ("version", "name", "scale", "background", "fonts", "colors", "margins", "blocks",
                                  "output", "focal_length", "date", "location"),
                    ("name", "background", "fonts", "margins", "blocks", "output"))

    fonts = {}
    for key, value in r.mapping(top["fonts"], "fonts", tuple(top["fonts"] or {})).items():
        f = r.mapping(value, f"fonts.{key}", ("family", "weight"), ("family",))
        weight = int(r.number(f.get("weight", 400), f"fonts.{key}.weight"))
        if not 1 <= weight <= 1000:
            raise r.fail(f"fonts.{key}.weight", "1〜1000 の数で書いてください（普通は 400、太字は 700）")
        fonts[str(key)] = FontRef(r.text(f["family"], f"fonts.{key}.family"), weight)

    colors_raw = top.get("colors") or {}
    colors = {str(k): r.text(v, f"colors.{k}") for k, v in r.mapping(colors_raw, "colors", tuple(colors_raw)).items()}

    scale = Scale()
    if "scale" in top:
        s = r.mapping(top["scale"], "scale", ("basis", "display_box"))
        scale = Scale(r.choice(s.get("basis", "long_side"), "scale.basis", BASES),
                      None if s.get("display_box") is None else r.text(s["display_box"], "scale.display_box"))

    m = r.mapping(top["margins"], "margins", ("top", "bottom", "left", "right", "aspect", "padding"))
    aspect = None
    if m.get("aspect") is not None:
        a = r.mapping(m["aspect"], "margins.aspect", ("ratio", "portrait", "fill"), ("ratio",))
        aspect = Aspect(r.text(a["ratio"], "margins.aspect.ratio"),
                        None if a.get("portrait") is None else r.text(a["portrait"], "margins.aspect.portrait"),
                        r.choice(a.get("fill", "center"), "margins.aspect.fill", FILLS))
    margins = Margins(*(AUTO if m.get(k) == AUTO else r.length(m.get(k, 0), f"margins.{k}", allow_auto=True)
                        for k in ("top", "bottom", "left", "right")),
                      padding=r.length(m.get("padding", DEFAULT_PADDING), "margins.padding"),
                      aspect=aspect)

    if not isinstance(top["blocks"], list) or not top["blocks"]:
        raise r.fail("blocks", "1つ以上のリストで書いてください")
    blocks = tuple(_block(r, b, f"blocks の{i}番目", fonts, colors) for i, b in enumerate(top["blocks"], 1))

    o = r.mapping(top["output"], "output", ("dir", "prefix", "quality", "subsampling"), ("dir",))
    output = Output(r.text(o["dir"], "output.dir"), r.text(o.get("prefix", "Frame_"), "output.prefix"),
                    int(r.number(o.get("quality", constants.JPEG_QUALITY), "output.quality")),
                    int(r.number(o.get("subsampling", constants.JPEG_SUBSAMPLING), "output.subsampling")))

    focal = FocalLength()
    if "focal_length" in top:
        fl = r.mapping(top["focal_length"], "focal_length", ("show_equivalent", "equivalent_format", "equivalent_35mm"))
        makers = fl.get("equivalent_35mm") or []
        if not isinstance(makers, list):
            raise r.fail("focal_length.equivalent_35mm", "メーカー名のリストで書いてください")
        focal = FocalLength(
            r.choice(fl.get("show_equivalent", focal.show_equivalent), "focal_length.show_equivalent",
                     SHOW_EQUIVALENT),
            r.text(fl.get("equivalent_format", focal.equivalent_format), "focal_length.equivalent_format"),
            tuple(str(x) for x in makers))

    date = DateFormat()
    if "date" in top:
        d = r.mapping(top["date"], "date", ("format",))
        date = DateFormat(r.text(d.get("format", date.format), "date.format"))

    location = Location()
    if "location" in top:
        lo = r.mapping(top["location"], "location", ("enabled", "format", "language", "zoom", "cache_file"))
        location = Location(
            r.boolean(lo.get("enabled", True), "location.enabled"),
            r.text(lo.get("format", location.format), "location.format"),
            r.text(lo.get("language", location.language), "location.language"),
            int(r.number(lo.get("zoom", location.zoom), "location.zoom")),
            None if lo.get("cache_file", location.cache_file) is None
            else r.text(lo.get("cache_file", location.cache_file), "location.cache_file"))

    return FrameSpec(
        name=r.text(top["name"], "name"), background=r.text(top["background"], "background"),
        fonts=fonts, colors=colors, margins=margins, blocks=blocks, output=output, scale=scale,
        focal_length=focal, date=date, location=location, path=path,
    )


def _block(r: _Reader, value: Any, where: str, fonts: Mapping[str, FontRef], colors: Mapping[str, str]) -> Block:
    """blocks の1つを Block にする。エリアに合わないキー（left / right の valign など）や、行の間隔の書き忘れはエラー。"""
    b = r.mapping(value, where, ("area", "anchor", "inset", "valign", "align", "fit", "offset", "spacing", "beside",
                                 "rotate", "items"),
                  ("area", "anchor", "items"))
    area = r.choice(b["area"], f"{where} の area", AREAS)
    if area in SIDE_AREAS and "valign" in b:
        raise r.fail(f"{where} の valign", f"{area} の余白では、余白の中の横の位置を align で書きます")
    if area not in SIDE_AREAS and "align" in b:
        raise r.fail(f"{where} の align", f"{area} の余白では、余白の中の縦の位置を valign で書きます")
    rotate = b.get("rotate", 0)
    if isinstance(rotate, bool) or rotate not in ROTATES:
        raise r.fail(f"{where} の rotate", f"0 / 90 / 270 のどれかです（今の値: {rotate!r}）")
    if rotate and area not in SIDE_AREAS:
        raise r.fail(f"{where} の rotate", "回せるのは left / right の余白のブロックだけです")
    if not isinstance(b["items"], list) or not b["items"]:
        raise r.fail(f"{where} の items", "1つ以上のリストで書いてください")
    spacing = r.optional_length(b.get("spacing"), f"{where} の spacing")
    items = []
    for j, raw in enumerate(b["items"], 1):
        item_where = f"{where} の items の{j}番目"
        item = _item(r, raw, item_where, fonts, colors)
        if j > 1 and item.spacing is None and spacing is None:
            raise r.fail(item_where, "行の間隔がありません。ブロックか部品に spacing を書いてください")
        items.append(item)
    beside = None
    if b.get("beside") is not None:
        be = r.mapping(b["beside"], f"{where} の beside", ("icon", "when", "scale", "gap", "color"), ("icon",))
        color = be.get("color")
        if color is not None:
            _check_color(r, color, f"{where} の beside.color", colors)
        beside = Beside(r.choice(be["icon"], f"{where} の beside.icon", ICONS),
                        r.text(be.get("when", ""), f"{where} の beside.when"),
                        r.number(be.get("scale", 1.9), f"{where} の beside.scale"),
                        r.length(be.get("gap", 0.008), f"{where} の beside.gap"),
                        None if color is None else str(color))
    return Block(
        area=area,
        anchor=r.choice(b["anchor"], f"{where} の anchor", ANCHORS),
        items=tuple(items),
        inset=r.length(b.get("inset", 0), f"{where} の inset"),
        valign=r.choice(b.get("valign", "center"), f"{where} の valign", VALIGNS),
        align=r.choice(b.get("align", "center"), f"{where} の align", ALIGNS),
        fit=r.choice(b.get("fit", "line"), f"{where} の fit", FITS),
        offset=r.length(b.get("offset", 0), f"{where} の offset"),
        spacing=spacing,
        beside=beside,
        rotate=int(rotate),
    )


def _check_color(r: _Reader, value: Any, where: str, colors: Mapping[str, str]) -> None:
    text = r.text(value, where)
    if text not in colors and not text.startswith("#"):
        raise r.fail(where, f"colors にない色の名前です: {text}（\"#RRGGBB\" でも書けます）")


def _item(r: _Reader, value: Any, where: str, fonts: Mapping[str, FontRef], colors: Mapping[str, str]) -> Item:
    """items の1つを TextItem か LogoItem にする。logo キーがあればロゴ、なければ文字。"""
    if isinstance(value, dict) and "logo" in value:
        outer = r.mapping(value, where, ("logo", "spacing"))
        lo = r.mapping(outer["logo"], f"{where} の logo", ("dir", "makers", "fallback", "height", "opacity"),
                       ("height",))
        makers = lo.get("makers") or {}
        if not isinstance(makers, dict):
            raise r.fail(f"{where} の logo.makers", "メーカー名: ファイル名 の形で書いてください")
        return LogoItem(
            height=r.length(lo["height"], f"{where} の logo.height"),
            dir=r.text(lo.get("dir", "logos"), f"{where} の logo.dir"),
            makers={str(k): r.text(v, f"{where} の logo.makers.{k}") for k, v in makers.items()},
            fallback=None if lo.get("fallback") is None else r.text(lo["fallback"], f"{where} の logo.fallback"),
            opacity=r.number(lo.get("opacity", 1.0), f"{where} の logo.opacity"),
            spacing=r.optional_length(outer.get("spacing"), f"{where} の spacing"),
        )
    t = r.mapping(value, where, ("text", "font", "size", "color", "spacing", "skip_if_empty"),
                  ("text", "font", "size", "color"))
    font = r.text(t["font"], f"{where} の font")
    if font not in fonts:
        raise r.fail(f"{where} の font", f"fonts にないフォントの名前です: {font}（あるもの: {', '.join(fonts)}）")
    _check_color(r, t["color"], f"{where} の color", colors)
    return TextItem(
        text=r.text(t["text"], f"{where} の text"),
        font=font,
        size=r.length(t["size"], f"{where} の size"),
        color=str(t["color"]),
        spacing=r.optional_length(t.get("spacing"), f"{where} の spacing"),
        skip_if_empty=r.boolean(t.get("skip_if_empty", False), f"{where} の skip_if_empty"),
    )


def load_frame_spec(path: Path) -> FrameSpec:
    """フレームの YAML を読む。

    Raises:
        FileNotFoundError: ファイルがない
        FrameSpecError: YAML として読めない・書き方が正しくない（古い書き方を含む）
    """
    import yaml

    path = Path(path)
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise FrameSpecError(f"{path.name} は YAML として読めません: {e}") from e
    return parse_frame_spec(data, path.name, path)
