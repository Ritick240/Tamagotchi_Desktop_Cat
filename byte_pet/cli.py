"""Process entry point for `python -m byte_pet`, run_byte.pyw and ByteBuddy.exe.

`--statusline [--chain CMD]` runs the Claude Code status line (integrations/byte_statusline.py)
without loading Qt, so the packaged exe can serve as the status line command with no Python
installed. Anything else starts the pet.
"""
from __future__ import annotations

import os
import runpy
import sys


def _ensure_stdio() -> None:
    """A windowed exe (or pythonw) may start with sys.stdin/stdout set to None even when the
    parent gave it pipes. Rebuild them from the inherited OS handles."""
    if sys.stdin is not None and sys.stdout is not None:
        return
    import ctypes
    import msvcrt

    k32 = ctypes.WinDLL("kernel32")
    k32.GetStdHandle.restype = ctypes.c_void_p
    for name, std, mode in (("stdin", -10, "rb"), ("stdout", -11, "wb"), ("stderr", -12, "wb")):
        if getattr(sys, name) is not None:
            continue
        h = k32.GetStdHandle(std)
        if not h or h == ctypes.c_void_p(-1).value:
            continue
        try:
            fd = msvcrt.open_osfhandle(h, os.O_RDONLY if mode == "rb" else os.O_WRONLY)
            raw = os.fdopen(fd, mode, buffering=0 if mode == "wb" else -1)
            import io
            setattr(sys, name, io.TextIOWrapper(raw if mode == "rb" else io.BufferedWriter(raw),
                                                encoding="utf-8", errors="replace",
                                                write_through=True))
        except OSError:
            pass


def run_statusline(args: list[str]) -> int:
    from .paths import resource_path   # no Qt: keeps the status line fast

    _ensure_stdio()
    if sys.stdin is None or sys.stdout is None:
        return 0
    script = resource_path("integrations", "byte_statusline.py")
    sys.argv = [str(script), *args]
    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 0
    except Exception:
        return 0
    return 0


def run(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--statusline"]:
        return run_statusline(argv[1:])
    from .main import main
    return main(argv)
