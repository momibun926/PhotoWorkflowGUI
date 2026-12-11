"""フレーム付与: フレームのレイアウト計算と、フレーム付き画像の出力。"""

from pathlib import Path
from unittest import mock

import pytest
from PIL import Image, ImageCms, ImageColor, ImageDraw

from conftest import FIXTURES, FRAMES, ROOT, requires_exiftool, write_jpeg
from photoworkflow_gui.core.exiftool_client import path_key
from photoworkflow_gui.core.frame_processor import ImageProcessor
from photoworkflow_gui.core.frame_spec import parse_aspect

# 描画のテストは利用者が好みで変える frames/ ではなく、tests/fixtures/ の固定したコピーを使う
STANDARD = FIXTURES / "standard.yaml"


@pytest.fixture
def processor():
    return ImageProcessor(STANDARD)


def _with_metadata(processor, files, meta):
    """exiftool を使わずに、全ファイルに meta を返すようにする。"""
    fake = mock.Mock(get_photo_metadata_batch=lambda paths: {path_key(p): meta for p in files})
    return mock.patch.object(type(processor), "exif_reader", mock.PropertyMock(return_value=fake))


def _edited(tmp_path, base, edit, name="t.yaml"):
    """base の YAML を edit(data) で書き換えた ImageProcessor。"""
    import yaml

    data = yaml.safe_load(base.read_text(encoding="utf-8"))
    edit(data)
    path = tmp_path / name
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return ImageProcessor(path)


def _margins_processor(tmp_path, margins):
    return _edited(tmp_path, STANDARD, lambda d: d.update(margins=margins))


def test_compute_margins_explicit(tmp_path):
    p = _margins_processor(tmp_path, {"top": "10px", "bottom": 0.1, "left": 0, "right": "5px"})
    assert p.layouter.margins(1000, 500, 1000) == {"top": 10, "bottom": 100, "left": 0, "right": 5}


@pytest.mark.parametrize("fill, expected_top, expected_bottom", [
    ("center", 250, 250), ("bottom", 0, 500), ("top", 500, 0),
])
def test_compute_margins_aspect_adds_height(tmp_path, fill, expected_top, expected_bottom):
    p = _margins_processor(tmp_path, {"aspect": {"ratio": "1:1", "fill": fill}})
    m = p.layouter.margins(1000, 500, 1000)
    assert (m["top"], m["bottom"], m["left"], m["right"]) == (expected_top, expected_bottom, 0, 0)


def test_compute_margins_portrait_ratio(tmp_path):
    """縦写真だけ別の比率（portrait）にできる。横幅が足りなければ左右に足す。"""
    p = _margins_processor(tmp_path, {"aspect": {"ratio": "1:1", "portrait": "4:5"}})
    m = p.layouter.margins(600, 1000, 1000)
    assert (m["left"], m["right"], m["top"], m["bottom"]) == (100, 100, 0, 0)


def test_fonts_and_logo_resolved_from_other_folder(tmp_path, monkeypatch, processor):
    """起動したフォルダに関係なく、同梱のフォントとロゴを使う。"""
    monkeypatch.chdir(tmp_path)
    assert processor.fonts.find("Rubik", 400).path == ROOT / "fonts" / "Rubik-Regular.ttf"
    assert processor.fonts.find("rubik", 300).path == ROOT / "fonts" / "Rubik-Light.ttf"  # 大文字小文字は区別しない
    assert processor._resolve_path("logos") == FIXTURES / "logos"


def test_missing_font_family_uses_default_and_warns_once(tmp_path, caplog):
    p = _edited(tmp_path, STANDARD, lambda d: d["fonts"].update(bold={"family": "No Such Font", "weight": 700}))
    for _ in range(3):
        font = p._font("bold", 20)
    assert font is not None
    warnings = [r for r in caplog.records if "No Such Font" in r.getMessage()]
    assert len(warnings) == 1


def test_nearest_weight_is_used(tmp_path):
    p = _edited(tmp_path, STANDARD, lambda d: d["fonts"].update(bold={"family": "Rubik", "weight": 700}))
    assert p.fonts.find("Rubik", 700).path.name == "Rubik-Regular.ttf"
    assert p._font("bold", 20).getname() == ("Rubik", "Regular")


