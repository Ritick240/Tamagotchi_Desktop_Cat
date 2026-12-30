import random

import pytest

from byte_pet.brain import (IDLE_SECONDS, LEFT, LONG_IDLE_SECONDS, RIGHT, WALK_SECONDS, Brain,
                            BrainInputs, Priority)

NO_EDGE = BrainInputs(happiness=50)   # neutral mood


def run(brain: Brain, seconds: float, step: float = 0.25, inputs: BrainInputs = NO_EDGE):
    t = 0.0
    out = []
    while t <= seconds:
        out.append((t, brain.update(inputs, t)))
        t += step
    return out


def test_starts_idle():
    b = Brain(40, random.Random(1))
    o = b.update(NO_EDGE, 0.0)
    assert o.anim == "idle" and o.speed == 0 and o.priority == Priority.WANDER


def test_only_idle_or_walk_and_alternates_within_bounds(monkeypatch):
    monkeypatch.setattr("byte_pet.brain.HOP_CHANCE", 0.0)
    monkeypatch.setattr("byte_pet.brain.READING_CHANCE", 0.0)
    monkeypatch.setattr("byte_pet.brain.COFFEE_CHANCE", 0.0)
    for seed in range(20):
        b = Brain(40, random.Random(seed))
        trace = run(b, 300)
        assert {o.anim for _, o in trace} <= {"idle", "walk"}
        assert any(o.anim == "walk" for _, o in trace)
        # measure segment lengths
        segs = []
        start, cur = 0.0, trace[0][1].anim
        for t, o in trace:
            if o.anim != cur:
                segs.append((cur, t - start))
                start, cur = t, o.anim
        for anim, length in segs:
            lo, hi = (WALK_SECONDS if anim == "walk"
                      else (IDLE_SECONDS[0], LONG_IDLE_SECONDS[1]))
            assert lo - 0.25 <= length <= hi + 0.25, (seed, anim, length)


def test_walk_output_has_speed():
    b = Brain(55, random.Random(3))
    walks = [o for _, o in run(b, 120) if o.anim == "walk"]
    assert walks and all(o.speed == 55 and o.direction in (LEFT, RIGHT) for o in walks)


def _brain_walking(direction: int) -> tuple[Brain, float]:
    for seed in range(200):
        b = Brain(40, random.Random(seed))
        t = 0.0
        while t < 60:
            o = b.update(NO_EDGE, t)
            if o.anim == "walk" and o.direction == direction:
                return b, t
            t += 0.25
    raise AssertionError("never walked")


def test_turns_around_at_right_edge():
    b, t = _brain_walking(RIGHT)
    o = b.update(BrainInputs(at_right_edge=True), t + 0.01)
    assert o.anim == "walk" and o.direction == LEFT


def test_turns_around_at_left_edge():
    b, t = _brain_walking(LEFT)
    o = b.update(BrainInputs(at_left_edge=True), t + 0.01)
    assert o.anim == "walk" and o.direction == RIGHT


def test_edge_in_other_direction_does_not_flip():
    b, t = _brain_walking(RIGHT)
    o = b.update(BrainInputs(at_left_edge=True), t + 0.01)
    assert o.direction == RIGHT


def test_starting_walk_at_edge_walks_away(monkeypatch):
    monkeypatch.setattr("byte_pet.brain.HOP_CHANCE", 0.0)
    for seed in range(30):
        b = Brain(40, random.Random(seed))
        b.update(BrainInputs(at_right_edge=True, happiness=50), 0.0)
        o = b.update(BrainInputs(at_right_edge=True, happiness=50), 100.0)  # idle certainly expired
        assert o.anim == "walk" and o.direction == LEFT


def test_drag_beats_everything():
    b = Brain(40, random.Random(1))
    o = b.update(BrainInputs(dragging=True, airborne=True, at_left_edge=True), 0.0)
    assert o.anim == "drag" and o.priority == Priority.DRAG and o.speed == 0


