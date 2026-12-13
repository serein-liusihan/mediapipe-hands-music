"""Tests for member three's desktop UI, focused on camera frame rendering.

These tests exercise the real Tkinter window. They are skipped automatically
when Tk or NumPy is unavailable so the suite stays runnable on minimal setups.
"""

import unittest

try:
    import tkinter as tk

    TK_AVAILABLE = True
except Exception:  # pragma: no cover - environment dependent
    tk = None
    TK_AVAILABLE = False

try:
    import numpy as np

    NUMPY_AVAILABLE = True
except ImportError:  # pragma: no cover - environment dependent
    np = None
    NUMPY_AVAILABLE = False

from mediapipe_hands_music.models import (
    GestureType,
    MusicCommand,
    PlayerStatus,
    UISnapshot,
)


def _bgr_frame(height: int = 240, width: int = 320, color=(30, 120, 200)):
    """Build a solid BGR frame. color is (B, G, R)."""
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :, 0] = color[0]
    frame[:, :, 1] = color[1]
    frame[:, :, 2] = color[2]
    return frame


@unittest.skipUnless(NUMPY_AVAILABLE, "测试画面转换需要 numpy")
class FrameConversionTests(unittest.TestCase):
    """frame_to_ppm is pure logic and runs even without a display."""

    def setUp(self):
        from mediapipe_hands_music.ui_desktop import frame_to_ppm

        self.frame_to_ppm = staticmethod(frame_to_ppm)

    def test_ppm_header_and_size(self):
        frame = _bgr_frame(240, 320)
        ppm = self.frame_to_ppm(frame, max_width=640, max_height=420)
        self.assertTrue(ppm.startswith(b"P6\n320 240\n255\n"))
        self.assertEqual(len(ppm), 15 + 320 * 240 * 3)

    def test_bgr_is_swapped_to_rgb(self):
        # Pure blue in BGR must become pure blue in RGB payload.
        frame = _bgr_frame(4, 4, color=(255, 0, 0))
        ppm = self.frame_to_ppm(frame, max_width=64, max_height=64)
        body = ppm.split(b"255\n", 1)[1]
        # RGB triplets: (R, G, B) == (0, 0, 255)
        self.assertEqual(tuple(body[0:3]), (0, 0, 255))

    def test_large_frame_is_downscaled(self):
        frame = _bgr_frame(720, 1280)
        ppm = self.frame_to_ppm(frame, max_width=320, max_height=240)
        width, height = map(int, ppm.split(b"\n")[1].split())
        self.assertLessEqual(width, 320)
        self.assertLessEqual(height, 240)
        self.assertGreater(width, 0)
        self.assertGreater(height, 0)

    def test_small_frame_is_not_upscaled(self):
        frame = _bgr_frame(100, 160)
        ppm = self.frame_to_ppm(frame, max_width=640, max_height=420)
        self.assertTrue(ppm.startswith(b"P6\n160 100\n255\n"))

    def test_invalid_shape_is_rejected(self):
        with self.assertRaises(ValueError):
            self.frame_to_ppm(np.zeros((100, 100), dtype=np.uint8))
        with self.assertRaises(ValueError):
            self.frame_to_ppm(np.zeros((0, 100, 3), dtype=np.uint8))

    def test_float_frame_is_cast_safely(self):
        frame = np.full((8, 8, 3), 999.0)
        ppm = self.frame_to_ppm(frame, max_width=64, max_height=64)
        body = ppm.split(b"255\n", 1)[1]
        self.assertEqual(tuple(body[0:3]), (255, 255, 255))


