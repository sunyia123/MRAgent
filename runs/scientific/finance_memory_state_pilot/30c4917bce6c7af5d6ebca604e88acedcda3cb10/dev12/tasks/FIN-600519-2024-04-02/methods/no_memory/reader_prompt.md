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
    "task_id": "FIN-600519-2024-04-02",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-04-02T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-04-01",
      "trend": "震荡横盘",
      "volatility": "低波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 1.7244
    },
    "visible_information_ids": [
      "INFO-0f397457ea66",
      "INFO-b1971b443af7",
      "INFO-929e64dbd166",
      "INFO-2fc99ad85b7d",
      "INFO-1eb879c28c4d",
      "INFO-25c3b24addc7",
      "INFO-68cd58297847",
      "INFO-a414bfcc364a"
    ],
    "visible_information": [
      {
        "information_id": "INFO-0f397457ea66",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台于03-31发布2023年度报告，同日珍酒李渡披露财报，04-01有公司发布高管变动和财报。",
        "insight": "年报发布是核心经营数据的正式披露，贵州茅台作为白酒龙头，其年报直接影响市场对其盈利能力、现金流、分红预期的判断。财报超预期则利好股价，不及预期则形成压力。同时高管变动可能影响公司治理预期。"
      },
      {
        "information_id": "INFO-b1971b443af7",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "北向资金（沪深港通）在03-31加仓食品饮料行业，04-01持续加仓贵州茅台，显示出外资对消费板块的配置偏好。",
        "insight": "北向资金持续净流入反映外资对贵州茅台及食品饮料板块的长期看好。作为'聪明钱'的持续买入，对短期股价形成支撑，同时传递积极信号。但需注意这是滞后数据，实际买入时点早于公布时间。"
      },
      {
        "information_id": "INFO-929e64dbd166",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "03-28和04-01食品饮料行业融资余额连续减少，03-28两融余额连续缩水，市场杠杆资金风险偏好下降。",
        "insight": "融资余额减少表明杠杆资金在减仓，对食品饮料板块短期形成负面压力，反映市场情绪谨慎。需警惕融资平仓风险，但同时也可能是市场出清的过程。"
      },
      {
        "information_id": "INFO-2fc99ad85b7d",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "03-28沪指失守3000点关口，股指涨跌不一，食品饮料板块和多个行业板块出现下跌，市场波动加剧。",
        "insight": "沪指失守3000点反映市场情绪脆弱，风险偏好下降。板块普跌显示系统性压力，食品饮料作为防御性板块相对抗跌，但在弱势市场中亦难独善其身。波动加剧增加投资难度。"
      },
      {
        "information_id": "INFO-1eb879c28c4d",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "04-01贵州茅台入选非遗保护基地名单，同时四特酒荣膺青酌奖，茅台冰淇淋营收增长。",
        "insight": "入选非遗名单提升品牌文化价值，强化稀缺性属性，有利于品牌溢价和长期估值逻辑。冰淇淋业务增长显示茅台在年轻化、产品多元化方面的探索成效，属于正面催化剂。"
      },
      {
        "information_id": "INFO-25c3b24addc7",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "03-28九部门联合发文支持餐饮业高质量发展，涉及政策扶持、消费券发放、优化营商环境等措施。",
        "insight": "政策端利好餐饮业复苏，间接带动食品饮料上游供应链需求。白酒消费场景（宴席、商务）有望受益，但政策落地效果需时间验证，属于中期利好。"
      },
      {
        "information_id": "INFO-68cd58297847",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "04-01上证综指ETF上涨、沪深300指数上涨，03-28中证A50指数上涨，ETF持续净流入。",
        "insight": "宽基指数上涨反映市场整体风险偏好回升，ETF净流入显示机构投资者通过被动投资方式加码A股。指数上涨对食品饮料板块形成联动效应，但属于β收益，非行业特异性的α机会。"
      },
      {
        "information_id": "INFO-a414bfcc364a",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "04-01上海红酒交易中心、贵州白酒交易所等平台出现茅台酒、飞天茅台挂牌转让交易。",
        "insight": "挂牌转让属于二级市场流通行为，可能反映持有者变现意愿增强。若转让量较大，对现货价格形成压力；但正常流通属于市场常态，需结合转让价格和规模综合判断。"
      }
    ]
  },
  "final_memory_set": []
}
