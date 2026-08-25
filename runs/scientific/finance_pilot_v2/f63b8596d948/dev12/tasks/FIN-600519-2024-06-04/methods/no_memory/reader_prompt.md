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
    "task_id": "FIN-600519-2024-06-04",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-06-04T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-06-03",
      "trend": "震荡横盘",
      "volatility": "低波动",
      "volume": "量能正常",
      "technical_anchor": "空头排列",
      "return_5d_pct": -1.6563
    },
    "visible_information_ids": [
      "INFO-c94266482446",
      "INFO-1441f3576af4",
      "INFO-4ad9871ad5d7",
      "INFO-55f7d2f2a969",
      "INFO-0b4a1221a025",
      "INFO-72de95cb7d27",
      "INFO-c4c9b3aa332a",
      "INFO-1bf4f74c0b41"
    ],
    "visible_information": [
      {
        "information_id": "INFO-c94266482446",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台遭北向资金连续净卖出（06-02加仓为短反），同时05-30出现大额资金净流出记录，分红方案虽通过但资金仍选择撤离。",
        "insight": "外资与内资形成共振减持，分红利好未能阻止资金外逃，短期资金面承压明显。尽管有短期抄底行为，但趋势上仍以流出为主，反映市场对茅台短期走势偏悲观。"
      },
      {
        "information_id": "INFO-1441f3576af4",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "茅台冰淇淋业务陷入困境：旗舰店暂停营业、价格跳水、系统异常显示门店状态混乱，多条负面信息叠加。",
        "insight": "茅台跨界冰淇淋业务遭遇挫折，暂停营业+价格崩跌+系统故障三重打击，折射品牌扩张策略遇阻及运营管理问题。该业务对茅台整体营收贡献有限，但品牌形象的负面影响不可忽视。"
      },
      {
        "information_id": "INFO-4ad9871ad5d7",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "张德芹当选新董事长，但实控人仍在协助调查阶段，存在不确定性。",
        "insight": "人事更替落地但治理风险未消除，实控人调查事项悬而未决可能持续扰动股价。股东会相关信息呈现正负矛盾，市场解读存在分歧。"
      },
      {
        "information_id": "INFO-55f7d2f2a969",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "贵州茅台牵头修订酱香型白酒国家标准，正式发布相关标准文本。",
        "insight": "行业标准话语权提升，茅台以标准制定者身份强化行业地位，中长期有利于竞争壁垒巩固。该事件具有正向信号但属于慢变量，短期对股价催化有限。"
      },
      {
        "information_id": "INFO-0b4a1221a025",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "融资资金连续净买入食品饮料行业（06-03），融资余额增加，但北向资金同期减持食品饮料，两者方向背离。",
        "insight": "杠杆资金与外资对食品饮料板块预期出现分歧：境内杠杆资金做多，而北向资金（更代表外资机构观点）选择减仓。需关注后续谁的方向更正确。"
      },
      {
        "information_id": "INFO-72de95cb7d27",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "食品饮料行业指数连续下挫（06-03、05-30均有负面记录），行业β走弱。",
        "insight": "板块系统性下跌而非个股独有，资金配置从消费板块轮动迹象明显。行业整体承压下，茅台作为龙头亦难以独善其身。"
      },
      {
        "information_id": "INFO-c4c9b3aa332a",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台分红方案在05-30通过股东大会审议，高管张德芹公开回应分红事宜。",
        "insight": "分红实施属于滞后公开信息，分红本身是利好但已Price-in，分红资金到账时的派息效应才是实质影响点。"
      },
      {
        "information_id": "INFO-1bf4f74c0b41",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "下沉市场消费增长动能持续，红利资产配置热度延续。",
        "insight": "宏观层面传递积极信号，消费下沉逻辑有利于食品饮料行业中长期需求支撑，但对短期股价无直接驱动。"
      }
    ]
  },
  "final_memory_set": []
}
