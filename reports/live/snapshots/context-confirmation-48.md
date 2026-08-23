# LongMemEval 任务—环境集合选择开发确认

## 当前进度

- 已完成题数：48 / 48
- 未补齐失败题：0
- Candidate Hit@12：89.58%
- 无环境与有环境集合变化率：35.42%
- 错误变正确：2
- 正确变错误：1
- Judge 结果不变：45
- Judge 不变但 F1 变化：4

## 四条件结果

| 条件 | N | Judge Accuracy | Answer F1 | 平均经验数 | 平均经验 token | Reader 缓存命中 | Judge 缓存命中 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 无历史经验回答 | 48 | 0.0833 | 0.0099 | 0.0000 | 0.0000 | 2.08% | 2.08% |
| 混合检索前四项经验 | 48 | 0.4167 | 0.2909 | 4.0000 | 1179.7500 | 2.08% | 41.67% |
| 无任务—环境信息集合选择 | 48 | 0.3750 | 0.2896 | 1.5417 | 377.4167 | 14.58% | 62.50% |
| 有任务—环境信息集合选择 | 48 | 0.3958 | 0.2844 | 1.4792 | 329.6667 | 81.25% | 91.67% |

## 集合规模

- 空集：15.62%；单经验：33.33%；多经验：51.04%
- 独有贡献声明覆盖：145 / 145 (100.00%)
- 有环境集合相对无环境集合：精简 6 题，不变 38 题，扩大 4 题。

## 模型调用与成本

| 角色 | 请求数 | Prompt tokens | Completion tokens | 重试 | 延迟（秒） | 估算费用 |
|---|---:|---:|---:|---:|---:|---:|
| judge:hybrid_top4 | 28 | 4143 | 820 | 0 | 69.41 | ¥0.0029 |
| judge:no_history | 48 | 6645 | 1239 | 0 | 111.57 | ¥0.0046 |
| judge:set_with_context | 4 | 799 | 137 | 0 | 5.30 | ¥0.0005 |
| judge:set_without_context | 18 | 2915 | 556 | 0 | 40.40 | ¥0.0020 |
| reader:hybrid_top4 | 48 | 48823 | 2647 | 0 | 120.98 | ¥0.0271 |
| reader:no_history | 48 | 5155 | 1698 | 0 | 99.11 | ¥0.0043 |
| reader:set_with_context | 9 | 4843 | 601 | 0 | 23.33 | ¥0.0030 |
| reader:set_without_context | 42 | 18644 | 2647 | 0 | 123.56 | ¥0.0120 |
| selector:set_with_context | 48 | 175769 | 9353 | 0 | 257.98 | ¥0.0972 |
| selector:set_without_context | 49 | 175455 | 9211 | 0 | 213.41 | ¥0.0969 |

- Chat API 请求总数：342 / 430
- Reader 内容缓存命中率：25.00%
- Judge 内容缓存命中率：49.48%
- Embedding 请求数：355；费用：未提供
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
| gpt4_18c2b244 | temporal-reasoning | RT-D26-1, RT-D37-1, RT-D38-1 | RT-D26-1, RT-D37-1, RT-D38-1 | 0/0.8889 | 0/0.8889 | 无变化 |
| gpt4_45189cb4 | temporal-reasoning | RT-D2-5, RT-D4-3 | RT-D2-5, RT-D4-3 | 0/0.0000 | 0/0.0000 | 无变化 |
| gpt4_e061b84f | temporal-reasoning | None | None | 0/0.0000 | 0/0.0000 | 无变化 |
| gpt4_e061b84g | temporal-reasoning | RT-D44-3 | None | 0/0.0000 | 0/0.0000 | 集合改变、Judge不变 |
| gpt4_4929293b | temporal-reasoning | RT-D12-3, RT-D12-5, RT-D12-9 | RT-D12-3, RT-D12-9, RT-D12-5, RT-D46-9 | 0/0.1538 | 0/0.0000 | 集合改变、Judge不变 |
| 9a707b82 | temporal-reasoning | RT-D13-11 | None | 0/0.0000 | 0/0.0000 | 集合改变、Judge不变 |
| gpt4_93159ced | temporal-reasoning | RT-D1-5, RT-D1-11 | RT-D1-5, RT-D1-11 | 0/0.0000 | 0/0.0000 | 无变化 |
| d01c6aa8 | temporal-reasoning | RT-D9-3 | None | 0/0.0000 | 0/0.0000 | 集合改变、Judge不变 |
| gpt4_c27434e8 | temporal-reasoning | RT-D28-1, RT-D19-11 | RT-D28-1, RT-D19-1 | 1/0.7692 | 1/0.4000 | 集合改变、Judge不变 |
| 8c18457d | temporal-reasoning | RT-D31-1, RT-D10-5 | RT-D31-1, RT-D10-5 | 0/0.1667 | 0/0.1667 | 无变化 |
| gpt4_70e84552_abs | temporal-reasoning | RT-D50-1 | RT-D50-1 | 1/0.1000 | 1/0.1000 | 无变化 |
| 2133c1b5 | knowledge-update | RT-D35-3, RT-D24-5 | RT-D35-3, RT-D24-5 | 0/0.0000 | 0/0.0000 | 无变化 |
| 50635ada | knowledge-update | RT-D20-5, RT-D43-3 | RT-D43-3, RT-D20-5 | 0/0.0000 | 0/0.0000 | 集合改变、Judge不变 |
| 69fee5aa | knowledge-update | RT-D13-9, RT-D40-1 | RT-D13-9, RT-D40-1 | 0/0.0000 | 0/0.0000 | 无变化 |
| 9bbe84a2 | knowledge-update | RT-D6-1, RT-D15-9 | RT-D15-9, RT-D6-1 | 0/0.5000 | 0/0.5000 | 集合改变、Judge不变 |
| f685340e_abs | knowledge-update | RT-D41-1, RT-D1-1 | RT-D41-1, RT-D1-1 | 1/0.1250 | 1/0.1250 | 无变化 |
| 7161e7e2 | single-session-assistant | RT-D12-14 | RT-D12-14 | 1/0.8696 | 1/0.8696 | 无变化 |
| 89527b6b | single-session-assistant | RT-D17-2 | RT-D17-2 | 1/1.0000 | 1/1.0000 | 无变化 |
| 4c36ccef | single-session-assistant | RT-D47-4 | RT-D47-2, RT-D47-4 | 1/1.0000 | 1/1.0000 | 集合改变、Judge不变 |
| 1d4da289 | single-session-assistant | RT-D17-2, RT-D17-6, RT-D55-14 | RT-D17-2 | 1/0.7429 | 1/0.6957 | 集合改变、Judge不变 |
| 8752c811 | single-session-assistant | RT-D14-2 | RT-D14-2 | 1/0.8235 | 1/0.8235 | 无变化 |
| e982271f | single-session-assistant | RT-D35-4 | RT-D35-4 | 1/1.0000 | 1/1.0000 | 无变化 |
| eaca4986 | single-session-assistant | RT-D38-2 | RT-D38-2 | 0/0.2857 | 0/0.2857 | 无变化 |
| 6456829e | multi-session | RT-D42-11, RT-D39-1 | RT-D42-11, RT-D39-1 | 0/0.0000 | 0/0.0000 | 无变化 |

## 失败任务

- 无未补齐失败任务。