@pytest.mark.parametrize("yaml_name", ["standard.yaml", "black.yaml", "top_bottom.yaml", "custom_example.yaml"])
def test_render_each_bundled_layout(tmp_path, sample_meta, yaml_name):
    p = ImageProcessor(FRAMES / yaml_name)
    src = write_jpeg(tmp_path / "p.jpg", size=(1500, 1000))
    out = p.render(src, sample_meta)
    assert out.parent == tmp_path / p.spec.output.dir
    assert out.name == f"{p.spec.output.prefix}p.jpg"
    w, h = Image.open(out).size
    assert w >= 1500 and h > 1000


def test_render_keeps_icc_profile_for_rgb(tmp_path, processor, sample_meta):
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB")).tobytes()
    out = processor.render(write_jpeg(tmp_path / "p.jpg", icc_profile=icc), sample_meta)
    assert Image.open(out).info.get("icc_profile") == icc


def test_render_grayscale_has_no_profile(tmp_path, processor, sample_meta):
    out = processor.render(write_jpeg(tmp_path / "g.jpg", mode="L"), sample_meta)
    assert Image.open(out).mode == "RGB"
    assert not Image.open(out).info.get("icc_profile")


def test_unknown_template_key_becomes_empty(tmp_path, sample_meta):
    p = _edited(tmp_path, STANDARD, lambda d: d["blocks"][1]["items"][0].update(text="{camera} {no_such_key}"))
    assert p.render(write_jpeg(tmp_path / "p.jpg"), sample_meta).exists()


def test_run_skips_raw_and_counts(tmp_path, processor, sample_meta):
    jpg = write_jpeg(tmp_path / "a.jpg")
    png = tmp_path / "b.png"
    Image.new("RGB", (300, 200)).save(png)
    (tmp_path / "c.nef").write_bytes(b"raw")
    (tmp_path / "d.txt").write_text("x")
    with _with_metadata(processor, [jpg, png], sample_meta):
        assert processor.run(tmp_path, workers=1) == 2
    outputs = sorted(f.name for f in (tmp_path / processor.spec.output.dir).iterdir())
    assert outputs == sorted([f"{processor.spec.output.prefix}a.jpg", f"{processor.spec.output.prefix}b.jpg"])


def test_run_parallel_matches_sequential(tmp_path, sample_meta):
    folders = {}
    for workers in (1, 3):
        folder = tmp_path / f"w{workers}"
        folder.mkdir()
        files = [write_jpeg(folder / f"p{i}.jpg", size=(800, 600), color=(i * 40, 80, 120)) for i in range(4)]
        p = ImageProcessor(STANDARD)
        with _with_metadata(p, files, sample_meta):
            assert p.run(folder, workers=workers) == 4
        out = folder / p.spec.output.dir
        folders[workers] = {f.name: Image.open(f).tobytes() for f in out.iterdir()}
    assert folders[1] == folders[3]


def test_run_parallel_falls_back_when_pool_fails(tmp_path, processor, sample_meta):
    files = [write_jpeg(tmp_path / f"p{i}.jpg") for i in range(3)]
    with _with_metadata(processor, files, sample_meta), \
            mock.patch("photoworkflow_gui.core.frame_processor.ProcessPoolExecutor", side_effect=OSError("no processes")):
        assert processor.run(tmp_path, workers=2) == 3


def test_workers_setting(make_config):
    assert ImageProcessor(STANDARD, app_config=make_config(frame={"workers": 1}))._workers() == 1
    assert ImageProcessor(STANDARD, app_config=make_config(frame={"workers": "x"}))._workers() >= 1


@requires_exiftool
def test_run_frame_processing_end_to_end(tmp_path, make_config):
    from photoworkflow_gui.core.frame_processor import run_frame_processing

    config = make_config(frame={"workers": 1})
    note = tmp_path / "to_note"
    note.mkdir()
    write_jpeg(note / "DSC_0001.jpg", size=(1200, 800), Model="NIKON Z 6_3", FNumber=4, ExposureTime=0.004, ISO=200)
    assert run_frame_processing(note, str(STANDARD), app_config=config)
    assert any((note / ImageProcessor(STANDARD).spec.output.dir).iterdir())


