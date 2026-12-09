# MediaPipe Hands 手势音乐播放器：队友上手指南

> 适用对象：成员一（手势识别）、成员二（音乐播放）、成员三（图形界面）、成员四（集成与测试）。  
> 项目仓库：https://github.com/serein-liusihan/mediapipe-hands-music  
> 当前阶段：先完成四个核心手势的最小可用版本，再逐步扩展功能。

## 1. 项目目标

用摄像头识别手势，控制电脑上的音乐播放器，并实时显示识别结果和播放状态。

第一版必须跑通以下完整链路：

```text
摄像头画面
  → MediaPipe 识别手势
  → 手势转换为播放器命令
  → 音乐播放器执行命令
  → 图形界面显示结果
  → 系统记录测试数据
```

第一版核心手势：

| 手势 | 功能 |
|---|---|
| 五指张开 | 播放；正在播放时暂停 |
| 向左挥动 | 上一首 |
| 向右挥动 | 下一首 |
| 拇指与食指捏合 | 静音 / 取消静音 |

**第一原则：先跑通完整链路，再增加手势、美化界面或扩展功能。**

---

## 2. 仓库结构与当前进度

```text
mediapipe-hands-music/
├── src/mediapipe_hands_music/
│   ├── models.py          # 全员共用的数据结构
│   ├── interfaces.py      # 三个功能模块的接口
│   ├── service.py         # 成员四：集成逻辑
│   ├── logging_utils.py   # 成员四：CSV 测试记录
│   ├── demo.py            # 无硬件演示
│   └── main.py            # 演示入口
├── tests/                 # 单元测试
├── docs/
│   ├── API.md             # 接口字段说明
│   ├── TEST_PLAN.md       # 测试计划
│   └── TEAMMATE_GUIDE.md  # 本手册
├── data/
│   └── test_records.csv   # 实验记录表头
├── examples/
│   └── sample_event.json  # 手势事件示例
├── pyproject.toml
└── README.md
```

当前已经完成：

- [x] 统一数据结构和模块接口
- [x] 手势到播放器命令的集成逻辑
- [x] 低置信度过滤和重复事件去重
- [x] CSV 测试记录模块
- [x] 无摄像头、无音频的演示模式
- [x] 8 项单元测试

尚未完成：

- [ ] 成员一：真实摄像头手势识别
- [ ] 成员二：真实音乐播放器
- [ ] 成员三：真实图形界面
- [ ] 成员四：真实模块端到端联调

---

## 3. 第一次拿到项目怎么做

### 3.1 克隆仓库

打开 Git Bash 或 PowerShell：

```bash
git clone https://github.com/serein-liusihan/mediapipe-hands-music.git
cd mediapipe-hands-music
```

### 3.2 创建虚拟环境

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

Git Bash：

```bash
python -m venv .venv
source .venv/Scripts/activate
python -m pip install --upgrade pip
python -m pip install -e .
```

如果 PowerShell 禁止运行激活脚本，可临时执行：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### 3.3 安装手势识别依赖

成员一必须安装：

```bash
python -m pip install -e ".[vision]"
```

其他成员如果暂时不运行摄像头，可以先不安装。

### 3.4 验证基础项目

```bash
python -m mediapipe_hands_music.main
python -m unittest discover -s tests -v
```

预期结果：

- 演示程序输出 `play`、`pause`、`next`、`previous`、`toggle_mute` 等命令；
- 测试显示 `Ran 8 tests` 且结果为 `OK`。

如果基础测试都无法通过，先修复环境问题，不要开始写自己的模块。

---

## 4. 四人分工

| 成员 | 负责模块 | 主要文件 | 第一版交付标准 |
|---|---|---|---|
| 成员一 | 摄像头与手势识别 | 新增 `gesture_mediapipe.py` | 能输出四种手势、置信度和时间戳 |
| 成员二 | 音乐播放器 | 新增 `player_local.py` | 能执行播放、暂停、上下首、静音 |
| 成员三 | 图形界面 | 新增 `ui_desktop.py` | 能显示手势、播放状态、歌曲和错误 |
| 成员四 | 集成、测试、数据 | `service.py`、`tests/`、`data/` | 完整链路可运行，测试数据可统计 |

### 成员一：手势识别

你需要实现：

```python
class GestureRecognizer:
    def start(self) -> None: ...
    def read_event(self) -> GestureEvent: ...
    def stop(self) -> None: ...
```

要求：

