import time

from byte_pet.needs import Needs
from byte_pet.stats_panel import BAR_COLORS, StatsPanel, format_age, load_color, need_color


def test_need_color_green_when_healthy_red_when_low():
    assert need_color(80) == BAR_COLORS["good"]
    assert need_color(30) == BAR_COLORS["mid"]
    assert need_color(10) == BAR_COLORS["low"]


def test_load_color_green_when_calm_red_when_hot():
    assert load_color(20) == BAR_COLORS["good"]
    assert load_color(70) == BAR_COLORS["mid"]
    assert load_color(95) == BAR_COLORS["low"]


def test_format_age():
    assert format_age(0.5 / 24).endswith("min")
    assert format_age(5 / 24) == "5 h"
    assert format_age(1.0) == "1 day"
    assert format_age(3.0) == "3 days"


def _needs():
    n = Needs.new(time.time())
    n.hunger, n.happiness, n.energy = 80, 60, 40
    return n


def test_panel_shows_cpu_and_ram_from_provider(qapp):
    panel = StatsPanel(_needs, system_provider=lambda: (33.0, 71.0))
    panel.refresh()
    assert panel.sys_values["cpu"].text() == "33%"
    assert panel.sys_values["ram"].text() == "71%"
    assert panel.sys_bars["ram"].value() == 71


def test_panel_hides_system_rows_without_a_provider(qapp):
    panel = StatsPanel(_needs)
    for w in panel.sys_widgets:
        w.show()                       # pretend they were visible...
    panel.refresh()                    # ...refresh with no provider should hide them again
    assert panel.sys_values["cpu"].text() == "—"
    assert all(w.isHidden() for w in panel.sys_widgets)


def test_panel_handles_none_readings(qapp):
    panel = StatsPanel(_needs, system_provider=lambda: (None, None))
    panel.refresh()
    assert panel.sys_values["cpu"].text() == "—"
