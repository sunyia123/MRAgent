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
    "task_id": "FIN-600519-2024-05-13",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-05-13T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-05-10",
      "trend": "上涨趋势",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 1.7977
    },
    "visible_information_ids": [
      "INFO-455b9e800847",
      "INFO-b8e14261de1e",
      "INFO-e79ec9e7cb0b",
      "INFO-f553afba42b6",
      "INFO-1ec4a0012ca9",
      "INFO-27409b985fbb",
      "INFO-927f7c209a1e",
      "INFO-d75b865826e2"
    ],
    "visible_information": [
      {
        "information_id": "INFO-455b9e800847",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "5月9日，主力资金净卖出贵州茅台，食品饮料行业整体遭遇主力撤离",
        "insight": "主力资金大幅流出通常意味着机构投资者短期看淡，存在抛压风险。但需结合流出时机判断是否为调仓行为，而非基本面恶化。"
      },
      {
        "information_id": "INFO-b8e14261de1e",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "2024年5月8日至13日期间，北向资金连续多个交易日净买入贵州茅台，累计买入规模显著",
        "insight": "北向资金持续流入反映海外投资者对贵州茅台的信心增强，通常被视为股价的积极信号。这类资金流向具有领先指标的参考价值，可能预示短期反弹机会。"
      },
      {
        "information_id": "INFO-e79ec9e7cb0b",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "张德芹主持召开经销商座谈会，强化厂商关系，强调反腐与合作",
        "insight": "新任领导通过座谈会稳定渠道信心，体现管理层对市场掌控的积极态度。经销商关系改善有助于维护价格体系稳定，对未来销量和业绩具有正面预期作用。"
      },
      {
        "information_id": "INFO-f553afba42b6",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "五粮液、洋河股份发布财报；贵州茅台实现业绩增长",
        "insight": "头部酒企业绩增长验证行业景气度，但股价表现与业绩背离反映市场对高估值下增长持续性的担忧。财报属于滞后指标，对短期股价影响有限。"
      },
      {
        "information_id": "INFO-1ec4a0012ca9",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "行业迎来估值修复，食品饮料行业获融资净买入",
        "insight": "估值修复预期反映市场情绪拐点，若配合资金持续流入，行业可能迎来阶段性反弹机会。"
      },
      {
        "information_id": "INFO-27409b985fbb",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "5月13日融资客增持食品饮料行业；5月8日融资净买入行业",
        "insight": "杠杆资金加仓显示散户及激进资金对行业反弹的预期，可作为情绪回暖的滞后验证信号。"
      },
      {
        "information_id": "INFO-927f7c209a1e",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台股价5月9日下跌，5月8日再度调整下跌",
        "insight": "股价下跌是结果而非原因，反映短期市场抛压。需结合资金流向判断下跌性质——恐慌抛售还是正常调整。"
      },
      {
        "information_id": "INFO-d75b865826e2",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "港交所调整北向资金披露规则；资金加仓A股",
        "insight": "制度性调整影响信息披露透明度，属于市场基础设施变化，对个股直接影响有限。"
      }
    ]
  },
  "final_memory_set": []
}