@unittest.skipUnless(TK_AVAILABLE, "需要 Tk 才能测试桌面窗口")
@unittest.skipUnless(NUMPY_AVAILABLE, "需要 numpy 才能构造测试画面")
class DesktopUIFrameTests(unittest.TestCase):
    """Verify the window really shows a frame and really falls back."""

    def setUp(self):
        from mediapipe_hands_music.ui_desktop import DesktopUI

        self.ui = DesktopUI(title="UI frame test")
        try:
            self.ui.start()
        except Exception as exc:  # pragma: no cover - display missing
            self.skipTest(f"无法创建 Tk 窗口: {exc}")

    def tearDown(self):
        self.ui.stop()

    def test_frame_is_displayed_and_status_reports_receiving(self):
        snapshot = UISnapshot(
            GestureType.OPEN_PALM,
            0.95,
            PlayerStatus(track_name="test.mp3", is_playing=True),
            "五指张开：开始播放",
            _bgr_frame(),
        )
        self.ui.render(snapshot)
        self.assertIsNotNone(self.ui._photo, "应该生成一张可显示的图片")
        self.assertEqual(self.ui._labels["camera_status"].cget("text"), "画面接收中")
        image_label = self.ui._labels["camera_image"]
        self.assertTrue(image_label.winfo_ismapped(), "画面标签应该可见")
        self.assertFalse(
            self.ui._labels["camera_placeholder"].winfo_ismapped(),
            "有画面时不应显示占位符",
        )
        self.assertTrue(self.ui.is_running())

    def test_missing_frame_shows_placeholder(self):
        self.ui.render(
            UISnapshot(
                GestureType.OPEN_PALM,
                0.95,
                PlayerStatus(track_name="test.mp3"),
                "识别成功但没有画面帧",
                None,
            )
        )
        self.assertTrue(
            self.ui._labels["camera_placeholder"].winfo_ismapped(),
            "frame 为 None 时应显示占位符",
        )
        self.assertFalse(self.ui._labels["camera_image"].winfo_ismapped())
        self.assertEqual(self.ui._labels["camera_status"].cget("text"), "识别结果已接收")

    def test_frame_disappears_after_having_shown_one(self):
        self.ui.render(
            UISnapshot(GestureType.OPEN_PALM, 0.9, PlayerStatus(), "有画面", _bgr_frame())
        )
        self.assertTrue(self.ui._labels["camera_image"].winfo_ismapped())
        self.ui.render(UISnapshot(GestureType.NONE, 0.0, PlayerStatus(), "无画面", None))
        self.assertFalse(
            self.ui._labels["camera_image"].winfo_ismapped(),
            "帧消失后画面标签必须隐藏",
        )
        self.assertTrue(self.ui._labels["camera_placeholder"].winfo_ismapped())
        self.assertEqual(self.ui._labels["camera_status"].cget("text"), "等待识别模块")

    def test_bad_frame_does_not_crash_ui(self):
        bad_frame = np.zeros((10,), dtype=np.uint8)  # 非法维度
        self.ui.render(
            UISnapshot(GestureType.PINCH, 0.9, PlayerStatus(), "非法帧", bad_frame)
        )
        self.assertEqual(self.ui._labels["camera_status"].cget("text"), "画面显示失败")
        self.assertTrue(self.ui.is_running(), "非法帧不应让界面退出")

    def test_player_and_gesture_labels_update(self):
        status = PlayerStatus(
            is_playing=True,
            is_muted=True,
            track_name="track-2.mp3",
            volume=0.0,
            last_command=MusicCommand.TOGGLE_MUTE,
            success=True,
        )
        self.ui.render(
            UISnapshot(GestureType.PINCH, 0.93, status, "捏合：已静音", _bgr_frame())
        )
        self.assertEqual(self.ui._labels["gesture"].cget("text"), "拇指与食指捏合")
        self.assertEqual(self.ui._labels["track"].cget("text"), "track-2.mp3")
        self.assertEqual(self.ui._labels["playing"].cget("text"), "播放中")
        self.assertEqual(self.ui._labels["muted"].cget("text"), "已静音")
        self.assertEqual(self.ui._labels["volume"].cget("text"), "音量 0%")
        self.assertEqual(self.ui._labels["command"].cget("text"), "最近命令：静音 / 取消静音")

    def test_multiple_frames_keep_updating(self):
        for step in range(3):
            frame = _bgr_frame(240, 320, color=(20 * step, 60, 180))
            self.ui.render(
                UISnapshot(GestureType.SWIPE_RIGHT, 0.9, PlayerStatus(), f"第{step}帧", frame)
            )
            self.assertIsNotNone(self.ui._photo)
        self.assertTrue(self.ui.is_running())


if __name__ == "__main__":
    unittest.main()
