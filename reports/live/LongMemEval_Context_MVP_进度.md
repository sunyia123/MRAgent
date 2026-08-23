# LongMemEval 任务—环境信息辅助经验集合选择 MVP

## 当前进度

- 已完成题数：12 / 12
- 未补齐失败题：0
- Candidate Hit@12：100.00%
- 无环境与有环境集合变化率：16.67%
- 错误变正确：0
- 正确变错误：0
- Judge 结果不变：12
- Judge 不变但 F1 变化：0

## 四条件结果

| 条件 | N | Judge Accuracy | Answer F1 | 平均经验数 | 平均经验 token | Reader 缓存命中 | Judge 缓存命中 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 无历史经验回答 | 12 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.00% | 0.00% |
| 混合检索前四项经验 | 12 | 0.1667 | 0.0962 | 4.0000 | 1338.9167 | 0.00% | 41.67% |
| 无任务—环境信息集合选择 | 12 | 0.4167 | 0.1750 | 2.1667 | 333.9167 | 0.00% | 66.67% |
| 有任务—环境信息集合选择 | 12 | 0.4167 | 0.1750 | 2.1667 | 428.7500 | 83.33% | 100.00% |

## 集合规模

- 空集：0.00%；单经验：8.33%；多经验：91.67%

## 模型调用与成本

| 角色 | 请求数 | Prompt tokens | Completion tokens | 重试 | 延迟（秒） | 估算费用 |
|---|---:|---:|---:|---:|---:|---:|
| judge:hybrid_top4 | 7 | 919 | 173 | 0 | 12.58 | ¥0.0006 |
| judge:no_history | 12 | 1508 | 301 | 0 | 38.13 | ¥0.0011 |
| judge:set_without_context | 4 | 569 | 110 | 0 | 9.46 | ¥0.0004 |
| reader:hybrid_top4 | 12 | 13360 | 668 | 0 | 24.81 | ¥0.0073 |
| reader:no_history | 12 | 1254 | 411 | 0 | 18.92 | ¥0.0010 |
| reader:set_with_context | 2 | 1313 | 93 | 0 | 2.39 | ¥0.0007 |
| reader:set_without_context | 12 | 4537 | 739 | 0 | 28.77 | ¥0.0030 |
| selector:set_with_context | 12 | 44621 | 1737 | 0 | 38.59 | ¥0.0240 |
| selector:set_without_context | 12 | 42635 | 1742 | 0 | 40.06 | ¥0.0231 |

- Chat API 请求总数：85 / 140
- Reader 内容缓存命中率：20.83%
- Judge 内容缓存命中率：52.08%
- Embedding 请求数：90；费用：未提供
- Chat 费用按硅基流动当前标准输入/输出 token 单价估算；Embedding 响应未返回费用时不作推算。

## 逐题对照

| Task | 离线分层 | 无环境集合 | 有环境集合 | 无环境 Judge/F1 | 有环境 Judge/F1 | 变化 |
|---|---|---|---|---:|---:|---|
| d682f1a2 | multi-session | RT-D9-1, RT-D42-1 | RT-D9-1, RT-D42-1 | 0/0.0000 | 0/0.0000 | 无变化 |
| gpt4_2ba83207 | multi-session | RT-D33-1, RT-D31-11, RT-D45-1, RT-D49-7 | RT-D33-1, RT-D31-11, RT-D45-1, RT-D49-7 | 0/0.0000 | 0/0.0000 | 无变化 |
| 7405e8b1 | multi-session | RT-D11-1, RT-D31-1 | RT-D11-1, RT-D31-1 | 1/0.1000 | 1/0.1000 | 无变化 |
| bb7c3b45 | multi-session | RT-D15-1, RT-D43-1 | RT-D15-1, RT-D43-1 | 0/0.0000 | 0/0.0000 | 无变化 |
| gpt4_468eb063 | temporal-reasoning | RT-D11-1, RT-D36-5 | RT-D11-1 | 0/0.0000 | 0/0.0000 | 集合改变、Judge不变 |
| 4dfccbf7 | temporal-reasoning | RT-D36-5, RT-D36-9, RT-D39-9 | RT-D36-5, RT-D36-9, RT-D39-9 | 1/0.3333 | 1/0.3333 | 无变化 |
| 993da5e2 | temporal-reasoning | RT-D28-1, RT-D42-1 | RT-D28-1, RT-D42-1 | 0/0.0000 | 0/0.0000 | 无变化 |
| gpt4_5438fa52 | temporal-reasoning | RT-D4-1, RT-D25-1 | RT-D4-1, RT-D25-1 | 1/0.4444 | 1/0.4444 | 无变化 |
| d7c942c3 | knowledge-update | RT-D37-5, RT-D2-9 | RT-D37-5, RT-D2-9 | 0/0.0000 | 0/0.0000 | 无变化 |
| 08e075c7 | knowledge-update | RT-D41-3, RT-D5-3 | RT-D41-3, RT-D5-3 | 1/1.0000 | 1/1.0000 | 无变化 |
| db467c8c | knowledge-update | RT-D39-7, RT-D10-3 | RT-D39-7, RT-D10-3 | 1/0.2222 | 1/0.2222 | 无变化 |
| 1cea1afa | knowledge-update | RT-D48-1 | RT-D48-1, RT-D48-2 | 0/0.0000 | 0/0.0000 | 集合改变、Judge不变 |

## 失败任务

- 无未补齐失败任务。
