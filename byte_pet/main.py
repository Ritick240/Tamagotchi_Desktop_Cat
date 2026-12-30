"""Starts the pet: `python -m byte_pet [--fps 30|60] [--scale 1|1.5|2] [--speed PX_PER_S]`.

Saved settings live in %APPDATA%\\ByteBuddy\\settings.json; command-line flags override them
for this run. Only one pet runs per user session: a second launch asks the first to show
itself and exits. Logs go to %APPDATA%\\ByteBuddy\\logs."""
from __future__ import annotations

import logging
import random
import signal
import sys
import time
from dataclasses import replace

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QMenu, QMessageBox

from . import __version__, autostart
from . import world as win
from .awareness import APP_REMARKS, alert_remark
from .brain import Brain
from .logs import route_qt_messages, setup_logging
from .notify import Notifier
from .needs import FULL_AT, PLAY_MIN_ENERGY
from .pet import Pet
from .pet_menu import DebugMenu, DebugMenuHooks, PetMenu, PetMenuHooks
from .overlay import assert_topmost
from .laser import LaserToy
from .yarn import YarnToy
from .minigame_window import MinigameWindow
from .toy_window import Hearts
from .scratch_marks import ScratchMarks
from .pet_chat import MAX_TEXT as CHAT_MAX_TEXT, PetChat, load_sender_id
from .pet_window import PetWindow
from .settings import (FRIEND_NAME, PET_NAME, SETTINGS_FILE, Settings, app_data_dir,
                       load_settings, parse_args, save_settings)
from .settings_dialog import SettingsDialog
from .surprises import TIMER_CHOICES_MIN
from .single_instance import SingleInstance
from .sounds import Sounds
from .speech import PetSpeech
from .system_watch import SystemWatcher
from . import weather
from .weather import WeatherService
from .tray import Tray
from .surprises import Surprises
from .typing_watch import TypingWatch
from .world import World

CHAT_SHOW_S = 12.0     # how long a friend's message stays in the bubble
LASER_SECONDS = 60.0   # a laser play session ends after this long
MAX_SESSION_CATCHES = 4   # happiness from laser catches is capped (+5 each) at one session
YARN_IDLE_S = 120.0    # the yarn ball disappears after this long with nobody touching it
MAX_SESSION_SWATS = 8     # happiness from yarn swats is capped (+3 each) at one session
EMOTE_GLYPHS = {"wave": "👋", "heart": "❤️", "dance": "🎵"}
EMOTE_MENU = (("wave", "Wave 👋"), ("heart", "Heart ❤️"), ("dance", "Dance 🎵"))

log = logging.getLogger("byte_pet")
SHOW_POLL_MS = 500     # how often to check whether a second launch asked us to show up
TOY_WATCH_MS = 200     # how often to notice a toy session ended (timeout / too tired)


