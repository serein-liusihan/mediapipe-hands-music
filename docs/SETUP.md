# 开发环境与安装说明

本文件记录本项目跑通真实界面与摄像头所需的完整环境准备步骤，可直接用于实验报告 **Development Environment** 章节，也供队友复现环境。

## 1. Python 版本要求（关键）

**必须使用 Python 3.11 或带 tkinter 的发行版。** 图形界面模块（`ui_desktop.py`）基于 Tkinter，而 Tkinter 随 Python 安装包提供，**不能通过 pip 单独安装**。

本机实测：

| 解释器 | 版本 | tkinter | 可否运行界面 |
|---|---|---|---|
| 内置解释器 | 3.13.12 | ❌ 缺失且无法补装 | ❌ |
| 系统安装版 | 3.11.9 | ✅ 8.6 | ✅ |

检查命令：

```powershell
python -c "import tkinter; print('tkinter', tkinter.TkVersion)"
```

能打印版本号才可继续；报 `ModuleNotFoundError` 时请换用带 tkinter 的 Python。

## 2. 创建虚拟环境

```powershell
cd "<项目根目录>"
python -m venv .venv311
```

## 3. 安装依赖

四种运行档位，按需要选择。

### 3.1 最小可跑（无界面、无声音，跑单元测试）

只依赖标准库：

```powershell
python -m unittest discover -s tests
```

### 3.2 界面 + 播放（推荐日常开发）

```powershell
.\.venv311\Scripts\python.exe -m pip install pygame numpy
```

- `pygame`：真实音频播放（成员二模块）
- `numpy`：把 OpenCV 的 BGR 帧转换为界面可显示的图像

### 3.3 完整（含摄像头手势识别，最终演示）

```powershell
.\.venv311\Scripts\python.exe -m pip install mediapipe opencv-python
```

约 100 MB。`mediapipe` 提供手部关键点检测，`opencv-python` 负责摄像头采集与画面绘制。

## 4. 镜像源选择

本机实测结果：

| 源 | 结果 |
|---|---|
| `https://pypi.tuna.tsinghua.edu.cn/simple` | numpy 对部分 Python 版本报 `from versions: none` |
| `https://pypi.org/simple` | 正常，但走代理时较慢 |

建议：先试清华镜像，失败则加 `-i https://pypi.org/simple`。

```powershell
# 镜像失败时回退官方源
.\.venv311\Scripts\python.exe -m pip install numpy -i https://pypi.org/simple --timeout 180
```

## 5. 音乐目录

播放器读取项目根目录下的 `music/` 文件夹，支持 `.mp3`、`.wav`、`.ogg`。

```powershell
mkdir music
```

把音频文件放进去即可，**不要提交到仓库**（`.gitignore` 已忽略 `music/`）。

仓库中提供三首用于开发的测试音频（各 20 秒，不同调式，便于听出切歌）：

| 文件 | 说明 |
|---|---|
| `test-01-c-major.wav` | C 大调琶音 |
| `test-02-a-minor.wav` | A 小调，明显更低 |
| `test-03-pentatonic.wav` | 五声音阶 |

演示前建议替换为真实歌曲，文件名会显示在界面"播放器状态"卡片的曲名位置。

## 6. 启动方式

```powershell
$env:PYTHONPATH="src"

# 无硬件演示（合成手势 + 合成画面）
.\.venv311\Scripts\python.exe -m mediapipe_hands_music.main --demo

# 自检：检查缺哪些依赖或配置，不打开摄像头
.\.venv311\Scripts\python.exe -m mediapipe_hands_music.main --check

# 自动模式：真实模块齐全则走真实链路，否则降级演示
.\.venv311\Scripts\python.exe -m mediapipe_hands_music.main

# 完整运行（三模块合并后）
.\.venv311\Scripts\python.exe -m mediapipe_hands_music.main --real --seconds 60 --tester "张三" --log data/test_records.csv
```

单独查看界面：

```powershell
.\.venv311\Scripts\python.exe -m mediapipe_hands_music.ui_desktop
```

## 7. 验证环境是否正常

```powershell
# 全部测试（无摄像头依赖）
.\.venv311\Scripts\python.exe -m unittest discover -s tests

# 依赖与配置自检
.\.venv311\Scripts\python.exe -m mediapipe_hands_music.main --check
```

`--check` 会逐项报告缺失内容，例如：

```text
[check] 失败：缺少 mediapipe，请安装可选依赖 [vision]
[check] 失败：缺少 cv2，请安装可选依赖 [vision]
[check] 失败：手势模块 gesture_mediapipe.py 尚未合并
[check] 失败：音乐目录不存在：music
```

四项全部通过，说明已具备真实摄像头运行条件。

## 8. 常见问题

| 现象 | 原因与处理 |
|---|---|
| `No module named 'tkinter'` | 当前 Python 不含 Tk。换用系统安装版 Python 3.11，或安装时勾选 tcl/tk |
| `No module named 'pygame'` | 未装音频依赖，见 3.2；或虚拟环境选错 |
| 界面能开但摄像头区域一直空白 | 没有帧传入。检查手势模块是否已合并、`GestureEvent.frame` 是否填写 |
| `pygame.error: WASAPI can't initialize audio client` | 没有可用音频设备或被占用。关闭其他播放器后重试 |
| `mediapipe` 安装失败 | 检查 Python 版本（3.13 部分轮询未覆盖），或换官方源 |
| 摄像头被占用 | 关闭微信、腾讯会议、相机等占用摄像头的程序 |
| 切歌没有声音但状态在变 | `music/` 为空或格式不支持；支持的扩展名是 `.mp3/.wav/.ogg` |

## 9. 环境信息记录（用于实验报告）

| 项目 | 值 |
|---|---|
| 操作系统 | Windows |
| Python（界面/播放） | 3.11.9，Tk 8.6 |
| pygame | 2.6.1（SDL 2.28.4） |
| numpy | 2.4.6 |
| 测试音频 | 3 × WAV，22050 Hz，单声道，20 秒 |
