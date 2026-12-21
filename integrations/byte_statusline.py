#!/usr/bin/env python3
"""Claude Code status line for Byte, the desktop pet.

Reads the status line JSON from stdin, prints one status line (model · context % · 5h %),
and forwards the JSON to Byte (fire-and-forget, 0.5 s timeout) so Byte can react to usage limits.

    statusLine.command:  python byte_statusline.py
    keep your own:       python byte_statusline.py --chain "<your old statusLine command>"

With --chain, your command gets the same JSON and its output is printed instead of ours.
Standard library only. Always exits 0.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

DEFAULT_PORT = 47770


def app_dir() -> Path:
    override = os.environ.get("BYTEBUDDY_HOME")
    return Path(override) if override else Path(os.environ.get("APPDATA", Path.home())) / "ByteBuddy"


def forward(raw: bytes) -> None:
    try:
        d = app_dir()
        token = (d / "token").read_text(encoding="utf-8").strip()
        try:
            port = int((d / "port").read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            port = DEFAULT_PORT
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/status", data=raw, method="POST",
            headers={"Content-Type": "application/json", "X-Byte-Token": token})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never use a proxy
        opener.open(req, timeout=0.5).close()
    except Exception:
        pass   # Byte not running / no token yet: the status line must still work


def _get(d: object, *keys: str) -> object:
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def _pct(v: object) -> str | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{v:.0f}%"
    return None


def status_line(data: dict) -> str:
    parts = [str(_get(data, "model", "display_name") or "Claude")]
    ctx = _pct(_get(data, "context_window", "used_percentage"))
    if ctx:
        parts.append(f"ctx {ctx}")
    five = _pct(_get(data, "rate_limits", "five_hour", "used_percentage"))
    if five:
        parts.append(f"5h {five}")
    week = _get(data, "rate_limits", "seven_day", "used_percentage")
    if isinstance(week, (int, float)) and week >= 50:
        parts.append(f"7d {week:.0f}%")
    return " · ".join(parts)


def _bash() -> str | None:
    """Git Bash (Claude Code runs status lines through it on Windows), never WSL's bash.exe."""
    candidates = [os.environ.get("CLAUDE_CODE_GIT_BASH_PATH"), shutil.which("bash"),
                  r"C:\Program Files\Git\bin\bash.exe"]
    for c in candidates:
        if c and os.path.isfile(c) and "system32" not in c.lower():
            return c
    return None


def run_chained(cmd: str, raw: bytes) -> str:
    bash = _bash() if os.name == "nt" else "/bin/sh"
    argv = [bash, "-c", cmd] if bash else cmd
    try:
        r = subprocess.run(argv, input=raw, capture_output=True, timeout=5, shell=bash is None)
        return r.stdout.decode("utf-8", errors="replace").rstrip("\n")
    except Exception:
        return ""


def main(argv: list[str]) -> int:
    raw = sys.stdin.buffer.read()
    try:
        data = json.loads(raw.decode("utf-8", errors="replace") or "{}")
        if not isinstance(data, dict):
            data = {}
    except ValueError:
        data = {}
    chain = None
    if len(argv) >= 2 and argv[0] == "--chain":
        chain = argv[1]
    out = run_chained(chain, raw) if chain else status_line(data)
    try:
        sys.stdout.reconfigure(encoding="utf-8")   # type: ignore[attr-defined]
    except Exception:
        pass
    if out:
        print(out)
    sys.stdout.flush()
    if raw:
        forward(raw)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        sys.exit(0)
