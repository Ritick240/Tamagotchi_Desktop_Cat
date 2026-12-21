from byte_pet.claude_bridge import bubble_for
from byte_pet.claude_state import (CELEBRATE_S, ESCALATE_BOUNCE_S, ESCALATE_TOAST_S, ClaudeState,
                                   ClaudeView)

T = 1_800_000_000.0


def hook(name, sid="s1", cwd="C:\\code\\my-app", **extra):
    return {"hook_event_name": name, "session_id": sid, "cwd": cwd,
            "transcript_path": "x.jsonl", **extra}


def kinds(events):
    return [e.kind for e in events]


def test_session_lifecycle():
    st = ClaudeState()
    assert kinds(st.handle_hook(hook("SessionStart", source="startup"), T)) == ["session_start"]
    assert st.sessions["s1"].project == "my-app"
    st.handle_hook(hook("UserPromptSubmit", prompt="hi"), T + 1)
    assert st.view(T + 1).thinking
    ev = st.handle_hook(hook("Stop", stop_hook_active=False), T + 5)
    assert kinds(ev) == ["finished"]
    v = st.view(T + 5)
    assert not v.thinking and v.celebrating
    assert not st.view(T + 5 + CELEBRATE_S + 0.1).celebrating
    st.handle_hook(hook("SessionEnd", reason="prompt_input_exit"), T + 10)
    assert st.sessions == {}


def test_permission_prompt_is_urgent_then_resumes_after_tool_use():
    st = ClaudeState()
    st.handle_hook(hook("UserPromptSubmit"), T)
    ev = st.handle_hook(hook("Notification", message="Claude needs your permission",
                             notification_type="permission_prompt"), T + 6)
    assert kinds(ev) == ["needs_approval"]
    v = st.view(T + 7)
    assert len(v.waiting) == 1 and v.waiting[0].urgent and not v.thinking
    assert st.handle_hook(hook("Notification", notification_type="permission_prompt"), T + 8) == []
    st.handle_hook(hook("PostToolUse", tool_name="Bash"), T + 20)
    v = st.view(T + 20)
    assert v.waiting == () and v.thinking


def test_idle_prompt_is_gentle_and_cleared_by_prompt():
    st = ClaudeState()
    st.handle_hook(hook("Stop"), T)
    ev = st.handle_hook(hook("Notification", notification_type="idle_prompt"), T + 60)
    assert kinds(ev) == ["your_turn"]
    assert not st.view(T + 61).waiting[0].urgent
    st.handle_hook(hook("UserPromptSubmit"), T + 70)
    assert st.view(T + 70).waiting == ()


def test_idle_prompt_does_not_downgrade_urgent_wait():
    st = ClaudeState()
    st.handle_hook(hook("Notification", notification_type="permission_prompt"), T)
    st.handle_hook(hook("Notification", notification_type="idle_prompt"), T + 60)
    assert st.view(T + 61).waiting[0].urgent


def test_unknown_notification_types_ignored():
    st = ClaudeState()
    st.handle_hook(hook("UserPromptSubmit"), T)
    assert st.handle_hook(hook("Notification", notification_type="auth_success"), T + 1) == []
    assert st.view(T + 1).thinking


def test_multiple_sessions_urgent_first_then_oldest():
    st = ClaudeState()
    st.handle_hook(hook("Notification", sid="a", cwd="/x/alpha", notification_type="idle_prompt"), T)
    st.handle_hook(hook("Notification", sid="b", cwd="/x/beta", notification_type="permission_prompt"), T + 5)
    st.handle_hook(hook("Notification", sid="c", cwd="/x/gamma", notification_type="permission_prompt"), T + 9)
    v = st.view(T + 10)
    assert [s.project for s in v.waiting] == ["beta", "gamma", "alpha"]


def test_events_for_unknown_session_register_it():
    st = ClaudeState()
    st.handle_hook({"hook_event_name": "UserPromptSubmit", "session_id": "zz"}, T)
    assert "zz" in st.sessions and st.view(T).thinking


def test_escalation_bounce_and_single_toast():
    st = ClaudeState()
    st.handle_hook(hook("Notification", notification_type="permission_prompt"), T)
    assert not st.view(T + ESCALATE_BOUNCE_S - 1).escalated
    assert st.view(T + ESCALATE_BOUNCE_S + 1).escalated
    assert st.tick(T + ESCALATE_TOAST_S - 1) == []
    assert kinds(st.tick(T + ESCALATE_TOAST_S + 1)) == ["still_waiting"]
    assert st.tick(T + ESCALATE_TOAST_S + 30) == []


def test_stale_thinking_and_sessions_expire():
    st = ClaudeState()
    st.handle_hook(hook("UserPromptSubmit"), T)
    st.tick(T + 31 * 60)
    assert not st.view(T + 31 * 60).thinking
    st.tick(T + 13 * 3600)
    assert st.sessions == {}


def status(five=None, five_reset=None, seven=None, seven_reset=None):
    rl = {}
    if five is not None:
        rl["five_hour"] = {"used_percentage": five, "resets_at": five_reset}
    if seven is not None:
        rl["seven_day"] = {"used_percentage": seven, "resets_at": seven_reset}
    return {"model": {"display_name": "Opus"}, "context_window": {"used_percentage": 8},
            "rate_limits": rl}


