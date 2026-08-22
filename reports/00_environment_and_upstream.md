# P0 环境与上游冻结报告

日期：2026-08-22  
阶段：P0—P2 工程验收  
性质：小样本跑通，不是主实验

## 上游与环境

| 项目 | 固定值 |
|---|---|
| 上游仓库 | `https://github.com/Ji-shuo/MRAgent` |
| 上游提交 | `7441506db984b7c4da32e8dbeb2527f2e351270a` |
| 本地分支 | `codex/experience-control-p0-p2` |
| Python | 3.10.16，仓库内 `.venv` |
| Chat 模型 | `deepseek-ai/DeepSeek-V4-Flash` |
| Chat 温度 | 0.1 |
| Embedding 模型 | `BAAI/bge-m3` |
| API 形态 | SiliconFlow OpenAI-compatible |
| Docker | 未使用 |

API key 仅从进程环境读取，未写入仓库、配置、命令参数、日志或报告。

MRAgent 上游当前未声明明确开源许可证；本实现保留完整 Git 历史和固定提交，仅作为本地内部研究分支，未执行公开发布或推送。

## 官方数据

| 数据 | 本地文件 | SHA-256 |
|---|---|---|
| LongMemEval-S cleaned | `data/official/longmemeval_s_cleaned.json` | `d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442` |
| LoCoMo 10 | `data/official/locomo10.json` | `79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4` |

`data/official/` 保持本地、不进入 Git。P0 输入、online-only 文件、eval-only 文件和样本选择清单由 `scripts/prepare_p0_data.py` 生成到 `runs/p0/input/`。

## 连通性与失败记录

- Chat 连通探针：通过；模型精确标识由 SiliconFlow `/v1/models` 返回。
- Embedding 连通探针：通过；返回 1024 维向量。
- 单 session rewrite 探针：通过；返回上游 schema 的四个顶层字段。
- `lm_batch=10`：连续 120 秒超时且因 SDK/上层重试叠加未产生文件；原始 stderr 与失败清单保留在 `runs/p0/`。
- `lm_batch=5`、`lm_batch=2`：分别在单次 300 秒窗口超时，均未生成缓存。
- 关闭 thinking 后，单 session 和 2-session probe 分别生成 8 和 22 个事件；10-session probe 返回 0 个事件，判定不合格。
- 首次正式 `lm_batch=2` 在第二个 LongMemEval 样本产生空 `sentence`。固定提交随后仍把无效 rewrite 写入缓存，并在 keyword 兜底处调用不存在的 `check_key_json(..., replace=True)`，触发 TypeError；该轮缓存、答案、失败清单与完整日志已原样归档。
- 最终 P0 恢复上游默认 `lm_batch=1`，并补上两条失败门：rewrite 或 keyword 在初次调用加三次重试后仍不合 schema 时立即抛错，不再写入无效缓存。运行使用精确的本地进度 manifest。
- `lm_batch=1` 的首个样本有 9 个 `personal_sentences` 元素被模型输出为字符串；上游 schema 将其判为合法，但图入库代码按对象读取而崩溃。兼容修复只记录告警并跳过这些无法建立 ID、origin 和 person provenance 的可选 personal 项，不猜测或改写内容；Episode、Keyword 和 embedding 缓存逐项验证后复用。
- 第二个 LongMemEval 样本在第 36 个 session 因 4,096 token 上限截断，连续四次缺少 `conversation_time` 而停机；原始缓存与日志归档后，将上限改为 16,384，并从已验证的第 35 行之后恢复。未编辑或补写模型结果。

这些失败只说明当前模型、端点和长结构化 rewrite 的批处理不兼容，不是模型质量或研究假设证据。

## P0 最终验收

- `runs/p0/complete.json`：`PASS`；进度 manifest 复核为 100%。
- LongMemEval：2 个样本，各 1 条原始结果；rewrite/keyword 分别为 53/53 与 48/48 行。
- LoCoMo：2 个 conversation，各取第 1 个问题；每个 conversation 的 rewrite/keyword 均为 19/19 行。
- 原始 `eval/evaluate_reasoning.py::load_results` 成功读取 4 条结果，所有 prediction 非空且不为 `ERROR`；未调用 Judge。
- 最终成功恢复序列中的三个 `run.py` 进程均退出 0；累计耗时 1,611.312 秒。该数字不包含此前已归档的失败尝试。

## 成本边界

上游调用封装未记录供应商账单金额，因此不填写推测成本。报告保留实际调用配置、重试策略、运行耗时和失败日志；后续主实验必须在 raw trace 中增加按角色的 token 与供应商计费字段。
