"""Tamagotchi needs: hunger, happiness, energy (0-100, higher = better). Pure and time-injectable.

- `hunger` is how *fed* the pet is: 100 = full, 0 = starving (the UI labels it "Food").
- All values decay over real time, also while the app is closed: `update(now)` sees a long gap
  and applies a capped, gentle catch-up (treated as sleeping, floors so the pet never "dies").
- Neglect: food and happiness both at 0 (energy can't stay at 0: he collapses asleep and
  recovers) starts a clock (`neglected_for`). In "Pet can die" mode the caller turns the pet into
  a ghost after GHOST_AFTER_S (`die`); `revive` brings him back with low stats. A ghost's needs
  are frozen.
- Care score = time-weighted average wellbeing; together with age it drives the life stage
  (baby -> teen -> adult). Stages never regress.

Times are wall-clock epoch seconds (`time.time()`), passed in so tests never sleep.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

MAX = 100.0
HOUR = 3600.0
DAY = 24 * HOUR

# decay / recovery per hour
AWAKE_RATES = {"hunger": -6.0, "happiness": -4.0, "energy": -5.0}
ASLEEP_RATES = {"hunger": -3.0, "happiness": -1.0, "energy": +20.0}
SAD_MULTIPLIER = 2.0               # happiness drops faster while hungry or exhausted

OFFLINE_GAP_S = 10 * 60            # a gap longer than this is "app closed / PC asleep"
OFFLINE_CAP_S = 12 * HOUR          # at most this much offline time is simulated
OFFLINE_FLOOR = 20.0               # offline decay never pushes hunger/happiness below this

AUTO_SLEEP_ENERGY = 5.0            # collapses asleep at or below this
AUTO_WAKE_ENERGY = 100.0           # wakes up on his own when fully rested

TIRED_BELOW = 25.0
HUNGRY_BELOW = 25.0
HAPPY_ABOVE = 75.0

FEED = {"hunger": +35.0, "happiness": +5.0}
FULL_AT = 95.0
PLAY = {"happiness": +20.0, "energy": -8.0, "hunger": -4.0}
PLAY_MIN_ENERGY = 10.0
TOY_POUNCE_ENERGY = 2.0            # energy spent per pounce while playing with a toy
TOY_CATCH_HAPPINESS = 5.0          # happiness gained when a pounce scores a catch
TOY_SWAT_ENERGY = 1.0              # energy spent per swat while playing with the yarn ball
TOY_SWAT_HAPPINESS = 3.0           # happiness gained per swat (capped per session by the app)
MINIGAME_HAPPINESS_PER = 2.0       # happiness per treat caught in the minigame...
MINIGAME_HAPPINESS_MAX = 25.0      # ...capped per round

SAD_BELOW = 30.0                   # sad when happiness is below this...
LONELY_AFTER_S = 2 * HOUR          # ...or after this long (app running) without feed/play/click
CHEER_UP_TO = 35.0                 # feeding or playing a sad pet lifts happiness to at least this

DROWSY_BELOW = 50.0                # energy below this, and left alone for DROWSY_AFTER_S with no
DROWSY_AFTER_S = 2 * 60            # feed/play/click, -> the pet trudges to a corner and sleeps

GHOST_AFTER_S = DAY
REVIVE = {"hunger": 30.0, "happiness": 35.0, "energy": 60.0}   # energy 60: awake even at night

STAGES = ("baby", "teen", "adult")
# (stage, minimum age in days, minimum care score)
STAGE_RULES = (("teen", 1.0, 40.0), ("adult", 4.0, 55.0))


def _clamp(v: float, lo: float = 0.0, hi: float = MAX) -> float:
    return max(lo, min(hi, v))


@dataclass
class Needs:
    born_at: float
    last_update: float
    hunger: float = 80.0
    happiness: float = 80.0
    energy: float = 80.0
    asleep: bool = False
    care_points: float = 0.0       # integral of wellbeing (0..1) over hours
    care_hours: float = 0.0
    stage: str = "baby"
    neglected_since: float | None = None   # food and happiness both hit 0 at this time
    ghost: bool = False
    _events: list[str] = field(default_factory=list, repr=False, compare=False)

    @classmethod
    def new(cls, now: float) -> Needs:
        return cls(born_at=now, last_update=now)

    # -- derived ------------------------------------------------------------------------
    @property
    def tired(self) -> bool:
        return self.energy < TIRED_BELOW

    @property
    def hungry(self) -> bool:
        return self.hunger < HUNGRY_BELOW

    @property
    def happy(self) -> bool:
        return self.happiness > HAPPY_ABOVE

    @property
    def wellbeing(self) -> float:
        return (self.hunger + self.happiness + self.energy) / (3 * MAX)

    @property
    def care_score(self) -> float:
        """0-100: time-weighted average wellbeing so far (100 before any time has passed)."""
        return 100.0 if self.care_hours <= 0 else 100.0 * self.care_points / self.care_hours

    def age_days(self, now: float) -> float:
        return max(0.0, now - self.born_at) / DAY

    # -- time ---------------------------------------------------------------------------
    def update(self, now: float) -> list[str]:
        """Advance to `now`. Returns events: 'fell_asleep', 'woke_up', 'evolved:<stage>'."""
        self._events = []
        dt = now - self.last_update
        self.last_update = max(self.last_update, now)
        if dt <= 0 or self.ghost:
            return []
        if dt > OFFLINE_GAP_S:
            self._advance_offline(min(dt, OFFLINE_CAP_S))
        else:
            self._advance(dt / HOUR, floor=0.0)
        self._auto_sleep_wake()
        self._evolve(now)
        if self.hunger <= 0 and self.happiness <= 0:
            if self.neglected_since is None:
                self.neglected_since = now
        else:
            self.neglected_since = None
        return list(self._events)

    def neglected_for(self, now: float) -> float:
        """Seconds food and happiness have both been at 0 (0 if they aren't)."""
        if self.neglected_since is None or self.hunger > 0 or self.happiness > 0:
            return 0.0                                   # (fed / cheered since the last update)
        return max(0.0, now - self.neglected_since)

    def die(self) -> None:
        self.ghost = True
        self.asleep = False

    def revive(self, now: float) -> None:
        """Back from the dead with low stats."""
        self.ghost = False
        self.asleep = False
        self.neglected_since = None
        self.last_update = now
        for k, v in REVIVE.items():
            setattr(self, k, v)

    def _advance(self, hours: float, floor: float) -> None:
        rates = ASLEEP_RATES if self.asleep else AWAKE_RATES
        sad = SAD_MULTIPLIER if (self.hungry or self.energy < 15) else 1.0
        before = self.wellbeing
        self.hunger = max(min(self.hunger, floor), _clamp(self.hunger + rates["hunger"] * hours))
        self.happiness = max(min(self.happiness, floor),
                             _clamp(self.happiness + rates["happiness"] * sad * hours))
        self.energy = _clamp(self.energy + rates["energy"] * hours)
        self.care_points += (before + self.wellbeing) / 2 * hours
        self.care_hours += hours

    def _advance_offline(self, seconds: float) -> None:
        was_asleep = self.asleep
        self.asleep = True                     # away = resting
        hours = seconds / HOUR
        step = 0.25                            # integrate in 15-min steps (rates depend on state)
        while hours > 1e-9:
            h = min(step, hours)
            self._advance(h, floor=OFFLINE_FLOOR)
            hours -= h
        self.asleep = was_asleep and self.energy < AUTO_WAKE_ENERGY

    def _auto_sleep_wake(self) -> None:
        if not self.asleep and self.energy <= AUTO_SLEEP_ENERGY:
            self.asleep = True
            self._events.append("fell_asleep")
        elif self.asleep and self.energy >= AUTO_WAKE_ENERGY:
            self.asleep = False
            self._events.append("woke_up")

    def _evolve(self, now: float) -> None:
        idx = STAGES.index(self.stage) if self.stage in STAGES else 0
        for stage, min_days, min_care in STAGE_RULES:
            target = STAGES.index(stage)
            if target == idx + 1 and self.age_days(now) >= min_days and self.care_score >= min_care:
                self.stage = stage
                idx = target
                self._events.append(f"evolved:{stage}")

    # -- actions ------------------------------------------------------------------------
    def feed(self, now: float) -> bool:
        """Returns False (and changes nothing) if the pet is already full (or a ghost)."""
        self.update(now)
        if self.hunger >= FULL_AT or self.ghost:
            return False
        self.asleep = False
        self.hunger = _clamp(self.hunger + FEED["hunger"])
        self.happiness = _clamp(self.happiness + FEED["happiness"])
        return True

    def play(self, now: float) -> bool:
        """Returns False if the pet is too tired to play (or a ghost)."""
        self.update(now)
        if self.energy < PLAY_MIN_ENERGY or self.ghost:
            return False
        self.asleep = False
        for k, v in PLAY.items():
            setattr(self, k, _clamp(getattr(self, k) + v))
        return True

    def add_happiness(self, amount: float, now: float) -> None:
        self.update(now)
        self.happiness = _clamp(self.happiness + amount)

    def toy_pounce(self, caught: bool, now: float) -> None:
        """A pounce while playing with a toy: it always tires the pet a little; a catch cheers."""
        self.update(now)
        self.energy = _clamp(self.energy - TOY_POUNCE_ENERGY)
        if caught:
            self.happiness = _clamp(self.happiness + TOY_CATCH_HAPPINESS)

    def toy_swat(self, reward: bool, now: float) -> None:
        """A swat at the yarn ball: it always tires the pet a little; `reward` adds happiness
        (the app passes False once the per-session happiness cap is reached)."""
        self.update(now)
        self.energy = _clamp(self.energy - TOY_SWAT_ENERGY)
        if reward:
            self.happiness = _clamp(self.happiness + TOY_SWAT_HAPPINESS)

    def minigame_reward(self, score: int, now: float) -> float:
        """Finished a minigame round: cheer the pet up by the score (capped). Returns the gain."""
        self.update(now)
        gain = min(MINIGAME_HAPPINESS_MAX, max(0, score) * MINIGAME_HAPPINESS_PER)
        self.happiness = _clamp(self.happiness + gain)
        return gain

    def cheer_up(self) -> None:
        """Feeding or playing clears sadness, even if the action alone wouldn't."""
        self.happiness = max(self.happiness, CHEER_UP_TO)

    def sleep(self, now: float) -> None:
        self.update(now)
        self.asleep = True

    def wake(self, now: float) -> None:
        self.update(now)
        self.asleep = False

    # -- persistence --------------------------------------------------------------------
    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("_events", None)
        return d

    @classmethod
    def from_dict(cls, d: dict, now: float) -> Needs:
        """Restore from saved data; unknown keys ignored, bad values replaced by defaults."""
        n = cls.new(now)
        for key in ("born_at", "last_update", "hunger", "happiness", "energy",
                    "care_points", "care_hours"):
            try:
                setattr(n, key, float(d[key]))
            except (KeyError, TypeError, ValueError):
                pass
        n.asleep = bool(d.get("asleep", False))
        n.ghost = d.get("ghost") is True
        try:
            ns = d.get("neglected_since")
            n.neglected_since = None if ns is None else min(float(ns), now)
        except (TypeError, ValueError):
            n.neglected_since = None
        n.stage = d.get("stage") if d.get("stage") in STAGES else "baby"
        for key in ("hunger", "happiness", "energy"):
            setattr(n, key, _clamp(getattr(n, key)))
        n.last_update = min(n.last_update, now)   # clock went backwards: don't freeze time
        n.born_at = min(n.born_at, now)
        return n


def is_sad(happiness: float, seconds_since_interaction: float) -> bool:
    """Unhappy, or lonely: the app has been running this long with no feed/play/click."""
    return happiness < SAD_BELOW or seconds_since_interaction >= LONELY_AFTER_S
