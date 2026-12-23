import pytest

from byte_pet import needs as N
from byte_pet.needs import Needs

T0 = 1_700_000_000.0
H = 3600.0


def fresh(**kw) -> Needs:
    n = Needs.new(T0)
    for k, v in kw.items():
        setattr(n, k, v)
    return n


def run_live(n: Needs, hours: float, step_s: float = 60.0) -> list[str]:
    """Advance in small steps, like the running app does."""
    events = []
    t = n.last_update
    end = t + hours * H
    while t < end:
        t = min(end, t + step_s)
        events += n.update(t)
    return events


def test_awake_decay_rates():
    n = fresh(hunger=80, happiness=80, energy=80)
    run_live(n, 2)
    assert n.hunger == pytest.approx(80 - 12)
    assert n.happiness == pytest.approx(80 - 8)
    assert n.energy == pytest.approx(80 - 10)


def test_sleep_recovers_energy_and_slows_hunger():
    n = fresh(hunger=80, happiness=80, energy=40, asleep=True)
    run_live(n, 2)
    assert n.energy == pytest.approx(80)
    assert n.hunger == pytest.approx(74)


def test_values_clamped():
    n = fresh(hunger=0.3, happiness=0.1, energy=97, asleep=True)
    run_live(n, 0.2)                  # energy hits the 100 cap after 9 min, he wakes
    assert n.hunger == 0 and n.happiness == 0
    assert 99 < n.energy <= 100 and not n.asleep


def test_unhappy_faster_when_hungry():
    n = fresh(hunger=10, happiness=80, energy=80)
    run_live(n, 1)
    assert n.happiness == pytest.approx(80 - 8)


def test_auto_sleep_and_wake():
    n = fresh(energy=6)
    events = run_live(n, 0.5)
    assert n.asleep and "fell_asleep" in events
    n.energy = 99
    events = run_live(n, 0.2)
    assert not n.asleep and "woke_up" in events


def test_offline_catch_up_is_capped_and_floored():
    n = fresh(hunger=60, happiness=60, energy=30)
    n.update(T0 + 30 * 24 * H)       # a month away
    assert n.hunger == pytest.approx(60 - 3 * 12)    # only 12 h simulated, sleeping rates
    assert n.happiness >= N.OFFLINE_FLOOR
    assert n.energy == 100            # rested while away
    assert n.care_hours == pytest.approx(12)   # only the capped time counts
    assert not n.asleep               # woke up rested


def test_offline_overnight_is_gentle():
    n = fresh(hunger=80, happiness=80, energy=40)
    n.update(T0 + 8 * H)
    assert n.hunger == pytest.approx(80 - 3 * 8)
    assert n.happiness == pytest.approx(80 - 8)
    assert n.energy == 100


def test_offline_floor():
    n = fresh(hunger=30, happiness=22)
    n.update(T0 + 12 * H)
    assert n.hunger == pytest.approx(N.OFFLINE_FLOOR) and n.happiness == pytest.approx(N.OFFLINE_FLOOR)


def test_offline_never_lowers_value_already_below_floor():
    n = fresh(hunger=5)
    n.update(T0 + 5 * H)
    assert n.hunger == pytest.approx(5)


def test_short_gap_is_live_decay():
    n = fresh(hunger=80)
    n.update(T0 + 5 * 60)
    assert n.hunger == pytest.approx(80 - 0.5)


def test_feed():
    n = fresh(hunger=40, happiness=50, asleep=True)
    assert n.feed(T0)
    assert n.hunger == 75 and n.happiness == 55 and not n.asleep
    n.hunger = 96
    assert not n.feed(T0) and n.hunger == 96


def test_play():
    n = fresh(happiness=50, energy=50, hunger=50)
    assert n.play(T0)
    assert (n.happiness, n.energy, n.hunger) == (70, 42, 46)
    n.energy = 5
    assert not n.play(T0) and n.happiness == 70


def test_sleep_wake():
    n = fresh()
    n.sleep(T0)
    assert n.asleep
    n.wake(T0 + 10)
    assert not n.asleep


def test_evolution_by_age_and_care():
    n = fresh(hunger=90, happiness=90, energy=90)
    assert n.stage == "baby"
    events = []
    for _ in range(5):                # 5 days of decent care, fed and rested every 6 h
        for _ in range(4):
            events += run_live(n, 6, step_s=300)
            n.hunger, n.happiness, n.energy = 90, 90, 90
    assert "evolved:teen" in events and "evolved:adult" in events and n.stage == "adult"


def test_neglect_delays_evolution():
    n = fresh(hunger=0, happiness=0, energy=0, asleep=False)
    n.care_points, n.care_hours = 0.0, 1.0
    n.update(T0 + 2 * 24 * H - 1)    # offline: capped, care score stays low
    assert n.stage == "baby"
    assert n.care_score < 40


