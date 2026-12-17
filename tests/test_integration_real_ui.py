"""End-to-end integration test: gesture frame -> service -> real desktop UI.

This closes the visual chain that the PR review left open: a gesture event that
carries a BGR frame must reach member three's window and actually be painted.

Requirements: tkinter, numpy, pygame. Each dependency is optional and the whole
module is skipped when one is missing, so the suite still runs elsewhere.
"""

import csv
import math
import struct
import tempfile
import time
import unittest
import wave
from pathlib import Path

try:
    import tkinter as tk

    TK_AVAILABLE = True
except Exception:  # pragma: no cover
    tk = None
    TK_AVAILABLE = False

try:
    import numpy as np

    NUMPY_AVAILABLE = True
except ImportError:  # pragma: no cover
    np = None
    NUMPY_AVAILABLE = False

from mediapipe_hands_music.demo import DemoGestureRecognizer
from mediapipe_hands_music.logging_utils import CsvTestLogger
from mediapipe_hands_music.models import GestureEvent, GestureType
from mediapipe_hands_music.service import GestureMusicService

try:
    import pygame  # noqa: F401

    PYGAME_AVAILABLE = pygame is not None
except ImportError:  # pragma: no cover
    PYGAME_AVAILABLE = False

REQUIREMENTS_MET = TK_AVAILABLE and NUMPY_AVAILABLE and PYGAME_AVAILABLE
SKIP_REASON = "该端到端测试需要 tkinter + numpy + pygame"


def write_tone(path: Path, seconds: float = 1.0, freq: float = 440.0) -> None:
    """Write a short, very quiet mono WAV tone."""
    rate = 22050
    frames = int(rate * seconds)
    amplitude = 40  # 极低振幅，避免测试时扬声器发出噪音
    with wave.open(str(path), "w") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        data = b"".join(
            struct.pack("<h", int(amplitude * math.sin(2 * math.pi * freq * i / rate)))
            for i in range(frames)
        )
        handle.writeframes(data)


def synthetic_frame(height: int = 240, width: int = 320, tint: int = 0):
    """A BGR frame with a visible rectangle, standing in for camera output."""
    frame = np.full((height, width, 3), 40, dtype=np.uint8)
    frame[:, :, 1] = np.linspace(10, 90, height, dtype=np.uint8)[:, None]
    frame[60:180, 80 + tint:200 + tint] = (200, 60, 180)
    return frame