def test_run_notifies_events_without_printing(tmp_path, processor, sample_meta, capsys):
    """一括処理は画面に表示せず、FrameEvents に進み具合を知らせる。"""
    from photoworkflow_gui.core.frame_processor import FrameEvents

    ok = write_jpeg(tmp_path / "ok.jpg")
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"not a jpeg")
    no_meta = write_jpeg(tmp_path / "no_meta.jpg")

    class Recorder(FrameEvents):
        def __init__(self):
            self.log = []

        def reading_metadata(self, files):
            self.log.append(("reading", len(files)))

        def no_metadata(self, path):
            self.log.append(("no_metadata", path.name))

        def done(self, path, out_path, current, total):
            self.log.append(("done", path.name, current, total))

        def failed(self, path, error):
            self.log.append(("failed", path.name))

    events = Recorder()
    fake = mock.Mock(get_photo_metadata_batch=lambda paths: {path_key(ok): sample_meta, path_key(broken): sample_meta})
    with mock.patch.object(type(processor), "exif_reader", mock.PropertyMock(return_value=fake)):
        assert processor.run(tmp_path, workers=1, events=events) == 1
    assert capsys.readouterr().out == ""
    assert events.log[0] == ("reading", 3)
    assert ("no_metadata", "no_meta.jpg") in events.log
    assert ("failed", "broken.jpg") in events.log
    assert any(e[0] == "done" and e[1] == "ok.jpg" and e[3] == 2 for e in events.log)


def _skip_setup(tmp_path, sample_meta, make_config=None, **frame):
    files = [write_jpeg(tmp_path / f"p{i}.jpg") for i in range(3)]
    config = make_config(frame={"workers": 1, **frame}) if make_config else None
    return files, ImageProcessor(STANDARD, app_config=config)


def test_run_skips_photos_already_framed(tmp_path, sample_meta):
    """フレーム付き画像が作成済みの写真は、作り直さずに飛ばす。"""
    files, p = _skip_setup(tmp_path, sample_meta)
    with _with_metadata(p, files, sample_meta):
        assert p.run(tmp_path, workers=1) == 3 and p.last_skipped == 0
    new = write_jpeg(tmp_path / "new.jpg")
    with _with_metadata(p, files + [new], sample_meta):
        assert p.run(tmp_path, workers=1) == 1
    assert p.last_skipped == 3


def test_run_redoes_when_source_or_yaml_is_newer(tmp_path, sample_meta):
    import os
    import shutil

    yaml_copy = tmp_path / "layout.yaml"
    shutil.copy(STANDARD, yaml_copy)
    files = [write_jpeg(tmp_path / f"p{i}.jpg") for i in range(2)]
    p = ImageProcessor(yaml_copy)
    with _with_metadata(p, files, sample_meta):
        p.run(tmp_path, workers=1)
        out_time = p.output_path(files[0]).stat().st_mtime
        os.utime(files[0], (out_time + 10, out_time + 10))      # 元の写真の方が新しい → 作り直す
        assert p.run(tmp_path, workers=1) == 1 and p.last_skipped == 1
        later = max(f.stat().st_mtime for f in tmp_path.rglob("*.jpg")) + 10
        os.utime(yaml_copy, (later, later))                    # レイアウト設定の方が新しい → すべて作り直す
        assert p.run(tmp_path, workers=1) == 2 and p.last_skipped == 0


def test_overwrite_existing_setting(tmp_path, sample_meta, make_config):
    files, p = _skip_setup(tmp_path, sample_meta, make_config, overwrite_existing=True)
    with _with_metadata(p, files, sample_meta):
        p.run(tmp_path, workers=1)
        assert p.run(tmp_path, workers=1) == 3 and p.last_skipped == 0


def test_step_succeeds_when_everything_is_already_framed(tmp_path, sample_meta, capsys):
    from photoworkflow_gui.core.frame_processor import run_frame_processing

    files, p = _skip_setup(tmp_path, sample_meta)
    with _with_metadata(p, files, sample_meta):
        p.run(tmp_path, workers=1)
    with mock.patch.object(ImageProcessor, "exif_reader", mock.PropertyMock(side_effect=AssertionError("読まない"))):
        assert run_frame_processing(tmp_path, str(STANDARD)) is True
    out = capsys.readouterr().out
    assert "フレーム付き画像が作成済みの 3 枚は飛ばします。" in out
    assert "作成済みのため飛ばした写真: 3 枚" in out


