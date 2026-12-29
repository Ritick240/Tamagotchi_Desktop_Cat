"""Samples the system (idle time, CPU, battery, clock, full-screen apps, audio level) once a
second and turns `Awareness` verdicts into pet behaviour, do-not-disturb and auto-hiding.

Full screen: the pet hides, unless a video is playing and "Watch with me" is on: then he sits
small and semi-transparent in the corner with popcorn (`PetWindow.set_watch_mode`).

Costs: GetLastInputInfo + one foreground-window check per second, the output peak meter once a
second (only if music or watching is enabled), the foreground process name while something is
full screen or app reactions are on, psutil.cpu_percent every 2 s (non-blocking), battery / 30 s.
"""
from __future__ import annotations

import logging
import time
from typing import Callable

import psutil
from PySide6.QtCore import QObject, QTimer, Signal

from . import world as win
from .audio import AudioMeter
from .awareness import Awareness, Sample, SystemAlerts, dnd_active, is_bored
from .settings import Settings

log = logging.getLogger(__name__)

TICK_MS = 1000
CPU_EVERY_S = 2.0
BATTERY_EVERY_S = 30.0
NET_EVERY_S = 5.0


def network_up() -> bool:
    """A non-loopback network adapter is up (WiFi/Ethernet connected). No traffic is sent — this
    reflects the adapter being up, not upstream ISP reachability. Unknown errors assume online."""
    try:
        stats = psutil.net_if_stats()
    except Exception:
        return True
    return any(st.isup and "loopback" not in name.lower() for name, st in stats.items())


def minute_of_day(t: float | None = None) -> int:
    lt = time.localtime(t)
    return lt.tm_hour * 60 + lt.tm_min


