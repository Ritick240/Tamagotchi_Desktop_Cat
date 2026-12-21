"""Where bundled resources live (source checkout or PyInstaller bundle). No Qt imports, so the
fast `--statusline` mode can use it."""
from __future__ import annotations

import sys
from pathlib import Path


def resource_path(*parts: str) -> Path:
    """Path to a bundled resource; works from source and from a PyInstaller bundle."""
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) if base else Path(__file__).resolve().parent.parent
    return root.joinpath(*parts)