# ----------------------------------------------------------------------
# scaling.basis: display（note などで縦・横の文字の見た目をそろえる）
# ----------------------------------------------------------------------
def _scaling_processor(tmp_path, scale, margins=None):
    def edit(data):
        data["margins"] = margins or {"top": 0.01, "bottom": 0.14, "left": 0.01, "right": 0.01}
        data["scale"] = scale

    return _edited(tmp_path, STANDARD, edit, "s.yaml")


def _shown_scale(p, w, h, box=0.8):
    """note の表示: キャンバスを幅 1 に縮小し、縦長は 幅:高さ = box の枠に収める。そのときの倍率。"""
    ref = p.layouter.reference(w, h)
    m = p.layouter.margins(w, h, ref)
    cw, ch = w + m["left"] + m["right"], h + m["top"] + m["bottom"]
    return ref, min(1 / cw, 1 / (box * ch)) if box else 1 / cw


def test_scale_reference_default_is_long_side():
    """scale を書いていない YAML（black.yaml）は長辺が基準。"""
    p = ImageProcessor(FIXTURES / "black.yaml")
    assert p.layouter.reference(4000, 6000) == 6000
    assert p.layouter.reference(6000, 4000) == 6000


def test_scale_reference_display_keeps_landscape(tmp_path):
    p = _scaling_processor(tmp_path, {"basis": "display"})
    assert p.layouter.reference(6000, 4000) == 6000


@pytest.mark.parametrize("box, margins", [
    ("4:5", None),
    (None, None),
    ("4:5", {"top": 0.01, "bottom": 0.14, "left": 0.01, "right": 0.01, "aspect": {"ratio": "3:2", "portrait": "4:5"}}),
])
def test_scale_reference_display_matches_landscape_on_screen(tmp_path, box, margins):
    """表示したときの文字の大きさ（基準 × 表示倍率）が、縦写真でも横写真と同じになる。"""
    p = _scaling_processor(tmp_path, {"basis": "display", "display_box": box}, margins)
    ref_l, s_l = _shown_scale(p, 6000, 4000, parse_aspect(box or "4:5"))
    ref_p, s_p = _shown_scale(p, 4000, 6000, parse_aspect(box or "4:5"))
    assert ref_p < 6000
    assert ref_p * s_p == pytest.approx(ref_l * s_l, rel=0.01)


def test_render_display_portrait_text_smaller(tmp_path):
    """縦写真の下余白（＝文字エリア）が長辺基準より小さくなる。"""
    from photoworkflow_gui.core.exif_utils import PhotoMetadata

    meta = PhotoMetadata("Z50II", "LENS", "35", "100", "1.7", "1/500", "0.0", "A", "NEUTRAL", "AUTO", "")
    src = tmp_path / "port.jpg"
    Image.new("RGB", (400, 600), "gray").save(src)
    heights = {}
    for basis in ("long_side", "display"):
        p = _scaling_processor(tmp_path, {"basis": basis})
        with Image.open(p.render(src, meta)) as out:
            heights[basis] = out.height
    assert heights["display"] < heights["long_side"]


def test_scale_validation(tmp_path):
    with pytest.raises(ValueError, match="scale.basis"):
        _scaling_processor(tmp_path, {"basis": "width"})


# ----------------------------------------------------------------------
# メーカーごとのロゴの切り替え（logo.dir / logo.makers / logo.fallback）
# ----------------------------------------------------------------------
def _logo_processor(tmp_path, logo_cfg, files=("nikon.png", "google.png")):
    logos = tmp_path / "logos"
    logos.mkdir(exist_ok=True)
    for f in files:
        Image.new("RGBA", (100, 50), "red").save(logos / f)
    return _edited(tmp_path, STANDARD, lambda d: d["blocks"][0]["items"][0].update(
        logo={"height": 0.05, **logo_cfg}), "logo.yaml")


def _logo_item(p):
    return p.spec.blocks[0].items[0]


@pytest.mark.parametrize("make, slug", [
    ("NIKON CORPORATION", "nikon"), ("Google", "google"), ("FUJIFILM", "fujifilm"),
    ("OM Digital Solutions", "om"), ("RICOH IMAGING COMPANY, LTD.", "ricoh"), ("", ""),
])
def test_maker_slug(make, slug):
    assert ImageProcessor._maker_slug(make) == slug


