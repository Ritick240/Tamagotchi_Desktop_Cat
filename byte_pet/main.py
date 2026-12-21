"""Starts the pet: `python -m byte_pet [--fps 30|60] [--scale 1|1.5|2] [--speed PX_PER_S] [--port N]`.

Saved settings live in %APPDATA%\\ByteBuddy\\settings.json; command-line flags override them
for this run. Only one Byte runs per user session: a second launch asks the first to show
himself and exits. Logs go to %APPDATA%\\ByteBuddy\\logs."""
from __future__ import annotations

import logging
import secrets
import signal
import sys
import time
from dataclasses import replace

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QMenu, QMessageBox

from . import __version__, autostart
from . import world as win
from .brain import Brain
from .claude_bridge import ClaudeBridge
from .claude_setup import SetupDialog
from .logs import route_qt_messages, setup_logging
from .notify import Notifier
from .pet import Pet
from .overlay import assert_topmost
from .scratch_marks import ScratchMarks
from .pet_chat import MAX_TEXT as CHAT_MAX_TEXT, PetChat
from .pet_window import PetWindow
from .settings import CHARACTERS, SETTINGS_FILE, Settings, app_data_dir, load_settings, parse_args, save_settings
from .settings_dialog import SettingsDialog
from .single_instance import SingleInstance
from .sounds import Sounds
from .system_watch import SystemWatcher
from .tray import Tray
from .surprises import Surprises
from .typing_watch import TypingWatch
from .world import World

CHAT_SHOW_S = 12.0     # how long a friend's message stays in the bubble

log = logging.getLogger("byte_pet")
SHOW_POLL_MS = 500     # how often to check whether a second launch asked us to show up


