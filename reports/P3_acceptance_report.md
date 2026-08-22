# P3 验收报告

结论：**PENDING**

所有关键门槛通过并完成人工审阅前，主测试入口必须保持关闭。

| 门槛 | 状态 | 证据 |
|---|---|---|
| P3 全部单元测试和集成测试通过 | PASS | 2026-08-22 本地全仓回归 116 passed；compileall、uv pip check 与 git diff check 通过。 |
| 核心代码无数据集分支 | PASS | experience_control 的 core/task/selection/feedback/audit/evaluation/reader 算法目录扫描 longmemeval\|locomo 为 0；数据集专用编排只在 experiments 和 adapters。 |
| 原始 MRAgent 路径仍可运行 | PASS | test_original_answer_question_does_not_depend_on_new_candidate_method 通过；P0 上游缓存与原始入口未被经验控制器替换。 |
| 大模型自然语言输出最终解析率 100% | PENDING | 缺少 raw 验收证据。 |
| 选择预算、组合预算和重试预算均生效 | PASS | 单元与集成测试覆盖最大候选数、经验条数、fixed-token-budget-v1 上限、模型调用上限、Top-4/最多 6 对、最多 2 次解析重试和 D5/D6 实际等调用约束。 |
| Reader 只见最终经验 | PASS | FixedReader Prompt 只接收最终 bundle，未知引用被过滤；测试验证 retrieval score、Selector 理由和未选经验不进入 Reader。 |
| Reviewer 只在结果产生后运行 | PASS | LoCoMo 编排固定 Reader→当前题 eval label→Judge→Reviewer→Reflection；集成测试逐事件断言时序。 |
| sidecar 不修改原始事实 | PASS | 所有写回仅进入 SidecarStore 的版本 JSONL 与关系 SQLite；测试比较写回前后 MemoryBundle 原始事实与来源完全一致。 |
| 主要类型均存在有效候选 | PENDING | 缺少 raw 验收证据。 |
| 候选池内存在可恢复任务 | PENDING | 缺少 raw 验收证据。 |
| candidate oracle 明显高于普通 Top-K 或形成足够可恢复案例 | PENDING | 缺少 raw 验收证据。 |
| LoCoMo 已知漏召回原因已定位和记录 | PASS | 目标 evidence bundle 的完整融合排名为 28/346，超过 candidate_k=12；rewrite 与 aggregation 均成功，失败阶段为最终融合排序。 |
| 并非所有候选都被纳入 | PENDING | 缺少 raw 验收证据。 |
| 并非所有候选都被排除 | PENDING | 缺少 raw 验收证据。 |
| Pair 不对所有任务触发 | PENDING | 缺少 raw 验收证据。 |
| Pair 并非从不触发 | PENDING | 缺少 raw 验收证据。 |
| Reader 未大量忽略选中经验 | PENDING | 缺少 raw 验收证据。 |
| 选择结果不完全由候选顺序决定 | PENDING | 缺少 raw 验收证据。 |
| 每条已选经验有唯一三分类结果 | PASS | ContributionReviewer 只接受有帮助/无明显作用/造成误导，并要求输出 ID 与最终已选集合一一对应、无重复。 |
| 复盘结果可被审计程序读取 | PASS | 删除、添加、单条与组合重放均输出结构化 InterventionResult；贡献标签可与删除派生标签计算一致率及多数类/随机基线。 |
| 开发审计优于多数类或随机基线 | PENDING | 缺少 raw 验收证据。 |
| 复盘一致性不足时自动写回保持禁用 | PASS | LongMemEval 默认不写回；LoCoMo 只有显式 E2/E3/E4/E6 配置写回，P3 未运行审计前不会自动启用主实验写回。 |
| 已获得单题、单角色实际请求、token 和延迟 | PENDING | 缺少 raw 验收证据。 |
| 可估算正式主实验预算 | PENDING | 缺少 raw 验收证据。 |
| 主实验配置不会触发无界调用 | PASS | SelectionConfig 固定最大候选、模型调用、Pair 组数和解析重试；440 题与 8 个测试 conversation 入口在 P3 人工审阅前硬拒绝。 |

本报告仅由本地 append-only JSONL 证据重建；PENDING 不视为通过。