def test_airborne_falls_or_hops():
    b = Brain(40, random.Random(1))
    assert b.update(BrainInputs(airborne=True), 0.0).anim == "fall"
    o = b.update(BrainInputs(airborne=True, hopping=True), 0.1)
    assert o.anim == "celebrate" and o.priority == Priority.CELEBRATE


def test_settles_idle_after_landing():
    from byte_pet.brain import SETTLE_SECONDS
    b, t = _brain_walking(RIGHT)
    b.update(BrainInputs(airborne=True), t + 0.1)
    o = b.update(NO_EDGE, t + 0.2)
    assert o.anim == "idle"
    o = b.update(NO_EDGE, t + 0.2 + SETTLE_SECONDS[0] - 0.05)
    assert o.anim == "idle"
    o = b.update(NO_EDGE, t + 0.2 + SETTLE_SECONDS[1] + 0.05)
    assert o.anim == "walk"


def test_priority_order_matches_design():
    order = [p.name for p in sorted(Priority)]
    assert order == ["GHOST", "DRAG", "FALL", "DEBUG", "STARTLED", "CELEBRATE", "USER_SLEEP",
                     "FRIEND_VISIT", "EAT", "TIRED", "PLAY", "WATCHING", "TYPING",
                     "MUSIC", "CURIOUS", "SAD", "COFFEE", "BORED", "ACTIVITY", "WANDER"]


# -- Phase 3: needs and actions --------------------------------------------------------------
def test_asleep_beats_tired_and_eat():
    b = Brain(40, random.Random(1))
    b.start_eat(0.0, 2.0)
    o = b.update(BrainInputs(asleep=True, energy=3), 0.5)
    assert o.anim == "sleep" and o.priority == Priority.USER_SLEEP and o.speed == 0


def test_tired_when_low_energy():
    b = Brain(40, random.Random(1))
    o = b.update(BrainInputs(energy=20), 0.0)
    assert o.anim == "tired" and o.priority == Priority.TIRED and o.speed == 0


def test_eat_is_one_shot():
    b = Brain(40, random.Random(1))
    b.start_eat(10.0, 2.0)
    assert b.update(NO_EDGE, 10.5).anim == "eat"
    assert b.update(NO_EDGE, 12.1).anim in ("idle", "walk")


def test_drag_interrupts_sleep():
    b = Brain(40, random.Random(1))
    assert b.update(BrainInputs(asleep=True, dragging=True), 0.0).anim == "drag"


def test_hungry_walks_slower():
    b, t = _brain_walking(RIGHT)
    o = b.update(BrainInputs(hunger=10, happiness=50), t + 0.01)
    assert o.anim == "walk" and o.speed == pytest.approx(40 * 0.6)


def _count_hops(happiness: float) -> int:
    hops = 0
    for seed in range(40):
        b = Brain(40, random.Random(seed))
        t = 0.0
        while t < 120:
            hops += b.update(BrainInputs(happiness=happiness), t).hop
            t += 0.25
    return hops


def test_happy_hops_more():
    assert _count_hops(90) > 2 * _count_hops(50)


def test_play_chases_cursor_then_hops_when_caught():
    b = Brain(40, random.Random(1))
    b.start_play(0.0, 8.0)
    o = b.update(BrainInputs(x=100, cursor_x=500), 0.1)
    assert o.anim == "walk" and o.direction == RIGHT and o.speed > 40 and o.priority == Priority.PLAY
    o = b.update(BrainInputs(x=500, cursor_x=100), 0.2)
    assert o.direction == LEFT
    o = b.update(BrainInputs(x=110, cursor_x=100), 0.3)
    assert o.anim == "celebrate" and o.hop
    o = b.update(BrainInputs(x=110, cursor_x=100), 0.4)
    assert not o.hop                                   # cooldown
    o = b.update(BrainInputs(x=110, cursor_x=900, at_right_edge=True), 0.5)
    assert o.anim == "waiting"                         # can't reach: waves
    o = b.update(NO_EDGE, 8.5)
    assert o.priority == Priority.WANDER and not b.playing