class SystemWatcher(QObject):
    dnd_changed = Signal(bool)

    def __init__(self, window, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.window = window
        self.settings = settings
        self.awareness = Awareness()
        self.alerts = SystemAlerts()
        self.dnd = False
        self.on_away: Callable[[], None] = lambda: None
        self.on_back: Callable[[], None] = lambda: None
        self.on_coffee_due: Callable[[], None] = lambda: None
        self.on_app_remark: Callable[[str], None] = lambda category: None
        self.on_system_alert: Callable[[str], None] = lambda key: None
        self.audio = AudioMeter()
        self._watching = False         # the pet is in watch mode
        self._was_fullscreen = False
        self._auto_hidden = False
        self._next_cpu = 0.0
        self._next_battery = 0.0
        self._next_net = 0.0
        self._battery: tuple[float | None, bool] = (None, True)
        self._online: bool | None = None
        self.cpu_pct: float | None = None     # latest readings, for the stats panel
        self.mem_pct: float | None = None
        psutil.cpu_percent(interval=None)     # prime: the first call always returns 0

        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)

    def start(self) -> None:
        QTimer.singleShot(0, self.tick)   # first sample off the startup path (audio init ~75 ms)
        self._timer.start()

    # -- sampling -----------------------------------------------------------------------
    def _sample(self, now: float) -> Sample:
        cpu = mem = None
        if now >= self._next_cpu:
            self._next_cpu = now + CPU_EVERY_S
            cpu = psutil.cpu_percent(interval=None)
            mem = psutil.virtual_memory().percent
            self.cpu_pct, self.mem_pct = cpu, mem      # latest, for the stats panel
        if self.settings.system_alerts and now >= self._next_net:
            self._next_net = now + NET_EVERY_S
            self._online = network_up()
        elif not self.settings.system_alerts:
            self._online = None        # stop reporting (and re-arm) when the feature is off
        if now >= self._next_battery:
            self._next_battery = now + BATTERY_EVERY_S
            try:
                b = psutil.sensors_battery()
                self._battery = (None, True) if b is None else (float(b.percent), bool(b.power_plugged))
            except Exception:
                self._battery = (None, True)
        pct, plugged = self._battery
        s = self.settings
        peak = self.audio.peak() if (s.act_music or s.act_watching) else None
        fullscreen = win.foreground_fullscreen()
        want_process = fullscreen or self.settings.act_apps or self.settings.act_music
        process = win.foreground_process_name() if want_process else ""
        return Sample(now=now, idle_s=win.seconds_since_input(), minute_of_day=minute_of_day(),
                      cpu_pct=cpu, battery_pct=pct, plugged=plugged,
                      fullscreen=fullscreen, audio_peak=peak, fg_process=process,
                      mem_pct=mem, online=self._online)

    def tick(self) -> None:
        try:
            self._tick()
        except Exception:
            log.exception("system watch failed")

    def _tick(self) -> None:
        now = time.monotonic()
        a = self.awareness
        sample = self._sample(now)
        for ev in a.update(sample):
            log.info("system: %s%s", ev, f" ({sample.fg_process})" if ev == "watching_on" else "")
            if ev == "away":
                self.on_away()
            elif ev == "back":
                self.on_back()
            elif ev == "coffee_due" and self.settings.act_coffee:
                self.on_coffee_due()
            elif ev == "app" and self._can_remark():
                self.on_app_remark(a.fg_app)
        if self.settings.system_alerts:
            for key in self.alerts.update(sample):
                log.info("alert: %s", key)
                if self._can_alert():
                    self.on_system_alert(key)
        self._update_visibility()
        s = self.settings
        self.window.system_inputs = dict(
            napping=a.away, sweaty=a.cpu_hot, low_battery=a.low_battery, night=a.night,
            music=s.act_music and (a.music or a.music_app), watching=self._watching,
            bored=s.act_bored and is_bored(sample.idle_s))
        self.refresh_dnd()

    def _can_remark(self) -> bool:
        """Only comment on an app when the pet is actually around and not being quiet."""
        return (self.settings.act_apps and not self.settings.dnd and not self._watching
                and self.window.isVisible())

    def _can_alert(self) -> bool:
        """Only speak a system alert when the pet is around and not being kept quiet."""
        return (not self.settings.dnd and not self._watching and self.window.isVisible())

    def _update_visibility(self) -> None:
        """Full screen: hide, or watch along (video + "Watch with me"); back to normal after."""
        a, w = self.awareness, self.window
        want_watch = a.watching and self.settings.act_watching
        fs_started = a.fullscreen and not self._was_fullscreen   # edges only: if you show
        self._was_fullscreen = a.fullscreen                      # the pet yourself, he stays
        if self._watching and not want_watch:
            self._watching = False
            w.set_watch_mode(False)
            if a.fullscreen:                 # e.g. the video was paused: hide like for any app
                self._auto_hidden = True
                w.hide()
        elif want_watch and not self._watching and (w.isVisible() or self._auto_hidden):
            self._watching = True
            self._auto_hidden = False
            center = win.foreground_monitor_center()
            screen = None
            if center is not None:
                lx, ly = win.phys_to_logical(*center, w.world.screens)
                screen = win.World.screen_at(int(lx), int(ly))
            w.set_watch_mode(True, screen)
            w.show()
        elif fs_started and not self._watching and w.isVisible():
            self._auto_hidden = True
            w.hide()
        elif not a.fullscreen and self._auto_hidden:
            self._auto_hidden = False
            w.show()

    def forget_auto_hide(self) -> None:
        """You asked for the pet explicitly: don't re-show or re-hide him for the current app."""
        self._auto_hidden = False

    # -- do not disturb -----------------------------------------------------------------
    def refresh_dnd(self) -> None:
        s = self.settings
        start, end = s.dnd_minutes
        on = dnd_active(s.dnd, s.dnd_schedule, start, end, minute_of_day(),
                        self.awareness.fullscreen)
        if on != self.dnd:
            self.dnd = on
            log.info("do not disturb: %s", "on" if on else "off")
            self.dnd_changed.emit(on)

    @property
    def dnd_reason(self) -> str:
        s = self.settings
        if s.dnd:
            return "on"
        if self.awareness.fullscreen:
            return "full-screen app"
        if self.dnd and s.dnd_schedule:
            return f"scheduled until {s.dnd_end}"
        return ""
