"""Validate scoring with synthetic events; these are not human trial results."""

import io
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

from manual_gesture_check import (
    TrialPreview,
    TrialRecognizer,
    assess_recognition_gate,
    collect_trial,
    main,
    summarize,
    wait_for_clear,
)

from mediapipe_hands_music.models import GestureEvent, GestureType


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class Recognizer:
    def __init__(self, clock, events):
        self.clock, self.events = clock, iter(events)

    def read_event(self):
        self.clock.now += 0.1
        value = next(self.events, GestureEvent())
        if isinstance(value, BaseException):
            raise value
        return value


def event(gesture, confidence=0.9):
    return GestureEvent(gesture, confidence)


class ManualScoringTests(unittest.TestCase):
    def test_acceptance_cli_records_environment_and_returns_gate_status(self):
        for counts, code in [([16, 18, 19, 19], 0), ([15, 19, 18, 18], 2)]:
            with self.subTest(counts=counts), tempfile.TemporaryDirectory() as folder:
                with (
                    patch("builtins.input", return_value=""),
                    patch("manual_gesture_check.TrialRecognizer.start"),
                    patch("manual_gesture_check.wait_for_clear", return_value=True),
                    patch(
                        "manual_gesture_check.collect_trial",
                        side_effect=self.gate_rows(counts),
                    ),
                    patch("sys.stdout", new_callable=io.StringIO),
                ):
                    result = main(
                        [
                            "--tester",
                            "synthetic-test-only",
                            "--output-dir",
                            folder,
                            "--acceptance",
                            "--lighting",
                            "synthetic fixture",
                            "--distance-cm",
                            "50",
                            "--method",
                            "mocked events",
                            "--tester-change",
                            "same",
                        ]
                    )
                report = json.loads(
                    next(Path(folder).glob("gesture_summary_*.json")).read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(result, code)
                self.assertEqual(report["recognition_gate"]["passed"], code == 0)
                self.assertEqual(report["completed_trials"], 80)
                self.assertEqual(report["environment"]["tester_change"], "same")
                self.assertEqual(report["environment"]["lighting"], "synthetic fixture")
                self.assertEqual(report["environment"]["distance_cm"], 50)
                self.assertEqual(len(report["source_sha256_at_start"]["detector"]), 64)

    def gate_rows(self, counts, trials=20):
        template = self.run_trial([event(GestureType.OPEN_PALM)])
        return [
            replace(
                template,
                trial=i + group * trials + 1,
                expected_gesture=gesture.value,
                outcome="correct" if i < correct else "no_event",
            )
            for group, (gesture, correct) in enumerate(
                zip(
                    (
                        GestureType.OPEN_PALM,
                        GestureType.SWIPE_LEFT,
                        GestureType.SWIPE_RIGHT,
                        GestureType.PINCH,
                    ),
                    counts,
                )
            )
            for i in range(trials)
        ]

    def test_review_gate_boundaries_and_previous_result(self):
        for counts, passed in [
            ([16, 18, 19, 19], True),
            ([15, 20, 20, 20], False),
            ([16, 17, 19, 19], False),
            ([15, 19, 18, 18], False),
        ]:
            with self.subTest(counts=counts):
                gate = assess_recognition_gate(
                    self.gate_rows(counts), session_complete=True
                )
                self.assertEqual(gate["passed"], passed)

    def test_incomplete_or_interrupted_session_cannot_pass(self):
        rows = self.gate_rows([20] * 4)
        self.assertFalse(
            assess_recognition_gate(rows, session_complete=False)["passed"]
        )
        self.assertFalse(
            assess_recognition_gate(rows[:-1], session_complete=True)["passed"]
        )
        rows.append(replace(rows[0], outcome="aborted"))
        self.assertFalse(assess_recognition_gate(rows, session_complete=True)["passed"])

    def test_more_trials_use_rates_not_fixed_correct_counts(self):
        self.assertFalse(
            assess_recognition_gate(
                self.gate_rows([18] * 4, trials=25), session_complete=True
            )["passed"]
        )
        self.assertTrue(
            assess_recognition_gate(
                self.gate_rows([20, 23, 24, 23], trials=25), session_complete=True
            )["passed"]
        )

    def test_acceptance_requires_environment_before_camera_start(self):
        with patch("manual_gesture_check.TrialRecognizer") as recognizer:
            with (
                patch("sys.stderr", new_callable=io.StringIO),
                self.assertRaises(SystemExit) as raised,
            ):
                main(["--tester", "test", "--output-dir", "unused", "--acceptance"])
            self.assertEqual(raised.exception.code, 2)
            recognizer.assert_not_called()

    def test_preview_does_not_filter_wrong_or_repeated_events(self):
        recognizer = TrialRecognizer()
        recognizer.preview = MagicMock()
        recognizer.phase = "swipe_right:1:observe"
        events = [event(GestureType.SWIPE_LEFT), event(GestureType.SWIPE_RIGHT)]
        with patch(
            "manual_gesture_check.MediaPipeGestureRecognizer.read_event",
            side_effect=events,
        ):
            self.assertIs(recognizer.read_event(), events[0])
            self.assertIs(recognizer.read_event(), events[1])
        self.assertEqual(recognizer.preview.render.call_count, 2)
        self.assertIs(recognizer.preview.render.call_args.args[0], events[1])

    def test_preview_abort_is_not_counted_as_completed_trial(self):
        recognizer = TrialRecognizer()
        recognizer.preview = MagicMock()
        recognizer.preview.render.side_effect = KeyboardInterrupt
        with patch(
            "manual_gesture_check.MediaPipeGestureRecognizer.read_event",
            return_value=event(GestureType.NONE),
        ):
            row = collect_trial(recognizer, GestureType.SWIPE_LEFT, 1, 6)
        self.assertEqual(row.outcome, "aborted")
        self.assertEqual(summarize([row])["swipe_left"]["completed"], 0)

    def test_preview_retains_last_event_until_phase_changes(self):
        cv = MagicMock()
        cv.waitKey.return_value = -1
        cv.getWindowProperty.return_value = 1
        frame = MagicMock()
        frame.shape = (480, 640, 3)
        frame.copy.return_value = frame
        with patch("manual_gesture_check.importlib.import_module", return_value=cv):
            preview = TrialPreview(6)
        preview.render(
            GestureEvent(GestureType.SWIPE_LEFT, 0.8, frame=frame),
            {},
            "swipe_right:1:observe",
        )
        preview.render(GestureEvent(frame=frame), {}, "swipe_right:1:observe")
        self.assertEqual((preview.last_event, preview.event_count), ("swipe_left", 1))
        preview.render(GestureEvent(frame=frame), {}, "swipe_right:2:prepare")
        self.assertEqual((preview.last_event, preview.event_count), ("none", 0))
        preview.close()
        cv.destroyWindow.assert_called_once()

    def test_diagnostic_trace_preserves_event_and_records_trial_phase(self):
        recognizer = TrialRecognizer()
        recognizer.trace = io.StringIO()
        recognizer.phase = "swipe_left:1:observe"
        recognizer._detector.detect(None, now=1)
        expected = event(GestureType.NONE)
        with patch(
            "manual_gesture_check.MediaPipeGestureRecognizer.read_event",
            return_value=expected,
        ):
            self.assertIs(recognizer.read_event(), expected)
        row = json.loads(recognizer.trace.getvalue())
        self.assertEqual(row["phase"], "swipe_left:1:observe")
        self.assertEqual(row["reset"], "no_valid_hand")
        self.assertEqual(row["timestamp"], expected.timestamp)

    def run_trial(self, events):
        clock = Clock()
        return collect_trial(
            Recognizer(clock, events), GestureType.OPEN_PALM, 1, 1.0, clock=clock
        )

    def test_single_expected_event_passes(self):
        row = self.run_trial([event(GestureType.OPEN_PALM)])
        self.assertEqual(row.outcome, "correct")
        self.assertEqual(row.event_count, 1)
        self.assertEqual(row.cue_to_first_event_ms, 100)

    def test_wrong_event_then_correct_does_not_pass(self):
        row = self.run_trial([event(GestureType.PINCH), event(GestureType.OPEN_PALM)])
        self.assertEqual(row.outcome, "extra_events")
        self.assertEqual(row.recognized_gesture, "pinch")
        self.assertEqual(len(json.loads(row.observed_events)), 2)

    def test_repeated_correct_event_fails(self):
        row = self.run_trial([event(GestureType.OPEN_PALM)] * 2)
        self.assertEqual(row.outcome, "extra_events")

    def test_no_event_low_confidence_and_wrong_gesture(self):
        for events, expected in (
            ([], "no_event"),
            ([event(GestureType.OPEN_PALM, 0.4)], "low_confidence"),
            ([event(GestureType.PINCH)], "wrong_gesture"),
        ):
            with self.subTest(outcome=expected):
                self.assertEqual(self.run_trial(events).outcome, expected)

    def test_interrupt_keeps_events_but_is_excluded_from_completed(self):
        row = self.run_trial([event(GestureType.OPEN_PALM), KeyboardInterrupt()])
        self.assertEqual(row.outcome, "aborted")
        self.assertEqual(row.event_count, 1)
        self.assertEqual(summarize([row])["open_palm"]["completed"], 0)

    def test_camera_failure_is_explicit(self):
        row = self.run_trial([RuntimeError("camera disconnected")])
        self.assertEqual(row.outcome, "camera_error")
        self.assertIn("disconnected", row.error)

    def test_summary_counts_timeouts_and_wrong_results_in_denominator(self):
        rows = [
            self.run_trial([event(GestureType.OPEN_PALM)]),
            self.run_trial([]),
            self.run_trial([event(GestureType.PINCH)]),
            self.run_trial([RuntimeError("camera")]),
        ]
        summary = summarize(rows)
        self.assertEqual(summary["open_palm"]["completed"], 3)
        self.assertEqual(summary["open_palm"]["correct_fraction"], 1 / 3)
        self.assertIsNone(summary["pinch"]["correct_fraction"])

    def test_suppressed_held_hand_does_not_count_as_removed(self):
        clock = Clock()
        recognizer = Recognizer(clock, [GestureEvent(handedness="Right")] * 40)
        self.assertFalse(wait_for_clear(recognizer, clock=clock, timeout=2))

    def test_no_hand_for_one_second_allows_next_trial(self):
        clock = Clock()
        self.assertTrue(wait_for_clear(Recognizer(clock, []), clock=clock, timeout=2))


if __name__ == "__main__":
    unittest.main()
