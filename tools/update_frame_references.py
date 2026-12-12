"""フレームの見た目の比較テストで使う見本画像（tests/fixtures/expected/*.png）を作り直す。

    python tools/update_frame_references.py           # すべて作り直す
    python tools/update_frame_references.py --check   # 作り直さずに、見本と違うものだけ表示する
    python tools/update_frame_references.py --missing # 見本がまだ無いものだけ作る（フレームを足したとき）

見本はフレームの処理を作り替える前の見た目を写したもの。作り直すのは、見た目を意図して変えたときだけにする。
作り直したら、画像を開いて見た目を確かめてからコミットすること。
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PIL import Image  # noqa: E402

from frame_references import CASES, EXPECTED_DIR, compare, expected_path, render_case  # noqa: E402


def main() -> int:
    """見本の画像を作り直す（--check なら比べるだけ、--missing なら無いものだけ作る）。違いがあれば 1 を返す。"""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="作り直さずに、見本と違うものだけ表示する")
    parser.add_argument("--missing", action="store_true", help="見本がまだ無いものだけ作る（フレームを足したとき）")
    args = parser.parse_args()

    EXPECTED_DIR.mkdir(parents=True, exist_ok=True)
    failed = 0
    for case in CASES:
        path = expected_path(case)
        if args.missing and path.is_file():
            continue
        image = render_case(case)
        if args.check:
            if not path.is_file():
                print(f"見本なし  {case.name}")
                failed += 1
                continue
            with Image.open(path) as expected:
                ok, message, _ = compare(image, expected)
            if not ok:
                failed += 1
            print(f"{'一致' if ok else '違う'}  {case.name}: {message}")
        else:
            image.save(path, optimize=True)
            print(f"作成  {path.relative_to(ROOT)}  {image.size[0]}x{image.size[1]}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
