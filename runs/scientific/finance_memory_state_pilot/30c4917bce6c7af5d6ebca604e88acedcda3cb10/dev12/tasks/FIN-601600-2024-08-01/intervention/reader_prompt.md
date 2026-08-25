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
    "task_id": "FIN-601600-2024-08-01",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-08-01T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-07-31",
      "trend": "下跌趋势",
      "volatility": "高波动",
      "volume": "量能正常",
      "technical_anchor": "空头排列",
      "return_5d_pct": 0.9511
    },
    "visible_information_ids": [
      "INFO-43459e451e98",
      "INFO-f12c8102228b",
      "INFO-9e8fd60fdf85",
      "INFO-5acc2cb55d97",
      "INFO-a4fe5d5a815e",
      "INFO-79a3bdb164ff",
      "INFO-2efa8f1e5b01",
      "INFO-099ddaa4586d"
    ],
    "visible_information": [
      {
        "information_id": "INFO-43459e451e98",
        "topic": "资金/经营",
        "temporal_type": "滞后",
        "summary": "盛屯矿业被实施ST（07-31）",
        "insight": "公司因经营或财务问题被实施特别处理，属于重大负面事件。通常意味着公司存在重大风险，如持续亏损、财务造假、内部控制重大缺陷等。复牌后大概率连续跌停，投资者需规避。"
      },
      {
        "information_id": "INFO-f12c8102228b",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "纳入碳市场（07-31）",
        "insight": "有色金属冶炼属于高耗能行业，纳入碳市场将增加碳排放成本。对中小企业冲击较大，行业集中度可能提升。龙头企业需关注碳配额成本上升风险。"
      },
      {
        "information_id": "INFO-9e8fd60fdf85",
        "topic": "资金/经营",
        "temporal_type": "超前",
        "summary": "中国铝业披露回购预案（07-31）",
        "insight": "回购预案尚未实施，但已向市场传递管理层对公司价值的认可和信心。回购实施后将直接减少流通股本、提升EPS，对股价形成支撑。回购价格和数量是关键信息。"
      },
      {
        "information_id": "INFO-5acc2cb55d97",
        "topic": "资金/经营",
        "temporal_type": "滞后",
        "summary": "ETF资金净流出07-30、融资减仓有色金属07-29",
        "insight": "资金从有色金属ETF流出、融资余额下降，反映杠杆资金短期看淡该板块。可能意味着板块短期承压，情绪转弱。"
      },
      {
        "information_id": "INFO-a4fe5d5a815e",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "有色金属企业利润增长、工业增加值增长（07-29、07-31）",
        "insight": "行业基本面数据持续向好，反映有色金属行业景气度提升。利润增长对板块估值形成支撑，中长期利好相关龙头股。"
      },
      {
        "information_id": "INFO-79a3bdb164ff",
        "topic": "资金/经营",
        "temporal_type": "超前",
        "summary": "上市公司实施回购（07-30）",
        "insight": "回购实施后直接减少流通股本，提升每股盈利和股东回报。对相关个股股价形成支撑，属于积极信号。"
      },
      {
        "information_id": "INFO-2efa8f1e5b01",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "有色金属ETF基金、板块整体上涨（07-31）",
        "insight": "有色金属相关ETF和板块集体上涨，反映当日市场情绪和资金轮动偏好。短期对相关个股有正向刺激，但属于当日行情总结，非前瞻性信息。"
      },
      {
        "information_id": "INFO-099ddaa4586d",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "青岛港开通氧化铝海铁联运班列、铁路货运改革促氧化铝运输（07-30）",
        "insight": "降低氧化铝运输成本，提升物流效率。对氧化铝生产地和消费地的企业均构成利好，有助于改善相关企业盈利能力。"
      }
    ]
  },
  "final_memory_set": []
}