def test_tired_stops_play():
    b = Brain(40, random.Random(1))
    b.start_play(0.0)
    assert b.update(BrainInputs(energy=10, x=0, cursor_x=500), 0.1).anim == "tired"
    assert not b.playing


# -- Phase 5: system awareness --------------------------------------------------------------
def test_napping_while_away_sleeps():
    b = Brain(40, random.Random(1))
    o = b.update(BrainInputs(happiness=50, napping=True), 0.0)
    assert o.anim == "sleep" and o.priority == Priority.USER_SLEEP


@pytest.mark.parametrize("field", ["sweaty", "low_battery"])
def test_hot_cpu_or_low_battery_makes_him_tired(field):
    b = Brain(40, random.Random(1))
    o = b.update(BrainInputs(happiness=50, energy=90, **{field: True}), 0.0)
    assert o.anim == "tired" and o.priority == Priority.TIRED


def test_sleepier_at_night():
    day = Brain(40, random.Random(1)).update(BrainInputs(happiness=50, energy=35), 0.0)
    night = Brain(40, random.Random(1)).update(BrainInputs(happiness=50, energy=35, night=True), 0.0)
    assert day.anim != "tired" and night.anim == "tired"


def test_night_walks_slower_and_idles_longer(monkeypatch):
    monkeypatch.setattr("byte_pet.brain.HOP_CHANCE", 0.0)

    def stats(night):
        speeds, idle_time = set(), 0.0
        for seed in range(30):
            trace = run(Brain(40, random.Random(seed)), 300,
                        inputs=BrainInputs(happiness=50, night=night))
            speeds |= {o.speed for _, o in trace if o.anim == "walk"}
            idle_time += sum(0.25 for _, o in trace if o.anim == "idle")
        return speeds, idle_time

    day_speeds, day_idle = stats(False)
    night_speeds, night_idle = stats(True)
    assert day_speeds == {40} and night_speeds == {30}
    assert night_idle > day_idle


def test_feeding_a_tired_byte_shows_him_eating():
    b = Brain(40, random.Random(1))
    tired = BrainInputs(energy=10)
    assert b.update(tired, 0.0).anim == "tired"
    b.start_eat(1.0, 2.0)
    o = b.update(tired, 1.5)
    assert o.anim == "eat" and o.priority == Priority.EAT
    assert b.update(tired, 3.1).anim == "tired"          # back to tired when the meal ends
    assert b.update(BrainInputs(energy=90, sweaty=True), 3.2).anim == "tired"


def test_sleep_still_beats_eating():
    b = Brain(40, random.Random(1))
    b.start_eat(0.0, 2.0)
    assert b.update(BrainInputs(napping=True), 0.6).anim == "sleep"


# -- typing mimic and sad ------------------------------------------------------------------
def test_typing_sits_and_types_at_your_pace():
    b = Brain(40, random.Random(1))
    o = b.update(BrainInputs(happiness=50, typing=True, typing_speed=1.3), 0.0)
    assert o.anim == "typing" and o.speed == 0 and o.anim_speed == 1.3
    assert o.priority == Priority.TYPING


def test_typing_priority():
    b = Brain(40, random.Random(1))
    assert b.update(BrainInputs(typing=True, energy=10), 0.0).anim == "tired"
    b.start_eat(0.2, 2.0)
    assert b.update(BrainInputs(typing=True), 0.3).anim == "eat"
    assert b.update(BrainInputs(typing=True, sad=True, happiness=10), 3.0).anim == "typing"
    b.start_play(3.1)
    assert b.update(BrainInputs(typing=True, x=0, cursor_x=500.0), 3.2).priority == Priority.PLAY


