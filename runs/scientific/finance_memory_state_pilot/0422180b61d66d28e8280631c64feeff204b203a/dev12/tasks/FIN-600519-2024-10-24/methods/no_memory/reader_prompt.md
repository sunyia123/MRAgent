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
    "task_id": "FIN-600519-2024-10-24",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-10-24T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-10-23",
      "trend": "上涨趋势",
      "volatility": "高波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 2.5883
    },
    "visible_information_ids": [
      "INFO-d58dfff3a2b8",
      "INFO-1bec9f2e35f4",
      "INFO-4e26c7693388",
      "INFO-1bbfb11b38a0",
      "INFO-9612c9862182",
      "INFO-f1134124fd79",
      "INFO-018fb9928a6f",
      "INFO-18c89b1789cc"
    ],
    "visible_information": [
      {
        "information_id": "INFO-d58dfff3a2b8",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "10-22政治局会议部署促消费+10-23 LPR下调+10-22社零总额增长",
        "insight": "宏观政策三连发：货币宽松叠加消费刺激政策，形成量价双宽格局。LPR下调降低融资成本，政治局定调促消费直接利好消费品，直接提振白酒板块估值预期。"
      },
      {
        "information_id": "INFO-1bec9f2e35f4",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "经销商降价销售茅台/飞天茅台(10-21~22)、茅台价格下行(10-22)、电商冲击终端市场(10-23)、茅台保健酒厂查处违规销售(10-21)、员工讨薪(10-23)",
        "insight": "终端价格体系出现松动信号，经销商降价反映需求端疲软或库存压力。茅台保健酒违规销售被查叠加员工讨薪，暴露局部管理问题，需评估是否蔓延至主业。"
      },
      {
        "information_id": "INFO-4e26c7693388",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台遭融资净卖出(10-23)、融资减持贵州茅台(10-24)、融券余额居首(10-21)、主力资金净流出(10-21)、两融余额增加(10-22~23)",
        "insight": "融资净卖出与融券余额居首反映短期做空动能积聚，但两融余额整体增加显示市场杠杆情绪回暖。外资加仓贵州茅台与国内融资净卖出形成对比，内外资短期分歧明显。"
      },
      {
        "information_id": "INFO-1bbfb11b38a0",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台发生大宗交易(10-23)、外资加仓贵州茅台(10-24)、北向资金成交贵州茅台(10-22)、位列沪股通前三(10-23)",
        "insight": "外资逆势加仓释放积极信号，大宗交易需关注买卖双方背景。外资动向与国内杠杆资金形成对冲，中长期外资判断更值得关注。"
      },
      {
        "information_id": "INFO-9612c9862182",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "茅台酱香系列酒增加授权电商(10-24)、茅台调整渠道稳定市场(10-21)",
        "insight": "茅台主动调整渠道策略，扩授权电商应对终端压力，属于被动优化。短期难以快速扭转价格体系颓势，但长期有助于渠道扁平化。"
      },
      {
        "information_id": "INFO-f1134124fd79",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "食品饮料板块拉升/上涨/上扬(10-22)、酿酒板块走强(10-22)、消费ETF上涨(10-22)、ETF成交额突破/净申购(10-22)、消费ETF成交活跃(10-21)",
        "insight": "板块整体强势表现，ETF资金净申购显示机构投资者积极布局，情绪回暖信号明显，短期有望延续。"
      },
      {
        "information_id": "INFO-018fb9928a6f",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "食品饮料行业下跌(10-21)、贵州茅台股价下跌(10-21)",
        "insight": "10-21出现明显回调，与后续上涨形成V型走势，短期波动不改中期趋势。"
      },
      {
        "information_id": "INFO-18c89b1789cc",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "珍酒新增产能(10-22)",
        "insight": "酱酒产能持续扩张，中期可能加剧行业竞争，对价格体系形成潜在压力。"
      }
    ]
  },
  "final_memory_set": []
}
