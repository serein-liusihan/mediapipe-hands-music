import os
import pygame
from .interfaces import PlayerController
from .models import PlayerCommand, PlayerStatus, MusicCommand


class LocalMusicPlayer(PlayerController):
    def __init__(self, music_dir: str = "music"):
        self.music_dir = music_dir
        self.playlist = []
        self.current_index = 0
        self.is_playing = False
        self.is_muted = False
        self._error = ""
        self._last_command = MusicCommand.NONE  # 记录最后一次命令

    def start(self) -> None:
        """初始化播放器，加载本地音乐"""
        try:
            pygame.mixer.init()
            if os.path.exists(self.music_dir):
                self.playlist = [f for f in os.listdir(self.music_dir) if f.endswith(('.mp3', '.wav', '.ogg'))]
                if not self.playlist:
                    self._error = "音乐文件夹为空"
            else:
                self._error = "未找到 music 文件夹"
        except Exception as e:
            self._error = f"初始化失败: {str(e)}"

    def execute(self, command: PlayerCommand) -> PlayerStatus:
        """接收外部指令（来自手势或UI），执行对应操作"""
        self._error = ""
        self._last_command = command.command  # 实时更新最后执行的命令

        try:
            if command.command == MusicCommand.PLAY:
                self._play()
            elif command.command == MusicCommand.PAUSE:
                self._pause()
            elif command.command == MusicCommand.NEXT:
                self._next()
            elif command.command == MusicCommand.PREVIOUS:
                self._previous()
            elif command.command == MusicCommand.TOGGLE_MUTE:
                self._toggle_mute()
            else:
                self._error = f"未知命令: {command.command}"
        except Exception as e:
            self._error = str(e)

        return self.get_status()

    def get_status(self) -> PlayerStatus:
        """获取当前播放器状态，供UI拉取刷新"""
        track_name = self.playlist[self.current_index] if self.playlist else ""

        # 完美匹配 models.py 中的 PlayerStatus 定义
        return PlayerStatus(
            is_playing=self.is_playing,
            is_muted=self.is_muted,
            track_index=self.current_index,
            track_name=track_name,
            volume=0.7,
            last_command=self._last_command,
            success=(self._error == ""),
            error=self._error,
        )

    def stop(self) -> None:
        """停止播放并释放资源"""
        try:
            pygame.mixer.quit()
            self.is_playing = False
        except:
            pass

    # --- 以下为内部播放逻辑，复用之前的 pygame 代码 ---

    def _play(self):
        if not self.playlist:
            self._error = "没有可播放的歌曲"
            return
        if self.is_playing:
            return
        song_path = os.path.join(self.music_dir, self.playlist[self.current_index])
        pygame.mixer.music.load(song_path)
        pygame.mixer.music.play()
        self.is_playing = True

    def _pause(self):
        if self.is_playing:
            pygame.mixer.music.pause()
            self.is_playing = False

    def _next(self):
        if not self.playlist:
            return
        self.current_index = (self.current_index + 1) % len(self.playlist)
        self.is_playing = False
        self._play()

    def _previous(self):
        if not self.playlist:
            return
        self.current_index = (self.current_index - 1) % len(self.playlist)
        self.is_playing = False
        self._play()

    def _toggle_mute(self):
        self.is_muted = not self.is_muted
        pygame.mixer.music.set_volume(0.0 if self.is_muted else 0.7)