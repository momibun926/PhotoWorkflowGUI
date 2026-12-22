"""作った ZIP を展開し、Python や ExifTool が入っていない PC と同じ条件で動くか確かめる（Windows 用）。

    pip install pywinauto Pillow
    python tools/windows_zip/smoke_test.py dist/PhotoWorkflow-1.1.0-windows-x64.zip --screens 画像の保存先

このスクリプト自体は Python で動くが、アプリには Windows の標準の PATH だけを渡す。確かめること:
  1. はじめての起動で config.json ができ、画面が開く
  2. コマンドラインで、撮影データの書き出し・フレーム付与（並列処理）・コピー（元はゴミ箱へ）ができる
  3. 「地図で開く」で地図のウィンドウが開く（QtWebEngine）
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from PIL import Image, ImageGrab
from pywinauto import Desktop

TIMEOUT = 90


def wait_for(check, what: str, timeout: float = TIMEOUT):
    """check() が真になるまで待って、その値を返す。"""
    end = time.monotonic() + timeout
    error = None
    while time.monotonic() < end:
        try:
            value = check()
            if value:
                return value
        except Exception as e:  # noqa: BLE001  画面ができる途中の失敗は待てば直る
            error = e
        time.sleep(0.5)
    raise SystemExit(f"時間切れ: {what}（{error}）")


def clean_env(work: Path) -> dict:
    """Python も ExifTool も見つからない環境変数。設定の置き場所（APPDATA）も空のフォルダにする。"""
    windows = os.environ["SYSTEMROOT"]
    keep = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "USERPROFILE", "USERNAME",
            "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "HOMEDRIVE", "HOMEPATH", "NUMBER_OF_PROCESSORS")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["PATH"] = rf"{windows}\System32;{windows}"
    env["APPDATA"] = str(work / "Roaming")
    return env


def make_photos(folder: Path, exiftool: Path, count: int) -> None:
    folder.mkdir(parents=True)
    for i in range(count):
        Image.new("RGB", (1500, 1000), (40 * i % 255, 110, 160)).save(folder / f"DSC_{i:04}.jpg", quality=90)
    subprocess.run([str(exiftool), "-q", "-overwrite_original", "-Make=NIKON CORPORATION", "-Model=NIKON Z 6_3",
                    "-DateTimeOriginal=2026:12:01 10:20:30", "-FNumber=4", "-ISO=200", "-ExposureTime=1/250",
                    "-FocalLength=35", str(folder)], check=True)


def run_cli(app: Path, env: dict, step: str, **sets: str) -> dict:
    args = [str(app / "PhotoWorkflowCLI.exe"), "run", step, "--json"]
    for key, value in sets.items():
        args += ["--set", f"{key.replace('__', '.')}={value}"]
    done = subprocess.run(args, env=env, capture_output=True, encoding="utf-8", timeout=TIMEOUT)
    print(f"--- {step}: 終了コード {done.returncode}\n{done.stdout}\n{done.stderr}")
    if done.returncode != 0:
        raise SystemExit(f"{step} が失敗しました")
    return json.loads(done.stdout)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("zip", type=Path)
    parser.add_argument("--screens", type=Path, required=True)
    args = parser.parse_args()
    args.screens.mkdir(parents=True, exist_ok=True)

    # 空白と日本語が入ったフォルダでも動くか、あわせて確かめる
    work = Path(tempfile.mkdtemp()) / "試す フォルダ"
    with zipfile.ZipFile(args.zip) as z:
        z.extractall(work)
    app = work / "PhotoWorkflow"
    env = clean_env(work)
    log = work / "Roaming" / "PhotoWorkflow" / "photo_organizer.log"
    config_path = work / "Roaming" / "PhotoWorkflow" / "config.json"

    def start_gui():
        process = subprocess.Popen([str(app / "PhotoWorkflow.exe")], env=env)
        window = wait_for(lambda: next((w for w in Desktop(backend="uia").windows(process=process.pid)
                                        if "写真整理ワークフロー" in w.window_text()), None), "メイン画面")
        time.sleep(3)
        return process, window

    print("1. はじめての起動")
    process, _ = start_gui()
    ImageGrab.grab().save(args.screens / "1_first_run.png")
    process.kill()
    process.wait()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    print(json.dumps(config["directories"], ensure_ascii=False))

    print("2. コマンドライン")
    photos = work / "写真"
    exiftool = app / "exiftool" / "exiftool.exe"
    make_photos(photos / "to_note", exiftool, 6)
    make_photos(photos / "from_camera", exiftool, 3)
    config["directories"] = {k: str(photos / k) for k in ("base", "from_camera", "to_note")}
    config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    run_cli(app, env, "exif_export")
    run_cli(app, env, "frame", external_tools__flame_config="standard.yaml")
    framed = list((photos / "to_note").glob("processed_photos*/*.jpg"))
    assert len(framed) == 6, framed
    framed[0].replace(args.screens / "2_frame.jpg")
    assert "並列処理" not in log.read_text(encoding="utf-8"), "並列処理が使えず、1枚ずつの処理になりました"

    print("3. 地図")
    process, window = start_gui()
    button = wait_for(lambda: next((b for b in window.descendants(control_type="Button")
                                    if b.window_text() == "地図で開く"), None), "「地図で開く」ボタン")
    button.invoke()
    wait_for(lambda: any("手動GPS情報付与" in w.window_text() and str(photos) in w.window_text()
                         for w in Desktop(backend="uia").windows(process=process.pid)), "地図のウィンドウ")
    time.sleep(12)  # 地図の読み込み
    ImageGrab.grab().save(args.screens / "3_map.png")
    tasks = subprocess.run(["tasklist", "/fi", "imagename eq QtWebEngineProcess.exe"], capture_output=True, text=True)
    assert "QtWebEngineProcess.exe" in tasks.stdout, "地図の表示（QtWebEngine）が動いていません"
    process.kill()
    process.wait()

    print("4. コピー（元はゴミ箱へ）")
    run_cli(app, env, "copy")
    assert not list((photos / "from_camera").glob("*.jpg")), "元の写真が残っています"
    assert len(list((photos / "to_note").glob("*.jpg"))) >= 6

    text = log.read_text(encoding="utf-8")
    print("--- ログ\n" + text)
    assert "[ERROR]" not in text and "[CRITICAL]" not in text
    print("すべて確認できました")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
