"""Unified application entry point with demo and real adapters.

Examples::

    python -m mediapipe_hands_music.main --demo
    python -m mediapipe_hands_music.main --real --seconds 60
    python -m mediapipe_hands_music.main --real --music-dir assets/music
    python -m mediapipe_hands_music.main --check

``auto`` is the default: it uses the real modules when available and otherwise
prints a clear warning and runs the dependency-free demo. Runtime failures in
real mode are reported instead of being silently replaced by the demo.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
import time
from pathlib import Path
from typing import Sequence

from .demo import DemoGestureRecognizer, DemoPlayer, DemoUI
from .logging_utils import CsvTestLogger
from .service import GestureMusicService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="手势交互音乐播放器统一入口")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--demo", action="store_const", const="demo", dest="mode",
        help="强制使用无摄像头、无音频的演示适配器",
    )
    mode.add_argument(
        "--real", action="store_const", const="real", dest="mode",
        help="强制使用真实手势、播放器和桌面界面",
    )
    parser.set_defaults(mode="auto")
    parser.add_argument("--camera", type=int, default=0, help="摄像头编号，默认 0")
    parser.add_argument("--model", type=Path, default=None, help="Hand Landmarker 模型路径")
    parser.add_argument("--no-mirror", action="store_true", help="不镜像摄像头画面")
    parser.add_argument("--music-dir", type=Path, default=Path("music"), help="音乐目录")
    parser.add_argument("--seconds", type=float, default=None, help="运行秒数；默认直到关闭窗口")
    parser.add_argument("--log", type=Path, default=None, help="CSV 测试记录路径")
    parser.add_argument("--tester", default="", help="测试人姓名，写入实验记录")
    parser.add_argument("--check", action="store_true", help="只检查真实模块和配置，不启动窗口/摄像头")
    return parser


def _build_real_service(args: argparse.Namespace, tester: str = "") -> GestureMusicService:
    """Lazily construct the three real adapters after their PRs are merged."""
    from .gesture_mediapipe import MediaPipeGestureRecognizer
    from .player_local import LocalMusicPlayer
    from .ui_desktop import DesktopUI

    recognizer = MediaPipeGestureRecognizer(
        args.camera,
        model_path=args.model,
        mirror=not args.no_mirror,
    )
    player = LocalMusicPlayer(music_dir=str(args.music_dir))
    ui = DesktopUI()
    return GestureMusicService(recognizer, player, ui, tester=tester)


def _build_demo_service(tester: str = "") -> GestureMusicService:
    return GestureMusicService(DemoGestureRecognizer(), DemoPlayer(), DemoUI(), tester=tester)


def create_service(args: argparse.Namespace) -> tuple[GestureMusicService, str, str]:
    """Return ``(service, actual_mode, startup_message)`` for the requested mode."""
    if args.mode == "demo":
        return _build_demo_service(args.tester), "demo", "已选择演示模式"

    try:
        problems = _check_real_configuration(args)
        if problems:
            raise RuntimeError("；".join(problems))
        service = _build_real_service(args, args.tester)
        return service, "real", "真实模块加载成功"
    except Exception as exc:
        if args.mode == "real":
            raise RuntimeError(
                "真实模块加载失败。请确认三个功能 PR 已合并，并安装 "
                '`python -m pip install -e ".[vision,audio]"`。'
            ) from exc
        return (
            _build_demo_service(args.tester),
            "demo",
            f"真实模块不可用（{exc}），已自动降级为演示模式",
        )


def _check_real_configuration(args: argparse.Namespace) -> list[str]:
    problems: list[str] = []
    for module, extra in (("mediapipe", "vision"), ("cv2", "vision"), ("pygame", "audio")):
        if importlib.util.find_spec(module) is None:
            problems.append(f"缺少 {module}，请安装可选依赖 [{extra}]")
    try:
        from .gesture_mediapipe import default_model_path

        model_path = args.model or default_model_path()
        if not model_path.is_file():
            problems.append(
                f"模型不存在：{model_path}；请运行 "
                "python -m mediapipe_hands_music.gesture_mediapipe --download-model"
            )
    except ImportError:
        problems.append("手势模块 gesture_mediapipe.py 尚未合并")
    if not args.music_dir.is_dir():
        problems.append(f"音乐目录不存在：{args.music_dir}")
    return problems


def run_service(
    service: GestureMusicService,
    *,
    mode: str,
    seconds: float | None = None,
) -> None:
    """Run the main-thread UI loop and always release all three adapters."""
    started = time.monotonic()
    demo_events = 0
    try:
        service.start()
        if mode == "real":
            status = service.player.get_status()
            if not status.success:
                raise RuntimeError(f"播放器启动失败：{status.error}")
        print("[main] 运行中；关闭窗口或按 Ctrl+C 退出")
        while service.ui.is_running():
            if seconds is not None and time.monotonic() - started >= seconds:
                print(f"[main] 已达到运行时长 {seconds:g} 秒")
                break
            service.run_once()
            demo_events += 1
            if mode == "demo" and demo_events >= 5:
                break
    except KeyboardInterrupt:
        print("\n[main] 用户中断")
    finally:
        # stop() is best-effort so one broken adapter cannot prevent the others
        # from releasing the camera/audio/window resources.
        for name in ("ui", "player", "recognizer"):
            try:
                getattr(service, name).stop()
            except Exception as exc:
                print(f"[main] 停止 {name} 时出错：{exc}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.camera < 0:
        build_parser().error("--camera 必须是非负整数")
    if args.seconds is not None and args.seconds <= 0:
        build_parser().error("--seconds 必须大于 0")

    if args.check:
        if args.mode == "demo":
            print("演示模式不需要第三方依赖")
            return 0
        problems = _check_real_configuration(args)
        if problems:
            for problem in problems:
                print(f"[check] 失败：{problem}", file=sys.stderr)
            return 2
        try:
            service = _build_real_service(args, args.tester)
        except Exception as exc:
            print(f"[check] 真实模块加载失败：{exc}", file=sys.stderr)
            return 2
        print("[check] 真实模块与配置检查通过（未启动摄像头或窗口）")
        print(f"[check] recognizer={type(service.recognizer).__name__}")
        print(f"[check] player={type(service.player).__name__}, music_dir={args.music_dir}")
        print(f"[check] ui={type(service.ui).__name__}")
        return 0

    try:
        service, actual_mode, message = create_service(args)
    except RuntimeError as exc:
        print(f"[main] 错误：{exc}", file=sys.stderr)
        return 2

    if actual_mode == "real" and args.log is not None:
        service.logger = CsvTestLogger(args.log)
    print(f"[main] {message}")
    print(f"[main] 模式={actual_mode}, camera={args.camera}, music_dir={args.music_dir}")
    run_service(service, mode=actual_mode, seconds=args.seconds)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
