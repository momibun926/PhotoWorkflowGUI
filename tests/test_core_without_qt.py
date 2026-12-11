"""処理（core）とアプリの状態（application）は画面の部品（PySide6）を使わない。

将来の CLI から Qt なしで呼べるようにするため。依存は ui → application → core の一方向。
"""

import subprocess
import sys

from conftest import ROOT


def test_core_and_application_do_not_import_qt():
    modules = sorted(f"photoworkflow_gui.{package}.{p.stem}"
                     for package in ("core", "application")
                     for p in (ROOT / "photoworkflow_gui" / package).glob("*.py") if p.stem != "__init__")
    code = (
        "import importlib, sys\n"
        f"for name in {modules!r}:\n"
        "    importlib.import_module(name)\n"
        "print(sorted(m for m in sys.modules if m.split('.')[0] == 'PySide6'))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]", out.stdout


def test_core_does_not_import_application_or_ui():
    """core は上の層（application・ui）を知らない。"""
    for path in (ROOT / "photoworkflow_gui" / "core").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "photoworkflow_gui.application" not in text and "photoworkflow_gui.ui" not in text, path.name
