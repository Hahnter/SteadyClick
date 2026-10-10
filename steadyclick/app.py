"""Entry point: checks the platform, keeps one copy running, opens the window."""

from __future__ import annotations

import sys

from . import winapi
from .config import APP


def main() -> None:
    if not winapi.IS_WINDOWS:
        raise SystemExit(f"{APP} requires Windows.")
    # Two copies would both react to the same hotkeys and click at once.
    mutex = winapi.claim_single_instance(APP)
    if mutex is None:
        winapi.user32.MessageBoxW(None, f"{APP} is already running.", APP, 0x40)
        sys.exit(0)
    winapi.enable_dpi_awareness()  # before any window exists
    from .ui import run

    run()


if __name__ == "__main__":
    main()
