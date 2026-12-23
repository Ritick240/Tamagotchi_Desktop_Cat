"""Pure logic for the "Treat Catch" minigame: treats fall from the top and you click them before
they land. No Qt and no clock of its own (time is passed in), so it is fully unit-tested. The
window just renders `treats`, forwards clicks, and shows `score` / `time_left`.

Coordinates are normalised 0..1 (x left->right, y top->bottom) so the view maps them to its own
size. Spawns get faster and treats fall quicker as the round goes on.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

ROUND_S = 30.0
START_SPAWN_S = 0.9        # seconds between treats at the start...
MIN_SPAWN_S = 0.35         # ...shrinking to this by the end
START_FALL = 0.22          # fall speed (fraction of the height per second) at the start...
MAX_FALL = 0.55            # ...growing to this
CATCH_RADIUS = 0.09        # a click this close (normalised) to a treat catches it
STAR_CHANCE = 0.14         # a treat is a bonus star this often (else a plain treat)
STAR_POINTS = 3
TREAT_POINTS = 1
FALL_OFF = 1.08            # a treat below this y has fallen past the floor (missed)


@dataclass
class Treat:
    id: int
    x: float
    y: float
    vy: float
    kind: str      # "fish" | "cookie" | "star"
    points: int


@dataclass
class CatchGame:
    rng: random.Random = field(default_factory=random.Random)
    running: bool = False
    score: int = 0
    caught: int = 0
    missed: int = 0
    time_left: float = ROUND_S
    treats: list[Treat] = field(default_factory=list)
    _start: float = 0.0
    _next_spawn: float = 0.0
    _seq: int = 0

    def start(self, now: float) -> None:
        self.running = True
        self.score = self.caught = self.missed = 0
        self.time_left = ROUND_S
        self.treats = []
        self._start = now
        self._next_spawn = now          # first treat right away
        self._seq = 0

    def update(self, now: float, dt: float) -> list[str]:
        """Advance treats and the clock; returns ["end"] on the tick the round finishes."""
        if not self.running:
            return []
        t = now - self._start
        self.time_left = max(0.0, ROUND_S - t)
        for tr in self.treats:
            tr.y += tr.vy * dt
        fell = [tr for tr in self.treats if tr.y > FALL_OFF]
        self.missed += len(fell)
        if fell:
            self.treats = [tr for tr in self.treats if tr.y <= FALL_OFF]
        progress = min(1.0, t / ROUND_S)
        if now >= self._next_spawn:
            self._next_spawn = now + START_SPAWN_S + (MIN_SPAWN_S - START_SPAWN_S) * progress
            self._spawn(progress)
        if t >= ROUND_S:
            self.running = False
            return ["end"]
        return []

    def _spawn(self, progress: float) -> None:
        self._seq += 1
        if self.rng.random() < STAR_CHANCE:
            kind, points = "star", STAR_POINTS
        else:
            kind, points = self.rng.choice(("fish", "cookie")), TREAT_POINTS
        vy = (START_FALL + (MAX_FALL - START_FALL) * progress) * self.rng.uniform(0.9, 1.1)
        self.treats.append(Treat(self._seq, self.rng.uniform(0.08, 0.92), 0.0, vy, kind, points))

    def click(self, nx: float, ny: float) -> Treat | None:
        """Catch the treat nearest to (nx, ny) within CATCH_RADIUS, scoring it; else None."""
        if not self.running:
            return None
        best, best_d2 = None, CATCH_RADIUS ** 2
        for tr in self.treats:
            d2 = (tr.x - nx) ** 2 + (tr.y - ny) ** 2
            if d2 <= best_d2:
                best, best_d2 = tr, d2
        if best is not None:
            self.treats.remove(best)
            self.score += best.points
            self.caught += 1
        return best
