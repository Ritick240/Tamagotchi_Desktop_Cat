"""System tray icon: care actions (Feed / Play / Sleep / Stats), Show/Hide and Quit."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from .sprite import resource_path


class Tray(QObject):
    def __init__(self, pet_window: QWidget, fill_actions: Callable[[QMenu], None] | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.pet_window = pet_window
        self._fill_actions = fill_actions
        self.icon = QSystemTrayIcon(QIcon(str(resource_path("assets", "icons", "byte.ico"))), self)
        self.icon.setToolTip(self._name())
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self._rebuild)   # labels reflect the pet's current state
        self._rebuild()
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._on_activated)

    def _name(self) -> str:
        settings = getattr(self.pet_window, "settings", None)
        return settings.pet_name if settings is not None else "Byte"

    def show(self) -> None:
        self.icon.show()

    def set_actions(self, fill_actions: Callable[[QMenu], None]) -> None:
        """Callback that adds the pet's care actions at the top of the menu."""
        self._fill_actions = fill_actions

    def message(self, title: str, body: str) -> None:
        self.icon.showMessage(title, body, QSystemTrayIcon.MessageIcon.Information, 8000)

    def toggle(self) -> None:
        self.pet_window.setVisible(not self.pet_window.isVisible())

    def _rebuild(self) -> None:
        self.menu.clear()
        if self._fill_actions is not None:
            self._fill_actions(self.menu)
            self.menu.addSeparator()
        toggle = self.menu.addAction(("Hide " if self.pet_window.isVisible() else "Show ")
                                     + self._name())
        toggle.triggered.connect(self.toggle)
        self.menu.addSeparator()
        quit_action = self.menu.addAction("Quit")
        quit_action.triggered.connect(QApplication.quit)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle()
