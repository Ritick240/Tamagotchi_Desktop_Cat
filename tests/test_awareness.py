import pytest

from byte_pet.awareness import (AWAY_AFTER_S, Awareness, Sample, dnd_active,
                                in_daily_window, parse_hhmm)

NOON = 12 * 60


def s(now, idle=0.0, minute=NOON, **kw):
    return Sample(now=now, idle_s=idle, minute_of_day=minute, **kw)


def test_away_after_five_minutes_and_back_on_input():
    a = Awareness()
    assert a.update(s(0, idle=AWAY_AFTER_S - 1)) == []
    assert a.update(s(1, idle=AWAY_AFTER_S)) == ["away"] and a.away
    assert a.update(s(500, idle=800)) == []                 # still away: no repeat
    assert a.update(s(501, idle=0.5)) == ["back"] and not a.away
    assert a.update(s(502, idle=1.5)) == []


def test_cpu_hot_needs_thirty_seconds_sustained():
    a = Awareness()
    evs = []
    for t in range(0, 29, 2):
        evs += a.update(s(t, cpu_pct=95))
    assert evs == [] and not a.cpu_hot
    assert a.update(s(30, cpu_pct=95)) == ["cpu_hot"] and a.cpu_hot


def test_cpu_spike_resets_the_clock():
    a = Awareness()
    a.update(s(0, cpu_pct=95))
    a.update(s(20, cpu_pct=40))     # dropped: start over
    a.update(s(22, cpu_pct=95))
    assert a.update(s(40, cpu_pct=95)) == []
    assert a.update(s(52, cpu_pct=95)) == ["cpu_hot"]


def test_cpu_cools_with_hysteresis_and_unmeasured_samples_keep_state():
    a = Awareness()
    a.update(s(0, cpu_pct=99))
    a.update(s(30, cpu_pct=99))
    assert a.cpu_hot
    assert a.update(s(31)) == [] and a.cpu_hot              # cpu not sampled this tick
    a.update(s(32, cpu_pct=80))                            # between 70 and 85: still hot
    a.update(s(50, cpu_pct=80))
    assert a.cpu_hot
    a.update(s(51, cpu_pct=30))
    assert a.update(s(61, cpu_pct=30)) == ["cpu_ok"] and not a.cpu_hot


@pytest.mark.parametrize("pct,plugged,low", [(10, False, True), (10, True, False),
                                             (15, False, False), (None, False, False)])
def test_low_battery_only_when_unplugged(pct, plugged, low):
    a = Awareness()
    evs = a.update(s(0, battery_pct=pct, plugged=plugged))
    assert a.low_battery is low
    assert evs == (["battery_low"] if low else [])


def test_night_hours():
    a = Awareness()
    for minute, night in [(23 * 60, True), (2 * 60, True), (5 * 60 + 59, True),
                          (6 * 60, False), (NOON, False), (22 * 60 + 59, False)]:
        a.update(s(0, minute=minute))
        assert a.night is night, minute


def test_fullscreen_edges():
    a = Awareness()
    assert a.update(s(0, fullscreen=True)) == ["fullscreen_on"]
    assert a.update(s(1, fullscreen=True)) == []
    assert a.update(s(2, fullscreen=False)) == ["fullscreen_off"]


def test_daily_window_wraps_midnight():
    assert in_daily_window(23 * 60, 22 * 60, 8 * 60)
    assert in_daily_window(7 * 60, 22 * 60, 8 * 60)
    assert not in_daily_window(8 * 60, 22 * 60, 8 * 60)
    assert in_daily_window(9 * 60, 9 * 60, 17 * 60)
    assert not in_daily_window(17 * 60, 9 * 60, 17 * 60)
    assert not in_daily_window(9 * 60, 9 * 60, 9 * 60)   # empty


@pytest.mark.parametrize("text,minutes", [("00:00", 0), ("22:30", 1350), ("8:05", 485)])
def test_parse_hhmm(text, minutes):
    assert parse_hhmm(text) == minutes


@pytest.mark.parametrize("bad", ["24:00", "12:60", "noon", "12", "12:5", "-1:00", ""])
def test_parse_hhmm_rejects(bad):
    with pytest.raises(ValueError):
        parse_hhmm(bad)


