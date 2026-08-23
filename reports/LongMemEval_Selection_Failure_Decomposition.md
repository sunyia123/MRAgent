# LongMemEval Selection Failure Decomposition

- 数据：已有 dev48 完整结果（48 题）
- 来源：`runs/scientific/context_confirmation/2abf0aae9788963230dedacd4271ae988032254d/dev48/results.jsonl`
- 本报告只做本地离线统计，未发起模型或 embedding 请求。
- 主口径与运行器一致：有 turn evidence 时按 turn 计算，否则回退到 session evidence；另列纯 turn/session 敏感性对照。
- 多证据题中，Candidate@12 未覆盖全部官方 evidence 即记为召回失败；同时单列零命中与部分命中。

## Evidence Recall

| 集合 | Official Evidence Recall | 任一命中 | 完整覆盖 | 零命中 | 部分覆盖 |
|---|---:|---:|---:|---:|---:|
| Candidate@12 | 82.67% | 43/48 (89.58%) | 35/48 (72.92%) | 5 | 8 |
| Top-4 | 66.11% | 39/48 (81.25%) | 24/48 (50.00%) | 9 | 15 |
| 无 Context Selected | 63.75% | 36/48 (75.00%) | 24/48 (50.00%) | 12 | 12 |
| Context Selected | 64.79% | 36/48 (75.00%) | 25/48 (52.08%) | 12 | 11 |

### Turn/session sensitivity

| 集合 | Turn Evidence Recall (N=45) | Turn 完整覆盖 | Session Evidence Recall (N=48) | Session 完整覆盖 |
|---|---:|---:|---:|---:|
| Candidate@12 | 82.63% | 33/45 (73.33%) | 92.01% | 40/48 (83.33%) |
| Top-4 | 64.96% | 22/45 (48.89%) | 79.69% | 33/48 (68.75%) |
| 无 Context Selected | 65.78% | 23/45 (51.11%) | 74.13% | 31/48 (64.58%) |
| Context Selected | 66.89% | 24/45 (53.33%) | 72.05% | 30/48 (62.50%) |

## 每题唯一主类别

优先级为：召回失败 → 过度压缩 → 选择漏证据 → 选择充分但 Reader 失败 → 有益重排 → 成功压缩。
这样每题只计一次；成功压缩、过度压缩、有益重排另在下一节按定义独立计数。

| 主类别 | 无 Context | 有 Context |
|---|---:|---:|
| 召回失败 | 13 (27.08%) | 13 (27.08%) |
| 过度压缩 | 2 (4.17%) | 1 (2.08%) |
| 选择漏证据 | 9 (18.75%) | 9 (18.75%) |
| 选择充分但 Reader 失败 | 12 (25.00%) | 11 (22.92%) |
| 有益重排 | 2 (4.17%) | 3 (6.25%) |
| 成功压缩 | 10 (20.83%) | 11 (22.92%) |
| 未归入六类 | 0 (0.00%) | 0 (0.00%) |

## 结果变化标签

| 标签 | 无 Context | 有 Context |
|---|---:|---:|
| 成功压缩 | 18 | 19 |
| 过度压缩 | 2 | 1 |
| 有益重排 | 3 | 3 |

## Top-4 正确、Selector 错误专项审计

### 无 Context Selector

- Top-4 正确、Selector 错误：5 题。
- Selector 最终集合删掉了 Top-4 已覆盖的官方 evidence：2/5（40.00%）。
- 删除后官方 evidence recall 实际下降：2/5（40.00%）。

| Task | Top-4 recall | Selector recall | 被删官方 evidence |
|---|---:|---:|---|
| 8550ddae | 1.00 | 0.00 | D6:3 |
| 60d45044 | 1.00 | 1.00 | None |
| gpt4_18c2b244 | 1.00 | 1.00 | None |
| 2133c1b5 | 0.50 | 1.00 | None |
| eaca4986 | 1.00 | 0.00 | D38:4 |
### 有 Context Selector

- Top-4 正确、Selector 错误：4 题。
- Selector 最终集合删掉了 Top-4 已覆盖的官方 evidence：1/4（25.00%）。
- 删除后官方 evidence recall 实际下降：1/4（25.00%）。

| Task | Top-4 recall | Selector recall | 被删官方 evidence |
|---|---:|---:|---|
| 60d45044 | 1.00 | 1.00 | None |
| gpt4_18c2b244 | 1.00 | 1.00 | None |
| 2133c1b5 | 0.50 | 1.00 | None |
| eaca4986 | 1.00 | 0.00 | D38:4 |