def test_sad_replaces_idle_walks_less_and_slower(monkeypatch):
    monkeypatch.setattr("byte_pet.brain.HOP_CHANCE", 0.0)
    monkeypatch.setattr("byte_pet.brain.READING_CHANCE", 0.0)
    monkeypatch.setattr("byte_pet.brain.COFFEE_CHANCE", 0.0)
    sad, happy = BrainInputs(happiness=20, sad=True), BrainInputs(happiness=50)

    def stats(inputs):
        anims, speeds, walk_time = set(), set(), 0.0
        for seed in range(30):
            trace = run(Brain(40, random.Random(seed)), 300, inputs=inputs)
            anims |= {o.anim for _, o in trace}
            speeds |= {o.speed for _, o in trace if o.anim == "walk"}
            walk_time += sum(0.25 for _, o in trace if o.anim == "walk")
        return anims, speeds, walk_time

    s_anims, s_speeds, s_walk = stats(sad)
    h_anims, h_speeds, h_walk = stats(happy)
    assert s_anims == {"sad", "walk"} and "sad" not in h_anims
    assert s_speeds == {24.0} and h_speeds == {40.0}
    assert s_walk < h_walk / 2


def test_sad_never_hops_for_joy(monkeypatch):
    monkeypatch.setattr("byte_pet.brain.HOP_CHANCE", 1.0)
    trace = run(Brain(40, random.Random(3)), 200, inputs=BrainInputs(happiness=20, sad=True))
    assert not any(o.hop for _, o in trace)
    assert all(o.priority == Priority.SAD for _, o in trace)



# -- new expressions -------------------------------------------------------------------------
LADDER = [  # (inputs that switch a state on, expected animation), highest priority first
    (dict(ghost=True), "ghost"),
    (dict(napping=True), "sleep"),
    (dict(friend_visit="greet"), "greet"),
    (dict(energy=10), "tired"),
    (dict(watching=True), "watching"),
    (dict(typing=True), "typing"),
    (dict(music=True), "music"),
    (dict(cursor_near=True, cursor_linger=True), "curious"),
    (dict(cursor_near=True), "look"),
    (dict(sad=True), "sad"),
    (dict(bored=True), "bored"),
]


@pytest.mark.parametrize("level", range(len(LADDER)))
def test_each_state_beats_everything_below_it(level):
    """Switch on this state and every lower one: this state's animation must win."""
    merged = dict(happiness=50)
    for fields, _ in LADDER[level:]:
        merged.update(fields)
    b = Brain(40, random.Random(1))
    b.act_reading = b.act_coffee = False
    o = b.update(BrainInputs(**merged), 0.0)
    assert o.anim == LADDER[level][1]


def test_startled_is_a_one_shot_above_sleep():
    b = Brain(40, random.Random(1))
    b.start_startled(0.0, 0.8)
    assert b.update(BrainInputs(napping=True), 0.5).anim == "startled"
    assert b.update(BrainInputs(napping=True), 0.9).anim == "sleep"
    assert b.update(BrainInputs(dragging=True), 0.1).anim == "drag"


def test_debug_force_shows_any_animation_for_a_while():
    b = Brain(40, random.Random(1))
    b.force("ghost", 0.0, 3.0)
    assert b.update(BrainInputs(typing=True), 1.0).anim == "ghost"
    assert b.update(BrainInputs(typing=True), 3.1).anim == "typing"


def test_dance_and_coffee_break_are_timed():
    b = Brain(40, random.Random(1))
    b.start_dance(0.0, 5.0)
    assert b.update(BrainInputs(happiness=50), 1.0).anim == "dance"
    assert b.update(BrainInputs(happiness=50, typing=True), 1.1).anim == "typing"   # typing wins
    b.start_coffee_break(10.0, 20.0)
    assert b.update(BrainInputs(happiness=50), 11.0).anim == "coffee"
    assert b.update(BrainInputs(happiness=50, bored=True), 12.0).anim == "coffee"
    assert b.update(BrainInputs(happiness=50, sad=True), 13.0).anim == "sad"


