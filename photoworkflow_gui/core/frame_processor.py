"""フレーム付与: 写真にフレーム（余白・撮影データの文字・ロゴ）を付ける。

見た目はフレームの YAML（frames/standard.yaml など。書き方は frame_spec.py）で決める。配置は
frame_layout.py が決め、ここは描いて保存する。出力は元の写真と同じフォルダの下の output.dir フォルダに、
output.prefix + 元のファイル名 で保存する。

単独でも実行できる:
    python -m photoworkflow_gui.core.frame_processor <画像ファイルまたはフォルダ> [YAMLのパス]
"""

import logging
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont, ImageOps

if __package__ in (None, ""):
    # python photoworkflow_gui/core/frame_processor.py のようにファイルを直接実行すると、下の相対 import が失敗するため
    sys.exit("このファイルは、main.py のあるフォルダで python -m photoworkflow_gui.core.frame_processor として実行してください")

from . import console, constants
from .config_manager import APP_DIR, resolve_relative_path
from .events import FrameResult
from .exif_utils import ExifConverter, ExifReader, PhotoMetadata
from .exiftool_client import path_key
from .font_catalog import FONT_DIR_NAME, FontCatalog, load_font
from .frame_layout import FrameLayout, FrameLayouter, Part, PlacedIcon, PlacedLogo, PlacedRotated, PlacedText
from .frame_spec import FrameSpec, FrameSpecError, LogoItem, load_frame_spec
from .logging_config import ON_SCREEN, setup_logging
from .nx_studio import ExposureGainFinder, is_exported_by_nx_studio
from .reverse_geocoder import ReverseGeocoder

logger = logging.getLogger(__name__)

#: 並列処理の既定のプロセス数の上限。1枚あたり数百MBのメモリを使うため、CPU が多くてもこれ以上は増やさない
DEFAULT_MAX_WORKERS = 4


class _SafeDict(dict):
    """テンプレートに未知の項目（例: {lens_serial}）があっても例外にせず空文字にする辞書。"""

    def __missing__(self, key):
        logger.warning("テンプレートに未知の項目があります: {%s}（空文字として扱います）", key)
        return ""


def _default_workers() -> int:
    return max(1, min(DEFAULT_MAX_WORKERS, os.cpu_count() or 1))


