"""Member one's human-operated acceptance test; never run by unittest discovery.

Run from the repository root after installing the package:
    python tests/manual_gesture_check.py --tester member1 --output-dir .venv/gesture-results

Each gesture has 20 trials by default. Take your hand out of the image between
trials. Each trial observes the entire response window, including extra events.
No audio player or UI is involved; these are recognition measurements only.
Cue-to-event time includes human reaction and is NOT system command latency.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import json
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

from mediapipe_hands_music import gesture_mediapipe
from mediapipe_hands_music.gesture_mediapipe import MediaPipeGestureRecognizer
from mediapipe_hands_music.interfaces import GestureRecognizer
from mediapipe_hands_music.models import GestureEvent, GestureType

GESTURES = (
    GestureType.OPEN_PALM,
    GestureType.SWIPE_LEFT,
    GestureType.SWIPE_RIGHT,
    GestureType.PINCH,
)
INSTRUCTIONS = {
    GestureType.OPEN_PALM: "五指张开，保持约半秒，随后收回手",
    GestureType.SWIPE_LEFT: "手掌朝镜头、自然张开，向自己的左侧水平移动约一个掌宽后收手，不要来回摆动",
    GestureType.SWIPE_RIGHT: "手掌朝镜头、自然张开，向自己的右侧水平移动约一个掌宽后收手，不要来回摆动",
    GestureType.PINCH: "拇指与食指捏合，保持约半秒，随后收回手",
}
COMPLETE_OUTCOMES = {
    "correct",
    "wrong_gesture",
    "no_event",
    "extra_events",
    "low_confidence",
}


class TrialRecognizer(MediaPipeGestureRecognizer):
    """Optional local per-frame diagnostics for explaining missed swipes."""

    trace: TextIO | None = None
    phase: str = "startup"
    preview: TrialPreview | None = None

    def read_event(self) -> GestureEvent:
        event = super().read_event()
        if self.trace is not None:
            self.trace.write(
                json.dumps(
                    self.diagnostics
                    | {"timestamp": event.timestamp, "phase": self.phase},
                    ensure_ascii=False,
                )
                + "\n"
            )
        if self.preview is not None:
            self.preview.render(event, self.diagnostics, self.phase)
        return event


class TrialPreview:
    """Optional observer only: never reset the detector or filter its events."""

    window = "Scored gesture test - Q / Esc to abort"

    def __init__(self, seconds: float) -> None:
        self.cv = importlib.import_module("cv2")
        self.seconds = seconds
        self.phase = ""
        self.started = 0.0
        self.last_event = "none"
        self.event_count = 0
        self.cv.namedWindow(self.window, self.cv.WINDOW_NORMAL)
        self.cv.resizeWindow(self.window, 960, 720)

    def render(self, event: GestureEvent, diagnostics: dict, phase: str) -> None:
        now = time.monotonic()
        if phase != self.phase:
            self.phase, self.started = phase, now
            self.last_event, self.event_count = "none", 0
        if event.gesture is not GestureType.NONE:
            self.last_event = event.gesture.value
            self.event_count += 1
        parts = phase.split(":")
        expected = parts[0]
        observing = parts[-1] == "observe"
        heading = (
            f"GO: {expected} | {max(0, self.seconds - (now - self.started)):.1f}s"
            if observing
            else "PREPARE: remove hand; wait for GO"
        )
        frame = event.frame.copy()
        height, width = frame.shape[:2]
        frame = self.cv.resize(frame, (960, max(240, round(height * 960 / width))))
        # Put cues above the image so they never hide the entering hand.
        frame = self.cv.copyMakeBorder(
            frame, 150, 0, 0, 0, self.cv.BORDER_CONSTANT, value=(25, 25, 25)
        )
        lines = [
            heading,
            f"Trial {parts[1] if len(parts) > 1 else '?'} | Event: {self.last_event} | Count: {self.event_count}",
            f"{'HAND TRACKED' if diagnostics.get('hand_valid') else 'NO HAND'} | motion: {diagnostics.get('motion', '-')} | dx: {diagnostics.get('dx', '-')}",
            "One move then lower hand | Q / Esc: abort",
        ]
        for index, text in enumerate(lines):
            self.cv.putText(
                frame,
                text,
                (14, 28 + index * 30),
                self.cv.FONT_HERSHEY_SIMPLEX,
                0.65,
                (80, 230, 80) if observing else (80, 220, 255),
                2,
            )
        if observing and expected in ("swipe_left", "swipe_right"):
            start, end = (
                ((910, 28), (770, 28))
                if expected == "swipe_left"
                else ((770, 28), (910, 28))
            )
            self.cv.arrowedLine(frame, start, end, (80, 230, 80), 3)
        self.cv.imshow(self.window, frame)
        if self.cv.waitKey(1) & 0xFF in (27, ord("q"), ord("Q")):
            raise KeyboardInterrupt
        if self.cv.getWindowProperty(self.window, self.cv.WND_PROP_VISIBLE) < 1:
            raise KeyboardInterrupt

    def close(self) -> None:
        try:
            self.cv.destroyWindow(self.window)
        except self.cv.error:
            pass


@dataclass(frozen=True)
class TrialResult:
    trial: int
    started_utc: str
    expected_gesture: str
    recognized_gesture: str
    confidence: float
    event_count: int
    cue_to_first_event_ms: float | None
    outcome: str
    observed_events: str
    error: str = ""


def collect_trial(
    recognizer: GestureRecognizer,
    expected: GestureType,
    trial: int,
    seconds: float,
    *,
    clock: Callable[[], float] = time.monotonic,
) -> TrialResult:
    """Score the first event and keep observing to catch unintended repeats."""
    events: list[GestureEvent] = []
    elapsed_ms: float | None = None
    started_utc = datetime.now(timezone.utc).isoformat()
    start = clock()
    failure, error = "", ""
    try:
        while clock() - start < seconds:
            event = recognizer.read_event()
            if event.gesture is not GestureType.NONE:
                if not events:
                    elapsed_ms = round((clock() - start) * 1000, 2)
                events.append(event)
    except KeyboardInterrupt:
        failure, error = "aborted", "operator interrupted trial"
    except (RuntimeError, OSError, ValueError) as exc:
        failure, error = "camera_error", str(exc)

    if failure:
        outcome = failure
    elif not events:
        outcome = "no_event"
    elif len(events) > 1:
        outcome = "extra_events"
    elif events[0].confidence < 0.6:
        outcome = "low_confidence"
    elif events[0].gesture is not expected:
        outcome = "wrong_gesture"
    else:
        outcome = "correct"
    return TrialResult(
        trial=trial,
        started_utc=started_utc,
        expected_gesture=expected.value,
        recognized_gesture=events[0].gesture.value
        if events
        else GestureType.NONE.value,
        confidence=events[0].confidence if events else 0.0,
        event_count=len(events),
        cue_to_first_event_ms=elapsed_ms,
        outcome=outcome,
        observed_events=json.dumps([e.to_dict() for e in events], ensure_ascii=False),
        error=error,
    )


def wait_for_clear(
    recognizer: GestureRecognizer,
    *,
    clock: Callable[[], float] = time.monotonic,
    timeout: float = 15.0,
) -> bool:
    """Require one second without a detected hand before the next cue.

    A suppressed held pose has handedness, so NONE alone is insufficient.
    If MediaPipe supplies no handedness, a definite gesture still resets this
    timer; no automatic reset can replace following the hand-removal prompt.
    """
    start = clock()
    clear_since: float | None = None
    while clock() - start < timeout:
        event = recognizer.read_event()
        now = clock()
        if event.gesture is GestureType.NONE and event.handedness is None:
            if clear_since is None:
                clear_since = now
            elif now - clear_since >= 1.0:
                return True
        else:
            clear_since = None
    return False


def summarize(results: Sequence[TrialResult]) -> dict:
    summary = {}
    for gesture in GESTURES:
        rows = [row for row in results if row.expected_gesture == gesture.value]
        completed = [row for row in rows if row.outcome in COMPLETE_OUTCOMES]
        correct = sum(row.outcome == "correct" for row in completed)
        summary[gesture.value] = {
            "completed": len(completed),
            "correct": correct,
            "correct_fraction": correct / len(completed) if completed else None,
            "outcomes": {
                name: sum(row.outcome == name for row in rows)
                for name in sorted(COMPLETE_OUTCOMES | {"aborted", "camera_error"})
            },
        }
    return summary


def assess_recognition_gate(
    results: Sequence[TrialResult], *, session_complete: bool
) -> dict:
    """PR #1 numerical gate only; safety checks and human observations are separate."""
    gestures = summarize(results)
    completed = sum(row["completed"] for row in gestures.values())
    correct = sum(row["correct"] for row in gestures.values())
    enough = all(row["completed"] >= 20 for row in gestures.values())
    per_gesture = all(
        row["completed"] > 0 and row["correct"] * 5 >= row["completed"] * 4
        for row in gestures.values()
    )
    overall = completed > 0 and correct * 10 >= completed * 9
    interrupted = any(row.outcome not in COMPLETE_OUTCOMES for row in results)
    return {
        "minimum_trials_per_gesture": 20,
        "minimum_fraction_per_gesture": 0.8,
        "minimum_fraction_overall": 0.9,
        "completed": completed,
        "correct": correct,
        "enough_trials": enough,
        "per_gesture_passed": per_gesture,
        "overall_passed": overall,
        "passed": session_complete
        and not interrupted
        and enough
        and per_gesture
        and overall,
        "scope": "recognition counts only; not automatic PR approval or safety verification",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="真人手势验收：四种手势各 20 次，保存 CSV 与汇总"
    )
    parser.add_argument("--tester", required=True, help="测试人代号")
    parser.add_argument(
        "--output-dir", type=Path, required=True, help="结果目录，不覆盖已有记录"
    )
    parser.add_argument("--trials", type=int, default=20, help="每种手势次数")
    parser.add_argument(
        "--seconds", type=float, default=6.0, help="每次动作完整观察时间"
    )
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--notes", default="", help="光照、距离、角度等实验条件")
    parser.add_argument(
        "--acceptance",
        action="store_true",
        help="按 PR #1 的 80%%/90%% 标准复测；失败退出码为 2",
    )
    parser.add_argument("--lighting", default="", help="实际光照条件")
    parser.add_argument(
        "--distance-cm", type=float, help="手与摄像头的大致距离（厘米）"
    )
    parser.add_argument("--method", default="", help="实际动作方法与指导方式")
    parser.add_argument(
        "--tester-change",
        choices=["different", "same", "unknown"],
        default="unknown",
        help="与上次正式测试相比是否换人",
    )
    parser.add_argument(
        "--gesture",
        choices=[g.value for g in GESTURES] + ["swipes"],
        help="仅测试指定手势；swipes 只测试左右挥动",
    )
    parser.add_argument(
        "--diagnostics",
        action="store_true",
        help="保存逐帧判定原因与位移，不保存图像或关键点",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="实时显示骨架、动作方向和计分阶段，不保存图像",
    )
    args = parser.parse_args(argv)
    if not args.tester.strip():
        parser.error("--tester 不能为空")
    if (
        args.trials < 1
        or not math.isfinite(args.seconds)
        or args.seconds <= 0
        or args.camera < 0
    ):
        parser.error("次数、观察时间必须为正值，摄像头编号不能为负数")
    if args.distance_cm is not None and (
        not math.isfinite(args.distance_cm) or args.distance_cm <= 0
    ):
        parser.error("--distance-cm 必须为有限正数")
    if args.acceptance and (
        args.trials < 20
        or args.gesture
        or not args.lighting.strip()
        or not args.method.strip()
        or args.distance_cm is None
        or args.tester_change == "unknown"
    ):
        parser.error(
            "正式复测需四种手势各至少20次，并填写 --lighting、--distance-cm、--method、--tester-change（different 或 same）"
        )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    csv_path = args.output_dir / f"gesture_trials_{stamp}.csv"
    summary_path = args.output_dir / f"gesture_summary_{stamp}.json"
    trace_path = args.output_dir / f"gesture_trace_{stamp}.jsonl"
    recognizer = TrialRecognizer(args.camera)
    results: list[TrialResult] = []
    gestures = (
        (GestureType.SWIPE_LEFT, GestureType.SWIPE_RIGHT)
        if args.gesture == "swipes"
        else (GestureType(args.gesture),)
        if args.gesture
        else GESTURES
    )
    planned_trials = len(gestures) * args.trials
    source_hashes = {
        "detector": hashlib.sha256(
            Path(gesture_mediapipe.__file__).read_bytes()
        ).hexdigest(),
        "test_script": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    session_error = ""
    exit_code = 0
    print(f"将测试 {planned_trials} 次。CSV: {csv_path}", flush=True)
    print(
        "只测手势识别，不测音乐播放。每次只做一个动作，并在下次提示前将手移出画面。",
        flush=True,
    )
    try:
        if args.diagnostics:
            recognizer.trace = trace_path.open("x", encoding="utf-8")
        with csv_path.open("x", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=[*TrialResult.__dataclass_fields__, "tester", "notes"],
            )
            writer.writeheader()
            stream.flush()
            input("准备好后按 Enter 打开摄像头；Ctrl+C 取消：")
            recognizer.start()
            for gesture in gestures:
                if recognizer.preview is not None:
                    recognizer.preview.close()
                    recognizer.preview = None
                print(f"\n下一组：{gesture.value}，{INSTRUCTIONS[gesture]}", flush=True)
                input("阅读动作要求后按 Enter 开始这一组：")
                if args.preview and recognizer.preview is None:
                    recognizer.preview = TrialPreview(args.seconds)
                for index in range(1, args.trials + 1):
                    recognizer.phase = f"{gesture.value}:{index}:prepare"
                    print(
                        f"\n[{gesture.value} {index}/{args.trials}] 准备：请将手移出画面……",
                        flush=True,
                    )
                    if not wait_for_clear(recognizer):
                        raise RuntimeError(
                            "准备阶段未能确认手已移出画面；本次尚未开始计分，请收手后重测"
                        )
                    print(
                        f">>> 现在做动作：{INSTRUCTIONS[gesture]}（观察 {args.seconds:g} 秒）",
                        flush=True,
                    )
                    recognizer.phase = f"{gesture.value}:{index}:observe"
                    result = collect_trial(
                        recognizer, gesture, len(results) + 1, args.seconds
                    )
                    results.append(result)
                    writer.writerow(
                        asdict(result) | {"tester": args.tester, "notes": args.notes}
                    )
                    stream.flush()
                    if recognizer.trace is not None:
                        recognizer.trace.flush()
                    print(
                        f"结果：{result.outcome}，识别={result.recognized_gesture}，事件数={result.event_count}",
                        flush=True,
                    )
                    if result.outcome in {"aborted", "camera_error"}:
                        session_error = result.error
                        exit_code = 130 if result.outcome == "aborted" else 1
                        return exit_code
    except (KeyboardInterrupt, EOFError):
        session_error, exit_code = "测试人中断或控制台输入关闭", 130
    except (OSError, RuntimeError, ValueError) as exc:
        session_error, exit_code = str(exc), 1
        print(f"测试停止：{exc}", flush=True)
    finally:
        try:
            recognizer.stop()
        finally:
            if recognizer.preview is not None:
                recognizer.preview.close()
            if recognizer.trace is not None:
                recognizer.trace.close()
            completed = sum(row.outcome in COMPLETE_OUTCOMES for row in results)
            summary = {
                "tester": args.tester,
                "notes": args.notes,
                "preview": args.preview,
                "environment": {
                    "lighting": args.lighting,
                    "distance_cm": args.distance_cm,
                    "method": args.method,
                    "tester_change": args.tester_change,
                },
                "source_sha256_at_start": source_hashes,
                "diagnostic_schema_version": 2,
                "source_paths": {
                    "detector": str(Path(gesture_mediapipe.__file__).resolve()),
                    "test_script": str(Path(__file__).resolve()),
                },
                "planned_trials": planned_trials,
                "completed_trials": completed,
                "session_complete": completed == planned_trials and not session_error,
                "session_error": session_error,
                "csv": str(csv_path),
                "trace": str(trace_path) if args.diagnostics else None,
                "detector_config": asdict(recognizer.config),
                "observation_seconds": args.seconds,
                "metric": "一次观察窗口中恰好输出一次正确且置信度至少 0.6 的手势才算通过",
                "timing_note": "cue_to_first_event_ms 包括人的反应时间，不是系统命令响应时间",
                "gestures": summarize(results),
            }
            summary["recognition_gate"] = assess_recognition_gate(
                results, session_complete=summary["session_complete"]
            )
            if (
                args.acceptance
                and not summary["recognition_gate"]["passed"]
                and exit_code == 0
            ):
                exit_code = 2
            with summary_path.open("x", encoding="utf-8") as stream:
                json.dump(summary, stream, ensure_ascii=False, indent=2)
            print(
                f"\n完成 {completed}/{planned_trials} 次。汇总：{summary_path}",
                flush=True,
            )
            for gesture in gestures:
                row = summary["gestures"][gesture.value]
                print(
                    f"{gesture.value}: 正确 {row['correct']}/{row['completed']}",
                    flush=True,
                )
            if args.acceptance:
                print(
                    f"识别数量/正确率门槛：{'通过' if summary['recognition_gate']['passed'] else '未通过'}；不代表整个项目验收通过。",
                    flush=True,
                )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
