"""フレームのレイアウト設定（YAML）の一覧と、設定値からのパスの解決。

フレームの YAML はアプリの frames/ フォルダにまとめて置く。画面の選択肢・プレビュー・
ステップの実行・フォルダの流れの図は、どれもここを通してフレームを探す。

設定値（config.json の external_tools.flame_config や保存した設定）には、
ファイル名だけ（"standard.yaml"）、frames/ からの相対パス、絶対パスのどれを書いてもよい。
相対パスは次の順に探す:

1. config.json のあるフォルダ（自分用のフレームを config.json の横に置いた場合）
2. アプリの frames/ フォルダ
3. アプリのフォルダ（"frames/standard.yaml" のような書き方）
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, List, Optional

from .config_manager import APP_DIR, resolve_relative_path
from .frame_spec import load_frame_spec

FRAMES_DIR: Path = APP_DIR / "frames"

# 名前を変えたフレーム（古い名前 → 新しい名前）。保存済みの設定を書き換えずに動かすため
RENAMED_FRAMES = {
    "black_top_bottom.yaml": "top_bottom.yaml",
}


@dataclass(frozen=True)
class FrameEntry:
    """選択肢に出すフレーム1件。value は設定に保存する値（frames/ の中のファイル名）。"""

    label: str
    value: str
    path: Path


def display_name(path: Path) -> str:
    """画面に出す名前。YAML の name、読めなければファイル名から作る（custom_example.yaml → "Custom"）。"""
    try:
        return load_frame_spec(path).name
    except Exception:  # noqa: BLE001  読めないフレームも選択肢には出す（選んで実行したときに理由が出る）
        return path.stem.replace("_example", "").replace("_", " ").title()


def output_dir_name(path: Path) -> str:
    """フレームの YAML の output.dir（フレーム付き画像を入れるフォルダの名前）。読めなければ空。"""
    try:
        return load_frame_spec(path).output.dir
    except Exception:  # noqa: BLE001  名前が読めなければ空（呼ぶ側でフォルダを除外しないだけ）
        return ""


class FrameCatalog:
    """frames/ フォルダにあるフレームの一覧と、設定値からのパスの解決を受け持つ。"""

    def __init__(self, frames_dir: Path = FRAMES_DIR, app_dir: Path = APP_DIR) -> None:
        self.frames_dir = Path(frames_dir)
        self.app_dir = Path(app_dir)

    def entries(self) -> List[FrameEntry]:
        """frames/*.yaml を名前順に返す。フォルダが無ければ空。"""
        if not self.frames_dir.is_dir():
            return []
        return [
            FrameEntry(f"{display_name(p)}（{p.name}）", p.name, p)
            for p in sorted(self.frames_dir.glob("*.yaml"))
        ]

    def options(self) -> List[tuple]:
        """画面の選択肢 (表示名, 保存する値) の一覧。"""
        return [(e.label, e.value) for e in self.entries()]

    def resolve(self, value: Any, extra_dirs: Optional[Iterable[Path]] = None) -> Path:
        """設定値をフレームの YAML のパスにする。

        extra_dirs（ふつうは config.json のあるフォルダ）を先に探し、次に frames/、
        最後にアプリのフォルダを探す。どこにも無いときは frames/ からのパスを返す
        （エラーメッセージに分かりやすいフルパスが出るようにするため）。
        名前を変えたフレームの古いファイル名は、新しい名前に読み替える。
        """
        text = str(value)
        bases = [Path(d) for d in (extra_dirs or [])]
        search = bases + [self.frames_dir, self.app_dir]
        path = resolve_relative_path(text, search)
        if path.exists():
            return path
        renamed = RENAMED_FRAMES.get(Path(text).name)
        if renamed and not Path(text).is_absolute():
            candidate = self.frames_dir / renamed
            if candidate.exists():
                return candidate
        if Path(text).is_absolute():
            return path
        return self.frames_dir / text
