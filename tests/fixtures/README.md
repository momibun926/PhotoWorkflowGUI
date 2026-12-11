# テスト用のフレーム

ここにあるフレームの YAML は、テストのために固定したコピーです。`frames/` の同梱フレームは
好みで配色などを変えてよいので、描画のテストと見た目の比較テストはこちらを使います。

- `*.yaml`: 同梱フレームの固定したコピー（左右の余白を使う `right_bottom.yaml`・`left_right.yaml`・`top_bottom_left.yaml`、回したブロックの `vertical_sides.yaml` を含む）
- `logos/nikon.png`: メーカーのロゴの代わりのテスト用の図形（商標ではありません）
- `expected/*.png`: 見た目の比較テスト（`tests/test_frame_references.py`）の見本画像。
  作り直すときは `python tools/update_frame_references.py`
