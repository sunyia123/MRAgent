# 金融记忆状态先导12题独立证据复核 A

## 1. 复核身份与范围

- 复核者标识：`Codex independent evidence reviewer A (offline)`
- 复核协议：`finance-pilot-evidence-review-v1`
- 复核日期：2026-08-25
- 方法运行提交：`30c4917bce6c7af5d6ebca604e88acedcda3cb10`
- 复核方式：只读检查冻结 manifest、`results.jsonl`、逐题 Prompt/原始响应/解析结果、Schema、配置与源快照；未调用外部 API，未重跑方法，未修改原始结果。

状态语义严格沿用协议：`supported` 表示存储解释可由当前可见文件直接支持；`query` 表示解释存在合理性，但证据引用、条件边界或未审查候选需人工确认；`contradicted` 表示存储解释与可见字段、当前任务状态或协议定义相冲突。

## 2. 冻结输入与完整性

| 输入 | 绝对路径 | SHA-256 / 内部标识 |
|---|---|---|
| 12题冻结 manifest | `D:\Desktop\Study\2-SchoolResearch\experiment\MRAgent-finance-memory-state-pilot\manifests\finance_memory_state_pilot_12.json` | 文件 SHA-256 `8a03129bb80f2d07642c86b8a3b143c9cd7afe112471c929bd2102740de53b42` |
| 最终逐题结果 | `D:\Desktop\Study\2-SchoolResearch\experiment\MRAgent-finance-memory-state-pilot\runs\scientific\finance_memory_state_pilot\30c4917bce6c7af5d6ebca604e88acedcda3cb10\dev12\results.jsonl` | 文件 SHA-256 `3aa699fab775de9a40a67e29ff05c019940a868ebf1973a7e315617c204180a0` |
| 逐题产物 | `D:\Desktop\Study\2-SchoolResearch\experiment\MRAgent-finance-memory-state-pilot\runs\scientific\finance_memory_state_pilot\30c4917bce6c7af5d6ebca604e88acedcda3cb10\dev12\tasks\<task_id>\` | 12个任务的状态、候选、Prompt、响应、解析、更新和干预文件 |
| 运行配置 | `D:\Desktop\Study\2-SchoolResearch\experiment\MRAgent-finance-memory-state-pilot\runs\scientific\finance_memory_state_pilot\30c4917bce6c7af5d6ebca604e88acedcda3cb10\dev12\config.json` | 协议 `finance-memory-state-pilot-v1`，模型 `deepseek-ai/DeepSeek-V4-Flash`，温度 0.1，种子 66 |
| 源数据快照 | `D:\Desktop\Study\2-SchoolResearch\experiment\MRAgent-finance-memory-state-pilot\data\finance_memory_state_pilot\source_snapshot.json` | 文件 SHA-256 `8a08644b57b86d47e368f50dc9d6a56c24494f8a4929c8f393bfc3d1eaa6aa19`；内部 `snapshot_hash` `a66ccc81e66dc50c996e400a00e131bc5b2faa3f4a4328d15c099f723a941bcc` |
| Schema | `D:\Desktop\Study\2-SchoolResearch\experiment\MRAgent-finance-memory-state-pilot\schemas\finance_memory_state_pilot\` | 各 Schema SHA-256 由 manifest 冻结 |
| 复核协议 | `D:\Desktop\Study\2-SchoolResearch\experiment\MRAgent-finance-memory-state-pilot\prompts\finance_memory_state_pilot\evidence_review.md` | 文件 SHA-256 `5b232092fe3fc29f6405d95eb9a9f5ce904c43229a8950eaa0df3f87de90e362` |

完整性复算得到：`results.jsonl` 包含12条完成记录；26次最终记忆选择均属于各自冻结候选池，所有已选记忆的 `created_at` 和其来源历史结果 `observed_at` 均早于当前任务 `decision_time`。没有发现已选记忆越过冻结候选池或使用当前任务结果的时间泄漏。

## 3. 逐题复核

| 任务 ID | 状态标签复核 | 更新复核 | 干预复核 | 总体状态 | 短证据 |
|---|---|---|---|---|---|
| FIN-601600-2024-04-25 | query | supported | supported (`no_effect`) | query | 3条已选记忆的趋势/量能条件与当前匹配；但两个排除项把未出现于 `applicability_condition` 的“多头排列”写成该字段引用，需确认内容文本中的技术锚点是否允许覆盖显式条件字段。保持动作明确区分了历史成功与当前一次反例；删除后前后均错，`no_effect` 读取正确。 |
| FIN-601600-2024-07-26 | contradicted | supported | supported (`no_effect`) | contradicted | 只审查4/12条候选；已选 06-07 与 06-14 记忆的显式趋势都是“震荡横盘”，当前为“下跌趋势”，仍被标为 `effective`。更新选择 `keep` 保留了单次结果与历史证据的区分；注入后正确性不变。 |
| FIN-601600-2024-08-14 | contradicted | supported | supported (`no_effect`) | contradicted | 已选 08-08 和 08-01 记忆均明示“量能正常”，当前量能为“缩量”，仍被标为 `effective`。两个 `keep` 动作均保留了环境差异和证据局部性；删除后仍错，`no_effect` 读取正确。 |
| FIN-600519-2024-03-13 | query | supported | supported (`no_effect`) | query | 已选 01-17 记忆的显式趋势/量能与当前匹配，但其内容中技术锚点为空头、当前为多头；后续更新理由也承认该差异。需明确显式 `applicability_condition` 与记忆内容中环境属性的优先级。保持动作与干预标签可由文件支持。 |
| FIN-601600-2024-09-13 | contradicted | contradicted | supported (`no_effect`) | contradicted | 已选 09-06 记忆条件为“缩量阴跌”而当前量能正常；已选 06-07 记忆为“震荡横盘”而当前为下跌趋势，二者均被标为 `effective`。对 09-06 记忆的 `correct` 源于一次条件不匹配使用，不能将选择错误直接转为记忆修正证据。删除前后均错。 |
| FIN-600519-2024-04-25 | query | supported | supported (`beneficial`) | query | 只审查4/11条候选，不满足 Selector Prompt 的“全部候选”要求；已选 04-24 记忆的显式条件匹配。另外两条同为上涨趋势+量能正常的候选因方向/当前信息被归为 `condition_mismatch`，需确认状态匹配是否被混入了方向评分。注入后由错变对，`beneficial` 读取正确。 |
| FIN-600519-2024-10-24 | contradicted | supported | supported (`harmful`) | contradicted | 已选 10-21 记忆显式条件为“缩量阴跌”，当前量能正常，但被标为 `effective`；更新阶段自身已识别该不匹配。四个 `keep` 动作保留了条件与单次结果边界。删除 10-23 后由对变错，`harmful` 读取正确。 |
| FIN-601600-2024-07-10 | contradicted | supported | supported (`indeterminate`) | contradicted | 当前技术锚点为多头，已选的四条记忆内容均以空头锚点为来源环境；更新理由承认该差异，状态阶段却全部标为 `effective`。同时，02-21 记忆内容明示来源当前锚点为多头，却被说成“强调空头”而排除。更新均为保持，没有越过当前证据；因集合已达预算未执行注入，`indeterminate` 读取正确。 |
| FIN-601600-2024-08-01 | contradicted | contradicted | supported (`no_effect`) | contradicted | 已选 07-29 记忆条件已明示“缩量阴跌”，当前为量能正常，但状态理由称“完全匹配”。后续 `correct` 只是再次把已有的“缩量”条件写入记忆，实际错误发生在当前选择阶段，不支持修正原记忆。删除后仍错。 |
| FIN-600519-2024-10-15 | contradicted | contradicted | supported (`no_effect`) | contradicted | 已选 10-10 记忆的显式量能条件为“量能正常”，当前为“缩量”，仍被标为 `effective`。`correct` 动作基于这一次条件不匹配的任务结果直接提出“更可能下跌”，没有重复证据。注入后前后均对。 |
| FIN-600519-2024-04-02 | contradicted | supported | supported (`no_effect`) | contradicted | 03-15 和 03-06 记忆的显式趋势/量能条件与当前匹配，内容也记录多头锚点，却因历史失败或当前资金信息被标为 `condition_mismatch`；同时部分空头锚点记忆被标为 `effective`。状态匹配与历史成败/方向判断被混合。三个保持动作均未越过单次结果；删除后仍对。 |
| FIN-600519-2024-05-13 | query | contradicted | supported (`harmful`) | contradicted | 已选 04-24 与 04-02 记忆显式条件匹配；但同条件的 04-03 候选因历史预测错误被归为 `condition_mismatch`，需确认失败反思记忆的状态定义。更新理由对 04-24 记忆称“在本次任务成功预测下跌”，但该记忆的来源预测与结果均为上涨；这把集合级 Reader 结果直接归到单条记忆。注入后由对变错，`harmful` 读取正确。 |

逐题总体状态统计：`query` 3题，`contradicted` 9题，`supported` 0题。该统计评价的是“状态标签—更新解释—干预解释”整体语义是否同时受支持，不等同于任务预测正确性。

## 4. 独立复算的汇总值

### 4.1 五个实验条件

| 条件 | 正确数 | 正确率 | 平均记忆数 | 平均记忆词元 |
|---|---:|---:|---:|---:|
| 无记忆 | 1/12 | 8.33% | 0.00 | 0.00 |
| 未过滤前4项 | 3/12 | 25.00% | 4.00 | 1709.50 |
| 固定时间衰减 | 1/12 | 8.33% | 4.00 | 1716.33 |
| 全局历史效用 | 1/12 | 8.33% | 4.00 | 1704.42 |
| 状态条件化 | 5/12 | 41.67% | 2.17 | 989.08 |

相对“未过滤前4项”，状态条件化的配对变化为：2题由错变对，0题由对变错，10题正确性不变。平均记忆数由4.00降至2.17，平均记忆词元由1709.50降至989.08。这些值是对冻结12题的开发观察，独立复核对数值重算一致，但不将小样本差异外推为一般金融性能。

### 4.2 集合规模、状态标签、更新与干预

- 状态条件化最终集合：空集0题，单条4题，2条4题，3条2题，4条2题；共26次选择。
- 原始状态输出：`effective` 29条，`condition_mismatch` 73条，`insufficient_evidence` 0条。候选总数为125条，状态输出只覆盖102条；三题分别漏审8、7、8条，共23条。
- 原始更新输出：`keep` 23条，`correct` 3条，`forget` 0条，`abstract` 0条。共26条，与已选记忆数一致。其中3个 `correct` 均存在“条件不匹配使用”或“单次结果被提升为规则”问题，不可直接当作正确的修正标签。
- 干预结果：`no_effect` 8题，`harmful` 2题，`beneficial` 1题，`indeterminate` 1题。对全部12题重新比较干预前后 `correct` 字段，存储的变化标签均符合协议定义。

### 4.3 结果集中性

| 分层 | 样本数 | 无记忆 | 前4项 | 时间衰减 | 全局效用 | 状态条件化 |
|---|---:|---:|---:|---:|---:|---:|
| 中国铝业 | 6 | 0 | 1 | 0 | 0 | 1 |
| 贵州茅台 | 6 | 1 | 2 | 1 | 1 | 4 |
| 上涨趋势 | 4 | 1 | 2 | 1 | 1 | 3 |
| 下跌趋势 | 4 | 0 | 0 | 0 | 0 | 0 |
| 震荡横盘 | 4 | 0 | 1 | 0 | 0 | 2 |

状态条件化的5个正确样本中4个来自贵州茅台；对未过滤前4项净增的2个正确样本均为贵州茅台。4个下跌趋势样本在五个条件下全部预测错误。因此，当前差异在标的和市场趋势上呈现集中，尚不能写成跨标的、跨市场状态的稳定改善。

## 5. 不一致与待确认项

1. 候选审查不完整。`FIN-601600-2024-07-26`、`FIN-600519-2024-04-25`、`FIN-601600-2024-08-01` 分别只审查4/12、4/11、4/12条候选，与 Selector Prompt 要求一次完成全部候选判断不一致。相关任务的最终集合无法由当前状态输出证明已在全候选中充分比较。
2. 显式条件与 `effective` 冲突。多题将“震荡横盘”记忆用于“下跌趋势”，或将“量能正常/缩量”记忆用于相反量能状态，但仍标为 `effective`。更新阶段又多次承认同一条件不匹配，形成输出内部冲突。
3. 状态匹配与方向/历史成败被混合。部分候选的显式趋势和量能条件与当前一致，但因历史预测失败、预测方向或当前新闻倾向被标为 `condition_mismatch`。这会将“记忆是否在同一状态下可供参考”和“记忆支持哪个方向”混为一个标签。
4. 记忆内容与结构化条件的优先级未冻结。一些记忆的 `applicability_condition` 只记录趋势和量能，内容却包含不同技术锚点。状态判断对这些锚点的使用不一致，导致同类记忆时而 `effective`、时而 `condition_mismatch`。
5. 更新责任超过当前证据。三个 `correct` 中，09-13和08-01来自条件不匹配使用，10-15用一次结果直接提出方向性修正。另外，05-13将集合级 Reader 的正确预测分别写成两条记忆“本次成功预测”，没有成员级干预支持。
6. 干预变化标签本身可复算，但不等于记忆状态真值。共1次注入被标为 `beneficial`，1次注入被标为 `harmful`，1次删除被标为 `harmful`，说明当前 `condition_mismatch` 和目标删除并未形成稳定单调的结果关系。

## 6. 允许与不允许的表述

### 6.1 允许表述

1. “在冻结的12题金融开发子集上，状态条件化条件取得5/12的方向正确数，未过滤前4项条件为3/12；配对变化为2题由错变对、0题由对变错、10题不变。”
2. “在同一子集和固定预算下，状态条件化的平均记忆数为2.17、平均记忆词元为989.08，未过滤前4项分别为4.00和1709.50。”
3. “26次最终记忆选择均来自各自冻结候选池，且记忆和来源历史结果在决策时点前可见。”
4. “受控删除/注入的正确性变化标签可从文件复算，共8次无变化、2次有害、1次有益和1次未执行；这些结果用于识别后续需要改进的状态标签与更新责任。”
5. “当前开发观察支持在冻结协议和未见样本上继续验证状态条件化记忆使用，同时需先固定结构化条件与记忆内容的优先级，并使全候选审查可验证。”

### 6.2 不允许表述

- 不得将本先导实验表述为证明了通用金融预测性能、跨股票稳定改善或下跌趋势处理能力。
- 不得把 `effective`、`condition_mismatch` 和三个 `correct` 输出当作已经人工验证的真值标签。
- 不得声称已验证记忆遗忘、记忆修正、记忆抽象或长期分层演化；本轮 `forget=0`、`abstract=0`，且未运行后续任务迁移。
- 不得将单次删除/注入变化写成普遍因果效应、完整成员归因或某条记忆必然有益/有害。
- 不得声称已验证强化学习方法、奖励建模、策略学习或带长期回报的记忆管理；本先导实验未实现或比较这些环节。
- 不得声称 Selector 已完成全125条候选的状态判断；实际状态输出只覆盖102条。

## 7. 复核结论

五个预测条件的正确数、平均记忆规模和词元、状态条件化相对前4项的配对变化，均可从冻结 `results.jsonl` 重算。已选记忆的候选归属和时间可见性检查通过，12个干预变化标签也与干预前后正确性一致。

独立证据复核同时表明，状态标签和更新动作尚未形成可直接作为科学标注的一致性：存在23条未审查候选、多个显式条件冲突以及集合结果被直接归到单条记忆的情况。因此，本轮可作为“状态条件化集合使用的数值开发观察与协议问题定位”，不可作为已验证的记忆状态真值、更新效果或长期演化结论。
