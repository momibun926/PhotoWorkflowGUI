"""写真整理の処理本体（画面に依存しない部分）。

CUI 版（PhotoWorkflow の modules/）の処理をここへ移してある。画面への表示は console.py に
まとまっていて、console.set_sink() で出力先を GUI に切り替えられる。
画面（ui/）からは workflow.py を通して呼ぶ。
"""
