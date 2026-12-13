"""Regression coverage for PR #5's three-transition handedness rule."""

import unittest

from mediapipe_hands_music.gesture_mediapipe import LandmarkGestureDetector
from mediapipe_hands_music.models import GestureType

from test_gesture_mediapipe import palm, valid_events


class HandLabelFlickerTests(unittest.TestCase):
    def test_short_swipe_with_three_label_changes_emits_once(self):
        # The distance gate is reached only on the fourth, uncertain frame.
        # Returning to the established label is also a real label transition.
        for direction, expected in (
            (-1, GestureType.SWIPE_LEFT),
            (1, GestureType.SWIPE_RIGHT),
        ):
            with self.subTest(direction=direction):
                detector = LandmarkGestureDetector()
                events = [
                    detector.detect(
                        palm(dx=direction * dx),
                        now=i * 0.05,
                        handedness=label,
                    )
                    for i, (dx, label) in enumerate(
                        zip((0, 0.02, 0.04, 0.07), ("Right", "Left", "Right", "Left"))
                    )
                ]
                self.assertEqual(valid_events(events), [expected])
                events.extend(
                    detector.detect(
                        palm(dx=direction * 0.07),
                        now=0.20 + i * 0.05,
                        handedness="Left" if i % 2 else "Right",
                    )
                    for i in range(30)
                )
                self.assertEqual(valid_events(events), [expected])

    def test_repeated_new_label_does_not_count_as_flicker(self):
        detector = LandmarkGestureDetector()
        events = [detector.detect(palm(), now=0, handedness="Right")]
        events.extend(
            detector.detect(palm(dx=dx), now=now, handedness="Left")
            for now, dx in ((0.05, 0.02), (0.10, 0.04), (0.15, 0.07), (0.21, 0.08))
        )
        self.assertEqual(valid_events(events), [])

    def test_old_label_changes_do_not_allow_a_new_uncertain_swipe(self):
        detector = LandmarkGestureDetector()
        events = [
            detector.detect(palm(), now=i * 0.05, handedness=label)
            for i, label in enumerate(("Right", "Left", "Right", "Left", "Right"))
        ]
        events.extend(
            detector.detect(palm(dx=dx), now=now, handedness=label)
            for now, dx, label in (
                (0.35, 0.03, "Right"),
                (0.50, 0.05, "Right"),
                (0.55, 0.07, "Left"),
                (0.60, 0.12, "Left"),
            )
        )
        self.assertEqual(valid_events(events), [])

    def test_tracking_jump_discards_previous_flicker_evidence(self):
        detector = LandmarkGestureDetector()
        events = [
            detector.detect(palm(), now=i * 0.02, handedness=label)
            for i, label in enumerate(
                ("Right", "Left", "Right", "Left", "Right", "Left", "Right")
            )
        ]
        events.extend(
            detector.detect(palm(dx=dx), now=now, handedness="Left")
            for now, dx in ((0.16, 0.50), (0.21, 0.52), (0.27, 0.57))
        )
        # The new segment has only one label change, not a flickering track.
        self.assertEqual(valid_events(events), [])

    def test_loss_or_unknown_label_discards_previous_flicker_evidence(self):
        for points in (None, palm()):
            with self.subTest(no_landmarks=points is None):
                detector = LandmarkGestureDetector()
                events = [
                    detector.detect(palm(), now=i * 0.02, handedness=label)
                    for i, label in enumerate(
                        ("Right", "Left", "Right", "Left", "Right", "Left", "Right")
                    )
                ]
                events.append(detector.detect(points, now=0.14, handedness=None))
                events.extend(
                    detector.detect(palm(dx=dx), now=now, handedness=label)
                    for now, dx, label in (
                        (0.16, 0, "Right"),
                        (0.21, 0.02, "Left"),
                        (0.27, 0.07, "Left"),
                    )
                )
                self.assertEqual(valid_events(events), [])

    def test_frame_gap_requires_fresh_flicker_evidence(self):
        detector = LandmarkGestureDetector()
        events = [
            detector.detect(palm(), now=i * 0.02, handedness=label)
            for i, label in enumerate(
                ("Right", "Left", "Right", "Left", "Right", "Left", "Right")
            )
        ]
        events.extend(
            detector.detect(palm(dx=dx), now=now, handedness=label)
            for now, dx, label in (
                (0.60, 0, "Right"),
                (0.65, 0.02, "Left"),
                (0.71, 0.07, "Left"),
            )
        )
        self.assertEqual(valid_events(events), [])


if __name__ == "__main__":
    unittest.main()
