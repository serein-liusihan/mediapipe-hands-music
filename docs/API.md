# 统一接口说明

## 1. 总体调用顺序

```text
GestureRecognizer.start()
PlayerController.start()
UIInterface.start()

循环：
  UIInterface.is_running()
  GestureRecognizer.read_event()
  GestureMusicService.process_event(event)
      -> 置信度过滤
      -> 手势映射为 PlayerCommand
      -> PlayerController.execute(command)
      -> UIInterface.render(snapshot)
      -> CsvTestLogger.append(record)

UIInterface.stop()
PlayerController.stop()
GestureRecognizer.stop()
```

集成逻辑统一放在 `GestureMusicService`，三个功能模块不需要互相导入。

正式入口为 `python -m mediapipe_hands_music.main`：默认 `auto` 模式会检查真实模块、依赖、模型和音乐目录，缺失时明确提示并降级为 demo；`--real` 强制真实模式，`--demo` 强制演示模式。`NONE` 事件会调用 `player.get_status()` 刷新界面，确保歌曲自然结束后状态同步。入口在主线程运行 UI 循环，并在退出或启动失败时逐一释放三个模块。

## 2. GestureEvent：成员一输出

| 字段 | 类型 | 说明 |
|---|---|---|
| `gesture` | `GestureType` | `none`、`open_palm`、`swipe_left`、`swipe_right`、`pinch` |
| `confidence` | `float` | 0.0 到 1.0 |
| `timestamp` | `str` | ISO 8601 时间戳；演示适配器也可使用唯一字符串 |
| `handedness` | `str \| None` | 左手/右手，可选 |
| `frame` | `Any \| None` | 当前摄像头画面帧，可选；推荐 OpenCV BGR numpy 数组 |

JSON 示例（`frame` 在序列化时只输出元数据，不含像素数据）：

```json
{
  "gesture": "swipe_right",
  "confidence": 0.93,
  "timestamp": "2026-12-09T08:20:00.000+00:00",
  "handedness": "Right",
  "frame": {"type": "ndarray", "shape": [480, 640, 3], "dtype": "uint8"}
}
```

> **成员一注意**：若希望界面显示实时画面，在创建 `GestureEvent` 时把当前帧传入 `frame` 参数，例如
> `GestureEvent(gesture=..., confidence=..., timestamp=..., frame=annotated_frame)`。
> `annotated_frame` 通常是画好了手势骨架的 BGR 数组。集成层会把它透传给 `UISnapshot.frame`。
> 帧不会被写入 CSV 日志或 JSON，只用于界面显示。

## 3. PlayerCommand：集成层发送给成员二

| 字段 | 类型 | 说明 |
|---|---|---|
| `command` | `MusicCommand` | `play`、`pause`、`next`、`previous`、`toggle_mute`、`none` |
| `source_event` | `GestureEvent` | 触发命令的原始识别事件 |
| `command_id` | `str` | 唯一命令 ID，由集成层生成 |

## 4. PlayerStatus：成员二返回

| 字段 | 类型 | 说明 |
|---|---|---|
| `is_playing` | `bool` | 是否正在播放 |
| `is_muted` | `bool` | 是否静音 |
| `track_index` | `int` | 当前歌曲索引，从 0 开始 |
| `track_name` | `str` | 当前歌曲名称 |
| `volume` | `float` | 0.0 到 1.0 |
| `last_command` | `MusicCommand` | 最近执行的命令 |
| `success` | `bool` | 命令是否执行成功 |
| `error` | `str` | 失败原因，成功时为空 |

## 5. UISnapshot：集成层发送给成员三

| 字段 | 类型 | 说明 |
|---|---|---|
| `gesture` | `GestureType` | 当前识别到的手势 |
| `confidence` | `float` | 识别置信度 |
| `player` | `PlayerStatus` | 播放器状态（见第 4 节） |
| `message` | `str` | 提示信息或错误原因 |
| `frame` | `Any \| None` | 当前摄像头画面帧，来自 `GestureEvent.frame`；无画面时为 `None` |

JSON 示例（`frame` 在序列化时只输出元数据，不含像素数据）：

```json
{
  "gesture": "open_palm",
  "confidence": 0.95,
  "player": {
    "is_playing": true,
    "is_muted": false,
    "track_index": 0,
    "track_name": "demo.mp3",
    "volume": 0.7,
    "last_command": "play",
    "success": true,
    "error": ""
  },
  "message": "命令执行成功",
  "frame": {"type": "ndarray", "shape": [480, 640, 3], "dtype": "uint8"}
}
```

界面至少展示：当前手势、识别置信度、播放状态、歌曲名称、静音状态和错误提示。

> **成员三注意**：真实画面请从 `snapshot.frame` 读取（原始对象，通常是 BGR numpy 数组），
> 用 OpenCV 显示前可按需转换为 RGB。`snapshot.to_dict()` 里的 `frame` 只是元数据，
> 不能用来显示画面。若 `frame is None`，界面显示占位符即可。
> 这解决了此前"摄像头窗口空白"的问题——数据是通的，只差成员一传入画面帧。

## 6. 去重与阈值

- 默认置信度阈值为 `0.6`。
- 同一 `timestamp + gesture + confidence` 事件只处理一次。
- 成员一应尽量为每帧生成新的时间戳，避免不同帧被错误去重。
- 若需要调整阈值，在创建 `GestureMusicService` 时传入 `confidence_threshold`。

## 7. 新成员如何接入

以手势模块为例：

```python
from mediapipe_hands_music.interfaces import GestureRecognizer
from mediapipe_hands_music.models import GestureEvent, GestureType

class MediaPipeGestureRecognizer:
    def start(self) -> None:
        ...

    def read_event(self) -> GestureEvent:
        # 返回 GestureEvent(gesture=..., confidence=..., timestamp=...)
        ...

    def stop(self) -> None:
        ...
```

播放器和界面模块分别实现 `PlayerController`、`UIInterface`，然后在 `main.py` 或正式入口中注入即可。