## 逐题分解

| Task | 类型 | C@12 R | Top-4 R/J | 无 Context R/J/类别 | 有 Context R/J/类别 |
|---|---|---:|---:|---|---|
| e47becba | single-session-user | 1.00 | 0.50/✓ | 0.50/✓/选择漏证据 | 0.50/✓/选择漏证据 |
| 75499fd8 | single-session-user | 0.00 | 0.00/✗ | 0.00/✗/召回失败 | 0.00/✗/召回失败 |
| 8550ddae | single-session-user | 1.00 | 1.00/✓ | 0.00/✗/过度压缩 | 1.00/✓/成功压缩 |
| 60d45044 | single-session-user | 1.00 | 1.00/✓ | 1.00/✗/选择充分但 Reader 失败 | 1.00/✗/选择充分但 Reader 失败 |
| 86b68151 | single-session-user | 1.00 | 1.00/✓ | 1.00/✓/成功压缩 | 1.00/✓/成功压缩 |
| 577d4d32 | single-session-user | 1.00 | 1.00/✗ | 1.00/✗/选择充分但 Reader 失败 | 1.00/✗/选择充分但 Reader 失败 |
| 15745da0 | single-session-user | 1.00 | 1.00/✗ | 0.00/✗/选择漏证据 | 1.00/✗/选择充分但 Reader 失败 |
| 29f2956b_abs | single-session-user | 1.00 | 1.00/✓ | 0.00/✓/选择漏证据 | 0.00/✓/选择漏证据 |
| gpt4_59c863d7 | multi-session | 0.60 | 0.40/✗ | 0.60/✗/召回失败 | 0.60/✗/召回失败 |
| 2e6d26dc | multi-session | 0.75 | 0.50/✗ | 0.50/✗/召回失败 | 0.50/✗/召回失败 |
| 60472f9c | multi-session | 1.00 | 0.00/✓ | 0.50/✓/选择漏证据 | 0.50/✓/选择漏证据 |
| 60bf93ed_abs | multi-session | 0.50 | 0.50/✓ | 0.00/✓/召回失败 | 0.00/✓/召回失败 |
| 0edc2aef | single-session-preference | 0.00 | 0.00/✗ | 0.00/✗/召回失败 | 0.00/✗/召回失败 |
| 75f70248 | single-session-preference | 1.00 | 1.00/✓ | 1.00/✓/成功压缩 | 1.00/✓/成功压缩 |
| b6025781 | single-session-preference | 1.00 | 1.00/✗ | 1.00/✗/选择充分但 Reader 失败 | 1.00/✓/有益重排 |
| a89d7624 | single-session-preference | 1.00 | 1.00/✗ | 0.50/✗/选择漏证据 | 0.50/✗/选择漏证据 |
| 3c1045c8 | multi-session | 1.00 | 1.00/✗ | 1.00/✗/选择充分但 Reader 失败 | 1.00/✗/选择充分但 Reader 失败 |
| 1c549ce4 | multi-session | 1.00 | 0.50/✗ | 1.00/✓/有益重排 | 0.00/✗/选择漏证据 |
| 61f8c8f8 | multi-session | 1.00 | 0.50/✗ | 1.00/✗/选择充分但 Reader 失败 | 1.00/✗/选择充分但 Reader 失败 |
| a08a253f | multi-session | 0.50 | 0.50/✗ | 0.50/✗/召回失败 | 0.50/✗/召回失败 |
| f0e564bc | multi-session | 1.00 | 0.50/✗ | 1.00/✓/有益重排 | 1.00/✓/有益重排 |
| 8e91e7d9 | multi-session | 1.00 | 0.00/✗ | 0.00/✗/选择漏证据 | 0.00/✗/选择漏证据 |
| efc3f7c2 | multi-session | 0.50 | 0.50/✓ | 0.50/✓/召回失败 | 0.50/✓/召回失败 |
| gpt4_b5700ca9 | temporal-reasoning | 1.00 | 1.00/✗ | 1.00/✗/选择充分但 Reader 失败 | 1.00/✗/选择充分但 Reader 失败 |
| gpt4_18c2b244 | temporal-reasoning | 1.00 | 1.00/✓ | 1.00/✗/选择充分但 Reader 失败 | 1.00/✗/选择充分但 Reader 失败 |
| gpt4_45189cb4 | temporal-reasoning | 0.67 | 0.67/✗ | 0.67/✗/召回失败 | 0.67/✗/召回失败 |
| gpt4_e061b84f | temporal-reasoning | 0.00 | 0.00/✗ | 0.00/✗/召回失败 | 0.00/✗/召回失败 |
| gpt4_e061b84g | temporal-reasoning | 0.00 | 0.00/✗ | 0.00/✗/召回失败 | 0.00/✗/召回失败 |
| gpt4_4929293b | temporal-reasoning | 0.00 | 0.00/✗ | 0.00/✗/召回失败 | 0.00/✗/召回失败 |
| 9a707b82 | temporal-reasoning | 1.00 | 0.00/✗ | 1.00/✗/选择充分但 Reader 失败 | 0.00/✗/选择漏证据 |
| gpt4_93159ced | temporal-reasoning | 0.67 | 0.67/✗ | 0.67/✗/召回失败 | 0.67/✗/召回失败 |
| d01c6aa8 | temporal-reasoning | 0.50 | 0.50/✗ | 0.00/✗/召回失败 | 0.00/✗/召回失败 |
| gpt4_c27434e8 | temporal-reasoning | 1.00 | 0.50/✗ | 0.50/✓/选择漏证据 | 1.00/✓/有益重排 |
| 8c18457d | temporal-reasoning | 1.00 | 1.00/✗ | 0.67/✗/选择漏证据 | 0.67/✗/选择漏证据 |
| gpt4_70e84552_abs | temporal-reasoning | 1.00 | 1.00/✓ | 1.00/✓/成功压缩 | 1.00/✓/成功压缩 |
| 2133c1b5 | knowledge-update | 1.00 | 0.50/✓ | 1.00/✗/选择充分但 Reader 失败 | 1.00/✗/选择充分但 Reader 失败 |
| 50635ada | knowledge-update | 1.00 | 0.50/✗ | 1.00/✗/选择充分但 Reader 失败 | 1.00/✗/选择充分但 Reader 失败 |
| 69fee5aa | knowledge-update | 1.00 | 1.00/✗ | 1.00/✗/选择充分但 Reader 失败 | 1.00/✗/选择充分但 Reader 失败 |
| 9bbe84a2 | knowledge-update | 1.00 | 0.00/✗ | 0.50/✗/选择漏证据 | 0.50/✗/选择漏证据 |
| f685340e_abs | knowledge-update | 1.00 | 1.00/✓ | 1.00/✓/成功压缩 | 1.00/✓/成功压缩 |
| 7161e7e2 | single-session-assistant | 1.00 | 1.00/✓ | 1.00/✓/成功压缩 | 1.00/✓/成功压缩 |
| 89527b6b | single-session-assistant | 1.00 | 1.00/✓ | 1.00/✓/成功压缩 | 1.00/✓/成功压缩 |
| 4c36ccef | single-session-assistant | 1.00 | 1.00/✓ | 1.00/✓/成功压缩 | 1.00/✓/成功压缩 |
| 1d4da289 | single-session-assistant | 1.00 | 1.00/✓ | 1.00/✓/成功压缩 | 1.00/✓/成功压缩 |
| 8752c811 | single-session-assistant | 1.00 | 1.00/✓ | 1.00/✓/成功压缩 | 1.00/✓/成功压缩 |
| e982271f | single-session-assistant | 1.00 | 1.00/✓ | 1.00/✓/成功压缩 | 1.00/✓/成功压缩 |
| eaca4986 | single-session-assistant | 1.00 | 1.00/✓ | 0.00/✗/过度压缩 | 0.00/✗/过度压缩 |
| 6456829e | multi-session | 1.00 | 1.00/✗ | 1.00/✗/选择充分但 Reader 失败 | 1.00/✗/选择充分但 Reader 失败 |

## 解释边界

- “删掉官方 evidence”是可观测的集合差异，不单独证明该删除是错误发生的唯一因果原因。
- “选择充分但 Reader 失败”表示官方 evidence 全部进入最终集合而 Judge 仍判错；它把主要瓶颈定位到选择之后，但不区分 Reader 推理、答案表达或 Judge 误判。
- 成功压缩与有益重排可以同时成立；唯一主类别按上文优先级只保留一个，结果变化标签保留两者各自的定义计数。
