"""Localhost HTTP server receiving Claude Code events from the integration scripts.

    POST /hook    raw hook JSON           (header X-Byte-Token required)
    POST /status  raw status-line JSON    (header X-Byte-Token required)
    GET  /health  {"ok": true, "app": "ByteBuddy"}

Binds 127.0.0.1 only. Runs on a daemon thread; payloads reach Qt through a queued signal.
Payload contents (prompts, messages) are never logged.
"""
from __future__ import annotations

import hmac
import json
import logging
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

DEFAULT_PORT = 47770
MAX_BODY = 1 << 20                   # 1 MiB: hook payloads carry prompts / messages
ALLOWED_HOSTS = ("127.0.0.1", "localhost")
TOKEN_FILE = "token"
PORT_FILE = "port"


def load_or_create_token(app_dir: Path) -> str:
    """Random per-install token in <app_dir>/token (created on first run)."""
    path = app_dir / TOKEN_FILE
    try:
        tok = path.read_text(encoding="utf-8").strip()
        if len(tok) >= 16:
            return tok
    except OSError:
        pass
    tok = secrets.token_urlsafe(24)
    path.write_text(tok, encoding="utf-8")
    return tok


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:   # silence default stderr access log
        pass

    def _reply(self, code: int, body: dict | None = None) -> None:
        if self.command == "POST" and not getattr(self, "_body_read", False):
            self._drain()
        data = json.dumps(body or {}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self) -> bool:
        # Defeats DNS-rebinding: a browser page on evil.com resolving to 127.0.0.1 sends Host: evil.com
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ALLOWED_HOSTS

    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._reply(403, {"error": "bad host"})
        if self.path.split("?")[0] == "/health":
            return self._reply(200, {"ok": True, "app": "ByteBuddy"})
        self._reply(404, {"error": "not found"})

    def _drain(self) -> None:
        """Read (and drop) a small request body before an early error reply. Closing a socket
        with unread data makes Windows reset the connection, and the client never sees the
        reply."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return
        if 0 < length <= MAX_BODY:
            self.rfile.read(length)
        self._body_read = True

    def do_POST(self) -> None:  # noqa: N802
        route = self.path.split("?")[0]
        self._body_read = False     # _reply drains an unread body (see _drain)
        if route not in ("/hook", "/status"):
            return self._reply(404, {"error": "not found"})
        if not self._host_ok():
            return self._reply(403, {"error": "bad host"})
        token = self.headers.get("X-Byte-Token", "")
        if not hmac.compare_digest(token.encode(), self.server.token.encode()):
            return self._reply(401, {"error": "bad token"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._reply(400, {"error": "bad length"})
        if length <= 0 or length > MAX_BODY:
            return self._reply(413 if length > MAX_BODY else 400, {"error": "bad body size"})
        try:
            raw = self.rfile.read(length)
            self._body_read = True
            payload = json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            return self._reply(400, {"error": "bad json"})
        if not isinstance(payload, dict):
            return self._reply(400, {"error": "expected an object"})
        self._reply(200, {"ok": True})
        try:
            self.server.on_event(route.lstrip("/"), payload)
        except Exception:
            log.exception("event handler failed")


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False      # Windows: reuse would let two servers share the port

    def __init__(self, port: int, token: str, on_event: Callable[[str, dict], None]) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.token = token
        self.on_event = on_event


class EventServer:
    """Owns the server thread. `on_event(kind, payload)` runs on the server thread."""

    def __init__(self, port: int, token: str, on_event: Callable[[str, dict], None]) -> None:
        self.requested_port = port
        self._token = token
        self._on_event = on_event
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None
        self.error: str | None = None

    @property
    def port(self) -> int | None:
        return self._server.server_address[1] if self._server else None

    def start(self) -> bool:
        try:
            self._server = _Server(self.requested_port, self._token, self._on_event)
        except OSError as e:
            self.error = f"port {self.requested_port} is unavailable ({e.strerror or e})"
            log.error("event server: %s", self.error)
            return False
        self._thread = threading.Thread(target=self._server.serve_forever, name="byte-events",
                                        kwargs={"poll_interval": 0.5}, daemon=True)
        self._thread.start()
        log.info("listening for Claude Code events on 127.0.0.1:%d", self.port)
        return True

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
