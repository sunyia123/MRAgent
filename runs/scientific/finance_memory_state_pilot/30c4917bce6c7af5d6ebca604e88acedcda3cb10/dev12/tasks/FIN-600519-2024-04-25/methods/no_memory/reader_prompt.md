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
    "task_id": "FIN-600519-2024-04-25",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-04-25T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-04-24",
      "trend": "上涨趋势",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 1.4361
    },
    "visible_information_ids": [
      "INFO-199f6767393c",
      "INFO-81a4c0e0a94c",
      "INFO-4b757b503555",
      "INFO-e0d8ae6a7483",
      "INFO-96de188075d5",
      "INFO-896bbc270a88",
      "INFO-83d5dcfe946e",
      "INFO-d7dfdaa22aec"
    ],
    "visible_information": [
      {
        "information_id": "INFO-199f6767393c",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台(04-22)宣布提高分红率，多位基金经理(04-22)调仓或加仓贵州茅台，刘琦重仓持有。",
        "insight": "提高分红率直接提升投资者回报预期，增强持股信心；明星基金经理集体加仓具有示范效应，是滞后确认的机构认可信号。"
      },
      {
        "information_id": "INFO-81a4c0e0a94c",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "北向资金连续多日(04-23、04-24)增持食品饮料行业及贵州茅台，多条相关买入/净买入/吸金新闻确认资金流入事实。",
        "insight": "北向资金持续流入反映国际投资者对白酒龙头及消费板块的配置信心，通常对股价有正向支撑作用，是滞后确认的资金面改善信号。"
      },
      {
        "information_id": "INFO-4b757b503555",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "04-24消费支撑经济增长，反映一季度经济数据中消费贡献突出。04-23瑞银上调指数评级。",
        "insight": "宏观政策支持消费的大方向明确，为消费板块提供中期估值支撑。"
      },
      {
        "information_id": "INFO-e0d8ae6a7483",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "白酒板块04-22回暖、酿酒板块拉升、白酒股活跃走强，食品饮料行业04-23上涨，04-24食品饮料ETF上涨，消费赛道04-22反弹，消费指数上涨。",
        "insight": "消费板块整体处于回暖趋势中，白酒作为消费核心资产受益于行业景气回升，是滞后确认的板块机会信号。"
      },
      {
        "information_id": "INFO-96de188075d5",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "食品饮料ETF在04-23出现行业净流出(负面)，04-24同时出现净流出(负面)与净流入(正面)矛盾信号；贵州茅台04-24资金净流出与净买入并存，当日成交额12.87亿元，04-23超25亿元。",
        "insight": "资金流向出现分化，短期多空博弈激烈。成交额放大但股价表现不一致，显示市场对短期走势存在分歧。"
      },
      {
        "information_id": "INFO-896bbc270a88",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "04-23散花飞天(茅台系列酒)价格下跌，04-24海关查获侵权茅台酒。",
        "insight": "飞天价格下跌反映茅台系列酒供需边际转弱，是行业景气的滞后警示信号；侵权查获对品牌有正向保护作用。"
      },
      {
        "information_id": "INFO-83d5dcfe946e",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "04-22张坤减持贵州茅台，04-23贵州茅台遭融资净卖出，04-24贵州茅台股价下跌。",
        "insight": "明星基金经理减持与融资客净卖出形成短期利空压制，但与北向资金增持形成对冲，多空博弈明显。"
      },
      {
        "information_id": "INFO-d7dfdaa22aec",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "04-24糖酒会开幕(成都)，为食品饮料行业重要展会，期间将展示新品、探讨行业趋势。",
        "insight": "糖酒会是行业风向标，展会期间的信息可能影响短期市场情绪，具有一定前瞻指引意义。"
      }
    ]
  },
  "final_memory_set": []
}
