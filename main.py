"""PhotoWorkflow GUI を起動する（python main.py）。

python main.py run frame のように run / steps で始めると、画面を開かずに実行する（README の「コマンドラインで実行する」）。
"""

import sys

from photoworkflow_gui.application.cli import main as cli_main, wants_cli

if __name__ == "__main__":
    if wants_cli(sys.argv[1:]):
        sys.exit(cli_main(sys.argv[1:]))
    from photoworkflow_gui.app import main

    sys.exit(main())
