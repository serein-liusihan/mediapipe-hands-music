"""Integration testing with the real player merged from PR #3.

These tests drive GestureMusicService with synthetic gesture events but a real
LocalMusicPlayer (pygame) and a real CSV logger, so the measured behaviour is
the one the demo will actually use. The UI is replaced by a recorder because a
Tk window cannot be asserted on in a headless test run.
"""

import csv
import os
import tempfile
import time
import unittest
import wave
from pathlib import Path

try:
    import pygame
    from mediapipe_hands_music.player_local import LocalMusicPlayer

    _AUDIO_AVAILABLE = True
    _AUDIO_IMPORT_ERROR = None
except ImportError as exc:
    pygame = None
    LocalMusicPlayer = None
    _AUDIO_AVAILABLE = False
    _AUDIO_IMPORT_ERROR = exc

from mediapipe_hands_music.demo import DemoGestureRecognizer
from mediapipe_hands_music.logging_utils import CsvTestLogger
from mediapipe_hands_music.models import GestureEvent, GestureType, MusicCommand
from mediapipe_hands_music.service import GestureMusicService

TESTER = "成员四"


def _write_silent_wav(path: str, seconds: float = 8.0, rate: int = 44100) -> None:
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * int(seconds * rate))


class RecordingUI:
    """Minimal UIInterface implementation that records rendered snapshots."""

    def __init__(self) -> None:
        self.snapshots = []
        self._running = False

    def start(self) -> None:
        self._running = True

    def render(self, snapshot) -> None:
        self.snapshots.append(snapshot)

    def is_running(self) -> bool:
        return self._running

    def stop(self) -> None:
        self._running = False


class RealPlayerIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        if not _AUDIO_AVAILABLE:
            self.skipTest(f"未安装 audio 可选依赖: {_AUDIO_IMPORT_ERROR}")

        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.music_dir = self.temp_dir.name

        _write_silent_wav(os.path.join(self.music_dir, "01_test.wav"))
        _write_silent_wav(os.path.join(self.music_dir, "02_test.wav"))

        self.player = LocalMusicPlayer(music_dir=self.music_dir)
        self.addCleanup(self.player.stop)
        self.player.start()
        if not pygame.mixer.get_init():
            self.skipTest("当前环境没有可用的音频设备")

        self.ui = RecordingUI()
        self.log_path = Path(self.temp_dir.name) / "records.csv"
        self.service = GestureMusicService(
            DemoGestureRecognizer(),
            self.player,
            self.ui,
            CsvTestLogger(self.log_path),
            tester=TESTER,
        )
        self.records = []
        self._seq = 0

    def _send(self, gesture: GestureType, confidence: float = 0.9):
        self._seq += 1
        event = GestureEvent(
            gesture,
            confidence,
            f"2026-12-11T10:00:{self._seq:02d}.000+00:00",
        )
        record = self.service.process_event(event)
        if record is not None:
            self.records.append(record)
        return record

    def test_full_gesture_chain_against_real_player(self):
        """play -> pause -> resume -> next -> previous -> mute -> unmute."""
        self._send(GestureType.OPEN_PALM)
        status = self.ui.snapshots[-1].player
        self.assertEqual(status.last_command, MusicCommand.PLAY)
        self.assertTrue(status.is_playing)
        self.assertEqual(status.track_name, "01_test.wav")
        self.assertTrue(status.success)

        self._send(GestureType.OPEN_PALM)
        status = self.ui.snapshots[-1].player
        self.assertEqual(status.last_command, MusicCommand.PAUSE)
        self.assertFalse(status.is_playing)

        self._send(GestureType.OPEN_PALM)
        status = self.ui.snapshots[-1].player
        self.assertEqual(status.last_command, MusicCommand.PLAY)
        self.assertTrue(status.is_playing, "暂停后再次张开应续播而不是重头开始")

        self._send(GestureType.SWIPE_RIGHT)
        status = self.ui.snapshots[-1].player
        self.assertEqual(status.last_command, MusicCommand.NEXT)
        self.assertEqual(status.track_name, "02_test.wav")
        self.assertEqual(status.track_index, 1)

        self._send(GestureType.SWIPE_LEFT)
        status = self.ui.snapshots[-1].player
        self.assertEqual(status.last_command, MusicCommand.PREVIOUS)
        self.assertEqual(status.track_name, "01_test.wav")
        self.assertEqual(status.track_index, 0)

        self._send(GestureType.PINCH)
        status = self.ui.snapshots[-1].player
        self.assertEqual(status.last_command, MusicCommand.TOGGLE_MUTE)
        self.assertTrue(status.is_muted)
        self.assertEqual(status.volume, 0.0)

        self._send(GestureType.PINCH)
        status = self.ui.snapshots[-1].player
        self.assertFalse(status.is_muted)
        self.assertAlmostEqual(status.volume, 0.7)

        self.assertEqual(len(self.records), 7)
        self.assertTrue(
            all(r.command_success for r in self.records),
            [r.error for r in self.records],
        )
        self.assertTrue(all(r.tester == TESTER for r in self.records))
        self.assertEqual([s.gesture for s in self.ui.snapshots][:2],
                         [GestureType.OPEN_PALM, GestureType.OPEN_PALM])

    def test_low_confidence_event_is_logged_but_not_executed(self):
        record = self._send(GestureType.OPEN_PALM, confidence=0.3)

        self.assertIsNotNone(record)
        self.assertEqual(record.command, MusicCommand.NONE.value)
        self.assertFalse(record.command_success)
        self.assertEqual(record.notes, "below_confidence_threshold")
        self.assertFalse(self.player.get_status().is_playing)
        self.assertIn("置信度不足", self.ui.snapshots[-1].message)

    def test_empty_music_folder_fails_gracefully(self):
        broken = LocalMusicPlayer(music_dir="definitely_missing_folder")
        self.addCleanup(broken.stop)
        broken.start()

        service = GestureMusicService(
            DemoGestureRecognizer(), broken, self.ui, CsvTestLogger(self.log_path),
            tester=TESTER,
        )
        self._seq += 1
        record = service.process_event(
            GestureEvent(GestureType.OPEN_PALM, 0.9, "2026-12-11T11:00:01.000+00:00")
        )

        # 命令级错误（没有可播放的歌曲）优先于启动错误，两者都表明失败。
        self.assertFalse(record.command_success)
        self.assertTrue(record.error)
        self.assertIn(record.error, {"没有可播放的歌曲", "未找到 music 文件夹", "音乐文件夹为空"})
        self.assertFalse(self.ui.snapshots[-1].player.success)

    def test_natural_end_is_reflected_on_next_none_event(self):
        """A finished track must not look like it is still playing."""
        short_dir = tempfile.TemporaryDirectory()
        self.addCleanup(short_dir.cleanup)
        _write_silent_wav(os.path.join(short_dir.name, "01_short.wav"), seconds=0.3)

        player = LocalMusicPlayer(music_dir=short_dir.name)
        self.addCleanup(player.stop)
        player.start()

        service = GestureMusicService(
            DemoGestureRecognizer(), player, self.ui, tester=TESTER
        )
        service.process_event(
            GestureEvent(GestureType.OPEN_PALM, 0.9, "2026-12-11T12:00:01.000+00:00")
        )
        self.assertTrue(self.ui.snapshots[-1].player.is_playing)

        time.sleep(1.0)
        service.process_event(GestureEvent(GestureType.NONE, 0.0, "2026-12-11T12:00:02.000+00:00"))

        self.assertFalse(self.ui.snapshots[-1].player.is_playing)

    def test_csv_contains_every_command(self):
        self._send(GestureType.OPEN_PALM)
        self._send(GestureType.PINCH)
        self._send(GestureType.SWIPE_RIGHT)

        with self.log_path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))

        self.assertEqual(len(rows), 3)
        self.assertEqual([r["command"] for r in rows], ["play", "toggle_mute", "next"])
        self.assertTrue(all(r["command_success"] == "True" for r in rows))
        self.assertTrue(all(r["tester"] == TESTER for r in rows))


if __name__ == "__main__":
    unittest.main()
