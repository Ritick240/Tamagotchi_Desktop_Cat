"""Pure state machines for playing with a toy: the laser dot (`ToyPlay`) and the yarn ball
(`YarnPlay`).

Laser: the pet chases a moving target; when it comes close and holds still, the pet crouches
(`stalk`) and then leaps (`pounce`). A laser can never truly be caught — that is the joke — so
every `CATCH_EVERY`-th pounce is scored as a catch (a little heart, a happiness bump); the rest
"miss" and the dot escapes. Pounces cost energy either way.

Yarn: the pet runs to the ball and swats it (`bat`); each swat knocks the ball away (the app
applies the impulse), so the pet chases and bats again. Now and then it hugs the ball instead,
playing `play_yarn` for a few seconds before carrying on.

Pure and time-injectable (`now` is passed in): no Qt, no clock, so they are fully unit-tested.
The brain owns one of each and feeds it the horizontal gap to the toy each tick; the app turns
the returned flags (`pounced`/`caught`, `swatted`) into stat changes and effects.
"""
from __future__ import annotations

import random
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
        self._reset_phase()
        self._pounces = 0

    def _reset_phase(self) -> None:
        """Clear the chase/stalk/pounce state but keep the catch counter (`_pounces`)."""
        self._phase = "chase"
        self._phase_until = 0.0
        self._still_since: float | None = None
        self._last_dx: float | None = None

    def step(self, dx: float, now: float, far: bool = False) -> PlayStep:
        # Toy is on another monitor: run toward it and don't stalk/pounce (that would look like
        # leaping between screens). A pounce already in flight finishes first, so a late far flag
        # (e.g. the pet's centre overshooting a nearby seam mid-leap) can't abort the catch. Keep
        # the catch counter so progress toward the next guaranteed catch survives a screen flick.
        if far and self._phase != "pounce":
            self._reset_phase()
            return PlayStep("run", RUN_SPEED_FACTOR)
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


BAT_RANGE_PX = 46.0        # within this horizontal gap the pet is close enough to swat the ball
BAT_S = 0.45               # length of a swat (matches the `bat` animation)
YARN_COOLDOWN_S = 0.5      # brief sit after a swat before chasing again
CUDDLE_CHANCE = 0.3        # a swat sometimes becomes a hug instead
CUDDLE_MIN_S = 3.0         # a hug (play_yarn) lasts this long...
CUDDLE_MAX_S = 6.0         # ...up to this long


@dataclass
class YarnStep:
    anim: str                   # animation to show (run / bat / play_yarn / idle)
    speed_factor: float = 0.0   # * walk_speed along the direction to the ball; 0 = stand still
    swatted: bool = False       # a swat just connected this tick (knock the ball away, tire a bit)
    carrying: bool = False      # hugging the ball (play_yarn): the app holds the ball still


class YarnPlay:
    """Drives one yarn session. `step(dx, now)` takes the signed gap ball_x - pet_x."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self.reset()

    def reset(self) -> None:
        self._phase = "chase"
        self._phase_until = 0.0

    def step(self, dx: float, now: float) -> YarnStep:
        if self._phase == "bat":
            return self._bat(now)
        if self._phase == "cuddle":
            if now < self._phase_until:
                return YarnStep("play_yarn", carrying=True)
            self._phase = "chase"
        elif self._phase == "cooldown":
            if now < self._phase_until:
                return YarnStep("idle")
            self._phase = "chase"
        return self._chase(dx, now)       # "chase"

    def _chase(self, dx: float, now: float) -> YarnStep:
        if abs(dx) > BAT_RANGE_PX:        # ball is out of reach: run to it
            return YarnStep("run", RUN_SPEED_FACTOR)
        self._phase, self._phase_until = "bat", now + BAT_S   # close enough: wind up a swat
        return YarnStep("bat")

    def _bat(self, now: float) -> YarnStep:
        if now < self._phase_until:       # mid-swing
            return YarnStep("bat")
        if self._rng.random() < CUDDLE_CHANCE:    # the swat lands; sometimes hug it instead
            self._phase = "cuddle"
            self._phase_until = now + self._rng.uniform(CUDDLE_MIN_S, CUDDLE_MAX_S)
            return YarnStep("play_yarn", swatted=True, carrying=True)
        self._phase, self._phase_until = "cooldown", now + YARN_COOLDOWN_S
        return YarnStep("bat", swatted=True)
