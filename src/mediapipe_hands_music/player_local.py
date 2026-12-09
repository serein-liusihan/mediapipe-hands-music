import os
import pygame
import logging
from .interfaces import PlayerController
from .models import PlayerCommand, PlayerStatus, MusicCommand

logger = logging.getLogger(__name__)


class LocalMusicPlayer(PlayerController):
    def __init__(self, music_dir: str = "music"):
        self.music_dir = music_dir
        self.playlist = []
        self.current_index = 0
        self.is_playing = False
        self.is_muted = False
        self.volume = 0.7  # 修复：提取默认音量
        self._error = ""
        self._last_command = MusicCommand.NONE

    def start(self) -> None:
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
            logger.error(self._error)

    def execute(self, command: PlayerCommand) -> PlayerStatus:
        self._error = ""
        self._last_command = command.command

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
            logger.error(f"执行命令 {command.command} 失败: {e}")

        return self.get_status()

    def get_status(self) -> PlayerStatus:
        track_name = self.playlist[self.current_index] if self.playlist else ""
        # 修复：如果静音，返回的音量设为 0.0；否则返回当前设定的音量
        current_vol = 0.0 if self.is_muted else self.volume

        return PlayerStatus(
            is_playing=self.is_playing,
            is_muted=self.is_muted,
            track_index=self.current_index,
            track_name=track_name,
            volume=current_vol,
            last_command=self._last_command,
            success=(self._error == ""),
            error=self._error,
        )

    def stop(self) -> None:
        # 修复：避免裸 except 吞掉 KeyboardInterrupt，记录日志
        try:
            pygame.mixer.quit()
            self.is_playing = False
        except Exception as e:
            logger.error(f"停止播放器时发生异常: {e}")

    # --- 内部播放逻辑 ---
    def _play(self):
        if not self.playlist:
            self._error = "没有可播放的歌曲"
            return
        if self.is_playing:
            return
        song_path = os.path.join(self.music_dir, self.playlist[self.current_index])
        pygame.mixer.music.load(song_path)
        pygame.mixer.music.set_volume(0.0 if self.is_muted else self.volume)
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
        # 修复：同步音量
        pygame.mixer.music.set_volume(0.0 if self.is_muted else self.volume)