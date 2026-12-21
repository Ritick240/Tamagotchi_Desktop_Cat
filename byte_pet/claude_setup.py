"""'Set up Claude Code integration…': builds the settings.json snippet and shows it.

Never edits ~/.claude/settings.json; it only reads it to spot an existing statusLine (so it can
explain how to chain it) and existing hooks (so it can warn about merging).
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                               QPlainTextEdit, QPushButton, QRadioButton, QVBoxLayout)

from .sprite import resource_path

HOOK_EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "Notification", "PostToolUse",
               "Stop", "SessionEnd")
# PreToolUse only for the read/search tools (Byte shows `reading`); the matcher is an exact
# `|`-separated list of tool names (Claude Code hooks docs).
HOOK_MATCHERS = {"PreToolUse": "Read|Grep|Glob"}
SCRIPTS = ("byte_hook.sh", "byte_hook.ps1", "byte_statusline.py")
HOOK_TIMEOUT_S = 5


# -- pure builders (unit-tested) -------------------------------------------------------------
def fwd(path: Path | str) -> str:
    """Forward-slash path (Git Bash treats backslashes as escapes)."""
    return str(path).replace("\\", "/")


def bash_quote(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def hook_command(scripts_dir: Path, shell: str) -> str:
    if shell == "powershell":
        return (f'powershell -NoProfile -ExecutionPolicy Bypass -File '
                f'"{fwd(scripts_dir / "byte_hook.ps1")}"')
    return f'bash "{fwd(scripts_dir / "byte_hook.sh")}"'


def statusline_command(python: str, scripts_dir: Path, existing: str | None = None) -> str:
    """From source: run byte_statusline.py with this app's Python."""
    cmd = f'"{fwd(python)}" "{fwd(scripts_dir / "byte_statusline.py")}"'
    if existing:
        cmd += f" --chain {bash_quote(existing)}"
    return cmd


def exe_statusline_command(exe: str, existing: str | None = None) -> str:
    """Packaged: ByteBuddy.exe has a Qt-free status line mode (no Python needed)."""
    cmd = f'"{fwd(exe)}" --statusline'
    if existing:
        cmd += f" --chain {bash_quote(existing)}"
    return cmd


def build_snippet(hook_cmd: str, status_cmd: str) -> dict:
    entry = {"type": "command", "command": hook_cmd, "async": True, "timeout": HOOK_TIMEOUT_S}
    return {
        "hooks": {ev: [{**({"matcher": HOOK_MATCHERS[ev]} if ev in HOOK_MATCHERS else {}),
                        "hooks": [dict(entry)]}] for ev in HOOK_EVENTS},
        "statusLine": {"type": "command", "command": status_cmd, "padding": 0},
    }


def existing_config(settings_path: Path) -> tuple[str | None, list[str]]:
    """(current statusLine command if it isn't ours, hook events already configured)."""
    try:
        d = json.loads(settings_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, []
    if not isinstance(d, dict):
        return None, []
    sl = d.get("statusLine")
    cmd = sl.get("command") if isinstance(sl, dict) else None
    if isinstance(cmd, str) and ("byte_statusline.py" in cmd or "--statusline" in cmd):
        cmd = None                                # already ours: nothing to chain
    hooks = d.get("hooks") if isinstance(d.get("hooks"), dict) else {}
    taken = [ev for ev in HOOK_EVENTS if hooks.get(ev)]
    return (cmd if isinstance(cmd, str) and cmd.strip() else None), taken


def install_scripts(app_dir: Path) -> Path:
    """Copy the integration scripts to <app_dir>/integrations (a stable path for settings.json)."""
    dst = app_dir / "integrations"
    dst.mkdir(parents=True, exist_ok=True)
    src = resource_path("integrations")
    for name in SCRIPTS:
        shutil.copyfile(src / name, dst / name)
    return dst


def python_for_statusline() -> str:
    """Interpreter to run byte_statusline.py: this app's Python (console, not pythonw)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        exe = exe.with_name("python.exe")
    return str(exe)


# -- dialog ------------------------------------------------------------------------------
class SetupDialog(QDialog):
    def __init__(self, app_dir: Path, server_status: str) -> None:
        super().__init__(None)
        self.setWindowTitle("Byte · Claude Code integration")
        self.resize(760, 640)
        self.scripts_dir = install_scripts(app_dir)
        self.settings_path = Path.home() / ".claude" / "settings.json"
        self.existing_status, self.taken_events = existing_config(self.settings_path)

        lay = QVBoxLayout(self)
        intro = QLabel(
            f"<b>{server_status}</b><br>"
            f"Merge this into <code>{self.settings_path}</code> (Byte never edits it for you). "
            "Scripts were copied to "
            f"<code>{self.scripts_dir}</code>.")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        row = QHBoxLayout()
        row.addWidget(QLabel("Hook shell:"))
        self.bash = QRadioButton("Git Bash (recommended – Claude Code's default on Windows)")
        self.ps = QRadioButton("PowerShell (if Git Bash isn't installed)")
        self.bash.setChecked(True)
        group = QButtonGroup(self)
        for b in (self.bash, self.ps):
            group.addButton(b)
            row.addWidget(b)
            b.toggled.connect(self._refresh)
        row.addStretch(1)
        lay.addLayout(row)

        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(QFont("Consolas", 9))
        lay.addWidget(self.text, 1)

        self.notes = QLabel()
        self.notes.setWordWrap(True)
        lay.addWidget(self.notes)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        copy = QPushButton("Copy to clipboard")
        copy.clicked.connect(self._copy)
        buttons.addButton(copy, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self._refresh()

    def snippet_text(self) -> str:
        shell = "powershell" if self.ps.isChecked() else "bash"
        if getattr(sys, "frozen", False):
            status = exe_statusline_command(sys.executable, self.existing_status)
        else:
            status = statusline_command(python_for_statusline(), self.scripts_dir,
                                        self.existing_status)
        snippet = build_snippet(hook_command(self.scripts_dir, shell), status)
        return json.dumps(snippet, indent=2)

    def _refresh(self) -> None:
        self.text.setPlainText(self.snippet_text())
        notes = ["Restart Claude Code (or run <code>/hooks</code>) after saving. "
                 "Hooks run in the background (<code>async</code>), so they never slow Claude down."]
        if self.existing_status:
            notes.append("<b>You already have a status line.</b> The <code>statusLine</code> above "
                         "keeps it: Byte's script runs yours with <code>--chain</code> and prints its "
                         "output, so only the forwarding to Byte is added.")
        if self.taken_events:
            notes.append("<b>You already have hooks for:</b> " + ", ".join(self.taken_events) +
                         ". Add Byte's entry to each event's array instead of replacing it.")
        self.notes.setText("<br>".join(notes))

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.snippet_text())
        self.notes.setText("Copied. " + self.notes.text())
