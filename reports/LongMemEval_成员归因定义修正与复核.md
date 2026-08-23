# LongMemEval 成员归因定义修正与复核

- 复用既有 12 题、31 个删除重放的 Reader/Judge 结果；本次未调用 Reader 或 Judge。
- 删除效应 F1 容差固定为 0.02，未根据结果调参。
- Reviewer 仍使用 helpful / no clear effect / misleading 三分类；inconclusive 仅表示删除重放不能提供可靠真值。

## 验证覆盖

- 可判定：21/31 (67.74%)。
- Inconclusive：10。
- 结果场景：{'both_wrong': 26, 'correct_to_wrong': 2, 'both_correct': 2, 'wrong_to_correct': 1}。

## Reviewer 与修订真值

| Reviewer | N | Accuracy | Macro F1 | Balanced Accuracy |
|---|---:|---:|---:|---:|
| 旧 Prompt | 21 | 0.7619 | 0.4733 | 0.5926 |
| 修订 Prompt | 21 | 0.7619 | 0.4733 | 0.5926 |

### 修订 Reviewer 混淆矩阵

| 实际 \ 预测 | helpful | no clear effect | misleading |
|---|---:|---:|---:|
| helpful | 2 | 0 | 0 |
| no clear effect | 3 | 14 | 1 |
| misleading | 0 | 1 | 0 |

旧删除定义发生标签变化或转为 inconclusive：10 / 31。

## 置信度

- Brier：0.24595238095238098。
- 判断正确时平均置信度：0.728125。
- 判断错误时平均置信度：0.87。

## 调用与成本

- Reviewer 请求：14；Prompt tokens：12492；Completion tokens：3295。
- 累计模型延迟：86.02 秒；费用：¥0.0095。
- Reader 请求：0；Judge 请求：0。

## 逐成员索引

| Task | Memory | 旧真值 | 修订真值 | Verdict | 旧 Reviewer | 修订 Reviewer | 证据充分 | 置信度 |
|---|---|---|---|---|---|---|---:|---:|
| gpt4_59c863d7 | RT-D33-1 | misleading | — | inconclusive | helpful | helpful | True | 0.95 |
| gpt4_59c863d7 | RT-D2-1 | helpful | — | inconclusive | helpful | helpful | True | 0.95 |
| gpt4_59c863d7 | RT-D44-1 | misleading | — | inconclusive | helpful | helpful | True | 0.95 |
| gpt4_59c863d7 | RT-D33-7 | helpful | — | inconclusive | no clear effect | no clear effect | False | 0.7 |
| 2e6d26dc | RT-D35-1 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.6 |
| 2e6d26dc | RT-D5-9 | no clear effect | no clear effect | supported | helpful | helpful | True | 0.9 |
| 2e6d26dc | RT-D5-1 | no clear effect | no clear effect | supported | helpful | helpful | True | 0.9 |
| 2e6d26dc | RT-D35-5 | no clear effect | no clear effect | supported | helpful | helpful | True | 0.9 |
| 60472f9c | RT-D25-11 | helpful | helpful | supported | helpful | helpful | True | 0.9 |
| 60472f9c | RT-D38-1 | helpful | helpful | supported | helpful | helpful | True | 0.85 |
| 60bf93ed_abs | RT-D43-11 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.9 |
| 60bf93ed_abs | RT-D43-12 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.9 |
| gpt4_18c2b244 | RT-D26-1 | no clear effect | no clear effect | supported | misleading | misleading | True | 0.95 |
| gpt4_18c2b244 | RT-D37-1 | helpful | — | inconclusive | misleading | misleading | True | 0.95 |
| gpt4_18c2b244 | RT-D38-1 | helpful | — | inconclusive | misleading | misleading | True | 0.95 |
| gpt4_45189cb4 | RT-D2-5 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.7 |
| gpt4_45189cb4 | RT-D4-3 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.7 |
| gpt4_4929293b | RT-D12-3 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.7 |
| gpt4_4929293b | RT-D12-9 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.7 |
| gpt4_4929293b | RT-D12-5 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.7 |
| gpt4_4929293b | RT-D46-9 | misleading | — | inconclusive | no clear effect | no clear effect | False | 0.7 |
| gpt4_93159ced | RT-D1-5 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.6 |
| gpt4_93159ced | RT-D1-11 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.6 |
| 2133c1b5 | RT-D35-3 | misleading | — | inconclusive | no clear effect | no clear effect | False | 0.7 |
| 2133c1b5 | RT-D24-5 | misleading | misleading | supported | no clear effect | no clear effect | False | 0.7 |
| 50635ada | RT-D43-3 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.7 |
| 50635ada | RT-D20-5 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.7 |
| 69fee5aa | RT-D13-9 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.7 |
| 69fee5aa | RT-D40-1 | no clear effect | no clear effect | supported | no clear effect | no clear effect | False | 0.7 |
| 9bbe84a2 | RT-D15-9 | helpful | — | inconclusive | misleading | misleading | True | 0.95 |
| 9bbe84a2 | RT-D6-1 | helpful | — | inconclusive | no clear effect | no clear effect | False | 0.8 |

## 典型冲突案例

- `gpt4_59c863d7` / `RT-D33-1`：Judge 0→0，F1 0.4706→0.5283；Judge did not provide a decisive label and the F1 change was material or both answers remained correct.
- `gpt4_59c863d7` / `RT-D2-1`：Judge 0→0，F1 0.4706→0.4082；Judge did not provide a decisive label and the F1 change was material or both answers remained correct.
- `gpt4_59c863d7` / `RT-D44-1`：Judge 0→0，F1 0.4706→0.5538；Judge did not provide a decisive label and the F1 change was material or both answers remained correct.
- `gpt4_59c863d7` / `RT-D33-7`：Judge 0→0，F1 0.4706→0.2667；Judge did not provide a decisive label and the F1 change was material or both answers remained correct.
- `gpt4_18c2b244` / `RT-D37-1`：Judge 0→0，F1 0.8889→0.0000；Judge did not provide a decisive label and the F1 change was material or both answers remained correct.