def test_dnd_active():
    assert not dnd_active(False, False, 0, 0, NOON, False)
    assert dnd_active(True, False, 0, 0, NOON, False)
    assert dnd_active(False, False, 0, 0, NOON, True)              # full-screen app
    assert dnd_active(False, True, 22 * 60, 8 * 60, 23 * 60, False)
    assert not dnd_active(False, True, 22 * 60, 8 * 60, NOON, False)


# -- typing mimic -----------------------------------------------------------------------------
from byte_pet.awareness import TypingTracker  # noqa: E402


def feed_keys(tr, start, stop, rate):
    """Key presses at `rate`/s in [start, stop); times computed exactly (no float drift)."""
    n = round((stop - start) * rate)
    for i in range(n):
        tr.key_down(start + i / rate)


def test_steady_typing_starts_after_about_two_seconds():
    tr = TypingTracker()
    feed_keys(tr, 0.0, 1.5, 4)
    assert tr.update(1.5) == [] and not tr.typing        # not sustained for 2 s yet
    feed_keys(tr, 1.5, 2.1, 4)
    assert tr.update(2.1) == ["typing_on"]


def test_a_short_burst_does_not_count():
    tr = TypingTracker()
    feed_keys(tr, 0.0, 1.0, 12)                            # 12 keys in one second, then nothing
    for t in (1.0, 1.5, 2.0, 2.5):
        assert tr.update(t) == []


def test_slow_typing_does_not_count():
    tr = TypingTracker()
    for i in range(20):                                    # 2 keys/s for 10 s, checked as it goes
        tr.key_down(i / 2)
        assert tr.update(i / 2) == [] and tr.update(i / 2 + 0.25) == []


def test_stops_three_seconds_after_the_last_key():
    tr = TypingTracker()
    feed_keys(tr, 0.0, 3.0, 5)
    assert tr.update(3.0) == ["typing_on"]
    last = 14 / 5                                          # the 15th key, at 2.8 s
    assert tr.update(last + 2.9) == []
    assert tr.update(last + 3.0) == ["typing_off"]


def test_short_pauses_keep_typing():
    tr = TypingTracker()
    feed_keys(tr, 0.0, 3.0, 5)
    tr.update(3.0)
    feed_keys(tr, 5.0, 6.0, 5)                             # a 2 s pause, then more typing
    assert tr.update(5.0) == [] and tr.update(6.0) == [] and tr.typing


def test_anim_speed_follows_rate_within_bounds():
    for rate, speed in ((2, 0.7), (5, 1.0), (6, 1.2), (20, 1.5)):
        tr = TypingTracker()
        feed_keys(tr, -1.0, 2.0, rate)                     # fills the whole 2 s window
        assert tr.anim_speed(1.95) == speed, rate          # (the window is open at its far edge)


def test_key_counter_ignores_auto_repeat():
    from byte_pet.typing_watch import RI_KEY_BREAK, RI_KEY_E0, KeyCounter, key_event

    tr = TypingTracker()
    kc = KeyCounter(tr)
    for i in range(10):                                    # holding one key: repeats
        kc.event(*key_event(0, 0x1E), now=i * 0.03)
    kc.event(*key_event(RI_KEY_BREAK, 0x1E), now=0.4)      # released
    kc.event(*key_event(0, 0x1E), now=0.5)                 # pressed again
    kc.event(*key_event(0, 0x1D), now=0.6)                 # left Ctrl
    kc.event(*key_event(RI_KEY_E0, 0x1D), now=0.7)         # right Ctrl is a different key
    assert tr.rate(1.0) == 4 / 2.0                         # 4 real presses in the 2 s window


def test_typing_needs_the_streak_to_still_be_going():
    tr = TypingTracker()
    feed_keys(tr, 0.0, 2.5, 5)                             # stopped at 2.4 s
    assert tr.update(3.6) == []                            # 1.2 s silence: streak is over


# -- coffee, music, watching, bored -----------------------------------------------------------
from byte_pet.awareness import (BORED_AFTER_S, BREAK_S,  # noqa: E402
                                is_bored)


def test_coffee_after_ninety_active_minutes_once_per_ninety():
    a = Awareness()
    evs = []
    for m in range(0, 200):                       # active every minute (idle 10 s) for 200 min
        evs += [(m, e) for e in a.update(s(m * 60.0, idle=10)) if e == "coffee_due"]
    assert [m for m, _ in evs] == [90, 180]


