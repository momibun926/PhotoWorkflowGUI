"""python -m photoworkflow_gui で起動するための入口。

run / steps で始まるときは画面を開かずに実行する（application/cli.py）。それ以外は画面を開く。
"""

import sys

from photoworkflow_gui.application.cli import main as cli_main, wants_cli

if __name__ == "__main__":
    if wants_cli(sys.argv[1:]):
        sys.exit(cli_main(sys.argv[1:]))
    from photoworkflow_gui.app import main

    sys.exit(main())
