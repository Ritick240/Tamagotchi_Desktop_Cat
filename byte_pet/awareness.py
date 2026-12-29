"""What's going on with the computer and its user. Pure Python (no Qt, no Win32): it is fed
samples, so it is unit-tested with made-up clocks.

- away:        no keyboard/mouse input for AWAY_AFTER_S -> the pet naps; input again -> "back".
- cpu_hot:     CPU above CPU_HOT_PCT for CPU_HOT_AFTER_S -> sweaty / tired. Cools off after
               CPU_COOL_AFTER_S below CPU_COOL_PCT (hysteresis, so it doesn't flicker).
- low_battery: on battery power (not plugged in) and below LOW_BATTERY_PCT.
- night:       local time within the night hours -> sleepier.
- fullscreen:  a full-screen app is in front -> the pet hides and do-not-disturb turns on.
- coffee_due:  you've been active for COFFEE_AFTER_S without a BREAK_S break (at most once
               per COFFEE_AFTER_S).
- music:       audio has been playing for MUSIC_AFTER_S (short system sounds don't count);
               ends after MUSIC_GAP_S of silence (songs have quiet bits). A music app (Spotify,
               …) in the foreground also counts as music (`music_app`), so the pet listens/dances.
- watching:    a full-screen video: full screen + audio (within WATCH_GAP_S) + a browser /
               media player in front.
- typing:      you're typing steadily -> the pet types along (`TypingTracker`; it only ever
               sees key-down timestamps).
- app:         a recognised kind of app (editor, terminal, browser, art, writing, chat) has
               been in the foreground a few seconds -> the pet says something about it.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

AWAY_AFTER_S = 5 * 60
BACK_WITHIN_S = 5.0            # input this recent after being away = "you're back"
CPU_HOT_PCT = 85.0
CPU_HOT_AFTER_S = 30.0
CPU_COOL_PCT = 70.0
CPU_COOL_AFTER_S = 10.0
LOW_BATTERY_PCT = 15.0
NIGHT_START_MIN = 23 * 60      # 23:00
NIGHT_END_MIN = 6 * 60         # 06:00
COFFEE_AFTER_S = 90 * 60
BREAK_S = 5 * 60
MUSIC_AFTER_S = 5.0
MUSIC_GAP_S = 3.0
WATCH_GAP_S = 15.0             # a quiet scene doesn't end "watching"; a paused video does
AUDIO_PEAK_MIN = 0.003         # peak meter level that counts as "something is playing"
BORED_AFTER_S = 2 * 60
MEDIA_PROCESSES = frozenset({
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe",
    "arc.exe", "iexplore.exe", "vlc.exe", "mpc-hc.exe", "mpc-hc64.exe", "mpc-be64.exe",
    "potplayermini.exe", "potplayermini64.exe", "wmplayer.exe", "video.ui.exe",
    "microsoft.media.player.exe", "mpv.exe", "kodi.exe", "plex.exe", "netflix.exe",
    "applicationframehost.exe",   # UWP apps (Movies & TV, Netflix app) run inside this
})
# Music apps: when one of these is in front, the pet treats it like music playing (headphones,
# and a dance now and then) instead of a spoken remark. Kept out of APP_CATEGORIES on purpose.
MUSIC_APPS = frozenset({
    "spotify.exe", "music.ui.exe", "applemusic.exe", "itunes.exe", "foobar2000.exe",
    "aimp.exe", "deezer.exe", "tidal.exe", "amazon music.exe", "musicbee.exe",
})
APP_REACT_AFTER_S = 4.0        # an app must stay in front this long before the pet comments
APP_REACT_COOLDOWN_S = 90.0    # at most one app comment per this (so switching doesn't chatter)
# Foreground process name (lower case) -> a kind of app the pet recognises. Unlisted = no comment.
APP_CATEGORIES = {
    # code editors / IDEs
    "code.exe": "coding", "code - insiders.exe": "coding", "codium.exe": "coding",
    "cursor.exe": "coding", "devenv.exe": "coding", "pycharm64.exe": "coding",
    "pycharm.exe": "coding", "idea64.exe": "coding", "webstorm64.exe": "coding",
    "rider64.exe": "coding", "clion64.exe": "coding", "goland64.exe": "coding",
    "sublime_text.exe": "coding", "notepad++.exe": "coding", "studio64.exe": "coding",
    "rstudio.exe": "coding", "eclipse.exe": "coding", "fleet.exe": "coding", "zed.exe": "coding",
    # terminals
    "cmd.exe": "terminal", "powershell.exe": "terminal", "pwsh.exe": "terminal",
    "windowsterminal.exe": "terminal", "wt.exe": "terminal", "mintty.exe": "terminal",
    "alacritty.exe": "terminal", "wezterm-gui.exe": "terminal",
    # browsers
    "chrome.exe": "browsing", "msedge.exe": "browsing", "firefox.exe": "browsing",
    "brave.exe": "browsing", "opera.exe": "browsing", "vivaldi.exe": "browsing",
    "arc.exe": "browsing",
    # art / design
    "photoshop.exe": "art", "gimp-2.10.exe": "art", "krita.exe": "art", "blender.exe": "art",
    "illustrator.exe": "art", "inkscape.exe": "art", "figma.exe": "art",
    "clipstudiopaint.exe": "art", "afterfx.exe": "art", "adobe premiere pro.exe": "art",
    # writing / notes
    "winword.exe": "writing", "notepad.exe": "writing", "wordpad.exe": "writing",
    "obsidian.exe": "writing", "notion.exe": "writing", "onenote.exe": "writing",
    "typora.exe": "writing",
    # chat / calls
    "discord.exe": "chatting", "slack.exe": "chatting", "telegram.exe": "chatting",
    "teams.exe": "chatting", "ms-teams.exe": "chatting", "whatsapp.exe": "chatting",
    "zoom.exe": "chatting",
}
# A few friendly things the pet might say for each kind of app (the app watcher picks one).
APP_REMARKS = {
    "coding": ("ooh, code! I'll watch for bugs 🐛", "typeta-typeta… 👩\u200d💻", "what are we building?"),
    "terminal": ("hacker mode 😼", "beep boop… 🖥️", "sudo give treats?"),
    "browsing": ("what are we looking at? 👀", "ooh, the internet 🌐", "don't forget to blink!"),
    "art": ("make something pretty 🎨", "ooh, pretty colours!", "paw-casso at work 🖌️"),
    "writing": ("wordy wordy ✍️", "writing something? 📝", "I'll keep you company"),
    "chatting": ("say hi for me! 👋", "who are we talking to? 💬", "meow to your friends"),
}

TYPING_MIN_RATE = 3.0          # key presses per second...
TYPING_SUSTAIN_S = 2.0         # ...kept up this long starts the typing mimic
TYPING_STOP_S = 3.0            # no key press for this long ends it
STREAK_GAP_S = 1.0             # a longer gap starts a new typing streak
TYPING_NATIVE_RATE = 5.0       # keys/s the `typing` animation shows at 1x
TYPING_SPEED_RANGE = (0.7, 1.5)


def app_category(process_name: str) -> str:
    """The kind of app a foreground process is (coding / browsing / …), or "" if unrecognised."""
    return APP_CATEGORIES.get((process_name or "").strip().lower(), "")


def in_daily_window(minute: int, start: int, end: int) -> bool:
    """True if `minute` (0..1439 since midnight) lies in [start, end), wrapping past midnight.
    start == end means an empty window."""
    if start == end:
        return False
    if start < end:
        return start <= minute < end
    return minute >= start or minute < end


def parse_hhmm(text: str) -> int:
    """'22:30' -> 1350 minutes since midnight. Raises ValueError for anything else."""
    h, sep, m = text.strip().partition(":")
    if not sep or not h.isdigit() or not m.isdigit() or len(m) != 2:
        raise ValueError(f"not a HH:MM time: {text!r}")
    hours, mins = int(h), int(m)
    if not (0 <= hours < 24 and 0 <= mins < 60):
        raise ValueError(f"not a HH:MM time: {text!r}")
    return hours * 60 + mins


@dataclass(frozen=True)
class Sample:
    now: float                         # monotonic-ish seconds
    idle_s: float                      # seconds since the last keyboard/mouse input
    minute_of_day: int                 # local time, 0..1439
    cpu_pct: float | None = None       # None = not measured this time (keep the last verdict)
    battery_pct: float | None = None   # None = no battery
    plugged: bool = True
    fullscreen: bool = False
    audio_peak: float | None = None    # output peak meter 0..1; None = unknown
    fg_process: str = ""               # foreground process name (only needed when full screen)
    mem_pct: float | None = None       # RAM in use, 0..100; None = not measured (keep last)
    online: bool | None = None         # a network adapter is up; None = not measured (keep last)


class Awareness:
    def __init__(self) -> None:
        self.away = False
        self.cpu_hot = False
        self.low_battery = False
        self.night = False
        self.fullscreen = False
        self.music = False
        self.watching = False
        self._hot_since: float | None = None
        self._cool_since: float | None = None
        self._active_since: float | None = None
        self._last_coffee = -1e18
        self._audio_since: float | None = None
        self._audio_last: float = -1e18
        self.music_app = False             # a music app (Spotify, …) is in the foreground
        self.fg_app = ""                   # category the latest "app" event was about
        self._fg_cat = ""                  # category in front right now
        self._fg_since: float | None = None
        self._last_remark_cat = ""
        self._last_remark_at = -1e18

    def update(self, s: Sample) -> list[str]:
        """Feed a sample; returns edge events: away, back, cpu_hot, cpu_ok, battery_low,
        battery_ok, fullscreen_on, fullscreen_off, music_on/off, watching_on/off, app."""
        events: list[str] = []

        if not self.away and s.idle_s >= AWAY_AFTER_S:
            self.away = True
            events.append("away")
        elif self.away and s.idle_s < BACK_WITHIN_S:
            self.away = False
            events.append("back")

        if s.cpu_pct is not None:
            events += self._cpu(s.now, s.cpu_pct)

        low = s.battery_pct is not None and not s.plugged and s.battery_pct < LOW_BATTERY_PCT
        if low != self.low_battery:
            self.low_battery = low
            events.append("battery_low" if low else "battery_ok")

        self.night = in_daily_window(s.minute_of_day, NIGHT_START_MIN, NIGHT_END_MIN)

        if s.fullscreen != self.fullscreen:
            self.fullscreen = s.fullscreen
            events.append("fullscreen_on" if s.fullscreen else "fullscreen_off")

        events += self._coffee(s)
        events += self._music(s)
        watching = (self.fullscreen and self._audio_recent(s.now, WATCH_GAP_S)
                    and s.fg_process.lower() in MEDIA_PROCESSES)
        if watching != self.watching:
            self.watching = watching
            events.append("watching_on" if watching else "watching_off")
        events += self._apps(s)
        return events

    def _apps(self, s: Sample) -> list[str]:
        """Emit "app" once a newly-settled kind of app has been in front for a few seconds
        (not the same kind twice running, and no more than one comment per cooldown). Full-screen
        apps are ignored here (the pet hides for those)."""
        name = (s.fg_process or "").strip().lower()
        self.music_app = not s.fullscreen and name in MUSIC_APPS
        cat = "" if s.fullscreen else app_category(s.fg_process)
        if cat != self._fg_cat:
            self._fg_cat, self._fg_since = cat, s.now
        if (cat and self._fg_since is not None
                and s.now - self._fg_since >= APP_REACT_AFTER_S
                and cat != self._last_remark_cat
                and s.now - self._last_remark_at >= APP_REACT_COOLDOWN_S):
            self._last_remark_cat, self._last_remark_at = cat, s.now
            self.fg_app = cat
            return ["app"]
        return []

    def _coffee(self, s: Sample) -> list[str]:
        if s.idle_s >= BREAK_S:
            self._active_since = None          # a real break
            return []
        if self._active_since is None:
            self._active_since = s.now - s.idle_s
        if (s.now - self._active_since >= COFFEE_AFTER_S
                and s.now - self._last_coffee >= COFFEE_AFTER_S):
            self._last_coffee = s.now
            return ["coffee_due"]
        return []

    def _audio_recent(self, now: float, gap: float = MUSIC_GAP_S) -> bool:
        return now - self._audio_last < gap

    def _music(self, s: Sample) -> list[str]:
        if s.audio_peak is not None and s.audio_peak >= AUDIO_PEAK_MIN:
            if self._audio_since is None or not self._audio_recent(s.now):
                self._audio_since = s.now
            self._audio_last = s.now
        elif not self._audio_recent(s.now):
            self._audio_since = None
        music = self._audio_since is not None and s.now - self._audio_since >= MUSIC_AFTER_S
        if music != self.music:
            self.music = music
            return ["music_on" if music else "music_off"]
        return []

    def _cpu(self, now: float, pct: float) -> list[str]:
        if not self.cpu_hot:
            if pct > CPU_HOT_PCT:
                if self._hot_since is None:
                    self._hot_since = now
                if now - self._hot_since >= CPU_HOT_AFTER_S:
                    self.cpu_hot = True
                    self._cool_since = None
                    return ["cpu_hot"]
            else:
                self._hot_since = None
            return []
        if pct < CPU_COOL_PCT:
            if self._cool_since is None:
                self._cool_since = now
            if now - self._cool_since >= CPU_COOL_AFTER_S:
                self.cpu_hot = False
                self._hot_since = None
                return ["cpu_ok"]
        else:
            self._cool_since = None
        return []


# -- opt-in spoken system alerts -------------------------------------------------------
# Kept separate from Awareness's behaviour states (cpu_hot/low_battery) so these thresholds
# can be tuned without changing how the pet looks. Each alert fires at most once until the
# metric recovers (hysteresis) and no more than once per ALERT_COOLDOWN_S.
CPU_SPIKE_PCT = 90.0
CPU_SPIKE_CLEAR_PCT = 75.0
MEM_SPIKE_PCT = 90.0
MEM_SPIKE_CLEAR_PCT = 80.0
BATTERY_ALERT_PCT = 10.0           # on battery power, below this -> "find a charger"
BATTERY_ALERT_CLEAR_PCT = 20.0
SPIKE_SUSTAIN_S = 5.0              # above threshold this long before it counts (ignore blips)
ALERT_COOLDOWN_S = 5 * 60         # don't repeat the same alert more than once per this

ALERT_REMARKS = {
    "cpu_spike": ("whoa, the CPU's working hard 🥵", "something's really churning the CPU 💻",
                  "the processor's maxing out! 🔥"),
    "mem_spike": ("memory's almost full 🧠", "we're low on free RAM 📈",
                  "running out of memory here!"),
    "battery_alert": ("battery under 10% — find a charger! 🔋", "almost out of juice! 🪫",
                      "plug me in soon? 🔌"),
    "offline": ("uh oh, we lost the internet 📡", "no connection right now 🌐❌",
                "the network dropped!"),
    "online": ("back online! 🌐", "internet's back ✅"),
}


def alert_remark(key: str) -> str:
    """A random friendly line for a system alert, or "" if the key is unknown."""
    import random
    lines = ALERT_REMARKS.get(key)
    return random.choice(lines) if lines else ""


class _SpikeGate:
    """Edge detector for one metric: fires once when it stays in the 'alert' zone for `sustain`
    seconds, then stays quiet until it recovers past `clear` (hysteresis) and `cooldown` elapses.
    `above` selects the direction (True: alert when high, e.g. CPU; False: when low, e.g. battery)."""

    def __init__(self, trigger: float, clear: float, sustain: float, cooldown: float,
                 above: bool = True) -> None:
        self.trigger, self.clear = trigger, clear
        self.sustain, self.cooldown, self.above = sustain, cooldown, above
        self._since: float | None = None
        self._fired = False
        self._last = -1e18

    def _hot(self, v: float) -> bool:
        return v >= self.trigger if self.above else v <= self.trigger

    def _recovered(self, v: float) -> bool:
        return v < self.clear if self.above else v > self.clear

    def update(self, now: float, value: float) -> bool:
        if self._recovered(value):
            self._fired = False
            self._since = None
            return False
        if not self._hot(value):          # between clear and trigger: hold current state
            self._since = None
            return False
        if self._since is None:
            self._since = now
        if (not self._fired and now - self._since >= self.sustain
                and now - self._last >= self.cooldown):
            self._fired = True
            self._last = now
            return True
        return False

    def reset(self) -> None:
        self._fired = False
        self._since = None


class SystemAlerts:
    """Opt-in spoken alerts from system samples: CPU/memory spikes, low battery, lost connection.

    Pure (no Qt/Win32): fed `Sample`s, returns a list of alert keys (see ALERT_REMARKS). The Qt
    side turns each into a speech bubble (and decides whether the pet is allowed to speak)."""

    def __init__(self) -> None:
        self._cpu = _SpikeGate(CPU_SPIKE_PCT, CPU_SPIKE_CLEAR_PCT, SPIKE_SUSTAIN_S, ALERT_COOLDOWN_S)
        self._mem = _SpikeGate(MEM_SPIKE_PCT, MEM_SPIKE_CLEAR_PCT, SPIKE_SUSTAIN_S, ALERT_COOLDOWN_S)
        self._bat = _SpikeGate(BATTERY_ALERT_PCT, BATTERY_ALERT_CLEAR_PCT, 0.0, ALERT_COOLDOWN_S,
                               above=False)
        self._online: bool | None = None

    def update(self, s: Sample) -> list[str]:
        out: list[str] = []
        if s.cpu_pct is not None and self._cpu.update(s.now, s.cpu_pct):
            out.append("cpu_spike")
        if s.mem_pct is not None and self._mem.update(s.now, s.mem_pct):
            out.append("mem_spike")
        if s.battery_pct is not None and not s.plugged:
            if self._bat.update(s.now, s.battery_pct):
                out.append("battery_alert")
        else:                              # plugged in or no battery: not a low-battery situation
            self._bat.reset()
        if s.online is not None:
            if self._online is not None and self._online != s.online:
                out.append("online" if s.online else "offline")
            self._online = s.online
        return out


def is_bored(idle_s: float) -> bool:
    """No input from you for BORED_AFTER_S."""
    return idle_s >= BORED_AFTER_S


def dnd_active(manual: bool, schedule_on: bool, start_min: int, end_min: int,
               minute_of_day: int, fullscreen: bool) -> bool:
    """Do-not-disturb: toggled on, inside the schedule, or a full-screen app is in front."""
    return (manual or fullscreen
            or (schedule_on and in_daily_window(minute_of_day, start_min, end_min)))


class TypingTracker:
    """Decides whether you're typing steadily, from key-down timestamps only.

    A streak is a run of key presses with no gap longer than STREAK_GAP_S. Typing starts once
    the current streak has lasted TYPING_SUSTAIN_S with at least TYPING_MIN_RATE presses per
    second over that window (so a quick burst or slow pecking doesn't count). It stops
    TYPING_STOP_S after the last key press; shorter pauses keep it going."""

    def __init__(self) -> None:
        self.typing = False
        self._downs: deque[float] = deque()
        self._streak_start: float | None = None

    def key_down(self, now: float) -> None:
        if not self._downs or now - self._downs[-1] > STREAK_GAP_S:
            self._streak_start = now
        self._downs.append(now)

    def rate(self, now: float) -> float:
        """Key presses per second over the last TYPING_SUSTAIN_S seconds."""
        return sum(1 for t in self._downs if t > now - TYPING_SUSTAIN_S) / TYPING_SUSTAIN_S

    def update(self, now: float) -> list[str]:
        """Returns ["typing_on"] / ["typing_off"] on changes."""
        last = self._downs[-1] if self._downs else None
        while self._downs and self._downs[0] < now - max(TYPING_SUSTAIN_S, TYPING_STOP_S):
            self._downs.popleft()
        if not self.typing:
            going = last is not None and now - last <= STREAK_GAP_S
            if (going and self._streak_start is not None
                    and now - self._streak_start >= TYPING_SUSTAIN_S
                    and self.rate(now) >= TYPING_MIN_RATE):
                self.typing = True
                return ["typing_on"]
        elif last is None or now - last >= TYPING_STOP_S:
            self.typing = False
            return ["typing_off"]
        return []

    def anim_speed(self, now: float) -> float:
        """Playback speed for the `typing` animation, following your typing rate."""
        lo, hi = TYPING_SPEED_RANGE
        return round(min(hi, max(lo, self.rate(now) / TYPING_NATIVE_RATE)), 1)
