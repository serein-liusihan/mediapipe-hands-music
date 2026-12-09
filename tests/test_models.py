import unittest

from mediapipe_hands_music.models import GestureEvent, GestureType, MusicCommand


class ModelTests(unittest.TestCase):
    def test_gesture_mapping_is_complete(self):
        expected = {
            GestureType.OPEN_PALM: MusicCommand.PLAY,
            GestureType.SWIPE_LEFT: MusicCommand.PREVIOUS,
            GestureType.SWIPE_RIGHT: MusicCommand.NEXT,
            GestureType.PINCH: MusicCommand.TOGGLE_MUTE,
            GestureType.NONE: MusicCommand.NONE,
        }
        from mediapipe_hands_music.models import GESTURE_TO_COMMAND
        self.assertEqual(GESTURE_TO_COMMAND, expected)

    def test_confidence_range_is_validated(self):
        with self.assertRaises(ValueError):
            GestureEvent(GestureType.OPEN_PALM, 1.1, "t1")
        with self.assertRaises(ValueError):
            GestureEvent(GestureType.OPEN_PALM, -0.1, "t2")

    def test_event_serializes_gesture_name(self):
        payload = GestureEvent(GestureType.PINCH, 0.9, "t3").to_dict()
        self.assertEqual(payload["gesture"], "pinch")
        self.assertEqual(payload["confidence"], 0.9)


if __name__ == "__main__":
    unittest.main()
