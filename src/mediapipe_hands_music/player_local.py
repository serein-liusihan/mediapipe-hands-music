import os
import logging
import time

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
# play() 异步启动，刚开始的一小段时间内 get_busy() 可能仍为 False，
# 这段时间窗口内不判定“自然播放结束”，避免误判。
STARTUP_GRACE_SECONDS = 0.3


class LocalMusicPlayer(PlayerController):
    def __init__(self, music_dir: str = "music"):
        self.music_dir = music_dir
        self.playlist = []
        self.current_index = 0
        self.is_playing = False
        self.is_muted = False
        self.volume = DEFAULT_VOLUME
        self._paused = False
        self._play_start_time = 0.0  # 本次播放开始的时间戳，用于启动宽限期判断
        self._error = ""
        self._startup_error = ""  # start() 阶段的错误，execute() 不应将其清除
        self._last_command = MusicCommand.NONE

    def _set_startup_error(self, message: str) -> None:
        """记录启动阶段错误，此类错误不应被后续 execute() 清空。"""
        self._error = message
        self._startup_error = message
        logger.error(message)

    def start(self) -> None:
        self._startup_error = ""
        self._error = ""

        if pygame is None:
            self._set_startup_error(f"未安装 audio 可选依赖: {_PYGAME_IMPORT_ERROR}")
            return

        try:
            pygame.mixer.init()
        except Exception as e:
            self._set_startup_error(f"初始化失败: {e}")
            return

        if not os.path.isdir(self.music_dir):
            self._set_startup_error("未找到 music 文件夹")
            return

        try:
            self.playlist = sorted(
                f
                for f in os.listdir(self.music_dir)
                if f.lower().endswith(AUDIO_EXTENSIONS)
            )
        except OSError as e:
            self._set_startup_error(f"读取音乐文件夹失败: {e}")
            return

        if not self.playlist:
            self._set_startup_error("音乐文件夹为空")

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
        # 检测自然播放结束：play() 是异步的，启动后的一小段时间内 get_busy()
        # 可能仍为 False，用时间戳宽限期避免把刚播放的歌曲误判为已结束。
        if (self.is_playing and not self._paused
                and pygame is not None and pygame.mixer.get_init()
                and time.monotonic() - self._play_start_time >= STARTUP_GRACE_SECONDS):
            if not pygame.mixer.music.get_busy():
                self.is_playing = False

        track_name = self.playlist[self.current_index] if self.playlist else ""
        current_vol = 0.0 if self.is_muted else self.volume
        # 命令错误优先展示；命令正常但 start() 失败时，仍保留启动错误。
        effective_error = self._error or self._startup_error

        return PlayerStatus(
            is_playing=self.is_playing,
            is_muted=self.is_muted,
            track_index=self.current_index,
            track_name=track_name,
            volume=current_vol,
            last_command=self._last_command,
            success=(effective_error == ""),
            error=effective_error,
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
        self._play_start_time = time.monotonic()  # 记录播放开始时刻，供宽限期判断

    def _pause(self):
        if self.is_playing:
            pygame.mixer.music.pause()
            self.is_playing = False
            self._paused = True

    def _next(self):
        if not self.playlist:
            self._error = "播放列表为空"
            return
        self.current_index = (self.current_index + 1) % len(self.playlist)
        self.is_playing = False
        self._paused = False
        self._play()

    def _previous(self):
        if not self.playlist:
            self._error = "播放列表为空"
            return
        self.current_index = (self.current_index - 1) % len(self.playlist)
        self.is_playing = False
        self._paused = False
        self._play()

    def _toggle_mute(self):
        self.is_muted = not self.is_muted
        pygame.mixer.music.set_volume(0.0 if self.is_muted else self.volume)