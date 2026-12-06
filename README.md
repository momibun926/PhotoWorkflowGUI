# PhotoWorkflow GUI

写真整理ツール [PhotoWorkflow](https://github.com/momibun926/PhotoWorkflow) を、画面から操作できるようにした GUI 版です。

カメラから取り込んだ写真に位置情報を付け、RAW と JPEG を整理してコピーし、ブログ（note など）に載せるためのフレーム付き画像を作るまでの6つのステップを、ウィンドウの中で順に進められるようにすることを目指しています。

> **今の状態:** メイン画面（6つのステップのカード）ができ、各カードの「実行」でそのステップが動きます。設定の保存・切り替え（名前を付けて保存・設定の管理）と、フォルダの流れ（説明用の画面）もできています。

## 動作環境

- Windows
- Python 3.12
- [ExifTool](https://exiftool.org/)

## セットアップ

PowerShell で、リポジトリのフォルダ（例: `C:\SHARE\APPL\PhotoWorkflowGUI`）に移動してから実行します。

```powershell
git clone https://github.com/momibun926/photoworkflowgui.git C:\SHARE\APPL\PhotoWorkflowGUI
cd C:\SHARE\APPL\PhotoWorkflowGUI

# 仮想環境を作って有効にする
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 必要なパッケージを入れる（開発・テスト用も含む）
pip install -r requirements-dev.txt
```

`Activate.ps1` の実行が止められる場合は、先に `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` を実行します。

### 設定ファイル（config.json）

CUI 版と同じ `config.json` を使います。

- `config.example.json` を `config.json` という名前でコピーし、フォルダや exiftool のパスを書き換えます（Git の管理対象外）。
- CUI 版の `config.json` をそのままコピーしても使えます。
- 置き場所はこのフォルダ（`main.py` と同じ場所）です。別の場所のものは、メニューの「ファイル → 設定ファイルを開く」か、`python main.py --config パス` で選べます。
- フレームのロゴは `logos` フォルダに置きます（`logos/README.md` 参照）。

## 起動

```powershell
python main.py
```

- 画面は画面レイアウト「写真整理ワークフロー 画面レイアウト」のメイン画面に合わせ、6つのステップのカードを縦に並べています。
- 各カードの見出しの行に、番号・名前・結果の件数・状態（未実行・完了・要確認あり・失敗）・「実行」ボタンがあります。見出しの ▸ か名前を押すとカードが開き、フォルダなどの欄と詳しい件数が出ます。初めはすべてたたんであります。どのステップも単独で実行できます。実行し終えたカードは「もう一度実行」になります。
- 画面はダークの配色です。ほかの配色にしたいときは、環境変数 `PHOTOWORKFLOW_THEME` に `classic`（もとの白と青）・`indigo`・`teal`・`terracotta` のどれかを入れて起動します（色は `ui/theme.py` の `PALETTES`）。
- 下のログ欄との境目をドラッグすると、ログ欄の高さを変えられます。
- 中央の欄で変えた値は、そのカードを実行するときだけ使います（config.json は書き換えません）。保存した値と違う欄は黄色くなり、「保存した値に戻す」で戻せます。
- 欄の値は、名前を付けて「設定」として保存できます（上部の「名前を付けて保存…」）。上部の「設定」の欄で切り替えると、各カードの欄がその設定の値になります。「config.json の値」を選ぶと、保存した設定を使わず config.json の値に戻ります。
  - 「保存」は、今使っている設定に上書きします（config.json の値を使っているときは「名前を付けて保存」になります）。
  - 保存する内容（フォルダ・GPS・コピー後の元ファイル・フレーム）は選べます。選ばなかった内容は config.json の値を使います。
  - 「設定の管理…」で、起動時に使う設定・名前の変更・複製・削除・ファイルからの読み込みができます。
  - 設定は config.json と同じ場所の `presets` フォルダに、1つずつ JSON ファイルとして置きます。別の PC へコピーしても使えます。
- 上部の「フォルダの流れ」で、今の設定と欄の値のとき写真がどのフォルダからどこへコピー・移動・変更されるかを図で見られます。説明のための画面で、ここでは設定は変わりません。
- 6 フレーム付与の「プレビュー」で、元フォルダの写真（なければ見本の画像）に選んだフレームを付けた見た目を見られます。ファイルは作りません。「このフレームを使う」でカードの「フレーム」に入ります。
- 3 手動GPS情報付与は「地図で開く」で地図のウィンドウを開きます。対象（すべて／位置情報なし）を選べます。地図はインターネット（OpenStreetMap）から読み込みます。
- 4 の「コピー後の元ファイル」で「そのまま残す」を選ぶと、コピーできた元のファイルをゴミ箱へ移しません（GUI 版で足した選択肢。config.json に `"copy": {"trash_sources": false}` と書くと既定にできます）。
- 下のログ欄には、各ステップの結果と警告・エラーだけを出します。処理中の表示はすべて「ログを開く」で見られます。
- 詳しい記録は CUI 版と同じく `photo_organizer.log` に残ります。

または `python -m photoworkflow_gui` でも起動できます。

VSCode では、実行とデバッグ（Ctrl+Shift+D）から「PhotoWorkflow GUI を起動」を選んで F5 で起動できます。`.vscode/settings.json` で `.venv` の Python を使うようにしてあります。

## テスト

```powershell
pytest
```

画面は表示せずにテストします（`tests/conftest.py` で `QT_QPA_PLATFORM=offscreen` を設定）。

## フォルダ構成

```
PhotoWorkflowGUI/
├─ main.py                  起動用（python main.py）
├─ photoworkflow_gui/
│  ├─ __init__.py           バージョン
│  ├─ __main__.py           python -m photoworkflow_gui 用
│  ├─ app.py                QApplication を作ってウィンドウを出す
│  ├─ core/                 処理本体（画面に依存しない部分。CUI 版の modules/ を移したもの）
│  │  ├─ steps.py           6ステップの一覧（画面に出す説明も）
│  │  ├─ workflow.py        設定の読み込み・ステップの実行（画面からはここを呼ぶ）
│  │  ├─ presets.py         保存した設定（presets フォルダ）の読み書き
│  │  ├─ console.py         処理の表示。set_sink() で GUI のログ欄へ流す
│  │  └─ ...                gpx_importer / gps_tagger / photo_copier / exif_exporter / frame_processor など
│  ├─ resources/            アプリのアイコン（app_icon.svg が元の図。png・ico は書き出したもの）
│  └─ ui/                   画面
│     ├─ main_window.py     メイン画面（上部・6つのカード・ログ欄・実行）
│     ├─ main_cards.py      6つのカードの中身（入力欄・まとめの項目）
│     ├─ main_presets.py    保存した設定の切り替え・保存・管理
│     ├─ background.py      時間のかかる処理を別スレッドで1回動かす
│     ├─ step_card.py       ステップのカード1枚（実行・入力欄・状態）
│     ├─ fields.py          カードの入力欄（フォルダ・文字・選択・チェック）
│     ├─ log_panel.py       ログ欄（結果と警告・エラー）と詳しいログ
│     ├─ frame_preview.py   フレームのプレビュー
│     ├─ folder_flow.py     フォルダの流れ（説明用の図）
│     ├─ preset_dialogs.py  「名前を付けて保存」「設定の管理」の画面
│     ├─ runner.py          ステップを別スレッドで実行し、表示をシグナルで画面へ渡す
│     ├─ log_view.py        ログ欄（色付きの表示）
│     ├─ manual_gps/        手動GPS付与の地図のウィンドウ（サムネイル一覧・地図・書き込み）
│     └─ theme.py           色とスタイル（画面レイアウトの配色）
├─ tests/                   pytest のテスト（CUI 版のテストも移してある）
├─ fonts/ logos/            フレーム付与のフォントとロゴ置き場（CUI 版と同じ）
├─ standard.yaml など       フレームのレイアウト設定（CUI 版と同じ）
├─ config.example.json      config.json の雛形
├─ tools/update_map_libs.py 地図ライブラリ（Leaflet など）の版を上げる
├─ requirements.txt         実行に必要なパッケージ
├─ requirements-dev.txt     開発・テスト用のパッケージ
└─ pyproject.toml           プロジェクト情報と pytest の設定
```

- `core/` には CUI 版の `modules/` の処理を移してあります。CUI 版から変えたのは、表示の出力先を切り替えられるようにした `console.py`、画面のログ欄へも流せるようにした `logging_config.py`、アプリのフォルダの場所だけです。
- `ui/` には画面だけを置き、処理は `core/workflow.py` を通して呼び出します。

## CUI 版からの主な違い

- 画面のライブラリは **PySide6** を使います（ライセンスが LGPL のため。CUI 版の手動GPS付与ツールは PyQt6 でした）。
  PyQt6 のコードを移すときは、`from PyQt6...` を `from PySide6...` に、`pyqtSignal` / `pyqtSlot` を `Signal` / `Slot` に書き換えます。
- 手動GPS付与の地図は、メイン画面の 3「地図で開く」から開きます。

