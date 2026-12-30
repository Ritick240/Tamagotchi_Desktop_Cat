"""Where the pet can stand: the ground of each monitor and the title bars of visible windows.

Ground: the work area (Qt's `availableGeometry`) excludes the taskbar, so its bottom edge is the
top of a bottom taskbar, and the screen's bottom edge when the taskbar is on the top/left/right
or auto-hidden. That single rule covers every taskbar position.

Window surfaces: top edges of visible top-level windows (EnumWindows, which walks in Z-order,
top first), with the parts covered by windows above them removed. Win32 reports physical
pixels; everything here is converted to Qt logical pixels.
"""
from __future__ import annotations

import ctypes
import logging
import os
import time
from ctypes import wintypes
from dataclasses import dataclass

import psutil
from PySide6.QtCore import QObject, QPoint, QRect, Signal
from PySide6.QtGui import QGuiApplication, QScreen

from .physics import Bounds, Surface

log = logging.getLogger(__name__)

ENUM_MIN_INTERVAL_S = 0.2      # never enumerate windows more than 5x per second
MIN_SURFACE_WIDTH = 40         # logical px; narrower window tops aren't worth standing on
SKIP_CLASSES = frozenset({
    "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW",
    "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland",
    "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow",
})


@dataclass(frozen=True)
class Ground:
    """A horizontal walkable line in logical px: x in [left, right), feet on row `y`'s top edge."""
    left: int
    right: int
    y: int

    def as_surface(self) -> Surface:
        return Surface(self.left, self.right, self.y, None)


@dataclass(frozen=True)
class ScreenMap:
    """One monitor: logical geometry and its device pixel ratio.

    Qt keeps a screen's top-left at its native (physical) position and scales only the size,
    so physical -> logical is `origin + (p - origin) / dpr` on the screen that contains p.
    """
    x: int
    y: int
    w: int
    h: int
    dpr: float

    def contains_phys(self, px: float, py: float) -> bool:
        return (self.x <= px < self.x + self.w * self.dpr
                and self.y <= py < self.y + self.h * self.dpr)


# -- pure geometry (unit-tested) -------------------------------------------------------
def ground_for_work_area(x: int, y: int, w: int, h: int) -> Ground:
    """Ground line for a work area: its bottom edge (the first row below the work area)."""
    return Ground(left=x, right=x + w, y=y + h)


def window_y_for(ground_y: int, sprite_ground_y: int, scale: float) -> int:
    """Window top so that sprite row `sprite_ground_y` (scaled) lands on `ground_y`."""
    return ground_y - round(sprite_ground_y * scale)


def phys_to_logical(px: float, py: float, screens: list[ScreenMap]) -> tuple[float, float]:
    for s in screens:
        if s.contains_phys(px, py):
            return s.x + (px - s.x) / s.dpr, s.y + (py - s.y) / s.dpr
    return px, py  # off every screen: best effort (identical when dpr == 1)


def ground_at(grounds: list[Surface], x: float, y: float | None = None) -> Surface | None:
    """The screen ground under column `x` (the one at/just below feet `y` when monitors overlap).

    Falls back to the horizontally nearest ground when `x` lands in a dead zone between monitors,
    so the pet never teleports to the primary screen on an offset or stacked layout.
    """
    here = [g for g in grounds if g.left <= x < g.right]
    if here:
        if y is None:
            return min(here, key=lambda g: g.y)       # topmost ground at this column
        below = [g for g in here if g.y >= y] or here
        return min(below, key=lambda g: g.y)          # nearest ground at or below the feet
    if not grounds:
        return None
    return min(grounds, key=lambda g: min(abs(x - g.left), abs(x - g.right)))


