"""Windows toast notifications (windows-toasts), falling back to the tray balloon."""
from __future__ import annotations

import logging
import time
from typing import Callable

log = logging.getLogger(__name__)


class Notifier:
    def __init__(self, fallback: Callable[[str, str], None] | None = None) -> None:
        self._fallback = fallback
        self._last: dict[str, float] = {}
        self.enabled = True
        try:
            from windows_toasts import WindowsToaster
            self._toaster = WindowsToaster("ByteBuddy")
        except Exception:  # missing package / WinRT unavailable
            log.info("windows-toasts unavailable; using tray balloons", exc_info=True)
            self._toaster = None

    def toast(self, title: str, body: str, key: str | None = None, min_interval_s: float = 0.0) -> bool:
        """Show a toast. With `key`, at most one toast per `min_interval_s` for that key."""
        if not self.enabled:
            return False
        now = time.monotonic()
        if key is not None and now - self._last.get(key, -1e18) < min_interval_s:
            return False
        if key is not None:
            self._last[key] = now
        try:
            if self._toaster is not None:
                from windows_toasts import Toast
                self._toaster.show_toast(Toast([title, body]))
                return True
        except Exception:
            log.warning("toast failed", exc_info=True)
        if self._fallback is not None:
            self._fallback(title, body)
            return True
        return False
