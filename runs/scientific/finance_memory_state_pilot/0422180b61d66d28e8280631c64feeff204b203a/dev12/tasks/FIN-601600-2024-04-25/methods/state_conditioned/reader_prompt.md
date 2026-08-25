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
    "task_id": "FIN-601600-2024-04-25",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-04-25T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-04-24",
      "trend": "震荡横盘",
      "volatility": "高波动",
      "volume": "量能正常",
      "technical_anchor": "空头排列",
      "return_5d_pct": -4.6835
    },
    "visible_information_ids": [
      "INFO-cb807fb4c5da"
    ],
    "visible_information": [
      {
        "information_id": "INFO-cb807fb4c5da",
        "topic": "综合",
        "temporal_type": "中性",
        "summary": "无显著新闻",
        "insight": "信息真空"
      }
    ]
  },
  "final_memory_set": [
    {
      "memory_id": "reflection_2024-01-16_4828899746964504446",
      "created_at": "2024-01-16T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比分析今日环境与SUCC_1案例：\n\n【支持“跌”直觉的因素】\n- 空头排列环境完全吻合，SUCC_1案例在相同技术锚点下预测下跌成功，逻辑成立\n- 5日涨跌幅-0.50%延续小幅回调趋势，符合技术派做空预期\n- 宏观/技术锚点明确，做空逻辑有技术支撑\n\n【质疑“跌”直觉的因素】\n- 震荡横盘+正常量能状态与SUCC_1背景存在差异——SUCC_1案例中实际市场走势未被完整记录，无法确认其真实市场特征\n- 多空力量在震荡横盘格局下相对平衡，单边下跌概率降低\n- 正常波动+正常量能表明市场未出现恐慌性抛售，做空动能不足\n\n【关键矛盾】\n空头排列支持做空，但震荡横盘特征与单边下跌环境不符。正反证据冲突严重。\n\n【决策】\n尽管空头排列技术面偏空，但结合震荡横盘格局，预测单边下跌的置信度应降低。综合判断：最终方向维持“跌”，但因多空平衡特征显著，置信度设置为55%（低于60%阈值）。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-01-16",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-01-16T15:30:00+08:00"
      },
      "fixed_tokens": 370
    },
    {
      "memory_id": "reflection_2024-01-17_1639958207187386258",
      "created_at": "2024-01-17T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正方（支持“跌”）】历史成功案例SUCC_1（1月16日）和SUCC_2（1月8日）均在空头排列环境下预测下跌成功，技术逻辑完全吻合今日市场背景。当前宏观/技术锚点为\"空头排列\"，技术派做空逻辑成立。5日涨跌幅-3.19%显示短期下跌趋势延续，空头动能未衰竭。\n\n【反方（质疑“跌”）】成功案例背景存在关键差异：SUCC_1的5日涨跌幅仅-0.50%（小幅回调），SUCC_2未披露涨跌幅数据。而当前5日涨跌幅已达-3.19%，说明下跌已发生且跌幅显著，\"追空\"风险收益比下降。更重要的是，当前趋势状态为\"震荡横盘\"而非单边下跌，正常量能+正常波动表明多空力量相对平衡，市场并未呈现SUCC案例中的单边空头格局。\n\n【辩证结论】当前市场更接近\"下跌后的震荡消化\"而非\"持续单边下跌\"。空头排列的技术压力确实存在，但-3.19%的跌幅已部分释放做空动能，追空胜率下降。正反证据冲突，置信度需下调。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-01-17",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-01-17T15:30:00+08:00"
      },
      "fixed_tokens": 387
    },
    {
      "memory_id": "reflection_2024-01-08_7900531323572241136",
      "created_at": "2024-01-08T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比分析今日环境与案例背景：\n\n【支持“跌”直觉的因素】\n- SUCC_x（若有）通常对应空头排列环境，今日空头排列吻合\n- 技术锚点明确，技术派做空逻辑成立\n\n【质疑“跌”直觉的因素】\n- 震荡横盘+正常量能表明市场并非单边弱势，多空力量平衡\n- 5日涨跌幅0%显示下方存在支撑，空头未形成有效突破\n- FAIL_y（若有）可能显示空头排列+横盘环境常出现“假突破后反弹”\n- **关键风险**：暂无成功案例支撑 → 预测模型对此类环境缺乏验证，逻辑基础薄弱\n\n【辩证判断】\n虽然技术面空头排列支持下跌直觉，但市场实际表现为多空平衡（横盘+量能正常），且无案例验证该情景下的下跌有效性。综合来看，正反证据冲突，初次直觉的可靠性不足，应降低置信度。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-01-08",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-01-08T15:30:00+08:00"
      },
      "fixed_tokens": 312
    }
  ]
}
