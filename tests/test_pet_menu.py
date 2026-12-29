from types import SimpleNamespace as NS

from PySide6.QtWidgets import QPushButton

from byte_pet.pet_menu import DebugMenu, DebugMenuHooks, PetMenu, PetMenuHooks


def _needs(**over):
    base = dict(ghost=False, asleep=False, tired=False, hungry=False, happy=True,
                hunger=100, happiness=88, energy=41)
    base.update(over)
    return NS(**base)


def _hooks(n, rec):
    return PetMenuHooks(
        needs=lambda: n, name="Miso", friend="Pixie",
        feed=lambda: rec.append("feed"), play=lambda: rec.append("play"),
        toggle_sleep=lambda: rec.append("sleep"), stats=lambda: rec.append("stats"),
        settings=lambda: rec.append("settings"), hide=lambda: rec.append("hide"),
        revive=lambda: rec.append("revive"),
        is_dnd=lambda: False, dnd_reason=lambda: "", toggle_dnd=lambda: rec.append("dnd"),
        laser_active=lambda: False, yarn_active=lambda: False, yarn_available=lambda: True,
        start_laser=lambda: 0, start_yarn=lambda: 0, start_minigame=lambda: 0, stop_toy=lambda: 0,
        timer_active=lambda: False, timer_left=lambda: 0, set_timer=lambda m: 0,
        cancel_timer=lambda: 0, timer_choices=(5, 15), full_at=95.0, play_min_energy=15.0,
        chat_active=lambda: True, chat_online=lambda: 2, message=lambda: 0, poke=lambda: 0,
        emotes=(("wave", "👋"),), emote=lambda c: 0)


def _button(menu, prefix):
    for b in menu.stack.widget(0).findChildren(QPushButton):
        if b.text().replace("\n", " ").strip().startswith(prefix):
            return b
    return None


def test_pet_menu_builds_three_pages(qapp):
    pm = PetMenu(_hooks(_needs(), []))
    pm._rebuild()
    assert pm.stack.count() == 3


def test_feed_tile_disabled_when_full(qapp):
    pm = PetMenu(_hooks(_needs(hunger=100), []))
    pm._rebuild()
    feed = _button(pm, "🍽")
    assert feed is not None and "Full" in feed.text() and not feed.isEnabled()


def test_feed_tile_enabled_when_hungry(qapp):
    pm = PetMenu(_hooks(_needs(hunger=40), []))
    pm._rebuild()
    feed = _button(pm, "🍽")
    assert feed.isEnabled() and "Feed" in feed.text()


def test_tile_click_runs_hook_and_hides(qapp):
    rec = []
    pm = PetMenu(_hooks(_needs(), rec))
    pm._rebuild()
    pm.show()
    _button(pm, "🌙").click()           # Nap → toggle_sleep
    assert rec == ["sleep"]
    assert pm.isHidden()


def test_play_tile_navigates_without_closing(qapp):
    rec = []
    pm = PetMenu(_hooks(_needs(), rec))
    pm._rebuild()
    pm.show()
    _button(pm, "▶").click()            # Play › → sub-page, stays open
    assert pm.stack.currentIndex() == 1
    assert not pm.isHidden()
    assert rec == []


def test_state_word(qapp):
    assert PetMenu._state_word(_needs(ghost=True)) == "a ghost"
    assert PetMenu._state_word(_needs(asleep=True)) == "asleep"
    assert PetMenu._state_word(_needs(hungry=True, happy=False)) == "hungry"
    assert PetMenu._state_word(_needs()) == "content"


def test_debug_menu_filters_animations(qapp):
    anims = ["idle", "walk", "sleep", "tired", "dance"]
    d = DebugMenu(DebugMenuHooks(events=(("Dance", "#fff", lambda: 0),),
                                 anim_names=lambda: anims, play_anim=lambda n: 0,
                                 stop_anim=lambda: 0))
    d._fill_list()
    all_btns = [b for b in d._list.findChildren(QPushButton)]
    assert len(all_btns) == 5
    d._on_query("t")                    # matches 'tired' only (… and any with 't')
    names = {b.text() for b in d._list.findChildren(QPushButton)}
    assert names == {"tired"}


def test_debug_stop_calls_hook(qapp):
    rec = []
    d = DebugMenu(DebugMenuHooks(events=(), anim_names=lambda: ["idle"],
                                 play_anim=lambda n: 0, stop_anim=lambda: rec.append("stop")))
    d._on_stop()
    assert rec == ["stop"]
