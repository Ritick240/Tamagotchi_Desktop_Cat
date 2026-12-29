import time

from byte_pet.needs import Needs
from byte_pet.stats_panel import StatsPanel, format_age


def test_format_age():
    assert format_age(0.5 / 24).endswith("min")
    assert format_age(5 / 24) == "5 h"
    assert format_age(1.0) == "day 1"
    assert format_age(3.0) == "day 3"


def _needs():
    n = Needs.new(time.time())
    n.hunger, n.happiness, n.energy = 80, 60, 38
    return n


def test_rings_reflect_the_needs(qapp):
    panel = StatsPanel(_needs)
    panel.refresh()
    assert panel.rings["hunger"].value == 80
    assert panel.rings["happiness"].value == 60
    assert panel.rings["energy"].value == 38


def test_panel_shows_cpu_and_ram_from_provider(qapp):
    panel = StatsPanel(_needs, system_provider=lambda: (33.0, 71.0))
    panel.refresh()
    assert panel.sys_values["cpu"].text() == "33%"
    assert panel.sys_values["ram"].text() == "71%"
    assert panel.sys_bars["ram"].value() == 71
    assert not panel.syscard.isHidden()


def test_panel_hides_system_card_without_a_provider(qapp):
    panel = StatsPanel(_needs)
    panel.syscard.show()               # pretend it was visible...
    panel.refresh()                    # ...refresh with no provider should hide it
    assert panel.sys_values["cpu"].text() == "—"
    assert panel.syscard.isHidden()


def test_panel_handles_none_readings(qapp):
    panel = StatsPanel(_needs, system_provider=lambda: (None, None))
    panel.refresh()
    assert panel.sys_values["cpu"].text() == "—"
    assert panel.sys_bars["cpu"].value() == 0