class ImageProcessor:
    """写真にフレームと撮影データを付けるクラス。"""

    def __init__(self, config_path: Path, app_config=None, fonts: Optional[FontCatalog] = None,
                 font_family: Optional[str] = None) -> None:
        """
        Args:
            config_path: フレームのレイアウト設定（YAML）のパス
            app_config: ConfigManager（config.json）。exiftool のパス、対象拡張子、
                並列数（frame.workers）、フォント（frame.font）に使う。None なら既定値
            fonts: フォントの一覧。None なら YAML のフォルダ → アプリのフォルダの fonts/ から探す
            font_family: フレームの文字すべてに使うフォントのファミリー。None なら app_config の frame.font、
                空ならフレームのフォントのまま
        Raises:
            FileNotFoundError: YAML がない
            FrameSpecError: YAML の書き方が正しくない
        """
        self.config_path = Path(config_path)
        if not self.config_path.exists():
            raise FileNotFoundError(constants.ERROR_MESSAGES["config_not_found"].format(config_path))
        self.spec: FrameSpec = load_frame_spec(self.config_path)
        self.app_config = app_config
        self.fonts = fonts or FontCatalog([self.config_path.parent / FONT_DIR_NAME, APP_DIR / FONT_DIR_NAME])
        # 知らせたこと（フォント・ロゴが見つからない）を写真ごとに繰り返さないため
        self._warned: set = set()
        self.font_family = self._choose_font_family(font_family)
        if self.font_family:
            self.spec = self.spec.with_font_family(self.font_family)
        self.layouter = FrameLayouter(self.spec, self._font, self._logo)
        # exiftool はメタデータを読むとき（run）だけ必要。並列処理用のプロセスでは作らない
        self._exif_reader: Optional[ExifReader] = None
        self._logos: Dict[Path, Image.Image] = {}
        # 直前の run で、フレーム付き画像が作成済みのため飛ばした写真の数
        self.last_skipped = 0
        # 地名（{location}）を求める逆ジオコーダー。テンプレートで {location} を使うときだけ作る
        self._geocoder: Optional[ReverseGeocoder] = None
        # NX Studio の現像での露出補正を探すもの。対象の写真があるときだけ作る
        self._gain_finder: Optional[ExposureGainFinder] = None
        logger.info("ImageProcessor 初期化完了: config=%s", config_path)

    @property
    def exif_reader(self) -> ExifReader:
        if self._exif_reader is None:
            self._exif_reader = ExifReader(config=self.app_config)
        return self._exif_reader

    def _warn_once(self, key: str, message: str, level: int = logging.WARNING) -> None:
        if key in self._warned:
            return
        self._warned.add(key)
        logger.log(level, message)

    def _choose_font_family(self, font_family: Optional[str]) -> str:
        """フレームの文字すべてに使うファミリー（画面の「フォント」欄）。指定が無い・見つからなければ空。"""
        if font_family is None and self.app_config is not None:
            font_family = self.app_config.get("frame.font", "")
        family = str(font_family or "").strip()
        if family and self.fonts.find(family) is None:
            self._warn_once(f"family:{family}", f"フォント「{family}」が fonts フォルダにないため、"
                                                f"フレームのフォントのまま作ります")
            return ""
        return family

    def _resolve_path(self, path_str: str) -> Path:
        """相対パスを、YAML のあるフォルダ → アプリのフォルダ（main.py のある場所）の順に探す。

        カレントディレクトリは基準にしない（タスクスケジューラ等で別のフォルダから
        起動したときに、フォントやロゴが見つからなくなるのを防ぐため）。
        """
        return resolve_relative_path(path_str, [self.config_path.parent, APP_DIR])

    # ------------------------------------------------------------------
    # フォント・ロゴ（配置から呼ばれる）
    # ------------------------------------------------------------------
    def _font(self, name: str, size: int):
        """fonts の名前と大きさ（px）からフォントを読む。ファミリーが無ければ Pillow の既定のフォントにして知らせる。"""
        ref = self.spec.fonts[name]
        face = self.fonts.find(ref.family, ref.weight)
        if face is None:
            self._warn_once(f"font:{ref.family}", f"フォント「{ref.family}」が fonts フォルダにないため、"
                                                  "既定のフォントで作ります")
            return ImageFont.load_default(size)
        if face.weight != ref.weight:
            self._warn_once(f"weight:{ref.family}:{ref.weight}",
                            f"フォント「{ref.family}」に太さ {ref.weight} がないため、{face.weight}（{face.style}）を使います",
                            logging.INFO)
        return load_font(str(face.path), size)

    @staticmethod
    def _maker_slug(make: str) -> str:
        """EXIF の Make からファイル名用の短い名前を作る（"NIKON CORPORATION" → "nikon"、"Google" → "google"）。"""
        words = "".join(c if c.isalnum() else " " for c in make.lower()).split()
        return words[0] if words else ""

    def select_logo(self, item: LogoItem, make: str) -> Optional[Path]:
        """使うロゴのファイル。

        1. makers のキー（"nikon" など）が Make に含まれていれば、そのファイル
        2. 無ければ dir の中の「メーカー名.png」（"NIKON CORPORATION" → nikon.png、"Google" → google.png）
        3. それも無ければ fallback（未指定ならロゴなし）
        """
        base = self._resolve_path(item.dir)
        make_l = make.lower()
        slug = self._maker_slug(make)
        # 1. makers（長いキーから順に照合して、"om" が別の名前の一部に当たるのを避ける）
        for key in sorted(item.makers, key=len, reverse=True):
            if not make_l or key.lower() not in make_l:
                continue
            path = base / item.makers[key]
            if path.is_file():
                return path
            self._warn_once(f"logo:{make}", f"logo.makers.{key} のロゴファイルが見つかりません: {path}", logging.INFO)
            break
        # 2. メーカー名から自動で探す
        if slug:
            for ext in constants.LOGO_EXTENSIONS:
                path = base / f"{slug}{ext}"
                if path.is_file():
                    return path
        # 3. どれにも当たらないとき
        if item.fallback:
            path = base / item.fallback
            if path.is_file():
                return path
            self._warn_once("logo:__fallback__", f"logo.fallback のロゴファイルが見つかりません: {path}", logging.INFO)
        self._warn_once(f"logo:{make}",
                        f"メーカー「{make or '不明'}」のロゴがありません（{base / (slug or '?')}.png を置くとロゴが入ります）",
                        logging.INFO)
        return None

    def _logo(self, item: LogoItem, make: str) -> Optional[Image.Image]:
        """部品に使うロゴの画像（RGBA）を返す。開いた画像は覚えておき、2枚目からは開き直さない。"""
        path = self.select_logo(item, make)
        if path is None:
            return None
        if path not in self._logos:
            try:
                with Image.open(path) as img:
                    self._logos[path] = img.convert("RGBA")
            except OSError as e:
                self._warn_once(f"logo-open:{path}", f"ロゴを開けません: {path} ({e})")
                return None
        return self._logos[path]

    # ------------------------------------------------------------------
    # テンプレートに入れる値
    # ------------------------------------------------------------------
    def _use_35mm_focal_length(self, make: str) -> bool:
        """focal_length.equivalent_35mm のどれかが メーカー名に含まれていれば True（大文字小文字は区別しない）。"""
        make_l = make.lower()
        return bool(make_l) and any(m.lower() in make_l for m in self.spec.focal_length.equivalent_35mm)

    @staticmethod
    def _crop_factor(meta: PhotoMetadata) -> Optional[float]:
        """換算値 ÷ 実焦点距離（Nikon DX なら約1.5、FX なら1.0）。どちらかが無ければ None。"""
        try:
            real = float(meta.focal_length)
            equiv = float(meta.focal_length_35mm)
        except (TypeError, ValueError):
            return None
        return equiv / real if real > 0 and equiv > 0 else None

    def _focal_length_text(self, meta: PhotoMetadata) -> str:
        """{focal_length_text}: 単位付きの焦点距離。必要なら35mm換算を付ける。

        - focal_length.equivalent_35mm のメーカー（スマホなど）: 換算値だけ（"24mm"）
        - focal_length.show_equivalent:
            crop（既定）: 35mmより小さいセンサー（Nikon DX など）だけ "35mm (52.5mm)"。FX は "35mm"
            always: 換算値があれば常に付ける / never: 付けない
        """
        cfg = self.spec.focal_length
        if meta.focal_length_35mm and self._use_35mm_focal_length(meta.make):
            return f"{meta.focal_length_35mm}mm"
        plain = f"{meta.focal_length}mm"
        if not meta.focal_length_35mm or cfg.show_equivalent == "never":
            return plain
        if cfg.show_equivalent != "always":
            factor = self._crop_factor(meta)
            if factor is None or factor < constants.CROP_FACTOR_THRESHOLD:
                return plain
        return cfg.equivalent_format.format_map(
            _SafeDict(focal_length=meta.focal_length, focal_length_35mm=meta.focal_length_35mm))

    @staticmethod
    def _exposure_bias_text(meta: PhotoMetadata) -> str:
        """{exposure_bias_text}: 単位付きの露出補正。現像で補正した写真は、右に合計を付ける（"+0.3EV (+1.3EV)"）。"""
        text = f"{meta.exposure_bias}EV"
        return f"{text} ({meta.exposure_total}EV)" if meta.exposure_total else text

    def _date_text(self, meta: PhotoMetadata) -> str:
        """{date}: 撮影日。書き方は date.format。撮影日が無ければ ""。"""
        raw = (meta.date_taken or "").strip()
        if not raw:
            return ""
        try:
            # "2026:12:24 10:15:30"（後ろに .123 や +09:00 が付く場合もある）
            parsed = datetime.strptime(raw[:19], "%Y:%m:%d %H:%M:%S")
        except ValueError:
            try:
                parsed = datetime.strptime(raw[:10], "%Y:%m:%d")
            except ValueError:
                return raw
        return parsed.strftime(self.spec.date.format)

    def template_values(self, meta: PhotoMetadata) -> _SafeDict:
        """テンプレートの {camera} などに入れる値。"""
        values = _SafeDict(asdict(meta))
        values["focal_length_text"] = self._focal_length_text(meta)
        values["exposure_bias_text"] = self._exposure_bias_text(meta)
        values["date"] = self._date_text(meta)
        # focal_length.equivalent_35mm に書いたメーカー（スマホなど）は、{focal_length} を35mm換算にする
        if meta.focal_length_35mm and self._use_35mm_focal_length(meta.make):
            values["focal_length"] = meta.focal_length_35mm
        return values

    @property
    def geocoder(self) -> Optional[ReverseGeocoder]:
        """地名を求める逆ジオコーダー。{location} を使わない・location.enabled: false なら None。"""
        cfg = self.spec.location
        if not cfg.enabled or not self.spec.uses("location"):
            return None
        if self._geocoder is None:
            self._geocoder = ReverseGeocoder(
                cache_file=self._resolve_path(cfg.cache_file) if cfg.cache_file else None,
                language=cfg.language, fmt=cfg.format, zoom=cfg.zoom,
            )
        return self._geocoder

    def with_location(self, meta: PhotoMetadata) -> PhotoMetadata:
        """meta.location に、位置情報から求めた地名を入れたものを返す。位置情報が無い・求められなければそのまま。"""
        geocoder = self.geocoder
        lat, lon = meta.gps_latitude, meta.gps_longitude
        if geocoder is None or meta.location or lat is None or lon is None or (lat == 0 and lon == 0):
            return meta
        try:
            place = geocoder.lookup(lat, lon)
        except Exception as e:  # noqa: BLE001  地名が無くてもフレームは作る
            logger.warning("地名を求められませんでした: %s", e)
            return meta
        return replace(meta, location=place) if place else meta

    def with_exposure_total(self, path: Path, meta: PhotoMetadata) -> PhotoMetadata:
        """NX Studio で露出補正をかけて書き出した写真なら、撮影時の補正との合計を入れたものを返す。それ以外はそのまま。"""
        if not self.spec.uses("exposure_bias_text") and not self.spec.uses("exposure_total"):
            return meta
        base_dir = self.app_config.get("directories.base") if self.app_config is not None else None
        if not base_dir or not is_exported_by_nx_studio(meta.software):
            return meta
        if self._gain_finder is None:
            self._gain_finder = ExposureGainFinder(Path(base_dir), self.app_config.get_file_extensions()["raw"])
        gain = self._gain_finder.gain(path, meta.date_taken)
        if not gain:
            return meta
        return replace(meta, exposure_total=ExifConverter.to_exposure_bias(float(meta.exposure_bias) + gain))

    # ------------------------------------------------------------------
    # 描画・保存
    # ------------------------------------------------------------------
    def layout(self, size: Tuple[int, int], meta: PhotoMetadata) -> FrameLayout:
        """写真の大きさ size のときの、部品の位置（描かない）。"""
        return self.layouter.layout(size[0], size[1], self.template_values(meta), meta.make)

    def compose(self, img: Image.Image, meta: PhotoMetadata, name: str = "") -> Image.Image:
        """RGB の画像 img にフレームと撮影データを付けた画像を返す（保存はしない）。"""
        return self.compose_checked(img, meta, name)[0]

    def compose_checked(self, img: Image.Image, meta: PhotoMetadata,
                        name: str = "") -> Tuple[Image.Image, List[str]]:
        """compose() と同じ画像と、配置の警告（余白からはみ出したブロックなど）を返す。プレビューにも使う。"""
        result = self.layout(img.size, meta)
        if result.reference != max(img.size):
            logger.debug("基準の長さ: %d px（長辺 %d px、%s）", result.reference, max(img.size), name)
        background = self.spec.color(self.spec.background)
        canvas = Image.new("RGB", result.canvas_size, background)
        # 回したブロックは周りの余白ごと貼るので、写真とほかの部品より先に貼る（余白で写真や文字を隠さないように）
        for part in result.rotated():
            canvas.paste(_draw_rotated(part, background), (part.x - ROTATE_PAD, part.y - ROTATE_PAD))
        canvas.paste(img, result.image_box[:2])
        for part in result.parts:
            if not isinstance(part, PlacedRotated):
                _draw_part(canvas, part)
        return canvas, result.warnings

    def render(self, path: Path, meta: PhotoMetadata) -> Path:
        """1枚にフレームを付けて保存し、出力ファイルのパスを返す。失敗したら例外を送出する。"""
        return self.render_checked(path, meta)[0]

    def render_checked(self, path: Path, meta: PhotoMetadata) -> Tuple[Path, List[str]]:
        """render() と同じく保存し、出力ファイルのパスと配置の警告を返す。"""
        with Image.open(path) as img:
            # 色空間（Adobe RGB / Display P3 など）を出力にも引き継ぐため、ICC プロファイルを控えておく。
            # RGB 以外（CMYK・グレースケール等）は RGB に変換するため、元のプロファイルは使えない
            icc_profile = img.info.get("icc_profile") if img.mode in ("RGB", "RGBA", "RGBX") else None
            img = ImageOps.exif_transpose(img).convert("RGB")
        canvas, warnings = self.compose_checked(img, meta, path.name)

        out_path = self.output_path(path)
        out_path.parent.mkdir(exist_ok=True, parents=True)
        save_options = {"quality": self.spec.output.quality, "subsampling": self.spec.output.subsampling}
        if icc_profile:
            save_options["icc_profile"] = icc_profile
        canvas.save(out_path, "JPEG", **save_options)
        return out_path, warnings

    def _process_one(self, path: Path, meta: PhotoMetadata, current: int, total: int, events: "FrameEvents") -> bool:
        """1枚を処理して結果を通知する。失敗しても例外は出さず False を返す（残りの写真を続けるため）。"""
        try:
            out_path, warnings = self.render_checked(path, meta)
        except Exception as e:
            _notify_failed(events, path, e)
            return False
        _notify_done(events, path, out_path, current, total, warnings)
        return True

    # ------------------------------------------------------------------
    # 一括処理
    # ------------------------------------------------------------------
    def _target_files(self, target: Path) -> List[Path]:
        """処理対象の写真（ファイル1つ、またはフォルダ直下の JPEG・PNG）。

        RAW（NEF など）は Pillow で開くと埋め込みの小さなプレビュー画像などになり、
        まともなフレーム画像を作れないため対象にしない。
        """
        if not target.exists():
            raise FileNotFoundError(constants.ERROR_MESSAGES["directory_not_found"].format(target))
        files = [target] if target.is_file() else [f for f in target.iterdir() if f.is_file()]

        extensions = set(constants.JPEG_EXTENSIONS)
        if self.app_config is not None:
            extensions = set(self.app_config.get_file_extensions()["jpeg"])
        extensions |= constants.FRAME_EXTRA_EXTENSIONS
        return [f for f in files if f.suffix.lower() in extensions]

    def output_path(self, path: Path) -> Path:
        """写真 path のフレーム付き画像の保存先（元の写真と同じフォルダの output.dir の中）。"""
        return path.parent / self.spec.output.dir / f"{self.spec.output.prefix}{path.stem}.jpg"

    def _overwrite_existing(self) -> bool:
        """作成済みのフレーム付き画像も作り直すか。config.json の frame.overwrite_existing（既定 false）。"""
        if self.app_config is None:
            return False
        return bool(self.app_config.get("frame.overwrite_existing", False))

    def is_up_to_date(self, path: Path) -> bool:
        """フレーム付き画像が既にあり、元の写真とレイアウト設定（YAML）のどちらよりも新しいか。

        to_note には前回までの写真も残っているため、作成済みのものを毎回作り直さないよう飛ばす。
        YAML を書き換えた後は、YAML の方が新しくなるので自動で作り直す。
        """
        out_path = self.output_path(path)
        try:
            made = out_path.stat().st_mtime
            return made >= path.stat().st_mtime and made >= self.config_path.stat().st_mtime
        except OSError:
            return False

    def _workers(self) -> int:
        """並列に処理するプロセス数。config.json の frame.workers（1 なら並列にしない）。"""
        value = self.app_config.get("frame.workers") if self.app_config is not None else None
        if value in (None, ""):
            return _default_workers()
        try:
            return max(1, int(value))
        except (TypeError, ValueError):
            logger.warning("frame.workers の値が不正なため既定値を使います: %r", value)
            return _default_workers()

    def run(self, target: Path, workers: Optional[int] = None, events: Optional["FrameEvents"] = None) -> int:
        """target の写真すべてにフレームを付け、成功した枚数を返す。

        フレーム付き画像が作成済みの写真は飛ばす（is_up_to_date を参照）。飛ばした枚数は last_skipped に入る。

        Args:
            workers: 並列に処理するプロセス数。None なら _workers() の値
            events: 進み具合などの通知先。None なら通知しない
        """
        events = events or FrameEvents()
        valid_files = self._target_files(target)
        self.last_skipped = 0
        if valid_files and not self._overwrite_existing():
            skipped = [f for f in valid_files if self.is_up_to_date(f)]
            if skipped:
                self.last_skipped = len(skipped)
                logger.info("フレーム付き画像が作成済みのため飛ばす写真: %d 枚", len(skipped))
                events.skipped_existing(skipped)
                skipped_set = set(skipped)
                valid_files = [f for f in valid_files if f not in skipped_set]
                if not valid_files:
                    return 0
        if not valid_files:
            logger.warning("有効な画像ファイルが見つかりません: %s", target, extra=ON_SCREEN)
            events.no_files(target)
            return 0

        # exiftool の起動回数を減らすため、メタデータは1回でまとめて取得する
        logger.info("メタデータ一括取得開始: %d ファイル", len(valid_files))
        events.reading_metadata(valid_files)
        metadata_map = self.exif_reader.get_photo_metadata_batch(valid_files)

        jobs: List[Tuple[Path, PhotoMetadata]] = []
        for file_path in valid_files:
            meta = metadata_map.get(path_key(file_path))
            if not meta:
                logger.warning("メタデータが取得できません: %s", file_path.name, extra=ON_SCREEN)
                events.no_metadata(file_path)
                continue
            jobs.append((file_path, self.with_exposure_total(file_path, meta)))

        if jobs and self.geocoder is not None:
            # 地名はネットワークに問い合わせるため（1秒に1回まで）、並列処理の前にまとめて求める
            logger.info("撮影地の地名を調べます: %d 枚", len(jobs))
            jobs = [(p, self.with_location(meta)) for p, meta in jobs]

        total = len(jobs)
        workers = workers or self._workers()
        if workers > 1 and len(jobs) > 1:
            success_count = self._run_parallel(jobs, total, min(workers, len(jobs)), events)
        else:
            success_count = sum(
                self._process_one(p, meta, i, total, events) for i, (p, meta) in enumerate(jobs, 1)
            )

        logger.info("画像処理完了: %d/%d ファイル", success_count, len(valid_files))
        return success_count

    def _run_parallel(self, jobs: List[Tuple[Path, PhotoMetadata]], total: int, workers: int,
                      events: "FrameEvents") -> int:
        """複数のプロセスで並列に処理する。

        プロセスを起動できない・途中で落ちた場合は、終わっていない写真を1枚ずつの処理でやり直す。
        """
        logger.info("フレーム付与を %d プロセスで並列実行します", workers)
        success_count = 0
        done = 0
        retry: List[Tuple[Path, PhotoMetadata]] = []
        pending = dict(enumerate(jobs))
        try:
            with ProcessPoolExecutor(
                max_workers=workers, initializer=_init_worker, initargs=(str(self.config_path), self.font_family)
            ) as pool:
                futures = {pool.submit(_render_in_worker, p, meta): i for i, (p, meta) in pending.items()}
                for future in as_completed(futures):
                    path, meta = pending.pop(futures[future])
                    try:
                        out_path, warnings = future.result()
                    except BrokenProcessPool:
                        retry.append((path, meta))
                        continue
                    except Exception as e:
                        done += 1
                        _notify_failed(events, path, e)
                        continue
                    done += 1
                    _notify_done(events, path, out_path, done, total, warnings)
                    success_count += 1
        except Exception as e:
            logger.warning("並列処理を続けられないため、残りを1枚ずつ処理します: %s", e)
        retry.extend(pending.values())

        if retry:
            logger.warning("並列処理で終わらなかった %d 枚を1枚ずつ処理します", len(retry))
            for p, meta in retry:
                done += 1
                success_count += self._process_one(p, meta, done, total, events)
        return success_count


