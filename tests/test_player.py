import unittest
import tempfile
import os
import wave
import struct
import pygame
from mediapipe_hands_music.player_local import LocalMusicPlayer
from mediapipe_hands_music.models import PlayerCommand, MusicCommand, GestureEvent


class TestLocalPlayer(unittest.TestCase):
    def setUp(self):
        # 1. 创建临时文件夹和测试音频
        self.temp_dir = tempfile.TemporaryDirectory()
        self.test_wav = os.path.join(self.temp_dir.name, "test.wav")

        # 生成一个 0.1 秒的静音 WAV 文件（保证 pygame 能成功 load）
        with wave.open(self.test_wav, 'w') as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(44100)
            for _ in range(4410):
                wav_file.writeframes(struct.pack('<h', 0))

        self.player = LocalMusicPlayer(music_dir=self.temp_dir.name)
        self.player.start()

        # 如果运行环境（如 CI 服务器）没有声卡，直接跳过测试
        if not pygame.mixer.get_init():
            self.skipTest("当前环境没有可用的音频设备，跳过测试")

    def tearDown(self):
        self.player.stop()
        self.temp_dir.cleanup()  # 自动清理临时文件

    def test_play_pause(self):
        event = GestureEvent()

        # 测试播放
        cmd_play = PlayerCommand(command=MusicCommand.PLAY, source_event=event)
        status_play = self.player.execute(cmd_play)

        self.assertTrue(status_play.success)
        self.assertTrue(status_play.is_playing)
        self.assertEqual(status_play.last_command, MusicCommand.PLAY)
        self.assertEqual(status_play.volume, 0.7)

        # 测试静音
        cmd_mute = PlayerCommand(command=MusicCommand.TOGGLE_MUTE, source_event=event)
        status_mute = self.player.execute(cmd_mute)
        self.assertTrue(status_mute.is_muted)
        self.assertEqual(status_mute.volume, 0.0)

        # 测试暂停
        cmd_pause = PlayerCommand(command=MusicCommand.PAUSE, source_event=event)
        status_pause = self.player.execute(cmd_pause)
        self.assertFalse(status_pause.is_playing)

    def test_empty_folder(self):
        # 故意传一个不存在的文件夹
        fake_player = LocalMusicPlayer(music_dir="fake_folder_123")
        fake_player.start()

        event = GestureEvent()
        cmd = PlayerCommand(command=MusicCommand.PLAY, source_event=event)
        status = fake_player.execute(cmd)

        self.assertFalse(status.success)
        self.assertIn("没有可播放的歌曲", status.error)


if __name__ == '__main__':
    unittest.main()