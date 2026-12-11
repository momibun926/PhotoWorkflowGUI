"""処理（core）は画面の部品（PySide6）を使わない。将来の CLI から Qt なしで呼べるようにするため。"""

import subprocess
import sys

from conftest import ROOT


def test_core_does_not_import_qt():
    modules = sorted(p.stem for p in (ROOT / "photoworkflow_gui" / "core").glob("*.py") if p.stem != "__init__")
    code = (
        "import importlib, sys\n"
        f"for name in {modules!r}:\n"
        "    importlib.import_module('photoworkflow_gui.core.' + name)\n"
        "print(sorted(m for m in sys.modules if m.split('.')[0] == 'PySide6'))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]", out.stdout
