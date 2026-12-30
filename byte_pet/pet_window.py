"""The small transparent, always-on-top window that is the pet.

A single QTimer at the sprite set's fps drives everything: physics, brain decisions (4 Hz or
when inputs change), and frame changes. The window only moves when its integer position
changes and only repaints when the displayed pixmap changes (or during the landing squash).

Click-through: Qt draws translucent top-level windows as Windows *layered* windows, whose
hit-testing is per-pixel, so fully transparent pixels already pass clicks to the window
underneath. Mouse handlers additionally ignore near-transparent pixels (the soft shadow).

Mouse: press + move > a few px = drag (release throws with the cursor's velocity);
click = instant squash, then `clicked` (hop / pat / wake) after the double-click time;
double-click = `double_clicked` (stats panel),
right-click = `menu_requested`, Shift + right-click = `debug_menu_requested`.

Cursor: each tick the cursor position (and the left button's up/down state) feeds
`CursorSense`: near -> look at it (the `look` frame is picked by direction, not time),
lingering -> curious, whizzing past / a click right next to the pet -> startled.

Watch mode (a full-screen video is playing): the pet sits at 1x, semi-transparent, in the bottom
right corner of that screen with popcorn.
"""
from __future__ import annotations

import logging
import math
import time
from collections import deque

import win32api
import win32con
from PySide6.QtCore import QPoint, QPointF, QRect, Qt, QTimer, Signal
from PySide6.QtGui import (QContextMenuEvent, QCursor, QGuiApplication, QMouseEvent, QPainter,
                           QPaintEvent, QPixmap, QScreen)
from PySide6.QtWidgets import QApplication, QWidget

from . import physics
from .brain import Brain, BrainInputs, BrainOutput, LEFT, Priority, RIGHT
from .cursor_sense import CursorSense
from .needs import Needs
from .overlay import assert_topmost, setup_overlay
from .physics import Body, Mode, Surface
from .settings import PET_NAME, Settings
from .sprite import SpriteSheet, sprite_dir
from .world import World

log = logging.getLogger(__name__)

THINK_INTERVAL_S = 0.25
RIDE_RECHECK_S = 0.25          # how often to re-verify (by enumeration) the ridden title bar
TOPMOST_INTERVAL_MS = 2000
ALPHA_HIT_THRESHOLD = 10
DRAG_THRESHOLD_PX = 4
BOOP_IMPACT = 900.0                # squash strength of the instant click feedback
# Side-view sprites that have a facing (the rest are front-facing, never mirrored).
# FACE_RIGHT are drawn facing right -> mirror when heading left; `bat` is drawn swatting left
# -> mirror when heading right. (See the sprite pack's note for each.)
FACE_RIGHT = frozenset({"walk", "run", "stalk", "pounce", "play_yarn"})
FACE_LEFT = frozenset({"bat"})


def mirrored_for(anim: str, direction: int) -> bool:
    """Whether to flip `anim` horizontally so the pet faces where it's heading (`direction`:
    RIGHT +1 / LEFT -1). Front-facing sprites are never mirrored."""
    return (anim in FACE_RIGHT and direction < 0) or (anim in FACE_LEFT and direction > 0)
MAX_DT_S = 0.05                    # don't teleport/tunnel after a stall
WATCH_OPACITY = 0.6
WATCH_CORNER_PX = 24               # gap between the pet and the screen's right edge when watching
GHOST_LIFT_PX = 10.0               # a ghost floats this far above the ground...
GHOST_BOB_PX = 4.0                 # ...bobbing up and down this much...
GHOST_BOB_S = 2.4                  # ...this slowly
EYES_AT = 0.55                     # the pet's eyes, as a fraction of the feet height from the top


