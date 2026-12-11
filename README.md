# MediaPipe Hands 手势音乐播放器

基于 MediaPipe Hands 的手势识别音乐播放器课程项目。本仓库先建立统一的模块接口、集成流程、测试用例和实验记录格式，后续由三名成员分别实现手势识别、音乐播放和图形界面。

## 当前状态

- [x] 统一数据接口与集成流程
- [x] 无依赖演示模式
- [x] 单元测试与 CSV 实验记录
- [ ] MediaPipe 摄像头手势识别适配器（成员一）
- [ ] 本地音乐播放器适配器（成员二，PR #3 待修边界问题）
- [x] 图形界面适配器（成员三，PR #2 已合并；画面显示 PR #4 待合并）
- [ ] 真实摄像头端到端联调（成员四，统一入口已写好，待模块合并）

## 环境要求

- Python 3.10 或更高版本
- 当前基础框架和测试仅使用 Python 标准库
- **图形界面需要带 Tkinter 的 Python**（Tkinter 随安装包提供，无法用 pip 补装）
- 真实手势识别还需要可选依赖：

```bash
python -m pip install -e ".[vision]"
```

完整环境准备（含 Python 版本选择、镜像源、依赖分档、常见报错）见 [环境与安装说明](docs/SETUP.md)。

## 快速开始

```bash
# 安装基础包（editable 模式）
python -m pip install -e .

# 强制运行无摄像头、无音频硬件的集成演示
python -m mediapipe_hands_music.main --demo

# 自动模式：真实模块就绪时使用真实模块，否则明确提示并降级为 demo
python -m mediapipe_hands_music.main

# 检查真实模块、模型、依赖和音乐目录（不打开摄像头/窗口）
python -m mediapipe_hands_music.main --check

# 运行全部单元测试
python -m unittest discover -s tests -v
```

### 界面与播放依赖

运行真实界面和音频播放需要额外安装：

```bash
python -m pip install pygame numpy
```

- `pygame`：真实音频播放（成员二模块）
- `numpy`：把 OpenCV 的 BGR 画面帧转换为界面可显示的图像（成员三模块）

准备音乐文件（该目录已被 Git 忽略）：

```bash
mkdir music
# 放入 .mp3 / .wav / .ogg 文件
```

仓库自带三首 20 秒测试音频（C 大调、A 小调、五声音阶），便于听出切歌效果，演示前可替换为真实歌曲。

单独查看界面（无摄像头时用合成画面演示）：

```bash
python -m mediapipe_hands_music.ui_desktop
```

如果不想安装包，也可以在项目根目录执行：

```bash
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

## 真实模式启动

三个真实模块合并到 `main` 后，安装完整依赖并准备音乐目录：

```bash
python -m pip install -e ".[all]"
python -m mediapipe_hands_music.gesture_mediapipe --download-model
```

把本地音乐放入 `music/`（该目录已被 Git 忽略），然后运行：

```bash
# 持续运行，直到关闭窗口或按 Ctrl+C
python -m mediapipe_hands_music.main --real

# 限时运行 60 秒，并记录测试数据
python -m mediapipe_hands_music.main --real --seconds 60 --tester "张三" --log data/test_records.csv

# 自定义摄像头、音乐目录和模型位置
python -m mediapipe_hands_music.main --real --camera 0 --music-dir assets/music --model path/to/hand_landmarker.task
```

参数说明：

| 参数 | 默认值 | 用途 |
|---|---|---|
| `--demo` / `--real` | 自动模式 | 强制演示或强制真实模式 |
| `--camera` | `0` | 摄像头编号 |
| `--model` | 虚拟环境 share 目录 | Hand Landmarker 模型路径 |
| `--music-dir` | `music` | 本地音乐目录 |
| `--seconds` | 不限 | 运行指定秒数后自动退出 |
| `--tester` | 空 | 写入 CSV 记录测试人 |
| `--log` | 不记录 | 真实模式的 CSV 输出路径 |
| `--check` | 否 | 只检查配置，不启动硬件 |

注意：`--real` 遇到模块、依赖、模型或音乐目录缺失会直接报错；默认自动模式才会降级为 demo。摄像头占用、无音频设备等运行时问题不会被静默忽略。

## 模块分工

| 成员 | 模块 | 需要实现的接口 |
|---|---|---|
| 成员一 | 手势识别 | `GestureRecognizer` |
| 成员二 | 音乐播放 | `PlayerController` |
| 成员三 | 图形界面 | `UIInterface` |
| 成员四 | 集成、测试、数据 | `GestureMusicService`、测试与文档 |

接口定义位于 `src/mediapipe_hands_music/interfaces.py`，共享数据结构位于 `src/mediapipe_hands_music/models.py`。

## 手势与命令映射

| 手势 | 枚举 | 默认命令 |
|---|---|---|
| 五指张开 | `open_palm` | 播放；已播放时暂停 |
| 向左挥动 | `swipe_left` | 上一首 |
| 向右挥动 | `swipe_right` | 下一首 |
| 拇指与食指捏合 | `pinch` | 静音/取消静音 |
| 无有效手势 | `none` | 不执行命令 |

置信度默认低于 `0.6` 的识别结果会被忽略，并写入测试记录。相同时间戳、手势和置信度的重复事件不会重复触发命令。

## 项目结构

```text
src/mediapipe_hands_music/
  models.py         共享数据契约
  interfaces.py     三个功能模块的协议接口
  service.py        手势 -> 命令 -> 播放器 -> 界面 -> 日志
  logging_utils.py  CSV 实验记录
  demo.py           无第三方依赖的演示适配器
  main.py           统一入口：auto / demo / real
tests/              单元测试
docs/
  API.md            接口字段、调用顺序和扩展方式
  TEST_PLAN.md      测试用例与实验记录规范
data/
  test_records.csv  实验记录表头
```

## 实验记录

真实联调时，将 `CsvTestLogger` 指向一个 CSV 文件：

```python
from mediapipe_hands_music.logging_utils import CsvTestLogger

logger = CsvTestLogger("data/test_records.csv")
```

每次测试至少记录：测试人、预期手势、识别结果、置信度、命令、是否成功、响应时间和错误信息。字段说明见 [测试计划](docs/TEST_PLAN.md)。

## 协作规则

1. 不要直接向 `main` 推送未测试代码。
2. 新功能使用 `feature/<模块名>` 分支。
3. 修改共享接口前，先提交 Issue 或在工作群中与其他成员确认。
4. 每个模块必须实现对应协议，并至少提供一组单元测试。
5. 不要提交 API 密钥、个人隐私数据或大体积音乐文件。

详见 [贡献指南](CONTRIBUTING.md)。新成员请先阅读 [队友上手指南](docs/TEAMMATE_GUIDE.md)。
