"""The pet's behaviour state machine. Pure Python (no Qt) so it can be unit-tested deterministically.

Priorities (highest first):
    ghost > drag > fall > debug > startled > celebrate (hop) > user_sleep > friend_visit
    > eat > drowsy > tired > play
    > watching > typing > music/dance > curious/look > sad > coffee break > bored
    > idle activities (reading/coffee) > walk/idle
- debug: an animation forced from the hidden debug menu (timed).
- startled (one-shot): the cursor whizzed past or you clicked right next to the pet.
- celebrate: mid-hop.
- user_sleep: asleep (put to bed or collapsed), or napping while you're away.
- ghost: "Pet can die" mode and the pet died of neglect: he only floats around as a ghost.
  Nothing else reaches him (sleep, cursor, surprises); he can't be dragged.
- friend_visit: the pet's friend is visiting: the pet waits, then waves (`greet`).
- eat (one-shot). tired: low energy, a hot CPU or a low battery.
- drowsy: energy below half and nobody's interacted with the pet for a while -> he trudges to
  the nearest screen corner and sleeps there (the app then recovers energy; a poke/feed wakes him).
- play: chase the cursor.  watching: a full-screen video is playing (with popcorn).
- typing: you're typing steadily -> the pet sits and types along, tapping at your pace.
- music: audio is playing -> headphones; when happy, sometimes `dance`. Dance is also
  triggered on its own (timer done, once-a-day surprise).
- curious/look: the cursor is near -> look at it; lingering -> `curious`.
- sad: unhappy or lonely -> `sad` instead of idling, walks less and slower, no joy hops.
- coffee break: you've been at it for 90 minutes -> `coffee` (timed).
- bored: no input from you for a couple of minutes.
- scratch (one-shot, within bored): bored for two loops -> stands up and claws at the screen,
  then walks off pleased (the window leaves scratch marks behind). Cooldown 30 minutes.
- idle activities: now and then the pet reads or sips coffee for a while.
- wander (idle <-> walk).

Mood effects while wandering: hungry -> slower walk; happy -> more celebrate hops.
At night the pet is sleepier: tired sooner, slower, and idles longer.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from enum import IntEnum

from .play import RUN_SPEED_FACTOR, ToyPlay, YarnPlay


class Priority(IntEnum):
    """Lower value = higher priority."""
    GHOST = 0
    DRAG = 1
    FALL = 2
    DEBUG = 3
    STARTLED = 4
    CELEBRATE = 5
    USER_SLEEP = 6
    FRIEND_VISIT = 7
    EAT = 8
    TIRED = 9
    PLAY = 10
    WATCHING = 11
    TYPING = 12
    MUSIC = 13
    CURIOUS = 14
    SAD = 15
    COFFEE = 16
    BORED = 17
    ACTIVITY = 18
    WANDER = 19


LEFT = -1
RIGHT = 1

IDLE_SECONDS = (2.0, 6.0)
LONG_IDLE_SECONDS = (10.0, 20.0)
LONG_IDLE_CHANCE = 0.15
WALK_SECONDS = (2.0, 8.0)
SETTLE_SECONDS = (1.0, 2.5)    # idle after landing / being put down

TIRED_BELOW = 25.0
HUNGRY_BELOW = 25.0
HAPPY_ABOVE = 75.0
HUNGRY_SPEED_FACTOR = 0.6
NIGHT_TIRED_BELOW = 40.0
NIGHT_SPEED_FACTOR = 0.75
NIGHT_LONG_IDLE_CHANCE = 0.4
HOP_CHANCE = 0.05              # chance to hop for joy when an idle spell ends
HAPPY_HOP_CHANCE = 0.35

PLAY_SECONDS = 8.0
PLAY_SPEED_FACTOR = 2.2
PLAY_CATCH_PX = 24.0           # cursor this close (horizontally) counts as caught
PLAY_HOP_COOLDOWN = 0.9

SAD_SPEED_FACTOR = 0.6
SAD_LONG_IDLE_CHANCE = 0.5     # sad: long mopes are more likely...
SAD_WALK_SECONDS = (1.5, 4.0)  # ...and walks are shorter

DROWSY_SPEED_FACTOR = 0.55     # a slow, sleepy trudge toward the corner

GHOST_SPEED_FACTOR = 0.5

MUSIC_DANCE_EVERY_S = 30.0     # while music plays and the pet is happy, roll for a dance this often
MUSIC_DANCE_CHANCE = 0.25
DANCE_SECONDS = 10.0
SCRATCH_AFTER_BORED_S = 8.0     # bored for two loops of `bored` (4 s each) -> scratch
SCRATCH_SECONDS = 2.9           # the 2.6 s one-shot plus a beat on its last frame (marks hand-off)
SCRATCH_COOLDOWN_S = 30 * 60.0
WALK_AWAY_SECONDS = 2.5         # after scratching: strut off the other way

READING_CHANCE = 0.015         # chance an idle spell turns into reading...
READING_SECONDS = (20.0, 60.0)
COFFEE_CHANCE = 0.01           # ...or into a coffee
COFFEE_SECONDS = (15.0, 40.0)



@dataclass(frozen=True)
class BrainInputs:
    at_left_edge: bool = False
    at_right_edge: bool = False
    dragging: bool = False      # held by the mouse
    airborne: bool = False      # falling / thrown
    hopping: bool = False       # airborne because of a hop
    asleep: bool = False        # needs.asleep (put to bed, or collapsed from exhaustion)
    energy: float = 80.0
    hunger: float = 80.0        # 100 = full
    happiness: float = 80.0
    x: float = 0.0              # the pet's feet x (for play)
    cursor_x: float | None = None   # the chase target's x (the cursor, or a toy)
    toy: str = ""                   # "" plain chase | "laser" (stalk/pounce) | "yarn" (run/bat)
    toy_far_screen: bool = False    # the toy is on a different monitor: run across, don't pounce yet
    corner: int = 0                 # LEFT / RIGHT: direction to the nearest screen corner (drowsy)
    # system awareness
    napping: bool = False       # you've been away for a while
    sweaty: bool = False        # CPU has been very busy
    low_battery: bool = False
    night: bool = False
    typing: bool = False        # you're typing steadily
    typing_speed: float = 1.0   # playback speed for `typing` (follows your typing rate)
    sad: bool = False           # unhappy, or lonely for a long time
    drowsy: bool = False        # low energy and left alone: trudge to a corner and sleep
    # activities and surprises
    ghost: bool = False            # died of neglect ("Pet can die" mode)
    friend_visit: str = ""         # "" | "wait" (the friend is walking over) | "greet" (both wave)
    watching: bool = False         # a full-screen video is playing (watch with me)
    music: bool = False            # audio has been playing for a while
    cursor_near: bool = False      # the cursor is close: look at it
    cursor_linger: bool = False    # ...and has stayed close: curious
    bored: bool = False            # no input from you for a while


@dataclass(frozen=True)
class BrainOutput:
    anim: str          # animation name from sheet.json
    direction: int     # LEFT (-1) or RIGHT (+1): facing / walking direction
    speed: float       # logical px per second along `direction` (0 when standing)
    priority: Priority = Priority.WANDER
    hop: bool = False  # one-shot request: jump now (if standing)
    anim_speed: float = 1.0   # animation playback rate (typing follows your pace)
    pounced: bool = False     # a laser pounce just landed (app applies the energy cost)
    caught: bool = False      # ...and it scored a catch (app shows a heart, adds happiness)
    swatted: bool = False     # a yarn swat just connected (app tires the pet, adds happiness)
    carrying: bool = False    # ...as a hug (the ball stays put); else knock it away `direction`


class Brain:
    def __init__(self, walk_speed: float, rng: random.Random | None = None) -> None:
        self.walk_speed = walk_speed
        self._rng = rng or random.Random()
        self._state = "idle"
        self._until: float | None = None
        self._direction = RIGHT
        self._last_priority = Priority.WANDER
        self._eat_until = -1e18
        self._play_until = -1e18
        self._next_play_hop = -1e18
        self._toy_play = ToyPlay()
        self._yarn_play = YarnPlay(self._rng)
        self._startled_until = -1e18
        self._dance_until = -1e18
        self._next_dance_roll = -1e18
        self._coffee_break_until = -1e18
        self._debug: tuple[str, float] | None = None   # (animation, until)
        self._activity = ""                            # reading / coffee while state == "activity"
        self.act_reading = True                        # random idle activities allowed (settings)
        self.act_coffee = True
        self.act_scratch = True
        self._bored_since: float | None = None
        self._scratch_until = -1e18
        self._next_scratch = -1e18
        self._walk_away_until = -1e18
        self._drowsing = False                         # asleep in a corner (low energy, left alone)

    @property
    def state(self) -> str:
        return self._state

    @property
    def direction(self) -> int:
        return self._direction

    @property
    def playing(self) -> bool:
        return self._play_until > -1e17

    # -- one-shot actions -----------------------------------------------------------------
    def start_eat(self, now: float, duration_s: float) -> None:
        self._eat_until = now + duration_s

    def start_play(self, now: float, duration_s: float = PLAY_SECONDS) -> None:
        self._play_until = now + duration_s
        self._next_play_hop = now
        self._toy_play.reset()
        self._yarn_play.reset()

    def extend_play(self, now: float, duration_s: float) -> None:
        """Keep a running play session alive (e.g. the yarn ball was just touched) without
        resetting the play state machines. No-op if not currently playing."""
        if self.playing:
            self._play_until = now + duration_s

    def stop_play(self) -> None:
        self._play_until = -1e18

    def start_startled(self, now: float, duration_s: float) -> None:
        self._startled_until = now + duration_s

    def start_dance(self, now: float, duration_s: float = DANCE_SECONDS) -> None:
        self._dance_until = now + duration_s

    def start_coffee_break(self, now: float, duration_s: float) -> None:
        self._coffee_break_until = now + duration_s

    def start_scratch(self, now: float) -> None:
        self._scratch_until = now + SCRATCH_SECONDS
        self._next_scratch = now + SCRATCH_COOLDOWN_S

    @property
    def scratching(self) -> bool:
        return self._scratch_until > -1e17

    @property
    def drowsing(self) -> bool:
        """The pet has reached a corner and is sleeping there (the app puts needs to sleep)."""
        return self._drowsing

    def force(self, anim: str, now: float, duration_s: float) -> None:
        """Debug menu: show `anim` for a while (below drag/fall only)."""
        self._debug = (anim, now + duration_s)

    # -- decision -------------------------------------------------------------------------
    def update(self, inputs: BrainInputs, now: float) -> BrainOutput:
        out = self._decide(inputs, now)
        self._last_priority = out.priority
        # One-shots that something more important interrupted are dropped, not resumed later:
        # a resumed scratch would be cut short (no marks) or end in a pointless walk-away.
        if self.scratching and out.anim != "scratch":
            self._scratch_until = -1e18
        if self._walk_away_until > -1e17 and not (out.anim == "walk"
                                                  and out.priority == Priority.BORED):
            self._walk_away_until = -1e18
        # "bored for a while" counts only time actually spent showing `bored`
        if out.anim != "bored":
            self._bored_since = None
        return out

    def _decide(self, i: BrainInputs, now: float) -> BrainOutput:
        self._drowsing = False
        if i.ghost:     # dead: nothing else matters, he just floats about
            self.stop_play()
            self._startled_until = self._dance_until = self._coffee_break_until = -1e18
            self._scratch_until = self._walk_away_until = -1e18
            self._debug = None
            return self._wander(i, now, Priority.GHOST, idle_anim="ghost", walk_anim="ghost",
                                speed_factor=GHOST_SPEED_FACTOR, extras=False)
        if i.dragging:
            return self._out("drag", Priority.DRAG)
        if i.airborne:
            if i.hopping:
                return self._out("celebrate", Priority.CELEBRATE)
            return self._out("fall", Priority.FALL)
        if self._debug is not None:
            if now < self._debug[1]:
                return self._out(self._debug[0], Priority.DEBUG)
            self._debug = None
        if now < self._startled_until:
            return self._out("startled", Priority.STARTLED)
        if i.asleep or i.napping:
            self.stop_play()
            return self._out("sleep", Priority.USER_SLEEP)
        if i.friend_visit:
            return self._out("greet" if i.friend_visit == "greet" else "idle", Priority.FRIEND_VISIT)
        if now < self._eat_until:      # eating shows even when he's tired
            return self._out("eat", Priority.EAT)
        if i.drowsy:                   # low energy + left alone: go curl up in a corner
            return self._drowse(i, now)
        tired_below = NIGHT_TIRED_BELOW if i.night else TIRED_BELOW
        if i.energy < tired_below or i.sweaty or i.low_battery:
            self.stop_play()
            return self._out("tired", Priority.TIRED)
        if now < self._play_until:
            return self._play(i, now)
        self._play_until = -1e18
        if self.scratching:
            if now < self._scratch_until:
                return self._out("scratch", Priority.BORED)
            self._scratch_until = -1e18
            self._direction = -self._direction     # done: walk off the other way, pleased
            self._walk_away_until = now + WALK_AWAY_SECONDS
        if now < self._walk_away_until:
            blocked = (self._direction == LEFT and i.at_left_edge) or \
                      (self._direction == RIGHT and i.at_right_edge)
            if not blocked:
                return self._out("walk", Priority.BORED, speed=self.walk_speed)
            self._walk_away_until = -1e18
        if i.watching:
            return self._out("watching", Priority.WATCHING)
        if i.typing:
            return self._out("typing", Priority.TYPING, anim_speed=i.typing_speed)
        if now < self._dance_until:
            return self._out("dance", Priority.MUSIC)
        if i.music:
            if i.happiness > HAPPY_ABOVE and now >= self._next_dance_roll:
                self._next_dance_roll = now + MUSIC_DANCE_EVERY_S
                if self._rng.random() < MUSIC_DANCE_CHANCE:
                    self.start_dance(now)
                    return self._out("dance", Priority.MUSIC)
            return self._out("music", Priority.MUSIC)
        if i.cursor_linger:
            return self._out("curious", Priority.CURIOUS)
        if i.cursor_near:
            return self._out("look", Priority.CURIOUS)
        if i.sad:
            return self._wander(i, now, Priority.SAD, idle_anim="sad", extras=False)
        if now < self._coffee_break_until:
            return self._out("coffee", Priority.COFFEE)
        if i.bored:
            if self._bored_since is None:
                self._bored_since = now
            if (self.act_scratch and now >= self._next_scratch
                    and now - self._bored_since >= SCRATCH_AFTER_BORED_S):
                self.start_scratch(now)
                return self._out("scratch", Priority.BORED)
            return self._out("bored", Priority.BORED)
        return self._wander(i, now, Priority.WANDER)

    def _out(self, anim: str, prio: Priority, speed: float = 0.0, hop: bool = False,
             anim_speed: float = 1.0, pounced: bool = False, caught: bool = False,
             swatted: bool = False, carrying: bool = False) -> BrainOutput:
        return BrainOutput(anim, self._direction, speed, prio, hop, anim_speed,
                           pounced, caught, swatted, carrying)

    def _drowse(self, i: BrainInputs, now: float) -> BrainOutput:
        """Trudge to the nearest screen corner and sleep there. Once arrived, `drowsing` is set
        so the app puts the pet properly to sleep (energy recovers; a poke or feed wakes him)."""
        self.stop_play()
        corner = i.corner if i.corner in (LEFT, RIGHT) else self._direction
        self._direction = corner
        at_corner = ((corner == LEFT and i.at_left_edge)
                     or (corner == RIGHT and i.at_right_edge))
        if at_corner:
            self._drowsing = True
            return self._out("sleep", Priority.USER_SLEEP)
        return self._out("walk", Priority.USER_SLEEP, speed=self.walk_speed * DROWSY_SPEED_FACTOR)

    def _play(self, i: BrainInputs, now: float) -> BrainOutput:
        if i.cursor_x is None:
            return self._out("idle", Priority.PLAY)
        dx = i.cursor_x - i.x
        if i.toy == "laser":
            return self._play_laser(i, dx, now)
        if i.toy == "yarn":
            return self._play_yarn(i, dx, now)
        if abs(dx) <= PLAY_CATCH_PX:
            hop = now >= self._next_play_hop
            if hop:
                self._next_play_hop = now + PLAY_HOP_COOLDOWN
            return self._out("celebrate", Priority.PLAY, hop=hop)
        self._direction = RIGHT if dx > 0 else LEFT
        if (self._direction == LEFT and i.at_left_edge) or (self._direction == RIGHT and i.at_right_edge):
            return self._out("waiting", Priority.PLAY)   # can't reach: wave at the cursor
        return self._out("walk", Priority.PLAY, speed=self.walk_speed * PLAY_SPEED_FACTOR)

    def _play_laser(self, i: BrainInputs, dx: float, now: float) -> BrainOutput:
        """Chase / stalk / pounce at the laser dot. `ToyPlay` decides; we move the pet."""
        if dx:
            self._direction = RIGHT if dx > 0 else LEFT
        at_edge = ((self._direction == LEFT and i.at_left_edge)
                   or (self._direction == RIGHT and i.at_right_edge))
        if i.toy_far_screen:
            # Dot is on another monitor: just run across the seam. Don't stalk/pounce (that would
            # look like leaping between screens); resume the crouch-and-pounce once on its screen.
            self._toy_play.reset()
            speed = 0.0 if at_edge else self.walk_speed * RUN_SPEED_FACTOR
            return self._out("run", Priority.PLAY, speed=speed)
        step = self._toy_play.step(dx, now)
        speed = 0.0 if at_edge else self.walk_speed * step.speed_factor
        return self._out(step.anim, Priority.PLAY, speed=speed,
                         pounced=step.pounced, caught=step.caught)

    def _play_yarn(self, i: BrainInputs, dx: float, now: float) -> BrainOutput:
        """Run to the yarn ball and swat it. `YarnPlay` decides; we move the pet."""
        step = self._yarn_play.step(dx, now)
        if dx:
            self._direction = RIGHT if dx > 0 else LEFT
        at_edge = ((self._direction == LEFT and i.at_left_edge)
                   or (self._direction == RIGHT and i.at_right_edge))
        speed = 0.0 if at_edge else self.walk_speed * step.speed_factor
        return self._out(step.anim, Priority.PLAY, speed=speed,
                         swatted=step.swatted, carrying=step.carrying)

    def _wander(self, i: BrainInputs, now: float, prio: Priority, idle_anim: str = "idle",
                walk_anim: str = "walk", speed_factor: float = 1.0,
                extras: bool = True) -> BrainOutput:
        """Idle <-> walk. `extras`: joy hops and idle activities (off when sad or a ghost)."""
        hop = False
        sad = prio == Priority.SAD
        if self._until is None:  # first tick: start idling
            self._enter_idle(now, night=i.night, sad=sad)
        elif self._last_priority in (Priority.DRAG, Priority.FALL, Priority.CELEBRATE,
                                     Priority.STARTLED):
            self._enter_idle(now, SETTLE_SECONDS)   # just landed / put down: settle first
        elif self._state == "activity" and not extras:
            self._enter_idle(now, night=i.night, sad=sad)

        if now >= self._until:  # type: ignore[operator]
            if self._state == "idle":
                chance = HAPPY_HOP_CHANCE if i.happiness > HAPPY_ABOVE else HOP_CHANCE
                roll = self._rng.random()
                if extras and roll < chance:
                    hop = True
                    self._enter_idle(now, IDLE_SECONDS)
                elif not (extras and self._start_activity(now)):
                    self._enter_walk(now, i, sad)
            else:
                self._enter_idle(now, night=i.night, sad=sad)

        if self._state == "activity":
            return self._out(self._activity, Priority.ACTIVITY)
        if self._state == "walk":
            # Turn around when pushing into an edge.
            if self._direction == LEFT and i.at_left_edge:
                self._direction = RIGHT
            elif self._direction == RIGHT and i.at_right_edge:
                self._direction = LEFT
            speed = self.walk_speed * (HUNGRY_SPEED_FACTOR if i.hunger < HUNGRY_BELOW else 1.0)
            if i.night:
                speed *= NIGHT_SPEED_FACTOR
            if sad:
                speed = min(speed, self.walk_speed * SAD_SPEED_FACTOR)
            return self._out(walk_anim, prio, speed=speed * speed_factor)
        return self._out(idle_anim, prio, hop=hop)

    def _start_activity(self, now: float) -> bool:
        """Maybe turn the end of an idle spell into reading or a coffee."""
        roll = self._rng.random()
        if self.act_reading and roll < READING_CHANCE:
            self._activity, seconds = "reading", READING_SECONDS
        elif self.act_coffee and roll < READING_CHANCE + COFFEE_CHANCE:
            self._activity, seconds = "coffee", COFFEE_SECONDS
        else:
            return False
        self._state = "activity"
        self._until = now + self._rng.uniform(*seconds)
        return True

    # -- transitions ---------------------------------------------------------------
    def _enter_idle(self, now: float, seconds: tuple[float, float] | None = None,
                    night: bool = False, sad: bool = False) -> None:
        self._state = "idle"
        if seconds is None:
            chance = max(NIGHT_LONG_IDLE_CHANCE if night else LONG_IDLE_CHANCE,
                         SAD_LONG_IDLE_CHANCE if sad else 0.0)
            seconds = LONG_IDLE_SECONDS if self._rng.random() < chance else IDLE_SECONDS
        lo, hi = seconds
        self._until = now + self._rng.uniform(lo, hi)

    def _enter_walk(self, now: float, inputs: BrainInputs, sad: bool = False) -> None:
        self._state = "walk"
        if inputs.at_left_edge:
            self._direction = RIGHT
        elif inputs.at_right_edge:
            self._direction = LEFT
        else:
            self._direction = self._rng.choice((LEFT, RIGHT))
        self._until = now + self._rng.uniform(*(SAD_WALK_SECONDS if sad else WALK_SECONDS))
