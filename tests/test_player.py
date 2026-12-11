import os
import tempfile
import time
import unittest
import wave

try:
    import pygame
    from mediapipe_hands_music.player_local import LocalMusicPlayer

    _AUDIO_AVAILABLE = True
    _AUDIO_IMPORT_ERROR = None
except ImportError as e:
    pygame = None
    LocalMusicPlayer = None
    _AUDIO_AVAILABLE = False
    _AUDIO_IMPORT_ERROR = e

from mediapipe_hands_music.models import GestureEvent, MusicCommand, PlayerCommand


def _write_silent_wav(path: str, seconds: float = 0.1, rate: int = 44100) -> None:
    """写一个短静音 WAV，保证 pygame 能成功 load。"""
    frames = int(seconds * rate)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * frames)


class TestLocalPlayer(unittest.TestCase):
    def setUp(self):
        if not _AUDIO_AVAILABLE:
            self.skipTest(f"未安装 audio 可选依赖: {_AUDIO_IMPORT_ERROR}")

        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.wav_1 = os.path.join(self.temp_dir.name, "01_test.wav")
        self.wav_2 = os.path.join(self.temp_dir.name, "02_test.wav")
        _write_silent_wav(self.wav_1)
        _write_silent_wav(self.wav_2)

        self.player = LocalMusicPlayer(music_dir=self.temp_dir.name)
        self.addCleanup(self.player.stop)
        self.player.start()

        self._has_audio = bool(pygame.mixer.get_init())

    def _require_audio(self):
        if not self._has_audio:
            self.skipTest("当前环境没有可用的音频设备")

    def test_play_pause(self):
        self._require_audio()
        event = GestureEvent()

        status_play = self.player.execute(
            PlayerCommand(command=MusicCommand.PLAY, source_event=event)
        )
        self.assertTrue(status_play.success)
        self.assertTrue(status_play.is_playing)
        self.assertEqual(status_play.last_command, MusicCommand.PLAY)
        self.assertAlmostEqual(status_play.volume, 0.7)
        self.assertEqual(status_play.track_name, "01_test.wav")

        status_mute = self.player.execute(
            PlayerCommand(command=MusicCommand.TOGGLE_MUTE, source_event=event)
        )
        self.assertTrue(status_mute.is_muted)
        self.assertEqual(status_mute.volume, 0.0)

        status_pause = self.player.execute(
            PlayerCommand(command=MusicCommand.PAUSE, source_event=event)
        )
        self.assertFalse(status_pause.is_playing)

    def test_pause_then_play_resumes(self):
        self._require_audio()
        event = GestureEvent()

        self.player.execute(PlayerCommand(command=MusicCommand.PLAY, source_event=event))
        self.player.execute(PlayerCommand(command=MusicCommand.PAUSE, source_event=event))

        status = self.player.execute(
            PlayerCommand(command=MusicCommand.PLAY, source_event=event)
        )
        self.assertTrue(status.success)
        self.assertTrue(status.is_playing)

    def test_toggle_mute_restores_volume(self):
        self._require_audio()
        event = GestureEvent()

        self.player.execute(PlayerCommand(command=MusicCommand.PLAY, source_event=event))
        self.player.execute(
            PlayerCommand(command=MusicCommand.TOGGLE_MUTE, source_event=event)
        )
        status = self.player.execute(
            PlayerCommand(command=MusicCommand.TOGGLE_MUTE, source_event=event)
        )

        self.assertFalse(status.is_muted)
        self.assertAlmostEqual(status.volume, 0.7)

    def test_next_previous_cycles(self):
        self._require_audio()
        event = GestureEvent()

        status = self.player.execute(
            PlayerCommand(command=MusicCommand.NEXT, source_event=event)
        )
        self.assertTrue(status.success)
        self.assertEqual(status.track_index, 1)
        self.assertEqual(status.track_name, "02_test.wav")

        status = self.player.execute(
            PlayerCommand(command=MusicCommand.PREVIOUS, source_event=event)
        )
        self.assertTrue(status.success)
        self.assertEqual(status.track_index, 0)
        self.assertEqual(status.track_name, "01_test.wav")

    def test_empty_folder(self):
        fake_player = LocalMusicPlayer(music_dir="fake_folder_123")
        self.addCleanup(fake_player.stop)
        fake_player.start()

        event = GestureEvent()
        status = fake_player.execute(
            PlayerCommand(command=MusicCommand.PLAY, source_event=event)
        )
        self.assertFalse(status.success)
        self.assertIn("没有可播放的歌曲", status.error)

    def test_next_prev_on_empty_playlist(self):
        # 新增测试：空歌单切歌返回失败
        fake_player = LocalMusicPlayer(music_dir="fake_folder_123")
        self.addCleanup(fake_player.stop)
        fake_player.start()

        event = GestureEvent()
        status_next = fake_player.execute(
            PlayerCommand(command=MusicCommand.NEXT, source_event=event)
        )
        self.assertFalse(status_next.success)
        self.assertIn("播放列表为空", status_next.error)

        status_prev = fake_player.execute(
            PlayerCommand(command=MusicCommand.PREVIOUS, source_event=event)
        )
        self.assertFalse(status_prev.success)
        self.assertIn("播放列表为空", status_prev.error)

    def test_startup_error_survives_command(self):
        # 隐患修复：start() 阶段的错误不应被 execute() 开头的清空逻辑抹掉。
        # TOGGLE_MUTE 在 mixer 已初始化时可正常执行（无命令级错误），
        # 此时仍应看到 start() 阶段记录的“未找到 music 文件夹”。
        fake_player = LocalMusicPlayer(music_dir="fake_folder_123")
        self.addCleanup(fake_player.stop)
        fake_player.start()

        event = GestureEvent()
        status = fake_player.execute(
            PlayerCommand(command=MusicCommand.TOGGLE_MUTE, source_event=event)
        )
        self.assertFalse(status.success)
        self.assertIn("未找到 music 文件夹", status.error)

    def test_song_ends_naturally(self):
        # 新增测试：模拟歌曲自然结束状态同步（使用轮询避免死等）
        self._require_audio()
        event = GestureEvent()

        self.player.execute(PlayerCommand(command=MusicCommand.PLAY, source_event=event))

        # 启动宽限期内不应误判为已结束
        self.assertTrue(self.player.get_status().is_playing)

        # 轮询等待，最多等 2 秒，只要发现停了就跳出
        max_wait = 2.0
        start_time = time.time()
        while time.time() - start_time < max_wait:
            if not self.player.get_status().is_playing:
                break
            time.sleep(0.05)

        status = self.player.get_status()
        self.assertFalse(status.is_playing)


if __name__ == "__main__":
    unittest.main()