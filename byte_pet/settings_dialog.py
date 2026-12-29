"""Settings dialog, styled as a Windows 11 Fluent window: a left tab rail (General / Habits /
Chat / Weather), a peach pet header with a per-tab quip, and Fluent rows — toggle switches,
segmented controls and behaviour chips. OK applies everything live and saves it."""
from __future__ import annotations

from dataclasses import replace
from typing import Callable

from PySide6.QtCore import QTime, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QAbstractSpinBox, QButtonGroup, QCheckBox, QDialog,
                               QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QScrollArea, QSlider, QSpinBox,
                               QStackedWidget, QTimeEdit, QVBoxLayout, QWidget)

from .fluent_widgets import SegmentedControl, ToggleSwitch
from .pet_chat import code_ok, new_code
from .settings import FRIEND_NAME, PET_NAME, SPEED_RANGE, VALID_FPS, VALID_SCALES, Settings

SCALE_LABELS = {1.0: "1×", 1.5: "1.5×", 2.0: "2×"}
# (setting, label, tooltip) for the Habits chips; {pet} / {friend} are filled in
BEHAVIOURS = (
    ("act_coffee", "Coffee breaks", "After 90 active minutes {pet} sips coffee and suggests a break."),
    ("act_reading", "Reading", "Now and then {pet} sits down with a little book."),
    ("act_music", "Music", "Headphones on while audio plays or a music app (Spotify, …) is "
                           "open; sometimes he dances."),
    ("act_watching", "Watch with me", "During a full-screen video {pet} sits in a corner with "
                                      "popcorn instead of hiding."),
    ("act_curious", "Curious", "{pet} looks at the cursor when it comes close."),
    ("act_startled", "Startled", "{pet} jumps when the cursor whizzes past or you click next to him."),
    ("act_bored", "Bored", "{pet} gets bored after a couple of quiet minutes."),
    ("act_scratch", "Scratching", "When {pet} stays bored he claws at the screen and leaves "
                                  "scratch marks for a while (at most every 30 minutes)."),
    ("act_apps", "App reactions", "{pet} says a little something when you switch to an editor, "
                                  "browser, terminal and other apps he knows."),
    ("system_alerts", "System alerts", "{pet} speaks up on a CPU or memory spike, when the battery "
                                       "drops below 10% on battery power, or when the network "
                                       "adapter goes down. Off by default."),
    ("friend_visits", "Friend visits", "{friend} drops by once or twice a day."),
    ("pet_can_die", "Pet can die", "If {pet} is neglected for a whole day he becomes a ghost "
                                   "(revive him from the tray). Off: he just stays sad."),
)
# (tab id, rail icon, rail label, header title, header quip)
TABS = (
    ("general", "⚙", "General", "General", "Make me look good. Not too fast, please."),
    ("habits", "✦", "Habits", "Habits", "Pick my hobbies. I promise to scratch politely."),
    ("chat", "💬", "Chat", "Pet chat", "Let me say hi to your friend’s pet!"),
    ("weather", "⛅", "Weather", "Weather", "I’ll tell you when to grab an umbrella."),
)