def test_happy_music_sometimes_turns_into_dancing(monkeypatch):
    monkeypatch.setattr("byte_pet.brain.MUSIC_DANCE_CHANCE", 1.0)
    b = Brain(40, random.Random(1))
    assert b.update(BrainInputs(music=True, happiness=50), 0.0).anim == "music"
    assert b.update(BrainInputs(music=True, happiness=90), 0.1).anim == "dance"
    monkeypatch.setattr("byte_pet.brain.MUSIC_DANCE_CHANCE", 0.0)
    b2 = Brain(40, random.Random(1))
    assert b2.update(BrainInputs(music=True, happiness=90), 0.0).anim == "music"


def test_idle_activities_read_or_sip_coffee(monkeypatch):
    monkeypatch.setattr("byte_pet.brain.HOP_CHANCE", 0.0)
    monkeypatch.setattr("byte_pet.brain.READING_CHANCE", 0.5)
    monkeypatch.setattr("byte_pet.brain.COFFEE_CHANCE", 0.5)
    seen, durations = set(), []
    for seed in range(20):
        b = Brain(40, random.Random(seed))
        trace = run(b, 400, inputs=BrainInputs(happiness=50))
        start = None
        for t, o in trace:
            if o.priority == Priority.ACTIVITY:
                seen.add(o.anim)
                start = t if start is None else start
            elif start is not None:
                durations.append((o.anim, t - start))
                start = None
    assert seen == {"reading", "coffee"}
    assert all(14.5 <= d <= 60.5 for _, d in durations)


def test_activities_can_be_turned_off(monkeypatch):
    monkeypatch.setattr("byte_pet.brain.READING_CHANCE", 1.0)
    b = Brain(40, random.Random(2))
    b.act_reading = b.act_coffee = False
    trace = run(b, 300, inputs=BrainInputs(happiness=50))
    assert {o.anim for _, o in trace} <= {"idle", "walk"}


def test_ghost_floats_slowly_and_never_hops(monkeypatch):
    monkeypatch.setattr("byte_pet.brain.HOP_CHANCE", 1.0)
    trace = run(Brain(40, random.Random(4)), 300, inputs=BrainInputs(ghost=True))
    assert {o.anim for _, o in trace} == {"ghost"}
    assert {o.speed for _, o in trace} <= {0.0, 20.0} and any(o.speed for _, o in trace)
    assert not any(o.hop for _, o in trace)


def test_friend_visit_waits_then_greets():
    b = Brain(40, random.Random(1))
    assert b.update(BrainInputs(friend_visit="wait"), 0.0).anim == "idle"
    o = b.update(BrainInputs(friend_visit="greet"), 0.5)
    assert o.anim == "greet" and o.speed == 0 and o.priority == Priority.FRIEND_VISIT


def test_a_ghost_ignores_everything_else():
    b = Brain(40, random.Random(1))
    b.start_startled(0.0, 1.0)
    b.start_dance(0.0, 10.0)
    b.start_play(0.0)
    b.force("celebrate", 0.0, 5.0)
    o = b.update(BrainInputs(ghost=True, dragging=True, airborne=True,
                             asleep=True, napping=True, typing=True, music=True,
                             cursor_near=True, bored=True), 0.1)
    assert o.anim == "ghost" and o.priority == Priority.GHOST and not o.hop
    assert not b.playing


def test_scratch_after_staying_bored_then_walks_away():
    from byte_pet import brain as bm
    b = Brain(40.0, random.Random(1))
    bored = BrainInputs(bored=True)
    assert b.update(bored, 0.0).anim == "bored"
    assert b.update(bored, bm.SCRATCH_AFTER_BORED_S - 0.1).anim == "bored"
    t = bm.SCRATCH_AFTER_BORED_S
    assert b.update(bored, t).anim == "scratch"
    # keeps scratching (one-shot) even if you move the mouse meanwhile
    assert b.update(BrainInputs(), t + 1.0).anim == "scratch"
    facing = b.direction
    out = b.update(bored, t + bm.SCRATCH_SECONDS + 0.01)
    assert out.anim == "walk" and out.speed > 0 and out.direction == -facing
    later = t + bm.SCRATCH_SECONDS + bm.WALK_AWAY_SECONDS + 0.1
    assert b.update(bored, later).anim == "bored"
    # cooldown: no second scratch for 30 minutes
    assert b.update(bored, later + 60).anim == "bored"
    assert b.update(bored, t + bm.SCRATCH_COOLDOWN_S + 1).anim == "scratch"