def test_rate_limits_drive_tired_and_sleep():
    st = ClaudeState()
    st.handle_status(status(five=50, five_reset=T + 3600), T)
    v = st.view(T)
    assert v.five_hour_pct == 50 and not v.limit_tired and not v.limit_sleep
    st.handle_status(status(five=80, five_reset=T + 3600), T)
    assert st.view(T).limit_tired and not st.view(T).limit_sleep
    st.handle_status(status(five=100, five_reset=T + 3600, seven=93, seven_reset=T + 86400), T)
    v = st.view(T)
    assert v.limit_sleep and v.weekly_worry and v.five_hour_resets_at == T + 3600
    # the window resets: limits vanish
    assert not st.view(T + 3601).limit_sleep
    st.tick(T + 3601)
    assert st.five_hour is None and st.seven_day is not None


def test_status_without_rate_limits_keeps_last_known_and_bad_values_ignored():
    st = ClaudeState()
    st.handle_status(status(five=96, five_reset=T + 100), T)
    st.handle_status({"model": {"display_name": "Opus"}}, T + 1)        # no rate_limits key
    assert st.view(T + 1).limit_sleep
    st.handle_status({"rate_limits": {"five_hour": {"used_percentage": "lots"}}}, T + 2)
    assert st.view(T + 2).five_hour_pct is None
    st.handle_status({"rate_limits": {"five_hour": {"used_percentage": 150}}}, T + 3)
    assert st.view(T + 3).five_hour_pct == 100   # clamped; no resets_at -> stays until replaced


def test_bubble_texts():
    st = ClaudeState()
    st.handle_hook(hook("Notification", notification_type="permission_prompt"), T)
    v = st.view(T + 1)
    assert bubble_for(v, False, False, T + 1) == ("Claude needs your approval! · my-app", "urgent")
    assert bubble_for(v, True, False, T + 1) == ("", "normal")          # you're on it: no nag
    v = st.view(T + 200)
    assert bubble_for(v, False, False, T + 200)[0].startswith("Still waiting… 3 min")
    st2 = ClaudeState()
    st2.handle_status(status(five=99, five_reset=T + 600), T)
    text, style = bubble_for(st2.view(T), False, False, T)
    assert text.startswith("Zzz… back at ") and style == "sleepy" and len(text.split()[-1]) == 5
    weekly = ClaudeView(seven_day_pct=92.4)
    assert bubble_for(weekly, False, True, T)[0] == "Weekly limit at 92%…"
    assert bubble_for(weekly, False, False, T)[0] == ""


# -- reading and the context gauge --------------------------------------------------------------
from byte_pet.claude_state import CONTEXT_FULL_PCT, READING_S  # noqa: E402


def _hook(st, name, now, **kw):
    return st.handle_hook({"hook_event_name": name, "session_id": "s1", "cwd": "C:/x/proj", **kw}, now)


def test_reading_tools_show_reading_for_a_few_seconds():
    st = ClaudeState()
    _hook(st, "UserPromptSubmit", 0.0)
    _hook(st, "PreToolUse", 1.0, tool_name="Read")
    v = st.view(1.1)
    assert v.reading and not v.thinking
    _hook(st, "PostToolUse", 1.2, tool_name="Read")      # doesn't cut it short
    assert st.view(1.3).reading
    st.tick(1.0 + READING_S + 0.1)
    v = st.view(1.0 + READING_S + 0.1)
    assert v.thinking and not v.reading


def test_other_tools_and_states_end_reading():
    st = ClaudeState()
    _hook(st, "PreToolUse", 0.0, tool_name="Grep")
    _hook(st, "PreToolUse", 0.5, tool_name="Bash")
    assert st.view(0.6).thinking and not st.view(0.6).reading
    _hook(st, "PreToolUse", 1.0, tool_name="Glob")
    _hook(st, "Notification", 1.5, notification_type="permission_prompt")
    v = st.view(1.6)
    assert v.waiting and not v.reading
    _hook(st, "PreToolUse", 2.0, tool_name="Read")
    _hook(st, "Stop", 2.5)
    assert not st.view(2.6).reading and st.view(2.6).celebrating


def test_context_full_when_idle_and_cleared_by_compact():
    st = ClaudeState()
    _hook(st, "SessionStart", 0.0, source="startup")
    st.handle_status({"session_id": "s1", "context_window": {"used_percentage": 90}}, 1.0)
    assert st.view(1.0).context_full
    _hook(st, "UserPromptSubmit", 2.0)                    # busy: thinking wins, gauge waits
    assert not st.view(2.0).context_full
    _hook(st, "Stop", 3.0)
    assert st.view(3.0).context_full
    events = _hook(st, "SessionStart", 4.0, source="compact")
    assert events == [] and not st.view(4.0).context_full   # no hello hop for a compaction
    st.handle_status({"session_id": "s1", "context_window": {"used_percentage": 12}}, 5.0)
    assert not st.view(5.0).context_full


def test_context_gauge_threshold_and_missing_values():
    st = ClaudeState()
    st.handle_status({"session_id": "a", "context_window": {"used_percentage": CONTEXT_FULL_PCT - 0.1}}, 0)
    assert not st.view(0).context_full
    st.handle_status({"session_id": "a", "context_window": {"used_percentage": None}}, 1)
    assert not st.view(1).context_full                       # null early in a session
    st.handle_status({"session_id": "a", "context_window": {"used_percentage": 130}}, 2)
    assert st.sessions["a"].context_pct == 100.0
    st.handle_status({"context_window": {"used_percentage": 99}}, 3)   # no session id: ignored
    assert set(st.sessions) == {"a"}


def test_clear_resets_the_gauge_but_still_says_hello():
    st = ClaudeState()
    st.handle_status({"session_id": "s1", "context_window": {"used_percentage": 95}}, 0)
    events = _hook(st, "SessionStart", 1.0, source="clear")
    assert [e.kind for e in events] == ["session_start"]
    assert not st.view(1.0).context_full
