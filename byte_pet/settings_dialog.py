"""Settings dialog: frame rate, size, walk speed, sounds, do-not-disturb schedule, pet chat,
start with Windows, and resetting the pet. OK applies everything live and saves it."""
from __future__ import annotations

from dataclasses import replace
from typing import Callable

from PySide6.QtCore import QTime, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
                               QTimeEdit,
                               QVBoxLayout, QWidget)

from .pet_chat import code_ok, new_code
from .settings import FRIEND_NAME, PET_NAME, SPEED_RANGE, VALID_FPS, VALID_SCALES, Settings

SCALE_LABELS = {1.0: "Small (1×)", 1.5: "Medium (1.5×)", 2.0: "Large (2×)"}
# (setting, label, tooltip) for the Behaviours grid; {pet} / {friend} are filled in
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


class SettingsDialog(QDialog):
    applied = Signal(object, bool)     # (Settings, start_with_windows)

    def __init__(self, settings: Settings, start_with_windows: bool,
                 reset_pet: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{PET_NAME} settings")
        self._settings = settings
        self._reset_pet = reset_pet

        self.fps = QComboBox()
        for f in VALID_FPS:
            self.fps.addItem(f"{f} fps" + (" (smoother, a little more CPU)" if f == 60 else ""), f)
        self.fps.setCurrentIndex(VALID_FPS.index(settings.fps_set))

        self.scale = QComboBox()
        for sc in VALID_SCALES:
            self.scale.addItem(SCALE_LABELS[sc], sc)
        self.scale.setCurrentIndex(VALID_SCALES.index(settings.scale))

        self.speed = QSpinBox()
        self.speed.setRange(int(SPEED_RANGE[0]), int(SPEED_RANGE[1]))
        self.speed.setSuffix(" px/s")
        self.speed.setValue(round(settings.walk_speed))

        self.sounds = QCheckBox("Play short blips")
        self.sounds.setChecked(settings.sounds)

        self.dnd_schedule = QCheckBox("Every day from")
        self.dnd_schedule.setChecked(settings.dnd_schedule)
        self.dnd_start = QTimeEdit(QTime.fromString(settings.dnd_start, "HH:mm"))
        self.dnd_end = QTimeEdit(QTime.fromString(settings.dnd_end, "HH:mm"))
        for t in (self.dnd_start, self.dnd_end):
            t.setDisplayFormat("HH:mm")
        dnd_row = QHBoxLayout()
        dnd_row.addWidget(self.dnd_schedule)
        dnd_row.addWidget(self.dnd_start)
        dnd_row.addWidget(QLabel("to"))
        dnd_row.addWidget(self.dnd_end)
        dnd_row.addStretch(1)
        self.dnd_schedule.toggled.connect(self._sync_enabled)

        self.typing = QCheckBox("Type along when I type")
        self.typing.setChecked(settings.typing_detection)

        self.behaviours: dict[str, QCheckBox] = {}
        behaviour_grid = QGridLayout()
        for i, (name, label, tip) in enumerate(BEHAVIOURS):
            box = QCheckBox(label)
            box.setChecked(bool(getattr(settings, name)))
            box.setToolTip(tip.format(pet=PET_NAME, friend=FRIEND_NAME))
            self.behaviours[name] = box
            behaviour_grid.addWidget(box, i // 3, i % 3)

        self.marks_s = QSpinBox()
        self.marks_s.setRange(5, 300)
        self.marks_s.setSuffix(" s")
        self.marks_s.setValue(settings.scratch_marks_s)
        self.marks_max = QSpinBox()
        self.marks_max.setRange(1, 10)
        self.marks_max.setValue(settings.scratch_max_marks)
        marks_row = QHBoxLayout()
        marks_row.addWidget(QLabel("stay"))
        marks_row.addWidget(self.marks_s)
        marks_row.addWidget(QLabel("at most"))
        marks_row.addWidget(self.marks_max)
        marks_row.addWidget(QLabel("on screen"))
        marks_row.addStretch(1)
        self.behaviours["act_scratch"].toggled.connect(self._sync_enabled)


        self.autostart = QCheckBox(f"Start {PET_NAME} when I sign in to Windows")
        self.autostart.setChecked(start_with_windows)

        self.chat = QCheckBox("Let my pet chat with a friend's pet (over the internet)")
        self.chat.setChecked(settings.chat_enabled)
        self.chat_name = QLineEdit(settings.chat_name)
        self.chat_name.setMaxLength(20)
        self.chat_name.setPlaceholderText("Your name, shown to your friend")
        self.chat_code = QLineEdit(settings.chat_code)
        self.chat_code.setMaxLength(100)
        self.chat_code.setPlaceholderText("Shared secret code")
        self.chat_code.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        new_btn = QPushButton("New code")
        new_btn.clicked.connect(lambda: self.chat_code.setText(new_code()))
        copy_btn = QPushButton("Copy")
        copy_btn.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.chat_code.text()))
        code_row = QHBoxLayout()
        code_row.addWidget(self.chat_code, 1)
        code_row.addWidget(new_btn)
        code_row.addWidget(copy_btn)
        self.poke_text = QLineEdit(settings.poke_text)
        self.poke_text.setMaxLength(100)
        self.poke_text.setPlaceholderText("What a one-click Poke sends, e.g. 👋 Hi!")
        self._chat_widgets = (self.chat_name, self.chat_code, new_btn, copy_btn, self.poke_text)
        self.chat.toggled.connect(self._sync_enabled)

        self.weather = QCheckBox("Let my pet comment on the weather")
        self.weather.setChecked(settings.weather_enabled)
        self.weather_city = QLineEdit(settings.weather_location)
        self.weather_city.setMaxLength(60)
        self.weather_city.setPlaceholderText("City, e.g. Lucknow")
        self.weather_auto = QCheckBox("Detect my location automatically")
        self.weather_auto.setChecked(settings.weather_auto)
        self.weather.toggled.connect(self._sync_enabled)
        self.weather_auto.toggled.connect(self._sync_enabled)

        reset = QPushButton("Reset pet…")
        reset.clicked.connect(self._confirm_reset)

        form = QFormLayout()
        form.addRow("Frame rate:", self.fps)
        form.addRow("Size:", self.scale)
        form.addRow("Walk speed:", self.speed)
        form.addRow("Sounds:", self.sounds)
        form.addRow("Do not disturb:", dnd_row)
        dnd_note = QLabel("While on: no toasts or sounds. "
                          "It also turns on by itself while a full-screen app is in front.")
        dnd_note.setWordWrap(True)
        dnd_note.setStyleSheet("color: palette(placeholder-text);")
        form.addRow("", dnd_note)
        form.addRow("Typing mimic:", self.typing)
        typing_note = QLabel("Counts key presses per second only; which keys you press is "
                             "never recorded.")
        typing_note.setWordWrap(True)
        typing_note.setStyleSheet("color: palette(placeholder-text);")
        form.addRow("", typing_note)
        form.addRow("Behaviours:", behaviour_grid)
        form.addRow("Scratch marks:", marks_row)
        form.addRow("Pet chat:", self.chat)
        form.addRow("Your name:", self.chat_name)
        form.addRow("Chat code:", code_row)
        form.addRow("Poke message:", self.poke_text)
        chat_note = QLabel("Press New code, then send the code to your friend privately; they "
                           "paste the same code. Right-click the pet → Send message. Messages "
                           "are end-to-end encrypted and relayed by ntfy.sh, which sees only "
                           "scrambled text (plus your IP address and when you send).")
        chat_note.setWordWrap(True)
        chat_note.setStyleSheet("color: palette(placeholder-text);")
        form.addRow("", chat_note)
        form.addRow("Weather:", self.weather)
        form.addRow("City:", self.weather_city)
        form.addRow("", self.weather_auto)
        weather_note = QLabel("Off by default. Weather comes from Open-Meteo (no account). "
                              "Typing a city sends only that city. \"Detect automatically\" instead "
                              "sends your IP address to ipapi.co to guess your location.")
        weather_note.setWordWrap(True)
        weather_note.setStyleSheet("color: palette(placeholder-text);")
        form.addRow("", weather_note)
        form.addRow("Startup:", self.autostart)
        form.addRow("Pet:", reset)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)
        self._sync_enabled()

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