def test_scratch_can_be_turned_off_and_is_cancelled_by_drag():
    from byte_pet import brain as bm
    b = Brain(40.0, random.Random(1))
    b.act_scratch = False
    bored = BrainInputs(bored=True)
    b.update(bored, 0.0)
    assert b.update(bored, 100.0).anim == "bored"
    b2 = Brain(40.0, random.Random(1))
    b2.update(bored, 0.0)
    assert b2.update(bored, bm.SCRATCH_AFTER_BORED_S).anim == "scratch"
    assert b2.update(BrainInputs(dragging=True), 9.0).anim == "drag"
    assert b2.update(bored, 9.5).anim == "bored"          # dropped: no scratch resumes


def test_interrupted_scratch_is_dropped_not_resumed():
    """Review fix: an interruption cancels the scratch; no stray walk-away afterwards."""
    from byte_pet import brain as bm
    b = Brain(40.0, random.Random(1))
    bored = BrainInputs(bored=True)
    b.update(bored, 0.0)
    t = bm.SCRATCH_AFTER_BORED_S
    assert b.update(bored, t).anim == "scratch"
    assert b.update(BrainInputs(napping=True, bored=True), t + 1.0).anim == "sleep"
    assert not b.scratching
    # the deadline has long passed: no walk-away, just bored again (counting from zero)
    out = b.update(bored, t + 300.0)
    assert out.anim == "bored"
    # a short interruption (startled) also cancels it
    b2 = Brain(40.0, random.Random(1))
    b2.update(bored, 0.0)
    assert b2.update(bored, t).anim == "scratch"
    b2.start_startled(t + 0.5, 0.8)
    assert b2.update(bored, t + 0.6).anim == "startled"
    assert b2.update(bored, t + 1.5).anim == "bored"


def test_scratch_needs_bored_time_actually_spent_bored():
    """Review fix: bored time while showing something else (music) doesn't count."""
    from byte_pet import brain as bm
    b = Brain(40.0, random.Random(1))
    b.update(BrainInputs(bored=True, music=True, happiness=50), 0.0)
    assert b.update(BrainInputs(bored=True, music=True, happiness=50), 600.0).anim == "music"
    # music stops after 10 minutes: bored first, scratch only after two loops of it
    assert b.update(BrainInputs(bored=True), 600.5).anim == "bored"
    assert b.update(BrainInputs(bored=True), 600.5 + bm.SCRATCH_AFTER_BORED_S - 0.1).anim == "bored"
    assert b.update(BrainInputs(bored=True), 600.5 + bm.SCRATCH_AFTER_BORED_S).anim == "scratch"


def test_toy_play_chases_a_far_toy_then_pounces_at_a_near_one():
    from byte_pet.play import POUNCE_RANGE_PX
    b = Brain(40.0)
    b.start_play(0.0, duration_s=60.0)
    far = BrainInputs(toy="laser", x=0.0, cursor_x=POUNCE_RANGE_PX + 300, energy=80)
    out = b.update(far, 0.0)
    assert out.anim == "run" and out.speed > 0 and out.priority == Priority.PLAY
    near = BrainInputs(toy="laser", x=0.0, cursor_x=30.0, energy=80)
    landed = None
    t = 0.1
    while t < 20.0:
        out = b.update(near, t)
        if out.pounced:
            landed = out
            break
        t += 0.05
    assert landed is not None and landed.anim == "pounce"
    assert isinstance(landed.caught, bool)


