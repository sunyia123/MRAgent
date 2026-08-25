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
    "task_id": "FIN-600519-2024-03-13",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-03-13T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-03-12",
      "trend": "震荡横盘",
      "volatility": "正常波动",
      "volume": "放量异常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 2.6539
    },
    "visible_information_ids": [
      "INFO-b54eb7150875",
      "INFO-74b3c0e9cdce",
      "INFO-94c08eb4d3cf",
      "INFO-be2d362868c4",
      "INFO-4306592ba7c5",
      "INFO-9e9d55360780",
      "INFO-ac62ebcabbe4"
    ],
    "visible_information": [
      {
        "information_id": "INFO-b54eb7150875",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "03-12白酒公司回购增持、贵州茅台股价上涨；03-11贵州茅台分红总额超融资总额、王莉入选榜单；03-12水晶剑价格倒挂加剧。",
        "insight": "茅台股东回报持续优化，分红总额超越融资总额体现长期价值；公司回购增持释放估值底部信号；水晶剑价格倒挂反映渠道库存压力，对五粮液短期业绩形成压制。茅台自身经营稳健，但子品牌存在价格秩序问题。"
      },
      {
        "information_id": "INFO-74b3c0e9cdce",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "03-11/12白酒板块集体上涨、白酒股逆势拉升；03-11/12食品饮料指数/行业上涨；03-11/12消费ETF大涨吸金；03-10光瓶酒市场规模增长。",
        "insight": "白酒板块呈明显超跌反弹特征，在指数整体修复中领涨。消费ETF大幅吸金显示机构资金逆势布局。政策催化（两会促消费）+估值修复需求驱动短期行情，但光瓶酒结构性增长与高端白酒景气度背离，需区分。"
      },
      {
        "information_id": "INFO-94c08eb4d3cf",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "03-11 CPI正增长；03-10两会释放促消费信号；03-10政府部署扩需求促消费；03-11消费促进经济增长；03-10乘用车市场零售低迷。",
        "insight": "CPI转正确认消费端通胀压力缓解，为政策发力提供空间。两会政策定调积极，扩需求、促消费成核心议题，指向消费板块基本面中长期向好。但乘用车零售低迷反映可选消费仍承压，白酒作为高端可选品需观察真实需求回暖节奏。"
      },
      {
        "information_id": "INFO-be2d362868c4",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "03-10政府部署扩需求促消费。",
        "insight": "两会期间政策部署属于超前信号，指向Q2可能出台消费刺激配套政策（如消费券、以旧换新补贴等），对食品饮料、白酒等消费品需求有潜在拉动作用，属于前瞻性宏观利好。"
      },
      {
        "information_id": "INFO-4306592ba7c5",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "03-12北向资金加仓食品饮料、外资净买入贵州茅台；03-10/11北向资金净卖出/减持贵州茅台；03-12食品饮料净流出及融资余额减少；03-11外资净买入板块。",
        "insight": "资金面呈现分歧格局：外资日内虽有净买入茅台，但北向资金整体在03-10/11净卖出茅台；同时国内融资余额减少、主力净流出，显示短期获利了结压力。综合看多空对冲，短期资金面偏中性。"
      },
      {
        "information_id": "INFO-9e9d55360780",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "03-10投研人士看好投资机会；03-11 ETF涨幅扩大。",
        "insight": "机构研报前瞻性看好消费板块，叠加ETF规模持续扩大，反映专业投资者认为当前位置具备配置价值，对股价有正向预期引导作用。但研报不构成实质利好，属于情绪催化。"
      },
      {
        "information_id": "INFO-ac62ebcabbe4",
        "topic": "噪音",
        "temporal_type": "滞后",
        "summary": "03-11天府新区酒类活动、颜涛政策建议、刘永好畜牧业建议、茅台高管薪酬披露、国资委市值管理考核、基金发行收官、直播电商促进实体经济、黄金ETF涨幅领先、新闻未提茅台等13条。",
        "insight": "均为低信息量事件：地方活动、政策建议属于信息传达而非实质利好/利空；薪酬披露、考核政策为中性事件；基金发行收官属于程序性公告；黄金ETF走强与白酒无直接关联；新闻未提茅台无实质意义。"
      }
    ]
  },
  "final_memory_set": []
}