#: 回したブロックを描く画像の周りに足す余白（px）。行の高さからはみ出す文字（アクセント記号など）が欠けないように
ROTATE_PAD = 8


def _draw_part(canvas: Image.Image, part: Part, dx: int = 0, dy: int = 0) -> None:
    """位置付きの部品を1つ描く（(dx, dy) だけずらす）。"""
    x, y = part.x + dx, part.y + dy
    if isinstance(part, PlacedLogo):
        canvas.paste(part.image, (x, y), part.image)
    elif isinstance(part, PlacedIcon):
        pin = _location_pin(part.height, part.color)
        canvas.paste(pin, (x, y), pin)
    elif isinstance(part, PlacedText):
        ImageDraw.Draw(canvas).text((x, y), part.text, fill=part.color, font=part.font)


def _draw_rotated(block: PlacedRotated, background: str) -> Image.Image:
    """回したブロックを、背景色の画像に横書きで描いてから回す（周りに ROTATE_PAD の余白を付けたまま返す）。"""
    w, h = block.size
    image = Image.new("RGB", (w + 2 * ROTATE_PAD, h + 2 * ROTATE_PAD), background)
    for part in block.parts:
        _draw_part(image, part, ROTATE_PAD, ROTATE_PAD)
    turn = Image.Transpose.ROTATE_90 if block.angle == 90 else Image.Transpose.ROTATE_270
    return image.transpose(turn)


