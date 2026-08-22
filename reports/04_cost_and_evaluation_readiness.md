# 成本与评价就绪报告

结论：**PENDING**

当前仅完成合成 Judge 冒烟，正式开发任务尚未运行；不得据此估算主实验预算。

| 门槛 | 状态 | 证据 |
|---|---|---|
| 至少 20 个任务可自动重建完整评价与成本 | PENDING | 尚无 raw 任务结果。 |
| F1 与 evidence 指标可重建 | PENDING | 尚无 raw 任务结果。 |
| 固定 Judge 结果可重建 | PENDING | 尚无 raw 任务结果。 |
| 任务成本观测可重建 | PENDING | 尚无 raw 任务结果。 |
| 模型角色分别统计请求、token、重试和延迟 | PENDING | 开发任务尚未运行；当前仅有角色：judge |
| 单题、单角色成本可重建 | PENDING | 尚无 raw 任务结果。 |
| 实验配置 hash 完整 | PENDING | 缺少配置 hash 证据。 |
| Prompt 版本完整 | PENDING | 缺少 Prompt 版本证据。 |
| raw trace 完整 | PENDING | 缺少 raw trace 证据。 |
| 不填补供应商未返回的 token 或费用 | PASS | 聚合仅保留供应商日志值；缺失 token 显示为未提供，费用不估算。 |

## 按角色观测

| 角色 | 请求数 | Prompt tokens | Completion tokens | 重试 | 延迟（秒） |
|---|---:|---:|---:|---:|---:|
| judge | 1 | 119 | 21 | 0 | 1.381 |

## 单题、单角色观测

| 任务 | 角色 | 请求数 | Prompt tokens | Completion tokens | 重试 | 延迟（秒） |
|---|---|---:|---:|---:|---:|---:|
| synthetic-judge-smoke-v1 | judge | 1 | 119 | 21 | 0 | 1.381 |

费用：未记录，未根据 token 推算。

## 冻结工作量预检

- LongMemEval：60 题，2901 个 session，29738 个可见 turn。
- LoCoMo：2 个 conversation，304 题，38 个 session，788 个可见 turn。
- 仅 rewrite+keyword 预处理的模型调用下界：5878；尚未包含候选查询、D0—D6、E0—E6、Reader、Reviewer 与 Judge。
