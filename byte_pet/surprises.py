"""Rare surprises and activities that need the app around them (Qt glue):

- dance:        about once a day at a random moment while you're active; when a tray timer
                you set finishes. (Dancing to music is the brain's own decision.)
- friend visit: Byte drops by once or twice a day (setting "Friend visits"). The pet waits,
                both wave, Byte leaves; the pet gets happier.
- ghost:        "Pet can die" mode (off by default): food and happiness at 0 for a whole day ->
                the pet becomes a ghost and floats around; "Revive" brings him back.
- coffee break: you've been active for 90 minutes -> the pet sips coffee and asks "Coffee break?"
- debug menu:   Shift + right-click on the pet triggers any of these (and any animation) at once.

`RandomTimer` is the pure scheduling part.
"""
from __future__ import annotations

import logging
import random
import time
from typing import Callable

from PySide6.QtCore import QObject, QPoint, QTimer
from PySide6.QtWidgets import QMenu

from .brain import Priority
from .friend_window import FriendWindow
from .needs import GHOST_AFTER_S
from .physics import Mode
from .settings import PET_NAME, Settings
from .world import World

log = logging.getLogger(__name__)

CHECK_MS = 30_000
RETRY_S = 5 * 60.0                    # a surprise came due at a bad moment: try again later
ACTIVE_IDLE_S = 60.0                  # "you're active": input within this long
FRIEND_FIRST_S = (40 * 60.0, 5 * 3600.0)
FRIEND_EVERY_S = (6 * 3600.0, 14 * 3600.0)   # -> once or twice in a working day
DANCE_FIRST_S = (30 * 60.0, 8 * 3600.0)
DANCE_EVERY_S = (20 * 3600.0, 28 * 3600.0)   # about once a day
FRIEND_HAPPINESS = 15.0
COFFEE_BREAK_S = 10.0
COFFEE_BUBBLE_S = 8.0
TIMER_DANCE_S = 8.0
TIMER_CHOICES_MIN = (5, 15, 25, 45, 60)
DEBUG_ANIM_S = 4.0


