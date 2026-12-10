import json
import unittest

from mediapipe_hands_music.models import (
    GestureEvent,
    GestureType,
    MusicCommand,
    UISnapshot,
    frame_metadata,
)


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

    def test_frame_defaults_to_none(self):
        event = GestureEvent(GestureType.OPEN_PALM, 0.9, "t4")
        snap = UISnapshot(gesture=GestureType.OPEN_PALM)
        self.assertIsNone(event.frame)
        self.assertIsNone(snap.frame)
        self.assertIsNone(event.to_dict()["frame"])
        self.assertIsNone(snap.to_dict()["frame"])

    def test_frame_serializes_to_metadata_not_pixels(self):
        class FakeFrame:
            shape = (480, 640, 3)
            dtype = "uint8"

        snap = UISnapshot(gesture=GestureType.OPEN_PALM, frame=FakeFrame())
        payload = snap.to_dict()
        self.assertEqual(payload["frame"]["type"], "FakeFrame")
        self.assertEqual(payload["frame"]["shape"], [480, 640, 3])
        self.assertEqual(payload["frame"]["dtype"], "uint8")
        json.dumps(payload)
        self.assertIs(snap.frame, snap.frame)

    def test_event_frame_keeps_raw_object(self):
        frame = object()
        event = GestureEvent(GestureType.OPEN_PALM, 0.9, "t5", frame=frame)
        self.assertIs(event.frame, frame)

    def test_frame_metadata_handles_none(self):
        self.assertIsNone(frame_metadata(None))


if __name__ == "__main__":
    unittest.main()
