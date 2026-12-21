"""Tracks Claude Code sessions and usage limits from hook / status-line payloads. Pure Python.

Hook events (field names per the Claude Code hooks reference):
    SessionStart       -> register session (pet wakes / hops); `source` "compact" (after
                          /compact or auto-compaction) or "clear" resets the context gauge
    UserPromptSubmit   -> thinking
    PreToolUse         -> `tool_name` Read / Grep / Glob: reading (READING_S after the last
                          read); any other tool: thinking
    PostToolUse        -> thinking again (e.g. after you approved a permission prompt); doesn't
                          cut a reading spell short
    Notification       -> waiting: `notification_type` permission_prompt / elicitation_dialog /
                          agent_needs_input are urgent; idle_prompt is gentle ("your turn")
    Stop               -> done: celebrate for CELEBRATE_S, then idle
    SessionEnd         -> unregister
Status line JSON: `rate_limits.five_hour|seven_day.{used_percentage (0-100), resets_at (epoch s)}`,
each part possibly absent; `session_id` + `context_window.used_percentage` (may be null) feed
the per-session context gauge (>= CONTEXT_FULL_PCT while the session is idle -> context_full).

Times are wall-clock epoch seconds, injected for tests.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

URGENT_TYPES = frozenset({"permission_prompt", "elicitation_dialog", "agent_needs_input"})
GENTLE_TYPES = frozenset({"idle_prompt"})
CELEBRATE_S = 2.0
ESCALATE_BOUNCE_S = 120.0       # waiting this long: wave bigger / bounce
ESCALATE_TOAST_S = 300.0        # waiting this long: one more toast
STALE_THINKING_S = 30 * 60.0    # no events while "thinking" this long: assume it died
STALE_SESSION_S = 12 * 3600.0   # forget sessions silent for this long

READ_TOOLS = frozenset({"Read", "Grep", "Glob"})
READING_S = 4.0                 # show `reading` this long after Claude's last read
CONTEXT_FULL_PCT = 85.0

LIMIT_TIRED_PCT = 75.0
LIMIT_SLEEP_PCT = 95.0
WEEKLY_WORRY_PCT = 90.0


@dataclass
class Session:
    id: str
    cwd: str = ""
    state: str = "idle"           # idle | thinking | reading | waiting
    urgent: bool = False          # waiting on a permission prompt / question (vs. "your turn")
    since: float = 0.0            # when the current state began
    last_seen: float = 0.0
    escalation_toasted: bool = False
    context_pct: float | None = None   # context window used, from the status line

    @property
    def project(self) -> str:
        """Folder name of the session's cwd (used to find its terminal / editor window)."""
        p = self.cwd.replace("\\", "/").rstrip("/")
        return os.path.basename(p) if p else ""


@dataclass
class Window:
    used_pct: float
    resets_at: float | None


@dataclass(frozen=True)
class ClaudeView:
    waiting: tuple[Session, ...] = ()     # oldest first
    thinking: bool = False
    reading: bool = False                 # Claude is reading / searching files
    context_full: bool = False            # an idle session's context is nearly full
    celebrating: bool = False
    escalated: bool = False               # oldest waiting session has waited >= ESCALATE_BOUNCE_S
    five_hour_pct: float | None = None
    five_hour_resets_at: float | None = None
    seven_day_pct: float | None = None
    seven_day_resets_at: float | None = None

    @property
    def limit_sleep(self) -> bool:
        return self.five_hour_pct is not None and self.five_hour_pct >= LIMIT_SLEEP_PCT

    @property
    def limit_tired(self) -> bool:
        return self.five_hour_pct is not None and self.five_hour_pct >= LIMIT_TIRED_PCT

    @property
    def weekly_worry(self) -> bool:
        return self.seven_day_pct is not None and self.seven_day_pct >= WEEKLY_WORRY_PCT


@dataclass(frozen=True)
class Event:
    kind: str                 # session_start | needs_approval | your_turn | finished | still_waiting
    session: Session | None = None


def _pct(v: float) -> float:
    return max(0.0, min(100.0, v))


def _num(v) -> float | None:
    try:
        return None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


