"""The pet's body: position, velocity, gravity, landing. Pure Python (no Qt, no Win32).

Coordinates are logical desktop pixels. The body's position is its *feet point*: x = horizontal
centre of the sprite, y = the ground line the feet rest on (sprite row `ground_y`).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

GRAVITY = 2600.0          # px/s^2
MAX_FALL_SPEED = 2600.0   # px/s
MAX_THROW_SPEED = 2600.0  # px/s
WALL_BOUNCE = 0.45        # fraction of horizontal speed kept when bouncing off a screen side
AIR_DRAG = 0.6            # horizontal velocity decay per second while airborne (fraction lost)
THROW_WINDOW_S = 0.08     # cursor samples newer than this define the throw velocity
HOP_SPEED = 430.0         # upward speed of the happy hop


@dataclass(frozen=True)
class Surface:
    """A horizontal line the pet can stand on: feet y = `y`, feet x within [left, right]."""
    left: float
    right: float
    y: float
    hwnd: int | None = None   # window whose title bar this is; None for the taskbar/screen ground

    def contains_x(self, x: float) -> bool:
        return self.left <= x <= self.right


@dataclass(frozen=True)
class Bounds:
    """The virtual desktop rectangle the body is confined to."""
    left: float
    top: float
    right: float
    bottom: float


class Mode(Enum):
    GROUNDED = "grounded"
    AIRBORNE = "airborne"
    HELD = "held"


@dataclass
class Body:
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    mode: Mode = Mode.GROUNDED
    surface: Surface | None = None
    hopping: bool = False      # airborne because of a happy hop (shows celebrate, not fall)


def feet_range(surface: Surface, half_width: float, bounds: Bounds | None = None) -> tuple[float, float]:
    """Allowed feet-x range on a surface so the sprite stays on it (and on the desktop)."""
    lo, hi = surface.left, surface.right
    if surface.hwnd is None:            # screen ground: keep the whole sprite on screen
        lo, hi = lo + half_width, hi - half_width
    if bounds is not None:
        lo, hi = max(lo, bounds.left + half_width), min(hi, bounds.right - half_width)
    if hi < lo:
        mid = (surface.left + surface.right) / 2
        return mid, mid
    return lo, hi


def walk(body: Body, dx: float, half_width: float, bounds: Bounds | None = None) -> tuple[bool, bool]:
    """Move a grounded body by dx along its surface. Returns (at_left_edge, at_right_edge)."""
    assert body.surface is not None
    lo, hi = feet_range(body.surface, half_width, bounds)
    body.x = min(max(body.x + dx, lo), hi)
    body.y = body.surface.y
    return body.x <= lo, body.x >= hi


def land(body: Body, surface: Surface) -> None:
    body.mode = Mode.GROUNDED
    body.surface = surface
    body.y = surface.y
    body.vx = body.vy = 0.0
    body.hopping = False


def take_off(body: Body, vx: float = 0.0, vy: float = 0.0, hopping: bool = False) -> None:
    body.mode = Mode.AIRBORNE
    body.surface = None
    body.vx, body.vy = vx, vy
    body.hopping = hopping


def step_airborne(body: Body, dt: float, surfaces: list[Surface], bounds: Bounds,
                  half_width: float, height: float) -> Surface | None:
    """Integrate one airborne step. Lands on the first surface the feet cross going down.

    `height` is the sprite height above the feet line (used for the ceiling).
    Returns the surface landed on, or None while still in the air.
    """
    prev_y = body.y
    body.vy = min(body.vy + GRAVITY * dt, MAX_FALL_SPEED)
    body.vx *= max(0.0, 1.0 - AIR_DRAG * dt)
    body.x += body.vx * dt
    body.y += body.vy * dt

    # screen sides: bounce
    if body.x < bounds.left + half_width:
        body.x = bounds.left + half_width
        body.vx = abs(body.vx) * WALL_BOUNCE
    elif body.x > bounds.right - half_width:
        body.x = bounds.right - half_width
        body.vx = -abs(body.vx) * WALL_BOUNCE
    # ceiling: stop rising
    if body.y - height < bounds.top:
        body.y = bounds.top + height
        body.vy = max(body.vy, 0.0)

    if body.vy <= 0:
        return None
    hit = first_crossed(surfaces, body.x, prev_y, body.y)
    if hit is None and body.y > bounds.bottom:
        hit = nearest_ground(surfaces, body.x)  # safety net: never fall off the desktop
    if hit is not None:
        land(body, hit)
    return hit


def first_crossed(surfaces: list[Surface], x: float, y0: float, y1: float) -> Surface | None:
    """Highest surface whose line the feet crossed going down from y0 to y1 at horizontal x."""
    best: Surface | None = None
    for s in surfaces:
        if y0 <= s.y <= y1 and s.contains_x(x) and (best is None or s.y < best.y):
            best = s
    return best


def nearest_ground(surfaces: list[Surface], x: float) -> Surface | None:
    grounds = [s for s in surfaces if s.hwnd is None] or list(surfaces)
    if not grounds:
        return None

    def distance(s: Surface) -> float:
        return 0.0 if s.contains_x(x) else min(abs(x - s.left), abs(x - s.right))
    return min(grounds, key=lambda s: (distance(s), -s.y))


def throw_velocity(samples: list[tuple[float, float, float]], now: float,
                   window_s: float = THROW_WINDOW_S) -> tuple[float, float]:
    """Velocity from recent cursor samples (t, x, y), clamped to MAX_THROW_SPEED."""
    recent = [s for s in samples if now - s[0] <= window_s]
    if len(recent) < 2:
        return 0.0, 0.0
    (t0, x0, y0), (t1, x1, y1) = recent[0], recent[-1]
    dt = t1 - t0
    if dt <= 1e-4:
        return 0.0, 0.0
    vx, vy = (x1 - x0) / dt, (y1 - y0) / dt
    speed = math.hypot(vx, vy)
    if speed > MAX_THROW_SPEED:
        k = MAX_THROW_SPEED / speed
        vx, vy = vx * k, vy * k
    return vx, vy


def squash_factors(elapsed_s: float, impact_speed: float, duration_s: float = 0.22) -> tuple[float, float]:
    """(x_scale, y_scale) for the landing squash; (1, 1) when no squash is active."""
    if elapsed_s >= duration_s or impact_speed < 250:
        return 1.0, 1.0
    strength = min(1.0, impact_speed / 1800.0) * 0.22
    k = strength * math.cos(0.5 * math.pi * elapsed_s / duration_s)  # eases back to 0
    return 1.0 + k * 0.7, 1.0 - k
