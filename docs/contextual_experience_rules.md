# 任务—环境条件化经验选择与规则演化

当前正式代码路径使用以下固定流程：

```text
ContextState
→ 原始 turn 的 token-aware 分块与混合检索
→ 本地条件规则匹配
→ 一次性最小充分经验集选择
→ 可选的一次集合充分性验证
→ FixedReader
→ 离线 Judge
→ 一次性集合贡献复盘
→ 本地规则验证、合并、版本更新与退役
```

`PointwiseSelector`、`SetConditionedSelector`、`TaskBriefUpdater`、
`PairResolver` 和 `ReflectionWriter` 仅保留为历史结果重放接口，不进入新版正式路径。

## 运行边界

- LongMemEval 60 题开发集与 440 题主测试是两个显式命令。
- 440 题入口要求同一 commit 的完整开发集冻结配置，并要求
  `--allow-main-test`。
- LongMemEval 120 题成员—关系归因要求完整 440 题结果，并要求
  `--allow-attribution`。
- LoCoMo 8 个主测试对话要求同一 commit 的两个开发对话冻结配置，
  并要求 `--allow-main-test`。
- 所有在线任务对象递归拒绝标准答案、官方 evidence、question type、
  category、gold 和 Judge 字段。
- Prompt 与响应使用自然语言 Markdown；JSON/JSONL 仅用于配置、缓存、
  追踪、恢复与结果统计。

## 正式入口

以下命令只说明入口，不会由其他脚本自动串联：

```powershell
python -m experiments.build_locomo_conditional_transfer_manifest

python -m experiments.run_longmemeval_contextual_set `
  --split development `
  --mragent-baseline <frozen-independent-mragent.json>

python -m experiments.run_longmemeval_contextual_set `
  --freeze-completed-development

python -m experiments.run_longmemeval_contextual_set `
  --split main_test `
  --mragent-baseline <frozen-independent-mragent.json> `
  --allow-main-test

python -m experiments.run_relation_attribution --allow-attribution

python -m experiments.run_locomo_conditional_rules --split development
python -m experiments.run_locomo_conditional_rules --freeze-completed-development
python -m experiments.run_locomo_conditional_rules `
  --split main_test --allow-main-test
```

API 密钥只从本地环境读取，不写入配置、缓存、报告或 Git 历史。

## 正式报告

只有完整正式结果进入以下四份报告：

- `reports/LongMemEval_任务环境条件化集合选择.md`
- `reports/LongMemEval_成员关系归因与消融.md`
- `reports/LoCoMo_条件化使用规则与迁移.md`
- `reports/跨数据集消融与结论.md`

旧逐候选运行保留原始文件，但协议标记为
`legacy_sequential_selector`，不得与新版结果合并。
