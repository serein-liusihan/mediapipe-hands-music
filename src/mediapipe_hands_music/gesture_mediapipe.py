"""Member one's camera adapter and four-gesture detector.

Setup (Python 3.10+, in the project's virtual environment)::

    python -m pip install -e ".[vision]"
    python -m mediapipe_hands_music.gesture_mediapipe --download-model
    python -m mediapipe_hands_music.gesture_mediapipe

The command prints GestureEvent JSON; Ctrl+C releases the camera. It does not
play music or implement a GUI. Integration: instantiate
MediaPipeGestureRecognizer(), then call start(), read_event(), stop().

Uses MediaPipe Tasks Hand Landmarker (VIDEO mode), not mp.solutions. The model
is stored under sys.prefix/share (normally .venv/share), outside tracked code.
An explicit model_path can be supplied when integrating with another runtime.

Controls: hold an open hand briefly (at least three fingers extended).
Close or remove the hand for at least 0.7 seconds before repeating a static pose.
Swipe a relaxed open hand horizontally in under three quarters of a second.
Remove or close the hand briefly before swiping again; the return motion is ignored.
Left/right use the mirrored camera view by default. Pinch thumb and index,
release to repeat.
Only one hand is tracked. Scores are geometric heuristics, NOT calibrated
probabilities or MediaPipe handedness scores. Thresholds need real-user tuning.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import sys
import tempfile
import time
import urllib.request
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from itertools import pairwise
from pathlib import Path
from typing import Any

from .models import GestureEvent, GestureType

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"
Point = tuple[float, float]
# MediaPipe's 21 hand landmarks: thumb/fingers and the palm perimeter.
_HAND_CHAINS = (
    (0, 1, 2, 3, 4),
    (5, 6, 7, 8),
    (9, 10, 11, 12),
    (13, 14, 15, 16),
    (17, 18, 19, 20),
    (0, 5, 9, 13, 17, 0),
)


def default_model_path() -> Path:
    return Path(sys.prefix) / "share" / "mediapipe_hands_music" / "hand_landmarker.task"


@dataclass(frozen=True, slots=True)
class GestureConfig:
    """Distances use image width or palm size; durations are seconds."""

    hold_seconds: float = 0.35
    release_seconds: float = 0.20
    cooldown_seconds: float = 0.90
    swipe_window: float = 0.75
    # 0.06 comes from the retest: a real left stroke peaked at 0.071 net while
    # a resting palm stays under 0.024 at p90, so 0.08 threw away good strokes.
    swipe_distance: float = 0.06
    # Kept at 0.25: lowering it to 0.20 also accepted a hand creeping sideways
    # at a constant 0.2/s, which is the slow-drag misfire the retest guards
    # against. Distance is the safer knob to relax.
    swipe_speed: float = 0.25
    pinch_ratio: float = 0.32
    max_frame_gap: float = 0.25
    static_release_seconds: float = 0.70
    failed_swipe_block_seconds: float = 0.40
    # Net displacement over the hold window. A slow stroke can look static
    # when judged by the peak-to-peak span alone, so drift is blocked first.
    static_motion_distance: float = 0.015
    # Span that counts as a failed horizontal stroke worth suppressing static
    # poses for; kept above swipe_distance so a resting palm never trips it.
    failed_swipe_span: float = 0.12
    # Pulling the hand back after a stroke is a short opposite excursion. Within
    # this window the opposite direction must travel twice as far to count.
    reversal_block_seconds: float = 1.50

    def __post_init__(self) -> None:
        for name in self.__dataclass_fields__:
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive")


def _distance(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _angle(a: Point, b: Point, c: Point) -> float:
    ab = (a[0] - b[0], a[1] - b[1])
    cb = (c[0] - b[0], c[1] - b[1])
    length = math.hypot(*ab) * math.hypot(*cb)
    if length < 1e-10:
        return 0.0
    cosine = (ab[0] * cb[0] + ab[1] * cb[1]) / length
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


class LandmarkGestureDetector:
    """Hardware-free geometry and temporal filtering.

    detect() accepts 21 (x, y) points in image-width units; the adapter corrects
    the y aspect ratio. Suppressed/uncertain observations return NONE, so a
    held pose does not toggle the existing service on every camera frame.
    Every call receives a distinct ISO 8601 UTC timestamp, even for NONE.
    """

    def __init__(self, config: GestureConfig | None = None) -> None:
        self.config = config or GestureConfig()
        self._history: deque[tuple[float, float, float]] = deque(maxlen=120)
        self._candidate = GestureType.NONE
        self._candidate_since = 0.0
        self._latched = GestureType.NONE
        self._release_since: float | None = None
        self._swipe_latched = False
        self._swipe_release_since: float | None = None
        self._static_block_until = -math.inf
        self._last_emit = -math.inf
        self._last_swipe_dir: GestureType | None = None
        self._last_swipe_at = -math.inf
        self._last_frame: float | None = None
        self._last_hand: str | None = None
        self._pending_hand: str | None = None
        self._pending_hand_since = 0.0
        self._observed_hand: str | None = None
        self._label_changes: deque[float] = deque()
        self._last_center: Point | None = None
        self._last_scale: float | None = None
        self._last_timestamp: datetime | None = None
        # Local debugging only; does not change the shared GestureEvent contract.
        self.diagnostics: dict[str, Any] = {}

    def _event(
        self, gesture: GestureType, score: float, hand: str | None
    ) -> GestureEvent:
        stamp = datetime.now(timezone.utc)
        if self._last_timestamp is not None and stamp <= self._last_timestamp:
            stamp = self._last_timestamp + timedelta(microseconds=1)
        self._last_timestamp = stamp
        self.diagnostics["event"] = gesture.value
        self.diagnostics["swipe_latched"] = self._swipe_latched
        self.diagnostics["static_latched"] = self._latched.value
        self.diagnostics["static_hold_seconds"] = (
            round(self.diagnostics["time"] - self._candidate_since, 4)
            if self._candidate is not GestureType.NONE
            else 0.0
        )
        self.diagnostics["static_release_elapsed"] = (
            round(self.diagnostics["time"] - self._release_since, 4)
            if self._release_since is not None
            else 0.0
        )
        self.diagnostics["static_suppression_remaining"] = round(
            max(0.0, self._static_block_until - self.diagnostics["time"]), 4
        )
        return GestureEvent(
            gesture, score, stamp.isoformat(timespec="microseconds"), hand
        )

    @staticmethod
    def _pose(points: Sequence[Point], scale: float) -> tuple[GestureType, float]:
        angles = [
            _angle(points[mcp], points[pip], points[tip])
            for mcp, pip, tip in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20))
        ]
        extended = [
            angle
            for angle, pip, tip in zip(angles, (6, 10, 14, 18), (8, 12, 16, 20))
            if angle >= 135
            and _distance(points[tip], points[0])
            > 1.08 * _distance(points[pip], points[0])
        ]
        # Same relaxed geometry as waving; pinch is checked first by detect().
        if len(extended) >= 3:
            return GestureType.OPEN_PALM, 0.65 + 0.35 * (min(extended) - 135) / 45
        return GestureType.NONE, 0.0

    @staticmethod
    def _wave_hand(points: Sequence[Point]) -> bool:
        """Allow a relaxed thumb and one bent finger while moving.

        Static playback uses the same relaxed geometry. A fist is never
        eligible; the caller excludes pinches before considering motion.
        """
        extended = sum(
            _angle(points[mcp], points[pip], points[tip]) >= 135
            and _distance(points[tip], points[0])
            > 1.08 * _distance(points[pip], points[0])
            for mcp, pip, tip in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20))
        )
        return extended >= 3

    def _clear_motion(self) -> None:
        self._history.clear()
        self._candidate = GestureType.NONE
        self._last_center = None
        self._last_scale = None

    def _release(self, pose: GestureType, now: float) -> None:
        if pose is self._latched:
            self._release_since = None
        elif self._release_since is None:
            self._release_since = now
        elif now - self._release_since >= self.config.static_release_seconds:
            self._latched = GestureType.NONE
            self._release_since = None

    def _track_hand(self, hand: str | None, now: float) -> bool:
        """Debounce handedness labels; they are classifications, not track IDs.

        Count both directions of label changes on the current continuous track.
        Three changes in 0.30 seconds may allow a swipe through the label gate;
        static gestures still require a stable label. A sustained change resets
        motion before accepting the new hand.
        """
        if hand is None:
            self._label_changes.clear()
        elif self._observed_hand is not None and hand != self._observed_hand:
            self._label_changes.append(now)
        self._observed_hand = hand
        while self._label_changes and now - self._label_changes[0] > 0.30:
            self._label_changes.popleft()
        if self._last_hand is None:
            self._last_hand = hand
        if hand is None or hand == self._last_hand:
            self._pending_hand = None
            return True
        if hand != self._pending_hand:
            self._pending_hand, self._pending_hand_since = hand, now
        if now - self._pending_hand_since < 0.15:
            return False
        self._clear_motion()
        self._last_hand, self._pending_hand = hand, None
        self._label_changes.clear()
        self.diagnostics["reset"] = "stable_hand_change"
        return True

    def _label_flicker(self, now: float) -> bool:
        """True when handedness keeps flipping; a one-off swap is not flicker.

        MediaPipe relabels the same hand several times during a fast stroke,
        which used to veto valid swipes. A genuine hand swap changes once and
        then holds, so it must still be blocked.
        """
        while self._label_changes and now - self._label_changes[0] > 0.30:
            self._label_changes.popleft()
        return len(self._label_changes) >= 3

    def _release_swipe(self, wave_hand: bool, now: float) -> None:
        """Require observed release; cooldown alone cannot end a single swipe."""
        if not self._swipe_latched or wave_hand:
            self._swipe_release_since = None
        elif self._swipe_release_since is None:
            self._swipe_release_since = now
        elif now - self._swipe_release_since >= self.config.release_seconds:
            self._swipe_latched = False
            self._swipe_release_since = None

    def _swipe(self) -> GestureType:
        if len(self._history) < 3:
            self.diagnostics["motion"] = "need_more_frames"
            return GestureType.NONE
        history = list(self._history)
        last = history[-1]
        # Try recent suffixes too: resting before a swipe must not dilute speed.
        path = 0.0
        for index in range(len(history) - 2, -1, -1):
            first = history[index]
            path += abs(history[index + 1][1] - first[1])
            if len(history) - index < 3:
                continue
            duration = last[0] - first[0]
            dx, dy = last[1] - first[1], last[2] - first[2]
            speed = abs(dx) / duration if duration > 0 else 0.0
            if duration < 0.10:
                reason = "too_short"
            elif abs(dx) < self.config.swipe_distance:
                reason = "too_small"
            elif speed < self.config.swipe_speed:
                reason = "too_slow"
            elif abs(dy) > abs(dx) * 0.60:
                reason = "not_horizontal"
            elif abs(dx) < path * 0.80:
                reason = "reversed_direction"
            elif self._is_reversal_return(dx, last[0]):
                reason = "reversal_return"
            else:
                reason = "swipe"
            self.diagnostics.update(
                motion=reason,
                dx=round(dx, 4),
                dy=round(dy, 4),
                duration=round(duration, 4),
                speed=round(speed, 4),
            )
            if reason == "swipe":
                return GestureType.SWIPE_RIGHT if dx > 0 else GestureType.SWIPE_LEFT
        return GestureType.NONE

    def _is_reversal_return(self, dx: float, now: float) -> bool:
        """Reject the short opposite pull-back that follows a delivered stroke.

        After a swipe the tester removes the hand, which drags the palm back the
        other way. That excursion is real motion but not a new command, so the
        opposite direction must clear twice the distance while it is recent.
        """
        if self._last_swipe_dir is None:
            return False
        if now - self._last_swipe_at >= self.config.reversal_block_seconds:
            return False
        direction = (
            GestureType.SWIPE_RIGHT if dx > 0 else GestureType.SWIPE_LEFT
        )
        if direction is self._last_swipe_dir:
            return False
        return abs(dx) < self.config.swipe_distance * 2

    def detect(
        self,
        landmarks: Sequence[Point] | None,
        *,
        now: float,
        handedness: str | None = None,
    ) -> GestureEvent:
        self.diagnostics = {
            "time": now,
            "hand": handedness,
            "reset": "",
            "hand_valid": False,
            "pose": GestureType.NONE.value,
            "score": 0.0,
            "static_dx": None,
            "static_dy": None,
            "static_hold_seconds": 0.0,
            "static_blocked": True,
            "static_block_reason": "no_valid_hand",
            "motion": "not_evaluated",
        }
        if not math.isfinite(now) or (
            self._last_frame is not None and now < self._last_frame
        ):
            raise ValueError("now must be finite and monotonic")
        if (
            self._last_frame is not None
            and now - self._last_frame > self.config.max_frame_gap
        ):
            self._clear_motion()
            self._pending_hand = None
            self._observed_hand = None
            self._label_changes.clear()
            # Missing camera time is not observed release of a held pose.
            self._release_since = None
            self._swipe_release_since = None
            self.diagnostics["reset"] = "frame_gap"
        self._last_frame = now
        valid = (
            landmarks is not None
            and len(landmarks) == 21
            and all(math.isfinite(x) and math.isfinite(y) for x, y in landmarks)
        )
        scale = (
            max(
                _distance(landmarks[0], landmarks[9]),
                _distance(landmarks[5], landmarks[17]),
            )
            if valid
            else 0.0
        )
        if not valid or scale < 0.02:
            self.diagnostics["reset"] = "no_valid_hand"
            self._clear_motion()
            self._last_hand = self._pending_hand = None
            self._observed_hand = None
            self._label_changes.clear()
            self._release(GestureType.NONE, now)
            self._release_swipe(False, now)
            return self._event(GestureType.NONE, 0.0, None)

        center = tuple(
            sum(landmarks[i][axis] for i in (0, 5, 9, 13, 17)) / 5 for axis in (0, 1)
        )
        if self._last_center is not None and (
            _distance(center, self._last_center) > 0.30
            or not 0.60 <= scale / self._last_scale <= 1.65
        ):
            self._clear_motion()
            self._pending_hand = self._observed_hand = None
            self._label_changes.clear()
            self.diagnostics["reset"] = "tracking_jump"
        hand_stable = self._track_hand(handedness, now)
        self._last_center, self._last_scale = center, scale
        self.diagnostics["hand_label_stable"] = hand_stable
        pinch = _distance(landmarks[4], landmarks[8]) / scale
        if pinch <= self.config.pinch_ratio:
            pose = GestureType.PINCH
            score = 0.65 + 0.35 * (1 - pinch / self.config.pinch_ratio)
        else:
            pose, score = self._pose(landmarks, scale)
        wave_hand = pose is not GestureType.PINCH and self._wave_hand(landmarks)
        self.diagnostics.update(
            hand_valid=True,
            pose=pose.value,
            score=round(score, 4),
            wave_hand=wave_hand,
            cooldown_remaining=round(
                max(0.0, self.config.cooldown_seconds - (now - self._last_emit)), 4
            ),
        )
        # Keep playback latched after a swipe even if the thumb relaxes.
        release_pose = (
            GestureType.OPEN_PALM
            if wave_hand and self._latched is GestureType.OPEN_PALM
            else pose
        )
        self._release(release_pose, now)
        self._release_swipe(wave_hand, now)
        if pose is not self._candidate:
            self._candidate, self._candidate_since = pose, now

        if wave_hand and self._swipe_latched:
            self._history.clear()
            self._candidate = GestureType.NONE
            self.diagnostics["motion"] = "wait_for_hand_release"
            self.diagnostics["static_block_reason"] = "swipe_latched"
            return self._event(GestureType.NONE, 0.0, handedness)

        # Swipes take precedence over static open palms. Pinches never swipe.
        if wave_hand:
            self._history.append((now, *center))
            while (
                self._history and now - self._history[0][0] > self.config.swipe_window
            ):
                self._history.popleft()
            swipe = self._swipe()
            # A failed horizontal stroke must not immediately become PLAY.
            # Look at the full recent excursion, not only the last suffix that
            # _swipe inspected. Renew the tail while the excursion is visible.
            horizontal_span = max(p[1] for p in self._history) - min(
                p[1] for p in self._history
            )
            self.diagnostics["horizontal_span"] = round(horizontal_span, 4)
            if (
                swipe is GestureType.NONE
                and horizontal_span >= self.config.failed_swipe_span
            ):
                self._static_block_until = now + self.config.failed_swipe_block_seconds
            if (
                swipe is not GestureType.NONE
                and (hand_stable or self._label_flicker(now))
                and now - self._last_emit >= self.config.cooldown_seconds
            ):
                # A stroke is proven by its trajectory: label flicker during a
                # real swipe must not veto it, but a settled hand swap still
                # clears motion above, so it cannot bridge a stroke.
                self._last_emit = now
                self._latched = GestureType.OPEN_PALM
                self._swipe_latched = True
                self._swipe_release_since = None
                self._last_swipe_dir, self._last_swipe_at = swipe, now
                self._history.clear()
                self._candidate = GestureType.NONE
                self.diagnostics["static_block_reason"] = "swipe_emitted"
                return self._event(swipe, 0.8, handedness)
            if len(self._history) > 1:
                # Static poses need a quiet hold interval, not a quiet entire
                # swipe window. Old entry motion must not block a settled palm.
                recent = [
                    p
                    for p in self._history
                    if now - p[0] <= self.config.hold_seconds + 1e-9
                ]
                motion = max(p[1] for p in recent) - min(p[1] for p in recent)
                vertical = max(p[2] for p in recent) - min(p[2] for p in recent)
                # A steady slow stroke has a tiny peak-to-peak span but a
                # visible net displacement, so quietness must also check drift.
                # Net displacement alone would also flag back-and-forth jitter,
                # so require the motion to be monotonic: net close to the path.
                net_x = abs(recent[-1][1] - recent[0][1]) if len(recent) > 1 else 0.0
                net_y = abs(recent[-1][2] - recent[0][2]) if len(recent) > 1 else 0.0
                path_x = sum(
                    abs(recent[i + 1][1] - recent[i][1])
                    for i in range(len(recent) - 1)
                )
                path_y = sum(
                    abs(recent[i + 1][2] - recent[i][2])
                    for i in range(len(recent) - 1)
                )
                drifting = (
                    net_x > self.config.static_motion_distance and net_x > path_x * 0.60
                ) or (
                    net_y > self.config.static_motion_distance and net_y > path_y * 0.60
                )
                self.diagnostics.update(
                    static_dx=round(motion, 4),
                    static_dy=round(vertical, 4),
                    static_net_dx=round(net_x, 4),
                    static_net_dy=round(net_y, 4),
                    static_drifting=drifting,
                    static_hold_seconds=round(now - self._candidate_since, 4),
                    static_blocked=max(motion, vertical) > 0.04 or drifting,
                )
                if drifting:
                    self.diagnostics["static_block_reason"] = "drifting"
                    return self._event(GestureType.NONE, 0.0, handedness)
                if max(motion, vertical) > 0.04:
                    self.diagnostics["static_block_reason"] = "moving"
                    return self._event(GestureType.NONE, 0.0, handedness)
        else:
            self._history.clear()
            self.diagnostics["motion"] = "hand_pose_not_eligible"

        if pose is not self._candidate:
            self._candidate, self._candidate_since = pose, now
        if now < self._static_block_until:
            reason = "failed_swipe_tail"
        elif pose is GestureType.NONE:
            reason = "no_static_pose"
        elif not hand_stable:
            reason = "hand_label_unstable"
        elif pose is self._latched:
            reason = "static_latched"
        elif now - self._candidate_since < self.config.hold_seconds:
            reason = "hold_too_short"
        elif now - self._last_emit < self.config.cooldown_seconds:
            reason = "cooldown"
        else:
            reason = ""
        self.diagnostics.update(static_blocked=bool(reason), static_block_reason=reason)
        if not reason:
            self._latched, self._last_emit = pose, now
            return self._event(pose, min(1.0, score), handedness)
        return self._event(GestureType.NONE, 0.0, handedness)


class MediaPipeGestureRecognizer:
    """Synchronous GestureRecognizer implementation; use from one thread.

    start/stop are idempotent. Camera/model failures raise descriptive errors;
    no hand returns NONE. After a read failure resources are closed, and the
    caller may start again. stop() belongs in the integration caller's finally.
    With mirror=False swipe directions use the raw image coordinate system.
    Every event includes an independent BGR frame, even for NONE. Detected hand
    landmarks are drawn after inference; consumers should copy before editing.
    """

    def __init__(
        self,
        camera_index: int = 0,
        *,
        model_path: str | Path | None = None,
        mirror: bool = True,
        config: GestureConfig | None = None,
        retain_debug_frame: bool = False,
    ) -> None:
        if not isinstance(camera_index, int) or camera_index < 0:
            raise ValueError("camera_index must be a nonnegative integer")
        self.camera_index = camera_index
        self.model_path = (
            Path(model_path) if model_path is not None else default_model_path()
        )
        self.mirror = mirror
        self.config = config or GestureConfig()
        self._retain_debug_frame = retain_debug_frame
        self._debug_frame: Any = None
        self._camera: Any = None
        self._landmarker: Any = None
        self._cv2: Any = None
        self._mp: Any = None
        self._last_video_ms = -1
        self._detector = LandmarkGestureDetector(self.config)

    @property
    def debug_frame(self) -> Any:
        """Latest mirrored BGR frame for an opt-in local diagnostic viewer.

        None by default and after stop/error. Copy before drawing on it.
        This adapter does not display or save images.
        """
        return self._debug_frame

    @property
    def diagnostics(self) -> dict[str, Any]:
        """Copy of the latest local detector trace, without images/landmarks."""
        return dict(self._detector.diagnostics)

    def start(self) -> None:
        if self._camera is not None:
            return
        if not self.model_path.is_file():
            raise FileNotFoundError(
                f"Hand model not found: {self.model_path}. Run "
                "python -m mediapipe_hands_music.gesture_mediapipe --download-model"
            )
        try:
            self._cv2 = importlib.import_module("cv2")
            self._mp = importlib.import_module("mediapipe")
        except ImportError as exc:
            raise RuntimeError(
                'Install vision dependencies: python -m pip install -e ".[vision]"'
            ) from exc
        vision = self._mp.tasks.vision
        # Read bytes in Python: supports Chinese Windows paths in native loaders.
        options = vision.HandLandmarkerOptions(
            base_options=self._mp.tasks.BaseOptions(
                model_asset_buffer=self.model_path.read_bytes()
            ),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.6,
            min_hand_presence_confidence=0.6,
            min_tracking_confidence=0.6,
        )
        try:
            self._landmarker = vision.HandLandmarker.create_from_options(options)
            self._camera = self._cv2.VideoCapture(self.camera_index)
            if not self._camera.isOpened():
                raise RuntimeError(
                    f"Cannot open camera {self.camera_index}; check permissions/device use"
                )
            self._last_video_ms = -1
            self._detector = LandmarkGestureDetector(self.config)
        except BaseException:
            self.stop()
            raise

    def read_event(self) -> GestureEvent:
        if self._camera is None:
            raise RuntimeError("Call start() before read_event()")
        try:
            ok, frame = self._camera.read()
            if not ok or frame is None or frame.size == 0:
                raise RuntimeError("Camera frame unavailable; check camera connection")
            if self.mirror:
                frame = self._cv2.flip(frame, 1)
            if self._retain_debug_frame:
                self._debug_frame = frame
            height, width = frame.shape[:2]
            rgb = self._cv2.cvtColor(frame, self._cv2.COLOR_BGR2RGB)
            image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
            now = time.monotonic()
            video_ms = max(int(now * 1000), self._last_video_ms + 1)
            self._last_video_ms = video_ms
            result = self._landmarker.detect_for_video(image, video_ms)
            if not result.hand_landmarks:
                return replace(self._detector.detect(None, now=now), frame=frame.copy())
            points = [(p.x, p.y * height / width) for p in result.hand_landmarks[0]]
            hand = (
                result.handedness[0][0].category_name
                if result.handedness and result.handedness[0]
                else None
            )
            event = self._detector.detect(points, now=now, handedness=hand)
            annotated_frame = self._annotate_frame(frame, result.hand_landmarks[0])
            return replace(event, frame=annotated_frame)
        except BaseException:
            self.stop()
            raise

    def _annotate_frame(self, frame: Any, landmarks: Sequence[Any]) -> Any:
        """Draw on a copy using image coordinates, not detector aspect scaling."""
        annotated = frame.copy()
        if len(landmarks) != 21:
            return annotated
        height, width = frame.shape[:2]
        pixels = [
            (min(int(p.x * width), width - 1), min(int(p.y * height), height - 1))
            if math.isfinite(p.x)
            and math.isfinite(p.y)
            and 0 <= p.x <= 1
            and 0 <= p.y <= 1
            else None
            for p in landmarks
        ]
        for chain in _HAND_CHAINS:
            for start, end in pairwise(chain):
                if pixels[start] is not None and pixels[end] is not None:
                    self._cv2.line(
                        annotated,
                        pixels[start],
                        pixels[end],
                        (0, 220, 0),
                        2,
                        self._cv2.LINE_AA,
                    )
        for point in pixels:
            if point is not None:
                self._cv2.circle(
                    annotated, point, 3, (0, 0, 255), -1, self._cv2.LINE_AA
                )
        return annotated

    def stop(self) -> None:
        camera, landmarker = self._camera, self._landmarker
        self._camera = self._landmarker = None
        self._debug_frame = None
        try:
            if camera is not None:
                camera.release()
        finally:
            if landmarker is not None:
                landmarker.close()


def download_model(destination: Path) -> None:
    """Download the official versioned model only on an explicit CLI request."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    digest = hashlib.sha256()
    try:
        with (
            urllib.request.urlopen(MODEL_URL, timeout=60) as response,
            tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as output,
        ):
            temporary = Path(output.name)
            while chunk := response.read(1024 * 1024):
                digest.update(chunk)
                output.write(chunk)
        if digest.hexdigest() != MODEL_SHA256:
            raise RuntimeError("Downloaded model checksum mismatch; please retry")
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Member one: camera to GestureEvent JSON (Ctrl+C to stop)"
    )
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--model", type=Path, default=default_model_path())
    parser.add_argument(
        "--download-model", action="store_true", help="download model and exit"
    )
    parser.add_argument(
        "--no-mirror", action="store_true", help="use raw image directions"
    )
    parser.add_argument(
        "--seconds", type=float, default=None, help="stop after this many seconds"
    )
    parser.add_argument(
        "--all-events", action="store_true", help="also print suppressed/NONE frames"
    )
    args = parser.parse_args(argv)
    if args.camera < 0:
        parser.error("--camera must be nonnegative")
    if args.seconds is not None and (
        not math.isfinite(args.seconds) or args.seconds <= 0
    ):
        parser.error("--seconds must be finite and positive")
    recognizer = MediaPipeGestureRecognizer(
        args.camera, model_path=args.model, mirror=not args.no_mirror
    )
    try:
        if args.download_model:
            download_model(args.model)
            print(f"Model saved: {args.model}")
            return 0
        recognizer.start()
        print(
            "Ready. Open palm / swipe left / swipe right / pinch. Ctrl+C to stop.",
            file=sys.stderr,
        )
        started = time.monotonic()
        while args.seconds is None or time.monotonic() - started < args.seconds:
            event = recognizer.read_event()
            if args.all_events or event.gesture is not GestureType.NONE:
                print(json.dumps(event.to_dict(), ensure_ascii=False), flush=True)
    except KeyboardInterrupt:
        return 0
    except Exception as exc:  # noqa: BLE001 -- terminal boundary reports backend errors
        print(f"Gesture recognizer error: {exc}", file=sys.stderr)
        return 1
    finally:
        recognizer.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
