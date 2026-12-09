import unittest
from mediapipe_hands_music.player_local import LocalMusicPlayer
from mediapipe_hands_music.models import PlayerCommand, MusicCommand, GestureEvent


class TestLocalPlayer(unittest.TestCase):
    def setUp(self):
        # 正常初始化（假设根目录下有 music 文件夹）
        self.player = LocalMusicPlayer()
        self.player.start()

    def test_play_pause(self):
        event = GestureEvent()

        # 测试播放指令
        cmd_play = PlayerCommand(command=MusicCommand.PLAY, source_event=event)
        status_play = self.player.execute(cmd_play)

        # 检查播放状态
        self.assertTrue(status_play.success)
        self.assertTrue(status_play.is_playing)
        self.assertEqual(status_play.last_command, MusicCommand.PLAY)

        # 测试暂停指令
        cmd_pause = PlayerCommand(command=MusicCommand.PAUSE, source_event=event)
        status_pause = self.player.execute(cmd_pause)

        # 检查暂停状态
        self.assertFalse(status_pause.is_playing)
        self.assertEqual(status_pause.last_command, MusicCommand.PAUSE)

    def test_empty_folder(self):
        # 故意传一个不存在的文件夹
        fake_player = LocalMusicPlayer(music_dir="fake_folder_123")
        fake_player.start()

        event = GestureEvent()
        cmd = PlayerCommand(command=MusicCommand.PLAY, source_event=event)

        status = fake_player.execute(cmd)

        # 验证执行失败
        self.assertFalse(status.success)
        # 验证错误信息是我们预期的
        self.assertIn("没有可播放的歌曲", status.error)


if __name__ == '__main__':
    unittest.main()