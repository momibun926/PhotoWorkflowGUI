"""ワークフローの6ステップの一覧。

key は元の CUI 版（main.py の build_steps()）と config.json の steps に合わせてある。
処理の中身はまだ無く、画面に並べるための名前と説明だけを持つ。
"""

from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class StepInfo:
    """1つのステップの表示用情報。

    Attributes:
        number: 画面に出す番号（1〜6）
        key: config.json の steps や CUI 版の --skip で使うキー
        label: 画面に出すステップ名
        target: 対象のフォルダ（from_camera か to_note）
        description: ステップの簡単な説明
    """

    number: int
    key: str
    label: str
    target: str
    description: str


STEPS: Tuple[StepInfo, ...] = (
    StepInfo(1, "gpx_import", "GPX取り込み", "from_camera",
             "Google ドライブの GPX フォルダから、新しい GPX だけを from_camera にコピーします。"),
    StepInfo(2, "gps_tag", "GPS位置情報の書き込み", "from_camera",
             "GPX ログをもとに、写真（JPEG・RAW）へ位置情報を書き込みます。"),
    StepInfo(3, "manual_gps", "手動GPS情報付与", "from_camera",
             "位置情報を付けられなかった写真に、地図や住所検索で位置を選んで書き込みます。"),
    StepInfo(4, "copy", "写真整理・コピー", "from_camera",
             "JPEG を to_note と追加のコピー先へ、RAW を撮影日ごとのフォルダへコピーします。"),
    StepInfo(5, "exif_export", "EXIF抽出・書き出し処理", "to_note",
             "to_note の写真の EXIF を、TSV と写真ごとの .exif ファイルに書き出します。"),
    StepInfo(6, "frame", "フレーム付与処理", "to_note",
             "写真に余白・撮影データ・ロゴを付けたフレーム付き画像を作ります。"),
)
