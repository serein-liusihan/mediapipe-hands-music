import tempfile
import unittest
from pathlib import Path

from mediapipe_hands_music.demo import DemoGestureRecognizer, DemoPlayer, DemoUI
from mediapipe_hands_music.logging_utils import CsvTestLogger
from mediapipe_hands_music.models import GestureEvent, GestureType, MusicCommand, PlayerCommand, PlayerStatus, UISnapshot
from mediapipe_hands_music.service import GestureMusicService


class RecordingPlayer(DemoPlayer):
    def __init__(self):
        super().__init__()
        self.commands = []

    def execute(self, command: PlayerCommand) -> PlayerStatus:
        self.commands.append(command.command)
        return super().execute(command)


class SnapshotCapturingUI(DemoUI):
    def __init__(self):
        super().__init__()
        self.snapshots = []

    def render(self, snapshot: UISnapshot) -> None:
        self.snapshots.append(snapshot)


class ServiceTests(unittest.TestCase):
    def make_service(self, player=None, threshold=0.6):
        player = player or RecordingPlayer()
        service = GestureMusicService(
            DemoGestureRecognizer(), player, DemoUI(),
            confidence_threshold=threshold,
        )
        return service, player

    def test_open_palm_toggles_play_pause(self):
        service, player = self.make_service()
        service.start()
        service.process_event(GestureEvent(GestureType.OPEN_PALM, 0.9, "t1"))
        service.process_event(GestureEvent(GestureType.OPEN_PALM, 0.9, "t2"))
        self.assertEqual(player.commands, [MusicCommand.PLAY, MusicCommand.PAUSE])
        service.stop()

    def test_low_confidence_does_not_call_player(self):
        service, player = self.make_service()
        service.start()
        record = service.process_event(GestureEvent(GestureType.PINCH, 0.4, "t1"))
        self.assertEqual(player.commands, [])
        self.assertFalse(record.command_success)
        self.assertEqual(record.notes, "below_confidence_threshold")
        service.stop()

    def test_same_observation_is_ignored(self):
        service, player = self.make_service()
        service.start()
        event = GestureEvent(GestureType.SWIPE_RIGHT, 0.9, "same")
        service.process_event(event)
        self.assertIsNone(service.process_event(event))
        self.assertEqual(player.commands, [MusicCommand.NEXT])
        service.stop()

    def test_swipe_and_pinch_commands(self):
        service, player = self.make_service()
        service.start()
        service.process_event(GestureEvent(GestureType.SWIPE_LEFT, 0.9, "t1"))
        service.process_event(GestureEvent(GestureType.SWIPE_RIGHT, 0.9, "t2"))
        service.process_event(GestureEvent(GestureType.PINCH, 0.9, "t3"))
        self.assertEqual(player.commands, [
            MusicCommand.PREVIOUS, MusicCommand.NEXT, MusicCommand.TOGGLE_MUTE,
        ])
        service.stop()

    def test_test_record_is_written(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "records.csv"
            player = RecordingPlayer()
            service = GestureMusicService(
                DemoGestureRecognizer(), player, DemoUI(), CsvTestLogger(path),
            )
            service.start()
            service.process_event(GestureEvent(GestureType.SWIPE_RIGHT, 0.9, "t1"))
            service.stop()
            self.assertIn("recognized_gesture", path.read_text(encoding="utf-8-sig"))
            self.assertIn("swipe_right", path.read_text(encoding="utf-8-sig"))

    def test_none_event_refreshes_player_status(self):
        ui = SnapshotCapturingUI()
        player = RecordingPlayer()
        player.get_status = lambda: PlayerStatus(
            is_playing=False, track_name="finished.mp3", last_command=MusicCommand.PLAY,
        )
        service = GestureMusicService(DemoGestureRecognizer(), player, ui)
        service.start()
        service.process_event(GestureEvent(GestureType.OPEN_PALM, 0.9, "play"))
        service.process_event(GestureEvent(GestureType.NONE, 0.0, "ended"))
        self.assertFalse(ui.snapshots[-1].player.is_playing)
        self.assertEqual(ui.snapshots[-1].player.track_name, "finished.mp3")
        service.stop()

    def test_tester_is_written_to_record(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "records.csv"
            service = GestureMusicService(
                DemoGestureRecognizer(), RecordingPlayer(), DemoUI(),
                CsvTestLogger(path), tester="张三",
            )
            service.start()
            service.process_event(GestureEvent(GestureType.PINCH, 0.9, "tester"))
            service.stop()
            self.assertIn("张三", path.read_text(encoding="utf-8-sig"))

    def test_frame_is_forwarded_to_ui_snapshot(self):
        ui = SnapshotCapturingUI()
        frame = object()
        service = GestureMusicService(
            DemoGestureRecognizer(), RecordingPlayer(), ui,
        )
        service.start()
        service.process_event(GestureEvent(GestureType.OPEN_PALM, 0.9, "f1", frame=frame))
        service.stop()
        self.assertEqual(len(ui.snapshots), 1)
        self.assertIs(ui.snapshots[0].frame, frame)


if __name__ == "__main__":
    unittest.main()
