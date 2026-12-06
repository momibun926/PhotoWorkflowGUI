# PhotoWorkflow GUI

写真整理ツール [PhotoWorkflow](https://github.com/momibun926/PhotoWorkflow) を、画面から操作できるようにした GUI 版です。

カメラから取り込んだ写真に位置情報を付け、RAW と JPEG を整理してコピーし、ブログ（note など）に載せるためのフレーム付き画像を作るまでの6つのステップを、ウィンドウの中で順に進められるようにすることを目指しています。

> **今の状態:** 路線図の駅を選んで「実行」を押すと、その駅の処理が動きます。手動GPS情報付与（駅3）は、アプリの中の地図画面で行います。全ステップをまとめて実行する機能はまだありません。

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

- 上の路線図で駅をクリックし、「実行」を押すとその駅の処理が動きます。処理中の表示は下のログ欄に、進み具合は駅の画面のバーに出ます。
- 手動GPS情報付与（駅3）は「写真を読み込む」で取り込み元の写真を並べ、地図のクリックか住所検索で位置を選んで「選んだ写真に位置を書き込む」を押します。「GPSなしだけ選ぶ」で、位置のない写真をまとめて選べます。写真はダブルクリックで大きく表示します。地図はインターネット（OpenStreetMap）から読み込みます。
- 路線図の上に、取り込み元（from_camera）の JPEG・RAW・GPX の件数が出ます。実行のたびに数え直します。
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
│  │  ├─ console.py         処理の表示。set_sink() で GUI のログ欄へ流す
│  │  └─ ...                gpx_importer / gps_tagger / photo_copier / exif_exporter / frame_processor など
│  └─ ui/                   画面
│     ├─ main_window.py     メインウィンドウ（上に路線図、下に駅ごとの画面とログ）
│     ├─ route_map.py       6ステップを駅として並べた路線図
│     ├─ runner.py          ステップを別スレッドで実行し、表示をシグナルで画面へ渡す
│     ├─ log_view.py        ログ欄（色付きの表示）
│     ├─ manual_gps/        手動GPS付与の画面（サムネイル一覧・地図・書き込み）
│     └─ theme.py           色とスタイル（白地・黒・信号の赤）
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
- 手動GPS付与は、別ウィンドウではなくアプリの中の画面（駅3）になりました。

## 今後の予定

1. 全ステップをまとめて実行する流れ（各ステップ前の「進む・スキップ・中断」の確認を画面で）
2. 駅ごとの結果の画面（付けられなかった写真のサムネイル、コピー先ごとの件数、フレームのプレビューなど）
3. 設定画面（config.json を画面から編集）
