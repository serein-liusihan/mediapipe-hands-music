# MediaPipe Hands 手势音乐播放器

基于 MediaPipe Hands 的手势识别音乐播放器课程项目。本仓库先建立统一的模块接口、集成流程、测试用例和实验记录格式，后续由三名成员分别实现手势识别、音乐播放和图形界面。

## 当前状态

- [x] 统一数据接口与集成流程
- [x] 无依赖演示模式
- [x] 单元测试与 CSV 实验记录
- [ ] MediaPipe 摄像头手势识别适配器（成员一）
- [x] 本地音乐播放器适配器（成员二）
- [ ] 图形界面适配器（成员三）
- [ ] 真实摄像头端到端联调（成员四）

## 环境要求

- Python 3.10 或更高版本
- 当前基础框架和测试仅使用 Python 标准库
- 真实手势识别还需要可选依赖：

```bash
python -m pip install -e ".[vision]"
python -m pip install -e ".[audio]"
```

## 快速开始

```bash
# 安装基础包（editable 模式）
python -m pip install -e .

# 运行无摄像头、无音频硬件的集成演示
python -m mediapipe_hands_music.main

# 运行全部单元测试
python -m unittest discover -s tests -v
```

如果不想安装包，也可以在项目根目录执行：

```bash
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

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
  main.py           演示入口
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