STYLE = """
QDialog { background: #f3f5f9; color: #1b1b1f; font-size: 12px;
          font-family: "Segoe UI Variable","Segoe UI",sans-serif; }
QLabel { color: #1b1b1f; }
#rail { background: #eef1f6; border-right: 1px solid #e1e5ec; }
QPushButton#tab { border: 0; border-radius: 8px; background: transparent; color: #4a5160;
                  font-size: 11px; font-weight: 600; padding: 6px 0; }
QPushButton#tab:checked { background: #ffffff; color: #005fb8; border-left: 3px solid #005fb8; }
#header { background: #fde7cf; border-radius: 10px; }
#headTitle { font-size: 14px; font-weight: 600; }
#headQuip { font-size: 12px; color: #6b4a2a; }
#card { background: #ffffff; border: 1px solid #e1e5ec; border-radius: 8px; }
#sep { background: #eef1f6; max-height: 1px; min-height: 1px; }
#note { color: #5d6470; font-size: 11px; }
#info { background: #e8f1fb; border-radius: 8px; color: #2b4462; font-size: 11px; }
#preview { background: #ffffff; border: 1px dashed #c9d3e0; border-radius: 8px; }
#seg { background: #eef1f6; border-radius: 6px; }
QPushButton#segbtn { border: 0; border-radius: 4px; background: transparent; color: #1b1b1f;
                     font-size: 12px; font-weight: 600; padding: 0 10px; }
QPushButton#segbtn:checked { background: #ffffff; }
QPushButton#chip { text-align: left; padding: 0 10px; border-radius: 8px; border: 1px solid #d5dae2;
                   background: #ffffff; color: #5d6470; font-size: 12px; font-weight: 600; }
QPushButton#chip:checked { background: #eaf2fc; border-color: #9cc3ec; color: #0b3d73; }
QPushButton#danger { color: #b42318; border: 1px solid #e4b9b9; border-radius: 6px;
                     background: #ffffff; font-size: 12px; font-weight: 600; padding: 0 14px; }
QLineEdit, QTimeEdit, QSpinBox { border: 1px solid #d5dae2; border-radius: 4px; padding: 2px 6px;
                                 background: #ffffff; min-height: 24px; }
QScrollArea { border: 0; background: transparent; }
#page { background: transparent; }
"""


