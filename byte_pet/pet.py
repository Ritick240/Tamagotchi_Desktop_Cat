"""The pet's caretaker logic: owns the Needs, runs care actions, saves state, sends toasts.

Glue between the pure `Needs`/`Brain` and the Qt window, tray and stats panel.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu

from .needs import (DROWSY_AFTER_S, DROWSY_BELOW, FULL_AT, PLAY_MIN_ENERGY,
                    Needs, is_sad)
from .notify import Notifier
from .pet_window import PetWindow
from .settings import PET_NAME, atomic_write_json, read_json
from .sounds import Sounds
from .stats_panel import StatsPanel

log = logging.getLogger(__name__)

STATE_VERSION = 1
NEEDS_TICK_MS = 5_000
SAVE_EVERY_MS = 60_000
HUNGRY_TOAST_EVERY_S = 45 * 60
PET_HAPPINESS = 2.0            # clicking the pet is a little pat...
PET_COOLDOWN_S = 10.0          # ...that counts at most this often
STAGE_NAMES = {"teen": "a teen", "adult": "an adult"}


class Pet(QObject):
    def __init__(self, window: PetWindow, notifier: Notifier, state_path: Path,
                 sounds: Sounds | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.window = window
        self.brain = window.brain
        self.notifier = notifier
        self.sounds = sounds or Sounds(enabled=False)
        self.menu_extras = None            # callable(menu): more items for the right-click menu
        self.play_extras = None            # callable(submenu): toy items under "Play"
        self._napping = False              # napping because you went away
        self._last_interaction = time.monotonic()   # feed / play / click (app running time)
        self.state_path = state_path
        self.needs = self._load()
        window.needs = self.needs
        self.panel = StatsPanel(lambda: self.needs, lambda: self.sad, lambda: self.name,
                                on_feed=self.feed, on_play=self.play, on_sleep=self.toggle_sleep)
        self._last_pat = -1e18

        window.clicked.connect(self.on_clicked)
        window.double_clicked.connect(self.show_stats)
        window.menu_requested.connect(self.show_menu)

        self._needs_timer = QTimer(self)
        self._needs_timer.setInterval(NEEDS_TICK_MS)
        self._needs_timer.timeout.connect(self.tick_needs)
        self._needs_timer.start()
        self._save_timer = QTimer(self)
        self._save_timer.setInterval(SAVE_EVERY_MS)
        self._save_timer.timeout.connect(self.save)
        self._save_timer.start()
        self.refresh_mood()

    @property
    def name(self) -> str:
        """The pet's name."""
        return PET_NAME

    # -- persistence ------------------------------------------------------------------
    def _load(self) -> Needs:
        now = time.time()
        data = read_json(self.state_path)
        if data and isinstance(data.get("needs"), dict):
            needs = Needs.from_dict(data["needs"], now)
            away_h = (now - needs.last_update) / 3600
            events = needs.update(now)          # offline catch-up (capped, gentle)
            log.info("restored the pet (away %.1f h): food %.0f happy %.0f energy %.0f %s",
                     away_h, needs.hunger, needs.happiness, needs.energy, events)
            return needs
        log.info("a new pet is born")
        return Needs.new(now)

    def save(self) -> None:
        try:
            self.needs.update(time.time())
            atomic_write_json(self.state_path, {"version": STATE_VERSION, "needs": self.needs.to_dict()})
        except Exception:
            log.exception("saving state failed")

    # -- time ---------------------------------------------------------------------------
    def tick_needs(self) -> None:
        events = self.needs.update(time.time())
        for ev in events:
            log.info("needs event: %s", ev)
            if ev == "woke_up":
                self._napping = False
            elif ev.startswith("evolved:"):
                stage = ev.split(":", 1)[1]
                self.notifier.toast(f"{self.name} grew up!",
                                    f"{self.name} is now {STAGE_NAMES.get(stage, stage)}.")
                self.save()
        self.refresh_mood()
        # Reached a corner while drowsy: actually fall asleep there so energy recovers (a poke,
        # feed or play wakes him, and "you're back" after being away does too).
        if self.brain.drowsing and not self.needs.asleep and not self.needs.ghost:
            self.needs.sleep(time.time())
            self._napping = True
            self.window.think_now()
        if self.needs.hungry and not self.needs.asleep:
            self.notifier.toast(f"{self.name} is hungry",
                                f"Feed him from the tray menu or right-click {self.name}.",
                                key="hungry", min_interval_s=HUNGRY_TOAST_EVERY_S)

    # -- mood -----------------------------------------------------------------------------
    @property
    def sad(self) -> bool:
        return bool(self.window.pet_inputs.get("sad"))

    def refresh_mood(self) -> None:
        """Sad: unhappy, or no feed/play/click for a long while (time the app has been running).
        Drowsy: low energy and left alone that long -> go sleep in a corner."""
        lonely_for = time.monotonic() - self._last_interaction
        n = self.needs
        sad = is_sad(n.happiness, lonely_for)
        drowsy = (not n.asleep and not n.ghost
                  and n.energy < DROWSY_BELOW and lonely_for >= DROWSY_AFTER_S)
        inputs = self.window.pet_inputs
        if sad != bool(inputs.get("sad")) or drowsy != bool(inputs.get("drowsy")):
            log.info("mood: sad=%s drowsy=%s", sad, drowsy)
            self.window.pet_inputs = {"sad": sad, "drowsy": drowsy}
            self.window.think_now()

    def add_happiness(self, amount: float) -> None:
        self.needs.add_happiness(amount, time.time())
        self.refresh_mood()

    def _interacted(self, cheer: bool) -> bool:
        """You fed, played with or clicked the pet. Feeding and playing (`cheer`) also clear
        sadness. Returns True if the pet was sad and got cheered up."""
        was_sad = self.sad
        self._last_interaction = time.monotonic()
        if cheer and was_sad:
            self.needs.cheer_up()
        self.refresh_mood()
        return cheer and was_sad and not self.sad

    # -- actions ------------------------------------------------------------------------
    def feed(self) -> None:
        if self.needs.feed(time.time()):
            eat = self.window.sheet["eat"]
            self.brain.start_eat(time.monotonic(), eat.duration_ms / 1000.0)
            self.window.think_now()
            self.sounds.play("eat")
            log.info("fed the pet")
            if self._interacted(cheer=True):     # happy hop once the meal is done
                QTimer.singleShot(int(eat.duration_ms) + 100, self.window.hop)

    def play(self) -> None:
        if self.needs.play(time.time()):
            self.brain.start_play(time.monotonic())
            self.window.think_now()
            log.info("playing with the pet")
            if self._interacted(cheer=True):
                self.window.hop()

    def start_toy_play(self, duration_s: float) -> bool:
        """Begin chasing a toy (laser/yarn). Unlike `play`, happiness comes from catches, not
        up front, so this only checks the pet is able and starts the play timer. False if not."""
        n = self.needs
        n.update(time.time())
        if n.energy < PLAY_MIN_ENERGY or n.ghost or n.asleep:
            return False
        self.brain.start_play(time.monotonic(), duration_s)
        self.window.think_now()
        self._interacted(cheer=True)
        return True

    def stop_toy_play(self) -> None:
        self.brain.stop_play()

    def toggle_sleep(self) -> None:
        self._napping = False
        now = time.time()
        if self.needs.asleep:
            self.needs.wake(now)
        else:
            self.needs.sleep(now)
        self.window.think_now()

    def wake(self) -> None:
        self._napping = False
        if self.needs.asleep:
            self.needs.wake(time.time())
            self.window.think_now()

    def on_clicked(self) -> None:
        self._interacted(cheer=False)
        now = time.time()
        if self.needs.asleep:
            self._napping = False
            self.needs.wake(now)            # poke to wake
        elif time.monotonic() - self._last_pat >= PET_COOLDOWN_S:
            self._last_pat = time.monotonic()
            self.needs.update(now)
            self.needs.happiness = min(100.0, self.needs.happiness + PET_HAPPINESS)
        self.window.hop()
        self.sounds.play("boop")

    # -- you went away / came back ---------------------------------------------------------
    def nap(self) -> None:
        """You've been away a while: the pet naps (and recovers energy) unless already asleep."""
        n = self.needs
        n.update(time.time())
        if not n.asleep:
            n.sleep(time.time())
            self._napping = True
        self.window.think_now()

    def welcome_back(self) -> None:
        """You're back: wake from the nap (not from bedtime you chose) and hop hello."""
        n = self.needs
        if self._napping:
            self._napping = False
            if n.asleep:
                n.wake(time.time())
        self.window.think_now()
        if not n.asleep and self.window.isVisible():
            self.window.hop()
            self.sounds.play("hello")

    def reset(self) -> None:
        """Start over with a brand-new baby pet."""
        self.needs = Needs.new(time.time())
        self.window.needs = self.needs
        self.window.pet_inputs = {}
        self._napping = False
        self._last_interaction = time.monotonic()
        self.brain.stop_play()
        self.save()
        self.refresh_mood()
        self.window.think_now()
        log.info("The pet was reset")

    def die(self) -> None:
        """Neglected too long ("Pet can die" mode): the pet becomes a ghost."""
        self.needs.die()
        self.window.let_go()                  # a ghost slips out of your hand
        self.save()
        self.window.think_now()
        log.info("The pet died of neglect and is now a ghost")

    def revive(self) -> None:
        """Bring a ghost pet back (with low stats)."""
        if not self.needs.ghost:
            return
        self.needs.revive(time.time())
        self._last_interaction = time.monotonic()
        self.save()
        self.refresh_mood()
        self.window.think_now()
        self.window.hop()
        log.info("The pet was revived")

    def show_stats(self) -> None:
        self.panel.show_near(self.window.frameGeometry())

    # -- menus --------------------------------------------------------------------------
    def fill_menu(self, menu: QMenu) -> None:
        """Add the care actions (labels reflect the current state) to `menu`."""
        n = self.needs
        n.update(time.time())
        if n.ghost:
            revive = QAction(f"Revive {self.name}", menu)
            revive.triggered.connect(self.revive)
            menu.addAction(revive)
            menu.addAction("Stats…").triggered.connect(self.show_stats)
            return
        full = n.hunger >= FULL_AT
        feed = QAction("Feed (full)" if full else "Feed", menu)
        feed.setEnabled(not full)
        feed.triggered.connect(self.feed)
        sleep = QAction("Wake up" if n.asleep else "Sleep", menu)
        sleep.triggered.connect(self.toggle_sleep)
        stats = QAction("Stats…", menu)
        stats.triggered.connect(self.show_stats)
        menu.addAction(feed)
        self._add_play(menu, too_tired=n.energy < PLAY_MIN_ENERGY or n.tired)
        menu.addAction(sleep)
        menu.addAction(stats)

    def _add_play(self, menu: QMenu, too_tired: bool) -> None:
        label = "Play (too tired)" if too_tired else "Play"
        if self.play_extras is None:                 # no toys wired: a plain Play action
            act = QAction(label, menu)
            act.setEnabled(not too_tired)
            act.triggered.connect(self.play)
            menu.addAction(act)
            return
        sub = menu.addMenu(label)                    # Play ▸ (toys) / Chase cursor
        sub.setEnabled(not too_tired)
        self.play_extras(sub)
        sub.addAction("Chase cursor").triggered.connect(self.play)

    def show_menu(self, pos: QPoint) -> None:
        menu = QMenu()
        self.fill_menu(menu)
        menu.addSeparator()
        if self.menu_extras is not None:
            self.menu_extras(menu)
            menu.addSeparator()
        hide = menu.addAction(f"Hide {self.name}")
        hide.triggered.connect(self.window.hide)
        menu.exec(pos)
