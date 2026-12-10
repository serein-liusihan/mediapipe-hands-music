"""Member three: dependency-free Tkinter desktop UI.

The integration layer calls:
    DesktopUI.start()
    DesktopUI.render(snapshot)  # repeatedly while the service is running
    DesktopUI.is_running()
    DesktopUI.stop()

The public UISnapshot contract currently contains recognition and player state,
but not a camera frame. Therefore this first version renders a clearly marked
camera area and never opens a camera itself. Camera ownership remains in member
one's recognizer.
"""

from __future__ import annotations

import time
import tkinter as tk
from dataclasses import replace
from typing import Iterable

from .interfaces import UIInterface
from .models import GestureType, MusicCommand, PlayerStatus, UISnapshot

FONT = "Microsoft YaHei UI"

COLORS = {
    "bg": "#0f1520",
    "panel": "#182235",
    "panel2": "#22304a",
    "border": "#30425f",
    "text": "#edf4ff",
    "muted": "#8fa5c6",
    "accent": "#4da3ff",
    "green": "#39d39a",
    "yellow": "#ffbf5a",
    "red": "#ff6b7a",
    "black": "#070a10",
}

GESTURE_LABELS = {
    GestureType.NONE: "未检测到有效手势",
    GestureType.OPEN_PALM: "五指张开",
    GestureType.SWIPE_LEFT: "向左挥动",
    GestureType.SWIPE_RIGHT: "向右挥动",
    GestureType.PINCH: "拇指与食指捏合",
}

COMMAND_LABELS = {
    MusicCommand.NONE: "无",
    MusicCommand.PLAY: "播放",
    MusicCommand.PAUSE: "暂停",
    MusicCommand.NEXT: "下一首",
    MusicCommand.PREVIOUS: "上一首",
    MusicCommand.TOGGLE_MUTE: "静音 / 取消静音",
}

GESTURE_HELP = (
    ("五指张开", "播放 / 暂停", "open_palm"),
    ("向左挥动", "上一首", "swipe_left"),
    ("向右挥动", "下一首", "swipe_right"),
    ("捏合", "静音 / 取消静音", "pinch"),
)


def gesture_label(gesture: GestureType | str) -> str:
    """Return the Chinese UI label for a gesture."""
    try:
        value = GestureType(gesture)
    except ValueError:
        return "未知手势"
    return GESTURE_LABELS[value]


def command_label(command: MusicCommand | str) -> str:
    """Return the Chinese UI label for a player command."""
    try:
        value = MusicCommand(command)
    except ValueError:
        return "未知命令"
    return COMMAND_LABELS[value]


def format_confidence(confidence: float) -> str:
    """Format a 0..1 confidence value for display."""
    return f"{max(0.0, min(1.0, confidence)):.0%}"


def format_volume(volume: float) -> str:
    """Format a 0..1 volume value for display."""
    return f"{int(round(max(0.0, min(1.0, volume)) * 100))}%"


