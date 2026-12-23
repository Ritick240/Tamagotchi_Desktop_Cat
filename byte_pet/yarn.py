"""The yarn-ball toy: a real little physics object you can drag and throw for the pet to chase.

Unlike the laser dot, the ball is a normal (not click-through) window with its own physics body:
gravity, a bounce on landing, and rolling with friction along the taskbar and window tops (the
same `physics`/`world` the pet uses). Grab it with the mouse to throw it; the pet runs over and
swats it (the app applies the knock-away impulse via `kick`), so it chases and bats again. The
ball shows its `yarn_ball` strip indexed by how far it has rolled, so it visibly spins.

`YarnToy` owns the ball window and any heart pops, tracks when it was last touched (for the
idle timeout) and tears everything down on `stop()`.
"""
from __future__ import annotations

import logging
import math
import time

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent, QPainter
from PySide6.QtWidgets import QWidget

from . import physics
from .overlay import setup_overlay
from .physics import Body, Mode
from .toy_window import Hearts
from .world import World

log = logging.getLogger(__name__)

TICK_MS = 16                   # physics/paint step (~60 Hz)
MAX_DT_S = 0.05                # never tunnel after a stall
DRAG_THRESHOLD_PX = 4          # move this far with the button down before it counts as a drag

ROLL_FRICTION = 1.6            # ground roll velocity decay per second (fraction lost)
ROLL_STOP_PX = 8.0             # below this horizontal speed the ball stops rolling
ROLL_WALL_BOUNCE = 0.5         # horizontal speed kept when it rolls into a screen side
LAND_ROLL = 0.6               # fraction of horizontal speed kept as roll on a soft landing
BOUNCE = 0.45                  # vertical restitution on a hard landing
BOUNCE_MIN_PX = 320.0          # land faster than this (downward) and it bounces
ROLL_DIAM_FRAC = 22.0 / 32.0   # visible ball diameter as a fraction of the sprite frame

KICK_SPEED_PX = 520.0          # horizontal speed a swat gives the ball
KICK_UP_PX = 300.0             # upward hop a swat gives the ball when it's on the ground


