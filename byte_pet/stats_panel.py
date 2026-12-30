"""Stats popup near the pet, styled as a Windows 11 Fluent widget: a light card with circular
ring gauges for Food / Happy / Energy, a CPU / Memory mini-card, a weather card, and Feed / Play /
Sleep buttons. Kept compact. Design values (colours, radii, spacing) follow the Fluent mockup."""
from __future__ import annotations

import time
from typing import Callable

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from . import weather
from .needs import FULL_AT

INK = "#1b1b1f"
MUTED = "#5d6470"
RING_SPECS = (
    ("hunger", "Food", "#f3e4d2", "#e8820c"),
    ("happiness", "Happy", "#f6dde6", "#d6336c"),
    ("energy", "Energy", "#d9e8f3", "#0a7bc2"),
)
SYS_SPECS = (("cpu", "CPU", "#e8820c"), ("ram", "Memory", "#0a7bc2"))
RING_SIZE = 44

STYLE = f"""
#panel {{ background: rgba(251,252,254,0.97); border: 1px solid rgba(0,0,0,0.07);
          border-radius: 12px; }}
QLabel {{ color: {INK}; font-family: "Segoe UI Variable","Segoe UI",sans-serif; font-size: 11px; }}
#title {{ font-size: 14px; font-weight: 600; }}
#sub {{ color: {MUTED}; font-size: 11px; }}
#tile {{ background: #fde7cf; border-radius: 9px; font-size: 20px; }}
#more {{ border: 0; background: transparent; color: {MUTED}; font-size: 17px; font-weight: 700;
         border-radius: 6px; }}
#more:hover {{ background: #eef1f6; }}
#syscard {{ background: #f2f4f8; border-radius: 8px; }}
#weathercard {{ background: #eaf3fc; border-radius: 8px; }}
#wicon {{ font-size: 20px; }}
#wtemp {{ font-size: 20px; font-weight: 600; }}
#wcond {{ font-size: 12px; font-weight: 600; }}
#btnrow {{ border: 1px solid #d5dae2; border-radius: 8px; background: #ffffff; }}
QPushButton#act {{ border: 0; background: transparent; font-size: 12px; font-weight: 600;
                   color: {INK}; }}
QPushButton#act:hover {{ background: #f2f4f8; }}
QPushButton#act:disabled {{ color: #aab0ba; background: transparent; }}
"""


def format_age(days: float) -> str:
    if days < 1 / 24:
        return f"{max(1, int(days * 24 * 60))} min"
    if days < 1:
        return f"{int(days * 24)} h"
    return f"day {int(days)}"


class RingGauge(QWidget):
    """A circular progress ring with the value in the middle (0..100)."""

    def __init__(self, track: str, arc: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._track = QColor(track)
        self._arc = QColor(arc)
        self._value = 0.0
        self.setFixedSize(RING_SIZE, RING_SIZE)

    @property
    def value(self) -> int:
        return round(self._value)

    def set_value(self, value: float) -> None:
        self._value = max(0.0, min(100.0, value))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(4, 4, self.width() - 8, self.height() - 8)
        pen = QPen()
        pen.setWidthF(4.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setColor(self._track)
        p.setPen(pen)
        p.drawArc(rect, 0, 360 * 16)
        if self._value > 0:
            pen.setColor(self._arc)
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, -int(360 * self._value / 100 * 16))   # from top, clockwise
        font = QFont()
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor(INK))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(round(self._value)))
        p.end()


