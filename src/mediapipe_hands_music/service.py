"""Integration pipeline: gesture -> command -> player -> UI -> experiment log."""

from __future__ import annotations

import time
from uuid import uuid4

from .interfaces import GestureRecognizer, PlayerController, UIInterface
from .logging_utils import CsvTestLogger
from .models import (
    GESTURE_TO_COMMAND,
    GestureEvent,
    GestureType,
    MusicCommand,
    PlayerCommand,
    PlayerStatus,
    TestRecord,
    UISnapshot,
)


class GestureMusicService:
    def __init__(
        self,
        recognizer: GestureRecognizer,
        player: PlayerController,
        ui: UIInterface,
        logger: CsvTestLogger | None = None,
        confidence_threshold: float = 0.6,
        tester: str = "",
    ) -> None:
        if not 0.0 <= confidence_threshold <= 1.0:
            raise ValueError("confidence_threshold must be between 0.0 and 1.0")
        self.recognizer = recognizer
        self.player = player
        self.ui = ui
        self.logger = logger
        self.confidence_threshold = confidence_threshold
        self.tester = tester
        self._last_event_key: tuple[str, str, float] | None = None
        self._last_status = PlayerStatus()

    def start(self) -> None:
        self.recognizer.start()
        self.player.start()
        self.ui.start()

    def process_event(self, event: GestureEvent, expected_gesture: str = "") -> TestRecord | None:
        """Process one observation and return its test record.

        A None return means the exact same observation was already handled. This
        prevents one static hand pose from repeatedly triggering commands.
        """
        event_key = (event.timestamp, event.gesture.value, event.confidence)
        if event_key == self._last_event_key:
            return None
        self._last_event_key = event_key
        started = time.perf_counter()

        if event.gesture is GestureType.NONE:
            # The song may have ended since the previous gesture. Refresh state
            # so a track ending while the hand is absent is reflected in the UI.
            try:
                self._last_status = self.player.get_status()
            except Exception:
                pass  # Keep the last known state; the next command can recover.
            self._render(event, self._last_status, "未检测到有效手势")
            return None

        if event.confidence < self.confidence_threshold:
            record = TestRecord(
                tester=self.tester,
                expected_gesture=expected_gesture,
                recognized_gesture=event.gesture.value,
                confidence=event.confidence,
                is_correct=False,
                command=MusicCommand.NONE.value,
                command_success=False,
                latency_ms=(time.perf_counter() - started) * 1000,
                notes="below_confidence_threshold",
            )
            self._log(record)
            self._render(event, self._last_status, "置信度不足，已忽略")
            return record

        command = self._resolve_command(event, self._last_status)
        player_command = PlayerCommand(
            command=command,
            source_event=event,
            command_id=uuid4().hex,
        )
        try:
            status = self.player.execute(player_command)
        except Exception as exc:  # Integration must keep running after adapter errors.
            status = PlayerStatus(success=False, error=str(exc))
        self._last_status = status

        is_correct = not expected_gesture or event.gesture.value == expected_gesture
        record = TestRecord(
            tester=self.tester,
            expected_gesture=expected_gesture,
            recognized_gesture=event.gesture.value,
            confidence=event.confidence,
            is_correct=is_correct,
            command=command.value,
            command_success=status.success,
            latency_ms=(time.perf_counter() - started) * 1000,
            error=status.error,
        )
        self._log(record)
        message = status.error or ("命令执行成功" if status.success else "命令执行失败")
        self._render(event, status, message)
        return record

    def run_once(self) -> None:
        if not self.ui.is_running():
            return
        event = self.recognizer.read_event()
        self.process_event(event)

    def stop(self) -> None:
        self.ui.stop()
        self.player.stop()
        self.recognizer.stop()

    @staticmethod
    def _resolve_command(event: GestureEvent, status: PlayerStatus) -> MusicCommand:
        if event.gesture is GestureType.OPEN_PALM:
            return MusicCommand.PAUSE if status.is_playing else MusicCommand.PLAY
        return GESTURE_TO_COMMAND[event.gesture]

    def _render(self, event: GestureEvent, status: PlayerStatus, message: str) -> None:
        self.ui.render(UISnapshot(
            gesture=event.gesture,
            confidence=event.confidence,
            player=status,
            message=message,
            frame=event.frame,
        ))

    def _log(self, record: TestRecord) -> None:
        if self.logger is not None:
            self.logger.append(record)
