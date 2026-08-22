# P0—P2 验收报告

日期：2026-08-22  
分支：`codex/experience-control-p0-p2`  
上游：MRAgent `7441506db984b7c4da32e8dbeb2527f2e351270a`

## 验收结论

| 阶段 | 状态 | 核心证据 |
|---|---|---|
| P0 原始 MRAgent 基线 | PASS | 两个官方数据各 2 个样本；4 条原始结果；上游 loader 可读取；缓存行数完整 |
| P1 公共对象与后端适配 | PASS | 单一公共对象格式、唯一 `MRAgentMemoryBackend`、两数据集真实 bundle 均可回溯原始 turn |
| P2 候选池与固定 Reader | PASS（工程） | 两个 12 项候选池先冻结后读取；全部可回溯；Reader 只见各 4 个选中 bundle |

P3—P6、Pointwise、Set-conditioned、Pair、贡献复盘、反思写回、干预审计和全量实验均未启动。

## P0：上游跑通

- 官方 LongMemEval-S cleaned SHA-256：`d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442`。
- 官方 LoCoMo 10 SHA-256：`79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4`。
- Chat：`deepseek-ai/DeepSeek-V4-Flash`；temperature 0.1；embedding：`BAAI/bge-m3`。
- LongMemEval 原始模式固定为 `upstream_user_only`、`lm_batch=1`；`full` 模式已实现并有 assistant turn 入图测试，但未冒充上游基线。
- 原始 loader 读取计数为 LongMemEval 1+1、LoCoMo 2；四条 prediction 均非空且非 `ERROR`。小样本离线 token F1 为 1.0、0.0、1.0、1.0，仅作格式与坏例检查。
- P0 最终进度 manifest 为 100%，成功恢复序列耗时 1,611.312 秒。失败尝试全部留在 `runs/p0/failed_attempts/` 或 `runs/p0/` 原始日志中。

## P1：公共核心与唯一后端

- `experience_control` 提供 `TaskBrief`、`MemoryBundle`、`CandidatePool`、Markdown 渲染、固定 Reader、不可变候选池和版本化 sidecar。
- LongMemEval 与 LoCoMo 只实现数据读取、任务/可见范围、eval-only 标签和 MRAgent 记录适配；没有选择、组合、复盘或反思代码。
- 仓库仅有一个 `MRAgentMemoryBackend` 类；核心目录对 `longmemeval|locomo|finance` 的代码扫描为 0。
- 两个真实 P0 缓存均通过同一后端生成相同字段的 `MemoryBundle`，且 `source_turn_ids` 与 `source_texts` 非空。
- SidecarStore 只追加版本、使用说明、优先级和 `combine_with` / `prefer_over` / `avoid_for` 关系，不改原始事实图。

## P2：冻结候选与 Reader 隔离

- online-only 输入递归扫描未发现 `answer`、official evidence、`question_type/category`、gold 或 Judge 字段。
- 候选接口只接收 question、question embedding、date 和 K；固定融合使用 graph、time、embedding、topic、key/tag。
- LongMemEval 候选池：`runs/candidate_pools/LM/be6fada9ad6fb3ff.json`，12 项，SHA-256 `8d0d19fe6a9015a8d67c51f45c4ab1dbfc2a781661ff4754351aff53e7a52c97`。
- LoCoMo 候选池：`runs/candidate_pools/locomo/b46803a63d2510a7.json`，12 项，SHA-256 `7d5699aae08be70ba08a6b6860b042bc3e934270c7e4d745818200ddef0e27ba`。
- 两个池均先原子冻结、再 reload、最后把前 4 个 bundle 交给固定 Reader；Reader Prompt 不包含 retrieval score、选择理由或评价标签。
- 模型侧新增交互均为自然语言 Markdown；JSON/JSONL 只承担缓存、结果、日志与重放。

冻结后的离线 evidence 审计显示：LongMemEval 命中 `D52:5` 并回答正确；LoCoMo 的 12 项池未命中 `D1:3`，Reader 因此返回信息不足。这是必须保留的 P2 候选召回坏例，不是接口失败，也不支持质量提升结论。

## 自动化验证

- `pytest -q`：30 passed。
- `pytest --cov=experience_control --cov=adapters`：95%。
- `compileall`：通过。
- `uv pip check`：56 个包兼容。
- `git diff --check`：通过。
- 核心数据集分支、适配器算法复制、online 禁用字段、仓库 API key 模式扫描：均无匹配。

## 结论边界与成本

本轮只证明 P0—P2 工程链路、可追溯性、冻结语义和在线标签隔离。没有运行足以检验 H1—H4 的对照、重复实验或统计检验，因此 H1—H4 均未被支持或否定。

API key 仅由进程环境读取，未写入代码、配置、命令参数、日志、manifest 或报告。供应商 token usage 与账单金额未被上游记录，因此不报告推测成本。
