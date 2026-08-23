# LongMemEval 任务—环境集合选择开发确认

## 当前进度

- 已完成题数：24 / 48
- 未补齐失败题：1
- Candidate Hit@12：91.67%
- 无环境与有环境集合变化率：33.33%
- 错误变正确：2
- 正确变错误：1
- Judge 结果不变：21
- Judge 不变但 F1 变化：1

## 四条件结果

| 条件 | N | Judge Accuracy | Answer F1 | 平均经验数 | 平均经验 token | Reader 缓存命中 | Judge 缓存命中 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 无历史经验回答 | 24 | 0.0833 | 0.0105 | 0.0000 | 0.0000 | 0.00% | 0.00% |
| 混合检索前四项经验 | 24 | 0.3750 | 0.2254 | 4.0000 | 1130.1250 | 0.00% | 45.83% |
| 无任务—环境信息集合选择 | 24 | 0.3750 | 0.2281 | 1.4583 | 314.2083 | 20.83% | 62.50% |
| 有任务—环境信息集合选择 | 24 | 0.4167 | 0.2416 | 1.4583 | 299.3750 | 79.17% | 91.67% |

## 集合规模

- 空集：20.83%；单经验：31.25%；多经验：47.92%
- 独有贡献声明覆盖：70 / 70 (100.00%)
- 有环境集合相对无环境集合：精简 2 题，不变 20 题，扩大 2 题。

## 模型调用与成本

| 角色 | 请求数 | Prompt tokens | Completion tokens | 重试 | 延迟（秒） | 估算费用 |
|---|---:|---:|---:|---:|---:|---:|
| judge:hybrid_top4 | 13 | 1789 | 394 | 0 | 20.97 | ¥0.0013 |
| judge:no_history | 25 | 3378 | 644 | 0 | 74.70 | ¥0.0023 |
| judge:set_with_context | 2 | 469 | 80 | 0 | 2.78 | ¥0.0003 |
| judge:set_without_context | 9 | 1385 | 253 | 0 | 23.99 | ¥0.0009 |
| reader:hybrid_top4 | 25 | 24533 | 1305 | 0 | 62.51 | ¥0.0136 |
| reader:no_history | 25 | 2553 | 853 | 0 | 44.60 | ¥0.0021 |
| reader:set_with_context | 5 | 2907 | 380 | 0 | 11.16 | ¥0.0018 |
| reader:set_without_context | 20 | 8122 | 1283 | 0 | 73.32 | ¥0.0053 |
| selector:set_with_context | 25 | 90114 | 4739 | 0 | 131.33 | ¥0.0498 |
| selector:set_without_context | 26 | 92438 | 4654 | 0 | 117.99 | ¥0.0509 |

- Chat API 请求总数：175 / 430
- Reader 内容缓存命中率：25.00%
- Judge 内容缓存命中率：50.00%
- Embedding 请求数：186；费用：未提供
- Chat 费用按硅基流动当前标准输入/输出 token 单价估算；Embedding 响应未返回费用时不作推算。

## 逐题对照

| Task | 离线分层 | 无环境集合 | 有环境集合 | 无环境 Judge/F1 | 有环境 Judge/F1 | 变化 |
|---|---|---|---|---:|---:|---|
| e47becba | single-session-user | RT-D52-5 | RT-D52-5 | 1/1.0000 | 1/1.0000 | 无变化 |
| 75499fd8 | single-session-user | None | None | 0/0.0000 | 0/0.0000 | 无变化 |
| 8550ddae | single-session-user | RT-D6-4, RT-D6-5 | RT-D6-3 | 0/0.0000 | 1/1.0000 | 有益 |
| 60d45044 | single-session-user | RT-D33-5 | RT-D33-5 | 0/0.0000 | 0/0.0000 | 无变化 |
| 86b68151 | single-session-user | RT-D36-9 | RT-D36-9 | 1/1.0000 | 1/1.0000 | 无变化 |
| 577d4d32 | single-session-user | RT-D42-5 | RT-D42-5 | 0/0.0000 | 0/0.0000 | 无变化 |
| 15745da0 | single-session-user | RT-D7-6 | RT-D7-5 | 0/0.0000 | 0/0.0000 | 集合改变、Judge不变 |
| 29f2956b_abs | single-session-user | None | None | 1/0.1176 | 1/0.1176 | 无变化 |
| gpt4_59c863d7 | multi-session | RT-D33-1, RT-D2-1, RT-D44-1 | RT-D33-1, RT-D2-1, RT-D44-1, RT-D33-7 | 0/0.2667 | 0/0.4706 | 集合改变、Judge不变 |
| 2e6d26dc | multi-session | RT-D5-9, RT-D5-1, RT-D35-1, RT-D35-5 | RT-D35-1, RT-D5-9, RT-D5-1, RT-D35-5 | 0/0.0000 | 0/0.0000 | 集合改变、Judge不变 |
| 60472f9c | multi-session | RT-D25-11, RT-D38-1 | RT-D25-11, RT-D38-1 | 1/0.2222 | 1/0.2222 | 无变化 |
| 60bf93ed_abs | multi-session | None | RT-D43-11, RT-D43-12 | 1/0.1333 | 1/0.1333 | 集合改变、Judge不变 |
| 0edc2aef | single-session-preference | None | None | 0/0.0000 | 0/0.0000 | 无变化 |
| 75f70248 | single-session-preference | RT-D26-3, RT-D26-4 | RT-D26-3, RT-D26-4 | 1/0.2178 | 1/0.2178 | 无变化 |
| b6025781 | single-session-preference | RT-D20-1, RT-D20-7, RT-D20-11 | RT-D20-1, RT-D20-2, RT-D20-6 | 0/0.0000 | 1/0.1200 | 有益 |
| a89d7624 | single-session-preference | RT-D35-7, RT-D35-9 | RT-D35-7, RT-D35-9 | 0/0.0000 | 0/0.0000 | 无变化 |
| 3c1045c8 | multi-session | RT-D25-1, RT-D27-1 | RT-D25-1, RT-D27-1 | 0/0.0000 | 0/0.0000 | 无变化 |
| 1c549ce4 | multi-session | RT-D34-11, RT-D22-9 | None | 1/1.0000 | 0/0.0000 | 有害 |
| 61f8c8f8 | multi-session | RT-D32-3, RT-D24-1 | RT-D32-3, RT-D24-1 | 0/0.0000 | 0/0.0000 | 无变化 |
| a08a253f | multi-session | RT-D37-1 | RT-D37-1 | 0/0.2500 | 0/0.2500 | 无变化 |
| f0e564bc | multi-session | RT-D12-1, RT-D35-1 | RT-D35-1, RT-D12-1 | 1/1.0000 | 1/1.0000 | 集合改变、Judge不变 |
| 8e91e7d9 | multi-session | None | None | 0/0.0000 | 0/0.0000 | 无变化 |
| efc3f7c2 | multi-session | RT-D44-1, RT-D22-1 | RT-D44-1, RT-D22-1 | 1/0.2667 | 1/0.2667 | 无变化 |
| gpt4_b5700ca9 | temporal-reasoning | RT-D24-7 | RT-D24-7 | 0/0.0000 | 0/0.0000 | 无变化 |

## 失败任务

- `6456829e`：PermissionError — [Errno 13] Permission denied: 'D:\\Desktop\\Study\\2-SchoolResearch\\experiment\\MRAgent-7441506d\\runs\\scientific\\context_confirmation\\2abf0aae9788963230dedacd4271ae988032254d\\dev48\\results.jsonl'