class YarnBall(QWidget):
    """A draggable, throwable, rolling ball window driven by one `physics.Body`."""

    def __init__(self, sheet, world: World, start_feet: tuple[float, float]) -> None:
        super().__init__(None)
        setup_overlay(self)                      # normal (grab-able) topmost tool window
        self.setWindowTitle("Yarn")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.world = world
        self._anim = sheet.toys["yarn_ball"]
        pm = self._anim.frames[0]
        dpr = pm.devicePixelRatio() or 1.0
        self._logical_w = pm.width() / dpr
        self._logical_h = pm.height() / dpr
        self._half_w = self._logical_w / 2.0
        self._circumference = math.pi * ROLL_DIAM_FRAC * self._logical_w
        self._frame = 0
        self._rolled = 0.0                       # signed distance rolled, for the spin frame

        self.body = Body(start_feet[0], start_feet[1])
        physics.land(self.body, world.ground_below(start_feet[0]))
        self.setFixedSize(round(self._logical_w), round(self._logical_h))
        self.on_touch = None                     # set by YarnToy: called when grabbed or thrown

        self._press: QPointF | None = None
        self._grab = QPointF(0.0, 0.0)
        self._samples: list[tuple[float, float, float]] = []
        self._last = time.monotonic()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._apply_position()

    def start(self) -> None:
        self._last = time.monotonic()
        self._timer.start(TICK_MS)
        self.show()

    @property
    def center_x(self) -> float:
        """The ball's centre x in logical desktop pixels (what the pet chases)."""
        return self.body.x

    def kick(self, direction: int) -> None:
        """A swat: knock the ball away in `direction` (+1 right / -1 left) with a little hop."""
        up = KICK_UP_PX if self.body.mode == Mode.GROUNDED else 0.0
        physics.take_off(self.body, direction * KICK_SPEED_PX, -up)

    # -- physics ------------------------------------------------------------------------------
    def _tick(self) -> None:
        try:
            self._tick_inner()
        except Exception:
            log.exception("yarn tick failed")

    def _tick_inner(self) -> None:
        now = time.monotonic()
        dt = min(now - self._last, MAX_DT_S)
        self._last = now
        b = self.body
        if b.mode == Mode.AIRBORNE:
            self._step_air(dt)
        elif b.mode == Mode.GROUNDED:
            self._step_ground(dt)
        self._rolled += b.vx * dt
        if b.mode != Mode.HELD:
            self._apply_position()
        self._update_frame()

    def _step_air(self, dt: float) -> None:
        b = self.body
        vx0, vy0 = b.vx, b.vy
        hit = physics.step_airborne(b, dt, self.world.surfaces(self._logical_h),
                                    self.world.bounds(), self._half_w, self._logical_h)
        if hit is not None:
            if vy0 > BOUNCE_MIN_PX:                       # hard landing: bounce, keep rolling
                physics.take_off(b, vx0 * LAND_ROLL, -vy0 * BOUNCE)
            else:                                         # soft landing: settle and roll on
                b.vx = vx0 * LAND_ROLL

    def _step_ground(self, dt: float) -> None:
        b = self.body
        b.vx *= max(0.0, 1.0 - ROLL_FRICTION * dt)
        if abs(b.vx) < ROLL_STOP_PX:
            b.vx = 0.0
            return
        bounds = self.world.bounds()
        s = b.surface
        nx = b.x + b.vx * dt
        if s is None or s.hwnd is None:                   # taskbar / screen ground: bounce off sides
            lo, hi = physics.feet_range(s, self._half_w, bounds) if s else (
                bounds.left + self._half_w, bounds.right - self._half_w)
            if nx <= lo:
                nx, b.vx = lo, abs(b.vx) * ROLL_WALL_BOUNCE
            elif nx >= hi:
                nx, b.vx = hi, -abs(b.vx) * ROLL_WALL_BOUNCE
            b.x = nx
        elif s.left + self._half_w <= nx <= s.right - self._half_w:
            b.x = nx                                      # still on the window top
        else:
            b.x = nx                                      # rolled off the end: fall
            physics.take_off(b, b.vx, 0.0)

    def _apply_position(self) -> None:
        self.move(round(self.body.x - self._half_w), round(self.body.y - self._logical_h))

    def _update_frame(self) -> None:
        n = len(self._anim.frames)
        i = int(self._rolled / self._circumference * n) % n
        if i != self._frame:
            self._frame = i
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.drawPixmap(0, 0, self._anim.frames[self._frame])
        p.end()

    # -- drag / throw -------------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        event.accept()
        self._press = event.globalPosition()
        self._grab = QPointF(self.body.x, self.body.y) - self._press
        self._samples.clear()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press is None:
            event.ignore()
            return
        event.accept()
        pos = event.globalPosition()
        if self.body.mode != Mode.HELD:
            d = pos - self._press
            if math.hypot(d.x(), d.y()) < DRAG_THRESHOLD_PX:
                return
            self._grab_start()
        self._samples.append((time.monotonic(), pos.x(), pos.y()))
        if len(self._samples) > 16:
            del self._samples[0]
        feet = pos + self._grab
        self.body.x, self.body.y = feet.x(), feet.y()
        self._apply_position()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press is None:
            event.ignore()
            return
        event.accept()
        self._press = None
        if self.body.mode == Mode.HELD:
            vx, vy = physics.throw_velocity(list(self._samples), time.monotonic())
            physics.take_off(self.body, vx, vy)
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self._touched()

    def _grab_start(self) -> None:
        self.body.mode = Mode.HELD
        self.body.surface = None
        self.body.vx = self.body.vy = 0.0
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self._touched()

    def _touched(self) -> None:
        if self.on_touch is not None:
            self.on_touch()

    def stop(self) -> None:
        self._timer.stop()
        self.close()


class YarnToy:
    """Owns the yarn ball and its heart pops; tracks when it was last touched (idle timeout)."""

    def __init__(self, sheet, world: World, start_feet: tuple[float, float]) -> None:
        self._ball = YarnBall(sheet, world, start_feet)
        self._ball.on_touch = self.touched
        self._hearts = Hearts(sheet)
        self._last_touch = time.monotonic()
        self._ball.start()
        log.info("yarn toy on")

    @property
    def center_x(self) -> float:
        return self._ball.center_x

    def kick(self, direction: int) -> None:
        self._ball.kick(direction)
        self.touched()

    def touched(self) -> None:
        self._last_touch = time.monotonic()

    def idle_for(self, now: float) -> float:
        return now - self._last_touch

    def pop_heart(self, center_x: int, bottom_y: int) -> None:
        self._hearts.pop(center_x, bottom_y)

    def stop(self) -> None:
        self._ball.stop()
        self._hearts.clear()
        log.info("yarn toy off")