1. 使用 MediaPipe Hands 检测手部关键点；
2. 至少识别 `open_palm`、`swipe_left`、`swipe_right`、`pinch`；
3. 每次返回一个 `GestureEvent`；
4. 未检测到手时返回 `GestureType.NONE`；
5. 停止时释放摄像头；
6. 不要把音乐播放或界面代码写进手势模块。

### 成员二：音乐播放器

你需要实现：

```python
class PlayerController:
    def start(self) -> None: ...
    def execute(self, command: PlayerCommand) -> PlayerStatus: ...
    def get_status(self) -> PlayerStatus: ...
    def stop(self) -> None: ...
```

要求：

1. 支持 `play`、`pause`、`next`、`previous`、`toggle_mute`；
2. 返回当前播放状态、歌曲名称、音量、是否静音；
3. 音频文件不存在时要返回失败状态，不能直接导致程序崩溃；
4. 音频文件不要提交到 Git 仓库；
5. 不要在播放器模块中调用摄像头或界面。

### 成员三：图形界面

你需要实现：

```python
class UIInterface:
    def start(self) -> None: ...
    def render(self, snapshot: UISnapshot) -> None: ...
    def is_running(self) -> bool: ...
    def stop(self) -> None: ...
```

界面至少显示：

- 当前识别手势；
- 识别置信度；
- 是否正在播放；
- 当前歌曲名称；
- 是否静音；
- 最近一条提示或错误信息。

### 成员四：集成与测试

成员四负责：

1. 维护统一接口；
2. 把三个模块接入 `GestureMusicService`；
3. 编写集成测试和异常测试；
4. 记录识别次数、正确次数、命令成功率和响应时间；
5. 每天汇总联调问题；
6. 整理最终报告、测试数据和演示材料。

---

## 5. 统一接口：所有人必须遵守

接口文件：

```text
src/mediapipe_hands_music/models.py
src/mediapipe_hands_music/interfaces.py
```

**不要自行修改共享字段名。需要新增字段时，先通知成员四。**

### 5.1 手势事件 GestureEvent

成员一输出：

