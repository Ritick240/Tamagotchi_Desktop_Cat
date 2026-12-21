"""Event server + the real integration scripts (bash, PowerShell, status line) end to end."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from byte_pet.claude_setup import (build_snippet, bash_quote, existing_config, hook_command,
                                   statusline_command)
from byte_pet.events_server import EventServer, load_or_create_token
from byte_pet.world import pick_session_window

ROOT = Path(__file__).resolve().parent.parent
INTEG = ROOT / "integrations"
TOKEN = "test-token-0123456789abcdef"


class Sink:
    def __init__(self):
        self.events: list[tuple[str, dict]] = []
        self.cond = threading.Condition()

    def __call__(self, kind, payload):
        with self.cond:
            self.events.append((kind, payload))
            self.cond.notify_all()

    def wait(self, n=1, timeout=5.0):
        with self.cond:
            self.cond.wait_for(lambda: len(self.events) >= n, timeout)
        return self.events


@pytest.fixture
def server(tmp_path):
    sink = Sink()
    srv = EventServer(0, TOKEN, sink)          # port 0: any free port
    assert srv.start()
    (tmp_path / "token").write_text(TOKEN)
    (tmp_path / "port").write_text(str(srv.port))
    yield srv, sink, tmp_path
    srv.stop()


def post(port, path, body: bytes, token=TOKEN, host=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method="POST",
                                 headers={"X-Byte-Token": token, "Content-Type": "application/json"})
    if host:
        req.add_header("Host", host)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=3) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_server_accepts_valid_and_rejects_bad(server):
    srv, sink, _ = server
    hook = json.dumps({"hook_event_name": "Stop", "session_id": "a"}).encode()
    assert post(srv.port, "/hook", hook) == 200
    assert sink.wait(1)[0] == ("hook", {"hook_event_name": "Stop", "session_id": "a"})
    assert post(srv.port, "/hook", hook, token="wrong") == 401
    assert post(srv.port, "/hook", hook, host="evil.example") == 403
    assert post(srv.port, "/hook", b"{nope") == 400
    assert post(srv.port, "/hook", b"[1,2]") == 400
    assert post(srv.port, "/nope", hook) == 404
    assert post(srv.port, "/status", b'{"rate_limits":{}}') == 200
    assert len(sink.wait(2)) == 2
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{srv.port}/health", timeout=3) as r:
        assert json.load(r) == {"ok": True, "app": "ByteBuddy"}


def test_port_in_use_reports_error(server):
    srv, _, _ = server
    second = EventServer(srv.port, TOKEN, lambda k, p: None)
    assert not second.start() and "unavailable" in second.error


def test_token_created_once(tmp_path):
    t1 = load_or_create_token(tmp_path)
    assert len(t1) >= 24 and load_or_create_token(tmp_path) == t1


HOOK_JSON = json.dumps({"hook_event_name": "Notification", "session_id": "s", "cwd": "C:\\x\\proj",
                        "message": "Claude needs your permission",
                        "notification_type": "permission_prompt"})


def _git_bash() -> str | None:
    for c in (os.environ.get("CLAUDE_CODE_GIT_BASH_PATH"), r"C:\Program Files\Git\bin\bash.exe",
              shutil.which("bash")):
        if c and os.path.isfile(c) and "system32" not in c.lower():
            return c
    return None


@pytest.mark.skipif(_git_bash() is None, reason="Git Bash not installed")
def test_bash_hook_forwards_silently(server):
    srv, sink, home = server
    env = dict(os.environ, BYTEBUDDY_HOME=str(home))
    r = subprocess.run([_git_bash(), str(INTEG / "byte_hook.sh")], input=HOOK_JSON.encode(),
                       capture_output=True, env=env, timeout=10)
    assert r.returncode == 0 and r.stdout == b""
    kind, payload = sink.wait(1)[0]
    assert kind == "hook" and payload["notification_type"] == "permission_prompt"


@pytest.mark.parametrize("ps", ["powershell", "pwsh"])
def test_powershell_hook_forwards_silently(server, ps):
    exe = shutil.which(ps)
    if exe is None:
        pytest.skip(f"{ps} not installed")
    srv, sink, home = server
    env = dict(os.environ, BYTEBUDDY_HOME=str(home))
    r = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(INTEG / "byte_hook.ps1")], input=HOOK_JSON.encode(),
                       capture_output=True, env=env, timeout=20)
    assert r.returncode == 0 and r.stdout.strip() == b""
    assert sink.wait(1)[0][1]["session_id"] == "s"


@pytest.mark.skipif(_git_bash() is None, reason="Git Bash not installed")
def test_hooks_exit_zero_fast_when_pet_not_running(tmp_path):
    (tmp_path / "token").write_text(TOKEN)
    (tmp_path / "port").write_text("1")                 # nothing listens on port 1
    env = dict(os.environ, BYTEBUDDY_HOME=str(tmp_path))
    t = time.perf_counter()
    r = subprocess.run([_git_bash(), str(INTEG / "byte_hook.sh")], input=HOOK_JSON.encode(),
                       capture_output=True, env=env, timeout=10)
    assert r.returncode == 0 and r.stdout == b"" and time.perf_counter() - t < 3
    env["BYTEBUDDY_HOME"] = str(tmp_path / "missing")  # no token at all
    r = subprocess.run([_git_bash(), str(INTEG / "byte_hook.sh")], input=HOOK_JSON.encode(),
                       capture_output=True, env=env, timeout=10)
    assert r.returncode == 0 and r.stdout == b""


STATUS = {"model": {"id": "claude-opus-5-5", "display_name": "Opus"},
          "context_window": {"used_percentage": 8, "remaining_percentage": 92},
          "rate_limits": {"five_hour": {"used_percentage": 23.5, "resets_at": 1738425600},
                          "seven_day": {"used_percentage": 41.2, "resets_at": 1738857600}}}


def run_statusline(args, data, home):
    env = dict(os.environ, BYTEBUDDY_HOME=str(home))
    return subprocess.run([sys.executable, str(INTEG / "byte_statusline.py"), *args],
                          input=json.dumps(data).encode(), capture_output=True, env=env, timeout=15)


def test_statusline_prints_and_forwards(server):
    srv, sink, home = server
    r = run_statusline([], STATUS, home)
    assert r.returncode == 0
    assert r.stdout.decode("utf-8").strip() == "Opus · ctx 8% · 5h 24%"   # 23.5 rounds to 24
    kind, payload = sink.wait(1)[0]
    assert kind == "status" and payload["rate_limits"]["five_hour"]["used_percentage"] == 23.5


def test_statusline_handles_missing_fields_and_no_pet(tmp_path):
    r = run_statusline([], {"model": {"display_name": "Opus"}}, tmp_path)
    assert r.returncode == 0 and r.stdout.decode("utf-8").strip() == "Opus"
    r = run_statusline([], {}, tmp_path)
    assert r.returncode == 0 and r.stdout.decode("utf-8").strip() == "Claude"
    week = {"rate_limits": {"seven_day": {"used_percentage": 91}}, "model": {"display_name": "S"}}
    assert run_statusline([], week, tmp_path).stdout.decode("utf-8").strip() == "S · 7d 91%"


@pytest.mark.skipif(_git_bash() is None, reason="Git Bash not installed")
def test_statusline_chains_existing_command(server):
    srv, sink, home = server
    r = run_statusline(["--chain", "echo \"mine: $(cat | wc -c)\""], STATUS, home)
    out = r.stdout.decode("utf-8").strip()
    assert r.returncode == 0 and out.startswith("mine: ") and int(out.split()[-1]) > 50
    assert sink.wait(1)[0][0] == "status"


def test_setup_snippet(tmp_path):
    scripts = Path("C:/Users/me/AppData/Roaming/ByteBuddy/integrations")
    cmd = hook_command(scripts, "bash")
    assert cmd == 'bash "C:/Users/me/AppData/Roaming/ByteBuddy/integrations/byte_hook.sh"'
    assert "-File" in hook_command(scripts, "powershell")
    sl = statusline_command(r"D:\venv\Scripts\python.exe", scripts)
    assert sl == '"D:/venv/Scripts/python.exe" "C:/Users/me/AppData/Roaming/ByteBuddy/integrations/byte_statusline.py"'
    chained = statusline_command("py", scripts, existing="~/.claude/it's.sh")
    assert chained.endswith(" --chain " + bash_quote("~/.claude/it's.sh"))
    snip = build_snippet(cmd, sl)
    assert set(snip["hooks"]) == {"SessionStart", "UserPromptSubmit", "PreToolUse", "Notification",
                                  "PostToolUse", "Stop", "SessionEnd"}
    assert snip["hooks"]["PreToolUse"][0]["matcher"] == "Read|Grep|Glob"
    assert "matcher" not in snip["hooks"]["Stop"][0]
    h = snip["hooks"]["Notification"][0]["hooks"][0]
    assert h == {"type": "command", "command": cmd, "async": True, "timeout": 5}
    assert snip["statusLine"]["type"] == "command"


def test_bash_quote_round_trips_through_git_bash():
    bash = _git_bash()
    if bash is None:
        pytest.skip("Git Bash not installed")
    s = "it's \"quoted\" $HOME `x`"
    r = subprocess.run([bash, "-c", "printf %s " + bash_quote(s)], capture_output=True, timeout=10)
    assert r.stdout.decode() == s


def test_existing_config(tmp_path):
    p = tmp_path / "settings.json"
    assert existing_config(p) == (None, [])
    p.write_text(json.dumps({"statusLine": {"type": "command", "command": "~/sl.sh"},
                             "hooks": {"Stop": [{"hooks": []}], "PreToolUse": []}}))
    assert existing_config(p) == ("~/sl.sh", ["Stop"])
    p.write_text(json.dumps({"statusLine": {"command": "python x/byte_statusline.py"}}))
    assert existing_config(p) == (None, [])
    p.write_text("{broken")
    assert existing_config(p) == (None, [])


def test_pick_session_window():
    wins = [(1, "Chrome_WidgetWin_1", "Google Chrome"),
            (2, "CASCADIA_HOSTING_WINDOW_CLASS", "Windows PowerShell"),
            (3, "Chrome_WidgetWin_1", "main.py - my-app - Visual Studio Code"),
            (4, "Notepad", "notes about my-app")]
    assert pick_session_window("my-app", wins, foreground=1) == 3     # editor titled with project
    assert pick_session_window("other", wins, foreground=2) == 2      # foreground terminal
    assert pick_session_window("other", wins, foreground=1) == 2      # topmost terminal/editor
    assert pick_session_window("notes", [(4, "Notepad", "notes about my-app")], None) == 4
    assert pick_session_window("", [(1, "Notepad", "x")], None) is None
