# 手势识别：左挥误判修复

承接 PR #1（`dcd8ee3c`）。本文档说明 `gesture_mediapipe.py` 在本轮实测中暴露的
三个问题、对应改动、验证数据与已知取舍。

测试环境：Windows 11、Python 3.11.9、mediapipe 1.3.0、确认手势模型
`hand_landmarker.task`（sha256 `fbc2a300…cde1`）；单摄像头 30fps；
测试人固定为成员四，手距 40–50 cm，与摄像头齐平。

## 一、问题

PR #1 原版左挥实测 11/20，最突出的失败是**「向左挥被识别成五指张开」**。
用 `--diagnostics` 落盘的逐帧轨迹定位到三个独立根因，不是单一参数问题。

### 1. 慢速横移被判成静止

`detect()` 判"手是否静止"用的是保持窗口内 x/y 的**峰谷跨度**（`> 0.04` 才拦）。
速度低于约 0.114/s 的横移峰谷跨度不足 0.04，于是被当成静止张开，
`hold_seconds` 一到就发 `open_palm`——这是"左挥变张开"的主因。

> 证据：一轮 1428 帧的左挥里 `too_small` 占 93.1%，`motion=swipe` 仅 11 帧（0.8%）。

### 2. `swipe_distance = 0.12` 对真人偏高

真人左挥净位移分布在 0.056–0.14，0.12 只放过中位数以上的动作。
同批数据里静止张开的 `|dx|` p90 仅 0.0235、max 0.0715，门槛有下探空间。

### 3. 手性标签在挥动中抖动，否决掉有效 swipe

`_track_hand()` 要求标签稳定，但 MediaPipe 在同一次挥动中会连续多帧在
Left/Right 之间反复改判。实测某次挥动 `dx=-0.138`、速度 0.63、连续 4 帧已判
`motion=swipe`，却因 `hand_stable=False` 被 `and hand_stable` 拦下，最终 no_event。

这不等于"换手"：真换手是**变一次然后保持**，必须继续拦。

### 4. 降到 0.06 后新出现的副作用

门槛放宽后"挥完收手"的反向回摆也够 0.06，被当成反向命令发出，
表现为「切一首歌后立刻切回去」。

## 二、改动

| # | 位置 | 改动 |
|---|---|---|
| 1 | `GestureConfig.swipe_distance` | `0.12 → 0.06` |
| 2 | `GestureConfig.static_motion_distance`（新增） | `0.015`，静止判定增加"净位移"维度 |
| 3 | `GestureConfig.failed_swipe_span`（新增） | `0.12`，把"失败挥动压制静态"的跨度与原 `swipe_distance` 解耦 |
| 4 | `GestureConfig.reversal_block_seconds`（新增）+ `_is_reversal_return()` | `1.50`，挥完收手的反向回摆不算新命令 |
| 5 | `detect()` 静止分支 | 增加 `drifting` 拦截：净位移 > 0.015 **且** 净位移 > 路径长度 60% |
| 6 | `_label_flicker()`（新增） | 0.30 s 内标签变化 ≥3 次视为分类噪声 |
| 7 | swipe 发射条件 | `and hand_stable` → `and (hand_stable or self._label_flicker(now))` |

关于 #4：`failed_swipe_span` 之所以要独立，是因为它原本直接复用 `swipe_distance`。
只改 `swipe_distance` 会把这道压制门槛一起降到 0.06，导致正常静止张开也被压制、
发不出 `open_palm`。

关于 #5：只比首尾净位移会把来回抖动（±0.01）也误判成漂移，因此同时要求单调性
——净位移需超过路径长度的 60%。单向缓移被拦，反复抖动被抵消。

### 为什么不动 `swipe_speed`

试过 `0.25 → 0.20`：能让 0.14 位移 / 0.6 s 的动作通过，但同时把"手以 0.2/s
匀速横移"判成 swipe，`test_failed_horizontal_swipe_has_static_suppression_tail`
当场失败。速度门槛是"慢慢挪手不要切歌"的唯一防线，保留原值；位移门槛才是可安全
放宽的那一个。

## 三、实测

`python tests/manual_gesture_check.py --gesture swipe_left --trials 20 --seconds 6 --diagnostics --preview`

同一测试人、同一环境、每轮 20 次：

| 轮次 | 改动 | 正确 | 额外事件 | 无事件 | 方向错 |
|---|---|---|---|---|---|
| A | `0.08` + drifting | 12/20 (60%) | 2 | 3 | 3 |
| B | A + `0.06` + 标签抖动 | 16/20 (80%) | 3 | 0 | 1 |
| C | B + 回摆抑制 | **18/20 (90%)** | **0** | 1 | 1 |

C 轮剩余 2 次失败均为测试动作问题，非算法缺陷：

- 一次全程最大位移仅 0.048，挥动幅度不足，手停下后按静止张开计。
- 一次起手先向右划弧 0.076，被判 `swipe_right`（起手方向即为反向）。

额外事件 2 → 3 → 0 是本轮最有价值的部分：这类失败在真实使用中表现为
"切一首歌后立刻又切回去"，比不响应更影响体验。

## 四、方向对称性

`_swipe()` 只用 `dx` 的符号区分左右，`_is_reversal_return()` 用方向取反判断，
所有新增门槛都是标量，因此改动对右挥同样生效，无需额外分支。

合成轨迹逐项对照（同一幅度/时长，左右各跑一次）：

| 位移 / 时长 | 右挥 | 左挥 |
|---|---|---|
| 0.20 / 0.35 s | `swipe_right` | `swipe_left` |
| 0.10 / 0.35 s | `swipe_right` | `swipe_left` |
| 0.07 / 0.30 s | `swipe_right` | `swipe_left` |
| 0.06 / 0.30 s | 无事件 | 无事件 |
| 0.12 / 0.70 s（匀速慢拖） | 无事件 | 无事件 |

右挥后向左回摆 0.060 / 0.078 只出 `swipe_right`；反向走到 0.20、或超过 1.5 s
再动，两个事件都出。静止张开只出 `open_palm`，±0.02 抖动不触发。

## 五、测试

新增 `tests/test_gesture_swipe_fix.py`，10 条，锁定两件事：新门槛生效，
以及原有防线不被拆掉。

| 组 | 覆盖 |
|---|---|
| `RelaxedDistanceTests` | 0.07 小幅左右挥可识别；左右判定对称 |
| `SlowStrokeTests` | 0.12 / 0.70 s 匀速横移不切歌；慢速漂移不退化 `open_palm` |
| `PullBackTests` | 收手回摆不触发；真反向 0.20 仍触发；超窗仍触发 |
| `RestingPalmTests` | 静止张开仍出 `open_palm`；±0.02 抖动不出 swipe |

```
python -m unittest discover -s tests -p "test_*.py"
Ran 145 tests ... OK
```

成员一的 `test_failed_horizontal_swipe_has_static_suppression_tail` 与
`test_removing_or_closing_hand_rearms_swipe` 均未修改、仍然通过。

## 六、已知限制

1. **0.6 s 以上、接近匀速的慢拖仍不识别。** 要救它必须把 `swipe_speed` 降到
   0.20 以下，而那会破坏"慢移不切歌"的防线。归因为动作不规范，操作时半秒内挥完。
2. **起手先往反方向划弧会多发一次事件。** 属于动作问题，测试时抬手直接向目标方向起。
3. **`reversal_block_seconds = 1.50` 是时间窗口型启发式。** 若用户刻意在 1.5 s 内
   反向挥一个大动作，仍会正常触发（反向幅度需 ≥0.12），不影响真实操作。
