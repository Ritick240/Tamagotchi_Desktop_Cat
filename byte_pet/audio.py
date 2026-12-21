"""Output audio level (is something playing?) via the default render device's peak meter
(Windows Core Audio through pycaw). Only the level is read; nothing is recorded.

Cheap: one COM call per sample. The meter is re-acquired now and then so switching the default
output (e.g. plugging in headphones) is followed.
"""
from __future__ import annotations

import logging
import time

log = logging.getLogger(__name__)

REACQUIRE_S = 30.0             # re-acquire this often (follows a new default output)
RETRY_S = 30.0                 # after a failure, wait this long before trying again


class AudioMeter:
    def __init__(self) -> None:
        self._meter = None
        self._acquired_at = -1e18
        self._failed_at: float | None = None

    def _acquire(self) -> None:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
        dev = AudioUtilities.GetSpeakers()
        dev = getattr(dev, "_dev", dev)   # pycaw >= 2025 wraps the IMMDevice
        iface = dev.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
        self._meter = cast(iface, POINTER(IAudioMeterInformation))

    def peak(self) -> float | None:
        """Current output peak 0..1, or None if it can't be read."""
        now = time.monotonic()
        if self._failed_at is not None and now - self._failed_at < RETRY_S:
            return None                   # no usable device: don't hammer COM every second
        try:
            if self._meter is None or now - self._acquired_at >= REACQUIRE_S:
                self._acquired_at = now
                self._acquire()
            value = float(self._meter.GetPeakValue())
            self._failed_at = None
            return value
        except Exception:
            if self._failed_at is None:
                log.info("audio level unavailable", exc_info=True)
            self._failed_at = now
            self._meter = None
            return None
