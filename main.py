"""PhotoWorkflow GUI を起動する（python main.py）。

python main.py run frame のように run / steps で始めると、画面を開かずに実行する（README の「コマンドラインで実行する」）。
"""

import multiprocessing
import os
import sys

# ZIP 版の PhotoWorkflow.exe（コンソールなし）では標準出力が None になる。print する部品が止まらないように、捨て先を入れる
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from photoworkflow_gui.application.cli import main as cli_main, wants_cli  # noqa: E402

if __name__ == "__main__":
    # exe にしたとき、フレーム付与の並列処理の子プロセスはここから処理に入る（ソースから動かすときは何もしない）
    multiprocessing.freeze_support()
    if wants_cli(sys.argv[1:]):
        sys.exit(cli_main(sys.argv[1:]))
    from photoworkflow_gui.app import main

    sys.exit(main())
