# PhotoWorkflow GUI

写真整理ツール [PhotoWorkflow](https://github.com/momibun926/PhotoWorkflow) を、画面から操作できるようにした GUI 版です。

カメラから取り込んだ写真に位置情報を付け、RAW と JPEG を整理してコピーし、ブログ（note など）に載せるためのフレーム付き画像を作るまでの6つのステップを、ウィンドウの中で順に進められるようにすることを目指しています。

> **今の状態:** 土台づくりの段階です。画面設計（路線図）に合わせたウィンドウは起動し、路線図の駅をクリックするとその駅の説明に切り替わりますが、処理はまだ動きません。

## 動作環境

- Windows
- Python 3.12
- [ExifTool](https://exiftool.org/)（処理を移したあとで必要になります）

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

## 起動

```powershell
python main.py
```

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
│  ├─ core/                 処理本体（画面に依存しない部分）
│  │  └─ steps.py           6ステップの一覧
│  └─ ui/                   画面
│     ├─ main_window.py     メインウィンドウ（上に路線図、下に駅ごとの画面とログ）
│     ├─ route_map.py       6ステップを駅として並べた路線図
│     └─ theme.py           色とスタイル（白地・黒・信号の赤）
├─ tests/                   pytest のテスト
├─ requirements.txt         実行に必要なパッケージ
├─ requirements-dev.txt     開発・テスト用のパッケージ
└─ pyproject.toml           プロジェクト情報と pytest の設定
```

- `core/` には、CUI 版の `modules/` の処理を、`input()` やコンソール出力に頼らない形にして移していきます。画面からは進み具合や結果を受け取って表示します。
- `ui/` には画面だけを置き、処理は `core/` を呼び出します。

## CUI 版からの主な違い

- 画面のライブラリは **PySide6** を使います（ライセンスが LGPL のため。CUI 版の手動GPS付与ツールは PyQt6 でした）。
  PyQt6 のコードを移すときは、`from PyQt6...` を `from PySide6...` に、`pyqtSignal` / `pyqtSlot` を `Signal` / `Slot` に書き換えます。
- 手動GPS付与の地図は、別ウィンドウではなくアプリの中の画面にする予定です。

## 今後の予定

1. CUI 版の処理を `core/` へ移し、画面から呼べる形にする
2. 設定（config.json）の読み込みと設定画面
3. ステップごとの画面（実行ボタン、進み具合、結果の一覧）
4. 全ステップをまとめて実行する流れ（各ステップ前の「進む・スキップ・中断」の確認を画面で）