class RandomTimer:
    """Comes due at a random time: first within `first`, then every `every` (seconds)."""

    def __init__(self, first: tuple[float, float], every: tuple[float, float], now: float,
                 rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self.every = every
        self.next_at = now + self._rng.uniform(*first)

    def due(self, now: float) -> bool:
        return now >= self.next_at

    def done(self, now: float) -> None:
        self.next_at = now + self._rng.uniform(*self.every)

    def postpone(self, now: float, seconds: float = RETRY_S) -> None:
        self.next_at = now + seconds


class Surprises(QObject):
    def __init__(self, pet, speech, settings: Settings, seconds_since_input: Callable[[], float],
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.pet = pet
        self.window = pet.window
        self.brain = pet.brain
        self.speech = speech
        self.notifier = pet.notifier
        self._idle = seconds_since_input
        self.settings = settings          # replaced by ByteApp when settings change
        now = time.monotonic()
        self._friend_timer = RandomTimer(FRIEND_FIRST_S, FRIEND_EVERY_S, now)
        self._dance_timer = RandomTimer(DANCE_FIRST_S, DANCE_EVERY_S, now)

        self.friend = FriendWindow(lambda: self.window.sheet)
        self.friend.pet_x = lambda: self.window.body.x
        self.friend.on_phase = self._friend_phase

        self._user_timer = QTimer(self)
        self._user_timer.setSingleShot(True)
        self._user_timer.timeout.connect(self._timer_done)
        self._user_timer_minutes = 0
        self._user_timer_ends = 0.0

        self._check = QTimer(self)
        self._check.setInterval(CHECK_MS)
        self._check.timeout.connect(self.check)
        self._check.start()
        self.window.visibility_changed.connect(lambda shown: shown or self.end_friend_visit())

    # -- periodic -------------------------------------------------------------------------
    def check(self) -> None:
        try:
            self._check_inner()
        except Exception:
            log.exception("surprise check failed")

    def _check_inner(self) -> None:
        now = time.monotonic()
        self._check_ghost()
        if self._dance_timer.due(now):
            if self._good_moment():
                self._dance_timer.done(now)
                log.info("surprise: dance")
                self.dance()
            else:
                self._dance_timer.postpone(now)
        if self._friend_timer.due(now):
            if not self.settings.friend_visits:
                self._friend_timer.done(now)
            elif self._good_moment() and self.can_visit():
                self._friend_timer.done(now)
                self.friend_visit()
            else:
                self._friend_timer.postpone(now)

    def _good_moment(self) -> bool:
        """You're around, the pet is visible and just pottering about (nothing more important)."""
        return (self.window.isVisible() and self._idle() < ACTIVE_IDLE_S
                and self.window.current_priority >= Priority.SAD)

    def _check_ghost(self) -> None:
        n = self.pet.needs
        n.update(time.time())
        if self.settings.pet_can_die and not n.ghost and n.neglected_for(time.time()) >= GHOST_AFTER_S:
            self.make_ghost()

    # -- surprises --------------------------------------------------------------------------
    def dance(self, seconds: float = TIMER_DANCE_S) -> None:
        self.brain.start_dance(time.monotonic(), seconds)
        self.window.think_now()

    def can_visit(self) -> bool:
        b = self.window.body
        return (not self.friend.active and self.window.isVisible() and b.mode == Mode.GROUNDED
                and b.surface is not None and b.surface.hwnd is None)   # on the taskbar ground

    def friend_visit(self) -> bool:
        if not self.can_visit():
            log.info("the friend can't visit right now")
            return False
        b = self.window.body
        screen = World.screen_at(int(b.x), int(b.y) - 10)
        self._set_visit("wait")
        self.friend.start(screen.geometry(), b.y, b.x)
        return True

    def _friend_phase(self, phase: str) -> None:
        if phase == "greet":
            self._set_visit("greet")
            self.pet.add_happiness(FRIEND_HAPPINESS)
            self.pet.sounds.play("hello")
        elif phase in ("out", "gone"):
            self._set_visit("")
            if phase == "out":
                self.window.hop()

    def _set_visit(self, value: str) -> None:
        self.window.surprise_inputs = {"friend_visit": value} if value else {}
        self.window.think_now()

    def end_friend_visit(self) -> None:
        """Send the visitor home at once (the pet was hidden or became a ghost)."""
        if self.friend.active:
            self.friend.stop()
            self._set_visit("")

    def coffee_break(self, nudge: bool = True) -> None:
        self.brain.start_coffee_break(time.monotonic(), COFFEE_BREAK_S)
        self.window.think_now()
        if nudge:
            self.speech.say_note("Coffee break? ☕", COFFEE_BUBBLE_S)
        log.info("coffee break")

    def make_ghost(self) -> None:
        self.end_friend_visit()
        self.pet.die()
        self.notifier.toast(f"{PET_NAME} became a ghost 👻",
                            "He was neglected for a whole day. Revive him from the tray menu.")

    # -- tray timer ---------------------------------------------------------------------------
    def set_timer(self, minutes: int) -> None:
        self._user_timer_minutes = minutes
        self._user_timer_ends = time.monotonic() + minutes * 60
        self._user_timer.start(minutes * 60_000)
        log.info("timer set: %d min", minutes)

    def cancel_timer(self) -> None:
        self._user_timer.stop()
        self._user_timer_minutes = 0

    def timer_active(self) -> bool:
        return self._user_timer.isActive()

    def timer_left_min(self) -> int:
        if not self._user_timer.isActive():
            return 0
        return max(0, round((self._user_timer_ends - time.monotonic()) / 60))

    def _timer_done(self) -> None:
        minutes, self._user_timer_minutes = self._user_timer_minutes, 0
        log.info("timer done (%d min)", minutes)
        self.dance()
        self.speech.say_note("Time's up! 🎉", TIMER_DANCE_S)
        self.pet.sounds.play("done")
        self.notifier.toast("Time's up!", f"Your {minutes}-minute timer finished.")

    def fill_timer_menu(self, menu: QMenu) -> None:
        if self._user_timer.isActive():
            left = max(0, round((self._user_timer_ends - time.monotonic()) / 60))
            sub = menu.addMenu(f"Timer ({left} min left)")
            sub.addAction("Cancel timer").triggered.connect(self.cancel_timer)
            sub.addSeparator()
        else:
            sub = menu.addMenu("Timer")
        for m in TIMER_CHOICES_MIN:
            sub.addAction(f"{m} minutes").triggered.connect(lambda _=False, m=m: self.set_timer(m))

    # -- debug menu (Shift + right-click) ------------------------------------------------------
    def show_debug_menu(self, pos: QPoint) -> None:
        menu = QMenu()
        menu.addSection(f"{PET_NAME} debug")
        menu.addAction("Startled").triggered.connect(lambda: self.window.startle())
        menu.addAction("Dance").triggered.connect(lambda: self.dance())
        menu.addAction("Friend visit").triggered.connect(self.friend_visit)
        menu.addAction("Coffee break").triggered.connect(self.coffee_break)
        menu.addAction("Timer done").triggered.connect(self._timer_done)
        menu.addAction("Scratch").triggered.connect(
            lambda: (self.brain.start_scratch(time.monotonic()), self.window.think_now()))
        if self.pet.needs.ghost:
            menu.addAction("Revive").triggered.connect(self.pet.revive)
        else:
            menu.addAction("Become a ghost").triggered.connect(self.make_ghost)
        anims = menu.addMenu("Play animation")
        for name in sorted(self.window.sheet.animations):
            anims.addAction(name).triggered.connect(
                lambda _=False, n=name: self._debug_anim(n))
        menu.exec(pos)

    def _debug_anim(self, name: str) -> None:
        self.brain.force(name, time.monotonic(), DEBUG_ANIM_S)
        self.window.think_now()
