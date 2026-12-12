"""保存した設定（プリセット）。

画面のカードの欄の値に名前を付けて保存し、あとで切り替えて使う。
config.json と同じ場所の presets フォルダに、1つの設定を1つの JSON ファイルとして置く
（別の PC へコピーしても使える）。config.json そのものは書き換えない。

ファイルの中身:
    {
      "name": "ブログ用（京都旅行）",
      "memo": "to_note を旅行ごとのフォルダにする",
      "saved_at": "2026-12-05T13:09:00",
      "startup": false,                       # 起動したときにこの設定を使うか
      "include": ["folders", "gps", "copy", "frame"],
      "values": {"exif_export": {"directories.to_note": "D:\\\\blog"}, ...}   # カード → 設定のキー → 値
    }
"""

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

PRESETS_DIR_NAME = "presets"

#: 保存する内容の区分（名前を付けて保存の画面のチェック）→ 説明
CATEGORIES: Dict[str, str] = {
    "folders": "各ステップのフォルダ（取り込み元・保存先・コピー先）",
    "gps": "GPS（時計のずれ補正）",
    "copy": "コピー後の元ファイルの扱い",
    "frame": "フレームの種類・作り直し",
}


def category_of(key: str) -> str:
    """設定のキーがどの区分か。"""
    if key.startswith(("directories.", "copy_targets.")) or key == "gpx_import.source_dir":
        return "folders"
    if key.startswith("gps."):
        return "gps"
    if key.startswith("copy."):
        return "copy"
    return "frame"


class PresetError(Exception):
    """設定を保存・読み込みできない。メッセージはそのまま画面に出せる文。"""


@dataclass
class Preset:
    """保存した設定1つ（presets/ の JSON 1ファイル）。

    Attributes:
        name: 設定の名前（画面の選択肢に出す）
        memo: メモ
        saved_at: 保存した日時（ISO 8601）
        startup: 起動時に使う設定か
        include: 保存する欄の種類（CATEGORIES のうち選んだもの）
        values: 欄の値（グループ → キー → 値）
        path: 読み込んだ・保存したファイル
    """
    name: str
    memo: str = ""
    saved_at: str = ""
    startup: bool = False
    include: List[str] = field(default_factory=lambda: list(CATEGORIES))
    values: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    path: Optional[Path] = None

    def to_json(self) -> Dict[str, Any]:
        return {"name": self.name, "memo": self.memo, "saved_at": self.saved_at, "startup": self.startup,
                "include": list(self.include), "values": self.values}

    @classmethod
    def from_json(cls, data: Any, path: Optional[Path] = None) -> "Preset":
        """JSON を読んだ辞書から作る。name が無い・values が辞書でないときは PresetError。知らない include は捨てる。"""
        if not isinstance(data, dict) or not str(data.get("name", "")).strip():
            raise PresetError(f"設定ファイルの形式が正しくありません: {path}")
        values = data.get("values") or {}
        if not isinstance(values, dict):
            raise PresetError(f"設定ファイルの values が正しくありません: {path}")
        include = [c for c in (data.get("include") or list(CATEGORIES)) if c in CATEGORIES]
        return cls(name=str(data["name"]).strip(), memo=str(data.get("memo", "")),
                   saved_at=str(data.get("saved_at", "")), startup=bool(data.get("startup", False)),
                   include=include, values={k: dict(v) for k, v in values.items() if isinstance(v, dict)},
                   path=path)

    def saved_label(self) -> str:
        """「12/05 13:09 保存」の形。"""
        try:
            return datetime.fromisoformat(self.saved_at).strftime("%m/%d %H:%M 保存")
        except ValueError:
            return ""