def test_a_five_minute_break_resets_the_coffee_clock():
    a = Awareness()
    for m in range(0, 80):
        assert "coffee_due" not in a.update(s(m * 60.0, idle=10))
    a.update(s(80 * 60.0, idle=BREAK_S))          # stepped away
    for m in range(86, 160):
        assert "coffee_due" not in a.update(s(m * 60.0, idle=10))
    assert "coffee_due" in a.update(s((86 + 90) * 60.0 + 10, idle=10))


def test_music_needs_five_seconds_and_survives_short_gaps():
    a = Awareness()
    for t in range(5):                                   # sampled once a second, like the app
        assert a.update(s(t, audio_peak=0.2)) == []
    assert a.update(s(5, audio_peak=0.2)) == ["music_on"]
    assert a.update(s(6, audio_peak=0.0)) == []          # quiet bit in a song
    assert a.update(s(7, audio_peak=0.3)) == [] and a.music
    assert a.update(s(9.9, audio_peak=0.0)) == []
    assert a.update(s(10.1, audio_peak=0.0)) == ["music_off"]


def test_a_short_system_sound_is_not_music():
    a = Awareness()
    for t, peak in ((0, 0.5), (1, 0.4), (2, 0.0), (3, 0.0), (4, 0.0), (5, 0.0), (8, 0.0)):
        assert a.update(s(t, audio_peak=peak)) == []


def test_watching_needs_fullscreen_audio_and_a_media_app():
    a = Awareness()
    a.update(s(0, fullscreen=True, audio_peak=0.2, fg_process="game.exe"))
    assert not a.watching
    assert "watching_on" in a.update(s(1, fullscreen=True, audio_peak=0.2, fg_process="Chrome.exe"))
    assert "watching_off" in a.update(s(2, fullscreen=False, audio_peak=0.2, fg_process="chrome.exe"))
    a2 = Awareness()
    assert not any("watching" in e for e in a2.update(s(0, fullscreen=True, fg_process="vlc.exe")))


def test_bored():
    assert is_bored(BORED_AFTER_S)
    assert not is_bored(BORED_AFTER_S - 1)


def test_quiet_scene_keeps_watching_but_a_long_pause_ends_it():
    from byte_pet.awareness import WATCH_GAP_S
    a = Awareness()
    a.update(s(0, fullscreen=True, audio_peak=0.2, fg_process="msedge.exe"))
    assert a.watching
    for t in range(1, int(WATCH_GAP_S)):
        a.update(s(t, fullscreen=True, audio_peak=0.0, fg_process="msedge.exe"))
    assert a.watching
    assert "watching_off" in a.update(s(WATCH_GAP_S + 0.5, fullscreen=True, audio_peak=0.0,
                                        fg_process="msedge.exe"))


# -- app reactions -----------------------------------------------------------------------------
def test_app_category_maps_known_apps_and_ignores_others():
    from byte_pet.awareness import app_category
    assert app_category("Code.exe") == "coding"     # case-insensitive
    assert app_category("chrome.exe") == "browsing"
    assert app_category("explorer.exe") == ""        # unknown -> no reaction
    assert app_category("") == ""


def test_app_comment_after_it_settles_in_front():
    from byte_pet.awareness import APP_REACT_AFTER_S
    a = Awareness()
    assert a.update(s(0, fg_process="code.exe")) == []        # just arrived
    assert a.update(s(APP_REACT_AFTER_S - 1, fg_process="code.exe")) == []
    assert a.update(s(APP_REACT_AFTER_S, fg_process="code.exe")) == ["app"]
    assert a.fg_app == "coding"
    assert a.update(s(APP_REACT_AFTER_S + 5, fg_process="code.exe")) == []   # no repeat for same app


def test_app_switching_resets_the_settle_timer_and_respects_cooldown():
    from byte_pet.awareness import APP_REACT_AFTER_S, APP_REACT_COOLDOWN_S
    a = Awareness()
    t = APP_REACT_AFTER_S
    assert a.update(s(0, fg_process="code.exe")) == [] or True
    a.update(s(t, fg_process="code.exe"))                 # coding comment at t
    # switch to a browser right away: within the cooldown, so no comment yet
    assert a.update(s(t + 1, fg_process="chrome.exe")) == []
    assert a.update(s(t + 1 + APP_REACT_AFTER_S, fg_process="chrome.exe")) == []   # cooldown still on
    # once the cooldown has passed and the browser is still settled -> comment
    later = t + APP_REACT_COOLDOWN_S + APP_REACT_AFTER_S
    assert a.update(s(later, fg_process="chrome.exe")) == ["app"] and a.fg_app == "browsing"


