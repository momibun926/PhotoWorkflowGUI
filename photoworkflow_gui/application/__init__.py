"""アプリとしての状態と判断（app 層。photoworkflow_gui/app.py は起動処理なので、別の名前にしている）。

画面（ui）と将来の CLI が共通で使う入口。Qt（PySide6）は使わない。
依存は ui → app → core の一方向にする。
"""
