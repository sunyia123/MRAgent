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
    "task_id": "FIN-600519-2024-06-12",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-06-12T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-06-11",
      "trend": "下跌趋势",
      "volatility": "低波动",
      "volume": "放量异常",
      "technical_anchor": "空头排列",
      "return_5d_pct": -3.8578
    },
    "visible_information_ids": [
      "INFO-9b9de3961184",
      "INFO-7ac7b2113e5d",
      "INFO-4334d8c5baf5",
      "INFO-988c3d93cb70",
      "INFO-3daed4f02a31",
      "INFO-6538d4d9db6c",
      "INFO-7eb7f42637a8",
      "INFO-1d5384674dfc"
    ],
    "visible_information": [
      {
        "information_id": "INFO-9b9de3961184",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台股价06-11大幅下跌，批价同步下行，平价茅台政策暂停",
        "insight": "茅台量价齐跌反映高端白酒需求走弱，平价政策暂停削弱渠道活力。股价跌破关键关口，技术面与基本面双重恶化，短期或延续弱势。"
      },
      {
        "information_id": "INFO-7ac7b2113e5d",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "北向资金连续减持食品饮料(06-06、06-11)，单日减仓贵州茅台规模显著",
        "insight": "外资持续撤离食品饮料板块，反映对短期消费景气度担忧。贵州茅台作为板块龙头被重点减持，将对股价形成直接抛压。"
      },
      {
        "information_id": "INFO-4334d8c5baf5",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "食品饮料行业整体下跌，中小酒企销售额下滑，蓝莓价格下跌",
        "insight": "行业景气度下行压力向全产业链传导，中小酒企抗风险能力更弱。消费复苏低于预期，板块估值承压。"
      },
      {
        "information_id": "INFO-988c3d93cb70",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "两融余额06-06缩水，融资净卖出行业",
        "insight": "杠杆资金收缩反映市场风险偏好下降，融资客减仓行为将放大个股波动。"
      },
      {
        "information_id": "INFO-3daed4f02a31",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "融资客逆势加仓贵州茅台06-06",
        "insight": "融资客左侧布局意图明显，但可能成为后续强平压力源。若股价继续下跌，杠杆资金踩踏风险需警惕。"
      },
      {
        "information_id": "INFO-6538d4d9db6c",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "基金投顾增配食品饮料06-10",
        "insight": "机构主动增配为板块提供边际增量，但时点略滞后于股价下跌，或为逢低配置行为，非抄底信号。"
      },
      {
        "information_id": "INFO-7eb7f42637a8",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "消费提振推动白酒动销06-11",
        "insight": "政策面利好已在前期消化，具体动销数据待验证，当前股价走势与乐观预期背离。"
      },
      {
        "information_id": "INFO-1d5384674dfc",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "郎酒06-11举行制曲大典、发布红花郎·红10及新品06-10",
        "insight": "品牌营销活动短期对股价影响有限，属于常规经营动作。但新品发布或为旺季蓄力。"
      }
    ]
  },
  "final_memory_set": []
}
