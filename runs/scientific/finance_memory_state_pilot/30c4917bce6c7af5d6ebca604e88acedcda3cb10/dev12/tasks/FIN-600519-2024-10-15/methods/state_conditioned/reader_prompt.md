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
    "task_id": "FIN-600519-2024-10-15",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-10-15T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-10-14",
      "trend": "上涨趋势",
      "volatility": "高波动",
      "volume": "缩量",
      "technical_anchor": "多头排列",
      "return_5d_pct": -7.434
    },
    "visible_information_ids": [
      "INFO-004be4c69863",
      "INFO-d1e7cc8af637",
      "INFO-1623bcc0bf11",
      "INFO-3475649e43e9",
      "INFO-91728b85f383",
      "INFO-fae40af9d009",
      "INFO-f890c5c5fec5",
      "INFO-cc6cf305f522"
    ],
    "visible_information": [
      {
        "information_id": "INFO-004be4c69863",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "财政部推出增量政策(10-13)；央行创设互换便利(10-10)",
        "insight": "宏观政策加码信号明确，互换便利工具首次启用属创新流动性工具，对资本市场有中长期积极影响，但具体落地效果需观察，属超前布局信号。"
      },
      {
        "information_id": "INFO-d1e7cc8af637",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "飞天茅台价格连续下跌(10-13/14)，但10-10曾上涨；茅台价差缩小(10-13)",
        "insight": "飞天茅台批价持续下行压缩经销商利润空间，价差收窄反映渠道议价能力减弱，属滞后确认茅台动销压力。若批价持续倒挂，可能倒逼出厂价调整，影响业绩预期。"
      },
      {
        "information_id": "INFO-1623bcc0bf11",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台主力资金净流入(10-10)、融资净卖出(10-11)；食品饮料行业融资余额增减分化(10-10/14)；融资减仓食品饮料(10-14)；融券余额创新低(10-14)",
        "insight": "主力资金短线流入茅台但杠杆资金持续净卖出，反映机构与激进资金对茅台短期走势存在分歧。融券余额新低表明做空力量衰竭，但融资减仓食品饮料显示杠杆资金风险偏好下降，属滞后确认指标。"
      },
      {
        "information_id": "INFO-3475649e43e9",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台股价10-14多次下跌，10-10/11出现上涨；贵州茅台回购股份(10-10)",
        "insight": "公司回购叠加股价上涨属利好信号，但随后股价回落显示市场信心不足。回购通常用于稳定股价或股权激励，短期对股价有支撑但不改中期趋势。"
      },
      {
        "information_id": "INFO-91728b85f383",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "美容护理跌幅最大(10-14)；建筑装饰涨幅最大(10-10)；ETF涨跌分化",
        "insight": "行业轮动明显，消费板块承压而基建相关行业获资金青睐。ETF资金流向反映机构对后市的结构性判断，消费行业短期吸引力下降。"
      },
      {
        "information_id": "INFO-fae40af9d009",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "茅台扩产新产能(10-14)；贵州珍酒增加产能(10-10)；行业探讨数智化应用",
        "insight": "头部酒企扩产反映对中长期需求乐观，但短期内产能释放将增加供给压力。数智化酿造成本控制探索属中性信息。"
      },
      {
        "information_id": "INFO-f890c5c5fec5",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台位列成交前三(10-10)；股东减持股份(10-13)；天风证券给予买入评级",
        "insight": "成交活跃度反映市场关注度，高换手可能意味分歧加剧。股东减持属负面信号但需关注减持比例。券商评级属滞后参考，实质影响有限。"
      },
      {
        "information_id": "INFO-cc6cf305f522",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "今世缘/国台/毛戈平发布新品或递交招股资料(10-13/14)",
        "insight": "白酒及美妆企业产品迭代反映行业竞争加剧，毛戈平IPO进程受市场关注但对存量股票无直接影响。"
      }
    ]
  },
  "final_memory_set": [
    {
      "memory_id": "reflection_2024-10-10_7032584342337263909",
      "created_at": "2024-10-10T15:30:00+08:00",
      "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=涨",
      "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【正反辩证对比分析】今日环境与历史案例的对比呈现复杂特征：\n\n**有利因素（支持涨）：**\n1. 趋势状态（上涨趋势）与SUCC_1一致，与FAIL_1/FAIL_2（未明确趋势）不同\n2. 量能正常与SUCC_1完全吻合\n3. 宏观/技术锚点（多头排列）虽然与SUCC_2（空头排列）相反，但历史上SUCC_2预测涨成功\n4. 今日5日涨跌幅6.36%已属明显上涨，延续趋势的概率存在\n\n**不利因素（警示风险）：**\n1. 波动状态为【高波动】，与SUCC_1（正常波动）完全相反——这是关键差异\n2. FAIL_1的失败教训明确指出：即使多头排列看似有利，若与成功案例锚点不一致则风险大\n3. 6.36%的5日涨幅已属高位，高波动环境下积累的利润可能引发兑现压力\n\n**核心矛盾：** SUCC_1的成功依赖【正常波动】，但今日为【高波动】——这打破了成功逻辑的前提条件。\n\n**最终判断：** 高波动状态是今日最大的不确定性变量。尽管趋势、量能、锚点均偏多，但高波动意味着短期变盘风险上升。从风险厌恶角度，应降低置信度。",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-10-10",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true,
        "observed_at": "2024-10-10T15:30:00+08:00"
      },
      "fixed_tokens": 419
    }
  ]
}
