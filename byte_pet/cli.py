"""Process entry point for `python -m byte_pet`, run_byte.pyw and ByteBuddy.exe."""
from __future__ import annotations

import sys


def run(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--statusline"]:
        # The Claude Code integration was removed. An old status-line setting may still run
        # `ByteBuddy.exe --statusline`: exit quietly instead of starting the pet each time.
        return 0
    from .main import main
    return main(argv)
