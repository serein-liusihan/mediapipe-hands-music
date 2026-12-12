"""Member one's deterministic tests; no camera, model, or vision install needed."""

import contextlib
import hashlib
import io
import json
import math
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from mediapipe_hands_music import gesture_mediapipe as module
from mediapipe_hands_music.demo import DemoPlayer
from mediapipe_hands_music.models import GestureEvent, GestureType, MusicCommand
from mediapipe_hands_music.service import GestureMusicService


def palm(dx=0.0, dy=0.0):
    points = [
        (0.50, 0.80),
        (0.43, 0.73),
        (0.37, 0.66),
        (0.30, 0.59),
        (0.23, 0.52),
        (0.43, 0.60),
        (0.43, 0.48),
        (0.43, 0.37),
        (0.43, 0.26),
        (0.50, 0.58),
        (0.50, 0.44),
        (0.50, 0.31),
        (0.50, 0.18),
        (0.57, 0.60),
        (0.57, 0.47),
        (0.57, 0.36),
        (0.57, 0.25),
        (0.64, 0.64),
        (0.64, 0.54),
        (0.64, 0.45),
        (0.64, 0.36),
    ]
    return [(x + dx, y + dy) for x, y in points]


def pinch():
    points = palm()
    points[4] = (0.43, 0.28)
    return points


def fist():
    points = palm()
    for pip, tip in ((6, 8), (10, 12), (14, 16), (18, 20)):
        points[tip] = (points[pip][0], 0.70)
    return points