def test_select_logo_by_makers(tmp_path):
    p = _logo_processor(tmp_path, {"dir": "logos", "makers": {"nikon": "nikon.png", "google": "google.png"}})
    assert p.select_logo(_logo_item(p), "NIKON CORPORATION").name == "nikon.png"
    assert p.select_logo(_logo_item(p), "Google").name == "google.png"


def test_select_logo_auto_filename(tmp_path):
    """makers に無いメーカーは「メーカー名.png」を自動で探す。"""
    p = _logo_processor(tmp_path, {"dir": "logos"}, files=("fujifilm.png",))
    assert p.select_logo(_logo_item(p), "FUJIFILM").name == "fujifilm.png"


def test_select_logo_missing_and_fallback(tmp_path):
    p = _logo_processor(tmp_path, {"dir": "logos"})
    assert p.select_logo(_logo_item(p), "Canon") is None
    assert p.select_logo(_logo_item(p), "") is None
    p = _logo_processor(tmp_path, {"dir": "logos", "fallback": "nikon.png"})
    assert p.select_logo(_logo_item(p), "Canon").name == "nikon.png"


def test_render_switches_logo_by_make(tmp_path):
    """メーカーによってロゴが入る・入らないが変わる（ロゴの赤い画素で判定）。"""
    from photoworkflow_gui.core.exif_utils import PhotoMetadata

    p = _logo_processor(tmp_path, {"dir": "logos", "makers": {"nikon": "nikon.png"}}, files=("nikon.png",))
    src = tmp_path / "land.jpg"
    Image.new("RGB", (600, 400), "gray").save(src)

    def red_pixels(make):
        meta = PhotoMetadata("Z50II", "LENS", "35", "100", "1.7", "1/500", "0.0", "A", "NEUTRAL", "AUTO", "", make=make)
        with Image.open(p.render(src, meta)) as out:
            rgb = out.convert("RGB")
            return sum(1 for x in range(rgb.width) for y in range(rgb.height)
                       if (lambda c: c[0] > 200 and c[1] < 60 and c[2] < 60)(rgb.getpixel((x, y))))

    assert red_pixels("NIKON CORPORATION") > 0
    assert red_pixels("Canon") == 0


@pytest.mark.parametrize("logo_cfg, message", [
    ({"dir": "logos", "makers": ["nikon"]}, "logo.makers"),
    ({"dir": "logos", "makers": {"nikon": {"file": "n.png"}}}, "logo.makers.nikon"),
    ({"dir": "logos", "size": 3}, "知らないキー"),
])
def test_logo_validation(tmp_path, logo_cfg, message):
    with pytest.raises(ValueError, match=message):
        _logo_processor(tmp_path, logo_cfg)


# ----------------------------------------------------------------------
# focal_length.equivalent_35mm（スマホは35mm換算で表示）
# ----------------------------------------------------------------------
def _equiv_processor(tmp_path, makers):
    import yaml

    data = yaml.safe_load(STANDARD.read_text(encoding="utf-8"))
    data["focal_length"] = {"equivalent_35mm": makers}
    path = tmp_path / "eq.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return ImageProcessor(path)


def test_use_35mm_focal_length(tmp_path):
    p = _equiv_processor(tmp_path, ["google"])
    assert p._use_35mm_focal_length("Google")
    assert not p._use_35mm_focal_length("NIKON CORPORATION")
    assert not p._use_35mm_focal_length("")
    assert not _equiv_processor(tmp_path, [])._use_35mm_focal_length("Google")


