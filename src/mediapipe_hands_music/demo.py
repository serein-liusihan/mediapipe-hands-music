"""Dependency-free adapters used to verify the integration pipeline."""

from __future__ import annotations

from .models import GestureEvent, GestureType, PlayerCommand, PlayerStatus, UISnapshot


class DemoGestureRecognizer:
    def __init__(self) -> None:
        self._events = iter([
            GestureEvent(GestureType.OPEN_PALM, 0.95, "demo-1"),
            GestureEvent(GestureType.SWIPE_RIGHT, 0.92, "demo-2"),
            GestureEvent(GestureType.SWIPE_LEFT, 0.91, "demo-3"),
            GestureEvent(GestureType.PINCH, 0.93, "demo-4"),
        ])

    def start(self) -> None:
        print("[gesture] demo recognizer started")

    def read_event(self) -> GestureEvent:
        return next(self._events, GestureEvent(GestureType.NONE, 0.0, "demo-end"))

    def stop(self) -> None:
        print("[gesture] demo recognizer stopped")


class DemoPlayer:
    def __init__(self) -> None:
        self._status = PlayerStatus(track_name="demo-track.mp3")

    def start(self) -> None:
        print("[player] demo player started")

    def execute(self, command: PlayerCommand) -> PlayerStatus:
        if command.command.value == "play":
            self._status.is_playing = True
        elif command.command.value == "pause":
            self._status.is_playing = False
        elif command.command.value == "next":
            self._status.track_index += 1
        elif command.command.value == "previous":
            self._status.track_index = max(0, self._status.track_index - 1)
        elif command.command.value == "toggle_mute":
            self._status.is_muted = not self._status.is_muted
        self._status.last_command = command.command
        self._status.success = True
        self._status.error = ""
        print(f"[player] {command.command.value}")
        return self._status

    def get_status(self) -> PlayerStatus:
        return self._status

    def stop(self) -> None:
        print("[player] demo player stopped")


class DemoUI:
    def __init__(self) -> None:
        self._running = False

    def start(self) -> None:
        self._running = True
        print("[ui] demo UI started")

    def render(self, snapshot: UISnapshot) -> None:
        print(f"[ui] gesture={snapshot.gesture.value}, message={snapshot.message}")

    def is_running(self) -> bool:
        return self._running

    def stop(self) -> None:
        self._running = False
        print("[ui] demo UI stopped")