class ByteApp(QObject):
    """Builds Byte's parts and connects them; owns the current Settings."""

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
        self.claude = ClaudeBridge(self.window, self.notifier, self.app_dir, settings.port,
                                   self.sounds, parent=app)
        self.claude.wake_pet = self.pet.wake
        self.pet.on_click_hooks.append(self.claude.on_pet_clicked)
        self.watcher = SystemWatcher(self.window, settings, parent=app)
        self.watcher.on_away = self.pet.nap
        self.watcher.on_back = self.pet.welcome_back
        self.watcher.dnd_changed.connect(self._apply_dnd)
        self.typing = TypingWatch(self.window, parent=app)
        self.surprises = Surprises(self.pet, self.claude, settings, win.seconds_since_input,
                                   parent=app)
        self.watcher.on_coffee_due = self.surprises.coffee_break
        self.watcher.claude_quiet_s = lambda: self.claude.claude_quiet_s
        self.window.debug_menu_requested.connect(self.surprises.show_debug_menu)
        self.scratch_marks = ScratchMarks(settings.scratch_marks_s, settings.scratch_max_marks)
        self.window.scratched.connect(self._on_scratched)
        self.chat = PetChat(secrets.token_hex(8), parent=app)
        self.chat.received.connect(self._on_chat_message)
        self.chat.sent.connect(self._on_chat_sent)
        self._configure_chat()

        self._dialogs: dict[str, QObject] = {}
        self.tray.set_actions(self._fill_tray)
        self.pet.menu_extras = self._fill_extras
        app.aboutToQuit.connect(self.pet.save)
        app.aboutToQuit.connect(self.claude.stop)
        app.aboutToQuit.connect(lambda: self.typing.set_enabled(False))
        app.aboutToQuit.connect(self.surprises.friend.stop)
        app.aboutToQuit.connect(self.chat.stop)
        app.aboutToQuit.connect(self.scratch_marks.clear)

    def show_pet(self) -> None:
        """Another launch of Byte asked us to show up."""
        log.info("another launch asked Byte to show himself")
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
        self.watcher.start()       # may hide Byte at once if a full-screen app is in front
        if self.claude.server.error:
            self.notifier.toast("Byte can't hear Claude Code", self.claude.status_text)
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
            menu.addAction("Send message…").triggered.connect(self.send_chat_message)
        menu.addAction("Settings…").triggered.connect(self.open_settings)

    def _fill_tray(self, menu: QMenu) -> None:
        self.pet.fill_menu(menu)
        menu.addSeparator()
        chars = menu.addMenu("Character")
        for key, (name, _friend) in CHARACTERS.items():
            act = chars.addAction(name)
            act.setCheckable(True)
            act.setChecked(key == self.settings.character)
            act.triggered.connect(lambda _=False, k=key: self.set_character(k))
        self._fill_extras(menu)
        menu.addAction("Set up Claude Code integration…").triggered.connect(self.open_setup)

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

    def open_setup(self) -> None:
        self._show_dialog("setup", SetupDialog(self.app_dir, self.claude.status_text))

    def open_settings(self) -> None:
        old = self._dialogs.get("settings")
        if old is not None and old.isVisible():
            self._show_dialog("settings", old)
            return
        log.info("settings dialog opened")
        dlg = SettingsDialog(self.settings, autostart.is_enabled(), self.pet.reset)
        dlg.applied.connect(self.apply_settings)
        self._show_dialog("settings", dlg)

    # -- settings -------------------------------------------------------------------------
    def _save(self) -> None:
        try:
            save_settings(self.settings_path, self.settings)
        except Exception:
            log.exception("saving settings failed")

    def apply_settings(self, new: Settings, start_with_windows: bool) -> None:
        old = self.settings
        if new.port != old.port and not self.claude.set_port(new.port):
            QMessageBox.warning(None, "Byte settings",
                                f"Port {new.port} can't be used ({self.claude.last_port_error}). "
                                f"Byte keeps listening on {old.port}.")
            new = replace(new, port=old.port)
        self.settings = new
        if new.character != old.character:
            self.surprises.end_friend_visit()    # the visitor is drawn in the old character's set
        self.window.apply_settings(new)
        self.sounds.enabled = new.sounds
        self.typing.set_enabled(new.typing_detection)
        self.surprises.settings = new
        self.watcher.settings = new
        self._update_tooltip()
        self._configure_chat()
        self.scratch_marks.life_s = new.scratch_marks_s
        self.scratch_marks.max_marks = new.scratch_max_marks
        self.watcher.refresh_dnd()
        self._save()
        if start_with_windows != autostart.is_enabled():
            try:
                autostart.set_enabled(start_with_windows)
            except OSError as e:
                QMessageBox.warning(None, "Byte settings", f"Couldn't change the startup setting: {e}")
        log.info("settings applied: %s", new)

    def set_character(self, key: str) -> None:
        if key != self.settings.character:
            self.apply_settings(replace(self.settings, character=key), autostart.is_enabled())

    def _on_scratched(self, top_left) -> None:
        pix = self.window.sheet.overlays.get("scratch_marks")
        if pix is None or not self.window.isVisible():
            return
        self.scratch_marks.spawn(pix, top_left)
        # the pet stays in front of its marks (once the new window is actually up)
        QTimer.singleShot(30, lambda: assert_topmost(self.window))

    # -- pet chat -----------------------------------------------------------------------------
    def _configure_chat(self) -> None:
        s = self.settings
        try:
            self.chat.configure(s.chat_enabled, s.chat_code, s.chat_name or s.pet_name)
        except Exception:
            log.exception("pet chat could not start")

    def send_chat_message(self) -> None:
        box = QInputDialog()
        box.setWindowTitle(f"Message from {self.settings.pet_name}")
        box.setLabelText(f"Message for your friend (up to {CHAT_MAX_TEXT} characters):")
        box.setTextValue("")
        line = box.findChild(QLineEdit)
        if line is not None:
            line.setMaxLength(CHAT_MAX_TEXT)
        if box.exec() and box.textValue().strip():
            if self.chat.send(box.textValue()):
                self.claude.say_note("Sending… ✉️", 3)

    def _on_chat_sent(self, ok: bool) -> None:
        self.claude.say_note("Sent ✓" if ok else "Couldn't send (offline?)", 3)

    def _on_chat_message(self, name: str, text: str) -> None:
        w = self.window
        if w.isVisible() and not w.is_ghost:
            self.claude.show_message(f"{name}: {text}", CHAT_SHOW_S)
            w.hop()
            w.brain.force("greet", time.monotonic(), 3.0)
        else:
            self.notifier.toast(f"Message from {name}", text)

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
        self.claude.walk_to_windows = not on
        self._update_tooltip()

    def _update_tooltip(self) -> None:
        name = self.settings.pet_name
        self.tray.icon.setToolTip(f"{name} (do not disturb)" if self.watcher.dnd else name)


def main(argv: list[str] | None = None) -> int:
    overrides = parse_args(argv)            # --help / bad flags exit here, before anything else
    app_dir = app_data_dir()
    log_dir = setup_logging(app_dir)
    instance = SingleInstance(app_dir)
    if not instance.acquire():
        shown = instance.signal_first()
        log.info("Byte is already running; %s", "asked it to show itself" if shown else
                 "could not reach it")
        return 0
    log.info("Byte %s starting (Python %s, frozen=%s); logs in %s", __version__,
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
    log.info("Byte stopped (exit code %s)", code)
    logging.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