def _location_pin(height: int, color: str) -> Image.Image:
    """位置のアイコン（地図のピン）。height px の RGBA 画像。4倍の大きさで描いてから縮小し、ふちを滑らかにする。"""
    k = 4
    h = height * k
    w = int(h * 0.72)
    r = w // 2
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 頭の円と、下に向かってとがる三角形
    d.ellipse((0, 0, w - 1, w - 1), fill=color)
    d.polygon([(w * 0.08, r * 1.35), (w * 0.92, r * 1.35), (w / 2, h - 1)], fill=color)
    # 真ん中の穴（透明にする）
    hole = r * 0.42
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).ellipse((r - hole, r - hole, r + hole, r + hole), fill=255)
    img.putalpha(Image.composite(Image.new("L", (w, h), 0), img.getchannel("A"), mask))
    return img.resize((max(1, w // k), height), Image.Resampling.LANCZOS)


class FrameEvents:
    """一括処理（ImageProcessor.run）の進み具合の通知先。既定では何もしない。

    画面に表示する場合はこのクラスを継承して、必要なメソッドだけを上書きする（_ConsoleFrameEvents を参照）。
    """

    def no_files(self, target: Path) -> None:
        """対象の写真が1枚も無かった。"""

    def skipped_existing(self, files: List[Path]) -> None:
        """フレーム付き画像が作成済みのため、これらの写真は飛ばす。"""

    def reading_metadata(self, files: List[Path]) -> None:
        """対象の写真（files）が決まり、メタデータの一括取得を始める。"""

    def no_metadata(self, path: Path) -> None:
        """この写真のメタデータを取得できなかったため、処理しない。"""

    def done(self, path: Path, out_path: Path, current: int, total: int) -> None:
        """1枚にフレームを付けた（current 枚目 / total 枚）。"""

    def failed(self, path: Path, error: Exception) -> None:
        """1枚の処理に失敗した。"""


def _notify_done(events: FrameEvents, path: Path, out_path: Path, current: int, total: int,
                 warnings: Sequence[str] = ()) -> None:
    events.done(path, out_path, current, total)
    logger.info("画像処理完了: %s -> %s", path.name, out_path)
    # 並列処理では別のプロセスで作るので、警告は結果と一緒に受け取ってここで出す
    for warning in warnings:
        logger.warning("フレームの配置 (%s): %s", path.name, warning)


def _notify_failed(events: FrameEvents, path: Path, error: Exception) -> None:
    logger.error("画像処理エラー (%s): %s", path.name, error, exc_info=error, extra=ON_SCREEN)
    events.failed(path, error)


# 並列処理用のプロセスごとに1つだけ作る ImageProcessor（YAML の読み込みを写真ごとに繰り返さないため）
_worker_processor: Optional[ImageProcessor] = None


def _init_worker(config_path: str, font_family: str = "") -> None:
    global _worker_processor
    # 並列処理用のプロセスでも、警告（フォントの代わりなど）を同じログ・画面の形式で出す
    setup_logging()
    _worker_processor = ImageProcessor(Path(config_path), font_family=font_family)


def _render_in_worker(path: Path, meta: PhotoMetadata) -> Tuple[Path, List[str]]:
    assert _worker_processor is not None
    return _worker_processor.render_checked(path, meta)


# ------------------------------------------------------------------
# ステップの入口（画面表示つき）
# ------------------------------------------------------------------
TITLE = "フレーム付与処理"


class _ConsoleFrameEvents(FrameEvents):
    """一括処理の進み具合を画面に表示する（写真1枚ごと）。"""

    def __init__(self) -> None:
        self.progress: Optional[console.Progress] = None

    def no_files(self, target: Path) -> None:
        console.message("有効な画像ファイルが見つかりません。")

    def skipped_existing(self, files: List[Path]) -> None:
        console.message(f"フレーム付き画像が作成済みの {len(files)} 枚は飛ばします。")

    def reading_metadata(self, files: List[Path]) -> None:
        console.message(f"メタデータを読み取り中...（{len(files)} 枚）")
        self.progress = console.Progress("フレームを付与", len(files), [p.name for p in files])

    def no_metadata(self, path: Path) -> None:
        if self.progress:
            self.progress.item(path.name, "メタデータが取得できないためスキップ", problem=True)

    def done(self, path: Path, out_path: Path, current: int, total: int) -> None:
        if self.progress:
            self.progress.item(path.name, f"完了 → {out_path.name}")

    def failed(self, path: Path, error: Exception) -> None:
        if self.progress:
            self.progress.item(path.name, f"失敗（{error}）", problem=True)

    def finish(self) -> None:
        if self.progress:
            self.progress.finish()

    def abort(self) -> None:
        if self.progress:
            self.progress.abort()


def run_frame_processing(target_dir: Path, yaml_config: str, app_config=None) -> bool:
    """フレーム付与処理の入口。進み具合とまとめを画面に表示し、1枚以上フレームを付けられたら True。

    Args:
        target_dir: 写真のあるフォルダ（直下のファイルだけを処理する）
        yaml_config: フレームのレイアウト設定（YAML）のパス
        app_config: ConfigManager（config.json）
    """
    started = console.step_start(TITLE)

    events = _ConsoleFrameEvents()
    try:
        processor = ImageProcessor(Path(yaml_config).resolve(), app_config=app_config)
        try:
            success_count = processor.run(target_dir, events=events)
        except BaseException:
            events.abort()
            raise
        events.finish()

        console.summary_start()
        console.item(f"フレーム付与完了: {success_count} ファイル")
        if processor.last_skipped:
            console.item(f"作成済みのため飛ばした写真: {processor.last_skipped} 枚"
                         "（すべて作り直す場合は config.json の frame.overwrite_existing を true に）")
        console.step_end(TITLE, started)
        console.result(FrameResult(created=success_count, skipped=processor.last_skipped))
        # 新しく作る写真が無く、すべて作成済みだった場合も、やるべきことは済んでいるので成功とする
        return success_count > 0 or processor.last_skipped > 0

    except FileNotFoundError as e:
        logger.error("ファイル不見エラー: %s", e, extra=ON_SCREEN)
        console.error(str(e))
        return False
    except FrameSpecError as e:
        logger.error("フレームの設定エラー: %s", e, extra=ON_SCREEN)
        console.error(str(e))
        return False
    except Exception as e:
        logger.error("フレーム処理エラー: %s", e, exc_info=True, extra=ON_SCREEN)
        console.error(f"フレーム処理中に予期しないエラーが発生しました: {e}", blank_line_before=True)
        return False


if __name__ == "__main__":
    setup_logging()

    if len(sys.argv) < 2:
        print("使用法: python -m photoworkflow_gui.core.frame_processor <image_path_or_dir> [config_path]")
        sys.exit(1)

    input_path = Path(sys.argv[1]).resolve()
    conf_path = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else APP_DIR / "frames" / "standard.yaml"

    try:
        cli_events = _ConsoleFrameEvents()
        try:
            ImageProcessor(conf_path).run(input_path, events=cli_events)
        except BaseException:
            cli_events.abort()
            raise
        cli_events.finish()
    except Exception as e:
        logger.error("エラー: %s", e, exc_info=True)
        print(f"エラー: {e}")
        sys.exit(1)