class PetWindow(QWidget):
    clicked = Signal()
    double_clicked = Signal()
    menu_requested = Signal(QPoint)
    debug_menu_requested = Signal(QPoint)
    moved = Signal(QRect)            # window geometry after a move (bubble follows it)
    scratched = Signal(QPoint)       # a `scratch` just finished: leave marks at this top-left
    pounced = Signal(bool)           # a laser pounce landed (True = it scored a catch)
    swatted = Signal(int, bool)      # a yarn swat landed (facing direction, carrying=hug)
    visibility_changed = Signal(bool)

    def __init__(self, settings: Settings, world: World, brain: Brain) -> None:
        super().__init__(None)
        self.settings = settings
        self.world = world
        self.brain = brain
        self.needs: Needs | None = None   # set by Pet; None = default mood
        self.system_inputs: dict = {}      # BrainInputs fields set by SystemWatcher
        self.typing_inputs: dict = {}      # BrainInputs fields set by TypingWatch
        self.pet_inputs: dict = {}         # BrainInputs fields set by Pet (sad)
        self.surprise_inputs: dict = {}    # BrainInputs fields set by Surprises (friend_visit)
        self.cursor_inputs: dict = {}      # cursor_near / cursor_linger, from CursorSense
        self.toy_kind = ""                 # "" none | "laser" | "yarn": how play chases the toy
        self.toy_x_getter = None           # callable() -> the toy's global x while playing
        self._toy_far = True               # laser is on another screen: run across, don't pounce yet
        self.cursor = CursorSense()
        self._lbutton = (win32con.VK_RBUTTON if win32api.GetSystemMetrics(win32con.SM_SWAPBUTTON)
                         else win32con.VK_LBUTTON)
        self._watch_mode = False
        self._before_watch: float | None = None   # x to return to after watching
        self._sheets: dict[tuple, SpriteSheet] = {}   # (fps, scale, dpr) -> sheet
        brain.act_reading, brain.act_coffee = settings.act_reading, settings.act_coffee
        brain.act_scratch = settings.act_scratch
        self._scratch_done = False      # marks already left for the current `scratch` run

        self.setWindowTitle(PET_NAME)
        setup_overlay(self)

        self.sheet = self._load_sheet(self._current_dpr())
        self.setFixedSize(*self.sheet.logical_size)

        # animation state
        self._anim_name = "idle"
        self._anim_ms = 0.0                # playback position; advances at the brain's anim_speed
        self._frame_index = 0
        self._mirrored = False
        self._pix: QPixmap = self.sheet["idle"].pixmap(0)
        self._squash_start = -1e9
        self._squash_impact = 0.0
        self._squashing = False

        # body + brain state
        g = World.ground_of(QGuiApplication.primaryScreen()).as_surface()
        self.body = Body(x=(g.left + g.right) / 2, y=g.y, surface=g)
        self._out = BrainOutput("idle", RIGHT, 0.0)
        self._inputs = BrainInputs()
        self._last_tick = time.monotonic()
        self._next_think = 0.0
        self._ride_prev: Surface | None = None     # full top edge of the ridden window last tick
        self._ride_recheck_at = 0.0

        # mouse state
        self._press_global: QPointF | None = None
        self._grab_offset = QPointF(0, 0)
        self._samples: deque[tuple[float, float, float]] = deque(maxlen=16)
        # A click squashes the pet at once ("boop") but only reports `clicked` (-> hop) once the
        # double-click time has passed, so a hop never moves him away from a double-click.
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(QApplication.doubleClickInterval())
        self._click_timer.timeout.connect(self.clicked.emit)

        self._timer = QTimer(self)
        self._configure_timer()
        self._timer.timeout.connect(self._tick)

        self._topmost_timer = QTimer(self)
        self._topmost_timer.setInterval(TOPMOST_INTERVAL_MS)
        self._topmost_timer.timeout.connect(lambda: assert_topmost(self))

        self._screen_hooked = False
        world.changed.connect(self._on_world_changed)

    # -- geometry helpers ---------------------------------------------------------------
    @property
    def half_width(self) -> float:
        return self.width() / 2

    @property
    def feet_offset(self) -> float:
        """Distance from the window top to the feet line, logical px."""
        return self.sheet.ground_y * self.sheet.scale

    def _current_dpr(self) -> float:
        handle = self.windowHandle()
        screen: QScreen | None = handle.screen() if handle else None
        if screen is None:
            screen = World.screen_at(int(self.x()), int(self.y()))
        return float(screen.devicePixelRatio())

    def _load_sheet(self, dpr: float) -> SpriteSheet:
        """The sheet for the current fps / scale at `dpr`; the last two are kept, so switching
        in and out of watch mode doesn't reload from disk."""
        s = self.settings
        key = (s.fps_set, self.scale, dpr)
        sheet = self._sheets.pop(key, None)
        if sheet is None:
            t0 = time.perf_counter()
            sheet = SpriteSheet(sprite_dir(s.fps_set), self.scale, dpr)
            log.info("loaded %dfps sprites at scale %.1f, dpr %.2f in %.0f ms",
                     sheet.fps, sheet.scale, dpr, (time.perf_counter() - t0) * 1000)
        self._sheets[key] = sheet          # most recent last
        while len(self._sheets) > 2:
            self._sheets.pop(next(iter(self._sheets)))
        return sheet

    def _configure_timer(self) -> None:
        self._timer.setInterval(self.sheet.frame_interval_ms)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer if self.sheet.fps > 30
                                 else Qt.TimerType.CoarseTimer)

    @property
    def scale(self) -> float:
        """Current sprite scale: the setting, or 1x while watching a video."""
        return 1.0 if self._watch_mode else self.settings.scale

    def apply_settings(self, settings: Settings) -> None:
        """Switch fps set / scale / walk speed live, keeping the pet's feet where they are."""
        old = self.settings
        self.settings = settings
        self.brain.walk_speed = settings.walk_speed
        self.brain.act_reading, self.brain.act_coffee = settings.act_reading, settings.act_coffee
        self.brain.act_scratch = settings.act_scratch
        if (settings.fps_set, settings.scale) == (old.fps_set, old.scale):
            return
        self._reload_sheet()

    def _reload_sheet(self) -> None:
        sheet = self._load_sheet(self._current_dpr())
        if sheet is self.sheet:
            return
        self.sheet = sheet
        self.setFixedSize(*self.sheet.logical_size)
        running = self._timer.isActive()
        self._configure_timer()
        if running:
            self._timer.start()
        anim = self.sheet[self._anim_name]
        self._frame_index = min(self._frame_index, anim.n_frames - 1)
        self._pix = anim.pixmap(self._frame_index, self._mirrored)
        physics.walk(self.body, 0.0, self.half_width, self.world.bounds())
        self._apply_position()
        self.update()

    def set_watch_mode(self, on: bool, screen: QScreen | None = None) -> None:
        """Sit small and semi-transparent in the bottom-right corner of `screen` (a full-screen
        video is playing), or go back to normal where the pet was before."""
        if on == self._watch_mode:
            return
        self._watch_mode = on
        self.setWindowOpacity(WATCH_OPACITY if on else 1.0)
        self._reload_sheet()
        self.let_go()
        if on:
            self._before_watch = self.body.x
            g = World.ground_of(screen or QGuiApplication.primaryScreen()).as_surface()
            physics.land(self.body, g)
            self.body.x = g.right - self.half_width - WATCH_CORNER_PX
        else:
            if self._before_watch is not None:
                self.body.x = self._before_watch
            physics.land(self.body, self.world.ground_below(self.body.x, self.body.y))
            physics.walk(self.body, 0.0, self.half_width, self.world.bounds())
        self._ride_prev = None
        self._apply_position()
        self.think_now()
        log.info("watch mode %s", "on" if on else "off")

    def place_on_ground(self, screen: QScreen | None = None) -> None:
        """Stand the pet at the middle of a screen's ground (default: primary)."""
        screen = screen or QGuiApplication.primaryScreen()
        g = World.ground_of(screen).as_surface()
        physics.land(self.body, g)
        self.body.x = (g.left + g.right) / 2
        self._ride_prev = None
        self._apply_position()

    # -- Qt events ----------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        handle = self.windowHandle()
        if handle is not None and not self._screen_hooked:
            handle.screenChanged.connect(self._on_screen_changed)
            self._screen_hooked = True
        self._last_tick = time.monotonic()
        self._next_think = 0.0
        self._timer.start()
        self._topmost_timer.start()
        assert_topmost(self)
        self.visibility_changed.emit(True)
        self.moved.emit(self.frameGeometry())

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()
        self._topmost_timer.stop()
        self.visibility_changed.emit(False)
        if self.body.mode == Mode.HELD:
            self._end_drag(throw=False)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        fx, fy = self._squash()
        if fx == 1.0 and fy == 1.0:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            p.drawPixmap(0, 0, self._pix)
        else:  # squash around the feet point; nearest-neighbour (no smooth transform)
            cx, cy = self.half_width, self.feet_offset
            p.translate(cx, cy)
            p.scale(fx, fy)
            p.translate(-cx, -cy)
            p.drawPixmap(0, 0, self._pix)
            p.resetTransform()
        p.end()

    @property
    def is_ghost(self) -> bool:
        return self.needs is not None and self.needs.ghost

    @property
    def current_priority(self) -> Priority:
        """What the pet is busy with (the brain's last decision)."""
        return self._out.priority

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if (event.button() != Qt.MouseButton.LeftButton or self.is_ghost
                or not self.hit_test(event.position().toPoint())):
            event.ignore()
            return
        event.accept()
        self._press_global = event.globalPosition()
        feet = QPointF(self.body.x, self.body.y)
        self._grab_offset = feet - self._press_global
        self._samples.clear()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press_global is None:
            event.ignore()
            return
        event.accept()
        pos = event.globalPosition()
        if self.body.mode != Mode.HELD:
            d = pos - self._press_global
            if math.hypot(d.x(), d.y()) < DRAG_THRESHOLD_PX:
                return
            self._start_drag()
        now = time.monotonic()
        self._samples.append((now, pos.x(), pos.y()))
        feet = pos + self._grab_offset
        self.body.x, self.body.y = feet.x(), feet.y()
        self._apply_position()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press_global is None:
            event.ignore()
            return
        event.accept()
        self._press_global = None
        if self.body.mode == Mode.HELD:
            self._end_drag(throw=True)
        elif not self._click_timer.isActive():
            self._squash_start, self._squash_impact = time.monotonic(), BOOP_IMPACT
            self._click_timer.start()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        if not self.hit_test(event.pos()):
            event.ignore()
            return
        event.accept()
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.debug_menu_requested.emit(event.globalPos())
        else:
            self.menu_requested.emit(event.globalPos())

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.is_ghost or not self.hit_test(event.position().toPoint()):
            event.ignore()
            return
        event.accept()
        self._click_timer.stop()
        self._press_global = None
        self.double_clicked.emit()

    # -- interactions -------------------------------------------------------------------
    def _start_drag(self) -> None:
        self._click_timer.stop()
        self.body.mode = Mode.HELD
        self.body.surface = None
        self.body.vx = self.body.vy = 0.0
        self.body.hopping = False
        self._ride_prev = None
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.think_now()

    def _end_drag(self, throw: bool) -> None:
        vx, vy = physics.throw_velocity(list(self._samples), time.monotonic()) if throw else (0.0, 0.0)
        physics.take_off(self.body, vx, vy)
        self._samples.clear()
        self.unsetCursor()
        self.think_now()

    def startle(self, now: float | None = None) -> None:
        """Jump with fright (`startled` plays once)."""
        self.brain.start_startled(time.monotonic() if now is None else now,
                                  self.sheet["startled"].duration_ms / 1000.0)
        self.think_now()

    def let_go(self) -> None:
        """Drop the pet if he's being held (no throw)."""
        self._press_global = None
        if self.body.mode == Mode.HELD:
            self._end_drag(throw=False)

    def hop(self) -> None:
        """A little jump for joy (only when standing, and never as a ghost)."""
        if self.body.mode == Mode.GROUNDED and not self.is_ghost:
            physics.take_off(self.body, 0.0, -physics.HOP_SPEED, hopping=True)
            self._ride_prev = None
            self.think_now()

    # -- hit testing --------------------------------------------------------------------
    def hit_test(self, pos: QPoint) -> bool:
        """True if logical widget point `pos` is over a visible pixel of the current frame."""
        s = self.sheet.scale
        sx, sy = int(pos.x() / s), int(pos.y() / s)
        anim = self.sheet[self._anim_name]
        return anim.alpha_at(self._frame_index, sx, sy, self._mirrored) > ALPHA_HIT_THRESHOLD

    # -- main loop ----------------------------------------------------------------------
    def think_now(self) -> None:
        self._next_think = 0.0

    def _tick(self) -> None:
        try:
            self._tick_inner()
        except Exception:  # keep the pet alive; log and carry on
            log.exception("tick failed")

    def _tick_inner(self) -> None:
        now = time.monotonic()
        real_dt = now - self._last_tick
        dt = min(real_dt, MAX_DT_S)             # physics: never jump far after a stall
        self._last_tick = now
        body = self.body
        at_l = at_r = False

        if body.mode == Mode.AIRBORNE:
            impact = body.vy
            surfaces = self.world.surfaces(self.feet_offset)
            hit = physics.step_airborne(body, dt, surfaces, self.world.bounds(),
                                        self.half_width, self.feet_offset)
            if hit is not None:
                self._on_landed(hit, max(impact, 0.0), now)
        elif body.mode == Mode.GROUNDED:
            self._follow_surface(now)
            if body.mode == Mode.GROUNDED:
                dx = self._out.direction * self._out.speed * dt
                at_l, at_r = self._walk_grounded(dx)

        self._sense_cursor(now)
        inputs = self._make_inputs(at_l, at_r)
        if inputs != self._inputs or now >= self._next_think:
            self._inputs = inputs
            self._next_think = now + THINK_INTERVAL_S
            out = self.brain.update(inputs, now)
            if out.anim != self._anim_name:
                self._anim_name = out.anim
                self._anim_ms = 0.0
                self._scratch_done = False
            self._out = out
            if out.pounced:
                self.pounced.emit(out.caught)
            if out.swatted:
                self.swatted.emit(out.direction, out.carrying)
            if out.hop:
                self.hop()

        if body.mode != Mode.HELD:
            self._apply_position()
        self._anim_ms += min(real_dt, 1.0) * 1000.0 * self._out.anim_speed
        self._update_frame(now)

    def _walk_grounded(self, dx: float) -> tuple[bool, bool]:
        """Move a grounded body by dx. On a screen ground, walk across contiguous same-height
        monitors as one continuous floor (no sprite-width jump at the seam). Returns (at_l, at_r)."""
        body = self.body
        s = body.surface
        bounds = self.world.bounds()
        if s is None or s.hwnd is not None:          # window title bar: ride its own edges only
            return physics.walk(body, dx, self.half_width, bounds)
        lo_x, hi_x = self.world.ground_span(body.x, body.y)
        span = Surface(lo_x, hi_x, s.y, None)
        lo, hi = physics.feet_range(span, self.half_width, bounds)
        body.x = min(max(body.x + dx, lo), hi)
        body.surface = self.world.ground_below(body.x, s.y)   # the actual monitor under the feet
        body.y = body.surface.y
        at_l, at_r = body.x <= lo, body.x >= hi
        # At the merged floor's outer edge, step onto a stepped-height neighbour (same-height ones
        # are already part of the span) so the pet still crosses monitors at slightly different heights.
        direction = self._out.direction
        if (at_r and direction > 0) or (at_l and direction < 0):
            nb = self.world.adjacent_ground(body.surface, direction)
            if nb is not None:
                body.surface = nb
                body.y = nb.y
                nlo, nhi = physics.feet_range(nb, self.half_width, bounds)
                body.x = min(max(body.x, nlo), nhi)
                at_l = at_r = False
        return at_l, at_r

    def _make_inputs(self, at_l: bool, at_r: bool) -> BrainInputs:
        body, n = self.body, self.needs
        mood = {} if n is None else dict(asleep=n.asleep, energy=n.energy, hunger=n.hunger,
                                         happiness=n.happiness, ghost=n.ghost)
        extra = dict(self.system_inputs)
        extra.update(self.typing_inputs)
        extra.update(self.cursor_inputs)
        extra.update(self.pet_inputs)
        extra.update(self.surprise_inputs)
        b = self.world.bounds()
        if self.brain.playing:   # only then do x / cursor matter (keeps inputs stable otherwise)
            target_x = self.toy_x_getter() if self.toy_x_getter else float(QCursor.pos().x())
            extra.update(x=round(body.x), cursor_x=target_x, toy=self.toy_kind)
            if self.toy_kind == "laser":
                # The pet simply walks between screens and only pounces once settled on the dot's
                # monitor. Hysteresis: it becomes "here" only after the whole sprite is on the dot's
                # screen (no straddle-pounce), and stays "here" until its centre leaves that screen
                # (no jitter when the dot sits right next to the seam). The dot is the cursor, so
                # resolve its screen at the cursor's real row (not body.y, which can fall below a
                # shorter neighbouring monitor and mis-resolve to the primary screen).
                cur = QCursor.pos()
                toy_screen = World.screen_at(round(target_x), cur.y())
                if self._toy_far:
                    le = World.screen_at(round(max(b.left, body.x - self.half_width)), round(body.y))
                    re = World.screen_at(round(min(b.right - 1, body.x + self.half_width)), round(body.y))
                    self._toy_far = not (le is toy_screen and re is toy_screen)
                else:
                    self._toy_far = World.screen_at(round(body.x), round(body.y)) is not toy_screen
                extra["toy_far_screen"] = self._toy_far
        corner = RIGHT if body.x >= (b.left + b.right) / 2 else LEFT   # nearest screen corner
        return BrainInputs(at_left_edge=at_l, at_right_edge=at_r,
                           dragging=body.mode == Mode.HELD,
                           airborne=body.mode == Mode.AIRBORNE, hopping=body.hopping,
                           corner=corner, **mood, **extra)

    def _sense_cursor(self, now: float) -> None:
        """Look at / be curious about / be startled by the cursor (settings permitting)."""
        look, startle = self.settings.act_curious, self.settings.act_startled
        if (not (look or startle) or self._watch_mode or self.body.mode != Mode.GROUNDED
                or self._press_global is not None):
            if self.cursor_inputs:
                self.cursor_inputs = {}
                self.cursor = CursorSense()
            return
        pos = QCursor.pos()
        local = self.mapFromGlobal(pos)
        over = self.rect().contains(local) and self.hit_test(local)
        down = bool(win32api.GetAsyncKeyState(self._lbutton) & 0x8000)
        eyes_y = self.body.y - self.feet_offset * (1 - EYES_AT)
        startle = startle and not self.brain.playing
        if self.cursor.update(now, pos.x(), pos.y(), self.body.x, eyes_y, down, over,
                              look, startle) and self._out.priority > Priority.STARTLED:
            log.info("startled")
            self.startle(now)
        v = self.cursor.view
        self.cursor_inputs = {"cursor_near": v.near, "cursor_linger": v.linger} if v.near else {}

    def _on_landed(self, surface: Surface, impact: float, now: float) -> None:
        self._squash_start = now
        self._squash_impact = impact
        self._ride_prev = self._full_edge(surface)
        self._ride_recheck_at = now + RIDE_RECHECK_S
        log.debug("landed on %s at %.0f px/s", surface, impact)

    def _full_edge(self, surface: Surface) -> Surface | None:
        if surface.hwnd is None:
            return None
        return self.world.window_surface(surface.hwnd, self.feet_offset)

    def _follow_surface(self, now: float) -> None:
        """Ride a window's title bar: move with it, fall if it vanishes or gets covered."""
        body = self.body
        s = body.surface
        if s is None or s.hwnd is None:
            return
        cur = self.world.window_surface(s.hwnd, self.feet_offset)
        if cur is None:                      # closed, minimized, cloaked, maximized...
            self._fall()
            return
        prev = self._ride_prev or cur
        dx, dy = cur.left - prev.left, cur.y - prev.y
        self._ride_prev = cur
        if dx or dy:
            body.surface = Surface(s.left + dx, s.right + dx, cur.y, s.hwnd)
            body.x += dx
            body.y = cur.y
        if now >= self._ride_recheck_at:     # verify the part under our feet is still visible
            self._ride_recheck_at = now + RIDE_RECHECK_S
            seg = next((t for t in self.world.surfaces(self.feet_offset, force=True)
                        if t.hwnd == s.hwnd and abs(t.y - body.y) <= 2 and t.contains_x(body.x)),
                       None)
            if seg is None:
                self._fall()
            else:
                body.surface = seg

    def _fall(self) -> None:
        physics.take_off(self.body)
        self._ride_prev = None
        self.think_now()

    def _squash(self) -> tuple[float, float]:
        return physics.squash_factors(time.monotonic() - self._squash_start, self._squash_impact)

    def _update_frame(self, now: float) -> None:
        anim = self.sheet[self._anim_name]
        if anim.directional:     # `look`: the frame follows the cursor's direction
            pose = self.cursor.view.pose
            idx = anim.order.index(pose) if pose in anim.order else 0
        else:
            idx, done = anim.index_at(self._anim_ms)
            if done and self._anim_name == "scratch" and not self._scratch_done:
                self._scratch_done = True
                self.scratched.emit(self.pos())   # marks go exactly where his frame is
        mirrored = mirrored_for(self._anim_name, self._out.direction)
        self._frame_index = idx
        self._mirrored = mirrored
        pix = anim.pixmap(idx, mirrored)
        squashing = self._squash() != (1.0, 1.0)
        if pix is not self._pix or squashing or self._squashing:
            self._pix = pix
            self.update()
        self._squashing = squashing

    def _float_px(self) -> float:
        """How far above his feet line a ghost hovers right now."""
        if not self.is_ghost or self.body.mode != Mode.GROUNDED:
            return 0.0
        phase = time.monotonic() * 2 * math.pi / GHOST_BOB_S
        return (GHOST_LIFT_PX + GHOST_BOB_PX * math.sin(phase)) * self.sheet.scale ** 0.5

    def _apply_position(self) -> None:
        x = round(self.body.x - self.half_width)
        y = round(self.body.y - self.feet_offset - self._float_px())
        if x != self.x() or y != self.y():
            self.move(x, y)
            self.moved.emit(self.frameGeometry())

    # -- environment changes ------------------------------------------------------------
    def _on_world_changed(self) -> None:
        body = self.body
        if body.mode == Mode.GROUNDED and (body.surface is None or body.surface.hwnd is None):
            physics.land(body, self.world.ground_below(body.x, body.y))
            physics.walk(body, 0.0, self.half_width, self.world.bounds())
            self._apply_position()

    def _on_screen_changed(self, screen: QScreen) -> None:
        dpr = float(screen.devicePixelRatio())
        if abs(dpr - self.sheet.dpr) > 1e-3:
            self.sheet = self._load_sheet(dpr)
            self._pix = self.sheet[self._anim_name].pixmap(self._frame_index, self._mirrored)
            self.update()
