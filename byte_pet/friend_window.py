"""The pet's friend (Byte for Miso, Pixie for Byte): a second small transparent window that
visits now and then. It is drawn in the pet's own sprite set (`friend_walk` / `friend_wave`).

A visit: the friend walks in from the nearest screen edge (`friend_walk`, mirrored when walking
left), stops next to Byte, both wave for GREET_S (`friend_wave` + Byte's `greet`), then she
walks out the other way and the window hides. She ignores the mouse entirely (clicks pass
through her) and uses Byte's sprite sheet, so she has the same fps and size.

`FriendVisit` is the pure part (positions over time); `FriendWindow` draws it.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from .overlay import assert_topmost, setup_overlay
from .world import window_y_for

log = logging.getLogger(__name__)

WALK_SPEED = 70.0          # logical px/s
GREET_S = 3.0
STOP_GAP_PX = 46.0         # distance from Byte's centre where she stops
OFFSCREEN_PX = 40.0        # starts / ends this far beyond the screen edge
MAX_VISIT_S = 120.0        # safety net: always leave eventually


@dataclass
class FriendStep:
    x: float
    phase: str             # "in" | "greet" | "out" | "gone"
    facing: int            # +1 right, -1 left


class FriendVisit:
    """Pixie's path for one visit, between screen edges `left`..`right`, to Byte at `byte_x`."""

    def __init__(self, left: float, right: float, byte_x: float, start: float) -> None:
        from_left = byte_x - left <= right - byte_x          # nearest edge
        self.dir = 1 if from_left else -1                     # walking direction coming in
        self.start_x = left - OFFSCREEN_PX if from_left else right + OFFSCREEN_PX
        self.exit_x = right + OFFSCREEN_PX if from_left else left - OFFSCREEN_PX
        self.stop_x = byte_x - self.dir * STOP_GAP_PX
        self.t0 = start
        self.x = self.start_x
        self.phase = "in"
        self._phase_since = start
        self._last = start

    def step(self, now: float, byte_x: float | None = None) -> FriendStep:
        dt = max(0.0, min(now - self._last, 0.1))
        self._last = now
        if byte_x is not None and self.phase == "in":
            self.stop_x = byte_x - self.dir * STOP_GAP_PX     # Byte may have been nudged
        if now - self.t0 > MAX_VISIT_S and self.phase in ("in", "greet"):
            self._enter("out", now)
        if self.phase == "in":
            self.x += self.dir * WALK_SPEED * dt
            if (self.x - self.stop_x) * self.dir >= 0:
                self.x = self.stop_x
                self._enter("greet", now)
        elif self.phase == "greet":
            if now - self._phase_since >= GREET_S:
                self._enter("out", now)
        elif self.phase == "out":
            self.x += self.dir * WALK_SPEED * dt
            if (self.x - self.exit_x) * self.dir >= 0:
                self.phase = "gone"
        facing = self.dir if self.phase in ("in", "out") else -self.dir   # greet: face Byte
        return FriendStep(self.x, self.phase, facing)

    def leave(self, now: float) -> None:
        if self.phase in ("in", "greet"):
            self._enter("out", now)

    def _enter(self, phase: str, now: float) -> None:
        self.phase, self._phase_since = phase, now


class FriendWindow(QWidget):
    """Draws Pixie. `start(...)` begins a visit; `on_phase(phase)` reports progress."""

    def __init__(self, sheet_provider: Callable[[], object]) -> None:
        super().__init__(None)
        self._sheet_provider = sheet_provider
        self.on_phase: Callable[[str], None] = lambda phase: None
        self.byte_x: Callable[[], float | None] = lambda: None
        self.visit: FriendVisit | None = None
        self._ground_y = 0.0
        self._anim_ms = 0.0
        self._last = time.monotonic()
        self._phase = ""
        self._pix: QPixmap | None = None
        self.setWindowTitle("Pixie")
        setup_overlay(self, Qt.WindowType.WindowTransparentForInput)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    @property
    def active(self) -> bool:
        return self.visit is not None

    def start(self, screen_rect: QRect, ground_y: float, byte_x: float) -> None:
        sheet = self._sheet_provider()
        self.setFixedSize(*sheet.logical_size)
        self._ground_y = ground_y
        now = time.monotonic()
        self.visit = FriendVisit(screen_rect.left(), screen_rect.right(), byte_x, now)
        self._last, self._anim_ms, self._phase = now, 0.0, ""
        self._timer.setInterval(sheet.frame_interval_ms)
        self._timer.start()
        self._tick()
        self.show()
        assert_topmost(self)
        log.info("Pixie is visiting (from the %s)", "left" if self.visit.dir > 0 else "right")

    def stop(self) -> None:
        self._timer.stop()
        self.hide()
        self.visit = None

    def _tick(self) -> None:
        try:
            self._tick_inner()
        except Exception:
            log.exception("Pixie tick failed")
            self.stop()
            self.on_phase("gone")

    def _tick_inner(self) -> None:
        v = self.visit
        if v is None:
            return
        now = time.monotonic()
        self._anim_ms += min(now - self._last, 1.0) * 1000.0
        self._last = now
        st = v.step(now, self.byte_x())
        if st.phase != self._phase:
            self._phase = st.phase
            self._anim_ms = 0.0
            self.on_phase(st.phase)
        if st.phase == "gone":
            self.stop()
            return
        sheet = self._sheet_provider()
        anim = sheet["friend_wave" if st.phase == "greet" else "friend_walk"]
        idx, _ = anim.index_at(self._anim_ms)
        pix = anim.pixmap(idx, mirrored=st.facing < 0)
        x = round(st.x - self.width() / 2)
        y = window_y_for(round(self._ground_y), sheet.ground_y, sheet.scale)
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)
        if pix is not self._pix:
            self._pix = pix
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._pix is None:
            return
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.drawPixmap(0, 0, self._pix)
        p.end()
