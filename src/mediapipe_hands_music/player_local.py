import os
import logging

from .interfaces import PlayerController
from .models import PlayerCommand, PlayerStatus, MusicCommand

try:
    import pygame
except ImportError as e:  # 没装 audio 可选依赖时仍可导入本模块
    pygame = None
    _PYGAME_IMPORT_ERROR = e
else:
    _PYGAME_IMPORT_ERROR = None

logger = logging.getLogger(__name__)

AUDIO_EXTENSIONS = (".mp3", ".wav", ".ogg")
DEFAULT_VOLUME = 0.7


class LocalMusicPlayer(PlayerController):
    def __init__(self, music_dir: str = "music"):
        self.music_dir = music_dir
        self.playlist = []
        self.current_index = 0
        self.is_playing = False
        self.is_muted = False
        self.volume = DEFAULT_VOLUME
        self._paused = False
        self._error = ""
        self._last_command = MusicCommand.NONE

    def start(self) -> None:
        if pygame is None:
            self._error = f"未安装 audio 可选依赖: {_PYGAME_IMPORT_ERROR}"
            logger.error(self._error)
            return

        try:
            pygame.mixer.init()
        except Exception as e:
            self._error = f"初始化失败: {e}"
            logger.error(self._error)
            return

        if not os.path.isdir(self.music_dir):
            self._error = "未找到 music 文件夹"
            return

        try:
            self.playlist = sorted(
                f
                for f in os.listdir(self.music_dir)
                if f.lower().endswith(AUDIO_EXTENSIONS)
            )
        except OSError as e:
            self._error = f"读取音乐文件夹失败: {e}"
            logger.error(self._error)
            return

        if not self.playlist:
            self._error = "音乐文件夹为空"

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
        # volume 表示“实际生效音量”：静音时为 0.0，取消静音后恢复用户设定音量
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
        if pygame is None:
            self.is_playing = False
            self._paused = False
            return
        try:
            pygame.mixer.quit()
        except Exception as e:
            logger.error(f"停止播放器时发生异常: {e}")
        finally:
            self.is_playing = False
            self._paused = False

    # --- 内部播放逻辑 ---
    def _play(self):
        if not self.playlist:
            self._error = "没有可播放的歌曲"
            return
        if self.is_playing:
            return
        if self._paused:
            # 暂停后继续：从当前位置恢复，不重新 load
            pygame.mixer.music.unpause()
            self._paused = False
            self.is_playing = True
            return

        song_path = os.path.join(self.music_dir, self.playlist[self.current_index])
        pygame.mixer.music.load(song_path)
        pygame.mixer.music.set_volume(0.0 if self.is_muted else self.volume)
        pygame.mixer.music.play()
        self.is_playing = True
        self._paused = False

    def _pause(self):
        if self.is_playing:
            pygame.mixer.music.pause()
            self.is_playing = False
            self._paused = True

    def _next(self):
        if not self.playlist:
            return
        self.current_index = (self.current_index + 1) % len(self.playlist)
        self.is_playing = False
        self._paused = False
        self._play()

    def _previous(self):
        if not self.playlist:
            return
        self.current_index = (self.current_index - 1) % len(self.playlist)
        self.is_playing = False
        self._paused = False
        self._play()

    def _toggle_mute(self):
        self.is_muted = not self.is_muted
        pygame.mixer.music.set_volume(0.0 if self.is_muted else self.volume)