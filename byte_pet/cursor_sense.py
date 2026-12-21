"""What the pet notices about the mouse cursor. Pure Python (fed positions and times; no Qt).

- near:    the cursor is within NEAR_PX of the pet -> he looks at it (`look`, one frame per
           direction, picked by `look_pose`).
- linger:  it has stayed near for LINGER_S -> `curious` for CURIOUS_S, then back to looking
           (until the cursor leaves and comes back).
- startle: the cursor whizzes past within STARTLE_PX faster than STARTLE_SPEED, or you click
           within CLICK_STARTLE_PX of the pet but not on him. At most once per STARTLE_COOLDOWN_S.

Only positions and the left button's up/down state are used; nothing is recorded.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from .physics import throw_velocity

NEAR_PX = 150.0
CENTER_PX = 18.0              # cursor on the pet's face: look straight ahead
LINGER_S = 1.5
CURIOUS_S = 3.2               # two loops of `curious`
STARTLE_PX = 80.0
STARTLE_SPEED = 2500.0        # px/s
SPEED_WINDOW_S = 0.06         # speed measured over this much recent movement
CLICK_STARTLE_PX = 40.0
STARTLE_COOLDOWN_S = 30.0

# `look` frame names, counter-clockwise from east, 45 degrees apart (screen y points down)
COMPASS = ("e", "ne", "n", "nw", "w", "sw", "s", "se")


def look_pose(dx: float, dy: float) -> str:
    """Direction from the pet to the cursor (screen coordinates) as a `look` pose name."""
    if math.hypot(dx, dy) < CENTER_PX:
        return "center"
    angle = math.degrees(math.atan2(-dy, dx)) % 360.0
    return COMPASS[int((angle + 22.5) // 45) % 8]


@dataclass
class CursorView:
    near: bool = False
    linger: bool = False
    pose: str = "center"


class CursorSense:
    def __init__(self) -> None:
        self.view = CursorView()
        self._near_since: float | None = None
        self._curious_done = False
        self._last_startle = -1e18
        self._trail: deque[tuple[float, float, float]] = deque(maxlen=12)
        self._button_was_down = False

    def update(self, now: float, cx: float, cy: float, bx: float, by: float,
               button_down: bool = False, over_byte: bool = False,
               look: bool = True, startle: bool = True) -> bool:
        """Feed one sample: cursor (cx, cy), the pet's centre (bx, by). Returns True to startle."""
        dx, dy = cx - bx, cy - by
        dist = math.hypot(dx, dy)
        self._trail.append((now, cx, cy))
        clicked = button_down and not self._button_was_down
        self._button_was_down = button_down

        near = look and dist <= NEAR_PX
        if not near:
            self._near_since = None
            self._curious_done = False
            self.view = CursorView()
        else:
            if self._near_since is None:
                self._near_since = now
            held = now - self._near_since
            linger = held >= LINGER_S and not self._curious_done
            if held >= LINGER_S + CURIOUS_S:
                self._curious_done, linger = True, False
            self.view = CursorView(True, linger, look_pose(dx, dy))

        if not startle or now - self._last_startle < STARTLE_COOLDOWN_S:
            return False
        fast = dist <= STARTLE_PX and self._speed(now) >= STARTLE_SPEED
        poked = clicked and not over_byte and dist <= CLICK_STARTLE_PX
        if fast or poked:
            self._last_startle = now
            return True
        return False

    def _speed(self, now: float) -> float:
        return math.hypot(*throw_velocity(list(self._trail), now, SPEED_WINDOW_S))
