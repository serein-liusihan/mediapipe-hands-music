"""Structural interfaces implemented by the three feature modules."""

from __future__ import annotations

from typing import Protocol

from .models import GestureEvent, PlayerCommand, PlayerStatus, UISnapshot


class GestureRecognizer(Protocol):
    """Member one: camera/MediaPipe adapter."""

    def start(self) -> None: ...

    def read_event(self) -> GestureEvent: ...

    def stop(self) -> None: ...


class PlayerController(Protocol):
    """Member two: audio playback adapter."""

    def start(self) -> None: ...

    def execute(self, command: PlayerCommand) -> PlayerStatus: ...

    def get_status(self) -> PlayerStatus: ...

    def stop(self) -> None: ...


class UIInterface(Protocol):
    """Member three: graphical interface adapter."""

    def start(self) -> None: ...

    def render(self, snapshot: UISnapshot) -> None: ...

    def is_running(self) -> bool: ...

    def stop(self) -> None: ...
