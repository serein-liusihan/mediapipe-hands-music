# 贡献指南

## 分支策略

- `main`：通过测试、可运行的主分支。
- `feature/gesture`：成员一的手势识别模块。
- `feature/player`：成员二的音乐播放模块。
- `feature/ui`：成员三的图形界面模块。
- `feature/integration-tests`：成员四的集成、测试和文档。

## 提交信息格式

```text
<类型>(<模块>): <简短说明>
```

示例：

```text
feat(gesture): 实现向右挥动识别
fix(player): 修复静音状态未同步问题
test(integration): 补充低置信度过滤测试
docs(api): 更新播放器状态字段
```

类型建议使用：`feat`、`fix`、`test`、`docs`、`refactor`、`chore`。

## 提交前检查

```bash
python -m unittest discover -s tests -v
python -m mediapipe_hands_music.main
```

## 接口变更流程

1. 在群内说明需要新增或修改的字段。
2. 修改 `models.py` 或 `interfaces.py`。
3. 同步更新 `docs/API.md` 和相关测试。
4. 通知其他模块负责人联调。

## 禁止提交

- `.env`、密钥、访问令牌；
- 个人隐私数据；
- 大体积音频、模型权重和虚拟环境；
- 未经测试的临时调试输出。
