"""Custom right-click flyouts, styled after the Windows 11 Fluent mockups.

`PetMenu` is the light care flyout: a header with need bars + Stats, a 2x2 grid of care tiles
(Feed / Play / Nap / Timer), a friend strip (Message / Poke / reactions, when chat is on), a
Do-not-disturb toggle and a Settings / Hide footer. Play and Timer open as in-place sub-pages, so
there are no fragile nested popups. `DebugMenu` is the dark animation/event flyout (Shift+right).

Both are Qt.Popup windows, so Windows closes them on an outside click or Esc automatically."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QLineEdit,
                               QProgressBar, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout,
                               QWidget)

from .fluent_widgets import ToggleSwitch

# (need attribute, track tint, fill) for the header bars
NEED_BARS = (("hunger", "#f3e4d2", "#e8820c"), ("happiness", "#f6dde6", "#d6336c"),
             ("energy", "#d9e8f3", "#0a7bc2"))

LIGHT_STYLE = """
#card { background: rgba(251,252,254,0.98); border: 1px solid rgba(0,0,0,0.08); border-radius: 10px; }
QLabel { color: #1b1b1f; font-family: "Segoe UI Variable","Segoe UI",sans-serif; font-size: 13px; }
#name { font-weight: 600; }
#muted { color: #5d6470; font-size: 11px; }
#tile { background: #f2f4f8; border: 0; border-radius: 8px; color: #1b1b1f; font-size: 11px; }
#tile:hover { background: #e9edf4; }
#tile:disabled { color: #9aa1ad; }
#iconbtn { border: 0; border-radius: 6px; background: transparent; color: #5d6470; font-size: 15px; }
#iconbtn:hover { background: #eef1f6; }
#tilehdr { background: #fde7cf; border-radius: 9px; font-size: 20px; }
#friend { background: #f7f3fd; border-radius: 8px; }
#friendbtn { background: #ffffff; border: 1px solid #e1d8f2; border-radius: 6px; color: #3a2d66;
             font-size: 12px; font-weight: 600; }
#friendbtn:hover { background: #f3eefc; }
#react { background: #ffffff; border: 1px solid #ece6f7; border-radius: 6px; font-size: 14px; }
#react:hover { background: #f3eefc; }
#row { border: 0; border-radius: 6px; background: transparent; color: #1b1b1f; font-size: 13px;
       text-align: left; padding: 0 8px; }
#row:hover { background: #eef3fa; }
#row:disabled { color: #9aa1ad; background: transparent; }
#sep { background: #e8ebf0; max-height: 1px; min-height: 1px; }
"""

DARK_STYLE = """
#card { background: #17191f; border: 1px solid #2c303a; border-radius: 10px; }
QLabel { color: #e6e8ee; font-family: "Segoe UI Variable","Segoe UI",sans-serif; font-size: 13px; }
#capt { color: #8b92a0; font-size: 11px; font-weight: 600; }
#event { background: #22252d; border: 0; border-radius: 6px; color: #e6e8ee; font-size: 12px;
         text-align: left; padding: 0 10px; }
#event:hover { background: #2a2e38; }
#filter { background: #22252d; border: 1px solid #343945; border-radius: 6px; }
QLineEdit { background: transparent; border: 0; color: #e6e8ee; font-family: "JetBrains Mono",
            Consolas, monospace; font-size: 12px; }
#group { color: #8ab4ff; font-size: 11px; font-weight: 600; }
#anim { background: #22252d; border: 1px solid #343945; border-radius: 5px; color: #d4d8e0;
        font-family: "JetBrains Mono", Consolas, monospace; font-size: 12px; padding: 0 8px; }
#anim:hover { background: #2a2e38; }
#foot { background: #1b1e25; border-top: 1px solid #262a33; }
#stop { background: #3a2226; border: 0; border-radius: 5px; color: #ff9da6; font-size: 12px;
        font-weight: 600; }