@unittest.skipUnless(REQUIREMENTS_MET, SKIP_REASON)
class RealUIEndToEndTests(unittest.TestCase):
    def setUp(self):
        from mediapipe_hands_music.player_local import LocalMusicPlayer
        from mediapipe_hands_music.ui_desktop import DesktopUI

        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.music = self.root / "music"
        self.music.mkdir()
        write_tone(self.music / "song-a.wav", 1.0, 440.0)
        write_tone(self.music / "song-b.wav", 1.0, 523.25)

        self.ui = DesktopUI(title="端到端画面测试")
        try:
            self.ui.start()
        except Exception as exc:  # pragma: no cover - no display
            self.skipTest(f"无法创建 Tk 窗口: {exc}")

        self.player = LocalMusicPlayer(music_dir=str(self.music))
        self.csv_path = self.root / "records.csv"
        self.service = GestureMusicService(
            recognizer=DemoGestureRecognizer(),
            player=self.player,
            ui=self.ui,
            logger=CsvTestLogger(self.csv_path),
            tester="integration-test",
        )
        self.service.start()
        # 测试期间不发声：播放器按 volume 设定 mixer 音量，0.0 即静默播放。
        self.player.volume = 0.0

    def tearDown(self):
        try:
            self.service.stop()
        except Exception:
            pass
        try:
            self.ui.stop()
        except Exception:
            pass
        self._tmp.cleanup()

    def test_gesture_frame_reaches_window_and_is_painted(self):
        """The frame attached to a gesture event must end up on screen."""
        event = GestureEvent(
            GestureType.OPEN_PALM,
            0.96,
            "e2e-frame-1",
            "Right",
            synthetic_frame(tint=0),
        )
        self.service.process_event(event, expected_gesture=GestureType.OPEN_PALM)

        self.assertIsNotNone(self.ui._photo, "窗口应持有一张已转换的画面")
        self.assertEqual(self.ui._labels["camera_status"].cget("text"), "画面接收中")
        self.assertTrue(self.ui._labels["camera_image"].winfo_ismapped())
        self.assertFalse(self.ui._labels["camera_placeholder"].winfo_ismapped())
        self.assertEqual(self.ui._labels["gesture"].cget("text"), "五指张开")
        self.assertEqual(self.ui._labels["playing"].cget("text"), "播放中")

    def test_frames_keep_updating_across_gestures(self):
        """Consecutive gestures each carry a new frame; the window tracks it."""
        steps = [
            (GestureType.OPEN_PALM, "e2e-1"),
            (GestureType.SWIPE_RIGHT, "e2e-2"),
            (GestureType.SWIPE_LEFT, "e2e-3"),
            (GestureType.PINCH, "e2e-4"),
        ]
        # Hold the PhotoImage references, not just their ids: CPython recycles
        # an address as soon as the previous image is collected, so a list of
        # bare ids reports "same object" for two different frames.
        photos = []
        for index, (gesture, stamp) in enumerate(steps):
            self.service.process_event(
                GestureEvent(gesture, 0.93, stamp, None, synthetic_frame(tint=index * 30)),
                expected_gesture=gesture,
            )
            photos.append(self.ui._photo)
            self.assertEqual(self.ui._labels["camera_status"].cget("text"), "画面接收中")

        self.assertEqual(len({id(photo) for photo in photos}), len(steps), "每帧都应生成新的画面对象")
        self.assertEqual(self.ui._labels["gesture"].cget("text"), "拇指与食指捏合")
        self.assertEqual(self.ui._labels["muted"].cget("text"), "已静音")

    def test_no_hand_keeps_placeholder_but_updates_status(self):
        """A NONE gesture without frame must not leave a stale image."""
        self.service.process_event(
            GestureEvent(GestureType.OPEN_PALM, 0.95, "e2e-a", None, synthetic_frame())
        )
        self.assertTrue(self.ui._labels["camera_image"].winfo_ismapped())

        self.service.process_event(GestureEvent(GestureType.NONE, 0.0, "e2e-none", None, None))
        self.assertFalse(
            self.ui._labels["camera_image"].winfo_ismapped(),
            "没有新帧时必须隐藏旧画面，避免显示过期图像",
        )
        self.assertTrue(self.ui._labels["camera_placeholder"].winfo_ismapped())
        self.assertEqual(self.ui._labels["gesture"].cget("text"), "五指张开")
        self.assertEqual(self.ui._labels["confidence"].cget("text"), "置信度 95%")
        self.assertEqual(self.ui._labels["status"].cget("text"), "系统就绪 · 等待下一次手势")

        # Force the two-second hold window to expire, then send a fresh NONE event.
        self.ui._held_until = time.monotonic() - 0.01
        self.service.process_event(
            GestureEvent(GestureType.NONE, 0.0, "e2e-none-expired", None, None)
        )
        self.assertEqual(self.ui._labels["gesture"].cget("text"), "未检测到有效手势")
        self.assertEqual(self.ui._labels["confidence"].cget("text"), "置信度 0%")

    def test_low_confidence_frame_still_displays_without_command(self):
        """Sub-threshold events are logged but must not trigger the player."""
        self.service.process_event(
            GestureEvent(GestureType.OPEN_PALM, 0.30, "e2e-low", None, synthetic_frame()),
            expected_gesture=GestureType.OPEN_PALM,
        )
        self.assertIsNotNone(self.ui._photo)
        self.assertEqual(self.ui._labels["camera_status"].cget("text"), "画面接收中")
        self.assertFalse(self.player.is_playing, "低置信度不应执行播放命令")

    def test_csv_records_match_rendered_gestures(self):
        self.service.process_event(
            GestureEvent(GestureType.OPEN_PALM, 0.95, "e2e-csv", None, synthetic_frame()),
            expected_gesture=GestureType.OPEN_PALM,
        )
        self.service.stop()
        self.service = None

        with self.csv_path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["recognized_gesture"], "open_palm")
        self.assertEqual(rows[0]["tester"], "integration-test")
        self.assertEqual(rows[0]["command_success"], "True")

    def test_window_survives_invalid_frame_and_keeps_running(self):
        bad = np.zeros((12,), dtype=np.uint8)
        self.service.process_event(
            GestureEvent(GestureType.PINCH, 0.9, "e2e-bad", None, bad)
        )
        self.assertEqual(self.ui._labels["camera_status"].cget("text"), "画面显示失败")
        self.assertTrue(self.ui.is_running(), "非法帧不能让界面退出")


if __name__ == "__main__":
    unittest.main()
