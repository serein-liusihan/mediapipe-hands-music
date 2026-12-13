import contextlib
import io
import unittest
from argparse import Namespace
from unittest.mock import Mock, patch

from mediapipe_hands_music import main as app_main
from mediapipe_hands_music.demo import DemoGestureRecognizer, DemoPlayer, DemoUI
from mediapipe_hands_music.models import PlayerStatus
from mediapipe_hands_music.service import GestureMusicService


def make_args(**overrides):
    values = dict(
        mode="auto", camera=0, model=None, no_mirror=False,
        music_dir=app_main.Path("music"), seconds=None, log=None,
        tester="", check=False,
    )
    values.update(overrides)
    return Namespace(**values)


def make_service():
    return GestureMusicService(DemoGestureRecognizer(), DemoPlayer(), DemoUI())


class EntryPointTests(unittest.TestCase):
    def test_parser_defaults_to_auto(self):
        args = app_main.build_parser().parse_args([])
        self.assertEqual(args.mode, "auto")
        self.assertEqual(args.camera, 0)

    def test_demo_mode_never_imports_real_modules(self):
        with patch.object(app_main, "_build_real_service") as real_builder:
            service, mode, _ = app_main.create_service(make_args(mode="demo"))
        real_builder.assert_not_called()
        self.assertEqual(mode, "demo")
        self.assertIsInstance(service.recognizer, DemoGestureRecognizer)

    def test_auto_falls_back_when_real_configuration_is_missing(self):
        with (
            patch.object(app_main, "_check_real_configuration", return_value=["缺少 pygame"]),
            patch.object(app_main, "_build_real_service") as real_builder,
        ):
            service, mode, message = app_main.create_service(make_args())
        real_builder.assert_not_called()
        self.assertEqual(mode, "demo")
        self.assertIn("已自动降级", message)
        self.assertIsInstance(service.player, DemoPlayer)

    def test_auto_uses_real_modules_when_available(self):
        real_service = make_service()
        with (
            patch.object(app_main, "_check_real_configuration", return_value=[]),
            patch.object(app_main, "_build_real_service", return_value=real_service) as builder,
        ):
            service, mode, _ = app_main.create_service(make_args(tester="张三"))
        self.assertIs(service, real_service)
        self.assertEqual(mode, "real")
        builder.assert_called_once()

    def test_real_mode_reports_missing_configuration(self):
        with patch.object(app_main, "_check_real_configuration", return_value=["模型不存在"]):
            with self.assertRaisesRegex(RuntimeError, "真实模块加载失败"):
                app_main.create_service(make_args(mode="real"))

    def test_main_demo_delegates_to_runtime(self):
        with patch.object(app_main, "run_service") as runtime:
            with contextlib.redirect_stdout(io.StringIO()):
                result = app_main.main(["--demo", "--seconds", "2"])
        self.assertEqual(result, 0)
        self.assertEqual(runtime.call_args.kwargs["mode"], "demo")
        self.assertEqual(runtime.call_args.kwargs["seconds"], 2.0)

    def test_check_demo_does_not_require_hardware(self):
        with contextlib.redirect_stdout(io.StringIO()):
            result = app_main.main(["--demo", "--check"])
        self.assertEqual(result, 0)

    def test_check_real_lists_configuration_problems(self):
        stderr = io.StringIO()
        with (
            patch.object(app_main, "_check_real_configuration", return_value=["缺少 pygame"]),
            contextlib.redirect_stderr(stderr),
        ):
            result = app_main.main(["--real", "--check"])
        self.assertEqual(result, 2)
        self.assertIn("缺少 pygame", stderr.getvalue())

    def test_check_real_constructs_without_starting(self):
        service = make_service()
        with (
            patch.object(app_main, "_check_real_configuration", return_value=[]),
            patch.object(app_main, "_build_real_service", return_value=service),
            patch.object(service, "start") as start,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            result = app_main.main(["--real", "--check"])
        self.assertEqual(result, 0)
        start.assert_not_called()


class RuntimeTests(unittest.TestCase):
    def test_start_failure_still_stops_every_adapter(self):
        service = make_service()
        service.start = Mock(side_effect=RuntimeError("camera unavailable"))
        service.ui.stop = Mock(wraps=service.ui.stop)
        service.player.stop = Mock(wraps=service.player.stop)
        service.recognizer.stop = Mock(wraps=service.recognizer.stop)
        with self.assertRaisesRegex(RuntimeError, "camera unavailable"):
            app_main.run_service(service, mode="real")
        service.ui.stop.assert_called_once()
        service.player.stop.assert_called_once()
        service.recognizer.stop.assert_called_once()

    def test_real_mode_aborts_when_player_reports_start_failure(self):
        service = make_service()
        service.player.get_status = Mock(return_value=PlayerStatus(success=False, error="没有歌曲"))
        service.ui.stop = Mock(wraps=service.ui.stop)
        with self.assertRaisesRegex(RuntimeError, "播放器启动失败"):
            app_main.run_service(service, mode="real")
        service.ui.stop.assert_called_once()

    def test_demo_stops_after_five_events(self):
        service = make_service()
        service.recognizer.read_event = Mock(wraps=service.recognizer.read_event)
        with contextlib.redirect_stdout(io.StringIO()):
            app_main.run_service(service, mode="demo")
        self.assertEqual(service.recognizer.read_event.call_count, 5)
        self.assertFalse(service.ui.is_running())

    def test_seconds_limit_stops_runtime(self):
        service = make_service()
        with contextlib.redirect_stdout(io.StringIO()):
            app_main.run_service(service, mode="real", seconds=0.001)
        self.assertFalse(service.ui.is_running())


if __name__ == "__main__":
    unittest.main()
