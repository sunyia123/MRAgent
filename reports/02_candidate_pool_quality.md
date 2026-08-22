# P1—P2 公共对象、候选池与固定 Reader 验收报告

日期：2026-08-22  
范围：P1 公共对象/后端适配；P2 候选池/固定 Reader  
性质：工程接口验收，不报告候选质量提升

## 实现边界

| 责任 | 唯一实现位置 | 数据集适配器是否复制 |
|---|---|---|
| `TaskBrief`、`MemoryBundle`、`CandidatePool` | `experience_control/core/models.py` | 否 |
| 自然语言任务与记忆卡片 | `experience_control/rendering/` | 否 |
| 固定 Reader | `experience_control/reader/fixed.py` | 否 |
| 候选池冻结/重放 | `experience_control/storage/candidate_pool_store.py` | 否 |
| 版本化使用说明与关系 | `experience_control/storage/sidecar_store.py` | 否 |
| MRAgent 图事件到 bundle | `adapters/memory/mragent_backend.py` | 唯一后端 |
| 原始数据读取与 eval-only 标签 | `adapters/datasets/` | 仅薄适配 |

LongMemEval 与 LoCoMo 适配器没有选择、组合、复盘、反思或 Reader 实现。`experience_control/core`、`rendering`、`reader`、`storage` 的数据集名称扫描为 0 个匹配。

## P1 验收

- 两个数据适配器均输出同一 `OnlineTask` 类型。
- `MRAgentMemoryBackend` 按原始 `origin` 聚合事件级 bundle；同一 turn 的多个 rewritten events 不重复成为多个工作记忆。
- 每个 bundle 保存 `source_session_ids`、`source_turn_ids` 和 `source_texts`，可回溯 `MemorySystem.raw_text`。
- sidecar 仅追加使用说明、`priority_delta` 和三类关系；原始事实图不被修改。
- LongMemEval 同时支持 `upstream_user_only` 与 `full`；测试确认 `full` 在 loader 和 graph store 中保留 assistant turn。

## P2 验收

- `Agent.retrieve_candidate_events` 的参数中不存在 gold、official evidence、question type 或 Judge 结果。
- 固定融合来源为 graph、time、embedding、topic 和 key/tag；事件级去重后生成 `CandidatePool`。
- `CandidatePoolStore.freeze` 首次原子写入；相同内容可重放，不同内容拒绝覆盖。
- `Agent.answer_with_selected_bundles` 调用公共 `FixedReader`；Reader Prompt 只包含问题和已选记忆卡片，不含 retrieval score、selector 理由、gold、official evidence 或 reviewer 结果。
- 新框架的模型交互使用自然语言 Markdown；JSON 仅用于候选池和验收日志。
- 原始 `answer_question` 保留；测试将新候选接口替换为主动报错后，原始回答路径仍可执行，证明关闭新路径时不存在隐式依赖。

## 实际冻结池与离线审计

| 数据集 | task ID | 候选 / 选中 | 原始回溯 | 冻结后 evidence 审计 | Reader |
|---|---|---:|---|---|---|
| LongMemEval | `be6fada9ad6fb3ff` | 12 / 4 | 12/12 有 source turn 与原文 | 候选与选中均命中 `D52:5` | `Business Administration`，引用 `M-D52:5` |
| LoCoMo | `b46803a63d2510a7` | 12 / 4 | 12/12 有 source turn 与原文 | 候选与选中均未命中 `D1:3` | 返回信息不足，未引用记忆 |

evidence 只在候选池和 Reader 结果已经冻结后用于离线审计，从未进入候选生成、选择或 Reader Prompt。LoCoMo 坏例表明当前固定融合在该题上的候选召回不足；它不影响 P2 接口与隔离验收，但禁止把本阶段写成候选质量提升。

P2 首次直接执行因入口未加入仓库根目录而在模型调用前失败，记录在 `runs/p2/failed_attempts/import_path_20260822T125747/failure.json`。局部修复后新增入口回归测试，再执行成功；失败前没有生成候选池。

## 自动化验收

`python -m pytest -q`：30 passed；`experience_control` 与 `adapters` 行覆盖率合计 95%。覆盖范围包括：

- 公共对象与 Markdown 渲染；
- online/eval 标签隔离；
- P2 online-only 对象的递归禁用字段断言；
- LongMemEval 双 turn policy；
- assistant event 入图；
- bundle 原始 turn 回溯；
- sidecar 版本与关系；
- 候选池冻结不可变；
- Reader 输入隔离；
- P2 候选/Reader 分离；
- 原始回答路径兼容。

## 尚未支持的结论

本阶段没有运行 Pointwise、Set-conditioned、Pair、贡献复盘、反思写回或干预审计，因此不支持 H1—H4 中任何科学结论，也不报告候选召回质量提升。完整实验必须等待 P3 验收后另行启动。
