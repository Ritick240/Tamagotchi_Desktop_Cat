"""Start with Windows: a value under HKCU\\...\\CurrentVersion\\Run (per user, no admin needed)."""
from __future__ import annotations

import logging
import sys
import winreg
from pathlib import Path

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "ByteBuddy"
LAUNCHER = "run_byte.pyw"      # at the project root; runs the pet without a console window


def launch_command(executable: str | None = None, frozen: bool | None = None,
                   project_root: Path | None = None) -> str:
    """Command line that starts the pet at login.

    Packaged: the exe itself. From source: the venv's pythonw.exe (no console window) running
    `run_byte.pyw`, which works from any current directory."""
    executable = executable or sys.executable
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if frozen:
        return f'"{executable}"'
    exe = Path(executable)
    pythonw = exe.with_name("pythonw.exe")
    if exe.name.lower() == "python.exe" and pythonw.exists():
        exe = pythonw
    root = project_root or Path(__file__).resolve().parent.parent
    return f'"{exe}" "{root / LAUNCHER}"'


def is_enabled(key_path: str = RUN_KEY, name: str = VALUE_NAME) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.QueryValueEx(key, name)
            return True
    except OSError:
        return False


def set_enabled(enabled: bool, command: str | None = None,
                key_path: str = RUN_KEY, name: str = VALUE_NAME) -> None:
    """Add or remove the Run value. Raises OSError if the registry refuses."""
    if enabled:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command or launch_command())
        log.info("start with Windows: on")
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
        log.info("start with Windows: off")
    except FileNotFoundError:
        pass