QScrollArea { border: 0; background: transparent; }
#animlist { background: transparent; }
"""


def _popup_at(widget: QWidget, anchor: QPoint) -> None:
    """Show `widget` near `anchor`, flipped to stay inside that point's screen."""
    widget.adjustSize()
    screen = QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
    area: QRect = screen.availableGeometry()
    x, y = anchor.x(), anchor.y()
    if x + widget.width() > area.right():
        x = max(area.left(), x - widget.width())
    if y + widget.height() > area.bottom():
        y = max(area.top(), y - widget.height())
    x = max(area.left(), min(x, area.right() - widget.width()))
    y = max(area.top(), min(y, area.bottom() - widget.height()))
    widget.move(QPoint(x, y))
    widget.show()
    widget.activateWindow()


@dataclass
class PetMenuHooks:
    needs: Callable[[], object]
    name: str
    friend: str
    feed: Callable[[], None]
    play: Callable[[], None]
    toggle_sleep: Callable[[], None]
    stats: Callable[[], None]
    settings: Callable[[], None]
    hide: Callable[[], None]
    revive: Callable[[], None]
    is_dnd: Callable[[], bool]
    dnd_reason: Callable[[], str]
    toggle_dnd: Callable[[], None]
    laser_active: Callable[[], bool]
    yarn_active: Callable[[], bool]
    yarn_available: Callable[[], bool]
    start_laser: Callable[[], None]
    start_yarn: Callable[[], None]
    start_minigame: Callable[[], None]
    stop_toy: Callable[[], None]
    timer_active: Callable[[], bool]
    timer_left: Callable[[], int]
    set_timer: Callable[[int], None]
    cancel_timer: Callable[[], None]
    timer_choices: tuple
    full_at: float
    play_min_energy: float
    chat_active: Callable[[], bool]
    chat_online: Callable[[], int]
    message: Callable[[], None]
    poke: Callable[[], None]
    emotes: tuple           # ((code, emoji), ...)
    emote: Callable[[str], None]


