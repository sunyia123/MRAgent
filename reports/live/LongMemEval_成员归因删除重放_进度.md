# LongMemEval 成员归因—删除重放

- 完成题数：12 / 12
- 已完成删除重放：31
- 逐成员标签一致：17 / 31 (54.84%)

## 混淆矩阵

| Reviewer \ 删除结果 | helpful | no clear effect | misleading |
|---|---:|---:|---:|
| helpful | 3 | 3 | 2 |
| no clear effect | 2 | 14 | 3 |
| misleading | 3 | 1 | 0 |

## 调用与成本

- 本阶段归因调用：52
- Prompt tokens：21126
- Completion tokens：3941
- 累计模型延迟：144.21 秒
- 估算费用：¥0.0145
- 与48题确认实验共享的 Chat 调用总数：394 / 430

## 逐成员结果

| Task | 类型 | Memory | Reviewer | 删除结果 | 一致 |
|---|---|---|---|---|---:|
| gpt4_59c863d7 | multi-session | RT-D33-1 | helpful | misleading | 否 |
| gpt4_59c863d7 | multi-session | RT-D2-1 | helpful | helpful | 是 |
| gpt4_59c863d7 | multi-session | RT-D44-1 | helpful | misleading | 否 |
| gpt4_59c863d7 | multi-session | RT-D33-7 | no clear effect | helpful | 否 |
| 2e6d26dc | multi-session | RT-D35-1 | no clear effect | no clear effect | 是 |
| 2e6d26dc | multi-session | RT-D5-9 | helpful | no clear effect | 否 |
| 2e6d26dc | multi-session | RT-D5-1 | helpful | no clear effect | 否 |
| 2e6d26dc | multi-session | RT-D35-5 | helpful | no clear effect | 否 |
| 60472f9c | multi-session | RT-D25-11 | helpful | helpful | 是 |
| 60472f9c | multi-session | RT-D38-1 | helpful | helpful | 是 |
| 60bf93ed_abs | multi-session | RT-D43-11 | no clear effect | no clear effect | 是 |
| 60bf93ed_abs | multi-session | RT-D43-12 | no clear effect | no clear effect | 是 |
| gpt4_18c2b244 | temporal-reasoning | RT-D26-1 | misleading | no clear effect | 否 |
| gpt4_18c2b244 | temporal-reasoning | RT-D37-1 | misleading | helpful | 否 |
| gpt4_18c2b244 | temporal-reasoning | RT-D38-1 | misleading | helpful | 否 |
| gpt4_45189cb4 | temporal-reasoning | RT-D2-5 | no clear effect | no clear effect | 是 |
| gpt4_45189cb4 | temporal-reasoning | RT-D4-3 | no clear effect | no clear effect | 是 |
| gpt4_4929293b | temporal-reasoning | RT-D12-3 | no clear effect | no clear effect | 是 |
| gpt4_4929293b | temporal-reasoning | RT-D12-9 | no clear effect | no clear effect | 是 |
| gpt4_4929293b | temporal-reasoning | RT-D12-5 | no clear effect | no clear effect | 是 |
| gpt4_4929293b | temporal-reasoning | RT-D46-9 | no clear effect | misleading | 否 |
| gpt4_93159ced | temporal-reasoning | RT-D1-5 | no clear effect | no clear effect | 是 |
| gpt4_93159ced | temporal-reasoning | RT-D1-11 | no clear effect | no clear effect | 是 |
| 2133c1b5 | knowledge-update | RT-D35-3 | no clear effect | misleading | 否 |
| 2133c1b5 | knowledge-update | RT-D24-5 | no clear effect | misleading | 否 |
| 50635ada | knowledge-update | RT-D43-3 | no clear effect | no clear effect | 是 |
| 50635ada | knowledge-update | RT-D20-5 | no clear effect | no clear effect | 是 |
| 69fee5aa | knowledge-update | RT-D13-9 | no clear effect | no clear effect | 是 |
| 69fee5aa | knowledge-update | RT-D40-1 | no clear effect | no clear effect | 是 |
| 9bbe84a2 | knowledge-update | RT-D15-9 | misleading | helpful | 否 |
| 9bbe84a2 | knowledge-update | RT-D6-1 | no clear effect | helpful | 否 |

## 失败任务

- 无。
