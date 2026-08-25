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
    "task_id": "FIN-601600-2024-05-29",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-05-29T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-05-28",
      "trend": "上涨趋势",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 0.7042
    },
    "visible_information_ids": [
      "INFO-71654817ecb4",
      "INFO-ff3c6a74eccf",
      "INFO-c1a4f381a0c6",
      "INFO-6b2b577ee0e0",
      "INFO-3391f6e90885",
      "INFO-3625f63e8399",
      "INFO-c11f669ddbbb",
      "INFO-6b8a6c02028a"
    ],
    "visible_information": [
      {
        "information_id": "INFO-71654817ecb4",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "05-28深化电力体制改革相关政策发布，可能对有色金属等高耗能行业的用电成本和需求侧产生深远影响。",
        "insight": "电力体制改革属于顶层设计，若能降低电解铝等高耗能行业用电成本，将直接提升相关企业盈利能力，具有中长期配置价值。"
      },
      {
        "information_id": "INFO-ff3c6a74eccf",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "05-28有色金属概念逆市走强，涵盖有色ETF涨幅领先、冶炼和压延加工业增长、板块开盘拉升等多维度表现，同日大宗商品价格回落形成对冲。",
        "insight": "有色金属板块当日表现强势，但需注意大宗商品价格回落形成基本面压制。情绪驱动成分较高，持续性取决于价格能否企稳回升。"
      },
      {
        "information_id": "INFO-c1a4f381a0c6",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "05-27铜价创历史新高，同日有色金属获资金净买入，反映大宗商品正处于强势周期。",
        "insight": "铜价创新高代表商品牛市延续，对铜矿企业和有色金属板块整体形成价值重估逻辑，具有中期配置意义。"
      },
      {
        "information_id": "INFO-6b2b577ee0e0",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "05-28云铝股份加快复产进度，属于供给侧扩张信号，可能影响未来铝市场供需平衡和价格走势。",
        "insight": "复产加快意味着供给端放量，若下游需求未能同步增长，可能对铝价形成压制。需关注实际复产节奏和市场需求匹配度。"
      },
      {
        "information_id": "INFO-3391f6e90885",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "05-28大宗商品价格回落，与有色金属概念走强形成背离，对上游原材料企业利润预期形成负面压制。",
        "insight": "成本端价格下跌短期压缩利润，但若下游需求保持韧性，中期利好加工制造企业。需观察持续时间。"
      },
      {
        "information_id": "INFO-3625f63e8399",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "05-28有2只ETF发布清盘预警，05-27有2只基金发布清盘预警，行业层面出现产品清盘风险苗头。",
        "insight": "ETF清盘预警反映部分产品规模过小导致流动性风险，若集中出现可能影响相关标的短期资金面，但对行业实质影响有限。"
      },
      {
        "information_id": "INFO-c11f669ddbbb",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "05-28南向资金加仓高股息资产，同日ETF资金抢筹现象出现，反映机构资金短期配置偏好。",
        "insight": "南向资金持续流入高股息资产代表长期配置方向，对相关标的形成增量资金支撑，具有一定参考价值。"
      },
      {
        "information_id": "INFO-6b8a6c02028a",
        "topic": "资金",
        "temporal_type": "超前",
        "summary": "05-27出现上市公司抛减持计划，属于资金面的超前信号，可能对短期股价形成抛压。",
        "insight": "减持计划反映内部人对未来股价的判断，若减持规模较大可能形成短期压力，但需观察实际执行情况。"
      }
    ]
  },
  "final_memory_set": []
}