class PetMenu(QWidget):
    def __init__(self, hooks: PetMenuHooks, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.h = hooks
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(LIGHT_STYLE)
        self._card = QFrame(self)
        self._card.setObjectName("card")
        self._card.setFixedWidth(256)
        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setBlurRadius(28)
        self._shadow.setOffset(0, 10)
        self._shadow.setColor(QColor(30, 45, 70, 56))
        self._card.setGraphicsEffect(self._shadow)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 10, 16, 20)
        outer.addWidget(self._card)
        self.stack = QStackedWidget(self._card)
        root = QVBoxLayout(self._card)
        root.setContentsMargins(6, 6, 6, 6)
        root.addWidget(self.stack)

    # -- helpers --------------------------------------------------------------------------
    def _tile(self, icon: str, label: str, slot: Callable[[], None], *, enabled: bool = True,
              closes: bool = True) -> QPushButton:
        b = QPushButton(f"{icon}\n{label}")
        b.setObjectName("tile")
        b.setFixedHeight(56)
        b.setEnabled(enabled)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(self._run(slot, closes))
        return b

    def _rowbtn(self, text: str, slot: Callable[[], None], *, enabled: bool = True,
                closes: bool = True) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("row")
        b.setFixedHeight(36)
        b.setEnabled(enabled)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(self._run(slot, closes))
        return b

    def _run(self, slot: Callable[[], None], closes: bool) -> Callable[[], None]:
        def go() -> None:
            if closes:
                self.hide()
            slot()
        return go

    def _goto(self, index: int) -> None:
        # The popup keeps a fixed height (set in _rebuild) so navigating between pages never
        # resizes it. A plain page swap under the drop-shadow effect still leaves the new page
        # blank until a mouse event, so invalidate the effect and repaint the card right away.
        self.stack.setCurrentIndex(index)
        self._shadow.update()   # invalidate the drop-shadow's cached source (the page changed)
        self.repaint()          # synchronous repaint of the card + new page, so neither stays blank

    # -- pages ----------------------------------------------------------------------------
    def _rebuild(self) -> None:
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()
        pages = (self._main_page(), self._play_page(), self._timer_page())
        for page in pages:
            self.stack.addWidget(page)
        # Fix the height to the tallest page so switching pages never resizes the popup.
        self.stack.setFixedHeight(max(p.sizeHint().height() for p in pages))

    def _main_page(self) -> QWidget:
        n = self.h.needs()
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)

        # header
        head = QHBoxLayout()
        head.setContentsMargins(6, 6, 6, 8)
        head.setSpacing(10)
        tile = QLabel("🐱")
        tile.setObjectName("tilehdr")
        tile.setFixedSize(36, 36)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col = QVBoxLayout()
        col.setSpacing(5)
        state = self._state_word(n)
        who = QLabel(f'{self.h.name} <span id="muted" style="color:#5d6470">· {state}</span>')
        who.setObjectName("name")
        who.setTextFormat(Qt.TextFormat.RichText)
        col.addWidget(who)
        if not n.ghost:
            bars = QHBoxLayout()
            bars.setSpacing(4)
            for attr, track, fill in NEED_BARS:
                bars.addWidget(self._bar(track, fill, getattr(n, attr)))
            col.addLayout(bars)
        head.addWidget(tile)
        head.addLayout(col, 1)
        stats = QPushButton("📊")
        stats.setObjectName("iconbtn")
        stats.setFixedSize(30, 30)
        stats.setToolTip("Stats")
        stats.setCursor(Qt.CursorShape.PointingHandCursor)
        stats.clicked.connect(self._run(self.h.stats, True))
        head.addWidget(stats, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(head)

        if n.ghost:                           # ghost: only revive + settings/hide
            v.addWidget(self._rowbtn(f"✨  Revive {self.h.name}", self.h.revive))
            v.addLayout(self._footer())
            return page

        # care tiles
        full = n.hunger >= self.h.full_at
        tired = n.energy < self.h.play_min_energy or n.tired
        grid = QHBoxLayout()
        grid.setSpacing(4)
        grid.addWidget(self._tile("🍽", "Full" if full else "Feed", self.h.feed, enabled=not full))
        grid.addWidget(self._tile("▶", "Play ›", lambda: self._goto(1), enabled=not tired,
                                  closes=False))
        grid.addWidget(self._tile("🌙", "Wake" if n.asleep else "Nap", self.h.toggle_sleep))
        grid.addWidget(self._tile("⏱", "Timer ›", lambda: self._goto(2), closes=False))
        v.addLayout(grid)

        if self.h.chat_active():
            v.addWidget(self._friend_strip())

        v.addWidget(self._hline())
        v.addLayout(self._dnd_row())
        v.addLayout(self._footer())
        return page

    def _friend_strip(self) -> QFrame:
        box = QFrame()
        box.setObjectName("friend")
        v = QVBoxLayout(box)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(6)
        others = max(0, self.h.chat_online() - 1)
        status = QLabel(f"● {others} friend{'s' if others != 1 else ''} online"
                        if others else "● waiting for a friend")
        status.setStyleSheet("color: #5b4a86; font-size: 11px;")
        v.addWidget(status)
        line = QHBoxLayout()
        line.setSpacing(4)
        msg = QPushButton("💬  Message")
        msg.setObjectName("friendbtn")
        msg.setFixedHeight(32)
        msg.setCursor(Qt.CursorShape.PointingHandCursor)
        msg.clicked.connect(self._run(self.h.message, True))
        poke = QPushButton("Poke")
        poke.setObjectName("friendbtn")
        poke.setFixedHeight(32)
        poke.setCursor(Qt.CursorShape.PointingHandCursor)
        poke.clicked.connect(self._run(self.h.poke, True))
        line.addWidget(msg, 1)
        line.addWidget(poke, 1)
        v.addLayout(line)
        reacts = QHBoxLayout()
        reacts.setSpacing(4)
        for code, emoji in self.h.emotes:
            r = QPushButton(emoji)
            r.setObjectName("react")
            r.setFixedHeight(30)
            r.setToolTip(f"Send {code}")
            r.setCursor(Qt.CursorShape.PointingHandCursor)
            r.clicked.connect(self._run(lambda c=code: self.h.emote(c), True))
            reacts.addWidget(r, 1)
        v.addLayout(reacts)
        return box

    def _dnd_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(6, 0, 2, 0)
        row.setSpacing(8)
        reason = self.h.dnd_reason()
        text = "Do not disturb"
        if self.h.is_dnd() and reason and reason != "on":
            text = f"Do not disturb ({reason})"
        label = QLabel(f"🔕  {text}")
        toggle = ToggleSwitch()
        toggle.setChecked(self.h.is_dnd())
        toggle.clicked.connect(self._run(self.h.toggle_dnd, False))
        row.addWidget(label, 1)
        row.addWidget(toggle)
        return row

    def _footer(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(self._rowbtn("⚙  Settings", self.h.settings), 1)
        row.addWidget(self._rowbtn(f"🚫  Hide {self.h.name}", self.h.hide), 1)
        return row

    def _play_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        v.addWidget(self._rowbtn("‹  Play", lambda: self._goto(0), closes=False))
        v.addWidget(self._hline())
        v.addWidget(self._rowbtn("🔴  Laser pointer", self.h.start_laser))
        if self.h.yarn_available():
            v.addWidget(self._rowbtn("🧶  Yarn ball", self.h.start_yarn))
        v.addWidget(self._rowbtn("🐾  Chase my cursor", self.h.play))
        v.addWidget(self._rowbtn("🐟  Treat catch…", self.h.start_minigame))
        v.addWidget(self._hline())
        toy_on = self.h.laser_active() or self.h.yarn_active()
        v.addWidget(self._rowbtn("Put toys away", self.h.stop_toy, enabled=toy_on))
        return page

    def _timer_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        v.addWidget(self._rowbtn("‹  Timer", lambda: self._goto(0), closes=False))
        v.addWidget(self._hline())
        if self.h.timer_active():
            left = self.h.timer_left()
            v.addWidget(self._rowbtn(f"✕  Cancel timer ({left} min left)", self.h.cancel_timer))
            v.addWidget(self._hline())
        for m in self.h.timer_choices:
            v.addWidget(self._rowbtn(f"⏱  {m} minutes", lambda mm=m: self.h.set_timer(mm)))
        return page

    def _bar(self, track: str, fill: str, value: float) -> QProgressBar:
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setTextVisible(False)
        bar.setFixedHeight(4)
        bar.setValue(round(value))
        bar.setStyleSheet(f"QProgressBar {{ background: {track}; border: 0; border-radius: 2px; }}"
                          f"QProgressBar::chunk {{ background: {fill}; border-radius: 2px; }}")
        return bar

    def _hline(self) -> QFrame:
        line = QFrame()
        line.setObjectName("sep")
        return line

    @staticmethod
    def _state_word(n) -> str:
        return ("a ghost" if n.ghost else "asleep" if n.asleep else "tired" if n.tired
                else "hungry" if n.hungry else "content" if n.happy else "ok")

    def popup(self, anchor: QPoint) -> None:
        self._rebuild()
        self._goto(0)
        _popup_at(self, anchor)

    def popup_play(self, anchor: QPoint) -> None:
        """Open the flyout straight on its Play page (used by the stats panel's Play button)."""
        self._rebuild()
        self._goto(1)
        _popup_at(self, anchor)


@dataclass
class DebugMenuHooks:
    events: tuple                       # ((label, color, callback), ...)
    anim_names: Callable[[], list]
    play_anim: Callable[[str], None]
    stop_anim: Callable[[], None]


class DebugMenu(QWidget):
    def __init__(self, hooks: DebugMenuHooks, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.h = hooks
        self._query = ""
        self._playing = ""
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(DARK_STYLE)
        card = QFrame(self)
        card.setObjectName("card")
        card.setFixedWidth(356)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(32)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(10, 15, 30, 90))
        card.setGraphicsEffect(shadow)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 10, 16, 20)
        outer.addWidget(card)
        root = QVBoxLayout(card)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        cap1 = QLabel("TRIGGER AN EVENT")
        cap1.setObjectName("capt")
        cap1.setContentsMargins(12, 10, 12, 4)
        root.addWidget(cap1)
        grid_host = QWidget()
        grid = QHBoxLayout(grid_host)       # two columns
        grid.setContentsMargins(12, 0, 12, 0)
        grid.setSpacing(6)
        left = QVBoxLayout()
        right = QVBoxLayout()
        left.setSpacing(6)
        right.setSpacing(6)
        for i, (label, color, cb) in enumerate(hooks.events):
            btn = QPushButton(f"  {label}")
            btn.setObjectName("event")
            btn.setFixedHeight(36)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(self._run(cb))
            (left if i % 2 == 0 else right).addWidget(btn)
        grid.addLayout(left)
        grid.addLayout(right)
        root.addWidget(grid_host)

        cap2 = QLabel("PLAY AN ANIMATION")
        cap2.setObjectName("capt")
        cap2.setContentsMargins(12, 14, 12, 4)
        root.addWidget(cap2)
        wrap = QFrame()
        wrap.setObjectName("filter")
        wrap.setContentsMargins(8, 0, 8, 0)
        fh = QHBoxLayout(wrap)
        fh.setContentsMargins(8, 2, 8, 2)
        fh.addWidget(QLabel("🔍"))
        self._filter = QLineEdit()
        self._filter.setPlaceholderText("Filter, e.g. sleep")
        self._filter.textChanged.connect(self._on_query)
        fh.addWidget(self._filter, 1)
        filter_host = QWidget()
        fhost = QVBoxLayout(filter_host)
        fhost.setContentsMargins(12, 0, 12, 0)
        fhost.addWidget(wrap)
        root.addWidget(filter_host)

        self._list = QWidget()
        self._list.setObjectName("animlist")
        self._list_v = QVBoxLayout(self._list)
        self._list_v.setContentsMargins(12, 8, 12, 10)
        self._list_v.setSpacing(4)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFixedHeight(232)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(self._list)
        area.viewport().setStyleSheet("background: transparent;")
        root.addWidget(area)

        foot = QFrame()
        foot.setObjectName("foot")
        fr = QHBoxLayout(foot)
        fr.setContentsMargins(12, 8, 12, 8)
        fr.setSpacing(8)
        self._status = QLabel("Pick an animation")
        self._status.setStyleSheet("color: #c9cdd6; font-size: 12px;")
        stop = QPushButton("Stop")
        stop.setObjectName("stop")
        stop.setFixedHeight(28)
        stop.setCursor(Qt.CursorShape.PointingHandCursor)
        stop.clicked.connect(self._on_stop)
        fr.addWidget(self._status, 1)
        fr.addWidget(stop)
        root.addWidget(foot)

    def _run(self, cb: Callable[[], None]) -> Callable[[], None]:
        def go() -> None:
            self.hide()
            cb()
        return go

    def _on_query(self, text: str) -> None:
        self._query = text.strip().lower()
        self._fill_list()

    def _on_stop(self) -> None:
        self._playing = ""
        self._status.setText("Pick an animation")
        self.h.stop_anim()

    def _play(self, name: str) -> None:
        self._playing = name
        self._status.setText(f"Playing  {name}")
        self.h.play_anim(name)
        self._fill_list()

    def _fill_list(self) -> None:
        while self._list_v.count():
            item = self._list_v.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)        # detach now so it's gone immediately
                w.deleteLater()
        names = [n for n in self.h.anim_names() if not self._query or self._query in n.lower()]
        row = None
        flow = None
        for i, name in enumerate(names):
            if i % 4 == 0:
                row = QWidget()
                flow = QHBoxLayout(row)
                flow.setContentsMargins(0, 0, 0, 0)
                flow.setSpacing(4)
                self._list_v.addWidget(row)
            btn = QPushButton(name)
            btn.setObjectName("anim")
            btn.setFixedHeight(28)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if name == self._playing:
                btn.setStyleSheet("background:#8ab4ff; color:#17191f; border-color:#8ab4ff;")
            btn.clicked.connect(lambda _=False, nm=name: self._play(nm))
            flow.addWidget(btn)
        if flow is not None:
            flow.addStretch(1)
        self._list_v.addStretch(1)

    def popup(self, anchor: QPoint) -> None:
        self._filter.clear()
        self._query = ""
        self._playing = ""
        self._status.setText("Pick an animation")
        self._fill_list()
        _popup_at(self, anchor)