def test_render_focal_length_35mm_text(tmp_path, monkeypatch):
    """equivalent_35mm のメーカーは {focal_length} が換算値になり、それ以外は実焦点距離のまま。"""
    from photoworkflow_gui.core.exif_utils import PhotoMetadata

    processor = _equiv_processor(tmp_path, ["google"])

    src = tmp_path / "a.jpg"
    Image.new("RGB", (600, 400), "gray").save(src)
    texts = []
    real_text = ImageDraw.ImageDraw.text

    def spy(self, xy, text, *args, **kwargs):
        texts.append(text)
        return real_text(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", spy)
    base = dict(camera="C", lens="L", focal_length="4.53", iso="28", f_number="1.7", shutter="1/280",
                exposure_bias="0.0", exposure_mode="P", picture_control="-", white_balance="Auto",
                color_temperature="", focal_length_35mm="24")
    processor.render(src, PhotoMetadata(**base, make="Google"))
    assert any(t.startswith("24mm") for t in texts)
    texts.clear()
    processor.render(src, PhotoMetadata(**base, make="NIKON CORPORATION"))
    assert any(t.startswith("4.53mm") for t in texts)


def test_focal_length_validation(tmp_path):
    import yaml

    data = yaml.safe_load(STANDARD.read_text(encoding="utf-8"))
    data["focal_length"] = {"equivalent_35mm": "google"}
    path = tmp_path / "f.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError, match="focal_length.equivalent_35mm"):
        ImageProcessor(path)


# ----------------------------------------------------------------------
# {focal_length_text}（DX は換算を付ける、FX は付けない）
# ----------------------------------------------------------------------
def _focal_meta(focal, equiv, make):
    from photoworkflow_gui.core.exif_utils import PhotoMetadata

    return PhotoMetadata(camera="C", lens="L", focal_length=focal, iso="100", f_number="1.7", shutter="1/500",
                         exposure_bias="0.0", exposure_mode="A", picture_control="-", white_balance="Auto",
                         color_temperature="", focal_length_35mm=equiv, make=make)


@pytest.mark.parametrize("focal, equiv, make, text", [
    ("35", "52.5", "NIKON CORPORATION", "35mm (52.5mm)"),   # DX
    ("35", "35", "NIKON CORPORATION", "35mm"),              # FX
    ("50", "", "NIKON CORPORATION", "50mm"),                # 換算値なし
    ("4.53", "24", "Google", "4.53mm (24mm)"),               # Pixel も DX と同じく換算を付ける
])
def test_focal_length_text_crop(processor, focal, equiv, make, text):
    assert processor._focal_length_text(_focal_meta(focal, equiv, make)) == text


def test_focal_length_text_equivalent_only(tmp_path):
    """equivalent_35mm に書いたメーカーは換算値だけ。"""
    p = _equiv_processor(tmp_path, ["google"])
    assert p._focal_length_text(_focal_meta("4.53", "24", "Google")) == "24mm"


@pytest.mark.parametrize("mode, focal, equiv, text", [
    ("always", "35", "35", "35mm (35mm)"),
    ("never", "35", "52.5", "35mm"),
])
def test_focal_length_text_modes(tmp_path, mode, focal, equiv, text):
    import yaml

    data = yaml.safe_load(STANDARD.read_text(encoding="utf-8"))
    data["focal_length"] = {"show_equivalent": mode}
    path = tmp_path / "f.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    p = ImageProcessor(path)
    assert p._focal_length_text(_focal_meta(focal, equiv, "NIKON CORPORATION")) == text


def test_focal_length_text_format(tmp_path):
    import yaml

    data = yaml.safe_load(STANDARD.read_text(encoding="utf-8"))
    data["focal_length"] = {"equivalent_format": "{focal_length}mm ( {focal_length_35mm}mm )"}
    path = tmp_path / "f.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    assert ImageProcessor(path)._focal_length_text(_focal_meta("35", "52.2", "NIKON")) == "35mm ( 52.2mm )"


def test_focal_length_show_equivalent_validation(tmp_path):
    import yaml

    data = yaml.safe_load(STANDARD.read_text(encoding="utf-8"))
    data["focal_length"] = {"show_equivalent": "dx"}
    path = tmp_path / "f.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError, match="focal_length.show_equivalent"):
        ImageProcessor(path)


# ---- 上下に撮影データを載せるフレーム（top_bottom.yaml / layout.blocks） ----
TOP_BOTTOM = FIXTURES / "top_bottom.yaml"


def _tb_meta(**extra):
    from photoworkflow_gui.core.exif_utils import PhotoMetadata

    base = dict(camera="Z50II", lens="Z DX MC 35mm f/1.7", focal_length="35", focal_length_35mm="52.5", iso="400",
                f_number="1.7", shutter="1/4000", exposure_bias="+1.0", exposure_mode="A", picture_control="HN_SUN",
                white_balance="AUTO", color_temperature="", style="HN_SUN", date_taken="2026:12:24 10:00:00")
    base.update(extra)
    return PhotoMetadata(**base)


def _ink_pixels(img, box, bg):
    """box の中で、フレームの色 bg と見分けがつく点（文字・アイコン）の数。配色を変えても数えられる。"""
    from PIL import ImageChops

    region = img.crop(box)
    diff = ImageChops.difference(region, Image.new("RGB", region.size, bg)).convert("L")
    return sum(diff.point(lambda v: 255 if v > 64 else 0).histogram()[255:])


def test_top_bottom_layout_draws_top_and_bottom_text():
    p = ImageProcessor(TOP_BOTTOM)
    img = p.compose(Image.new("RGB", (1500, 1000), (128, 128, 128)), _tb_meta(location="Chiba, Choshi"))
    w, h = img.size
    m = p.layout((1500, 1000), _tb_meta()).margins
    bg = ImageColor.getrgb(p.spec.background)
    assert img.getpixel((2, 2)) == bg  # フレームの色（YAML の background）
    # 上の余白の左右（カメラ名・レンズ名）
    assert _ink_pixels(img, (0, 0, w // 3, m["top"]), bg) > 0
    assert _ink_pixels(img, (w * 2 // 3, 0, w, m["top"]), bg) > 0
    # 下の余白の左右（撮影データ・地名と撮影日）
    assert _ink_pixels(img, (0, h - m["bottom"], w // 2, h), bg) > 0
    assert _ink_pixels(img, (w * 2 // 3, h - m["bottom"], w, h), bg) > 0


def test_top_bottom_layout_without_gps_hides_location_and_icon():
    p = ImageProcessor(TOP_BOTTOM)
    src = Image.new("RGB", (1500, 1000), (128, 128, 128))
    with_gps = p.compose(src, _tb_meta(location="Chiba, Choshi"))
    without = p.compose(src, _tb_meta())
    w, h = without.size
    bottom = (w * 2 // 3, h - 150, w, h)
    bg = ImageColor.getrgb(p.spec.background)
    # 地名とアイコンが無い分だけ文字の点が減り、撮影日は残る
    assert 0 < _ink_pixels(without, bottom, bg) < _ink_pixels(with_gps, bottom, bg)


@pytest.mark.parametrize("raw, fmt, expected", [
    ("2026:12:24 10:00:00", None, "2026-12-24"),
    ("2026:12:24 10:00:00+09:00", "%Y.%m.%d", "2026.12.24"),
    ("", None, ""),
])
def test_date_text(tmp_path, raw, fmt, expected):
    def edit(data):
        # fmt が None なら date を書かない（既定の書き方 "%Y-%m-%d" になる）
        data.pop("date", None)
        if fmt:
            data["date"] = {"format": fmt}

    assert _edited(tmp_path, TOP_BOTTOM, edit)._date_text(_tb_meta(date_taken=raw)) == expected


def test_with_location_only_for_layouts_using_it(tmp_path):
    p = _edited(tmp_path, TOP_BOTTOM, lambda d: d["location"].update(cache_file=str(tmp_path / "cache.json")))
    with mock.patch("photoworkflow_gui.core.reverse_geocoder.ReverseGeocoder.lookup", return_value="Chiba, Choshi"):
        assert p.with_location(_tb_meta(gps_latitude=35.73, gps_longitude=140.83)).location == "Chiba, Choshi"
        assert p.with_location(_tb_meta()).location == ""                      # 位置情報なし
        assert p.with_location(_tb_meta(gps_latitude=0.0, gps_longitude=0.0)).location == ""  # 0,0 は無効
    # {location} を使わないフレームでは地名を調べない
    assert ImageProcessor(STANDARD).geocoder is None


def test_run_fills_location_before_rendering(tmp_path):
    p = _edited(tmp_path, TOP_BOTTOM, lambda d: d["location"].update(cache_file=str(tmp_path / "cache.json")))
    src = write_jpeg(tmp_path / "a.jpg")
    meta = _tb_meta(gps_latitude=35.73, gps_longitude=140.83)
    rendered = []
    with _with_metadata(p, [src], meta), \
            mock.patch("photoworkflow_gui.core.reverse_geocoder.ReverseGeocoder.lookup", return_value="Chiba, Choshi"), \
            mock.patch.object(ImageProcessor, "render_checked",
                              lambda self, path, m: (rendered.append(m) or path, [])):
        assert p.run(tmp_path, workers=1) == 1
    assert rendered[0].location == "Chiba, Choshi"


def test_blocks_validation(tmp_path):
    with pytest.raises(ValueError, match="area"):
        _edited(tmp_path, TOP_BOTTOM, lambda d: d["blocks"][0].update(area="middle"))


def test_step_reports_legacy_frame_clearly(tmp_path, capsys):
    from photoworkflow_gui.core.frame_processor import run_frame_processing

    legacy = tmp_path / "old.yaml"
    legacy.write_text("fonts: {}\nlayout: {top: x, bottom: y}\noutput: {dir_name: x}\n", encoding="utf-8")
    assert run_frame_processing(tmp_path, str(legacy)) is False
    assert "古い書き方" in capsys.readouterr().out


def test_run_logs_layout_warnings_with_file_name(tmp_path, caplog):
    p = _edited(tmp_path, FIXTURES / "right_bottom.yaml", lambda d: d["margins"].update(right=0.05))
    src = write_jpeg(tmp_path / "narrow.jpg")
    with _with_metadata(p, [src], _tb_meta()), caplog.at_level("WARNING"):
        assert p.run(tmp_path, workers=1) == 1
    messages = [r.getMessage() for r in caplog.records if "フレームの配置" in r.getMessage()]
    assert messages and "narrow.jpg" in messages[0] and "右の余白" in messages[0]


def test_rotated_block_is_drawn_without_covering_the_photo():
    from photoworkflow_gui.core.exif_utils import PhotoMetadata

    p = ImageProcessor(FIXTURES / "vertical_sides.yaml")
    meta = PhotoMetadata(camera="Z 6III", lens="NIKKOR Z 24-70mm f/4 S", focal_length="35", iso="200",
                         f_number="4.0", shutter="1/250", exposure_bias="+0.3", exposure_mode="A",
                         picture_control="", white_balance="Auto", color_temperature="",
                         date_taken="2026:12:24 10:15:30")
    photo = Image.new("RGB", (1500, 1000), (200, 30, 30))
    out = p.compose(photo, meta)
    layout = p.layout(photo.size, meta)
    left, top, right, bottom = layout.image_box
    assert out.crop(layout.image_box).getcolors() == [(1500 * 1000, (200, 30, 30))]   # 写真はそのまま
    for block in layout.rotated():
        w, h = block.outer_size
        region = out.crop((block.x, block.y, block.x + w, block.y + h)).convert("L")
        assert region.getextrema()[0] < 128                  # 文字（濃い色）が描かれている
        # 縦長の範囲に描かれている（回してある）
        assert h > w


# ---- 画面で選ぶフォント（J6） ----
def _families(processor):
    layout = processor.layout((1500, 1000), _tb_meta(location="Chiba, Choshi"))
    return {t.font.getname()[0] for t in layout.texts()}


def test_font_family_replaces_every_font():
    assert _families(ImageProcessor(TOP_BOTTOM)) == {"Sofia Sans"}
    p = ImageProcessor(TOP_BOTTOM, font_family="Rubik")
    assert p.font_family == "Rubik"
    assert _families(p) == {"Rubik"}
    assert {r.weight for r in p.spec.fonts.values()} == {300}   # 太さはフレームのまま（近い太さを使う）


def test_font_family_from_app_config():
    config = mock.Mock()
    config.get = lambda key, default=None: {"frame.font": "Rubik"}.get(key, default)
    assert _families(ImageProcessor(TOP_BOTTOM, app_config=config)) == {"Rubik"}
    config.get = lambda key, default=None: {"frame.font": ""}.get(key, default)
    assert _families(ImageProcessor(TOP_BOTTOM, app_config=config)) == {"Sofia Sans"}


def test_unknown_font_family_keeps_frame_fonts(caplog):
    with caplog.at_level("WARNING"):
        p = ImageProcessor(TOP_BOTTOM, font_family="No Such Font")
    assert p.font_family == ""
    assert _families(p) == {"Sofia Sans"}
    assert any("No Such Font" in r.getMessage() for r in caplog.records)


def test_worker_gets_the_font_family():
    from photoworkflow_gui.core import frame_processor

    with mock.patch.object(frame_processor, "setup_logging"):
        frame_processor._init_worker(str(TOP_BOTTOM), "Rubik")
    try:
        assert frame_processor._worker_processor.font_family == "Rubik"
    finally:
        frame_processor._worker_processor = None