class ByteApp(QObject):
    """Builds the pet's parts and connects them; owns the current Settings."""

    def __init__(self, app: QApplication, settings: Settings) -> None:
        super().__init__(app)
        self.app = app
        self.app_dir = app_data_dir()
        self.settings_path = self.app_dir / SETTINGS_FILE
        self.settings = settings

        self.world = World(app)
        self.window = PetWindow(settings, self.world, Brain(settings.walk_speed))
        self.tray = Tray(self.window, parent=app)
        self.notifier = Notifier(fallback=self.tray.message)
        self.sounds = Sounds(enabled=settings.sounds)
        self.pet = Pet(self.window, self.notifier, self.app_dir / "state.json", self.sounds, parent=app)
        self.speech = PetSpeech(self.window, parent=app)
        self.watcher = SystemWatcher(self.window, settings, parent=app)
        self.watcher.on_away = self.pet.nap
        self.watcher.on_back = self.pet.welcome_back
        self.watcher.dnd_changed.connect(self._apply_dnd)
        self.typing = TypingWatch(self.window, parent=app)
        self.surprises = Surprises(self.pet, self.speech, settings, win.seconds_since_input,
                                   parent=app)
        self.watcher.on_coffee_due = self.surprises.coffee_break
        self.watcher.on_app_remark = self._on_app_remark
        self.watcher.on_system_alert = self._on_system_alert
        self.pet.panel.set_system_provider(lambda: (self.watcher.cpu_pct, self.watcher.mem_pct))
        self.pet.panel.set_settings_action(self.open_settings)
        self.window.debug_menu_requested.connect(self.surprises.show_debug_menu)
        self.scratch_marks = ScratchMarks(settings.scratch_marks_s, settings.scratch_max_marks)
        self.window.scratched.connect(self._on_scratched)
        self.laser: LaserToy | None = None
        self.yarn: YarnToy | None = None
        self.minigame: MinigameWindow | None = None
        self._hearts: Hearts | None = None       # heart pops for a friend's ❤️ reaction
        self._hearts_sheet = None
        self._session_catches = 0
        self._session_swats = 0
        self._toy_watch = QTimer(self)
        self._toy_watch.setInterval(TOY_WATCH_MS)
        self._toy_watch.timeout.connect(self._check_toy)
        self.window.pounced.connect(self._on_pounce)
        self.window.swatted.connect(self._on_swat)
        self.pet.play_extras = self._fill_play
        self.chat = PetChat(load_sender_id(self.app_dir / "chat_id"), parent=app)
        self.chat.received.connect(self._on_chat_message)
        self.chat.emoted.connect(self._on_chat_emote)
        self.chat.sent.connect(self._on_chat_sent)
        self._configure_chat()
        self.weather = WeatherService(parent=app)
        self.weather.report.connect(self._on_weather)
        self.pet.panel.set_weather_provider(self.weather.current)
        self._configure_weather()

        self._dialogs: dict[str, QObject] = {}
        self.tray.set_actions(self._fill_tray)
        self.pet.menu_extras = self._fill_extras
        app.aboutToQuit.connect(self.pet.save)
        app.aboutToQuit.connect(self.speech.stop)
        app.aboutToQuit.connect(lambda: self.typing.set_enabled(False))
        app.aboutToQuit.connect(self.surprises.friend.stop)
        app.aboutToQuit.connect(self.chat.stop)
        app.aboutToQuit.connect(self.weather.stop)
        app.aboutToQuit.connect(self.scratch_marks.clear)
        app.aboutToQuit.connect(self.stop_laser)
        app.aboutToQuit.connect(self.stop_yarn)
        app.aboutToQuit.connect(self._close_minigame)
        self._build_menus()

    def _build_menus(self) -> None:
        """Replace the native right-click / debug menus with the Fluent flyouts."""
        emotes = tuple((code, label.split()[-1]) for code, label in EMOTE_MENU)
        self._pet_menu = PetMenu(PetMenuHooks(
            needs=lambda: self.pet.needs, name=PET_NAME, friend=FRIEND_NAME,
            feed=self.pet.feed, play=self.pet.play, toggle_sleep=self.pet.toggle_sleep,
            stats=self.pet.show_stats, settings=self.open_settings, hide=self.window.hide,
            revive=self.pet.revive,
            is_dnd=lambda: self.watcher.dnd, dnd_reason=lambda: self.watcher.dnd_reason,
            toggle_dnd=self.toggle_dnd,
            laser_active=lambda: self.laser is not None, yarn_active=lambda: self.yarn is not None,
            yarn_available=lambda: "yarn_ball" in self.window.sheet.toys,
            start_laser=self.start_laser, start_yarn=self.start_yarn,
            start_minigame=self.start_minigame,
            stop_toy=lambda: (self.stop_laser(), self.stop_yarn()),
            timer_active=self.surprises.timer_active, timer_left=self.surprises.timer_left_min,
            set_timer=self.surprises.set_timer, cancel_timer=self.surprises.cancel_timer,
            timer_choices=TIMER_CHOICES_MIN, full_at=FULL_AT, play_min_energy=PLAY_MIN_ENERGY,
            chat_active=lambda: self.chat.active and not self.window.is_ghost,
            chat_online=lambda: self.chat.online, message=self.send_chat_message, poke=self.poke,
            emotes=emotes, emote=self.send_emote))

        events = (
            ("Startled", "#ff8fb8", self.window.startle),
            ("Dance", "#c3a6ff", self.surprises.dance),
            ("Friend visit", "#c3a6ff", self.surprises.friend_visit),
            ("Coffee break", "#7fd1a8", self.surprises.coffee_break),
            ("Timer done", "#f5b400", self.surprises._timer_done),
            ("Scratch", "#7fd1a8", lambda: (self.surprises.brain.start_scratch(time.monotonic()),
                                            self.window.think_now())),
            ("Become a ghost", "#8b92a0",
             lambda: self.pet.revive() if self.pet.needs.ghost else self.surprises.make_ghost()),
        )
        self._debug_menu = DebugMenu(DebugMenuHooks(
            events=events,
            anim_names=lambda: sorted(self.window.sheet.animations),
            play_anim=self.surprises._debug_anim,
            stop_anim=lambda: self.surprises._debug_anim("idle")))

        self.pet.panel.set_play_menu_action(
            lambda: self._pet_menu.popup_play(self.window.frameGeometry().center()))

        self.window.menu_requested.disconnect(self.pet.show_menu)
        self.window.menu_requested.connect(self._pet_menu.popup)
        self.window.debug_menu_requested.disconnect(self.surprises.show_debug_menu)
        self.window.debug_menu_requested.connect(self._debug_menu.popup)

    def show_pet(self) -> None:
        """Another launch asked us to show up."""
        log.info("another launch asked the pet to show itself")
        self.watcher.forget_auto_hide()
        w = self.window
        if not w.isVisible():
            w.show()
        if not any(s.geometry().intersects(w.frameGeometry()) for s in self.app.screens()):
            w.place_on_ground()
        w.hop()

    def listen_for_show(self, instance: SingleInstance) -> None:
        self._show_timer = QTimer(self)
        self._show_timer.setInterval(SHOW_POLL_MS)
        self._show_timer.timeout.connect(lambda: instance.show_requested() and self.show_pet())
        self._show_timer.start()

    def run(self) -> int:
        self.window.place_on_ground()
        self.window.show()
        self.tray.show()
        self.typing.set_enabled(self.settings.typing_detection)
        self.watcher.start()       # may hide the pet at once if a full-screen app is in front
        return self.app.exec()

    # -- menus --------------------------------------------------------------------------
    def _fill_extras(self, menu: QMenu) -> None:
        dnd = menu.addAction("Do not disturb")
        dnd.setCheckable(True)
        dnd.setChecked(self.watcher.dnd)
        reason = self.watcher.dnd_reason
        if reason and reason != "on":
            dnd.setText(f"Do not disturb ({reason})")
        dnd.triggered.connect(self.toggle_dnd)
        self.surprises.fill_timer_menu(menu)
        if self.chat.active and not self.window.is_ghost:
            n = self.chat.online
            label = f"Send message… ({n} on this code)" if n > 1 else "Send message…"
            menu.addAction(label).triggered.connect(self.send_chat_message)
            menu.addAction("Poke 👋").triggered.connect(self.poke)
            react = menu.addMenu("Send a reaction")
            for code, text in EMOTE_MENU:
                react.addAction(text).triggered.connect(lambda *_, c=code: self.send_emote(c))
        menu.addAction("Settings…").triggered.connect(self.open_settings)

    def _fill_tray(self, menu: QMenu) -> None:
        self.pet.fill_menu(menu)
        menu.addSeparator()
        self._fill_extras(menu)

    def _show_dialog(self, key: str, dlg) -> None:
        old = self._dialogs.get(key)
        if old is not None and old.isVisible():
            old.raise_()
            old.activateWindow()
            return
        self._dialogs[key] = dlg      # keep a reference while it's open
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def open_settings(self) -> None:
        old = self._dialogs.get("settings")
        if old is not None and old.isVisible():
            self._show_dialog("settings", old)
            return
        log.info("settings dialog opened")
        dlg = SettingsDialog(self.settings, autostart.is_enabled(), self.pet.reset)
        dlg.applied.connect(self.apply_settings)
        self._place_near_pet(dlg)
        self._show_dialog("settings", dlg)

    def _place_near_pet(self, dlg) -> None:
        """Open `dlg` above the pet (centred on it), kept within the screen's usable area so it
        never slips behind the taskbar."""
        pet = self.window.frameGeometry()
        screen = QGuiApplication.screenAt(pet.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()            # excludes the taskbar
        w, h = dlg.width(), dlg.height()
        x = pet.center().x() - w // 2
        y = pet.top() - h - 8                         # sit just above the pet...
        if y < area.top():
            y = pet.bottom() + 8                     # ...or below it if there's no room above
        x = max(area.left() + 8, min(x, area.right() - w - 8))
        y = max(area.top() + 8, min(y, area.bottom() - h - 8))
        dlg.move(x, y)

    # -- settings -------------------------------------------------------------------------
    def _save(self) -> None:
        try:
            save_settings(self.settings_path, self.settings)
        except Exception:
            log.exception("saving settings failed")

    def apply_settings(self, new: Settings, start_with_windows: bool) -> None:
        self.settings = new
        self.window.apply_settings(new)
        self.sounds.enabled = new.sounds
        self.typing.set_enabled(new.typing_detection)
        self.surprises.settings = new
        self.watcher.settings = new
        self._update_tooltip()
        self._configure_chat()
        self._configure_weather()
        self.scratch_marks.life_s = new.scratch_marks_s
        self.scratch_marks.max_marks = new.scratch_max_marks
        self.watcher.refresh_dnd()
        self._save()
        if start_with_windows != autostart.is_enabled():
            try:
                autostart.set_enabled(start_with_windows)
            except OSError as e:
                QMessageBox.warning(None, f"{PET_NAME} settings",
                                    f"Couldn't change the startup setting: {e}")
        log.info("settings applied: %s", new)

    def _on_scratched(self, top_left) -> None:
        pix = self.window.sheet.overlays.get("scratch_marks")
        if pix is None or not self.window.isVisible():
            return
        self.scratch_marks.spawn(pix, top_left)
        # the pet stays in front of its marks (once the new window is actually up)
        QTimer.singleShot(30, lambda: assert_topmost(self.window))

    # -- toys ---------------------------------------------------------------------------------
    def _fill_play(self, menu: QMenu) -> None:
        if self.laser is not None:
            menu.addAction("Put the laser away").triggered.connect(self.stop_laser)
        elif self.yarn is not None:
            menu.addAction("Put the yarn away").triggered.connect(self.stop_yarn)
        else:
            menu.addAction("Laser pointer").triggered.connect(self.start_laser)
            if "yarn_ball" in self.window.sheet.toys:
                menu.addAction("Yarn ball").triggered.connect(self.start_yarn)
        menu.addSeparator()
        menu.addAction("Treat catch 🐟…").triggered.connect(self.start_minigame)

    def start_laser(self) -> None:
        if self.laser is not None or "laser_dot" not in self.window.sheet.toys:
            return
        if not self.pet.start_toy_play(LASER_SECONDS):
            self.speech.say_note("too sleepy to play 😴", 3)
            return
        self._session_catches = 0
        self.window.toy_kind = "laser"
        self.laser = LaserToy(self.window.sheet)
        self._toy_watch.start()

    def stop_laser(self) -> None:
        if self.laser is None:
            return
        self._toy_watch.stop()
        self.window.toy_kind = ""
        self.pet.stop_toy_play()
        self.laser.stop()
        self.laser = None

    def start_yarn(self) -> None:
        if self.yarn is not None or "yarn_ball" not in self.window.sheet.toys:
            return
        if not self.pet.start_toy_play(YARN_IDLE_S):
            self.speech.say_note("too sleepy to play 😴", 3)
            return
        self._session_swats = 0
        self.window.toy_kind = "yarn"
        # drop the ball a little to one side of the pet so he trots over to it
        g = self.window.frameGeometry()
        feet = (float(g.center().x()) + 140.0, float(self.window.body.y))
        self.yarn = YarnToy(self.window.sheet, self.window.world, feet)
        self.window.toy_x_getter = lambda: self.yarn.center_x if self.yarn else 0.0
        self._toy_watch.start()

    def stop_yarn(self) -> None:
        if self.yarn is None:
            return
        self._toy_watch.stop()
        self.window.toy_kind = ""
        self.window.toy_x_getter = None
        self.pet.stop_toy_play()
        self.yarn.stop()
        self.yarn = None

    def _check_toy(self) -> None:
        # a session ends when the pet stops playing (too tired), or the yarn sits untouched
        if self.laser is not None and not self.window.brain.playing:
            self.stop_laser()
        if self.yarn is not None:
            if not self.window.brain.playing or self.yarn.idle_for(time.monotonic()) > YARN_IDLE_S:
                self.stop_yarn()

    def _on_pounce(self, caught: bool) -> None:
        if self.laser is None:
            return
        reward = caught and self._session_catches < MAX_SESSION_CATCHES
        self.pet.needs.toy_pounce(reward, time.time())
        if reward:
            self._session_catches += 1
            g = self.window.frameGeometry()
            self.laser.pop_heart(g.center().x(), g.top())

    def _on_swat(self, direction: int, carrying: bool) -> None:
        if self.yarn is None:
            return
        self.window.brain.extend_play(time.monotonic(), YARN_IDLE_S)   # keep playing while active
        reward = self._session_swats < MAX_SESSION_SWATS
        self.pet.needs.toy_swat(reward, time.time())
        self._session_swats += 1
        if carrying:                                  # a hug: cuddle the ball, don't knock it
            g = self.window.frameGeometry()
            self.yarn.pop_heart(g.center().x(), g.top())
        else:
            self.yarn.kick(direction)

    # -- minigame -----------------------------------------------------------------------------
    def start_minigame(self) -> None:
        if self.minigame is not None:                 # already open: just bring it forward
            self.minigame.raise_()
            self.minigame.activateWindow()
            return
        self.minigame = MinigameWindow()
        self.minigame.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.minigame.finished.connect(self._on_minigame_done)
        self.minigame.destroyed.connect(self._minigame_closed)
        self.minigame.start()

    def _minigame_closed(self) -> None:
        self.minigame = None

    def _close_minigame(self) -> None:
        if self.minigame is not None:
            self.minigame.close()

    def _on_minigame_done(self, score: int) -> None:
        gain = self.pet.needs.minigame_reward(score, time.time())
        self.pet.refresh_mood()
        if gain > 0:
            self.speech.say_note(f"caught {score}! 🐟", 4)

    # -- app reactions ------------------------------------------------------------------------
    def _on_app_remark(self, category: str) -> None:
        lines = APP_REMARKS.get(category)
        if lines:
            self.speech.say_note(random.choice(lines), 4)

    def _on_system_alert(self, key: str) -> None:
        text = alert_remark(key)
        if text:
            self.speech.say_note(text, 5)

    # -- weather --------------------------------------------------------------------------------
    def _configure_weather(self) -> None:
        s = self.settings
        try:
            self.weather.configure(s.weather_enabled, s.weather_auto, s.weather_location)
        except Exception:
            log.exception("weather could not start")

    def _on_weather(self, code: int, temp_c: float) -> None:
        if not self.window.isVisible() or self.settings.dnd or self.watcher.dnd:
            return
        temp = None if temp_c != temp_c else temp_c      # NaN -> unknown
        self.speech.say_note(weather.remark_for(code, temp), 5)

    # -- pet chat -----------------------------------------------------------------------------
    def _configure_chat(self) -> None:
        s = self.settings
        try:
            self.chat.configure(s.chat_enabled, s.chat_code, s.chat_name or PET_NAME)
        except Exception:
            log.exception("pet chat could not start")

    def send_chat_message(self) -> None:
        box = QInputDialog()
        box.setWindowTitle(f"Message from {PET_NAME}")
        n = self.chat.online
        here = (f"{n} pets are on this code right now (including you)." if n > 1
                else "You're the only one on this code right now.")
        box.setLabelText(f"Message for your friends (up to {CHAT_MAX_TEXT} characters):\n{here}")
        box.setTextValue("")
        line = box.findChild(QLineEdit)
        if line is not None:
            line.setMaxLength(CHAT_MAX_TEXT)
        if box.exec() and box.textValue().strip():
            if self.chat.send(box.textValue()):
                self.speech.say_note("Sending… ✉️", 3)

    def poke(self) -> None:
        """Send the one-click poke message; the friend's pet waves and shows it (see settings)."""
        text = self.settings.poke_text.strip() or Settings().poke_text
        if self.chat.send(text):
            self.speech.say_note("Poking… 👋", 3)

    def _on_chat_sent(self, ok: bool) -> None:
        self.speech.say_note("Sent ✓" if ok else "Couldn't send (offline?)", 3)

    def _on_chat_message(self, name: str, text: str) -> None:
        w = self.window
        if w.isVisible() and not w.is_ghost:
            self.speech.show_message(f"{name}: {text}", CHAT_SHOW_S)
            w.hop()
            w.brain.force("greet", time.monotonic(), 3.0)
        else:
            self.notifier.toast(f"Message from {name}", text)

    def send_emote(self, code: str) -> None:
        if self.chat.send_emote(code):
            self.speech.say_note(f"{EMOTE_GLYPHS.get(code, '✨')} sent", 2)

    def _on_chat_emote(self, name: str, code: str) -> None:
        """A friend's pet reacted: make Miso act it out (or toast it if he's hidden)."""
        w = self.window
        glyph = EMOTE_GLYPHS.get(code, "✨")
        if not (w.isVisible() and not w.is_ghost):
            self.notifier.toast(f"{name} says hi", glyph)
            return
        now = time.monotonic()
        self.speech.show_message(f"{glyph} from {name}", CHAT_SHOW_S)
        if code == "dance":
            w.brain.start_dance(now)
        elif code == "heart":
            self._pop_hearts_over_pet()
            w.hop()
        else:                                     # wave
            w.brain.force("greet", now, 3.0)
            w.hop()

    def _pop_hearts_over_pet(self) -> None:
        sheet = self.window.sheet
        if self._hearts is None or self._hearts_sheet is not sheet:
            self._hearts = Hearts(sheet)          # rebuild if the sprite sheet changed (DPI)
            self._hearts_sheet = sheet
        g = self.window.frameGeometry()
        self._hearts.pop(g.center().x(), g.top())

    def toggle_dnd(self) -> None:
        # While DND is on only because of the schedule or a full-screen app, the toggle
        # can't switch it off; it flips the manual setting either way.
        self.settings = replace(self.settings, dnd=not self.settings.dnd)
        self.watcher.settings = self.settings
        self.watcher.refresh_dnd()
        self._save()

    def _apply_dnd(self, on: bool) -> None:
        self.notifier.enabled = not on
        self.sounds.muted = on
        self._update_tooltip()

    def _update_tooltip(self) -> None:
        name = PET_NAME
        self.tray.icon.setToolTip(f"{name} (do not disturb)" if self.watcher.dnd else name)


def main(argv: list[str] | None = None) -> int:
    overrides = parse_args(argv)            # --help / bad flags exit here, before anything else
    app_dir = app_data_dir()
    log_dir = setup_logging(app_dir)
    instance = SingleInstance(app_dir)
    if not instance.acquire():
        shown = instance.signal_first()
        log.info("The pet is already running; %s", "asked it to show itself" if shown else
                 "could not reach it")
        return 0
    log.info("ByteBuddy %s starting (Python %s, frozen=%s); logs in %s", __version__,
             sys.version.split()[0], getattr(sys, "frozen", False), log_dir)
    settings = load_settings(app_dir / SETTINGS_FILE, overrides)

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("ByteBuddy")
    app.setQuitOnLastWindowClosed(False)
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C in a dev terminal quits
    route_qt_messages()
    byte = ByteApp(app, settings)
    byte.listen_for_show(instance)
    try:
        code = byte.run()
    finally:
        instance.release()
    log.info("ByteBuddy stopped (exit code %s)", code)
    logging.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
