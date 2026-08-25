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
    "task_id": "FIN-600519-2024-09-04",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-09-04T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-09-03",
      "trend": "下跌趋势",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "空头排列",
      "return_5d_pct": 0.3661
    },
    "visible_information_ids": [
      "INFO-125647e7b8fd",
      "INFO-8780a0936589",
      "INFO-6743b98f339f",
      "INFO-c4b331f910f3",
      "INFO-b8716397bba0",
      "INFO-4b9b44052946",
      "INFO-567f08153a69",
      "INFO-fa48e4b53c8d"
    ],
    "visible_information": [
      {
        "information_id": "INFO-125647e7b8fd",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "飞天茅台及名酒价格下降，白酒股09-02深度调整",
        "insight": "高端白酒价格下行压力直接压制白酒股估值，09-03酒博会举办或对冲部分悲观情绪，但价格趋势需持续跟踪"
      },
      {
        "information_id": "INFO-8780a0936589",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "09-03沪指跌破关口，银行行业跌幅最大，A股09-01可能反弹",
        "insight": "沪指失守关键位置但市场存反弹预期，银行股补跌通常为调整尾声信号，短线底部特征初现"
      },
      {
        "information_id": "INFO-6743b98f339f",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台业绩增速放缓，但位列重仓股榜首，09-02披露半年报",
        "insight": "业绩增速放缓构成负面压力，但作为机构重仓股且已披露半年报，短期超预期下跌风险有限，属滞后确认信息"
      },
      {
        "information_id": "INFO-c4b331f910f3",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "食品饮料行业09-02跌幅最大，09-03转为上涨，ROE蝉联榜首",
        "insight": "行业短期波动剧烈，09-02深度调整后09-03强势反弹，盈利能力仍领先，短线超跌反弹特征明显"
      },
      {
        "information_id": "INFO-b8716397bba0",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "09-03贵州茅台净流出资金，同时食品饮料行业获融资净买入、转融券余额下降",
        "insight": "贵州茅台遭资金主动净流出，但行业整体获融资资金流入，转融券余额下降反映做空力量减弱，短线资金面偏中性"
      },
      {
        "information_id": "INFO-4b9b44052946",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "分析师看好大盘股，机构看好内需修复，外资减持食品饮料",
        "insight": "机构研判偏正面但外资实际减持，形成预期与资金流向背离，需关注外资动向持续性"
      },
      {
        "information_id": "INFO-567f08153a69",
        "topic": "资金",
        "temporal_type": "超前",
        "summary": "私募加仓股票，上市公司增加回购增持",
        "insight": "私募和上市公司逆势回购增持，属积极信号，但属事前公告而非已发生事实，时效性待观察"
      },
      {
        "information_id": "INFO-fa48e4b53c8d",
        "topic": "噪音",
        "temporal_type": "滞后",
        "summary": "酒博会举办、黄酒产业大会、公司揭牌、宗馥莉接任等事件",
        "insight": "行业展会及人事变动等非实质性信息，对股价无直接影响力"
      }
    ]
  },
  "final_memory_set": []
}
