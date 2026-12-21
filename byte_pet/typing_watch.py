"""Typing mimic: notices when you type steadily, so the pet can type along.

Privacy: this only counts key-*down* timestamps. It never records, logs or stores which keys
were pressed. To ignore auto-repeat (holding a key sends repeated key-downs), it keeps the
scan codes of the keys *currently held* in memory and drops each one on key-up; that set is
never written anywhere.

How: Windows Raw Input with RIDEV_INPUTSINK, which hands the pet a copy of keyboard input even
when another app has focus. Unlike a low-level keyboard hook (WH_KEYBOARD_LL) it isn't in the
path of your keystrokes, so if the pet is ever busy your typing doesn't lag. Input to apps running
as administrator isn't visible to the pet (Windows' UIPI), so typing there isn't noticed.
"""
from __future__ import annotations

import ctypes
import logging
import time
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer

from .awareness import TypingTracker

log = logging.getLogger(__name__)

WM_INPUT = 0x00FF
RID_INPUT = 0x10000003
RIM_TYPEKEYBOARD = 1
RIDEV_REMOVE = 0x00000001
RIDEV_INPUTSINK = 0x00000100
RI_KEY_BREAK = 0x01
RI_KEY_E0 = 0x02
HID_USAGE_PAGE_GENERIC = 0x01
HID_USAGE_KEYBOARD = 0x06
CHECK_MS = 250


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wintypes.USHORT), ("usUsage", wintypes.USHORT),
                ("dwFlags", wintypes.DWORD), ("hwndTarget", wintypes.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", wintypes.DWORD), ("dwSize", wintypes.DWORD),
                ("hDevice", wintypes.HANDLE), ("wParam", wintypes.WPARAM)]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [("MakeCode", wintypes.USHORT), ("Flags", wintypes.USHORT),
                ("Reserved", wintypes.USHORT), ("VKey", wintypes.USHORT),
                ("Message", wintypes.UINT), ("ExtraInformation", wintypes.ULONG)]


class RAWINPUT(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("keyboard", RAWKEYBOARD)]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wintypes.UINT,
                                            wintypes.UINT]
_user32.RegisterRawInputDevices.restype = wintypes.BOOL
_user32.GetRawInputData.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPVOID,
                                    ctypes.POINTER(wintypes.UINT), wintypes.UINT]
_user32.GetRawInputData.restype = wintypes.UINT


def key_event(flags: int, make_code: int) -> tuple[bool, int]:
    """(is key-down, key id for repeat filtering) from RAWKEYBOARD fields. Pure."""
    return not (flags & RI_KEY_BREAK), make_code | (0x100 if flags & RI_KEY_E0 else 0)


class KeyCounter:
    """Turns raw key events into key-down timestamps, dropping auto-repeats. Pure."""

    def __init__(self, tracker: TypingTracker) -> None:
        self.tracker = tracker
        self._held: set[int] = set()

    def event(self, down: bool, key: int, now: float) -> None:
        if not down:
            self._held.discard(key)
        elif key not in self._held:
            self._held.add(key)
            self.tracker.key_down(now)

    def clear(self) -> None:
        self._held.clear()


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, counter: KeyCounter) -> None:
        super().__init__()
        self.counter = counter
        self._buf = RAWINPUT()
        self._size = wintypes.UINT(ctypes.sizeof(RAWINPUT))

    def nativeEventFilter(self, event_type, message):  # noqa: N802
        try:
            if bytes(event_type) == b"windows_generic_MSG":
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_INPUT:
                    self._handle(msg.lParam)
        except Exception:   # never let input handling break Qt's event loop
            log.debug("raw input handling failed", exc_info=True)
        return False, 0

    def _handle(self, h_raw: int) -> None:
        self._size.value = ctypes.sizeof(RAWINPUT)
        got = _user32.GetRawInputData(h_raw, RID_INPUT, ctypes.byref(self._buf),
                                      ctypes.byref(self._size), ctypes.sizeof(RAWINPUTHEADER))
        if got in (0, 0xFFFFFFFF) or self._buf.header.dwType != RIM_TYPEKEYBOARD:
            return
        kb = self._buf.keyboard
        down, key = key_event(kb.Flags, kb.MakeCode)
        self.counter.event(down, key, time.monotonic())


class TypingWatch(QObject):
    """Feeds `window.typing_inputs` (typing, typing_speed) while enabled."""

    def __init__(self, window, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.window = window
        self.tracker = TypingTracker()
        self.counter = KeyCounter(self.tracker)
        self._filter = _Filter(self.counter)
        self._installed = False
        self.enabled = False
        self._timer = QTimer(self)
        self._timer.setInterval(CHECK_MS)
        self._timer.timeout.connect(self._check)

    def set_enabled(self, on: bool) -> None:
        if on == self.enabled:
            return
        if on and not self._register(True):
            return
        if not on:
            self._register(False)
        self.enabled = on
        log.info("typing detection: %s", "on" if on else "off")
        if on:
            self._timer.start()
        else:
            self._timer.stop()
            self.counter.clear()
            self.tracker = self.counter.tracker = TypingTracker()
            self.window.typing_inputs = {}

    def _register(self, on: bool) -> bool:
        from PySide6.QtCore import QCoreApplication

        app = QCoreApplication.instance()
        if on and not self._installed:
            app.installNativeEventFilter(self._filter)
            self._installed = True
        dev = RAWINPUTDEVICE(HID_USAGE_PAGE_GENERIC, HID_USAGE_KEYBOARD,
                             RIDEV_INPUTSINK if on else RIDEV_REMOVE,
                             int(self.window.winId()) if on else None)
        ok = bool(_user32.RegisterRawInputDevices(ctypes.byref(dev), 1, ctypes.sizeof(dev)))
        if not ok:
            log.warning("could not %s raw keyboard input (error %d)",
                        "register" if on else "unregister", ctypes.get_last_error())
        if not on and self._installed:
            app.removeNativeEventFilter(self._filter)
            self._installed = False
        return ok

    def _check(self) -> None:
        now = time.monotonic()
        for ev in self.tracker.update(now):
            log.info("typing mimic: %s", "start" if ev == "typing_on" else "stop")
        if self.tracker.typing:
            self.window.typing_inputs = dict(typing=True,
                                             typing_speed=self.tracker.anim_speed(now))
        elif self.window.typing_inputs:
            self.window.typing_inputs = {}
