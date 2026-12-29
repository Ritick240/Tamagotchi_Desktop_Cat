"""Weather remarks: the pet says a little something about the weather for your city.

Opt-in and off by default. Uses Open-Meteo (free, no API key, no account): a geocoding call
turns your city into a lat/lon, and a forecast call returns the current WMO weather code and
temperature. With "detect automatically" on, an IP-geolocation lookup (ipapi.co) is used instead
of the typed city -- that sends your IP to that service, so it is clearly opt-in.

The pure parts (condition/remark/parse) are unit-tested; the HTTP lives in thin wrappers. The
`WeatherService` polls every half hour on a background thread and only speaks up when the weather
category actually changes (so the pet never nags), gated by the app on do-not-disturb / visibility.
"""
from __future__ import annotations

import json
import logging
import math
import random
import threading
import urllib.parse
import urllib.request

from PySide6.QtCore import QObject, QTimer, Signal

log = logging.getLogger(__name__)

USER_AGENT = "ByteBuddy-DesktopPet"      # generic: never leaks who the user is
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
IPGEO_URL = "https://ipapi.co/json/"
HTTP_TIMEOUT_S = 8.0
POLL_MS = 30 * 60 * 1000                 # weather moves slowly: fetch twice an hour

HOT_C = 34.0
COLD_C = 3.0

CLEAR, CLOUDY, FOG, RAIN, SNOW, THUNDER = "clear", "cloudy", "fog", "rain", "snow", "thunder"

# WMO weather codes (Open-Meteo `weather_code`) -> a broad category.
_SNOW = frozenset({71, 73, 75, 77, 85, 86})
_RAIN = frozenset({51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82})
_THUNDER = frozenset({95, 96, 99})
_FOG = frozenset({45, 48})
_CLOUDY = frozenset({1, 2, 3})

WEATHER_REMARKS = {
    CLEAR: ("clear skies out there ☀️", "what a lovely day 🌤️", "sunshine! 😺"),
    CLOUDY: ("a bit cloudy today ☁️", "grey skies out 🌥️", "overcast out there ☁️"),
    FOG: ("foggy out there 🌫️", "can't see much outside 🌫️"),
    RAIN: ("looks like rain 🌧️", "it's wet out — stay cosy ☔", "pitter-patter outside 🌧️"),
    SNOW: ("it's snowing! ❄️", "snow out there ⛄", "brr, snowy ❄️"),
    THUNDER: ("storm brewing out there ⛈️", "thunder outside! ⚡", "wild weather out there ⛈️"),
    "hot": ("phew, it's hot out 🥵", "scorching today ☀️🔥", "stay hydrated! 🥤"),
    "cold": ("brr, freezing out 🥶", "bundle up, it's cold 🧣", "chilly out there ❄️"),
}


def condition(code: int) -> str:
    """A WMO weather code mapped to a broad category."""
    if code in _THUNDER:
        return THUNDER
    if code in _SNOW:
        return SNOW
    if code in _RAIN:
        return RAIN
    if code in _FOG:
        return FOG
    if code in _CLOUDY:
        return CLOUDY
    return CLEAR                         # 0 (clear) and anything unrecognised


CONDITION_LABELS = {CLEAR: "Clear", CLOUDY: "Cloudy", FOG: "Fog",
                    RAIN: "Rain", SNOW: "Snow", THUNDER: "Thunderstorm"}
CONDITION_EMOJI = {CLEAR: "☀️", CLOUDY: "☁️", FOG: "🌫️",
                   RAIN: "🌧️", SNOW: "❄️", THUNDER: "⛈️"}


def condition_label(code: int) -> str:
    return CONDITION_LABELS[condition(code)]


def condition_emoji(code: int) -> str:
    return CONDITION_EMOJI[condition(code)]


def remark_for(code: int, temp_c: float | None = None) -> str:
    """A friendly line for the current weather. On a plain clear/cloudy day a very hot or very
    cold temperature changes what the pet says."""
    cat = condition(code)
    if cat in (CLEAR, CLOUDY) and temp_c is not None:
        if temp_c >= HOT_C:
            cat = "hot"
        elif temp_c <= COLD_C:
            cat = "cold"
    return random.choice(WEATHER_REMARKS[cat])


