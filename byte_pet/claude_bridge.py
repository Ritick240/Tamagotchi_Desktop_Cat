"""Connects Claude Code events to Byte: server -> ClaudeState -> brain inputs, bubble, toasts.

Runs on the Qt thread. The event server thread hands payloads over through a queued signal.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from . import world as win
from .bubble import SpeechBubble
from .claude_state import ClaudeState, ClaudeView, Event, Session
from .events_server import PORT_FILE, EventServer, load_or_create_token
from .notify import Notifier
from .pet_window import PetWindow
from .sounds import Sounds

log = logging.getLogger(__name__)

TICK_MS = 1000
TARGET_REFRESH_S = 2.0          # re-find the waiting session's window at most this often
USER_ACTIVE_S = 10.0            # input this recent in the session's window = you're on it
WEEKLY_BUBBLE_EVERY_S = 30 * 60
WEEKLY_BUBBLE_FOR_S = 6.0


def reset_time_text(resets_at: float | None) -> str:
    if not resets_at:
        return ""
    return datetime.fromtimestamp(resets_at).strftime("%H:%M")


def bubble_for(view: ClaudeView, user_active: bool, weekly_now: bool, now: float) -> tuple[str, str]:
    """(text, style) for the speech bubble given the current Claude view. Pure."""
    if view.waiting and not user_active:
        s = view.waiting[0]
        where = f" · {s.project}" if s.project else ""
        if s.urgent:
            mins = int((now - s.since) // 60)
            text = "Claude needs your approval!" if mins < 2 else f"Still waiting… {mins} min"
            return text + where, "urgent"
        return "Your turn!" + where, "normal"
    if view.limit_sleep:
        at = reset_time_text(view.five_hour_resets_at)
        return ("Zzz… back at " + at) if at else "Zzz… usage limit", "sleepy"
    if weekly_now and view.weekly_worry and view.seven_day_pct is not None:
        return f"Weekly limit at {view.seven_day_pct:.0f}%…", "normal"
    return "", "normal"


class _Relay(QObject):
    """Lives on the Qt thread; emitting from the server thread queues the call."""
    event = Signal(str, object)


class ClaudeBridge(QObject):
    def __init__(self, window: PetWindow, notifier: Notifier, app_dir: Path, port: int,
                 sounds: Sounds | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.window = window
        self.notifier = notifier
        self.sounds = sounds or Sounds(enabled=False)
        self.walk_to_windows = True           # off during do-not-disturb
        self.last_port_error = ""
        self.app_dir = app_dir
        self.state = ClaudeState()
        self.view = ClaudeView()
        self.bubble = SpeechBubble()
        self.wake_pet = lambda: None          # set by Pet: wake Byte on SessionStart
        self._target: tuple[str, int | None, float] | None = None   # (session id, hwnd, found at)
        self._target_hwnd: int | None = None
        self._user_active = False
        self._weekly_until = 0.0
        self._next_weekly = 0.0
        self.last_activity = time.monotonic()   # last Claude Code hook event
        self._note: tuple[str, float] = ("", 0.0)   # (pet's own bubble text, until time.time())
        self._message: tuple[str, float] = ("", 0.0)  # a friend's chat message: shown above all

        self._relay = _Relay()
        self._relay.event.connect(self._on_event)
        self.token = load_or_create_token(app_dir)
        self.server = self._start_server(port)

        window.moved.connect(self.bubble.follow)
        window.visibility_changed.connect(self._on_pet_visibility)

        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # -- status for the setup dialog / tray ---------------------------------------------
    @property
    def status_text(self) -> str:
        if self.server.port:
            return f"Byte is listening for Claude Code on 127.0.0.1:{self.server.port}."
        return f"Byte could not start its event server: {self.server.error}."

    def stop(self) -> None:
        self.server.stop()

    def _start_server(self, port: int) -> EventServer:
        server = EventServer(port, self.token, lambda k, p: self._relay.event.emit(k, p))
        if server.start():
            (self.app_dir / PORT_FILE).write_text(str(server.port), encoding="utf-8")
        return server

    def set_port(self, port: int) -> bool:
        """Move the event server to another port. On failure the old port keeps working.
        The hook scripts read the port file, so they follow without any settings change."""
        if port == self.server.port:
            return True
        new = self._start_server(port)
        if not new.port:
            log.warning("could not move to port %d: %s", port, new.error)
            self.last_port_error = new.error
            if self.server.port:   # put our port back into the file
                (self.app_dir / PORT_FILE).write_text(str(self.server.port), encoding="utf-8")
            return False
        self.server.stop()
        self.server = new
        return True

    # -- events -------------------------------------------------------------------------
    def _on_event(self, kind: str, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        now = time.time()
        try:
            if kind == "hook":
                self.last_activity = time.monotonic()
                for ev in self.state.handle_hook(payload, now):
                    self._react(ev)
            elif kind == "status":
                self.state.handle_status(payload, now)
        except Exception:
            log.exception("handling %s event failed", kind)
        self._refresh(now)

    def _react(self, ev: Event) -> None:
        s = ev.session
        name = s.project if s else ""
        log.info("claude: %s (%s)", ev.kind, name or "?")
        if ev.kind == "session_start":
            self.wake_pet()
            self.window.hop()
        elif ev.kind == "finished":
            self.window.hop()
            self.sounds.play("done")
        elif ev.kind == "needs_approval":
            if not self._is_user_active(s):
                self.sounds.play("alert")
                self.notifier.toast("Claude needs your approval",
                                    f"A Claude Code session{' in ' + name if name else ''} is waiting "
                                    "for you.", key=f"approve:{s.id if s else ''}", min_interval_s=30)
        elif ev.kind == "still_waiting":
            if not self._is_user_active(s):
                self.notifier.toast("Claude is still waiting",
                                    f"{name or 'A session'} has been waiting for 5 minutes.")

    def _tick(self) -> None:
        now = time.time()
        for ev in self.state.tick(now):
            self._react(ev)
        self._refresh(now)

    # -- view -> pet ----------------------------------------------------------------------
    def _refresh(self, now: float) -> None:
        self.view = v = self.state.view(now)
        waiting = v.waiting[0] if v.waiting else None
        target_x = self._target_x(waiting, now)
        self._user_active = self._is_user_active(waiting)
        show_waiting = waiting is not None and not self._user_active

        if now >= self._next_weekly and v.weekly_worry:
            self._next_weekly = now + WEEKLY_BUBBLE_EVERY_S
            self._weekly_until = now + WEEKLY_BUBBLE_FOR_S

        self.window.claude_inputs = dict(
            claude_waiting=show_waiting,
            claude_escalated=show_waiting and v.escalated,
            claude_target_x=target_x if show_waiting and self.walk_to_windows else None,
            claude_celebrate=v.celebrating,
            claude_thinking=v.thinking,
            claude_reading=v.reading,
            context_full=v.context_full,
            limit_sleep=v.limit_sleep,
            limit_tired=v.limit_tired,
        )
        self.window.set_badge(len(v.waiting) if show_waiting else 0)
        text, style = bubble_for(v, self._user_active, now < self._weekly_until, now)
        if not text and now < self._note[1]:
            text, style = self._note[0], "normal"
        if now < self._message[1]:
            text, style = self._message[0], "normal"
        if self.window.is_ghost:      # a ghost doesn't talk
            text = ""
        self.bubble.say(text if self.window.isVisible() else "", style)

    @property
    def claude_quiet_s(self) -> float:
        """Seconds since the last Claude Code event (0 while Claude is busy)."""
        if self.view.thinking or self.view.reading or self.view.waiting:
            return 0.0
        return time.monotonic() - self.last_activity

    def say_note(self, text: str, seconds: float) -> None:
        """Byte's own bubble (coffee break, timer...); Claude's messages take precedence."""
        self._note = (text, time.time() + seconds)
        self._refresh(time.time())

    def show_message(self, text: str, seconds: float) -> None:
        """A chat message: shown even over Claude's bubbles."""
        self._message = (text, time.time() + seconds)
        self._refresh(time.time())
        QTimer.singleShot(int(seconds * 1000) + 50, lambda: self._refresh(time.time()))

    def _target_x(self, s: Session | None, now: float) -> float | None:
        if s is None:
            self._target, self._target_hwnd = None, None
            return None
        if self._target is None or self._target[0] != s.id or now - self._target[2] > TARGET_REFRESH_S:
            try:
                hwnd = win.find_session_window(s.project)
            except Exception:
                log.debug("finding the session window failed", exc_info=True)
                hwnd = None
            self._target = (s.id, hwnd, now)
            self._target_hwnd = hwnd
        if self._target_hwnd is None:
            return None
        try:
            return win.window_center_x(self._target_hwnd, self.window.world.screens)
        except Exception:
            return None

    def _is_user_active(self, s: Session | None) -> bool:
        """You're typing in (or just used) the session's window: don't nag."""
        if s is None or self._target_hwnd is None:
            return False
        try:
            return (win.foreground_window() == self._target_hwnd
                    and win.seconds_since_input() < USER_ACTIVE_S)
        except Exception:
            return False

    def _on_pet_visibility(self, visible: bool) -> None:
        if not visible:
            self.bubble.say("")
        else:
            self._refresh(time.time())

    # -- clicks ---------------------------------------------------------------------------
    def on_pet_clicked(self) -> bool:
        """If Byte is waving for a session, bring its window to the front. True if handled."""
        if not self.window.claude_inputs.get("claude_waiting") or self._target_hwnd is None:
            return False
        ok = win.bring_to_front(self._target_hwnd)
        log.info("bring session window to front: %s", "ok" if ok else "refused by Windows")
        return True
