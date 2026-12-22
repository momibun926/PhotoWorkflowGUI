# PyInstaller の設定。直接は使わず、tools/windows_zip/build.py から呼ぶ。
#
# 1つのフォルダに2つの exe を作る（中身は同じ main.py。違いはコンソールの有無だけ）。
#   PhotoWorkflow.exe     画面を開く
#   PhotoWorkflowCLI.exe  コマンドラインで実行する（README の「コマンドラインで実行する」）
# frames/・fonts/ など利用者が見る・足すファイルは、build.py が exe の隣に置く。
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parents[1]
RESOURCES = ROOT / "photoworkflow_gui" / "resources"
sys.path.insert(0, str(ROOT))
from photoworkflow_gui import __version__  # noqa: E402

version_info = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

    numbers = tuple(int(n) for n in __version__.split(".")) + (0,)
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("041104B0", [
                StringStruct("FileDescription", "PhotoWorkflow"),
                StringStruct("ProductName", "PhotoWorkflow"),
                StringStruct("FileVersion", __version__),
                StringStruct("ProductVersion", __version__),
                StringStruct("LegalCopyright", "Copyright (c) 2026 momibun926 (MIT License)"),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x0411, 1200])]),
        ],
    )

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=[(str(RESOURCES), "photoworkflow_gui/resources")],
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)


def exe(name, console):
    return EXE(pyz, a.scripts, [], exclude_binaries=True, name=name, console=console, upx=False,
               icon=str(RESOURCES / "app_icon.ico"), version=version_info)


COLLECT(exe("PhotoWorkflow", False), exe("PhotoWorkflowCLI", True), a.binaries, a.datas, name="PhotoWorkflow", upx=False)