def adjacent_ground(grounds: list[Surface], surface: Surface, direction: int,
                    max_gap: float = 2.0, max_step: float = 48.0) -> Surface | None:
    """A screen ground that continues past `surface`'s edge in `direction` (+1 right, -1 left).

    Lets a grounded pet step from one monitor onto a contiguous neighbour at a similar height
    instead of turning around at the screen edge. Returns None when there is no such neighbour.
    """
    best: Surface | None = None
    best_gap = max_gap
    for g in grounds:
        if g.left == surface.left and g.right == surface.right and g.y == surface.y:
            continue                                   # the surface itself
        gap = (g.left - surface.right) if direction > 0 else (surface.left - g.right)
        if abs(gap) <= best_gap and abs(g.y - surface.y) <= max_step:
            best, best_gap = g, abs(gap)
    return best


def ground_span(grounds: list[Surface], x: float, y: float,
                max_gap: float = 2.0, max_step: float = 1.0) -> tuple[float, float]:
    """Left/right of the run of contiguous, same-height screen grounds covering column `x`.

    Abutting monitors at the same height form one continuous floor; merging them lets the pet
    walk across the seam instead of jumping the sprite-width dead zone the per-screen half-width
    margins would otherwise leave right at the boundary. `max_step` keeps the merge to grounds at
    (essentially) the same y; stepped-height neighbours are left to `adjacent_ground`.
    """
    if not grounds:
        return x, x
    at = [g for g in grounds if g.left <= x < g.right and abs(g.y - y) <= max_step]
    cur = min(at, key=lambda g: g.y) if at else min(
        grounds, key=lambda g: min(abs(x - g.left), abs(x - g.right)))
    left, right, cy = float(cur.left), float(cur.right), cur.y
    same = [g for g in grounds if abs(g.y - cy) <= max_step]
    changed = True
    while changed:
        changed = False
        for g in same:
            if g.left < left and g.right >= left - max_gap:      # abuts/overlaps on the left
                left, changed = float(g.left), True
            if g.right > right and g.left <= right + max_gap:    # abuts/overlaps on the right
                right, changed = float(g.right), True
    return left, right


def subtract_intervals(lo: float, hi: float, cuts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """[lo, hi] minus the union of `cuts` (open intervals), as sorted closed pieces."""
    pieces = [(lo, hi)]
    for c_lo, c_hi in cuts:
        nxt: list[tuple[float, float]] = []
        for a, b in pieces:
            if c_hi <= a or c_lo >= b:
                nxt.append((a, b))
                continue
            if c_lo > a:
                nxt.append((a, c_lo))
            if c_hi < b:
                nxt.append((c_hi, b))
        pieces = nxt
    return pieces


def visible_top_segments(windows: list[tuple[int, int, int, int, int]],
                         min_width: float = MIN_SURFACE_WIDTH) -> list[tuple[int, float, float, int]]:
    """Visible parts of each window's top edge, in the windows' own coordinates.

    `windows` is (hwnd, left, top, right, bottom) in Z-order, topmost first. A window's top edge
    is hidden where a window above it covers the title-bar row. Returns (hwnd, left, right, y).
    """
    out: list[tuple[int, float, float, int]] = []
    for i, (hwnd, l, t, r, b) in enumerate(windows):
        if r - l < min_width or b <= t:
            continue
        cuts = [(ol, orr) for (_h, ol, ot, orr, ob) in windows[:i] if ot <= t < ob]
        for a, c in subtract_intervals(float(l), float(r), cuts):
            if c - a >= min_width:
                out.append((hwnd, a, c, t))
    return out


def is_usable(s: Surface, grounds: list[tuple[Ground, int]], headroom: float) -> bool:
    """A window top is usable if it is above its screen's ground (not behind the taskbar) and
    leaves `headroom` px for the pet below the screen top (so a maximized window doesn't count).
    `grounds` is (ground, screen top) per screen."""
    mid = (s.left + s.right) / 2
    for g, top in grounds:
        if g.left <= mid < g.right:
            return s.y < g.y and s.y - headroom >= top
    return False


# -- Win32 ------------------------------------------------------------------------------
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dwmapi = ctypes.WinDLL("dwmapi")
_DWMWA_EXTENDED_FRAME_BOUNDS = 9
_DWMWA_CLOAKED = 14
_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_APPWINDOW = 0x00040000
_WS_EX_NOACTIVATE = 0x08000000

_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsIconic.argtypes = [wintypes.HWND]
_user32.IsWindow.argtypes = [wintypes.HWND]
_user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.GetWindowLongW.restype = ctypes.c_long
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

_OWN_PID = os.getpid()


def _is_cloaked(hwnd: int) -> bool:
    val = wintypes.DWORD(0)
    hr = _dwmapi.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val))
    return hr == 0 and val.value != 0


