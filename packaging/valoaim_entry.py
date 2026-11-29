"""PyInstaller entry point for the ValoAim desktop application.

With no arguments the desktop GUI opens. With arguments the regular CLI parser
runs, so ``ValoAim.exe --help`` exits without opening a window.
"""

import sys

from valoaim.cli import main as cli_main


def main() -> int:
    if len(sys.argv) > 1:
        return int(cli_main(sys.argv[1:]))
    from valoaim.gui.app import main as gui_main

    return int(gui_main())


if __name__ == "__main__":
    raise SystemExit(main())