class StatsPanel(QWidget):
    def __init__(self, needs_provider: Callable[[], object],
                 sad_provider: Callable[[], bool] = lambda: False,
                 name_provider: Callable[[], str] = lambda: "Miso",
                 system_provider: Callable[[], tuple[float | None, float | None]] | None = None,
                 weather_provider: Callable[[], tuple | None] | None = None,
                 on_feed: Callable[[], None] | None = None,
                 on_play: Callable[[], None] | None = None,
                 on_sleep: Callable[[], None] | None = None,
                 settings_action: Callable[[], None] | None = None) -> None:
        super().__init__(None, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self._needs = needs_provider
        self._sad = sad_provider
        self._name = name_provider
        self._system = system_provider
        self._weather = weather_provider
        self._actions = {"Feed": on_feed, "Play": on_play, "Sleep": on_sleep}
        self._settings_action = settings_action
        self._play_menu = None     # if set, the Play button opens the play flyout instead

        frame = QFrame(self)
        frame.setObjectName("panel")
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(22)
        shadow.setOffset(0, 7)
        shadow.setColor(QColor(30, 45, 70, 46))
        frame.setGraphicsEffect(shadow)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 10, 14, 16)
        outer.addWidget(frame)

        card = QVBoxLayout(frame)
        card.setContentsMargins(12, 12, 12, 12)
        card.setSpacing(9)

        card.addLayout(self._build_header(name_provider()))
        card.addLayout(self._build_rings())
        card.addWidget(self._build_syscard())
        card.addWidget(self._build_weathercard())
        card.addWidget(self._build_buttons())

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)

    # -- construction helpers -------------------------------------------------------------
    def _build_header(self, name: str) -> QHBoxLayout:
        head = QHBoxLayout()
        head.setSpacing(9)
        tile = QLabel("🐱")
        tile.setObjectName("tile")
        tile.setFixedSize(36, 36)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.title = QLabel(name)
        self.title.setObjectName("title")
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("sub")
        col.addWidget(self.title)
        col.addWidget(self.subtitle)
        self.more = QPushButton("⋯")
        self.more.setObjectName("more")
        self.more.setFixedSize(28, 28)
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.setToolTip("Settings")
        self.more.clicked.connect(self._open_settings)
        head.addWidget(tile)
        head.addLayout(col, 1)
        head.addWidget(self.more, 0, Qt.AlignmentFlag.AlignTop)
        return head

    def _build_rings(self) -> QHBoxLayout:
        rings = QHBoxLayout()
        rings.setSpacing(6)
        self.rings: dict[str, RingGauge] = {}
        for key, label, track, arc in RING_SPECS:
            col = QVBoxLayout()
            col.setSpacing(2)
            gauge = RingGauge(track, arc)
            cap = QLabel(label)
            cap.setObjectName("sub")
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(gauge, 0, Qt.AlignmentFlag.AlignCenter)
            col.addWidget(cap, 0, Qt.AlignmentFlag.AlignCenter)
            rings.addLayout(col, 1)
            self.rings[key] = gauge
        return rings

    def _build_syscard(self) -> QFrame:
        self.syscard = QFrame()
        self.syscard.setObjectName("syscard")
        v = QVBoxLayout(self.syscard)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)
        self.sys_bars: dict[str, QProgressBar] = {}
        self.sys_values: dict[str, QLabel] = {}
        for key, label, arc in SYS_SPECS:
            row = QHBoxLayout()
            row.setSpacing(8)
            lab = QLabel(label)
            lab.setObjectName("sub")
            lab.setFixedWidth(48)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            bar.setFixedHeight(4)
            bar.setStyleSheet("QProgressBar { background: #dde3ea; border: 0; border-radius: 2px; }"
                              f"QProgressBar::chunk {{ background: {arc}; border-radius: 2px; }}")
            val = QLabel("—")
            val.setObjectName("sub")
            val.setFixedWidth(32)
            val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(lab)
            row.addWidget(bar, 1)
            row.addWidget(val)
            v.addLayout(row)
            self.sys_bars[key], self.sys_values[key] = bar, val
        return self.syscard

    def _build_weathercard(self) -> QFrame:
        self.weathercard = QFrame()
        self.weathercard.setObjectName("weathercard")
        wl = QHBoxLayout(self.weathercard)
        wl.setContentsMargins(10, 8, 10, 8)
        wl.setSpacing(10)
        self.w_icon = QLabel("☀️")
        self.w_icon.setObjectName("wicon")
        self.w_temp = QLabel("—°")
        self.w_temp.setObjectName("wtemp")
        text = QVBoxLayout()
        text.setSpacing(1)
        self.w_cond = QLabel("")
        self.w_cond.setObjectName("wcond")
        self.w_place = QLabel("")
        self.w_place.setObjectName("sub")
        text.addWidget(self.w_cond)
        text.addWidget(self.w_place)
        wl.addWidget(self.w_icon)
        wl.addWidget(self.w_temp)
        wl.addLayout(text, 1)
        return self.weathercard

    def _build_buttons(self) -> QFrame:
        self.btnrow = QFrame()
        self.btnrow.setObjectName("btnrow")
        row = QHBoxLayout(self.btnrow)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._buttons: dict[str, QPushButton] = {}
        for i, name in enumerate(("Feed", "Play", "Sleep")):
            if i:
                sep = QFrame()
                sep.setFrameShape(QFrame.Shape.VLine)
                sep.setStyleSheet("color: #d5dae2;")
                row.addWidget(sep)
            b = QPushButton(name)
            b.setObjectName("act")
            b.setFixedHeight(30)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, key=name: self._do(key))
            row.addWidget(b, 1)
            self._buttons[name] = b
        if not any(self._actions.values()):
            self.btnrow.hide()
        return self.btnrow

    # -- wiring ---------------------------------------------------------------------------
    def set_system_provider(self, provider: Callable[[], tuple[float | None, float | None]]) -> None:
        self._system = provider

    def set_weather_provider(self, provider: Callable[[], tuple | None]) -> None:
        self._weather = provider

    def set_settings_action(self, action: Callable[[], None]) -> None:
        self._settings_action = action

    def set_play_menu_action(self, action: Callable[[], None]) -> None:
        self._play_menu = action

    def _open_settings(self) -> None:
        self.hide()                      # the popup would close on focus-out anyway
        if self._settings_action is not None:
            self._settings_action()

    def _do(self, key: str) -> None:
        if key == "Play" and self._play_menu is not None:   # open the play flyout, not chase
            self.hide()
            # Defer to the next tick: opening another Qt.Popup synchronously lets this click's
            # mouse-release reach it as an outside click and collapse it immediately.
            QTimer.singleShot(0, self._play_menu)
            return
        action = self._actions.get(key)
        if action is not None:
            action()
            self.refresh()

    # -- refresh --------------------------------------------------------------------------
    def refresh(self) -> None:
        n = self._needs()
        state = ("a ghost" if n.ghost else "asleep" if n.asleep else "tired" if n.tired
                 else "hungry" if n.hungry else "sad" if self._sad() else "happy" if n.happy else "ok")
        self.title.setText(self._name())
        self.subtitle.setText(f"{state} · {n.stage} · {format_age(n.age_days(time.time()))}")
        for key, gauge in self.rings.items():
            gauge.set_value(getattr(n, key))
        if "Sleep" in self._buttons:
            self._buttons["Sleep"].setText("Wake" if n.asleep else "Sleep")
        if "Feed" in self._buttons:
            self._buttons["Feed"].setEnabled(n.hunger < FULL_AT and not n.ghost)
        self._refresh_system()
        self._refresh_weather()

    def _refresh_system(self) -> None:
        stats = self._system() if self._system else None
        if stats is None:
            self.syscard.hide()
            for key in self.sys_values:
                self.sys_values[key].setText("—")
            return
        self.syscard.show()
        for key, value in zip(("cpu", "ram"), stats):
            if value is None:
                self.sys_bars[key].setValue(0)
                self.sys_values[key].setText("—")
            else:
                self.sys_bars[key].setValue(round(value))
                self.sys_values[key].setText(f"{round(value)}%")

    def _refresh_weather(self) -> None:
        w = self._weather() if self._weather else None
        if w is None:
            self.weathercard.hide()
            return
        code, temp, place = w
        self.weathercard.show()
        self.w_icon.setText(weather.condition_emoji(code))
        self.w_temp.setText("—°" if temp is None else f"{round(temp)}°")
        self.w_cond.setText(weather.condition_label(code))
        self.w_place.setText(place or "")

    def show_near(self, anchor: QRect) -> None:
        """Show above `anchor` (the pet's window rect), kept inside the anchor's screen."""
        self.refresh()
        self.adjustSize()
        screen = QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = anchor.center().x() - self.width() // 2
        y = anchor.top() - self.height() - 4
        if y < area.top():
            y = anchor.bottom() + 4
        x = max(area.left() + 4, min(x, area.right() - self.width() - 4))
        y = max(area.top() + 4, min(y, area.bottom() - self.height() - 4))
        self.move(QPoint(x, y))
        self.show()
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()
