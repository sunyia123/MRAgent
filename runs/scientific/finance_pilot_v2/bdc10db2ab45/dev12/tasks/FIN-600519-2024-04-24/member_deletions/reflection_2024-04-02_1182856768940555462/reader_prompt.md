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
    "task_id": "FIN-600519-2024-04-24",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-04-24T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-04-23",
      "trend": "上涨趋势",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 1.2009
    },
    "visible_information_ids": [
      "INFO-44fb4f302d5e",
      "INFO-102a3aa86854",
      "INFO-2ce0d60420da",
      "INFO-d228619dc85c",
      "INFO-2798d157412b",
      "INFO-40a2b3f205c0",
      "INFO-71b8b7571ed3",
      "INFO-2f0ae14ffb0c"
    ],
    "visible_information": [
      {
        "information_id": "INFO-44fb4f302d5e",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台在04-22宣布提高分红率，现金分红比例大幅提升。",
        "insight": "提高分红率是重大利好，直接提升投资者回报预期，增强股东权益。通常高分红公司在弱势市场中更具防御性，此举有望吸引价值型和养老型资金配置。"
      },
      {
        "information_id": "INFO-102a3aa86854",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "张坤、周蔚文、朱少醒等多位顶流基金经理在04-21至04-22期间集中减持贵州茅台。",
        "insight": "明星基金经理集体减持有较强的信号效应，可能反映对短期估值或基本面边际变化的担忧。此类滞后公开信息往往已在市场中消化，但对其他资金有风向标作用。"
      },
      {
        "information_id": "INFO-2ce0d60420da",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "04-22基金加仓贵州茅台，同时张坤等人减持，出现基金层面加仓与明星基金经理减仓的背离。",
        "insight": "资金面出现明显分歧：非明星基金经理或主动基金在加仓，而明星顶流在减持。可能反映机构投资者对贵州茅台短期走势的策略分化，需关注后续仓位变化持续性。"
      },
      {
        "information_id": "INFO-d228619dc85c",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "04-21散花飞天价格下跌，茅台酒价格同步下跌，老酒价格回落。",
        "insight": "高端白酒价格下行压力显现，可能反映渠道库存压力或需求边际走弱。对贵州茅台等高端品牌定价体系有一定负面影响，需持续跟踪批价走势。"
      },
      {
        "information_id": "INFO-2798d157412b",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "北向资金在04-21净卖出贵州茅台约7亿元后，于04-22转为净买入约18.87亿元；同时食品饮料行业获北向资金增持。",
        "insight": "北向资金短期对贵州茅台出现明显分歧，从净卖出转为净买入，体现外资短期波动较大。增持食品饮料行业整体与个股减持并存，显示北向资金在板块内进行结构性调仓。"
      },
      {
        "information_id": "INFO-40a2b3f205c0",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "白酒板块回暖、酿酒板块拉升、白酒股走强，食品饮料行业上涨，主要消费ETF、食品ETF同步上涨，消费指数上扬，消费赛道反弹。",
        "insight": "多维度数据显示食品饮料及白酒板块集体做多，ETF资金持续流入消费赛道。板块效应明显，资金共识度高，短期可持续性较强。"
      },
      {
        "information_id": "INFO-71b8b7571ed3",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "04-21中小酒类股出现跌停，与白酒龙头走强形成分化。",
        "insight": "板块内部出现明显分化，资金向头部酒企集中，中小酒企承压。这符合市场龙头效应趋势，但跌停数量异常需关注系统性风险。"
      },
      {
        "information_id": "INFO-2f0ae14ffb0c",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "04-22融资净买入贵州茅台，04-23转为融资净卖出，呈现短期杠杆资金频繁进出。",
        "insight": "融资资金快进快出显示杠杆投资者对贵州茅台短期看法波动较大，情绪化特征明显。通常融资净卖出连续出现时需警惕短期回调风险。"
      }
    ]
  },
  "final_memory_set": [
    {
      "memory_id": "reflection_2024-04-03_4559315218613513144",
      "created_at": "2024-04-03T15:30:00+08:00",
      "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:涨 | 理由:【正反辩证分析】\n\n1. **与FAIL_1（2024-03-06）的相似度极高**：\n   - 量能状态一致（量能正常）\n   - 波动状态一致（低波动）\n   - 宏观/技术锚点一致（多头排列）\n   - 趋势环境一致（上涨趋势）\n   → 今日环境与失败案例背景高度吻合，这是强烈警示信号。\n\n2. **初步直觉的致命缺陷**：\n   - FAIL_1的复盘教训明确指出：\"量能正常、波动正常\"看似利好，但最终仍下跌。\n   - 关键教训：在多头排列+量能正常的\"安全\"表象下，市场仍可反向运行。\n\n3. **成功案例缺失**：任务明确指出\"暂无高度相似的成功案例支撑\"，无法找到今天背景完全匹配的SUCC案例来对冲风险。\n\n4. **5日涨跌幅差异**：\n   - FAIL_1当日：接近零轴（-0.05%）\n   - 今天：0.75%\n   → 今天的短期涨幅略高，可能面临获利了结压力。\n\n**结论**：综合判断，FAIL_1的历史误判与今日环境高度相似，且无成功案例支撑，初步直觉\"涨\"的预测必须**自我否决**。",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-04-03",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false,
        "observed_at": "2024-04-03T15:30:00+08:00"
      },
      "fixed_tokens": 391
    }
  ]
}