def test_laser_on_another_screen_runs_across_instead_of_pouncing():
    # The dot is close in x but on a different monitor: the pet runs toward it and never pounces,
    # so it walks across the seam instead of leaping between screens.
    b = Brain(40.0)
    b.start_play(0.0, duration_s=60.0)
    near_but_far_screen = BrainInputs(toy="laser", toy_far_screen=True, x=0.0, cursor_x=30.0, energy=80)
    for t in range(0, 400):      # 20 s at 0.05 s steps: would have pounced long ago if allowed
        out = b.update(near_but_far_screen, t * 0.05)
        assert not out.pounced
        assert out.anim == "run"
    assert out.speed > 0


def test_a_plain_chase_is_unaffected_by_the_toy_machine():
    b = Brain(40.0)
    b.start_play(0.0)
    out = b.update(BrainInputs(x=0.0, cursor_x=5.0, energy=80), 0.0)   # no play_toy
    assert out.anim == "celebrate" and not out.pounced        # the old close-range behaviour


def test_toy_yarn_runs_to_a_far_ball_then_swats_a_near_one():
    from byte_pet.play import BAT_RANGE_PX
    b = Brain(40.0)
    b.start_play(0.0, duration_s=120.0)
    far = BrainInputs(toy="yarn", x=0.0, cursor_x=BAT_RANGE_PX + 300, energy=80)
    out = b.update(far, 0.0)
    assert out.anim == "run" and out.speed > 0 and out.priority == Priority.PLAY
    near = BrainInputs(toy="yarn", x=0.0, cursor_x=20.0, energy=80)
    landed = None
    t = 0.1
    while t < 20.0:
        out = b.update(near, t)
        if out.swatted:
            landed = out
            break
        t += 0.05
    assert landed is not None and landed.swatted and landed.direction == RIGHT


def test_extend_play_keeps_a_session_alive_without_resetting():
    b = Brain(40.0)
    b.start_play(0.0, duration_s=1.0)
    assert b.playing
    b.extend_play(0.9, duration_s=5.0)          # refresh before it lapses
    # at t=2.0 the original 1 s window would have closed; the refresh carries it past
    b.update(BrainInputs(toy="yarn", x=0.0, cursor_x=20.0, energy=80), 2.0)
    assert b.playing


# -- drowsy: go to a corner and sleep when energy is low and nobody interacts -----------
def test_drowsy_walks_toward_the_nearest_corner():
    b = Brain(40, random.Random(1))
    i = BrainInputs(drowsy=True, corner=LEFT, energy=40, happiness=50)
    o = b.update(i, 0.0)
    assert o.anim == "walk" and o.direction == LEFT and o.speed > 0
    assert o.priority == Priority.USER_SLEEP and not b.drowsing


def test_drowsy_sleeps_once_at_the_corner():
    b = Brain(40, random.Random(1))
    i = BrainInputs(drowsy=True, corner=RIGHT, at_right_edge=True, energy=40, happiness=50)
    o = b.update(i, 0.0)
    assert o.anim == "sleep" and o.priority == Priority.USER_SLEEP and b.drowsing


def test_drowsy_overrides_tired_but_not_eat_or_drag_or_sleep():
    b = Brain(40, random.Random(1))
    # very low energy would otherwise be "tired"; drowsy makes him seek the corner instead
    low = BrainInputs(drowsy=True, corner=RIGHT, at_right_edge=True, energy=5, happiness=50)
    assert b.update(low, 0.0).anim == "sleep"
    # eating still wins
    b.start_eat(0.0, 2.0)
    assert b.update(low, 0.1).anim == "eat"
    # being dragged wins
    assert b.update(BrainInputs(drowsy=True, dragging=True), 5.0).anim == "drag"
    # already asleep: normal sleep path, not the drowsy corner-seek
    o = b.update(BrainInputs(drowsy=True, asleep=True, at_right_edge=True, corner=RIGHT), 6.0)
    assert o.anim == "sleep" and not b.drowsing


def test_not_drowsy_behaves_normally():
    b = Brain(40, random.Random(3))
    o = b.update(BrainInputs(energy=40, happiness=50), 0.0)   # low energy but drowsy flag off
    assert o.anim in ("idle", "walk") and not b.drowsing
