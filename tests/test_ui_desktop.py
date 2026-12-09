import unittest

try:
    import numpy as np
except ImportError:
    np = None

from mediapipe_hands_music.models import GestureType, MusicCommand, PlayerStatus, UISnapshot
from mediapipe_hands_music.ui_desktop import (
    DesktopUI,
    command_label,
    format_confidence,
    format_volume,
    frame_to_ppm,
    gesture_label,
)


class UiHelperTests(unittest.TestCase):
    def test_gesture_labels_cover_core_gestures(self):
        self.assertEqual(gesture_label(GestureType.OPEN_PALM), "五指张开")
        self.assertEqual(gesture_label("swipe_left"), "向左挥动")
        self.assertEqual(gesture_label("pinch"), "拇指与食指捏合")
        self.assertEqual(gesture_label("unknown"), "未知手势")

    def test_command_labels_cover_core_commands(self):
        self.assertEqual(command_label(MusicCommand.PLAY), "播放")
        self.assertEqual(command_label("toggle_mute"), "静音 / 取消静音")
        self.assertEqual(command_label("unknown"), "未知命令")

    def test_values_are_safe_to_display(self):
        self.assertEqual(format_confidence(0.934), "93%")
        self.assertEqual(format_confidence(-1.0), "0%")
        self.assertEqual(format_volume(0.7), "70%")
        self.assertEqual(format_volume(2.0), "100%")

    def test_ui_can_store_a_snapshot_before_window_starts(self):
        ui = DesktopUI()
        snapshot = UISnapshot(
            gesture=GestureType.PINCH,
            confidence=0.88,
            player=PlayerStatus(track_name="song.mp3", is_muted=True),
            message="捏合：已静音",
        )
        ui.render(snapshot)
        self.assertFalse(ui.is_running())
        self.assertEqual(ui._last_snapshot, snapshot)

    @unittest.skipUnless(np is not None, "需要 numpy 验证画面转换")
    def test_bgr_frame_is_converted_to_rgb_ppm(self):
        frame = np.zeros((2, 2, 3), dtype=np.uint8)
        frame[:, :, 2] = 255  # OpenCV BGR red
        ppm = frame_to_ppm(frame, max_width=2, max_height=2)
        parts = ppm.split(b"\n", 3)
        self.assertEqual(parts[:3], [b"P6", b"2 2", b"255"])
        self.assertEqual(parts[3][:3], bytes([255, 0, 0]))

    @unittest.skipUnless(np is not None, "需要 numpy 验证画面缩放")
    def test_large_frame_is_resized_for_the_camera_area(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        ppm = frame_to_ppm(frame, max_width=80, max_height=40)
        self.assertTrue(ppm.startswith(b"P6\n80 40\n255\n"))


if __name__ == "__main__":
    unittest.main()
