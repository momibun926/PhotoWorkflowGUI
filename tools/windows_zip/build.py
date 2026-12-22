"""Python が入っていない Windows でも動く ZIP 版を作る。

    pip install -r requirements-build.txt
    python tools/windows_zip/build.py

できるもの:
  dist/PhotoWorkflow/                          展開した状態のフォルダ
  dist/PhotoWorkflow-<版>-windows-x64.zip      配布する ZIP

ふだんは GitHub Actions（.github/workflows/windows-zip.yml）が作る。exe は Windows でしか作れない。
ExifTool の版を上げるときは、下の EXIFTOOL_VERSION と EXIFTOOL_SHA256 を書き換える
（SHA256 は同じ場所にある checksums-<版>.txt の exiftool-<版>_64.zip の行）。
"""

import hashlib
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DIST = ROOT / "dist"
BUILD = ROOT / "build"
APP = DIST / "PhotoWorkflow"

EXIFTOOL_VERSION = "13.70"
EXIFTOOL_SHA256 = "e57d6ad01bbfe958f42fecdf9d5ff9aaa8ab6307910fc7a9fef0a34454fabd77"
# exiftool.org は新しい版が出ると古い版を消すため、過去の版が残る公式の SourceForge から取る
EXIFTOOL_URL = "https://sourceforge.net/projects/exiftool/files/exiftool-{0}_64.zip/download"

README_NAME = "はじめにお読みください.txt"
#: 各パッケージの情報（dist-info など）のうち、ライセンスの表示として入れるファイル
LICENSE_FILE = re.compile(r"(licen[cs]e|copying|notice|authors)", re.IGNORECASE)
#: 同梱しない（作るときだけ使う）パッケージ
BUILD_ONLY = {"pip", "setuptools", "wheel", "altgraph", "pefile", "pywin32-ctypes", "packaging"}


def app_version() -> str:
    sys.path.insert(0, str(ROOT))
    from photoworkflow_gui import __version__

    return __version__


def run_pyinstaller() -> None:
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--distpath", str(DIST), "--workpath", str(BUILD), str(HERE / "photoworkflow.spec")],
                   cwd=ROOT, check=True)


def copy_app_files(version: str) -> None:
    """利用者が見る・足すファイルを exe の隣に置く。Git にあるものだけにする（自分の PC のロゴなどを配らないように）。"""
    names = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-z", "frames", "fonts", "logos", "config.example.json"],
                           cwd=ROOT, check=True, capture_output=True).stdout.decode("utf-8").split("\0")
    for name in filter(None, names):
        target = APP / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    text = (HERE / README_NAME).read_text(encoding="utf-8").replace("{version}", version)
    # メモ帳で文字化けや改行の崩れが起きないように、BOM 付き・CRLF にする
    (APP / README_NAME).write_text(text, encoding="utf-8-sig", newline="\r\n")


def add_exiftool() -> None:
    """公式の ExifTool をダウンロードし、中身が期待どおりか確かめてから入れる。"""
    archive = BUILD / f"exiftool-{EXIFTOOL_VERSION}_64.zip"
    if not archive.is_file():
        archive.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(EXIFTOOL_URL.format(EXIFTOOL_VERSION), timeout=120) as response:
            data = response.read()
        archive.write_bytes(data)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != EXIFTOOL_SHA256:
        archive.unlink()
        sys.exit(f"ExifTool の SHA256 が違います: {digest}")
    work = BUILD / "exiftool"
    shutil.rmtree(work, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(work)
    source = work / f"exiftool-{EXIFTOOL_VERSION}_64"
    target = APP / "exiftool"
    shutil.copytree(source, target)
    # 元の名前（-k 付き）のままだと、終わるときにキー入力を待つ
    (target / "exiftool(-k).exe").rename(target / "exiftool.exe")


def add_licenses() -> None:
    target = APP / "licenses"
    shutil.copytree(HERE / "licenses", target)
    shutil.copyfile(ROOT / "LICENSE", target / "LICENSE.txt")
    if sys.platform == "win32":
        shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", target / "Python-LICENSE.txt")
    for dist in metadata.distributions():
        name = dist.metadata["Name"]
        if name.lower() in BUILD_ONLY:
            continue
        for file in dist.files or []:
            if file.suffix.lower() not in (".py", ".pyc") and LICENSE_FILE.search(file.name):
                folder = target / "python-packages" / f"{name}-{dist.version}"
                folder.mkdir(parents=True, exist_ok=True)
                # 同じ名前のファイルが別のフォルダにあることがあるため、フォルダ名も付ける
                parts = [p for p in file.parts if p != ".." and not p.endswith(".dist-info")]
                shutil.copyfile(dist.locate_file(file), folder / "_".join(parts))


def make_zip(version: str) -> Path:
    path = DIST / f"PhotoWorkflow-{version}-windows-x64.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for file in sorted(APP.rglob("*")):
            if file.is_file():
                z.write(file, file.relative_to(DIST))
    return path


def main() -> None:
    version = app_version()
    run_pyinstaller()
    copy_app_files(version)
    add_exiftool()
    add_licenses()
    path = make_zip(version)
    print(f"{path}（{path.stat().st_size / 1024 / 1024:.0f} MB）")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