def test_stage_never_regresses():
    n = fresh(stage="adult")
    n.care_points, n.care_hours = 0.0, 100.0
    n.update(T0 + 60)
    assert n.stage == "adult"


def test_round_trip_and_bad_data():
    n = fresh(hunger=33, stage="teen", asleep=True)
    n.care_points, n.care_hours = 5.0, 10.0
    m = Needs.from_dict(n.to_dict(), T0)
    assert m.to_dict() == n.to_dict()
    bad = Needs.from_dict({"hunger": "lots", "energy": 500, "stage": "dragon",
                           "last_update": T0 + 999}, T0)
    assert bad.hunger == 80 and bad.energy == 100 and bad.stage == "baby"
    assert bad.last_update == T0     # future timestamps don't freeze time


def test_age_and_care_score():
    n = fresh()
    assert n.care_score == 100 and n.age_days(T0 + 36 * H) == pytest.approx(1.5)


def test_sad_when_unhappy_or_lonely():
    from byte_pet.needs import LONELY_AFTER_S, is_sad
    assert is_sad(29.9, 0) and not is_sad(30, 0)
    assert is_sad(90, LONELY_AFTER_S) and not is_sad(90, LONELY_AFTER_S - 1)


def test_cheer_up_lifts_happiness_but_never_lowers_it():
    from byte_pet.needs import CHEER_UP_TO, Needs
    n = Needs.new(0.0)
    n.happiness = 10
    n.cheer_up()
    assert n.happiness == CHEER_UP_TO
    n.happiness = 80
    n.cheer_up()
    assert n.happiness == 80


# -- neglect and ghost mode ----------------------------------------------------------------------
from byte_pet.needs import DAY, Needs as _N  # noqa: E402


def test_neglect_clock_runs_only_while_food_and_happiness_are_zero():
    n = _N.new(0.0)
    n.hunger = n.happiness = 0.0
    n.update(60.0)
    assert n.neglected_for(60.0 + DAY) == DAY
    n.feed(120.0)
    assert n.neglected_for(1e9) == 0.0
    n.update(121.0)
    assert n.neglected_since is None


def test_neglect_continues_across_an_app_restart():
    n = _N.new(0.0)
    n.hunger = n.happiness = 0.0
    n.update(60.0)
    m = _N.from_dict(n.to_dict(), 60.0 + 20 * 3600)
    m.update(60.0 + 20 * 3600)          # offline floors never lift needs that are already 0
    assert m.neglected_for(60.0 + DAY) == DAY


def test_ghost_is_frozen_cant_eat_and_revives_with_low_stats():
    n = _N.new(0.0)
    n.die()
    h = n.hunger
    n.update(5 * 3600.0)
    assert n.ghost and n.hunger == h
    assert not n.feed(5 * 3600.0) and not n.play(5 * 3600.0)
    restored = _N.from_dict(n.to_dict(), 6 * 3600.0)
    assert restored.ghost
    restored.revive(6 * 3600.0)
    assert not restored.ghost and restored.hunger == 30 and restored.neglected_since is None
    assert restored.energy == 60 and restored.happiness == 35
    assert _N.from_dict({"ghost": "yes"}, 0.0).ghost is False


def test_toy_pounce_costs_energy_and_a_catch_adds_happiness():
    from byte_pet.needs import TOY_CATCH_HAPPINESS, TOY_POUNCE_ENERGY
    n = _N.new(0.0)
    n.energy, n.happiness = 50.0, 50.0
    n.toy_pounce(caught=False, now=0.0)
    assert n.energy == 50.0 - TOY_POUNCE_ENERGY and n.happiness == 50.0   # miss: only tires
    n.toy_pounce(caught=True, now=0.0)
    assert n.happiness == 50.0 + TOY_CATCH_HAPPINESS                      # catch: cheers


def test_toy_swat_costs_energy_and_a_reward_adds_happiness():
    from byte_pet.needs import TOY_SWAT_ENERGY, TOY_SWAT_HAPPINESS
    n = _N.new(0.0)
    n.energy, n.happiness = 50.0, 50.0
    n.toy_swat(reward=False, now=0.0)
    assert n.energy == 50.0 - TOY_SWAT_ENERGY and n.happiness == 50.0
    n.toy_swat(reward=True, now=0.0)
    assert n.happiness == 50.0 + TOY_SWAT_HAPPINESS


def test_minigame_reward_adds_capped_happiness_by_score():
    from byte_pet.needs import MINIGAME_HAPPINESS_MAX, MINIGAME_HAPPINESS_PER
    n = _N.new(0.0)
    n.happiness = 50.0
    assert n.minigame_reward(0, 0.0) == 0 and n.happiness == 50.0        # no catches, no change
    gain = n.minigame_reward(5, 0.0)
    assert gain == 5 * MINIGAME_HAPPINESS_PER and n.happiness == 60.0
    assert n.minigame_reward(100, 0.0) == MINIGAME_HAPPINESS_MAX         # capped