class DesktopUI(UIInterface):
    """Tkinter implementation of the team's UIInterface.

    Important lifecycle note:
    - This class does not call ``mainloop()`` inside ``start()``.
    - The integration loop remains responsible for calling ``render()``.
    - ``render()`` processes Tk events so the window can be closed from the UI.
    """

    def __init__(self, title: str = "手势控制音乐播放器") -> None:
        self.title = title
        self._root: tk.Tk | None = None
        self._running = False
        self._last_snapshot = UISnapshot()
        self._closed_by_user = False
        self._labels: dict[str, tk.Label] = {}
        self._widgets: dict[str, tk.Widget] = {}

    # ---------------- UIInterface ----------------
    def start(self) -> None:
        if self._running:
            return
        try:
            root = tk.Tk()
            root.title(self.title)
            root.geometry("1120x720")
            root.minsize(900, 620)
            root.configure(bg=COLORS["bg"])
            root.protocol("WM_DELETE_WINDOW", self._on_window_close)
            root.report_callback_exception = self._on_tk_exception
            self._root = root
            self._build_layout(root)
            self._running = True
            self._process_events()
        except Exception as exc:
            self._running = False
            self._root = None
            print(f"[ui] 无法创建桌面窗口: {exc}")
            raise

    def render(self, snapshot: UISnapshot) -> None:
        """Update the current view from one integration snapshot."""
        self._last_snapshot = snapshot
        if not self._running or self._root is None:
            return
        try:
            self._update_labels(snapshot)
            self._process_events()
        except tk.TclError:
            # The user may have closed the window between two render calls.
            self._running = False

    def is_running(self) -> bool:
        if not self._running or self._root is None:
            return False
        try:
            self._process_events()
        except tk.TclError:
            self._running = False
        return self._running

    def stop(self) -> None:
        self._running = False
        root = self._root
        self._root = None
        if root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass
        print("[ui] desktop UI stopped")

    # ---------------- Layout ----------------
    def _build_layout(self, root: tk.Tk) -> None:
        frame = tk.Frame(root, bg=COLORS["bg"])
        frame.pack(fill="both", expand=True, padx=24, pady=20)

        header = tk.Frame(frame, bg=COLORS["bg"])
        header.pack(fill="x", pady=(0, 14))
        tk.Label(
            header,
            text="手势控制音乐播放器",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=(FONT, 23, "bold"),
        ).pack(side="left")
        tk.Label(
            header,
            text="成员三 · 图形界面",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=(FONT, 10),
        ).pack(side="left", padx=(14, 0), pady=(10, 0))
        self._labels["window_status"] = tk.Label(
            header,
            text="界面已启动",
            bg=COLORS["panel2"],
            fg=COLORS["yellow"],
            font=(FONT, 10, "bold"),
            padx=12,
            pady=6,
        )
        self._labels["window_status"].pack(side="right", pady=(5, 0))

        main = tk.Frame(frame, bg=COLORS["bg"])
        main.pack(fill="both", expand=True)
        main.grid_columnconfigure(0, weight=3)
        main.grid_columnconfigure(1, weight=2)
        main.grid_rowconfigure(0, weight=1)

        self._build_camera_card(main)
        self._build_state_column(main)
        self._build_bottom_bar(frame)

    def _card(self, parent: tk.Widget) -> tk.Frame:
        return tk.Frame(
            parent,
            bg=COLORS["panel"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )

    def _build_camera_card(self, parent: tk.Frame) -> None:
        card = self._card(parent)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        card.grid_rowconfigure(1, weight=1)
        card.grid_columnconfigure(0, weight=1)

        top = tk.Frame(card, bg=COLORS["panel"])
        top.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 10))
        tk.Label(
            top,
            text="摄像头预览",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=(FONT, 13, "bold"),
        ).pack(side="left")
        self._labels["camera_status"] = tk.Label(
            top,
            text="等待识别模块",
            bg=COLORS["panel2"],
            fg=COLORS["yellow"],
            font=(FONT, 9, "bold"),
            padx=8,
            pady=4,
        )
        self._labels["camera_status"].pack(side="right")

        camera = tk.Frame(card, bg=COLORS["black"], highlightbackground=COLORS["border"], highlightthickness=1)
        camera.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 10))
        placeholder = (
            "摄像头预览区域\n"
            "当前统一接口只传递识别结果和播放状态\n"
            "实时画面由成员一/成员四在联调阶段提供"
        )
        tk.Label(
            camera,
            text=placeholder,
            bg=COLORS["black"],
            fg=COLORS["muted"],
            font=(FONT, 13),
            justify="center",
        ).place(relx=0.5, rely=0.5, anchor="center")

        hint = tk.Label(
            card,
            text="提示：请把手完整放在摄像头画面中，距离约 40～80 cm，光线保持均匀。",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            anchor="w",
            font=(FONT, 9),
        )
        hint.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 14))

    def _build_state_column(self, parent: tk.Frame) -> None:
        side = tk.Frame(parent, bg=COLORS["bg"])
        side.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        side.grid_columnconfigure(0, weight=1)
        side.grid_rowconfigure(2, weight=1)

        gesture_card = self._card(side)
        gesture_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        tk.Label(
            gesture_card,
            text="当前手势",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=(FONT, 10),
        ).pack(anchor="w", padx=16, pady=(13, 2))
        self._labels["gesture"] = tk.Label(
            gesture_card,
            text=GESTURE_LABELS[GestureType.NONE],
            bg=COLORS["panel"],
            fg=COLORS["yellow"],
            font=(FONT, 22, "bold"),
        )
        self._labels["gesture"].pack(anchor="w", padx=16)
        self._labels["confidence"] = tk.Label(
            gesture_card,
            text="置信度 0%",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=(FONT, 9),
        )
        self._labels["confidence"].pack(anchor="w", padx=16, pady=(3, 14))

        player_card = self._card(side)
        player_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        tk.Label(
            player_card,
            text="播放器状态",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=(FONT, 10),
        ).pack(anchor="w", padx=16, pady=(13, 2))
        self._labels["track"] = tk.Label(
            player_card,
            text="未选择歌曲",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=(FONT, 15, "bold"),
            wraplength=320,
            justify="left",
        )
        self._labels["track"].pack(anchor="w", padx=16)
        state_row = tk.Frame(player_card, bg=COLORS["panel"])
        state_row.pack(fill="x", padx=16, pady=(7, 2))
        self._labels["playing"] = tk.Label(
            state_row,
            text="已暂停",
            bg=COLORS["panel"],
            fg=COLORS["yellow"],
            font=(FONT, 10, "bold"),
        )
        self._labels["playing"].pack(side="left")
        self._labels["muted"] = tk.Label(
            state_row,
            text="未静音",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=(FONT, 9),
        )
        self._labels["muted"].pack(side="left", padx=(14, 0))
        self._labels["volume"] = tk.Label(
            state_row,
            text="音量 70%",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=(FONT, 9),
        )
        self._labels["volume"].pack(side="right")
        self._labels["command"] = tk.Label(
            player_card,
            text="最近命令：无",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=(FONT, 9),
            anchor="w",
        )
        self._labels["command"].pack(fill="x", padx=16, pady=(8, 4))
        self._labels["message"] = tk.Label(
            player_card,
            text="界面已就绪",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=(FONT, 9),
            anchor="w",
            wraplength=320,
            justify="left",
        )
        self._labels["message"].pack(fill="x", padx=16, pady=(0, 14))

        help_card = self._card(side)
        help_card.grid(row=2, column=0, sticky="nsew")
        tk.Label(
            help_card,
            text="手势说明",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=(FONT, 11, "bold"),
        ).pack(anchor="w", padx=16, pady=(12, 5))
        for gesture, action, _code in GESTURE_HELP:
            row = tk.Frame(help_card, bg=COLORS["panel"])
            row.pack(fill="x", padx=16, pady=2)
            tk.Label(row, text=gesture, bg=COLORS["panel"], fg=COLORS["text"], font=(FONT, 9)).pack(side="left")
            tk.Label(row, text=action, bg=COLORS["panel"], fg=COLORS["muted"], font=(FONT, 9)).pack(side="right")
        tk.Label(
            help_card,
            text="未检测到手：不执行命令\n低置信度：显示提示并忽略\n同一次手势：只执行一次",
            bg=COLORS["panel2"],
            fg=COLORS["yellow"],
            font=(FONT, 9),
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=16, pady=(10, 12), ipady=7)

    def _build_bottom_bar(self, parent: tk.Frame) -> None:
        bar = tk.Frame(parent, bg=COLORS["bg"])
        bar.pack(fill="x", pady=(14, 0))
        self._labels["status"] = tk.Label(
            bar,
            text="等待识别结果…",
            bg=COLORS["panel2"],
            fg=COLORS["muted"],
            font=(FONT, 9),
            anchor="w",
            padx=12,
            pady=8,
        )
        self._labels["status"].pack(side="left", fill="x", expand=True)
        tk.Button(
            bar,
            text="操作说明",
            command=self._show_help,
            bg=COLORS["panel2"],
            fg=COLORS["text"],
            activebackground=COLORS["border"],
            activeforeground=COLORS["text"],
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            cursor="hand2",
            font=(FONT, 9),
        ).pack(side="right", padx=(8, 0))
        tk.Button(
            bar,
            text="退出",
            command=self._on_window_close,
            bg=COLORS["panel2"],
            fg=COLORS["text"],
            activebackground=COLORS["border"],
            activeforeground=COLORS["text"],
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            cursor="hand2",
            font=(FONT, 9),
        ).pack(side="right", padx=(8, 0))

    # ---------------- State updates ----------------
    def _update_labels(self, snapshot: UISnapshot) -> None:
        player = snapshot.player
        gesture = gesture_label(snapshot.gesture)
        gesture_color = COLORS["green"] if snapshot.gesture is not GestureType.NONE else COLORS["yellow"]
        self._labels["gesture"].configure(text=gesture, fg=gesture_color)
        self._labels["confidence"].configure(text=f"置信度 {format_confidence(snapshot.confidence)}")

        if player.track_name:
            self._labels["track"].configure(text=player.track_name)
        else:
            self._labels["track"].configure(text="未选择歌曲")

        playing_text = "播放中" if player.is_playing else "已暂停"
        playing_color = COLORS["green"] if player.is_playing else COLORS["yellow"]
        self._labels["playing"].configure(text=playing_text, fg=playing_color)
        muted_text = "已静音" if player.is_muted else "未静音"
        muted_color = COLORS["red"] if player.is_muted else COLORS["muted"]
        self._labels["muted"].configure(text=muted_text, fg=muted_color)
        self._labels["volume"].configure(text=f"音量 {format_volume(player.volume)}")
        self._labels["command"].configure(text=f"最近命令：{command_label(player.last_command)}")

        if player.error:
            message = f"错误：{player.error}"
            message_color = COLORS["red"]
            self._labels["window_status"].configure(text="需要处理", fg=COLORS["red"])
        elif snapshot.message:
            message = snapshot.message
            message_color = COLORS["green"] if player.success else COLORS["red"]
        else:
            message = "等待识别结果…"
            message_color = COLORS["muted"]
        self._labels["message"].configure(text=message, fg=message_color)
        self._labels["status"].configure(text=message, fg=message_color)
        self._labels["camera_status"].configure(
            text="识别模块已连接" if snapshot.gesture is not GestureType.NONE else "等待识别模块",
            fg=COLORS["green"] if snapshot.gesture is not GestureType.NONE else COLORS["yellow"],
        )
        self._labels["window_status"].configure(
            text="需要处理" if player.error else "运行中",
            fg=COLORS["red"] if player.error else COLORS["green"],
        )

    # ---------------- Help and lifecycle ----------------
    def _process_events(self) -> None:
        root = self._root
        if root is None:
            return
        root.update_idletasks()
        root.update()

    def _show_help(self) -> None:
        if self._root is None:
            return
        win = tk.Toplevel(self._root)
        win.title("操作说明")
        win.geometry("620x500")
        win.configure(bg=COLORS["bg"])
        win.transient(self._root)
        tk.Label(
            win,
            text="操作说明",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=(FONT, 20, "bold"),
        ).pack(anchor="w", padx=24, pady=(22, 10))
        text = "\n".join([
            "1. 启动程序后，确认摄像头由识别模块正常打开。",
            "2. 把手完整放在画面中央，距离约 40～80 cm。",
            "3. 五指张开：播放；正在播放时暂停。",
            "4. 向左挥动：上一首。",
            "5. 向右挥动：下一首。",
            "6. 拇指与食指捏合：静音 / 取消静音。",
            "",
            "异常处理：",
            "· 摄像头被占用：关闭微信、腾讯会议或相机应用。",
            "· 没检测到手：调整距离、光线和背景。",
            "· 识别结果不确定：等待下一次手势，不要快速重复。",
            "· 播放器报错：查看界面底部的错误提示并联系成员二。",
            "",
            "说明：当前统一接口只传递识别和播放状态，摄像头画面由成员一/成员四的识别窗口提供。",
        ])
        body = tk.Label(
            win,
            text=text,
            justify="left",
            anchor="nw",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=(FONT, 11),
            padx=18,
            pady=16,
            wraplength=560,
        )
        body.pack(fill="both", expand=True, padx=24, pady=(0, 18))
        tk.Button(
            win,
            text="知道了",
            command=win.destroy,
            bg=COLORS["accent"],
            fg="#ffffff",
            relief="flat",
            bd=0,
            padx=18,
            pady=8,
            cursor="hand2",
            font=(FONT, 10, "bold"),
        ).pack(pady=(0, 18))

    def _on_tk_exception(self, exc_type, exc_value, exc_traceback) -> None:
        print(f"[ui] Tk exception: {exc_value}")
        if "message" in self._labels:
            self._labels["message"].configure(text=f"界面异常：{exc_value}", fg=COLORS["red"])

    def _on_window_close(self) -> None:
        self._closed_by_user = True
        self._running = False
        root = self._root
        self._root = None
        if root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass


def _demo_snapshots() -> Iterable[UISnapshot]:
    """Yield a short visual demonstration without importing another module."""
    base = PlayerStatus(track_name="demo-track.mp3", volume=0.7)
    yield UISnapshot(GestureType.NONE, 0.0, replace(base), "等待识别结果…")

    base.is_playing = True
    base.last_command = MusicCommand.PLAY
    yield UISnapshot(GestureType.OPEN_PALM, 0.95, replace(base), "五指张开：开始播放")

    base.last_command = MusicCommand.NEXT
    base.track_index = 1
    base.track_name = "next-track.mp3"
    yield UISnapshot(GestureType.SWIPE_RIGHT, 0.92, replace(base), "向右挥动：切换下一首")

    base.last_command = MusicCommand.PREVIOUS
    base.track_index = 0
    base.track_name = "demo-track.mp3"
    yield UISnapshot(GestureType.SWIPE_LEFT, 0.91, replace(base), "向左挥动：切换上一首")

    base.is_muted = True
    base.last_command = MusicCommand.TOGGLE_MUTE
    yield UISnapshot(GestureType.PINCH, 0.93, replace(base), "捏合：已静音")


def run_demo() -> None:
    """Run a short standalone UI demonstration.

    The official entry point is still ``python -m mediapipe_hands_music.main``.
    This function exists only so member three can visually verify the window
    before the real recognizer and player are integrated.
    """
    ui = DesktopUI()
    ui.start()
    try:
        for snapshot in _demo_snapshots():
            if not ui.is_running():
                break
            ui.render(snapshot)
            time.sleep(1.0)
    finally:
        ui.stop()


if __name__ == "__main__":
    run_demo()