```python
GestureEvent(
    gesture=GestureType.SWIPE_RIGHT,
    confidence=0.93,
    timestamp="2026-12-09T08:20:00.000+00:00",
    handedness="Right",
)
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `gesture` | `GestureType` | 手势枚举 |
| `confidence` | `float` | 0.0～1.0 |
| `timestamp` | `str` | 时间戳，必须是唯一字符串 |
| `handedness` | `str 或 None` | 左右手，可选 |

重要：`timestamp` 必须随新事件变化。集成层使用时间戳去重，避免同一姿势重复发送命令。

### 5.2 播放器命令 PlayerCommand

集成层发送给成员二：

```python
PlayerCommand(
    command=MusicCommand.NEXT,
    source_event=gesture_event,
    command_id="自动生成的唯一ID",
)
```

成员二只需要根据 `command` 执行操作，并返回 `PlayerStatus`。

### 5.3 播放器状态 PlayerStatus

| 字段 | 类型 | 说明 |
|---|---|---|
| `is_playing` | `bool` | 是否正在播放 |
| `is_muted` | `bool` | 是否静音 |
| `track_index` | `int` | 当前歌曲索引 |
| `track_name` | `str` | 当前歌曲名称 |
| `volume` | `float` | 0.0～1.0 |
| `last_command` | `MusicCommand` | 最近执行的命令 |
| `success` | `bool` | 是否执行成功 |
| `error` | `str` | 错误信息 |

### 5.4 界面状态 UISnapshot

成员三通过 `render(snapshot)` 接收：

```python
snapshot.gesture       # 当前手势
snapshot.confidence    # 置信度
snapshot.player        # PlayerStatus
snapshot.message       # 提示或错误信息
```

---

## 6. Git 协作规则

### 6.1 分支命名

| 成员 | 分支 |
|---|---|
| 成员一 | `feature/gesture` |
| 成员二 | `feature/player` |
| 成员三 | `feature/ui` |
| 成员四 | `feature/integration-tests` |

开始开发前：

```bash
git checkout main
git pull origin main
git checkout -b feature/gesture
```

成员二、三、四把分支名替换成自己的分支。

### 6.2 提交信息格式

```text
<类型>(<模块>): <说明>
```

示例：

```text
feat(gesture): 实现向右挥动识别
fix(player): 修复静音状态没有同步的问题
test(integration): 新增低置信度过滤测试
docs(api): 更新播放器状态字段
```

### 6.3 提交前必须检查

```bash
python -m unittest discover -s tests -v
```

然后提交：

```bash
git add .
git commit -m "feat(gesture): 实现向右挥动识别"
git push -u origin feature/gesture
```

### 6.4 合并到 main

1. 在自己的分支完成开发和测试；
2. 推送分支；
3. 在 GitHub 创建 Pull Request；
4. 至少让一名其他成员检查；
5. 测试通过后合并到 `main`。

**不要直接向 main 推送未测试代码。**

---

## 7. 每天怎么协作

每天开始前：

1. 拉取最新 main；
2. 确认自己昨天的代码是否已合并；
3. 明确今天唯一必须完成的功能；
4. 如果接口有变化，先更新文档和测试。

每天结束前：

1. 提交并推送代码；
2. 在群里说明完成了什么；
3. 说明当前是否能运行；
4. 列出遇到的问题和需要谁协助；
5. 更新测试记录。

每日汇报模板：

```text
【成员X 12月X日汇报】
1. 今天完成：
2. 当前可运行状态：
3. 通过的测试：
4. 遇到的问题：
5. 明天计划：
6. 需要协助：
```

---

## 8. 测试与数据记录

测试计划见 `docs/TEST_PLAN.md`。

成员四每次联调记录：

| 字段 | 内容 |
|---|---|
| 测试人 | 谁执行的测试 |
| 预期手势 | 本来想做的动作 |
| 识别结果 | 系统实际识别的手势 |
| 置信度 | 模型输出置信度 |
| 是否正确 | 识别结果是否等于预期 |
| 命令 | 实际发送给播放器的命令 |
| 命令是否成功 | 播放器是否完成操作 |
| 响应时间 | 从识别到执行完成的毫秒数 |
| 错误信息 | 失败时的具体错误 |
| 备注 | 光照、距离、角度、误触等 |

统计指标：

```text
手势识别准确率 = 识别正确次数 / 有效测试总次数
命令执行成功率 = 命令执行成功次数 / 已发送命令总数
平均响应时间 = 成功命令响应时间的平均值
```

---

## 9. 常见问题

### 9.1 摄像头打不开

检查：

- 是否允许 Python/终端访问摄像头；
- 摄像头是否被微信、会议软件或其他程序占用；
- 设备管理器中摄像头是否正常；
- `cv2.VideoCapture(0)` 是否能读取画面。

### 9.2 MediaPipe 安装失败

优先检查：

- Python 版本是否为 3.10～3.12；
- 是否在虚拟环境中安装；
- 是否需要升级 pip；
- 网络是否能访问 PyPI。

### 9.3 手势识别不稳定

优先调整：

- 手与摄像头的距离；
- 光照条件；
- 手是否完整出现在画面中；
- 置信度阈值；
- 挥动方向判定逻辑。

不要一开始就增加复杂模型，先排除环境和特征定义问题。

### 9.4 播放器没有声音

检查：

- 系统是否静音；
- 应用是否选择了正确音频输出设备；
- 音频文件路径是否正确；
- 文件格式是否受当前播放库支持；
- 播放器返回的 `success` 和 `error`。

### 9.5 界面没有更新

检查：

- `render()` 是否被持续调用；
- `UISnapshot` 是否包含最新状态；
- 界面是否在主线程更新；
- 是否频繁创建新窗口，而不是更新现有控件。

### 9.6 Git 推送失败

先确认：

```bash
git remote -v
git status
git branch -vv
```

如果提示远程历史不同，不要直接强推。先联系成员四，保留本地分支后再同步远程历史。

---

## 10. 第一版完成标准

只有同时满足以下条件，才算第一版完成：

- [ ] 摄像头能稳定打开并释放；
- [ ] 四种核心手势都能识别；
- [ ] 五指张开可以播放和暂停；
- [ ] 向左挥动切换上一首；
- [ ] 向右挥动切换下一首；
- [ ] 捏合可以静音和取消静音；
- [ ] 播放器状态能同步到界面；
- [ ] 未检测到手时不会误触发；
- [ ] 低置信度结果会被忽略；
- [ ] 播放器异常不会导致整个程序崩溃；
- [ ] 全部单元测试通过；
- [ ] 至少完成一轮四种手势各 20 次的测试；
- [ ] 能连续运行 10 分钟不出现未处理异常；
- [ ] README 中的启动步骤在实际电脑上验证通过。

---

## 11. 最后提醒

1. **先跑通，再扩展。**
2. **先统一接口，再各自开发。**
3. **每天都要能运行、能提交、能汇报。**
4. **不要把摄像头、播放器、界面代码混在一个文件里。**
5. **不要提交密钥、个人隐私、大体积音频和模型权重。**
6. **遇到接口问题先问成员四，不要自行改共享字段。**
