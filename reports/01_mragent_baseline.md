# P0 MRAgent 小样本基线验收

日期：2026-08-22  
性质：上游工程跑通；不是全量实验或科学结论

## 固定条件

| 项目 | 值 |
|---|---|
| 上游提交 | `7441506db984b7c4da32e8dbeb2527f2e351270a` |
| 原始入口 | `run.py` |
| 新模块 | 关闭；未进入候选池或固定 Reader 路径 |
| Chat 模型 | `deepseek-ai/DeepSeek-V4-Flash` |
| 温度 | 0.1 |
| Embedding | `BAAI/bge-m3` |
| LongMemEval 模式 | `upstream_user_only`，`lm_batch=1` |
| Judge | 未运行 |

## 原始输出

| 数据集 | 样本 | 原始 prediction | 离线 token F1 | 验收 |
|---|---|---|---:|---|
| LongMemEval | `e47becba` / single-session-user | `Business Administration` | 1.0 | PASS |
| LongMemEval | `7161e7e2` / single-session-assistant | `no information available` | 0.0 | PASS（结果可读） |
| LoCoMo | `conv-26` / 第 1 题 | `7 May 2023` | 1.0 | PASS |
| LoCoMo | `conv-30` / 第 1 题 | `19 January 2023` | 1.0 | PASS |

这里的 PASS 只表示原始管线完成、结果格式有效且可由上游 loader 读取。`7161e7e2` 的答案依据位于 assistant turn，而本轮故意复现上游 user-only 行为；该结果验证了文档所指出的可见性限制，不用于比较方法优劣。

## 失败与恢复证据

- 批量与 thinking 探针：`runs/p0/failure_lm_batch10.json`、`runs/p0/failure_nonstream_batch1.json` 及同目录原始日志。
- batch=2 空 rewrite：`runs/p0/failed_attempts/empty_rewrite_batch2_20260822T120351/`。
- 非对象 personal item：`runs/p0/failed_attempts/malformed_personal_string_20260822T121911/`。
- 长 session 截断：`runs/p0/failed_attempts/long_session_truncation_20260822T122715/`。

每次失败后均保留原始文件。最终运行只从逐行验证通过的 rewrite/keyword 缓存继续，没有人工回填、修改结果或调用 Judge。

## 成本边界

最终成功恢复序列日志包含 373 个 HTTP 请求记录，其中包括 chat、embedding 和工具回答链。上游未保存 token usage 或供应商账单字段，因此不报告推测金额，也不把请求数等同于计费调用数。
