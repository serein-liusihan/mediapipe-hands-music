"""Member-one camera framing/practice tool; not the team's music UI.

Uses the production recognizer and its same captured frame. Only numeric
diagnostics are saved. No images, landmarks, or videos are written to disk.
This is free practice, not a scored accuracy test.
"""

from __future__ import annotations

import argparse
import importlib
import json
import math
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from mediapipe_hands_music.gesture_mediapipe import MediaPipeGestureRecognizer
from mediapipe_hands_music.models import GestureType

WINDOW = "Gesture practice - Q / Esc to exit"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="摄像头取景和手势练习，不计准确率")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--seconds", type=float, default=120)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.camera < 0 or not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("摄像头编号必须非负，时长必须为正数")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    trace_path = args.output_dir / f"practice_trace_{stamp}.jsonl"
    summary_path = args.output_dir / f"practice_summary_{stamp}.json"
    recognizer = MediaPipeGestureRecognizer(args.camera, retain_debug_frame=True)
    cv = None
    window_open = False
    frames = tracked_frames = 0
    events: Counter[str] = Counter()
    error = ""
    exit_code = 0
    print("这是自由练习，不计准确率。画面会镜像显示，不保存照片或视频。", flush=True)
    print("先让整只手进入画面；绿色 HAND TRACKED 表示已追踪到手。", flush=True)
    print("再向左或向右平移一次，观察 Event；先不要反复来回甩手。", flush=True)
    print("窗口中按 Q/Esc 或关闭窗口退出；最多运行两分钟。", flush=True)
    try:
        input("按 Enter 打开预览：")
        cv = importlib.import_module("cv2")
        recognizer.start()
        cv.namedWindow(WINDOW, cv.WINDOW_NORMAL)
        window_open = True
        cv.resizeWindow(WINDOW, 960, 720)
        started = time.monotonic()
        last_event, event_at = "none", -math.inf
        with trace_path.open("x", encoding="utf-8") as stream:
            while time.monotonic() - started < args.seconds:
                event = recognizer.read_event()
                trace = recognizer.diagnostics
                frames += 1
                tracked = "pose" in trace
                tracked_frames += tracked
                if event.gesture is not GestureType.NONE:
                    last_event, event_at = event.gesture.value, time.monotonic()
                    events[last_event] += 1
                    print(f"识别：{last_event}", flush=True)
                stream.write(
                    json.dumps(
                        trace | {"timestamp": event.timestamp}, ensure_ascii=False
                    )
                    + "\n"
                )
                if frames % 30 == 0:
                    stream.flush()
                frame = recognizer.debug_frame.copy()
                # A fixed-width display keeps instructions readable on small cameras.
                height, width = frame.shape[:2]
                frame = cv.resize(frame, (960, max(240, round(height * 960 / width))))
                height, width = frame.shape[:2]
                cv.rectangle(frame, (0, 0), (width, 125), (25, 25, 25), -1)
                color = (80, 230, 80) if tracked else (80, 80, 255)
                lines = [
                    "HAND TRACKED"
                    if tracked
                    else "NO HAND - keep the whole hand in view",
                    "Event: "
                    + (last_event if time.monotonic() - event_at < 2 else "none"),
                    "Palm facing camera; move one palm-width left or right",
                    "Q / Esc: exit | Practice only - no accuracy score",
                ]
                for index, line in enumerate(lines):
                    cv.putText(
                        frame,
                        line,
                        (14, 25 + index * 28),
                        cv.FONT_HERSHEY_SIMPLEX,
                        0.65,
                        color if index == 0 else (240, 240, 240),
                        2,
                    )
                cv.imshow(WINDOW, frame)
                if cv.waitKey(1) & 0xFF in (27, ord("q"), ord("Q")):
                    break
                if cv.getWindowProperty(WINDOW, cv.WND_PROP_VISIBLE) < 1:
                    break
    except (KeyboardInterrupt, EOFError):
        error, exit_code = "operator interrupted", 130
    except Exception as exc:  # noqa: BLE001 -- report diagnostic UI/backend failures
        error, exit_code = str(exc), 1
        print(f"预览停止：{exc}", flush=True)
    finally:
        try:
            recognizer.stop()
        finally:
            if window_open and cv is not None:
                try:
                    cv.destroyWindow(WINDOW)
                except cv.error:
                    pass  # The operator may already have closed the window.
            summary = {
                "mode": "free_practice_not_accuracy_test",
                "frames": frames,
                "tracked_frames": tracked_frames,
                "events": dict(events),
                "error": error,
                "detector_config": asdict(recognizer.config),
                "trace": str(trace_path) if trace_path.exists() else None,
                "note": "练习过程的手部跟踪帧数和事件次数不是识别准确率",
            }
            with summary_path.open("x", encoding="utf-8") as stream:
                json.dump(summary, stream, ensure_ascii=False, indent=2)
            print(f"练习记录：{summary_path}", flush=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