class SettingsDialog(QDialog):
    applied = Signal(object, bool)     # (Settings, start_with_windows)

    def __init__(self, settings: Settings, start_with_windows: bool,
                 reset_pet: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{PET_NAME} settings")
        self.setStyleSheet(STYLE)
        self._settings = settings
        self._reset_pet = reset_pet

        self._build_fields(settings, start_with_windows)

        # tab rail + stacked pages
        rail = QWidget()
        rail.setObjectName("rail")
        rail.setFixedWidth(60)
        rail_v = QVBoxLayout(rail)
        rail_v.setContentsMargins(5, 6, 5, 6)
        rail_v.setSpacing(4)
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self.stack = QStackedWidget()
        pages = {"general": self._page_general, "habits": self._page_habits,
                 "chat": self._page_chat, "weather": self._page_weather}
        for i, (tid, icon, label, title, quip) in enumerate(TABS):
            btn = QPushButton(f"{icon}\n{label}")
            btn.setObjectName("tab")
            btn.setCheckable(True)
            btn.setFixedHeight(46)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, idx=i: self._select_tab(idx))
            self._tab_group.addButton(btn, i)
            rail_v.addWidget(btn)
            self.stack.addWidget(self._scroll(pages[tid]()))
        rail_v.addStretch(1)

        self.head_title = QLabel()
        self.head_title.setObjectName("headTitle")
        self.head_quip = QLabel()
        self.head_quip.setObjectName("headQuip")
        self.head_quip.setWordWrap(True)
        header = QFrame()
        header.setObjectName("header")
        header.setMinimumHeight(46)
        head_h = QHBoxLayout(header)
        head_h.setContentsMargins(10, 6, 10, 6)
        head_h.setSpacing(10)
        pet_icon = QLabel("🐱")
        pet_icon.setStyleSheet("font-size: 24px;")
        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        head_text.addWidget(self.head_title)
        head_text.addWidget(self.head_quip)
        head_h.addWidget(pet_icon)
        head_h.addLayout(head_text, 1)

        right = QVBoxLayout()
        right.setContentsMargins(10, 8, 10, 0)
        right.setSpacing(7)
        right.addWidget(header)
        right.addWidget(self.stack, 1)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(rail)
        body.addLayout(right, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(body, 1)
        wrap = QHBoxLayout()
        wrap.setContentsMargins(12, 0, 12, 8)
        wrap.addWidget(buttons)
        layout.addLayout(wrap)

        self._tab_group.button(0).setChecked(True)
        self._select_tab(0)
        self._sync_enabled()
        self._fit_to_content(rail.width())

    def _fit_to_content(self, rail_width: int) -> None:
        """Open wide enough for the widest tab so nothing is clipped; stay resizable."""
        need = 0
        for i in range(self.stack.count()):
            page = self.stack.widget(i).widget()      # the page inside the scroll area
            need = max(need, page.minimumSizeHint().width())
        width = min(max(need + rail_width + 56, 460), 620)   # + rail, margins, scrollbar, slack
        self.setMinimumSize(360, 380)
        self.resize(width, 460)

    # -- fields ---------------------------------------------------------------------------
    def _build_fields(self, settings: Settings, start_with_windows: bool) -> None:
        self.fps = SegmentedControl()
        for f in VALID_FPS:
            self.fps.add_item(f"{f} fps", f)
        self.fps.setCurrentData(settings.fps_set)

        self.scale = SegmentedControl()
        for sc in VALID_SCALES:
            self.scale.add_item(SCALE_LABELS[sc], sc)
        self.scale.setCurrentData(settings.scale)

        self.speed = QSlider(Qt.Orientation.Horizontal)
        self.speed.setRange(int(SPEED_RANGE[0]), int(SPEED_RANGE[1]))
        self.speed.setFixedWidth(108)
        self.speed.setValue(round(settings.walk_speed))

        self.sounds = ToggleSwitch()
        self.sounds.setChecked(settings.sounds)

        self.dnd_schedule = ToggleSwitch()
        self.dnd_schedule.setChecked(settings.dnd_schedule)
        self.dnd_start = QTimeEdit(QTime.fromString(settings.dnd_start, "HH:mm"))
        self.dnd_end = QTimeEdit(QTime.fromString(settings.dnd_end, "HH:mm"))
        for t in (self.dnd_start, self.dnd_end):
            t.setDisplayFormat("HH:mm")
            t.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)   # no arrows eating width
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            t.setFixedWidth(54)
        self.dnd_schedule.toggled.connect(self._sync_enabled)

        self.autostart = ToggleSwitch()
        self.autostart.setChecked(start_with_windows)

        self.typing = ToggleSwitch()
        self.typing.setChecked(settings.typing_detection)

        self.behaviours: dict[str, QPushButton] = {}
        for name, label, tip in BEHAVIOURS:
            chip = QPushButton(label)
            chip.setObjectName("chip")
            chip.setCheckable(True)
            chip.setChecked(bool(getattr(settings, name)))
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setFixedHeight(36)
            chip.setToolTip(tip.format(pet=PET_NAME, friend=FRIEND_NAME))
            self.behaviours[name] = chip
        self.behaviours["act_scratch"].toggled.connect(self._sync_enabled)

        self.marks_s = QSpinBox()
        self.marks_s.setRange(5, 300)
        self.marks_s.setSuffix(" s")
        self.marks_s.setValue(settings.scratch_marks_s)
        self.marks_max = QSpinBox()
        self.marks_max.setRange(1, 10)
        self.marks_max.setValue(settings.scratch_max_marks)

        self.chat = ToggleSwitch()
        self.chat.setChecked(settings.chat_enabled)
        self.chat_name = QLineEdit(settings.chat_name)
        self.chat_name.setMaxLength(20)
        self.chat_name.setPlaceholderText("Your name, shown to your friend")
        self.chat_code = QLineEdit(settings.chat_code)
        self.chat_code.setMaxLength(100)
        self.chat_code.setPlaceholderText("Shared secret code")
        self.chat_code.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.chat_new = QPushButton("New code")
        self.chat_new.clicked.connect(lambda: self.chat_code.setText(new_code()))
        self.chat_copy = QPushButton("Copy")
        self.chat_copy.clicked.connect(
            lambda: QGuiApplication.clipboard().setText(self.chat_code.text()))
        self.poke_text = QLineEdit(settings.poke_text)
        self.poke_text.setMaxLength(100)
        self.poke_text.setPlaceholderText("What a one-click Poke sends, e.g. 👋 Hi!")
        self._chat_widgets = (self.chat_name, self.chat_code, self.chat_new,
                              self.chat_copy, self.poke_text)
        self.chat.toggled.connect(self._sync_enabled)

        self.weather = ToggleSwitch()
        self.weather.setChecked(settings.weather_enabled)
        self.weather_city = QLineEdit(settings.weather_location)
        self.weather_city.setMaxLength(60)
        self.weather_city.setPlaceholderText("e.g. Lucknow")
        self.weather_auto = QCheckBox("Detect my location automatically")
        self.weather_auto.setChecked(settings.weather_auto)
        self.weather.toggled.connect(self._sync_enabled)
        self.weather_auto.toggled.connect(self._sync_enabled)

    # -- layout helpers -------------------------------------------------------------------
    def _scroll(self, page: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        area.setWidget(page)
        # Keep the page from being squeezed below what its rows need, so the scroll area
        # shows a horizontal scrollbar (instead of clipping) when the window is narrow.
        page.setMinimumWidth(page.minimumSizeHint().width())
        return area

    def _row(self, label: str | None, *controls: QWidget, label_stretch: int = 1) -> QWidget:
        w = QWidget()
        w.setMinimumHeight(38)
        h = QHBoxLayout(w)
        h.setContentsMargins(12, 2, 12, 2)
        h.setSpacing(10)
        if label is not None:
            h.addWidget(QLabel(label), label_stretch)
        for c in controls:
            h.addWidget(c)
        return w

    def _card(self, *rows: QWidget) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        v = QVBoxLayout(card)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        for i, r in enumerate(rows):
            if i:
                sep = QFrame()
                sep.setObjectName("sep")
                v.addWidget(sep)
            v.addWidget(r)
        return card

    def _note(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName("note")
        lab.setWordWrap(True)
        return lab

    def _info(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName("info")
        lab.setWordWrap(True)
        lab.setContentsMargins(12, 10, 12, 10)
        return lab

    def _page(self) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        page.setObjectName("page")
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 4, 4)
        v.setSpacing(7)
        return page, v

    # -- pages ----------------------------------------------------------------------------
    def _page_general(self) -> QWidget:
        page, v = self._page()
        speed_row = self._row("Walk speed", QLabel("Stroll"), self.speed, QLabel("Zoomies"))
        quiet = self._row("Quiet hours", self.dnd_start, QLabel("to"), self.dnd_end,
                          self.dnd_schedule)
        v.addWidget(self._card(
            self._row("Smoothness", self.fps),
            self._row("Size", self.scale),
            speed_row,
            self._row("Sound blips", self.sounds),
            quiet,
            self._row("Start when I sign in to Windows", self.autostart),
        ))
        v.addWidget(self._note("Quiet hours: no toasts or sounds. Also turns on by itself while a "
                               "full-screen app is in front."))
        reset = QPushButton("Reset pet…")
        reset.setObjectName("danger")
        reset.setFixedHeight(30)
        reset.clicked.connect(self._confirm_reset)
        reset_row = QHBoxLayout()
        reset_row.addStretch(1)
        reset_row.addWidget(reset)
        v.addLayout(reset_row)
        v.addStretch(1)
        return page

    def _page_habits(self) -> QWidget:
        page, v = self._page()
        typing = QWidget()
        th = QHBoxLayout(typing)
        th.setContentsMargins(12, 6, 12, 6)
        th.setSpacing(10)
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        tcol.addWidget(QLabel("Type along when I type"))
        tcol.addWidget(self._note("Counts key presses only. Which keys, never."))
        th.addLayout(tcol, 1)
        th.addWidget(self.typing)
        v.addWidget(self._card(typing))

        v.addWidget(self._note("Things Miso can do · tap to switch"))
        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        for i, (name, _label, _tip) in enumerate(BEHAVIOURS):
            grid.addWidget(self.behaviours[name], i // 3, i % 3)
        v.addWidget(grid_host)

        v.addWidget(self._card(self._row("Scratch marks", QLabel("stay"), self.marks_s,
                                         QLabel("s · max"), self.marks_max, label_stretch=1)))
        v.addStretch(1)
        return page

    def _page_chat(self) -> QWidget:
        page, v = self._page()
        name_row = self._row("Your name", self.chat_name, label_stretch=0)
        self.chat_name.setMinimumWidth(180)
        code_row = self._row("Chat code", self.chat_code, self.chat_copy, self.chat_new,
                             label_stretch=0)
        poke_row = self._row("Poke says", self.poke_text, label_stretch=0)
        v.addWidget(self._card(
            self._row("Chat with a friend’s pet", self.chat),
            name_row, code_row, poke_row,
        ))
        v.addWidget(self._info("① Make a new code and send it to your friend privately.  "
                               "② They paste the same code in their pet’s settings.  "
                               "③ Right-click your pet → Send message."))
        v.addWidget(self._info("🔒 End-to-end encrypted. Relayed by ntfy.sh, which sees only "
                               "scrambled text, plus your IP address and when you send."))
        v.addStretch(1)
        return page

    def _page_weather(self) -> QWidget:
        page, v = self._page()
        v.addWidget(self._card(
            self._row("Let Miso comment on the weather", self.weather),
            self._row("City", self.weather_city, label_stretch=0),
            self._row(None, self.weather_auto),
        ))
        preview = QFrame()
        preview.setObjectName("preview")
        ph = QHBoxLayout(preview)
        ph.setContentsMargins(12, 10, 12, 10)
        ph.setSpacing(10)
        sun = QLabel("🌦️")
        sun.setStyleSheet("font-size: 24px;")
        pcol = QVBoxLayout()
        pcol.setSpacing(2)
        cap = QLabel("Miso might say")
        cap.setObjectName("note")
        say = QLabel("“Rain at 5. Don’t forget your umbrella!”")
        say.setStyleSheet("font-weight: 600;")
        pcol.addWidget(cap)
        pcol.addWidget(say)
        ph.addWidget(sun)
        ph.addLayout(pcol, 1)
        v.addWidget(preview)
        v.addWidget(self._info("ℹ Off by default. Weather comes from Open-Meteo, no account "
                               "needed. Typing a city sends only that city; detecting "
                               "automatically sends your IP address to ipapi.co."))
        v.addStretch(1)
        return page

    # -- behaviour ------------------------------------------------------------------------
    def _select_tab(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.head_title.setText(TABS[index][3])
        self.head_quip.setText(TABS[index][4])

    def _sync_enabled(self) -> None:
        on = self.dnd_schedule.isChecked()
        self.dnd_start.setEnabled(on)
        self.dnd_end.setEnabled(on)
        for w in self._chat_widgets:
            w.setEnabled(self.chat.isChecked())
        weather_on = self.weather.isChecked()
        self.weather_auto.setEnabled(weather_on)
        self.weather_city.setEnabled(weather_on and not self.weather_auto.isChecked())
        scratch = self.behaviours["act_scratch"].isChecked()
        self.marks_s.setEnabled(scratch)
        self.marks_max.setEnabled(scratch)

    def values(self) -> Settings:
        return replace(
            self._settings,
            fps_set=int(self.fps.currentData()),
            scale=float(self.scale.currentData()),
            walk_speed=float(self.speed.value()),
            sounds=self.sounds.isChecked(),
            dnd_schedule=self.dnd_schedule.isChecked(),
            dnd_start=self.dnd_start.time().toString("HH:mm"),
            dnd_end=self.dnd_end.time().toString("HH:mm"),
            scratch_marks_s=int(self.marks_s.value()),
            scratch_max_marks=int(self.marks_max.value()),
            chat_enabled=self.chat.isChecked(),
            chat_name=self.chat_name.text().strip(),
            chat_code=self.chat_code.text().strip(),
            poke_text=self.poke_text.text().strip(),
            weather_enabled=self.weather.isChecked(),
            weather_auto=self.weather_auto.isChecked(),
            weather_location=self.weather_city.text().strip(),
            typing_detection=self.typing.isChecked(),
            **{name: box.isChecked() for name, box in self.behaviours.items()},
        )

    def _accept(self) -> None:
        if self.chat.isChecked() and not code_ok(self.chat_code.text()):
            QMessageBox.warning(self, self.windowTitle(),
                                "Pet chat needs a chat code of at least 16 letters or digits. "
                                "Press New code to make one.")
            return
        self.applied.emit(self.values(), self.autostart.isChecked())
        self.accept()

    def _confirm_reset(self) -> None:
        answer = QMessageBox.question(
            self, f"Reset {PET_NAME}?",
            f"Start over with a brand-new baby {PET_NAME}? "
            "His age, stage and needs are lost.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            self._reset_pet()
