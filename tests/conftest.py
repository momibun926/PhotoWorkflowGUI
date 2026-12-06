"""テスト共通の設定。画面を出さずに Qt を動かす。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
