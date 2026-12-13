"""Synthetic regressions for PR1 feedback; not camera acceptance results."""

import contextlib
import io
import json
import unittest
from unittest.mock import patch

from manual_gesture_check import TrialRecognizer, main
from test_gesture_mediapipe import fist, palm, pinch, valid_events

from mediapipe_hands_music.gesture_mediapipe import LandmarkGestureDetector
from mediapipe_hands_music.models import GestureType


class ReviewRegressionTests(unittest.TestCase):
    def feed(self, detector, shape, start, count, hand="Right"):
        return [
            detector.detect(shape, now=start + i * 0.05, handedness=hand)
            for i in range(count)
        ]

    def test_static_latch_survives_short_loss_and_label_change(self):
        for shape in (palm(), pinch()):
            for dropout in (None, fist()):
                with self.subTest(shape=shape, dropout=dropout):
                    detector = LandmarkGestureDetector()
                    events = self.feed(detector, shape, 0, 12)
                    events += self.feed(detector, dropout, 0.6, 10)
                    events += self.feed(detector, shape, 1.1, 80, "Left")
                    self.assertEqual(len(valid_events(events)), 1)

    def test_long_observed_release_rearms_both_static_poses(self):
        for shape, expected in (
            (palm(), GestureType.OPEN_PALM),
            (pinch(), GestureType.PINCH),
        ):
            for released in (None, fist()):
                detector = LandmarkGestureDetector()
                events = self.feed(detector, shape, 0, 12)
                events += self.feed(detector, released, 0.6, 18)
                events += self.feed(detector, shape, 1.5, 20)
                self.assertEqual(valid_events(events), [expected, expected])

    def test_missing_frames_do_not_count_as_static_release(self):
        detector = LandmarkGestureDetector()
        events = self.feed(detector, pinch(), 0, 12)
        events += self.feed(detector, None, 0.6, 1)
        events += self.feed(detector, None, 10, 1)
        events += self.feed(detector, pinch(), 10.05, 30)
        self.assertEqual(valid_events(events), [GestureType.PINCH])

    def test_transition_cannot_emit_again_after_only_066_seconds(self):
        detector = LandmarkGestureDetector()
        events = self.feed(detector, palm(), 0, 8)
        events += self.feed(detector, pinch(), 0.4, 13)
        events.append(detector.detect(pinch(), now=1.01, handedness="Right"))
        self.assertEqual(valid_events(events), [GestureType.OPEN_PALM])

    def test_failed_horizontal_swipe_has_static_suppression_tail(self):
        for direction in (-1, 1):
            detector = LandmarkGestureDetector()
            events = [
                detector.detect(palm(dx=direction * i * 0.01), now=i * 0.05)
                for i in range(13)
            ]
            events += self.feed(detector, palm(dx=direction * 0.12), 0.65, 8)
            self.assertEqual(valid_events(events), [])
            self.assertTrue(detector.diagnostics["static_blocked"])
            events += self.feed(detector, palm(dx=direction * 0.12), 1.05, 30)
            self.assertEqual(valid_events(events), [GestureType.OPEN_PALM])

    def test_relaxed_three_finger_palm_emits_once(self):
        points = palm()
        points[4] = (0.46, 0.64)
        points[20] = (0.64, 0.70)
        detector = LandmarkGestureDetector()
        self.assertEqual(
            valid_events(self.feed(detector, points, 0, 60)), [GestureType.OPEN_PALM]
        )

    def test_trace_contains_full_diagnostics_on_every_path(self):
        recognizer = TrialRecognizer()
        recognizer.trace = io.StringIO()
        recognizer.phase = "open_palm:1:observe"
        for i, shape in enumerate((None, palm(), pinch(), fist())):
            expected = recognizer._detector.detect(shape, now=i * 0.05)
            with patch(
                "manual_gesture_check.MediaPipeGestureRecognizer.read_event",
                return_value=expected,
            ):
                self.assertIs(recognizer.read_event(), expected)
            row = json.loads(recognizer.trace.getvalue().splitlines()[-1])
            for key in (
                "pose",
                "score",
                "hand_valid",
                "static_blocked",
                "static_hold_seconds",
                "static_dx",
                "static_dy",
                "motion",
            ):
                self.assertIn(key, row)
            for key, value in recognizer.diagnostics.items():
                self.assertEqual(row[key], value)
            self.assertEqual(row["timestamp"], expected.timestamp)
            self.assertEqual(row["phase"], recognizer.phase)

    def test_help_exits_successfully_without_camera(self):
        with (
            contextlib.redirect_stdout(io.StringIO()) as output,
            self.assertRaises(SystemExit) as result,
        ):
            main(["--help"])
        self.assertEqual(result.exception.code, 0)
        self.assertIn("80%/90%", output.getvalue())


if __name__ == "__main__":
    unittest.main()
