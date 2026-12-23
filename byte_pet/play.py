"""Pure state machine for playing with a toy (the laser dot, later the yarn ball).

The pet chases a moving target; when the target comes close and holds still, the pet crouches
(`stalk`) and then leaps (`pounce`). A laser can never truly be caught — that is the joke — so
every `CATCH_EVERY`-th pounce is scored as a catch (a little heart, a happiness bump); the rest
"miss" and the dot escapes. Pounces cost energy either way.

Pure and time-injectable (`now` is passed in): no Qt, no clock, so it is fully unit-tested. The
brain owns one `ToyPlay` and feeds it the horizontal gap to the toy each tick; the app turns the
returned `pounced` / `caught` flags into stat changes and the heart effect.
"""
from __future__ import annotations

from dataclasses import dataclass

POUNCE_RANGE_PX = 110.0     # within this horizontal gap the pet stops running and stalks
STILL_PX = 16.0            # the toy moved less than this since last tick -> "holding still"
STALK_STILL_S = 0.6         # ...for this long -> crouch and get ready to pounce
STALK_S = 0.5              # length of the crouch before the leap
POUNCE_S = 0.9             # length of the pounce one-shot (matches the `pounce` animation)
COOLDOWN_S = 0.7           # brief sit after landing before chasing again
RUN_SPEED_FACTOR = 3.0      # chase speed, as a multiple of walk_speed
POUNCE_SPEED_FACTOR = 3.3   # leap speed during a pounce (~120 px over POUNCE_S at walk_speed 40)
CATCH_EVERY = 3            # every Nth pounce is scored as a catch


@dataclass
class PlayStep:
    anim: str                   # animation to show (run / stalk / pounce / idle)
    speed_factor: float = 0.0   # * walk_speed along the direction to the toy; 0 = stand still
    pounced: bool = False       # a pounce just landed this tick (apply the energy cost)
    caught: bool = False        # ...and it counted as a catch (heart + happiness)


class ToyPlay:
    """Drives one play session. `step(dx, now)` takes the signed gap toy_x - pet_x."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._phase = "chase"
        self._phase_until = 0.0
        self._still_since: float | None = None
        self._last_dx: float | None = None
        self._pounces = 0

    def step(self, dx: float, now: float) -> PlayStep:
        if self._phase == "pounce":
            return self._pounce(dx, now)
        if self._phase == "cooldown":
            if now >= self._phase_until:
                self._phase = "chase"
            else:
                return PlayStep("idle")
        if self._phase == "stalk":
            return self._stalk(now)
        return self._chase(dx, now)       # "chase"

    # -- phases ---------------------------------------------------------------------------------
    def _chase(self, dx: float, now: float) -> PlayStep:
        if abs(dx) > POUNCE_RANGE_PX:     # toy is far: run toward it, reset the stillness watch
            self._still_since = self._last_dx = None
            return PlayStep("run", RUN_SPEED_FACTOR)
        # toy is close: crouch and watch; pounce once it has held still long enough
        moving = self._last_dx is not None and abs(dx - self._last_dx) > STILL_PX
        self._last_dx = dx
        if moving:
            self._still_since = None
        elif self._still_since is None:
            self._still_since = now
        elif now - self._still_since >= STALK_STILL_S:
            self._phase, self._phase_until = "stalk", now + STALK_S
            self._still_since = None
        return PlayStep("stalk")

    def _stalk(self, now: float) -> PlayStep:
        if now >= self._phase_until:
            self._phase, self._phase_until = "pounce", now + POUNCE_S
            return self._pounce(0.0, now)
        return PlayStep("stalk")

    def _pounce(self, dx: float, now: float) -> PlayStep:
        if now < self._phase_until:       # still airborne: leap toward the toy
            return PlayStep("pounce", POUNCE_SPEED_FACTOR)
        self._pounces += 1                # landed
        caught = self._pounces % CATCH_EVERY == 0
        self._phase, self._phase_until = "cooldown", now + COOLDOWN_S
        return PlayStep("pounce", pounced=True, caught=caught)
