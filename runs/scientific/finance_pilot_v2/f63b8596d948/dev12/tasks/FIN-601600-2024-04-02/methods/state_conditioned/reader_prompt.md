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
    "task_id": "FIN-601600-2024-04-02",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-04-02T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-04-01",
      "trend": "震荡横盘",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 0.7884
    },
    "visible_information_ids": [
      "INFO-cb826cd9d286"
    ],
    "visible_information": [
      {
        "information_id": "INFO-cb826cd9d286",
        "topic": "综合",
        "temporal_type": "中性",
        "summary": "无显著新闻",
        "insight": "信息真空"
      }
    ]
  },
  "final_memory_set": [
    {
      "memory_id": "reflection_2024-03-13_1394856683498504343",
      "created_at": "2024-03-13T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=涨",
      "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【正反辩证分析】\n\n**正面证据（支持涨）：**\n- 当前技术锚点：多头排列（顺势看涨背景）\n- 量能状态正常，趋势稳定\n- 5日涨幅2.53%显示市场温和上行\n- 波动状态正常，无异常风险信号\n\n**反面证据（警示风险）：**\n- 历史成功案例(SUCC_1/SUCC_2)的核心逻辑是**空头排列下的逆势做多**\n- 当前环境是**多头排列**（性质相反）\n- 复盘已明确指出存在「根本性矛盾」：成功案例在空头背景中预测涨，而当前是多头背景\n\n**辩证结论：**\n成功案例(SUCC_1)的成功逻辑是「在空头背景中逆势做多」，而当前环境是「多头背景下的顺势做多」，两者本质不同，不可简单类比。当前环境应采用**顺势逻辑**而非逆向参考。\n\n**风险评级：** 中等（因技术锚点与成功案例存在本质冲突）",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-03-13",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true,
        "observed_at": "2024-03-13T15:30:00+08:00"
      },
      "fixed_tokens": 332
    }
  ]
}
