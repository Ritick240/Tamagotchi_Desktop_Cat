"""Optional short blip sounds (assets/sounds/*.wav), muted by default.

Played asynchronously with winsound, so they never block the UI thread."""
from __future__ import annotations

import logging
import time
import winsound

from .sprite import resource_path

log = logging.getLogger(__name__)

NAMES = ("boop", "eat", "alert", "done", "hello")
MIN_GAP_S = 0.15          # don't machine-gun blips


class Sounds:
    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled        # the user's "sounds on" setting
        self.muted = False            # do-not-disturb
        self._last = -1e18

    def path(self, name: str):
        return resource_path("assets", "sounds", f"{name}.wav")

    def play(self, name: str) -> bool:
        if not self.enabled or self.muted or name not in NAMES:
            return False
        now = time.monotonic()
        if now - self._last < MIN_GAP_S:
            return False
        self._last = now
        try:
            winsound.PlaySound(str(self.path(name)),
                               winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return True
        except RuntimeError:
            log.debug("could not play %s", name, exc_info=True)
            return False