def visible_frame(hwnd: int) -> tuple[int, int, int, int] | None:
    """Visible frame rect (physical px, without the invisible resize borders), or None."""
    rect = wintypes.RECT()
    hr = _dwmapi.DwmGetWindowAttribute(hwnd, _DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect),
                                       ctypes.sizeof(rect))
    if hr != 0 and not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def window_is_standable(hwnd: int) -> bool:
    """Visible, not minimized, not cloaked (e.g. on another virtual desktop)."""
    return (bool(_user32.IsWindow(hwnd)) and bool(_user32.IsWindowVisible(hwnd))
            and not _user32.IsIconic(hwnd) and not _is_cloaked(hwnd))


def enum_window_rects() -> list[tuple[int, int, int, int, int]]:
    """Candidate top-level windows in Z-order (topmost first): (hwnd, l, t, r, b) physical px."""
    out: list[tuple[int, int, int, int, int]] = []
    cls_buf = ctypes.create_unicode_buffer(64)
    pid = wintypes.DWORD()

    def cb(hwnd: int, _lparam: int) -> bool:
        if not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
            return True
        ex = _user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
        if (ex & _WS_EX_TOOLWINDOW) and not (ex & _WS_EX_APPWINDOW):
            return True
        if ex & _WS_EX_NOACTIVATE:
            return True
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == _OWN_PID:
            return True
        _user32.GetClassNameW(hwnd, cls_buf, 64)
        if cls_buf.value in SKIP_CLASSES or _user32.GetWindowTextLengthW(hwnd) == 0:
            return True
        if _is_cloaked(hwnd):
            return True
        rect = visible_frame(hwnd)
        if rect is not None and rect[2] > rect[0] and rect[3] > rect[1]:
            out.append((int(hwnd), *rect))
        return True

    _user32.EnumWindows(_WNDENUMPROC(cb), 0)
    return out


