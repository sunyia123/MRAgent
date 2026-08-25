## system

你是固定的金融任务执行模型。请基于当前任务时可见的信息和提供的最终记忆集合完成方向判断。

你只能读取当前任务、任务时可见市场状态、当前新闻摘要和最终记忆集合。不得读取未选候选、候选分数、状态判断置信度、历史权重、当前任务标准答案、未来行情、其他实验条件输出或离线标签。

不同实验条件使用相同模板、模型、温度和输出协议。没有记忆时根据当前任务信息作答。prediction只能为“涨”或“跌”。只输出符合所附JSON Schema的JSON对象，不要输出Markdown代码围栏或补充说明。

## user

输出JSON Schema：
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "finance-memory-state-pilot/task-prediction-v1",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "prediction",
    "rationale"
  ],
  "properties": {
    "prediction": {
      "enum": [
        "涨",
        "跌"
      ]
    },
    "rationale": {
      "type": "string",
      "minLength": 1
    }
  }
}

本次输入：
{
  "task_context": {
    "task_id": "FIN-601600-2024-08-12",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-08-12T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-08-09",
      "trend": "下跌趋势",
      "volatility": "高波动",
      "volume": "量能正常",
      "technical_anchor": "空头排列",
      "return_5d_pct": -1.4085
    },
    "visible_information_ids": [
      "INFO-337f8e7fec12"
    ],
    "visible_information": [
      {
        "information_id": "INFO-337f8e7fec12",
        "topic": "综合",
        "temporal_type": "中性",
        "summary": "无显著新闻",
        "insight": "信息真空"
      }
    ]
  },
  "final_memory_set": [
    {
      "memory_id": "reflection_2024-08-06_2838036596931322392",
      "created_at": "2024-08-06T15:30:00+08:00",
      "applicability_condition": "市场状态=下跌趋势_量能正常; 趋势=下跌趋势; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:涨 | 理由:【核心对比】当前环境与SUCC案例高度吻合的关键点：(1)趋势状态为'下跌趋势'，SUCC_1和SUCC_2的复盘理由均强调'下跌趋势延续'；(2)宏观/技术锚点为'空头排列'，所有成功案例均发生在空头排列环境，技术派做空逻辑完全吻合；(3)5日涨跌幅-3.22%显示空头动能持续，与SUCC案例的'空头动能未衰竭'描述一致。【失败案例关键差异】FAIL_1和FAIL_2的复盘明确指出'关键差异在于：它们的趋势...'，暗示失败并非因为空头排列失效，而是因为当时趋势状态可能并非纯粹的下跌趋势（可能为震荡筑底）。当前'下跌趋势'明确，与FAIL案例存在本质区别。【结论】综合量能正常（未出现缩量诱多特征）、高波动（加速赶底信号）、下跌趋势确认等要素，当前背景与SUCC案例的相似度显著高于FAIL案例，初步直觉'跌'的逻辑成立。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-08-06",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false,
        "observed_at": "2024-08-06T15:30:00+08:00"
      },
      "fixed_tokens": 350
    },
    {
      "memory_id": "reflection_2024-07-26_3408874838647046426",
      "created_at": "2024-07-26T15:30:00+08:00",
      "applicability_condition": "市场状态=下跌趋势_量能正常; 趋势=下跌趋势; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:涨 | 理由:【正方】SUCC_1(2024-07-10)和SUCC_2(2024-06-03)的成功背景均为「空头排列」，与今日「空头排列」锚点完全吻合，技术派做空逻辑高度一致，支撑跌的预测。【反方】FAIL_1和FAIL_2虽也是空头排列，但关键差异在于：它们的趋势状态是「震荡横盘」而非「下跌趋势」——今日明确标注为「下跌趋势」且5日跌幅达-4.67%，与SUCC案例的宏观技术背景高度一致。此外，FAIL案例的失败多因「缩量诱多」陷阱，但今日量能状态为「量能正常」，不存在诱多特征。【权重判定】近期案例优先原则下，距今日最近的SUCC_1(2024-07-10)与今日背景匹配度最高；FAIL案例的失败根因（震荡横盘环境）与当前下跌趋势环境存在本质差异，不能简单套用。综合判断：支持跌的证据显著强于反对证据。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-07-26",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false,
        "observed_at": "2024-07-26T15:30:00+08:00"
      },
      "fixed_tokens": 323
    },
    {
      "memory_id": "reflection_2024-08-01_3557661871794807746",
      "created_at": "2024-08-01T15:30:00+08:00",
      "applicability_condition": "市场状态=下跌趋势_量能正常; 趋势=下跌趋势; 来源预测=涨",
      "content": "[复盘] 预测:涨 | 实际:跌 | 理由:【对比分析】成功案例 SUCC_1(7月10日) 和 SUCC_2(1月17日) 的5日涨跌幅均为负值(-1.35%, -3.19%)，而今日为+2.65%——这是一个关键差异点。今日实际上是上涨的，与成功案例的负向动量背景不符。失败案例 FAIL_1(7月26日) 和 FAIL_2(6月14日) 均在空头排列下误判为跌但实际上涨，它们的教训提示：当5日涨跌幅出现反向异动（明明在下跌趋势中却出现短期反弹）时，空头排列可能被诱多陷阱所利用。【核心矛盾】当前5日涨跌幅为+2.65%，表明虽然中长期趋势向下，但短期存在反弹动能，这与成功案例的纯下跌动量环境不同。【决策】优先采信离当前日期最近且亏损后果最严重的 FAIL_1 案例的警示，即使宏观技术锚点为空头排列，但短期正向异动应被视为警示信号而非继续追空的依据。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-08-01",
        "outcome_label": "跌",
        "reference_prediction": "涨",
        "reference_correct": false,
        "observed_at": "2024-08-01T15:30:00+08:00"
      },
      "fixed_tokens": 336
    },
    {
      "memory_id": "reflection_2024-07-10_7668064129596929178",
      "created_at": "2024-07-10T15:30:00+08:00",
      "applicability_condition": "市场状态=下跌趋势_量能正常; 趋势=下跌趋势; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正方（支持“跌”）】SUCC_1和SUCC_2的历史成功案例均发生在「空头排列」环境，技术派做空逻辑完全吻合当前背景。当前下跌趋势(-1.35%)与成功案例的宏观技术锚点高度一致。\n\n【反方（支持否决）】FAIL_1和FAIL_2虽然也是空头排列，但关键差异在于：①趋势状态为「震荡横盘」而非「下跌趋势」；②波动状态为「高波动」而非「正常波动」。失败案例揭示：高波动+震荡横盘环境下，空头排列可能触发诱多陷阱。\n\n【关键判断】当前环境与成功案例的相似度远高于失败案例：当前是「下跌趋势+空头排列+正常波动」，与SUCC_x的「空头排列+下跌动能」背景高度吻合；而FAIL案例则是「震荡横盘+高波动」的组合，这是本质区别。5日跌幅-1.35%虽小于SUCC_2的-3.19%，但仍在下跌趋势框架内。\n\n【决策】维持跌的判断，置信度75%。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-07-10",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-07-10T15:30:00+08:00"
      },
      "fixed_tokens": 349
    }
  ]
}