def filtered_values(values: Dict[str, Dict[str, Any]], include: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """保存する区分（include）に入る値だけを残す。"""
    include = set(include)
    result: Dict[str, Dict[str, Any]] = {}
    for card, items in values.items():
        kept = {k: v for k, v in items.items() if category_of(k) in include}
        if kept:
            result[card] = kept
    return result


def _file_stem(name: str) -> str:
    """設定の名前からファイル名を作る（Windows で使えない文字を _ にする）。"""
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip(" .")
    return stem or "preset"


class PresetStore:
    """presets フォルダの設定をまとめて扱う。"""

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)

    def list(self) -> List[Preset]:
        """保存した設定を名前の順に返す。読めないファイルはログに残して飛ばす。"""
        if not self.folder.is_dir():
            return []
        presets = []
        for path in sorted(self.folder.glob("*.json")):
            try:
                presets.append(self._read(path))
            except PresetError as e:
                logger.warning("%s", e)
        return sorted(presets, key=lambda p: p.name)

    def find(self, name: str) -> Optional[Preset]:
        return next((p for p in self.list() if p.name == name), None)

    def startup(self) -> Optional[Preset]:
        """起動したときに使う設定。"""
        return next((p for p in self.list() if p.startup), None)

    def save(self, preset: Preset) -> Preset:
        """保存する（同じ名前があれば上書き）。startup なら他の設定の startup を外す。"""
        if not preset.name.strip():
            raise PresetError("設定の名前を入れてください。")
        preset.name = preset.name.strip()
        preset.saved_at = datetime.now().isoformat(timespec="seconds")
        existing = self.find(preset.name)
        path = existing.path if existing and existing.path else self._new_path(preset.name)
        self.folder.mkdir(parents=True, exist_ok=True)
        self._write(path, preset)
        preset.path = path
        if preset.startup:
            self.set_startup(preset.name)
        logger.info("設定を保存: %s (%s)", preset.name, path)
        return preset

    def delete(self, name: str) -> None:
        preset = self.find(name)
        if preset and preset.path:
            preset.path.unlink()
            logger.info("設定を削除: %s", name)

    def rename(self, old: str, new: str) -> Preset:
        """設定の名前を変える。ファイル名も新しい名前に合わせて付け直す。"""
        new = new.strip()
        if not new:
            raise PresetError("設定の名前を入れてください。")
        if new != old and self.find(new):
            raise PresetError(f"「{new}」という名前の設定がもうあります。")
        preset = self.find(old)
        if preset is None:
            raise PresetError(f"「{old}」が見つかりません。")
        old_path = preset.path
        preset.name = new
        new_path = self._new_path(new)
        self._write(new_path, preset)
        if old_path and old_path != new_path:
            old_path.unlink()
        preset.path = new_path
        return preset

    def duplicate(self, name: str) -> Preset:
        """設定を「〇〇 のコピー」（あれば「〇〇 のコピー 2」…）という名前で複製する。起動時に使う印は写さない。"""
        preset = self.find(name)
        if preset is None:
            raise PresetError(f"「{name}」が見つかりません。")
        copy_name = f"{name} のコピー"
        n = 2
        while self.find(copy_name):
            copy_name = f"{name} のコピー {n}"
            n += 1
        dup = Preset(name=copy_name, memo=preset.memo, include=list(preset.include),
                     values={k: dict(v) for k, v in preset.values.items()})
        return self.save(dup)

    def set_startup(self, name: Optional[str]) -> None:
        """起動したときに使う設定を name にする（None ならどれも使わない）。"""
        for preset in self.list():
            want = preset.name == name
            if preset.startup != want and preset.path:
                preset.startup = want
                self._write(preset.path, preset)

    def import_file(self, path: Path) -> Preset:
        """ほかの場所の設定ファイルを presets フォルダに取り込む（同じ名前は上書き）。"""
        preset = self._read(Path(path))
        preset.startup = False
        preset.path = None
        return self.save(preset)

    # --- 内部 ---
    def _new_path(self, name: str) -> Path:
        """設定の名前から、保存するファイルのパスを決める。別の設定が使っているファイル名なら _2, _3 … を付ける。"""
        stem = _file_stem(name)
        path = self.folder / f"{stem}.json"
        n = 2
        while path.exists() and self._name_in(path) != name:
            path = self.folder / f"{stem}_{n}.json"
            n += 1
        return path

    def _name_in(self, path: Path) -> Optional[str]:
        try:
            return self._read(path).name
        except PresetError:
            return None

    @staticmethod
    def _read(path: Path) -> Preset:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise PresetError(f"設定ファイルを読めません: {path}（{e}）") from e
        return Preset.from_json(data, path)

    @staticmethod
    def _write(path: Path, preset: Preset) -> None:
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(preset.to_json(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
