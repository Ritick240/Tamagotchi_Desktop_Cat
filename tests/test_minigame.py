import random

from byte_pet.minigame import FALL_OFF, ROUND_S, CatchGame, Treat


def test_start_spawns_a_treat_right_away_and_resets():
    g = CatchGame(random.Random(1))
    g.score = 9
    g.start(0.0)
    assert g.running and g.score == 0 and g.caught == 0
    g.update(0.0, 0.0)
    assert len(g.treats) == 1 and g.treats[0].y == 0.0


def test_treats_fall_and_misses_are_dropped():
    g = CatchGame(random.Random(2))
    g.start(0.0)
    g.update(0.0, 0.0)
    before = g.treats[0].y
    g.update(0.5, 0.5)
    assert g.treats[0].y > before                       # it fell
    g.treats.append(Treat(999, 0.5, FALL_OFF + 0.1, 0.3, "fish", 1))
    g.update(1.0, 0.0)
    assert all(t.id != 999 for t in g.treats) and g.missed == 1


def test_spawns_speed_up_as_the_round_goes_on():
    g = CatchGame(random.Random(3))
    g.start(0.0)
    g.update(0.0, 0.0)                                   # gap set from progress 0
    gap_early = g._next_spawn - 0.0
    g2 = CatchGame(random.Random(3))
    g2.start(0.0)
    g2.update(ROUND_S * 0.9, 0.0)                         # near the end
    gap_late = g2._next_spawn - ROUND_S * 0.9
    assert gap_late < gap_early


def test_click_catches_the_nearest_treat_and_scores():
    g = CatchGame()
    g.start(0.0)
    g.treats = [Treat(1, 0.5, 0.5, 0.1, "star", 3), Treat(2, 0.9, 0.9, 0.1, "fish", 1)]
    caught = g.click(0.5, 0.5)
    assert caught is not None and caught.id == 1
    assert g.score == 3 and g.caught == 1 and len(g.treats) == 1
    assert g.click(0.1, 0.1) is None                     # nothing in range
    assert g.score == 3


def test_round_ends_after_round_seconds():
    g = CatchGame(random.Random(4))
    g.start(0.0)
    assert g.update(ROUND_S - 0.1, 0.0) == [] and g.running
    assert g.update(ROUND_S, 0.0) == ["end"] and not g.running
    assert g.click(0.5, 0.5) is None                     # not running any more