# -- Qt side ----------------------------------------------------------------------------
class World(QObject):
    """Tracks monitors and window surfaces; emits `changed` when screens or work areas change."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        app = QGuiApplication.instance()
        assert isinstance(app, QGuiApplication)
        app.screenAdded.connect(self._on_screen_added)
        app.screenRemoved.connect(lambda _s: self._on_screens_changed())
        app.primaryScreenChanged.connect(lambda _s: self._on_screens_changed())
        for s in QGuiApplication.screens():
            self._watch(s)
        self._surfaces: list[Surface] = []
        self._surfaces_at = -1e9
        self._screens: list[ScreenMap] = []
        self._grounds: list[tuple[Ground, int]] = []   # (ground, screen logical top)
        self._refresh_screens()

    # screens ------------------------------------------------------------------
    def _watch(self, screen: QScreen) -> None:
        screen.availableGeometryChanged.connect(lambda _r: self._on_screens_changed())
        screen.geometryChanged.connect(lambda _r: self._on_screens_changed())

    def _on_screen_added(self, screen: QScreen) -> None:
        self._watch(screen)
        self._on_screens_changed()

    def _on_screens_changed(self) -> None:
        self._refresh_screens()
        self.changed.emit()

    def _refresh_screens(self) -> None:
        self._screens = []
        self._grounds = []
        for s in QGuiApplication.screens():
            g = s.geometry()
            self._screens.append(ScreenMap(g.x(), g.y(), g.width(), g.height(), float(s.devicePixelRatio())))
            self._grounds.append((World.ground_of(s), g.y()))
        self._surfaces_at = -1e9
        # Screens/grounds only change here, but the ground query helpers run every frame; cache the
        # derived ground-Surface snapshot and bounding box so the hot path doesn't rebuild them.
        self._ground_surfaces = [g.as_surface() for g, _top in self._grounds]
        xs = [(m.x, m.x + m.w) for m in self._screens]
        ys = [(m.y, m.y + m.h) for m in self._screens]
        self._bounds = Bounds(min(a for a, _ in xs), min(a for a, _ in ys),
                              max(b for _, b in xs), max(b for _, b in ys))

    def bounds(self) -> Bounds:
        """Bounding box of all screens (logical px); cached, refreshed on a screen-config change."""
        return self._bounds

    def grounds(self) -> list[Surface]:
        return self._ground_surfaces

    @staticmethod
    def screen_at(x: int, y: int) -> QScreen:
        """Screen containing (x, y), falling back to the primary screen."""
        return QGuiApplication.screenAt(QPoint(x, y)) or QGuiApplication.primaryScreen()

    @staticmethod
    def ground_of(screen: QScreen) -> Ground:
        r: QRect = screen.availableGeometry()
        return ground_for_work_area(r.x(), r.y(), r.width(), r.height())

    @property
    def screens(self) -> list[ScreenMap]:
        return list(self._screens)

    def ground_below(self, x: float, y: float | None = None) -> Surface:
        g = ground_at(self._ground_surfaces, x, y)
        if g is not None:
            return g
        return World.ground_of(QGuiApplication.primaryScreen()).as_surface()

    def ground_span(self, x: float, y: float) -> tuple[float, float]:
        """Left/right of the continuous floor (contiguous same-height monitor grounds) under `x`."""
        return ground_span(self._ground_surfaces, x, y)

    def adjacent_ground(self, surface: Surface, direction: int) -> Surface | None:
        """Screen ground to step onto past `surface`'s `direction` edge, or None (window tops excluded)."""
        if surface is None or surface.hwnd is not None:
            return None
        return adjacent_ground(self._ground_surfaces, surface, direction)

    # windows -------------------------------------------------------------------
    def surfaces(self, headroom: float, force: bool = False) -> list[Surface]:
        """Screen grounds + visible window tops (logical px). Cached; refreshed at most 5x/s."""
        now = time.monotonic()
        if force or now - self._surfaces_at >= ENUM_MIN_INTERVAL_S:
            self._surfaces_at = now
            try:
                self._surfaces = self._window_surfaces(headroom)
            except Exception:  # never let Win32 hiccups kill the pet
                log.exception("window enumeration failed")
                self._surfaces = []
        return self.grounds() + self._surfaces

    def _window_surfaces(self, headroom: float) -> list[Surface]:
        out: list[Surface] = []
        for hwnd, l, r, y in visible_top_segments(enum_window_rects(), min_width=0):
            s = self._to_logical_surface(hwnd, l, r, y)
            if s.right - s.left >= MIN_SURFACE_WIDTH and self._usable(s, headroom):
                out.append(s)
        return out

    def _to_logical_surface(self, hwnd: int, l: float, r: float, y: float) -> Surface:
        lx, ly = phys_to_logical(l, y, self._screens)
        rx, _ = phys_to_logical(r - 1, y, self._screens)
        return Surface(lx, rx + 1, round(ly), hwnd)

    def _usable(self, s: Surface, headroom: float) -> bool:
        return is_usable(s, self._grounds, headroom)

    def window_surface(self, hwnd: int, headroom: float) -> Surface | None:
        """Current full top edge of one window (cheap, no enumeration), or None if not standable."""
        if not window_is_standable(hwnd):
            return None
        rect = visible_frame(hwnd)
        if rect is None:
            return None
        l, t, r, _b = rect
        s = self._to_logical_surface(hwnd, l, r, t)
        return s if self._usable(s, headroom) else None