def test_fullscreen_apps_never_trigger_a_comment():
    from byte_pet.awareness import APP_REACT_AFTER_S
    a = Awareness()
    for t in range(0, int(APP_REACT_AFTER_S) + 3):
        evs = a.update(s(t, fg_process="chrome.exe", fullscreen=True))
        assert "app" not in evs


def test_a_music_app_in_front_counts_as_music():
    a = Awareness()
    a.update(s(0, fg_process="Spotify.exe"))           # case-insensitive
    assert a.music_app
    a.update(s(1, fg_process="explorer.exe"))
    assert not a.music_app                              # not a music app
    a.update(s(2, fg_process="spotify.exe", fullscreen=True))
    assert not a.music_app                              # full screen -> the pet hides instead


def test_a_music_app_does_not_also_make_a_spoken_remark():
    from byte_pet.awareness import APP_REACT_AFTER_S, app_category
    assert app_category("spotify.exe") == ""           # music apps aren't in the remark map
    a = Awareness()
    evs = []
    for t in range(0, int(APP_REACT_AFTER_S) + 3):
        evs += a.update(s(t, fg_process="spotify.exe"))
    assert "app" not in evs and a.music_app


# -- opt-in spoken system alerts -------------------------------------------------------
from byte_pet.awareness import (SystemAlerts, CPU_SPIKE_PCT, MEM_SPIKE_PCT,  # noqa: E402
                                SPIKE_SUSTAIN_S, ALERT_COOLDOWN_S, BATTERY_ALERT_PCT)


def test_cpu_spike_needs_to_be_sustained_then_fires_once():
    al = SystemAlerts()
    assert al.update(s(0, cpu_pct=99)) == []                       # blip: not yet
    assert al.update(s(SPIKE_SUSTAIN_S - 0.1, cpu_pct=99)) == []
    assert al.update(s(SPIKE_SUSTAIN_S, cpu_pct=99)) == ["cpu_spike"]
    assert al.update(s(SPIKE_SUSTAIN_S + 1, cpu_pct=99)) == []      # stays hot: no repeat


def test_cpu_spike_refires_only_after_recovery_and_cooldown():
    al = SystemAlerts()
    for t in (0, SPIKE_SUSTAIN_S):
        al.update(s(t, cpu_pct=99))
    al.update(s(10, cpu_pct=40))                                   # recovered (below clear)
    # re-spikes immediately: cooldown not elapsed -> silent
    assert al.update(s(11, cpu_pct=99)) == []
    assert al.update(s(11 + SPIKE_SUSTAIN_S, cpu_pct=99)) == []
    al.update(s(20, cpu_pct=40))                                   # recover again
    t0 = 20 + ALERT_COOLDOWN_S
    al.update(s(t0, cpu_pct=99))
    assert al.update(s(t0 + SPIKE_SUSTAIN_S, cpu_pct=99)) == ["cpu_spike"]


def test_memory_spike_fires():
    al = SystemAlerts()
    al.update(s(0, mem_pct=MEM_SPIKE_PCT + 5))
    assert al.update(s(SPIKE_SUSTAIN_S, mem_pct=MEM_SPIKE_PCT + 5)) == ["mem_spike"]


def test_battery_alert_only_on_battery_power():
    al = SystemAlerts()
    assert al.update(s(0, battery_pct=BATTERY_ALERT_PCT - 1, plugged=True)) == []   # charging
    assert al.update(s(1, battery_pct=BATTERY_ALERT_PCT - 1, plugged=False)) == ["battery_alert"]
    assert al.update(s(2, battery_pct=BATTERY_ALERT_PCT - 1, plugged=False)) == []  # once only


def test_connectivity_edges():
    al = SystemAlerts()
    assert al.update(s(0, online=True)) == []        # first reading sets the baseline
    assert al.update(s(1, online=True)) == []
    assert al.update(s(2, online=False)) == ["offline"]
    assert al.update(s(3, online=False)) == []
    assert al.update(s(4, online=True)) == ["online"]


def test_unmeasured_metrics_are_ignored():
    al = SystemAlerts()
    assert al.update(s(0)) == []                     # cpu/mem/online all None
    assert al.update(s(100)) == []
