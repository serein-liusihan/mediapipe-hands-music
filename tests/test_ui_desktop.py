import unittest

from mediapipe_hands_music.models import GestureType, MusicCommand, PlayerStatus, UISnapshot
from mediapipe_hands_music.ui_desktop import (
    DesktopUI,
    command_label,
    format_confidence,
    format_volume,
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


if __name__ == "__main__":
    unittest.main()