# -- windows, input, foreground --------------------------------------------------------
class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.GetTickCount.restype = wintypes.DWORD


def window_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(128)
    _user32.GetClassNameW(hwnd, buf, 128)
    return buf.value


def foreground_window() -> int | None:
    h = _user32.GetForegroundWindow()
    return int(h) if h else None


def seconds_since_input() -> float:
    info = _LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not _user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return ((_kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0


# -- full-screen apps ---------------------------------------------------------------------
_GWL_STYLE = -16
_WS_CAPTION = 0x00C00000
_MONITOR_DEFAULTTONEAREST = 2


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


_user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.MonitorFromWindow.restype = wintypes.HMONITOR
_user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
_user32.IsZoomed.argtypes = [wintypes.HWND]
_shell32 = ctypes.WinDLL("shell32")
_QUNS_BUSY, _QUNS_RUNNING_D3D_FULL_SCREEN, _QUNS_PRESENTATION_MODE = 2, 3, 4


def covers_monitor(rect: tuple[int, int, int, int], monitor: tuple[int, int, int, int]) -> bool:
    """True if window rect (l, t, r, b) covers the whole monitor rect, taskbar included."""
    l, t, r, b = rect
    ml, mt, mr, mb = monitor
    return l <= ml and t <= mt and r >= mr and b >= mb


def is_fullscreen_window(rect: tuple[int, int, int, int], monitor: tuple[int, int, int, int],
                         maximized_with_caption: bool) -> bool:
    """A full-screen app covers its whole monitor. A plain maximized window only does that when
    the taskbar auto-hides, so a maximized window with a title bar doesn't count."""
    return covers_monitor(rect, monitor) and not maximized_with_caption


def _notification_state() -> int:
    state = ctypes.c_int(0)
    try:
        if _shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0:
            return state.value
    except (AttributeError, OSError):
        pass
    return 0


def _window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _monitor_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """(left, top, right, bottom) in physical px of the monitor `hwnd` is on."""
    mon = _user32.MonitorFromWindow(hwnd, _MONITOR_DEFAULTTONEAREST)
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    if not mon or not _user32.GetMonitorInfoW(mon, ctypes.byref(info)):
        return None
    m = info.rcMonitor
    return m.left, m.top, m.right, m.bottom


def foreground_fullscreen() -> bool:
    """A full-screen app (game, video, slideshow) is in the foreground."""
    if _notification_state() in (_QUNS_RUNNING_D3D_FULL_SCREEN, _QUNS_PRESENTATION_MODE):
        return True
    hwnd = _user32.GetForegroundWindow()
    if not hwnd or window_class(hwnd) in SKIP_CLASSES or _window_pid(hwnd) == _OWN_PID:
        return False
    rect = wintypes.RECT()
    if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    monitor = _monitor_rect(hwnd)
    if monitor is None:
        return False
    style = _user32.GetWindowLongW(hwnd, _GWL_STYLE)
    max_caption = bool(_user32.IsZoomed(hwnd)) and (style & _WS_CAPTION) == _WS_CAPTION
    return is_fullscreen_window((rect.left, rect.top, rect.right, rect.bottom), monitor,
                                max_caption)


def foreground_process_name() -> str:
    """Executable name of the foreground window's process ("" if unknown)."""
    hwnd = foreground_window()
    if not hwnd:
        return ""
    try:
        return psutil.Process(_window_pid(hwnd)).name()
    except Exception:
        return ""


def foreground_monitor_center() -> tuple[int, int] | None:
    """Centre (physical px) of the monitor the foreground window is on."""
    hwnd = foreground_window()
    m = _monitor_rect(hwnd) if hwnd else None
    return None if m is None else ((m[0] + m[2]) // 2, (m[1] + m[3]) // 2)