@dataclass
class ClaudeState:
    sessions: dict[str, Session] = field(default_factory=dict)
    celebrate_until: float = -1e18
    five_hour: Window | None = None
    seven_day: Window | None = None

    # -- inputs -----------------------------------------------------------------------
    def handle_hook(self, payload: dict, now: float) -> list[Event]:
        name = payload.get("hook_event_name")
        sid = str(payload.get("session_id") or "unknown")
        cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else ""

        if name == "SessionEnd":
            self.sessions.pop(sid, None)
            return []
        s = self.sessions.get(sid)
        if s is None:
            s = self.sessions[sid] = Session(sid, cwd, since=now, last_seen=now)
        s.last_seen = now
        if cwd:
            s.cwd = cwd

        if name == "SessionStart":
            source = payload.get("source")
            if source in ("compact", "clear"):
                s.context_pct = None          # fresh context; the next status line refills it
            if source == "compact":           # same session carrying on: no hello hop
                return []
            self._set(s, "idle", now)
            return [Event("session_start", s)]
        if name == "UserPromptSubmit":
            self._set(s, "thinking", now)
        elif name == "PreToolUse" and payload.get("tool_name") in READ_TOOLS:
            self._set(s, "reading", now)
        elif name in ("PreToolUse", "PostToolUse"):
            # a PostToolUse lets a reading spell run its course
            keep = ("thinking", "reading") if name == "PostToolUse" else ("thinking",)
            if s.state not in keep:
                self._set(s, "thinking", now)
        elif name == "Notification":
            ntype = payload.get("notification_type")
            if ntype in URGENT_TYPES:
                was = s.state == "waiting" and s.urgent
                self._set(s, "waiting", now, urgent=True)
                return [] if was else [Event("needs_approval", s)]
            if ntype in GENTLE_TYPES and s.state != "waiting":
                self._set(s, "waiting", now, urgent=False)
                return [Event("your_turn", s)]
        elif name == "Stop":
            self._set(s, "idle", now)
            self.celebrate_until = now + CELEBRATE_S
            return [Event("finished", s)]
        return []

    def handle_status(self, payload: dict, now: float) -> None:
        sid = payload.get("session_id")
        if isinstance(sid, str) and sid:
            s = self.sessions.get(sid)
            if s is None:
                cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else ""
                s = self.sessions[sid] = Session(sid, cwd, since=now, last_seen=now)
            s.last_seen = now
            cw = payload.get("context_window")
            if isinstance(cw, dict) and "used_percentage" in cw:
                pct = _num(cw.get("used_percentage"))
                s.context_pct = None if pct is None else _pct(pct)
        rl = payload.get("rate_limits")
        if not isinstance(rl, dict):
            return   # absent (not a subscriber / before the first response): keep what we know
        self.five_hour = self._window(rl.get("five_hour"))
        self.seven_day = self._window(rl.get("seven_day"))

    @staticmethod
    def _window(d) -> Window | None:
        if not isinstance(d, dict):
            return None
        pct = _num(d.get("used_percentage"))
        if pct is None:
            return None
        return Window(_pct(pct), _num(d.get("resets_at")))

    @staticmethod
    def _set(s: Session, state: str, now: float, urgent: bool = False) -> None:
        s.state, s.urgent, s.since = state, urgent, now
        s.escalation_toasted = False

    # -- time -------------------------------------------------------------------------
    def tick(self, now: float) -> list[Event]:
        """Expire stale state; returns `still_waiting` once per long wait."""
        events: list[Event] = []
        for sid, s in list(self.sessions.items()):
            silent = now - s.last_seen
            if silent > STALE_SESSION_S:
                del self.sessions[sid]
                continue
            if s.state == "reading" and now - s.since > READING_S:
                self._set(s, "thinking", now)
            if s.state in ("thinking", "reading") and silent > STALE_THINKING_S:
                self._set(s, "idle", now)
            if (s.state == "waiting" and s.urgent and not s.escalation_toasted
                    and now - s.since >= ESCALATE_TOAST_S):
                s.escalation_toasted = True
                events.append(Event("still_waiting", s))
        for attr in ("five_hour", "seven_day"):
            w: Window | None = getattr(self, attr)
            if w is not None and w.resets_at is not None and w.resets_at <= now:
                setattr(self, attr, None)   # the window reset
        return events

    def view(self, now: float) -> ClaudeView:
        waiting = tuple(sorted((s for s in self.sessions.values() if s.state == "waiting"),
                               key=lambda s: (not s.urgent, s.since)))
        five = self.five_hour if self._live(self.five_hour, now) else None
        seven = self.seven_day if self._live(self.seven_day, now) else None
        return ClaudeView(
            waiting=waiting,
            thinking=any(s.state == "thinking" for s in self.sessions.values()),
            reading=any(s.state == "reading" and now - s.since <= READING_S
                        for s in self.sessions.values()),
            context_full=any(s.state == "idle" and s.context_pct is not None
                             and s.context_pct >= CONTEXT_FULL_PCT
                             for s in self.sessions.values()),
            celebrating=now < self.celebrate_until,
            escalated=bool(waiting) and now - waiting[0].since >= ESCALATE_BOUNCE_S,
            five_hour_pct=five.used_pct if five else None,
            five_hour_resets_at=five.resets_at if five else None,
            seven_day_pct=seven.used_pct if seven else None,
            seven_day_resets_at=seven.resets_at if seven else None,
        )

    @staticmethod
    def _live(w: Window | None, now: float) -> bool:
        return w is not None and (w.resets_at is None or w.resets_at > now)
