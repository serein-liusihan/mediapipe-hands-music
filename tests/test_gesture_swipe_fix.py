"""Guards for the swipe-detection tuning done during acceptance testing.

The thresholds in GestureConfig were relaxed after real-footage retests: 0.12
swipe_distance rejected roughly half of genuine strokes, and the peak-to-peak
"is the hand still" test misread a slow horizontal stroke as a resting palm.
These tests pin both the new behaviour and the behaviour that must not regress:
a hand creeping sideways must not skip a track, and pulling the hand back after
a delivered stroke must not fire the opposite command.

No camera, model or vision package is required.
"""

import unittest

from mediapipe_hands_music import gesture_mediapipe as module
from mediapipe_hands_music.models import GestureType

from test_gesture_mediapipe import palm

FPS = 30


def stroke(detector, distance, duration, direction, start=0.0):
    """Move the palm horizontally at constant speed and return fired events."""
    events = []
    steps = max(3, int(duration * FPS))
    for index in range(steps):
        fraction = index / (steps - 1)
        event = detector.detect(
            palm(dx=direction * distance * fraction),
            now=start + index / FPS,
        )
        if event.gesture is not GestureType.NONE:
            events.append(event.gesture)
    return events, start + steps / FPS


def hold(detector, duration, start):
    """Keep the hand out of frame, i.e. release whatever was latched."""
    steps = max(1, int(duration * FPS))
    for index in range(steps):
        detector.detect(None, now=start + index / FPS)
    return start + steps / FPS


class RelaxedDistanceTests(unittest.TestCase):
    def test_small_right_stroke_is_accepted(self):
        # 0.07 in 0.30 s was thrown away by the old 0.12 gate.
        events, _ = stroke(module.LandmarkGestureDetector(), 0.07, 0.30, +1)
        self.assertEqual(events, [GestureType.SWIPE_RIGHT])

    def test_small_left_stroke_is_accepted(self):
        events, _ = stroke(module.LandmarkGestureDetector(), 0.07, 0.30, -1)
        self.assertEqual(events, [GestureType.SWIPE_LEFT])

    def test_left_and_right_are_symmetric(self):
        # Both directions travel the same path, so both must decide the same.
        for distance, duration in ((0.10, 0.35), (0.07, 0.30), (0.06, 0.30)):
            with self.subTest(distance=distance, duration=duration):
                right, _ = stroke(
                    module.LandmarkGestureDetector(), distance, duration, +1
                )
                left, _ = stroke(
                    module.LandmarkGestureDetector(), distance, duration, -1
                )
                self.assertEqual(bool(right), bool(left))
                if right:
                    self.assertEqual(right, [GestureType.SWIPE_RIGHT])
                    self.assertEqual(left, [GestureType.SWIPE_LEFT])


class SlowStrokeTests(unittest.TestCase):
    def test_creeping_sideways_does_not_swipe(self):
        # Deliberately below swipe_speed: a hand drifting across the frame at a
        # constant 0.17/s must not skip a track.
        events, _ = stroke(module.LandmarkGestureDetector(), 0.12, 0.70, +1)
        self.assertEqual(events, [])

    def test_slow_drift_does_not_become_open_palm(self):
        # The original bug: a slow stroke has a tiny peak-to-peak span, so the
        # hold detector considered it still and fired OPEN_PALM mid-stroke.
        events, _ = stroke(module.LandmarkGestureDetector(), 0.10, 1.00, -1)
        self.assertNotIn(GestureType.OPEN_PALM, events)


class PullBackTests(unittest.TestCase):
    def test_pulling_back_after_stroke_is_not_a_new_command(self):
        detector = module.LandmarkGestureDetector()
        first, now = stroke(detector, 0.10, 0.30, +1)
        self.assertEqual(first, [GestureType.SWIPE_RIGHT])
        now = hold(detector, 0.90, now)
        back, _ = stroke(detector, 0.06, 0.30, -1, start=now)
        self.assertEqual(back, [])

    def test_genuine_reverse_stroke_still_fires(self):
        detector = module.LandmarkGestureDetector()
        first, now = stroke(detector, 0.10, 0.30, +1)
        self.assertEqual(first, [GestureType.SWIPE_RIGHT])
        now = hold(detector, 0.90, now)
        reverse, _ = stroke(detector, 0.20, 0.30, -1, start=now)
        self.assertEqual(reverse, [GestureType.SWIPE_LEFT])

    def test_reverse_after_the_window_still_fires(self):
        detector = module.LandmarkGestureDetector()
        first, now = stroke(detector, 0.10, 0.30, +1)
        self.assertEqual(first, [GestureType.SWIPE_RIGHT])
        now = hold(detector, 2.00, now)
        reverse, _ = stroke(detector, 0.10, 0.30, -1, start=now)
        self.assertEqual(reverse, [GestureType.SWIPE_LEFT])


class RestingPalmTests(unittest.TestCase):
    def test_resting_palm_still_opens(self):
        detector = module.LandmarkGestureDetector()
        events = []
        for index in range(40):
            gesture = detector.detect(palm(), now=index * 0.033).gesture
            if gesture is not GestureType.NONE:
                events.append(gesture)
        self.assertIn(GestureType.OPEN_PALM, events)
        self.assertNotIn(GestureType.SWIPE_LEFT, events)
        self.assertNotIn(GestureType.SWIPE_RIGHT, events)

    def test_small_jitter_does_not_swipe(self):
        # +-0.02 across the frame is tremor, not intent.
        detector = module.LandmarkGestureDetector()
        events = []
        for index in range(30):
            gesture = detector.detect(
                palm(dx=0.02 * (-1) ** index), now=index * 0.05
            ).gesture
            if gesture in (GestureType.SWIPE_LEFT, GestureType.SWIPE_RIGHT):
                events.append(gesture)
        self.assertEqual(events, [])


if __name__ == "__main__":
    unittest.main()