def valid_events(events):
    return [event.gesture for event in events if event.gesture is not GestureType.NONE]


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.detector = module.LandmarkGestureDetector()

    def feed(self, points, start=0, count=12, step=0.05, hand="Right"):
        return [
            self.detector.detect(points, now=start + i * step, handedness=hand)
            for i in range(count)
        ]

    def test_open_palm_emits_once_while_held(self):
        events = self.feed(palm(), count=100)
        self.assertEqual(valid_events(events), [GestureType.OPEN_PALM])
        self.assertTrue(all(0 <= e.confidence <= 1 for e in events))
        self.assertTrue(all(e.handedness == "Right" for e in events))

    def test_pinch_emits_once_while_held(self):
        self.assertEqual(
            valid_events(self.feed(pinch(), count=100)), [GestureType.PINCH]
        )

    def test_open_palm_settles_after_vertical_entry_without_waiting_swipe_window(self):
        events = [
            self.detector.detect(palm(dy=-min(i, 4) * 0.04), now=i * 0.05)
            for i in range(15)
        ]
        self.assertEqual(valid_events(events), [GestureType.OPEN_PALM])
        events += self.feed(palm(dy=-0.16), start=0.75, count=60)
        self.assertEqual(valid_events(events), [GestureType.OPEN_PALM])

    def test_brief_settle_after_entry_does_not_trigger_playback(self):
        events = [
            self.detector.detect(palm(dy=-min(i, 4) * 0.04), now=i * 0.05)
            for i in range(9)
        ]
        events += self.feed(None, start=0.45)
        self.assertEqual(valid_events(events), [])

    def test_continuous_vertical_motion_does_not_trigger_static_palm(self):
        events = [
            self.detector.detect(palm(dy=-i * 0.015), now=i * 0.05) for i in range(40)
        ]
        self.assertEqual(valid_events(events), [])

    def test_release_rearms_open_palm(self):
        events = self.feed(palm())
        events += self.feed(fist(), start=0.60, count=18)
        events += self.feed(palm(), start=1.50)
        self.assertEqual(valid_events(events), [GestureType.OPEN_PALM] * 2)

    def test_release_rearms_pinch(self):
        events = self.feed(pinch())
        events += self.feed(fist(), start=0.60, count=18)
        events += self.feed(pinch(), start=1.50)
        self.assertEqual(valid_events(events), [GestureType.PINCH] * 2)

    def test_single_frame_loss_does_not_retrigger(self):
        events = self.feed(palm())
        events.append(self.detector.detect(None, now=0.60))
        events += self.feed(palm(), start=0.65, count=30)
        self.assertEqual(valid_events(events), [GestureType.OPEN_PALM])

    def test_brief_pose_does_not_trigger(self):
        self.assertEqual(valid_events(self.feed(palm(), count=3)), [])

    def test_no_hand_and_closed_hand(self):
        self.assertEqual(valid_events(self.feed(None)), [])
        self.assertEqual(valid_events(self.feed(fist(), start=1)), [])

    def test_swipe_directions(self):
        for direction, expected in (
            (1, GestureType.SWIPE_RIGHT),
            (-1, GestureType.SWIPE_LEFT),
        ):
            with self.subTest(direction=direction):
                detector = module.LandmarkGestureDetector()
                events = [
                    detector.detect(palm(dx=direction * i * 0.05), now=i * 0.05)
                    for i in range(7)
                ]
                self.assertEqual(valid_events(events), [expected])

    def test_swipe_does_not_trigger_open_palm_at_end(self):
        events = [
            self.detector.detect(palm(dx=i * 0.05), now=i * 0.05, handedness="Right")
            for i in range(6)
        ]
        events += self.feed(palm(dx=0.25), start=0.30, count=40)
        self.assertEqual(valid_events(events), [GestureType.SWIPE_RIGHT])

    def test_one_continuous_swipe_does_not_repeat_after_cooldown(self):
        for direction, expected in (
            (-1, GestureType.SWIPE_LEFT),
            (1, GestureType.SWIPE_RIGHT),
        ):
            detector = module.LandmarkGestureDetector()
            events = [
                detector.detect(palm(dx=direction * i * 0.015), now=i * 0.04)
                for i in range(31)
            ]
            self.assertEqual(valid_events(events), [expected])

    def test_return_motion_and_hand_label_change_do_not_trigger_another_swipe(self):
        events = [
            self.detector.detect(palm(dx=i * 0.025), now=i * 0.05, handedness="Right")
            for i in range(13)
        ]
        events += [
            self.detector.detect(
                palm(dx=0.30 - i * 0.025), now=0.65 + i * 0.05, handedness="Left"
            )
            for i in range(13)
        ]
        self.assertEqual(valid_events(events), [GestureType.SWIPE_RIGHT])

    def test_removing_or_closing_hand_rearms_swipe(self):
        for released in (None, fist()):
            self.detector = module.LandmarkGestureDetector()
            events = [
                self.detector.detect(
                    palm(dx=i * 0.025), now=i * 0.05, handedness="Right"
                )
                for i in range(9)
            ]
            events += self.feed(released, start=0.45, count=10)
            events += [
                self.detector.detect(
                    palm(dx=-i * 0.025), now=1.0 + i * 0.05, handedness="Right"
                )
                for i in range(9)
            ]
            self.assertEqual(
                valid_events(events), [GestureType.SWIPE_RIGHT, GestureType.SWIPE_LEFT]
            )

    def test_brief_tracking_loss_does_not_rearm_swipe(self):
        events = [
            self.detector.detect(palm(dx=i * 0.025), now=i * 0.05) for i in range(9)
        ]
        events.append(self.detector.detect(None, now=0.45))
        events += [
            self.detector.detect(palm(dx=0.2 - i * 0.025), now=0.5 + i * 0.05)
            for i in range(20)
        ]
        self.assertEqual(valid_events(events), [GestureType.SWIPE_RIGHT])

    def test_frame_gap_does_not_count_as_observed_hand_release(self):
        events = [
            self.detector.detect(palm(dx=i * 0.025), now=i * 0.05) for i in range(9)
        ]
        events.append(self.detector.detect(None, now=0.45))
        events.append(self.detector.detect(None, now=10.0))
        events += [
            self.detector.detect(palm(dx=-i * 0.025), now=10.05 + i * 0.05)
            for i in range(13)
        ]
        self.assertEqual(valid_events(events), [GestureType.SWIPE_RIGHT])

    def test_swipe_with_relaxed_thumb_and_one_bent_finger(self):
        # Waving need not satisfy the stricter five-finger playback pose.
        for direction, expected in (
            (-1, GestureType.SWIPE_LEFT),
            (1, GestureType.SWIPE_RIGHT),
        ):
            with self.subTest(direction=direction):
                detector = module.LandmarkGestureDetector()
                events = []
                for i in range(7):
                    points = palm()
                    points[4] = (0.46, 0.64)
                    points[20] = (0.64, 0.70)
                    points = [(x + direction * i * 0.025, y) for x, y in points]
                    events.append(detector.detect(points, now=i * 0.08))
                self.assertEqual(valid_events(events), [expected])

    def test_moderate_swipe_in_both_directions(self):
        for direction, expected in (
            (-1, GestureType.SWIPE_LEFT),
            (1, GestureType.SWIPE_RIGHT),
        ):
            detector = module.LandmarkGestureDetector()
            events = [
                detector.detect(palm(dx=direction * i * 0.025), now=i * 0.08)
                for i in range(7)
            ]
            self.assertEqual(valid_events(events), [expected])

    def test_two_finger_stationary_hand_does_not_trigger_playback(self):
        points = palm()
        points[4] = (0.46, 0.64)
        points[20] = (0.64, 0.70)
        points[16] = (0.57, 0.70)
        self.assertEqual(valid_events(self.feed(points, count=100)), [])

    def test_moving_fist_or_pinch_does_not_swipe(self):
        for shape in (fist, pinch):
            detector = module.LandmarkGestureDetector()
            events = [
                detector.detect([(x + i * 0.04, y) for x, y in shape()], now=i * 0.05)
                for i in range(7)
            ]
            self.assertEqual(valid_events(events), [])

    def test_resting_before_swipe_does_not_dilute_motion_speed(self):
        events = self.feed(palm(), count=30)
        events += [
            self.detector.detect(
                palm(dx=i * 0.025), now=1.5 + i * 0.08, handedness="Right"
            )
            for i in range(7)
        ]
        self.assertEqual(
            valid_events(events), [GestureType.OPEN_PALM, GestureType.SWIPE_RIGHT]
        )

    def test_slow_drift_is_not_a_swipe(self):
        events = [
            self.detector.detect(palm(dx=i * 0.008), now=i * 0.1) for i in range(40)
        ]
        self.assertFalse(
            any(
                e.gesture in (GestureType.SWIPE_LEFT, GestureType.SWIPE_RIGHT)
                for e in events
            )
        )

    def test_relaxed_pose_after_swipe_does_not_rearm_playback(self):
        events = [
            self.detector.detect(palm(dx=i * 0.025), now=i * 0.08, handedness="Right")
            for i in range(7)
        ]
        relaxed = palm()
        relaxed[4] = (0.46, 0.64)
        relaxed = [(x + 0.15, y) for x, y in relaxed]
        events += self.feed(relaxed, start=0.55, count=20)
        events += self.feed(palm(dx=0.15), start=1.55, count=20)
        self.assertEqual(valid_events(events), [GestureType.SWIPE_RIGHT])

    def test_diagnostics_identify_no_hand_and_insufficient_motion(self):
        self.detector.detect(None, now=0)
        self.assertEqual(self.detector.diagnostics["reset"], "no_valid_hand")
        self.feed(palm(), start=0.1, count=4)
        self.assertEqual(self.detector.diagnostics["motion"], "too_small")
        self.assertEqual(self.detector.diagnostics["dx"], 0.0)

    def test_vertical_and_diagonal_motion_do_not_swipe(self):
        for x_step in (0, 0.04):
            detector = module.LandmarkGestureDetector()
            events = [
                detector.detect(palm(dx=i * x_step, dy=i * 0.06), now=i * 0.05)
                for i in range(6)
            ]
            self.assertEqual(valid_events(events), [])

    def test_small_jitter_does_not_swipe(self):
        events = [
            self.detector.detect(palm(dx=0.01 * (-1) ** i), now=i * 0.05)
            for i in range(30)
        ]
        self.assertEqual(valid_events(events), [GestureType.OPEN_PALM])

    def test_tracking_jump_does_not_swipe(self):
        events = [
            self.detector.detect(palm(dx=dx), now=i * 0.05)
            for i, dx in enumerate((0, 0.02, 0.50, 0.51))
        ]
        self.assertEqual(valid_events(events), [])

    def test_tracking_loss_does_not_bridge_swipe(self):
        self.detector.detect(palm(), now=0, handedness="Right")
        self.detector.detect(palm(dx=0.08), now=0.05, handedness="Right")
        self.detector.detect(None, now=0.10)
        event = self.detector.detect(palm(dx=0.25), now=0.15, handedness="Right")
        self.assertIs(event.gesture, GestureType.NONE)

    def test_alternating_hand_labels_preserve_continuous_swipes(self):
        for direction, expected in (
            (-1, GestureType.SWIPE_LEFT),
            (1, GestureType.SWIPE_RIGHT),
        ):
            detector = module.LandmarkGestureDetector()
            events = [
                detector.detect(
                    palm(dx=direction * i * 0.025),
                    now=i * 0.04,
                    handedness="Left" if i % 2 else "Right",
                )
                for i in range(9)
            ]
            self.assertEqual(valid_events(events), [expected])

    def test_sustained_hand_change_does_not_bridge_swipe(self):
        events = [self.detector.detect(palm(), now=0, handedness="Right")]
        events += [
            self.detector.detect(palm(dx=dx), now=now, handedness="Left")
            for dx, now in (
                (0.04, 0.05),
                (0.08, 0.10),
                (0.13, 0.15),
                (0.18, 0.21),
                (0.22, 0.26),
            )
        ]
        self.assertEqual(valid_events(events), [])
        self.assertEqual(self.detector._last_hand, "Left")

    def test_label_flicker_does_not_hide_a_tracking_jump(self):
        events = [
            self.detector.detect(
                palm(dx=dx), now=i * 0.04, handedness="Left" if i % 2 else "Right"
            )
            for i, dx in enumerate((0, 0.02, 0.5, 0.52, 0.53))
        ]
        self.assertEqual(valid_events(events), [])

    def test_long_frame_gap_does_not_count_as_hold(self):
        self.detector.detect(palm(), now=0)
        self.assertIs(self.detector.detect(palm(), now=10).gesture, GestureType.NONE)

    def test_rotated_scaled_and_mirrored_open_hands(self):
        for angle, scale in ((0, 0.5), (math.pi / 3, 1), (math.pi, 0.8)):
            for mirror in (1, -1):
                points = [
                    (
                        scale * (mirror * x * math.cos(angle) - y * math.sin(angle)),
                        scale * (mirror * x * math.sin(angle) + y * math.cos(angle)),
                    )
                    for x, y in palm()
                ]
                self.detector = module.LandmarkGestureDetector()
                self.assertEqual(
                    valid_events(self.feed(points)), [GestureType.OPEN_PALM]
                )

    def test_degenerate_missing_and_nonfinite_landmarks(self):
        for points in ([], [(0, 0)] * 21, [(math.nan, 0)] * 21, [(0, math.inf)] * 21):
            self.detector = module.LandmarkGestureDetector()
            self.assertEqual(valid_events(self.feed(points)), [])

    def test_timestamps_unique_even_if_wall_clock_stops(self):
        with patch.object(module, "datetime") as date:
            date.now.return_value = datetime(2026, 12, 9, tzinfo=timezone.utc)
            events = self.feed(None)
        stamps = [datetime.fromisoformat(e.timestamp) for e in events]
        self.assertEqual(len(set(stamps)), len(events))
        self.assertEqual(stamps, sorted(stamps))
        self.assertTrue(all(s.utcoffset().total_seconds() == 0 for s in stamps))

    def test_invalid_times_and_config(self):
        self.detector.detect(None, now=1)
        for now in (0, math.inf, math.nan):
            with self.assertRaises(ValueError):
                self.detector.detect(None, now=now)
        for value in (0, -1, math.inf, math.nan):
            with self.assertRaises(ValueError):
                module.GestureConfig(hold_seconds=value)

    def test_existing_service_receives_each_command_once(self):
        player = DemoPlayer()
        player.execute = MagicMock(wraps=player.execute)
        service = GestureMusicService(MagicMock(), player, MagicMock())
        with contextlib.redirect_stdout(io.StringIO()):
            events = self.feed(palm())
            events += self.feed(fist(), start=0.60, count=18)
            events += self.feed(palm(), start=1.50)
            events += self.feed(fist(), start=2.10, count=18)
            events += self.feed(pinch(), start=3.00)
            events += self.feed(fist(), start=3.60, count=18)
            events += [
                self.detector.detect(palm(dx=-i * 0.05), now=4.50 + i * 0.05)
                for i in range(6)
            ]
            events += self.feed(fist(), start=4.80, count=18)
            events += [
                self.detector.detect(palm(dx=i * 0.05), now=5.70 + i * 0.05)
                for i in range(6)
            ]
            for event in events:
                service.process_event(event)
        commands = [call.args[0].command for call in player.execute.call_args_list]
        self.assertEqual(
            commands,
            [
                MusicCommand.PLAY,
                MusicCommand.PAUSE,
                MusicCommand.TOGGLE_MUTE,
                MusicCommand.PREVIOUS,
                MusicCommand.NEXT,
            ],
        )


class AdapterTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.model = Path(directory.name) / "模型.task"
        self.model.write_bytes(b"fake model")
        self.cv = MagicMock()
        self.mp = MagicMock()
        self.camera = self.cv.VideoCapture.return_value
        self.frame = SimpleNamespace(size=640 * 480 * 3, shape=(480, 640, 3))
        self.frame.copy = lambda: SimpleNamespace(shape=(480, 640, 3), dtype="uint8")
        self.camera.read.return_value = (True, self.frame)
        self.cv.flip.return_value = self.frame
        self.landmarker = (
            self.mp.tasks.vision.HandLandmarker.create_from_options.return_value
        )
        self.landmarker.detect_for_video.return_value = SimpleNamespace(
            hand_landmarks=[], handedness=[]
        )
        imports = patch.object(
            module.importlib,
            "import_module",
            side_effect={"cv2": self.cv, "mediapipe": self.mp}.__getitem__,
        )
        imports.start()
        self.addCleanup(imports.stop)
        self.recognizer = module.MediaPipeGestureRecognizer(model_path=self.model)
        self.addCleanup(self.recognizer.stop)

    def test_start_stop_are_idempotent_and_restart_works(self):
        self.recognizer.start()
        self.recognizer.start()
        self.cv.VideoCapture.assert_called_once_with(0)
        self.mp.tasks.BaseOptions.assert_called_once_with(
            model_asset_buffer=b"fake model"
        )
        self.recognizer.stop()
        self.recognizer.stop()
        self.camera.release.assert_called_once()
        self.landmarker.close.assert_called_once()
        self.recognizer.start()
        self.assertEqual(self.cv.VideoCapture.call_count, 2)

    def test_read_before_start_is_clear_error(self):
        with self.assertRaisesRegex(RuntimeError, "start"):
            self.recognizer.read_event()

    def test_debug_frame_is_opt_in_and_cleared_on_stop(self):
        self.recognizer.start()
        self.recognizer.read_event()
        self.assertIsNone(self.recognizer.debug_frame)
        preview = module.MediaPipeGestureRecognizer(
            model_path=self.model, retain_debug_frame=True
        )
        self.addCleanup(preview.stop)
        preview.start()
        preview.read_event()
        self.assertIs(preview.debug_frame, self.frame)
        preview.stop()
        self.assertIsNone(preview.debug_frame)

    def test_debug_frame_is_cleared_on_camera_failure(self):
        preview = module.MediaPipeGestureRecognizer(
            model_path=self.model, retain_debug_frame=True
        )
        self.addCleanup(preview.stop)
        preview.start()
        preview.read_event()
        self.camera.read.return_value = (False, None)
        with self.assertRaises(RuntimeError):
            preview.read_event()
        self.assertIsNone(preview.debug_frame)

    def test_missing_model_does_not_open_camera(self):
        self.model.unlink()
        with self.assertRaisesRegex(FileNotFoundError, "download-model"):
            self.recognizer.start()
        self.cv.VideoCapture.assert_not_called()

    def test_missing_dependencies_have_install_hint(self):
        with (
            patch.object(module.importlib, "import_module", side_effect=ImportError),
            self.assertRaisesRegex(RuntimeError, "vision"),
        ):
            self.recognizer.start()

    def test_camera_open_failure_cleans_resources(self):
        self.camera.isOpened.return_value = False
        with self.assertRaisesRegex(RuntimeError, "Cannot open camera"):
            self.recognizer.start()
        self.camera.release.assert_called_once()
        self.landmarker.close.assert_called_once()

    def test_model_failure_does_not_open_camera(self):
        self.mp.tasks.vision.HandLandmarker.create_from_options.side_effect = (
            ValueError("bad model")
        )
        with self.assertRaisesRegex(ValueError, "bad model"):
            self.recognizer.start()
        self.cv.VideoCapture.assert_not_called()

    def test_read_failure_closes_camera_and_model(self):
        self.recognizer.start()
        self.camera.read.return_value = (False, None)
        with self.assertRaisesRegex(RuntimeError, "frame unavailable"):
            self.recognizer.read_event()
        self.camera.release.assert_called_once()
        self.landmarker.close.assert_called_once()

    def test_inference_failure_closes_camera_and_model(self):
        self.recognizer.start()
        self.landmarker.detect_for_video.side_effect = RuntimeError("inference failed")
        with self.assertRaisesRegex(RuntimeError, "inference failed"):
            self.recognizer.read_event()
        self.camera.release.assert_called_once()
        self.landmarker.close.assert_called_once()

    def test_no_hand_returns_none_and_video_times_increase(self):
        self.recognizer.start()
        with patch.object(module.time, "monotonic", return_value=5):
            events = [self.recognizer.read_event() for _ in range(3)]
        self.assertEqual(valid_events(events), [])
        self.assertEqual(
            [c.args[1] for c in self.landmarker.detect_for_video.call_args_list],
            [5000, 5001, 5002],
        )
        self.cv.flip.assert_called_with(self.frame, 1)

    def test_landmarks_aspect_ratio_and_handedness_passed_to_detector(self):
        self.recognizer.mirror = False
        self.recognizer.start()
        points = [SimpleNamespace(x=x, y=y) for x, y in palm()]
        self.landmarker.detect_for_video.return_value = SimpleNamespace(
            hand_landmarks=[points],
            handedness=[[SimpleNamespace(category_name="Left", score=0.99)]],
        )
        self.recognizer._detector = MagicMock()
        self.recognizer._detector.detect.return_value = GestureEvent()
        self.recognizer.read_event()
        call = self.recognizer._detector.detect.call_args
        self.assertEqual(call.args[0][0], (0.5, 0.8 * 480 / 640))
        self.assertEqual(call.kwargs["handedness"], "Left")
        self.cv.flip.assert_not_called()

    def test_no_hand_frames_keep_ui_live_without_sending_commands(self):
        self.recognizer.start()
        events = [self.recognizer.read_event() for _ in range(2)]
        self.assertIsNot(events[0].frame, self.frame)
        self.assertIsNot(events[0].frame, events[1].frame)
        ui, player = MagicMock(), MagicMock()
        service = GestureMusicService(self.recognizer, player, ui)
        for event in events:
            self.assertIs(event.gesture, GestureType.NONE)
            service.process_event(event)
            self.assertIs(ui.render.call_args.args[0].frame, event.frame)
        self.assertEqual(ui.render.call_count, 2)
        player.execute.assert_not_called()
        self.cv.line.assert_not_called()
        self.cv.circle.assert_not_called()

    def test_skeleton_uses_image_pixels_and_is_drawn_after_inference(self):
        self.recognizer.start()
        points = [SimpleNamespace(x=x, y=y) for x, y in palm()]

        def infer(*args):
            self.cv.line.assert_not_called()
            self.cv.circle.assert_not_called()
            return SimpleNamespace(hand_landmarks=[points], handedness=[])

        self.landmarker.detect_for_video.side_effect = infer
        event = self.recognizer.read_event()
        # First static observation is suppressed, but still has a skeleton.
        self.assertIs(event.gesture, GestureType.NONE)
        self.assertIsNot(event.frame, self.frame)
        self.cv.cvtColor.assert_called_once_with(self.frame, self.cv.COLOR_BGR2RGB)
        self.assertEqual(self.cv.line.call_count, 21)
        self.assertEqual(self.cv.circle.call_count, 21)
        self.cv.line.assert_any_call(
            event.frame, (320, 384), (275, 350), (0, 220, 0), 2, self.cv.LINE_AA
        )
        self.cv.circle.assert_any_call(
            event.frame, (320, 384), 3, (0, 0, 255), -1, self.cv.LINE_AA
        )

    def test_annotated_event_keeps_metadata_and_serializes_through_service(self):
        self.recognizer.start()
        self.landmarker.detect_for_video.return_value = SimpleNamespace(
            hand_landmarks=[[SimpleNamespace(x=x, y=y) for x, y in palm()]],
            handedness=[],
        )
        source = GestureEvent(GestureType.OPEN_PALM, 0.9, "unique", "Right")
        self.recognizer._detector = MagicMock()
        self.recognizer._detector.detect.return_value = source
        event = self.recognizer.read_event()
        self.assertEqual(
            (event.gesture, event.confidence, event.timestamp, event.handedness),
            (source.gesture, source.confidence, source.timestamp, source.handedness),
        )
        self.assertIsNone(source.frame)
        ui, player = MagicMock(), DemoPlayer()
        player.execute = MagicMock(wraps=player.execute)
        with contextlib.redirect_stdout(io.StringIO()):
            GestureMusicService(self.recognizer, player, ui).process_event(event)
        snapshot = ui.render.call_args.args[0]
        command = player.execute.call_args.args[0]
        self.assertIs(snapshot.frame, event.frame)
        for payload in (event.to_dict(), snapshot.to_dict(), command.to_dict()):
            json.dumps(payload)
        self.assertEqual(event.to_dict()["frame"]["shape"], [480, 640, 3])
        self.assertEqual(event.to_dict()["frame"]["dtype"], "uint8")

    def test_invalid_landmarks_are_not_drawn_outside_frame(self):
        self.recognizer.start()
        points = [SimpleNamespace(x=math.nan, y=0.5) for _ in range(21)]
        points[0] = SimpleNamespace(x=1.0, y=1.0)
        points[1] = SimpleNamespace(x=-0.1, y=0.5)
        points[2] = SimpleNamespace(x=0.5, y=1.1)
        annotated = self.recognizer._annotate_frame(self.frame, points)
        self.cv.line.assert_not_called()
        self.cv.circle.assert_called_once_with(
            annotated, (639, 479), 3, (0, 0, 255), -1, self.cv.LINE_AA
        )

    def test_drawing_failure_releases_resources(self):
        self.recognizer.start()
        self.landmarker.detect_for_video.return_value = SimpleNamespace(
            hand_landmarks=[[SimpleNamespace(x=x, y=y) for x, y in palm()]],
            handedness=[],
        )
        self.cv.line.side_effect = RuntimeError("drawing failed")
        with self.assertRaisesRegex(RuntimeError, "drawing failed"):
            self.recognizer.read_event()
        self.camera.release.assert_called_once()
        self.landmarker.close.assert_called_once()

    def test_stop_closes_model_even_if_camera_release_raises(self):
        self.recognizer.start()
        self.camera.release.side_effect = RuntimeError("release failed")
        with self.assertRaisesRegex(RuntimeError, "release failed"):
            self.recognizer.stop()
        self.landmarker.close.assert_called_once()


class ModelDownloadTests(unittest.TestCase):
    def test_verified_download_is_saved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "models" / "model.task"
            data = b"example model"
            with (
                patch.object(
                    module.urllib.request, "urlopen", return_value=io.BytesIO(data)
                ),
                patch.object(module, "MODEL_SHA256", hashlib.sha256(data).hexdigest()),
            ):
                module.download_model(path)
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_invalid_download_keeps_existing_model_and_removes_temporary_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.task"
            path.write_bytes(b"existing model")
            with (
                patch.object(
                    module.urllib.request,
                    "urlopen",
                    return_value=io.BytesIO(b"truncated"),
                ),
                self.assertRaisesRegex(RuntimeError, "checksum"),
            ):
                module.download_model(path)
            self.assertEqual(path.read_bytes(), b"existing model")
            self.assertEqual(list(path.parent.iterdir()), [path])


if __name__ == "__main__":
    unittest.main()
