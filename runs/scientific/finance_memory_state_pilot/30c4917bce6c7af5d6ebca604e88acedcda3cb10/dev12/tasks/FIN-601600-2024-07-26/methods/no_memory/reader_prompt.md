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
    "task_id": "FIN-601600-2024-07-26",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-07-26T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-07-25",
      "trend": "下跌趋势",
      "volatility": "高波动",
      "volume": "量能正常",
      "technical_anchor": "空头排列",
      "return_5d_pct": -8.0666
    },
    "visible_information_ids": [
      "INFO-8300a59c3efc",
      "INFO-b86f9d0ad851",
      "INFO-c138a82c6592",
      "INFO-250aa22d6f2f",
      "INFO-2ce13ad81afc",
      "INFO-be217af583e3",
      "INFO-351ed91febbe",
      "INFO-e948743f6137"
    ],
    "visible_information": [
      {
        "information_id": "INFO-8300a59c3efc",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "07-25贵金属和铜价暴跌，有色金属板块连续3天下跌(07-23-07-25)，中国铝业股价同步下跌",
        "insight": "大宗商品价格下跌直接压缩有色金属企业利润空间，短期内对板块形成戴维斯双杀效应。但高盛同日看涨金价，市场存在分歧。"
      },
      {
        "information_id": "INFO-b86f9d0ad851",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "07-23至07-25期间，有色金属板块持续出现资金净流出，包括ETF主力资金净流出和个股资金外流，累计超过10次重复报告",
        "insight": "短期资金持续撤离反映市场对该板块短期走势悲观，可能由贵金属铜价暴跌驱动。资金面与技术面形成负反馈循环，若无重大利好难以快速反转。"
      },
      {
        "information_id": "INFO-c138a82c6592",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "07-24五部门联合发布电解铝节能降碳专项行动计划，07-25发布降碳计划/节能降碳计划，国家发改委同步发布专项行动计划",
        "insight": "政策层面推动电解铝行业供给侧改革，中长期将提升行业集中度与龙头定价权。短期内部分高耗能产能可能面临技改压力。"
      },
      {
        "information_id": "INFO-250aa22d6f2f",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "07-24五部门推动电解铝行业数字化升级，生态环境部加快纳入铝冶炼行业至碳排放管控",
        "insight": "监管趋严将增加中小企业合规成本，行业头部化趋势加速。数字智能化改造短期增加资本开支，中长期降本增效。"
      },
      {
        "information_id": "INFO-2ce13ad81afc",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "07-23北向资金增持有色金属板块(2次重复)，与同期板块下跌形成背离",
        "insight": "北向资金逆势抄底可能反映外资对板块长期配置价值的判断，与国内资金短期悲观形成对比，需观察后续持续性。"
      },
      {
        "information_id": "INFO-be217af583e3",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "07-24国资委公布考核结果，中国铝业获评A级企业(07-24)",
        "insight": "A级评定提升企业融资便利性和市场信誉，短期对股价有正向催化，但属于确认性利好，冲击力有限。"
      },
      {
        "information_id": "INFO-351ed91febbe",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "07-25蜀道集团入主宏达股份，实控人变更",
        "insight": "国企入主通常带来资源整合预期和信用背书，但宏达股份基本面改善需观察资产注入进展，当前属于事件驱动型机会。"
      },
      {
        "information_id": "INFO-e948743f6137",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "07-24风电股逆市上涨，07-25创业板公司业绩预增",
        "insight": "新能源细分赛道独立于大盘走强，反映资金调仓迹象。创业板业绩预增若超预期可能带动成长风格回暖。"
      }
    ]
  },
  "final_memory_set": []
}
