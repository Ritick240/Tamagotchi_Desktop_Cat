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
    panel.syscard.show()
    panel.refresh()
    assert panel.sys_values["cpu"].text() == "—"
    assert panel.syscard.isHidden()


def test_weather_card_shows_the_reading(qapp):
    panel = StatsPanel(_needs, weather_provider=lambda: (61, 14.6, "Lucknow"))
    panel.refresh()
    assert not panel.weathercard.isHidden()
    assert panel.w_temp.text() == "15°"
    assert panel.w_cond.text() == "Rain"
    assert panel.w_place.text() == "Lucknow"


def test_weather_card_hidden_without_a_reading(qapp):
    panel = StatsPanel(_needs, weather_provider=lambda: None)
    panel.weathercard.show()
    panel.refresh()
    assert panel.weathercard.isHidden()


def test_buttons_run_actions_and_sleep_relabels(qapp):
    fed = []
    n = _needs()
    panel = StatsPanel(lambda: n, on_feed=lambda: fed.append(1),
                       on_play=lambda: None, on_sleep=lambda: None)
    assert not panel.btnrow.isHidden()
    panel._buttons["Feed"].click()
    assert fed == [1]
    n.asleep = True
    panel.refresh()
    assert panel._buttons["Sleep"].text() == "Wake"


def test_buttons_hidden_without_actions(qapp):
    panel = StatsPanel(_needs)
    assert panel.btnrow.isHidden()


def test_more_button_opens_settings_and_hides(qapp):
    opened = []
    panel = StatsPanel(_needs, settings_action=lambda: opened.append(1))
    panel.show()
    panel.more.click()
    assert opened == [1]
    assert panel.isHidden()


def test_play_button_opens_play_menu_when_set(qapp):
    rec = []
    panel = StatsPanel(_needs, on_feed=lambda: None, on_play=lambda: rec.append("chase"),
                       on_sleep=lambda: None)
    panel.set_play_menu_action(lambda: rec.append("menu"))
    panel.show()
    panel._buttons["Play"].click()
    assert panel.isHidden()
    qapp.processEvents()            # the flyout opens on the next tick, not synchronously
    assert rec == ["menu"]          # opened the flyout, did NOT chase


def test_play_button_chases_without_menu_action(qapp):
    rec = []
    panel = StatsPanel(_needs, on_feed=lambda: None, on_play=lambda: rec.append("chase"),
                       on_sleep=lambda: None)
    panel._buttons["Play"].click()
    assert rec == ["chase"]


def test_feed_button_disabled_when_full(qapp):
    n = _needs()
    panel = StatsPanel(lambda: n, on_feed=lambda: None, on_play=lambda: None, on_sleep=lambda: None)
    n.hunger = 60
    panel.refresh()
    assert panel._buttons["Feed"].isEnabled()
    n.hunger = 98          # at/above FULL_AT (95)
    panel.refresh()
    assert not panel._buttons["Feed"].isEnabled()
