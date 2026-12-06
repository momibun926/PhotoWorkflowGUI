"""ワークフローの6ステップの一覧。

key は元の CUI 版（main.py の build_steps()）と config.json の steps に合わせてある。
処理の中身はまだ無く、画面に並べるための情報だけを持つ。
説明（inputs / outputs / branches など）は処理の流れの資料（gui-design/photo-workflow-map.html）から取ったもの。
"""

from dataclasses import dataclass
from typing import Tuple

#: 対象フォルダ
FROM_CAMERA = "from_camera"
TO_NOTE = "to_note"


@dataclass(frozen=True)
class StepInfo:
    """1つのステップの表示用情報。

    Attributes:
        number: 画面に出す番号（1〜6）
        key: config.json の steps や CUI 版の --skip で使うキー
        label: 画面に出すステップ名
        short_label: メイン画面のカードに出す名前（画面レイアウトの名前）
        caption: ステップの一言の説明
        target: 対象のフォルダ（from_camera か to_note）
        inputs: 入力
        outputs: 出力
        branches: 分かれ道（途中で分かれる流れ）
        confirm: 全ステップ実行のとき、実行前に「進む・スキップ・中断」を確認するか
        gui_plan: GUI でどうするか
        caption_alert: caption を赤で出すか（失敗すると全体を中断するステップ）
        abort_on_failure: 全ステップ実行のとき、失敗したら全体を中断するか
        requires_source: 取り込み元フォルダ（from_camera）がないと実行できないか
    """

    number: int
    key: str
    label: str
    short_label: str
    caption: str
    target: str
    inputs: str
    outputs: str
    branches: Tuple[str, ...]
    confirm: bool
    gui_plan: str
    caption_alert: bool = False
    abort_on_failure: bool = False
    requires_source: bool = True


STEPS: Tuple[StepInfo, ...] = (
    StepInfo(
        1, "gpx_import", "GPX取り込み", "位置情報ファイル取り込み", "新しい GPX だけ", FROM_CAMERA,
        inputs="Google ドライブの GPX フォルダ（gpx_import.source_dir）",
        outputs="from_camera に GPX をコピーし、取り込みを記録",
        branches=(
            "取り込み済みの GPX は飛ばす",
            "上げ直された GPX（サイズか更新日時が変わった）は取り込み直す",
            "初回は最近 7 日分だけ",
            "source_dir が空なら何もしない",
        ),
        confirm=False,
        gui_plan="新しく見つかった GPX の件数と期間を見せる",
    ),
    StepInfo(
        2, "gps_tag", "GPS位置情報の書き込み", "位置情報書き込み", "失敗したら全体を中断", FROM_CAMERA,
        inputs="JPEG・RAW と GPX",
        outputs="写真に位置情報",
        branches=(
            "位置情報がある写真は書き換えない",
            "カメラ時計のずれを補正できる",
            "付けられなかった写真は理由つきで一覧（GPX の範囲外・撮影日時なし など）",
            "失敗すると全ステップ実行を中断",
        ),
        confirm=False,
        gui_plan="付けられなかった写真をサムネイルで並べ、そのまま 3 へ",
        caption_alert=True,
        abort_on_failure=True,
    ),
    StepInfo(
        3, "manual_gps", "手動GPS情報付与", "手動GPS情報付与", "地図・住所検索で選ぶ", FROM_CAMERA,
        inputs="位置情報のない写真",
        outputs="写真に位置情報",
        branches=(
            "地図のクリックか住所検索で位置を選ぶ",
            "今は別ウィンドウの地図ツールが開く",
            "閉じたあと写真を数え直す",
        ),
        confirm=True,
        gui_plan="別ウィンドウではなく、アプリの中の地図画面に",
    ),
    StepInfo(
        4, "copy", "写真整理・コピー", "写真整理・コピー", "RAW と JPEG を振り分け", FROM_CAMERA,
        inputs="JPEG と RAW",
        outputs="JPEG は to_note と追加のコピー先へ、RAW は base/年/月/年月日 へ",
        branches=(
            "撮影日がない RAW は base/unknown へ",
            "コピーできた元のファイルだけゴミ箱へ",
        ),
        confirm=True,
        gui_plan="コピー先ごとの件数と、ゴミ箱へ移す前のまとめ",
    ),
    StepInfo(
        5, "exif_export", "EXIF抽出・書き出し処理", "EXIF抽出・書き出し", "撮影データを一覧に", TO_NOTE,
        inputs="to_note の写真",
        outputs="to_note/exif_data に TSV と写真ごとの .exif",
        branches=(
            "フレーム付き画像のフォルダは対象外",
            "取り込み元がなくても実行できる",
        ),
        confirm=True,
        gui_plan="書き出した一覧を開くボタン",
        requires_source=False,
    ),
    StepInfo(
        6, "frame", "フレーム付与処理", "フレーム付与", "余白・撮影データ・ロゴ", TO_NOTE,
        inputs="to_note の写真、レイアウト YAML、logos のロゴ",
        outputs="to_note/processed_photos_* にフレーム付き画像",
        branches=(
            "作成済みは飛ばす（YAML を変えたら作り直す）",
            "メーカーに合わせてロゴを切り替え、なければロゴなし",
            "取り込み元がなくても実行できる",
        ),
        confirm=True,
        gui_plan="YAML を選ぶと仕上がりをプレビュー",
        requires_source=False,
    ),
)


def step_by_key(key: str) -> StepInfo:
    """key からステップを探す。見つからなければ KeyError。"""
    for step in STEPS:
        if step.key == key:
            return step
    raise KeyError(key)
