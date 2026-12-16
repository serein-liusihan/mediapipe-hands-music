"""Member three: dependency-free Tkinter desktop UI.

The integration layer calls:
    DesktopUI.start()
    DesktopUI.render(snapshot)  # repeatedly while the service is running
    DesktopUI.is_running()
    DesktopUI.stop()

The latest UISnapshot contract contains an optional BGR frame. The UI renders
that frame when available and shows a clear placeholder when it is None. Camera
ownership remains in member one's recognizer; the UI never opens a camera.
"""

from __future__ import annotations

import time
import tkinter as tk
from dataclasses import replace
from typing import Any, Iterable

from .interfaces import UIInterface
from .models import GestureType, MusicCommand, PlayerStatus, UISnapshot

FONT = "Microsoft YaHei UI"

COLORS = {
    "bg": "#0b111b",
    "panel": "#121c2c",
    "panel2": "#1a2940",
    "border": "#293d5a",
    "text": "#f0f5ff",
    "muted": "#8ea3c2",
    "accent": "#58a6ff",
    "green": "#3ddba1",
    "yellow": "#ffbe5c",
    "red": "#ff6b7a",
    "black": "#060a10",
    "gold": "#d7a655",
    "gold_soft": "#f5d69b",
    "vinyl": "#090d14",
    "groove": "#273140",
    "groove_hi": "#62758c",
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

GESTURE_HOLD_SECONDS = 2.0

GESTURE_ACTIONS = {
    GestureType.NONE: "等待稳定手势",
    GestureType.OPEN_PALM: "播放 / 暂停",
    GestureType.SWIPE_LEFT: "上一首",
    GestureType.SWIPE_RIGHT: "下一首",
    GestureType.PINCH: "静音 / 取消静音",
}


def gesture_label(gesture: GestureType | str) -> str:
    """Return the Chinese UI label for a gesture."""
    try:
        value = GestureType(gesture)
    except ValueError:
        return "未知手势"
    return GESTURE_LABELS[value]


def gesture_action_label(gesture: GestureType | str) -> str:
    """Return the operation associated with a recognized gesture."""
    try:
        value = GestureType(gesture)
    except ValueError:
        return "等待稳定手势"
    return GESTURE_ACTIONS[value]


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


def help_text() -> str:
    """User-facing instructions shown by the help dialog."""
    return "\n".join([
        "1. 启动程序后，将手掌完整放在摄像头画面中央。",
        "2. 五指张开：播放；播放中再次张开：暂停。",
        "3. 向左挥动：上一首；向右挥动：下一首。",
        "4. 拇指与食指捏合：静音 / 取消静音。",
        "5. 完成一次手势后先把手移出画面，再准备下一次操作。",
        "6. 关闭窗口或按 Ctrl+C 可退出程序。",
        "",
        "异常处理：",
        "· 摄像头被占用：关闭微信、腾讯会议或相机应用。",
        "· 没检测到手：调整距离、光线和背景。",
        "· 识别结果不确定：等待下一次手势，不要快速重复。",
        "· 播放器报错：查看界面底部的错误提示。",
        "",
        "提示：保持手部完整入镜，摄像头与手掌之间约 40～80 cm。",
    ])


def frame_to_ppm(frame: Any, max_width: int = 640, max_height: int = 420) -> bytes:
    """Convert an OpenCV BGR frame to PPM bytes accepted by tk.PhotoImage."""
    try:
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("显示摄像头画面需要 numpy") from exc

    array = np.asarray(frame)
    if array.ndim != 3 or array.shape[2] < 3 or array.shape[0] < 1 or array.shape[1] < 1:
        raise ValueError("frame 必须是 H×W×3 的 BGR 图像")
    if array.dtype != np.uint8:
        array = np.clip(array, 0, 255).astype(np.uint8)

    height, width = array.shape[:2]
    scale = min(max_width / width, max_height / height)
    if scale < 1.0:
        new_width = max(1, int(width * scale))
        new_height = max(1, int(height * scale))
        y_indices = (np.arange(new_height) * height // new_height).astype(np.intp)
        x_indices = (np.arange(new_width) * width // new_width).astype(np.intp)
        array = array[y_indices][:, x_indices]

    rgb = np.ascontiguousarray(array[:, :, :3][:, :, ::-1])
    header = f"P6\n{rgb.shape[1]} {rgb.shape[0]}\n255\n".encode("ascii")
    return header + rgb.tobytes()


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
        self._photo: tk.PhotoImage | None = None
        self._canvas_items: dict[str, int] = {}
        self._gesture_hold_seconds = GESTURE_HOLD_SECONDS
        self._held_gesture: GestureType | None = None
        self._held_confidence = 0.0
        self._held_until = 0.0
        self._gesture_expire_job: str | None = None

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
        self._cancel_gesture_expiry()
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
        self._labels["window_status"] = tk.Label(
            header,
            text="界面已启动",
            bg=COLORS["panel2"],
            fg=COLORS["yellow"],
            font=(FONT, 10, "bold"),
            padx=12,
            pady=8,
        )
        self._labels["window_status"].pack(side="right", pady=(5, 0))

        main = tk.Frame(frame, bg=COLORS["bg"])
        main.pack(fill="both", expand=True)
        # Keep the camera column at its original 690px size at 1120x720;
        # any extra window width is given to the camera, not the vinyl column.
        main.grid_columnconfigure(0, weight=1, minsize=700)
        main.grid_columnconfigure(1, weight=0, minsize=372)
        main.grid_rowconfigure(0, weight=1, minsize=573)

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
        self._widgets["camera"] = camera
        placeholder = (
            "摄像头预览区域\n"
            "等待 snapshot.frame 画面\n"
            "frame 为 None 时显示此占位符"
        )
        self._labels["camera_placeholder"] = tk.Label(
            camera,
            text=placeholder,
            bg=COLORS["black"],
            fg=COLORS["muted"],
            font=(FONT, 13),
            justify="center",
        )
        self._labels["camera_placeholder"].place(relx=0.5, rely=0.5, anchor="center")
        self._labels["camera_image"] = tk.Label(camera, bg=COLORS["black"], bd=0)
        self._labels["camera_image"].place_forget()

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

        # Current gesture card with real confidence bar.
        gesture_card = self._card(side)
        gesture_card.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        gesture_head = tk.Frame(gesture_card, bg=COLORS["panel"])
        gesture_head.pack(fill="x", padx=16, pady=(8, 0))
        tk.Label(
            gesture_head,
            text="当前手势",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=(FONT, 10, "bold"),
        ).pack(side="left")
        self._labels["confidence"] = tk.Label(
            gesture_head,
            text="置信度 0%",
            bg=COLORS["panel2"],
            fg=COLORS["muted"],
            font=(FONT, 8, "bold"),
            padx=8,
            pady=3,
        )
        self._labels["confidence"].pack(side="right")
        self._labels["gesture"] = tk.Label(
            gesture_card,
            text=GESTURE_LABELS[GestureType.NONE],
            bg=COLORS["panel"],
            fg=COLORS["yellow"],
            font=(FONT, 18, "bold"),
            anchor="w",
        )
        self._labels["gesture"].pack(fill="x", padx=16, pady=(1, 0))
        self._labels["gesture_action"] = tk.Label(
            gesture_card,
            text="等待稳定手势",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=(FONT, 9),
            anchor="w",
        )
        self._labels["gesture_action"].pack(fill="x", padx=16, pady=(0, 5))
        confidence_bar = tk.Canvas(
            gesture_card, width=1, height=6, bg=COLORS["panel2"], highlightthickness=0, bd=0,
        )
        confidence_bar.pack(fill="x", padx=16, pady=(0, 8))
        self._widgets["confidence_bar"] = confidence_bar
        self._canvas_items["confidence_fill"] = confidence_bar.create_rectangle(
            0, 0, 0, 6, fill=COLORS["green"], width=0,
        )

        # Vinyl player card.
        player_card = self._card(side)
        player_card.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        player_head = tk.Frame(player_card, bg=COLORS["panel"])
        player_head.pack(fill="x", padx=16, pady=(8, 0))
        tk.Label(
            player_head,
            text="正在播放",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=(FONT, 10, "bold"),
        ).pack(side="left")
        self._labels["playing"] = tk.Label(
            player_head,
            text="已暂停",
            bg=COLORS["panel2"],
            fg=COLORS["yellow"],
            font=(FONT, 9, "bold"),
            padx=10,
            pady=4,
        )
        self._labels["playing"].pack(side="right")

        deck = tk.Frame(player_card, bg=COLORS["panel"])
        deck.pack(fill="x", padx=12, pady=(0, 2))
        vinyl = tk.Canvas(
            deck, width=168, height=152, bg=COLORS["panel"],
            highlightthickness=0, bd=0,
        )
        vinyl.pack(side="left")
        self._widgets["vinyl_canvas"] = vinyl
        self._draw_vinyl_deck(vinyl)

        info = tk.Frame(deck, bg=COLORS["panel"])
        info.pack(side="left", fill="both", expand=True, padx=(8, 2), pady=(1, 0))
        tk.Label(
            info, text="TRACK", bg=COLORS["panel"], fg=COLORS["accent"],
            font=(FONT, 8, "bold"),
        ).pack(anchor="w")
        self._labels["track"] = tk.Label(
            info, text="未选择歌曲", bg=COLORS["panel"], fg=COLORS["text"],
            font=(FONT, 13, "bold"), wraplength=150, justify="left", anchor="w",
        )
        self._labels["track"].pack(anchor="w", fill="x", pady=(1, 5))
        tk.Frame(info, height=1, bg=COLORS["border"]).pack(fill="x", pady=(0, 5))
        self._labels["volume"] = tk.Label(
            info, text="音量 70%", bg=COLORS["panel"], fg=COLORS["muted"],
            font=(FONT, 9), anchor="w",
        )
        self._labels["volume"].pack(fill="x")
        volume_bar = tk.Canvas(
            info, width=1, height=6, bg=COLORS["panel2"], highlightthickness=0, bd=0,
        )
        volume_bar.pack(fill="x", pady=(3, 6))
        self._widgets["volume_bar"] = volume_bar
        self._canvas_items["volume_fill"] = volume_bar.create_rectangle(
            0, 0, 0, 6, fill=COLORS["accent"], width=0,
        )
        self._labels["muted"] = tk.Label(
            info, text="未静音", bg=COLORS["panel"], fg=COLORS["muted"],
            font=(FONT, 9, "bold"), anchor="w",
        )
        self._labels["muted"].pack(fill="x")

        player_footer = tk.Frame(player_card, bg=COLORS["panel2"])
        player_footer.pack(fill="x", padx=14, pady=(0, 8))
        self._labels["command"] = tk.Label(
            player_footer, text="最近命令：无", bg=COLORS["panel2"],
            fg=COLORS["muted"], font=(FONT, 8, "bold"), anchor="w",
        )
        self._labels["command"].pack(fill="x", padx=10, pady=5)

        # Compact gesture legend.
        help_card = self._card(side)
        help_card.grid(row=2, column=0, sticky="nsew")
        tk.Label(
            help_card, text="手势说明", bg=COLORS["panel"], fg=COLORS["text"],
            font=(FONT, 10, "bold"),
        ).pack(anchor="w", padx=16, pady=(8, 3))
        for gesture, action, _code in GESTURE_HELP:
            row = tk.Frame(help_card, bg=COLORS["panel"])
            row.pack(fill="x", padx=16, pady=0)
            tk.Label(row, text=gesture, bg=COLORS["panel"], fg=COLORS["text"], font=(FONT, 9)).pack(side="left")
            tk.Label(row, text=action, bg=COLORS["panel"], fg=COLORS["muted"], font=(FONT, 9)).pack(side="right")
        tk.Label(
            help_card,
            text="未检测到手：不执行命令  ·  低置信度：忽略并提示  ·  同一手势：只执行一次",
            bg=COLORS["panel2"], fg=COLORS["yellow"], font=(FONT, 8),
            justify="left", anchor="w", wraplength=310,
        ).pack(fill="x", padx=16, pady=(5, 7), ipady=4)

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
            pady=6,
        )
        self._labels["status"].pack(side="left", fill="x", expand=True)
        self._labels["message"] = self._labels["status"]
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
        frame_present = snapshot.frame is not None
        frame_ok = self._render_frame(snapshot.frame) if frame_present else False
        if not frame_present:
            self._show_camera_placeholder()

        now = time.monotonic()
        retained = False
        if snapshot.gesture is not GestureType.NONE:
            self._held_gesture = snapshot.gesture
            self._held_confidence = snapshot.confidence
            self._held_until = now + self._gesture_hold_seconds
            self._schedule_gesture_expiry()
            self._render_gesture(snapshot.gesture, snapshot.confidence, retained=False)
        elif self._held_gesture is not None and now < self._held_until:
            retained = True
            self._render_gesture(self._held_gesture, self._held_confidence, retained=True)
        else:
            self._cancel_gesture_expiry()
            self._held_gesture = None
            self._held_confidence = 0.0
            self._held_until = 0.0
            self._render_gesture(GestureType.NONE, 0.0, retained=False)

        player = snapshot.player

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
        self._set_progress_bar("volume_bar", "volume_fill", player.volume)
        if player.last_command is MusicCommand.NONE:
            command_text = "最近命令：无"
            command_color = COLORS["muted"]
        else:
            outcome = "成功" if player.success else "失败"
            command_text = f"最近命令：{command_label(player.last_command)} · {outcome}"
            command_color = COLORS["green"] if player.success else COLORS["red"]
        self._labels["command"].configure(text=command_text, fg=command_color)
        self._update_vinyl_state(player.is_playing, player.is_muted)

        if player.error:
            message = f"错误：{player.error}"
            message_color = COLORS["red"]
            window_text, window_color = "需要处理", COLORS["red"]
        elif retained:
            message = "系统就绪 · 等待下一次手势"
            message_color = COLORS["muted"]
            window_text, window_color = "运行中", COLORS["green"]
        elif snapshot.message:
            message = snapshot.message
            message_color = COLORS["green"] if player.success else COLORS["red"]
            window_text, window_color = "运行中", COLORS["green"]
        else:
            message = "等待识别结果…"
            message_color = COLORS["muted"]
            window_text, window_color = "运行中", COLORS["green"]

        self._labels["status"].configure(text=message, fg=message_color)
        if frame_ok:
            camera_text, camera_color = "画面接收中", COLORS["green"]
        elif frame_present:
            camera_text, camera_color = "画面显示失败", COLORS["red"]
        elif snapshot.gesture is not GestureType.NONE:
            camera_text, camera_color = "识别结果已接收", COLORS["green"]
        else:
            camera_text, camera_color = "等待识别模块", COLORS["yellow"]
        self._labels["camera_status"].configure(text=camera_text, fg=camera_color)
        self._labels["window_status"].configure(text=window_text, fg=window_color)

    def _render_gesture(self, gesture: GestureType, confidence: float, *, retained: bool = False) -> None:
        color = COLORS["green"] if gesture is not GestureType.NONE else COLORS["yellow"]
        self._labels["gesture"].configure(text=gesture_label(gesture), fg=color)
        if gesture is GestureType.NONE:
            action_text = gesture_action_label(gesture)
        else:
            action_text = f"对应操作：{gesture_action_label(gesture)}"
            if retained:
                action_text += " · 保持显示"
        self._labels["gesture_action"].configure(text=action_text)
        self._labels["confidence"].configure(text=f"置信度 {format_confidence(confidence)}")
        self._set_progress_bar("confidence_bar", "confidence_fill", confidence)

    def _cancel_gesture_expiry(self) -> None:
        job = self._gesture_expire_job
        self._gesture_expire_job = None
        if job is not None and self._root is not None:
            try:
                self._root.after_cancel(job)
            except tk.TclError:
                pass

    def _schedule_gesture_expiry(self) -> None:
        self._cancel_gesture_expiry()
        if self._root is None:
            return
        delay_ms = max(1, int(self._gesture_hold_seconds * 1000))
        self._gesture_expire_job = self._root.after(delay_ms, self._expire_held_gesture)

    def _expire_held_gesture(self) -> None:
        pending = self._gesture_expire_job
        self._gesture_expire_job = None
        if pending is not None and self._root is not None:
            try:
                self._root.after_cancel(pending)
            except tk.TclError:
                pass
        if self._root is None or not self._running:
            return
        remaining = self._held_until - time.monotonic()
        if remaining > 0:
            self._gesture_expire_job = self._root.after(
                max(1, int(remaining * 1000) + 1), self._expire_held_gesture,
            )
            return
        self._held_gesture = None
        self._held_confidence = 0.0
        self._held_until = 0.0
        try:
            self._render_gesture(GestureType.NONE, 0.0, retained=False)
            if not self._last_snapshot.player.error:
                self._labels["status"].configure(text="系统就绪 · 等待下一次手势", fg=COLORS["muted"])
        except tk.TclError:
            pass

    def _set_progress_bar(self, canvas_key: str, item_key: str, value: float) -> None:
        canvas = self._widgets.get(canvas_key)
        item = self._canvas_items.get(item_key)
        if canvas is None or item is None:
            return
        ratio = max(0.0, min(1.0, float(value)))
        canvas.update_idletasks()
        width = max(1, canvas.winfo_width())
        height = max(1, int(canvas.cget("height")))
        canvas.coords(item, 0, 0, width * ratio, height)

    def _draw_vinyl_deck(self, canvas: tk.Canvas) -> None:
        """Draw a self-contained vinyl record and tonearm with Tk primitives."""
        cx, cy, radius = 68, 74, 50
        canvas.create_text(8, 7, text="RECORD", anchor="w", fill=COLORS["muted"], font=("Segoe UI", 7, "bold"))
        canvas.create_text(160, 7, text="SIDE A", anchor="e", fill=COLORS["muted"], font=("Segoe UI", 7, "bold"))

        # Disc shadow and platter.
        canvas.create_oval(cx - radius + 3, cy - radius + 4, cx + radius + 3, cy + radius + 4, fill="#03060a", outline="")
        canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, fill=COLORS["vinyl"], outline="#253144", width=2)

        # Grooves and a soft highlight arc.
        for groove_radius in (45, 39, 33, 27, 21):
            canvas.create_oval(
                cx - groove_radius, cy - groove_radius, cx + groove_radius, cy + groove_radius,
                outline=COLORS["groove"], width=1,
            )
        canvas.create_arc(
            cx - radius + 4, cy - radius + 4, cx + radius - 4, cy + radius - 4,
            start=208, extent=92, style=tk.ARC, outline=COLORS["groove_hi"], width=2,
        )
        canvas.create_arc(
            cx - radius + 7, cy - radius + 7, cx + radius - 7, cy + radius - 7,
            start=225, extent=30, style=tk.ARC, outline="#93a8c1", width=1,
        )

        # Center label and spindle.
        self._canvas_items["vinyl_label"] = canvas.create_oval(
            cx - 17, cy - 17, cx + 17, cy + 17,
            fill=COLORS["gold"], outline=COLORS["gold_soft"], width=2,
        )
        canvas.create_oval(cx - 12, cy - 12, cx + 12, cy + 12, fill="#b77b3e", outline="")
        canvas.create_arc(
            cx - 12, cy - 12, cx + 12, cy + 12,
            start=25, extent=125, style=tk.ARC, outline=COLORS["gold_soft"], width=1,
        )
        canvas.create_text(cx, cy - 2, text="VINYL", fill="#17202c", font=("Segoe UI", 5, "bold"))
        canvas.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=COLORS["vinyl"], outline=COLORS["gold_soft"])

        self._canvas_items["vinyl_status"] = canvas.create_text(
            cx, 143, text="STANDBY", fill=COLORS["muted"], font=("Segoe UI", 7, "bold"),
        )

        # Tonearm (parked position; render() moves it onto the disc when playing).
        self._canvas_items["arm_shadow"] = canvas.create_line(
            156, 21, 135, 68, fill="#03060a", width=6, capstyle=tk.ROUND,
        )
        self._canvas_items["arm"] = canvas.create_line(
            154, 19, 133, 66, fill="#aeb9ca", width=4, capstyle=tk.ROUND,
        )
        self._canvas_items["head_shadow"] = canvas.create_polygon(
            [125, 62, 140, 68, 145, 81, 132, 87, 120, 79],
            fill="#03060a", outline="",
        )
        self._canvas_items["head"] = canvas.create_polygon(
            [123, 60, 138, 66, 143, 79, 130, 85, 118, 77],
            fill="#d6e1ee", outline="#6d7f95", width=1,
        )
        self._canvas_items["needle"] = canvas.create_line(
            131, 85, 136, 96, fill=COLORS["gold_soft"], width=2, capstyle=tk.ROUND,
        )

        # Pivot base is drawn last so it sits above the arm.
        canvas.create_oval(147, 12, 161, 26, fill="#2a3a52", outline="#637994", width=1)
        canvas.create_oval(150, 15, 158, 23, fill=COLORS["gold_soft"], outline="")
        canvas.create_oval(152, 17, 156, 21, fill=COLORS["panel"], outline="")

    def _update_vinyl_state(self, is_playing: bool, is_muted: bool) -> None:
        canvas = self._widgets.get("vinyl_canvas")
        if canvas is None or not self._canvas_items:
            return
        items = self._canvas_items

        def shift(points: list[int], dx: int, dy: int) -> list[int]:
            return [value + (dx if index % 2 == 0 else dy) for index, value in enumerate(points)]

        if is_playing:
            arm = (154, 19, 108, 80)
            arm_shadow = (156, 21, 110, 82)
            head = [98, 74, 113, 80, 118, 93, 105, 99, 93, 91]
            needle = (106, 99, 111, 110)
            status_text = "MUTED" if is_muted else "PLAYING"
            status_color = COLORS["red"] if is_muted else COLORS["green"]
            label_fill = "#965f63" if is_muted else COLORS["gold"]
            label_outline = "#db7883" if is_muted else COLORS["gold_soft"]
            arm_fill = "#d3b16f"
        else:
            arm = (154, 19, 133, 66)
            arm_shadow = (156, 21, 135, 68)
            head = [123, 60, 138, 66, 143, 79, 130, 85, 118, 77]
            needle = (131, 85, 136, 96)
            status_text = "MUTED" if is_muted else "STANDBY"
            status_color = COLORS["red"] if is_muted else COLORS["muted"]
            label_fill = "#8d625f" if is_muted else "#88796a"
            label_outline = "#c46b74" if is_muted else "#a99983"
            arm_fill = "#aeb9ca"

        canvas.coords(items["arm_shadow"], *arm_shadow)
        canvas.coords(items["arm"], *arm)
        canvas.coords(items["head_shadow"], *shift(head, 2, 2))
        canvas.coords(items["head"], *head)
        canvas.coords(items["needle"], *needle)
        canvas.itemconfigure(items["arm"], fill=arm_fill)
        canvas.itemconfigure(items["vinyl_label"], fill=label_fill, outline=label_outline)
        canvas.itemconfigure(items["vinyl_status"], text=status_text, fill=status_color)

    def _render_frame(self, frame: Any) -> bool:
        """Convert and display one BGR frame. Return whether display succeeded."""
        camera = self._widgets.get("camera")
        if camera is None:
            return False
        max_width = max(160, camera.winfo_width() - 8)
        max_height = max(120, camera.winfo_height() - 8)
        try:
            ppm = frame_to_ppm(frame, max_width=max_width, max_height=max_height)
            photo = tk.PhotoImage(data=ppm, format="PPM")
        except Exception as exc:
            self._show_camera_placeholder(f"画面显示失败：{exc}")
            return False

        self._photo = photo
        self._labels["camera_placeholder"].place_forget()
        image_label = self._labels["camera_image"]
        image_label.configure(image=photo, text="")
        image_label.place(relx=0.5, rely=0.5, anchor="center")
        return True

    def _show_camera_placeholder(self, text: str | None = None) -> None:
        image_label = self._labels.get("camera_image")
        if image_label is not None:
            image_label.configure(image="", text="")
            image_label.place_forget()
        placeholder = self._labels.get("camera_placeholder")
        if placeholder is not None:
            if text:
                placeholder.configure(text=text, fg=COLORS["red"])
            placeholder.place(relx=0.5, rely=0.5, anchor="center")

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
        win.geometry("640x560")
        win.configure(bg=COLORS["bg"])
        win.transient(self._root)
        tk.Label(
            win,
            text="操作说明",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=(FONT, 20, "bold"),
        ).pack(anchor="w", padx=24, pady=(22, 4))
        tk.Label(
            win,
            text="完成一个手势后先移出手掌，再准备下一次操作",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=(FONT, 9),
        ).pack(anchor="w", padx=24, pady=(0, 12))
        body = tk.Label(
            win,
            text=help_text(),
            justify="left",
            anchor="nw",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=(FONT, 11),
            padx=18,
            pady=16,
            wraplength=580,
        )
        body.pack(fill="both", expand=True, padx=24, pady=(0, 18))
        tk.Button(
            win,
            text="知道了",
            command=win.destroy,
            bg=COLORS["accent"],
            fg="#ffffff",
            activebackground="#2f82de",
            activeforeground="#ffffff",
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
        self._cancel_gesture_expiry()
        self._closed_by_user = True
        self._running = False
        root = self._root
        self._root = None
        if root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass


def _demo_frame(step: int):
    """Build a simple BGR test pattern when NumPy is available."""
    try:
        import numpy as np
    except ImportError:
        return None

    height, width = 360, 640
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    x = np.linspace(0, 255, width, dtype=np.uint8)
    frame[:, :, 0] = x[None, :]
    frame[:, :, 1] = np.linspace(20, 110, height, dtype=np.uint8)[:, None]
    frame[:, :, 2] = 35

    # A moving colored block makes it obvious that frames are updating.
    left = 80 + (step % 4) * 90
    frame[110:260, left:left + 150] = (45, 190, 235)
    frame[135:235, left + 25:left + 125] = (165, 90, 45)
    return frame


def _demo_snapshots() -> Iterable[UISnapshot]:
    """Yield a short visual demonstration without importing another module."""
    base = PlayerStatus(track_name="demo-track.mp3", volume=0.7)
    yield UISnapshot(GestureType.NONE, 0.0, replace(base), "等待识别结果…", _demo_frame(0))

    base.is_playing = True
    base.last_command = MusicCommand.PLAY
    yield UISnapshot(GestureType.OPEN_PALM, 0.95, replace(base), "命令执行成功", _demo_frame(1))

    base.last_command = MusicCommand.NEXT
    base.track_index = 1
    base.track_name = "next-track.mp3"
    yield UISnapshot(GestureType.SWIPE_RIGHT, 0.92, replace(base), "命令执行成功", _demo_frame(2))

    base.last_command = MusicCommand.PREVIOUS
    base.track_index = 0
    base.track_name = "demo-track.mp3"
    yield UISnapshot(GestureType.SWIPE_LEFT, 0.91, replace(base), "命令执行成功", _demo_frame(3))

    base.is_muted = True
    base.last_command = MusicCommand.TOGGLE_MUTE
    yield UISnapshot(GestureType.PINCH, 0.93, replace(base), "命令执行成功", _demo_frame(4))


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
