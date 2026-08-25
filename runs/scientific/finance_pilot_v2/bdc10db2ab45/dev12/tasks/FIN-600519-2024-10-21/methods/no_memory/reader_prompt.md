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
    "task_id": "FIN-600519-2024-10-21",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-10-21T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-10-18",
      "trend": "上涨趋势",
      "volatility": "高波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": -3.5138
    },
    "visible_information_ids": [
      "INFO-6bd2e3110179",
      "INFO-e35a058c8b33",
      "INFO-db57183f4fa8",
      "INFO-f91cbeb0ebbf",
      "INFO-26846a9e13e3",
      "INFO-c974887971f7",
      "INFO-909d48a6efb5",
      "INFO-095f1b62fbd3"
    ],
    "visible_information": [
      {
        "information_id": "INFO-6bd2e3110179",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "飞天茅台价格自10月中旬起持续下跌，散瓶茅台价格跟随下行，专卖店、媒体报道、门店回应等多次确认降价事实，贵州茅台股价同步走弱",
        "insight": "茅台核心产品降价对高端白酒板块形成系统性压制。价格下跌背后是供需边际转弱（经济承压、商务消费需求疲软），可能引发市场对茅台盈利能力见顶的担忧，进而触发机构调仓。但短期急跌后可能吸引价值型资金（北向、外资）逢低配置，形成多空博弈。"
      },
      {
        "information_id": "INFO-e35a058c8b33",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "10月16-17日两融余额连续增加，10月21日融资减持食品饮料，10月16日食品饮料行业融资减持，形成'加杠杆后快速减仓'的完整链条",
        "insight": "杠杆资金先于10月中上旬加仓食品饮料，随后在价格下跌确认后快速撤退，属于典型的'追涨杀跌'行为。该事件确认了短期空头动能尚未释放完毕，但也暗示恐慌性抛售可能接近尾声。"
      },
      {
        "information_id": "INFO-db57183f4fa8",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "10月21日贷款支持回购增持政策落地，央国企10月16日公告增持回购计划，ETF资金10月17日净流入、ETF规模10月17日暴增",
        "insight": "政策层面释放'真金白银'托市信号，回购贷款工具创新有助于提升上市公司维护股价的意愿。ETF规模暴增表明居民储蓄搬家至指数产品，中长期增量资金入市逻辑成立。"
      },
      {
        "information_id": "INFO-f91cbeb0ebbf",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "10月20日食品饮料板块整体下跌，同日剑南春发文打假，10月16日房地产板块领涨",
        "insight": "板块普跌反映资金轮动至房地产等周期股，食品饮料短期性价比下降。剑南春打假对行业龙一茅台无直接影响，但可能强化市场对白酒行业竞争加剧的担忧。"
      },
      {
        "information_id": "INFO-26846a9e13e3",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "北向资金10月16日增持贵州茅台，外资10月21日加仓贵州茅台，天风证券10月17日出具推荐研报，10月16日研报建议关注白酒龙头",
        "insight": "国际资金与头部券商在茅台价格下跌期间逆势买入/推荐，形成'聪明钱'效应。尽管短期股价承压，但机构投资者对茅台长期配置价值保持信心。若茅台价格企稳，该类资金将成为托底力量。"
      },
      {
        "information_id": "INFO-c974887971f7",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台于10月20日披露三季报，10月16日公布累计分红，10月16日段永平公开评论茅台销售情况",
        "insight": "三季报披露属于'滞后确认'事件——靴子落地后股价往往消化预期差。段永平评论可能加剧短期情绪波动，但其个人看法不构成机构定价锚。需关注三季报实际增速是否超预期。"
      },
      {
        "information_id": "INFO-909d48a6efb5",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "香港于10月16-17日连续下调烈酒税，涉及进口烈酒税率调整，多家媒体正面报道",
        "insight": "香港降税对本地酒类零售商构成直接利好，但对中国高端白酒（茅台、五粮液）影响偏间接——可能分流部分内地游客的免税购物需求至香港。短期对A股白酒板块影响有限，更多体现为情绪面扰动。"
      },
      {
        "information_id": "INFO-095f1b62fbd3",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "10月21日国资委更新试点企业名单，指数基金10月21日获批",
        "insight": "名单更新属于'例行公事'，对市场直接影响有限。指数基金获批为增量资金入市打开通道，滞后确认前期的ETF净流入趋势。"
      }
    ]
  },
  "final_memory_set": []
}