# -- response parsing (pure, unit-tested) ----------------------------------------------
def parse_current(obj: dict) -> tuple[int, float | None] | None:
    """(weather_code, temperature_c) from an Open-Meteo forecast response, or None."""
    cur = obj.get("current") if isinstance(obj, dict) else None
    if not isinstance(cur, dict) or cur.get("weather_code") is None:
        return None
    try:
        code = int(cur["weather_code"])
    except (TypeError, ValueError):
        return None
    temp = cur.get("temperature_2m")
    try:
        temp_c = None if temp is None else float(temp)
    except (TypeError, ValueError):
        temp_c = None
    return code, temp_c


def parse_geocode(obj: dict) -> tuple[float, float, str] | None:
    """(lat, lon, name) of the first match from an Open-Meteo geocoding response, or None."""
    results = obj.get("results") if isinstance(obj, dict) else None
    if not results:
        return None
    r = results[0]
    try:
        return float(r["latitude"]), float(r["longitude"]), str(r.get("name", ""))
    except (KeyError, TypeError, ValueError):
        return None


def parse_ipgeo(obj: dict) -> tuple[float, float, str] | None:
    """(lat, lon, name) from an ipapi.co response, or None."""
    if not isinstance(obj, dict):
        return None
    try:
        lat, lon = float(obj["latitude"]), float(obj["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    return lat, lon, str(obj.get("city") or obj.get("region") or "")


# -- HTTP (thin wrappers; fail quietly) ------------------------------------------------
def _get_json(url: str, params: dict | None = None, timeout: float = HTTP_TIMEOUT_S) -> dict | None:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:   # noqa: S310 (https only)
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        log.debug("weather request failed: %s", url.split("?", 1)[0], exc_info=True)
        return None


def geocode(city: str) -> tuple[float, float, str] | None:
    obj = _get_json(GEOCODE_URL, {"name": city, "count": 1})
    return parse_geocode(obj) if obj else None


def detect_location() -> tuple[float, float, str] | None:
    obj = _get_json(IPGEO_URL)
    return parse_ipgeo(obj) if obj else None


def fetch(lat: float, lon: float) -> tuple[int, float | None] | None:
    obj = _get_json(FORECAST_URL, {"latitude": round(lat, 3), "longitude": round(lon, 3),
                                   "current": "temperature_2m,weather_code"})
    return parse_current(obj) if obj else None


class WeatherService(QObject):
    """Polls the weather off the UI thread and emits `report(code, temp_c)` when the weather
    category changes (temp_c is NaN when unknown)."""

    report = Signal(int, float)
    _fetched = Signal(object, object)    # (loc, result), hops a worker thread back to the UI thread

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._enabled = False
        self._auto = False
        self._city = ""
        self._loc: tuple[float, float, str] | None = None
        self._last_condition: str | None = None
        self._last: tuple[int, float | None, str] | None = None   # (code, temp, place) for the panel
        self._busy = False
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._fetched.connect(self._done)

    def configure(self, enabled: bool, auto: bool, city: str) -> None:
        city = (city or "").strip()
        if (enabled, auto, city) != (self._enabled, self._auto, self._city):
            self._loc = None                 # location inputs changed: re-resolve
            self._last_condition = None      # ...and let the next reading speak up
            self._last = None
        self._enabled, self._auto, self._city = enabled, auto, city
        if not enabled:
            self._last = None
            self._timer.stop()
            return
        self._timer.start()
        QTimer.singleShot(0, self._poll)     # fetch soon after turning on

    def stop(self) -> None:
        self._timer.stop()

    def current(self) -> tuple[int, float | None, str] | None:
        """Latest (weather_code, temp_c, place) for the stats panel, or None when off/not yet known."""
        return self._last

    def _poll(self) -> None:
        if not self._enabled or self._busy or (not self._auto and not self._city):
            return
        self._busy = True
        auto, city, loc = self._auto, self._city, self._loc
        threading.Thread(target=self._work, args=(auto, city, loc), daemon=True).start()

    def _work(self, auto: bool, city: str, loc: tuple | None) -> None:
        if loc is None:
            loc = detect_location() if auto else geocode(city)
        result = fetch(loc[0], loc[1]) if loc else None
        self._fetched.emit(loc, result)      # queued -> _done runs on the UI thread

    def _done(self, loc: tuple | None, result: tuple | None) -> None:
        self._busy = False
        if loc is not None:
            self._loc = loc
        if result is None:
            return
        code, temp = result
        place = loc[2] if loc else ""
        self._last = (int(code), temp, place)
        cat = condition(code)
        if cat != self._last_condition:
            self._last_condition = cat
            self.report.emit(int(code), float(temp) if temp is not None else math.nan)
