"""One pet per user session: a named mutex, plus a named event a second launch uses to say
"show the pet" to the first one. The first checks the event twice a second with a zero-timeout
wait (PySide6 6.12's QWinEventNotifier binding can't take a HANDLE, so it isn't used).

The names include a hash of the app-data folder, so a test copy using BYTEBUDDY_HOME never
collides with your real pet.
"""
from __future__ import annotations

import ctypes
import hashlib
from ctypes import wintypes
from pathlib import Path

ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
SYNCHRONIZE = 0x00100000

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateMutexW.restype = wintypes.HANDLE
_k32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateEventW.restype = wintypes.HANDLE
_k32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
_k32.OpenEventW.restype = wintypes.HANDLE
_k32.SetEvent.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.WaitForSingleObject.restype = wintypes.DWORD
WAIT_OBJECT_0 = 0


def instance_names(app_dir: Path) -> tuple[str, str]:
    """(mutex name, show-event name) for this app-data folder. Pure."""
    key = hashlib.sha1(str(app_dir.resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return f"Local\\ByteBuddy-{key}", f"Local\\ByteBuddy-{key}-show"


class SingleInstance:
    def __init__(self, app_dir: Path) -> None:
        self.mutex_name, self.event_name = instance_names(app_dir)
        self.mutex = None
        self.show_event = None

    def acquire(self) -> bool:
        """True if we're the first instance. Keep this object alive for the app's lifetime."""
        ctypes.set_last_error(0)
        handle = _k32.CreateMutexW(None, False, self.mutex_name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            _k32.CloseHandle(handle)
            return False
        self.mutex = handle
        # auto-reset event: each SetEvent from a second launch wakes us exactly once
        self.show_event = _k32.CreateEventW(None, False, False, self.event_name)
        return True

    def signal_first(self) -> bool:
        """From a second launch: ask the running pet to show himself."""
        handle = _k32.OpenEventW(EVENT_MODIFY_STATE | SYNCHRONIZE, False, self.event_name)
        if not handle:
            return False
        try:
            return bool(_k32.SetEvent(handle))
        finally:
            _k32.CloseHandle(handle)

    def show_requested(self) -> bool:
        """True (once per request) if a second launch asked us to show the pet. Never blocks."""
        return bool(self.show_event) and _k32.WaitForSingleObject(self.show_event, 0) == WAIT_OBJECT_0

    def release(self) -> None:
        for h in (self.show_event, self.mutex):
            if h:
                _k32.CloseHandle(h)
        self.mutex = self.show_event = None
