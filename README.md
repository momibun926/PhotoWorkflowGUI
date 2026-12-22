# PhotoWorkflow GUI

写真整理ツール [PhotoWorkflow](https://github.com/momibun926/PhotoWorkflow) を、画面から操作できるようにした GUI 版です。

カメラから取り込んだ写真に位置情報を付け、RAW と JPEG を整理してコピーし、ブログ（note など）に載せるためのフレーム付き画像を作るまでを、1つのウィンドウで進められます。

**バージョン 1.1.0**（変更履歴は [CHANGELOG.md](CHANGELOG.md)）

## できること

メイン画面に、写真整理の6つのステップをカードで並べています。どのステップも単独で実行できます。

| | ステップ | 内容 |
|---|---|---|
| 1 | 位置情報ファイル取り込み | Google ドライブなどから GPX ファイルを取り込み元フォルダへコピーする |
| 2 | 位置情報書き込み | GPX の記録から、写真に位置情報（GPS）を書き込む |
| 3 | 手動GPS情報付与 | 位置情報が付かなかった写真に、地図をクリックして位置を付ける |
| 4 | 写真整理・コピー | RAW を撮影日ごとのフォルダへ、JPEG をバックアップ先と note 用フォルダへコピーする |
| 5 | EXIF抽出・書き出し | 撮影データを TSV と写真ごとの .exif に書き出す |
| 6 | フレーム付与 | 写真に枠と撮影データを付けた画像を作る |

ほかに、次の機能があります。

- **設定の保存・切り替え**: カードの欄の値を、名前を付けた「設定」として保存し、切り替えられます。
- **フォルダの流れ**: 今の設定で、写真がどのフォルダからどこへ行くかを図で見られます（説明用）。
- **フレームのプレビュー**: ファイルを作らずに、フレームを付けた見た目を確かめられます。

## ZIP 版（Python の準備なしで使う）

Python も ExifTool も入れずに使えます。Windows 10 / 11（64 ビット）用です。

1. [Releases](https://github.com/momibun926/photoworkflowgui/releases) から `PhotoWorkflow-（版）-windows-x64.zip` をダウンロードする（ZIP がある版のみ）
2. 右クリックの「すべて展開」で展開し、フォルダを好きな場所に置く
3. `PhotoWorkflow.exe` をダブルクリックする
4. カードを開いて自分の写真のフォルダを選び、「名前を付けて保存…」で保存する

- 電子署名を付けていないため、はじめて起動するときに「Windows によって PC が保護されました」と出ることがあります。上の Releases からダウンロードしたものなら、「詳細情報」→「実行」で起動できます。
- `config.json`・保存した設定・ログは `%APPDATA%\PhotoWorkflow` に入ります（`config.json` ははじめての起動で作られます）。新しい版のフォルダに入れ替えても残ります。`PhotoWorkflow.exe` の隣に `config.json` を置くと、そちらを使います。
- コマンドラインで使うときは、`python -m photoworkflow_gui` の代わりに `PhotoWorkflowCLI.exe` を使います（例: `.\PhotoWorkflowCLI.exe run frame`）。

ここから下の「動作環境」「インストール」「起動」は、ソースコードから動かすときの説明です。

## 動作環境

- Windows
- Python 3.12
- [ExifTool](https://exiftool.org/) 13.18 以上。できるだけ最新版を使ってください（別にインストールし、`config.json` にパスを書きます。13.18 より古い版は写真のタイムゾーンを使わないため、PC と違う時間帯で撮った写真の位置がずれます。古い版のときは位置情報書き込みのログ欄に警告が出ます）

## インストール

PowerShell で実行します（`C:\Apps\PhotoWorkflowGUI` は例です。好きな場所に置けます）。

```powershell
git clone https://github.com/momibun926/photoworkflowgui.git C:\Apps\PhotoWorkflowGUI
cd C:\Apps\PhotoWorkflowGUI

# 仮想環境を作って有効にする
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 必要なパッケージを入れる（テストもするときは requirements-dev.txt）
pip install -r requirements.txt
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

`python -m photoworkflow_gui` でも起動できます。VSCode では、実行とデバッグ（Ctrl+Shift+D）から「PhotoWorkflow GUI を起動」を選んで F5 で起動できます。

## 使い方

### メイン画面

- 各カードの見出しの行に、番号・名前・結果の件数・状態（未実行・完了・要確認あり・失敗）・「実行」ボタンがあります。
- 見出しの ▸ か名前を押すとカードが開き、フォルダなどの欄と詳しい件数が出ます。起動したときは、すべてたたんであります。
- 実行し終えたカードは「もう一度実行」になります。
- 中央の欄で変えた値は、そのカードを実行するときだけ使います（config.json は書き換えません）。保存した値と違う欄は黄色くなり、「保存した値に戻す」で戻せます。たたんだカードにも「変更あり」が出ます。
- 下のログ欄には、各ステップの結果と警告・エラーだけを出します。処理中の表示はすべて「ログを開く」で見られます。境目をドラッグすると、ログ欄の高さを変えられます。
- 詳しい記録は CUI 版と同じく `photo_organizer.log` に残ります。

### 設定の保存・切り替え

- 上部の「名前を付けて保存…」で、今の欄の値を「設定」として保存します。保存する内容（フォルダ・GPS・コピー後の元ファイル・フレーム）は選べ、選ばなかった内容は config.json の値を使います。
- 上部の「設定」の欄で切り替えると、各カードの欄がその設定の値になります。「config.json の値」を選ぶと、config.json の値に戻ります。
- 「保存」は、今使っている設定に上書きします。
- 「設定の管理…」で、起動時に使う設定・名前の変更・複製・削除・ファイルからの読み込みができます。
- 設定は config.json と同じ場所の `presets` フォルダに、1つずつ JSON ファイルとして置きます。別の PC へコピーしても使えます。

### ステップごとの補足

- **3 手動GPS情報付与**: 「地図で開く」で地図のウィンドウを開きます。対象（すべて／位置情報なし）を選べます。地図はインターネット（OpenStreetMap）から読み込みます。
- **4 写真整理・コピー**: 「コピー後の元ファイル」で「そのまま残す」を選ぶと、コピーできた元のファイルをゴミ箱へ移しません（GUI 版で足した選択肢。config.json に `"copy": {"trash_sources": false}` と書くと既定にできます）。
- **6 フレーム付与**: 「プレビュー」で、元フォルダの写真（なければ見本の画像）に選んだフレームを付けた見た目を見られます。「このフレームを使う」でカードの「フレーム」に入ります。フレームの選択肢は `frames/` フォルダにある YAML です。自分用のフレームは `frames/` に置くと選択肢に出ます（書き方は下の「フレームの書き方」）。「フォント」でフォントのファミリーを選ぶと、フレームの文字すべてがそのフォントになります（太さはフレームの指定に近いもの）。選択肢は `fonts/` にあるフォントで、「フレームのまま」ならフレームに書かれたフォントを使います。プレビューにも映り、設定の保存にも含まれます。コマンドラインでは `--set frame.font="Sofia Sans"` のように指定します。
  - **Top Bottom（`top_bottom.yaml`）**: フレームの上の左にカメラ名とレンズ名、下に撮影データ2行（左）と、位置のアイコン・撮影地・撮影日（右）を載せます。撮影地は写真の位置情報（GPS）からインターネット（OpenStreetMap の Nominatim）で調べたおおよその地名（例: `Chiba, Choshi`）です。位置情報が無い写真やインターネットにつながらないときは、撮影地とアイコンを出さずに作ります。調べた地名は `location_cache.json` に覚えておき、同じ場所は2回目から調べません。地名の書き方・言語（`ja` で `千葉県, 銚子市`）・撮影日の書き方は YAML の `location` / `date` で、フレームと文字の色は `colors` で変えられます。

    ![Top Bottom の見本](docs/images/frame_top_bottom.png)
  - **Right Bottom（`right_bottom.yaml`）・Left Right（`left_right.yaml`）・Top Bottom Left（`top_bottom_left.yaml`）**: 写真の左右の余白に文字を置く見本です。Right Bottom は右の余白にカメラ名・レンズ名（上）と撮影データ（下）、下の余白に撮影日。Left Right は左の余白にカメラ名・レンズ名と撮影日、右の余白に撮影データを1つずつ縦に。Top Bottom Left は上にカメラ名とレンズ名、左に撮影データ、下に撮影設定と撮影地・撮影日を載せます。
  - **Vertical Sides（`vertical_sides.yaml`）**: 写真の左右の余白に、写真の辺に沿って縦向きに文字を置く見本です。左にカメラ名とレンズ名（下から上へ読む）、右に撮影データと撮影日（上から下へ読む）を載せます。左右の余白は `auto` で、文字の行がちょうど入る幅になります。

- **6 フレーム付与の露出補正**: NX Studio で露出補正をかけて書き出した JPEG は、撮影時の露出補正の右に、現像の補正との合計を（）で出します（例: `0.0EV (+1.0EV)`）。
  - 補正の値は、NX Studio の編集ファイル（`.nksc`）から読みます。RAW の保存先の撮影日のフォルダ（`年/月/年月日`）の下を、サブフォルダも含めて探します。無ければ撮影月のフォルダと `unknown` を探します。
  - JPEG の名前は、RAW と同じか、後ろに `_01` のような番号が付いたものを対象にします。見つからないときや補正が無いときは、撮影時の値だけを出します。
  - `.nksc` に残るのは最後の編集です。書き出したあとに露出補正を変えたときは、JPEG も書き出し直してください。
  - 自分で作ったフレームでは、`{exposure_bias}EV` を `{exposure_bias_text}` に書き換えると出ます。

### フォルダの流れ

上部の「フォルダの流れ」で、今の設定と欄の値のとき、写真がどのフォルダからどこへコピー・移動・変更されるかを図で見られます。説明のための画面で、ここでは設定は変わりません。

### 配色

配色は、メニューの「表示 > 配色」で Classic（白と青）・Indigo・Teal・Dark・Terracotta から選べます。選ぶとすぐに画面全体（開いているダイアログやログも）が切り替わり、次に起動したときもその配色になります（`%APPDATA%\PhotoWorkflow\PhotoWorkflowGUI.ini` に覚えます）。

環境変数 `PHOTOWORKFLOW_THEME` に `classic`・`dark`・`indigo`・`teal`・`terracotta` のどれかを入れて起動すると、覚えた配色より環境変数が優先されます。

```powershell
$env:PHOTOWORKFLOW_THEME = "dark"; python main.py
```

## フレームの書き方

フレームは `frames/` の YAML（`version: 2`）で、「余白」と「どの余白のどこに何を置くか（`blocks`）」だけを書きます。同梱のフレーム（`standard.yaml`・`black.yaml`・`top_bottom.yaml`・`custom_example.yaml`・`right_bottom.yaml`・`left_right.yaml`・`top_bottom_left.yaml`・`vertical_sides.yaml`）が見本です。すべての設定値の説明は `frames/custom_example.yaml` のコメントにあります（自分のフレームを作るときは、このファイルをコピーして書き換えるのが簡単です）。仕組みの説明は `photoworkflow_gui/core/frame_spec.py` の先頭にあります。

```yaml
version: 2
name: My Frame                     # 画面の選択肢に出す名前
scale: {basis: display, display_box: "18:28"}
background: "#FFFFFF"
fonts:                             # 名前 → ファミリー名と太さ（fonts/ フォルダのフォントから探す）
  text: {family: Sofia Sans, weight: 300}
colors: {main: "#242203"}
margins: {top: 0.065, bottom: 0.13, left: 0.04, right: 0.04}
blocks:
  - area: bottom                   # top / bottom / left / right
    anchor: start                  # 辺に沿った位置: start（左）/ center / end（右）
    inset: 0.006                   # 写真の端からの距離
    spacing: 0.034                 # 行の上端から次の行の上端までの距離
    items:
      - {text: "{camera}  {lens}", font: text, size: 0.02, color: main}
      - logo: {dir: logos, makers: {nikon: nikon.png}, height: 0.05}
output: {dir: processed_photos_my_frame, prefix: Frame_, quality: 100}
```

- 長さは、数値なら基準の長さ（`scale`）に対する比率、`"80px"` ならピクセル数です。
- 知らないキーや、選べない値を書くとエラーになり、どこが違うかを知らせます（打ち間違いが黙って無視されません）。
- フォントは `fonts/` に置くだけで使えます。ファイル名ではなく、フォントの中のファミリー名と太さ（100〜900）で指定します。ファミリーが見つからないときは既定のフォントで作り、ログに知らせます。
- 余白（エリア）は上下左右の4つです。上下の余白はキャンバスの幅いっぱいで、角も含みます。左右の余白は写真の上端から下端までです。どのエリアでも文字は横書きです。
- `anchor` は辺に沿った位置で、写真の端が基準です。上下の余白では `start` が左、左右の余白では `start` が上です。
- 余白の幅の向きの位置は、上下の余白では `valign`（縦）、左右の余白では `align`（横。`start` が左）で決めます。行もこの向きにそろいます。たとえば右の余白に置いて `align: start` と `offset: 0.025` を書くと、写真の右端から少し離して左そろえで並びます。
- 左右の余白のブロックは `rotate: 90`（左へ回す。下から上へ読む）か `rotate: 270`（右へ回す。上から下へ読む）で、写真の辺に沿って縦向きに置けます。横書きで組んでから回し、回した後の大きさで `anchor`（上下の位置）と `align`（余白の中の横の位置）に置きます。行は `anchor` の側にそろいます。
- 余白の長さの代わりに `auto` と書くと、その余白はそこに置いた文字やロゴがちょうど入る幅になります（例: `margins: {top: 0.03, bottom: 0.08, left: 0.03, right: auto}`）。部品の外側には `margins.padding`（既定は 0.02）だけ空けます。文字の長さは写真ごとに違うので、`auto` の余白は写真ごとに変わります。
- `auto` ではない余白から文字やロゴがはみ出すときは、フレーム付与のログに、写真のファイル名と何番目のブロックかを添えて警告を出します。プレビューでも、画像の下のひとことで知らせます。左右の余白は細いので、はみ出すときは余白を広げるか `auto` にしてください。
- `fit: ink` にすると、行の高さではなく実際の文字の上端〜下端で縦の中央を決めます。`valign: start` と `offset` で、余白の上端からの位置を決めることもできます。

### フレームをアレンジする（Top Bottom の例）

フレームの見た目は、YAML を書き換えるだけで自分好みに変えられます。プログラムを変える必要はなく、`key: value` の形とインデント（字下げ）がわかれば十分です。同梱の Top Bottom（`frames/top_bottom.yaml`）も、次のように書き換えて今の形にしました。

| 変えたいこと | 書き換えたところ |
|---|---|
| 上の余白を狭くする | `margins` の `top: 0.065` → `top: 0.038` |
| カメラ名とレンズ名を左上に1行でまとめる | 右上（`anchor: end`）のブロックを消し、左上の `text` を `"{camera}     {lens}"` にする |
| 1行目だけ太く、ほかは細くする | `fonts` に `bold: {family: Sofia Sans, weight: 900}` を足して1行目の `font: bold` にし、`regular` の `weight` を 300 → 100 にする |
| 文字を少し小さくする | `size: 0.024` / `0.02` → `0.02` / `0.018` |

変更前（上の余白の部分）:

```yaml
fonts:
  regular: {family: Sofia Sans, weight: 300}
margins: {top: 0.065, bottom: 0.13, left: 0.04, right: 0.04}
blocks:
  - area: top          # 左上: カメラ名
    anchor: start
    inset: 0.006
    items:
      - {text: "{camera}", font: regular, size: 0.024, color: main}
  - area: top          # 右上: レンズ名
    anchor: end
    inset: 0.006
    items:
      - {text: "{lens}", font: regular, size: 0.024, color: main}
```

変更後:

```yaml
fonts:
  bold: {family: Sofia Sans, weight: 900}
  regular: {family: Sofia Sans, weight: 100}
margins: {top: 0.038, bottom: 0.13, left: 0.04, right: 0.04}
blocks:
  - area: top          # 左上: カメラ名 レンズ名
    anchor: start
    inset: 0.006
    items:
      - {text: "{camera}     {lens}", font: bold, size: 0.02, color: main}
```

自分のフレームを作るときの進め方:

1. `frames/` の見本（近い見た目のもの）をコピーして、ファイル名・`name`・`output.dir` を変える
2. フレーム付与のカードの「プレビュー」を開き、YAML を書き換えては見た目を確かめる
3. 文字の中身は `text` の `{camera}`・`{date}`・`{location}` などで、位置は `area`・`anchor`・`inset`、大きさは `size`、余白は `margins`、色は `colors`、フォントは `fonts` で変える（全キーの説明は `frames/custom_example.yaml`）

書き間違えたときは、どのキーが違うかをエラーで知らせるので、少しずつ変えて試せます。

## コマンドラインで実行する

`run` か `steps` で始めると、画面を開かずにステップを実行できます（タスクスケジューラなどから使うとき）。画面と同じ `config.json` と保存した設定を使い、`config.json` は書き換えません。

```powershell
# ステップと、--set で変えられる欄の一覧
python -m photoworkflow_gui steps
# 6 フレーム付与を、保存した設定「ブログ用」の値で実行し、元フォルダだけ変える
python -m photoworkflow_gui run frame --preset ブログ用 --set directories.to_note=D:\note
# 有効なステップを順に実行し、結果を JSON で受け取る
python -m photoworkflow_gui run all --config D:\pw\config.json --json
```

- 欄の値は、画面と同じく `config.json` の値に保存した設定を重ねたものです。`--preset` を省くと「起動時に使う」設定、`--no-preset` で `config.json` の値だけを使います。`--set キー=値` は何度でも書けます（`true` / `false` はオン・オフ）。
- `run all` は、`config.json` の `steps` で無効なステップと、画面で操作する 3 手動GPS情報付与を飛ばします。2 位置情報書き込みが失敗したら、そこで止めます。実行前の確認はしません。
- `--json` を付けると、結果（ステップごとの状態と件数）を JSON で標準出力へ出します。途中の表示は標準エラー出力へ出ます。
- 終了コードは 0 = 成功、1 = 要確認あり、2 = 失敗、3 = 設定エラー（設定が読めない・知らないステップやキー・ない保存した設定）です。
- `python main.py run frame` のように `main.py` からも使えます。

## テスト

```powershell
pip install -r requirements-dev.txt
pytest
```

画面は表示せずにテストします（`tests/conftest.py` で `QT_QPA_PLATFORM=offscreen` を設定）。

## ZIP 版を作る

GitHub の Releases で新しい版を公開すると、GitHub Actions（`.github/workflows/windows-zip.yml`）が ZIP を作り、動くか確かめてから、その Release に添付します。アプリに関係するファイルを変えた PR でも同じように作り、実行結果のページの「Artifacts」から試せます。

自分の Windows で作るときは、新しい仮想環境で次を実行します（`dist` フォルダにできます）。

```powershell
pip install -r requirements-build.txt
python tools\windows_zip\build.py
```

同梱する ExifTool の版は `tools/windows_zip/build.py` の先頭で決めています。

## フォルダ構成

```
PhotoWorkflowGUI/
├─ main.py                  起動用（python main.py）
├─ photoworkflow_gui/
│  ├─ __init__.py           バージョン
│  ├─ __main__.py           python -m photoworkflow_gui 用
│  ├─ app.py                QApplication を作ってウィンドウを出す
│  ├─ application/          アプリの状態と判断（AppSession）、ステップの宣言（steps.py）、コマンドライン（cli.py）。Qt を使わない
│  ├─ core/                 処理本体（画面に依存しない部分。CUI 版の modules/ を移したもの）
│  │  ├─ steps.py           6ステップの一覧（画面に出す説明も）
│  │  ├─ workflow.py        設定の読み込み・ステップの実行（画面からはここを呼ぶ）
│  │  ├─ presets.py         保存した設定（presets フォルダ）の読み書き
│  │  ├─ console.py         処理の表示。set_sink() で GUI のログ欄へ流す
│  │  ├─ events.py          処理から画面へ渡す、型の付いたお知らせ・進み具合・結果（StepEvents・StepResult）
│  │  ├─ frame_catalog.py   frames/ のフレームの一覧と、設定値からのパスの解決
│  │  ├─ frame_spec.py      フレームの YAML の型と読み込み（書き方のチェック）
│  │  ├─ frame_layout.py    フレームの配置（余白・エリア・ブロック）。描かずに部品の位置を返す
│  │  ├─ frame_processor.py フレームを描いて保存する・一括処理
│  │  ├─ nx_studio.py       NX Studio の編集ファイル（.nksc）から現像の露出補正を読む
│  │  ├─ font_catalog.py    fonts/ のフォントの一覧（ファミリー名 + 太さで探す）
│  │  ├─ frame_preview.py   フレームのプレビューの画像を作る（保存はしない）
│  │  ├─ folder_flow.py     フォルダの流れの図に出すフォルダを、欄の値から組み立てる
│  │  ├─ manual_gps.py      手動GPS情報付与の読み取りと書き込み
│  │  └─ ...                gpx_importer / gps_tagger / photo_copier / exif_exporter / frame_processor など
│  ├─ resources/            アプリのアイコン（app_icon.svg が元の図。png・ico は書き出したもの）とチェックボックスの印（check.svg）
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
│     └─ theme.py           色とスタイル（配色の候補とダイアログのスタイル）
├─ tests/                   pytest のテスト（CUI 版のテストも移してある）。fixtures/ はテスト用に固定したフレーム
├─ fonts/ logos/            フレーム付与のフォントとロゴ置き場（CUI 版と同じ）
├─ frames/                  フレームのレイアウト設定（standard.yaml など）。ここにある YAML が選択肢になる。
│                           custom_example.yaml はすべての設定値の説明付きの見本
├─ config.example.json      config.json の雛形
├─ tools/update_map_libs.py 地図ライブラリ（Leaflet など）の版を上げる
├─ tools/windows_zip/       ZIP 版を作る（build.py）・動くか確かめる（smoke_test.py）・同梱する説明とライセンス
├─ tools/update_frame_references.py フレームの見た目の比較テストの見本画像を作り直す
├─ requirements.txt         実行に必要なパッケージ
├─ requirements-dev.txt     開発・テスト用のパッケージ
├─ requirements-build.txt   ZIP 版を作るためのパッケージ
└─ pyproject.toml           プロジェクト情報と pytest の設定
```

- `core/` には CUI 版の `modules/` の処理を移してあります。CUI 版から変えたのは、表示の出力先を切り替えられるようにした `console.py`、画面のログ欄へも流せるようにした `logging_config.py`、アプリのフォルダの場所だけです。
- `ui/` には画面だけを置き、処理は `core/` の関数を通して呼び出します。アプリとしての状態と判断は `application/session.py` の `AppSession` が持ち、画面はそれを描くだけにしています。依存は `ui → application → core` の一方向で、`application/` と `core/` は PySide6 を使いません（`tests/test_core_without_qt.py` で確かめています）。

## CUI 版からの主な違い

- 画面のライブラリは **PySide6** を使います（ライセンスが LGPL のため。CUI 版の手動GPS付与ツールは PyQt6 でした）。
- 手動GPS付与の地図は、メイン画面の 3「地図で開く」から開きます。
- 4 写真整理・コピーで、コピー後の元ファイルを残す選択肢を足しました。
- 設定の保存・切り替え、フォルダの流れ、フレームのプレビューは GUI 版だけの機能です。
- フレームの YAML は新しい書き方（`version: 2`）だけを読みます。CUI 版の YAML（`layout.lines`・`ratios` など）は読めないので、`frames/` の見本を元に書き直してください。撮影日 `{date}`・撮影地 `{location}` も使えます。

## ライセンス

[MIT License](LICENSE)

メーカーのロゴは各社の商標のため、リポジトリに含めていません。
