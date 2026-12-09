"""Shared data contract for gesture, player, UI, and test modules."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class GestureType(str, Enum):
    NONE = "none"
    OPEN_PALM = "open_palm"
    SWIPE_LEFT = "swipe_left"
    SWIPE_RIGHT = "swipe_right"
    PINCH = "pinch"


class MusicCommand(str, Enum):
    PLAY = "play"
    PAUSE = "pause"
    NEXT = "next"
    PREVIOUS = "previous"
    TOGGLE_MUTE = "toggle_mute"
    NONE = "none"


GESTURE_TO_COMMAND: dict[GestureType, MusicCommand] = {
    GestureType.OPEN_PALM: MusicCommand.PLAY,
    GestureType.SWIPE_LEFT: MusicCommand.PREVIOUS,
    GestureType.SWIPE_RIGHT: MusicCommand.NEXT,
    GestureType.PINCH: MusicCommand.TOGGLE_MUTE,
    GestureType.NONE: MusicCommand.NONE,
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def frame_metadata(frame: Any) -> dict[str, Any] | None:
    """JSON-safe description of a video frame, without the raw pixel data.

    A raw frame is usually an OpenCV/NumPy BGR array, which is not JSON
    serializable. Serialization therefore keeps only metadata; the real frame
    stays on the object's ``frame`` attribute for the UI to render.
    """
    if frame is None:
        return None
    shape = getattr(frame, "shape", None)
    dtype = getattr(frame, "dtype", None)
    return {
        "type": type(frame).__name__,
        "shape": list(shape) if shape is not None else None,
        "dtype": str(dtype) if dtype is not None else None,
    }


@dataclass(slots=True)
class GestureEvent:
    """One observation produced by the gesture-recognition module."""

    gesture: GestureType = GestureType.NONE
    confidence: float = 0.0
    timestamp: str = field(default_factory=utc_now_iso)
    handedness: str | None = None
    frame: Any = None

    def __post_init__(self) -> None:
        self.gesture = GestureType(self.gesture)
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")

    @property
    def is_confident(self) -> bool:
        return self.gesture is not GestureType.NONE and self.confidence > 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "gesture": self.gesture.value,
            "confidence": self.confidence,
            "timestamp": self.timestamp,
            "handedness": self.handedness,
            "frame": frame_metadata(self.frame),
        }


@dataclass(slots=True)
class PlayerCommand:
    """Command sent from integration logic to the music player."""

    command: MusicCommand
    source_event: GestureEvent
    command_id: str = ""

    def __post_init__(self) -> None:
        self.command = MusicCommand(self.command)

    def to_dict(self) -> dict[str, Any]:
        return {
            "command": self.command.value,
            "command_id": self.command_id,
            "source_event": self.source_event.to_dict(),
        }


@dataclass(slots=True)
class PlayerStatus:
    """State returned by the music player after a command."""

    is_playing: bool = False
    is_muted: bool = False
    track_index: int = 0
    track_name: str = ""
    volume: float = 0.7
    last_command: MusicCommand = MusicCommand.NONE
    success: bool = True
    error: str = ""

    def __post_init__(self) -> None:
        self.last_command = MusicCommand(self.last_command)
        if not 0.0 <= self.volume <= 1.0:
            raise ValueError("volume must be between 0.0 and 1.0")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self) | {"last_command": self.last_command.value}


@dataclass(slots=True)
class UISnapshot:
    """UI state that member three renders, including the optional camera frame."""

    gesture: GestureType = GestureType.NONE
    confidence: float = 0.0
    player: PlayerStatus = field(default_factory=PlayerStatus)
    message: str = ""
    frame: Any = None

    def __post_init__(self) -> None:
        self.gesture = GestureType(self.gesture)

    def to_dict(self) -> dict[str, Any]:
        return {
            "gesture": self.gesture.value,
            "confidence": self.confidence,
            "player": self.player.to_dict(),
            "message": self.message,
            "frame": frame_metadata(self.frame),
        }


@dataclass(slots=True)
class TestRecord:
    """One row in the experiment log owned by member four."""

    test_time: str = field(default_factory=utc_now_iso)
    tester: str = ""
    expected_gesture: str = ""
    recognized_gesture: str = ""
    confidence: float = 0.0
    is_correct: bool = False
    command: str = ""
    command_success: bool = False
    latency_ms: float = 0.0
    error: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
