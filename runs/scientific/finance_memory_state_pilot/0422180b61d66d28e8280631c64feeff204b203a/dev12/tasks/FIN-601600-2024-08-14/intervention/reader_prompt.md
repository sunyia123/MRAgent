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
    "task_id": "FIN-601600-2024-08-14",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-08-14T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-08-13",
      "trend": "下跌趋势",
      "volatility": "高波动",
      "volume": "缩量",
      "technical_anchor": "空头排列",
      "return_5d_pct": 2.6049
    },
    "visible_information_ids": [
      "INFO-3327832ebe1b",
      "INFO-f4c90526cb1f",
      "INFO-57bfa34808c0",
      "INFO-cf890f144003",
      "INFO-b71c8939fcbf",
      "INFO-74205ab561d9",
      "INFO-310b4b494640",
      "INFO-a0dd360ffbbf"
    ],
    "visible_information": [
      {
        "information_id": "INFO-3327832ebe1b",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "氧化铝价格持续上涨（08-12至08-14），铝期货价格同步上涨",
        "insight": "氧化铝价格维持高位并持续上行，直接利好氧化铝生产企业（如中国铝业、中国市值前十的氧化铝公司）盈利预期。铝期货跟涨反映市场对电解铝成本支撑的预期。中游铝加工企业短期面临成本压力，但若终端需求稳健，涨价传导可期。"
      },
      {
        "information_id": "INFO-f4c90526cb1f",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "中共中央、国务院发布意见（08-11），发改委推动REITs常态化发行（08-12），政策推动碳排放双控（08-12）",
        "insight": "顶层政策密集出台，REITs常态化发行利好基础设施领域融资，碳排放双控推进绿色转型政策导向。政策底明确，但市场反应取决于后续细则落地节奏。中长期利好环保、新能源基建板块。"
      },
      {
        "information_id": "INFO-57bfa34808c0",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "有色金属价格整体上升，融资客先减仓后加仓（08-12融资减仓，08-14融资加仓），分析师陈子扬公开看好",
        "insight": "融资资金流向出现转向，说明短期投机资金对有色金属板块情绪由谨慎转积极。分析师背书强化市场信心。若价格上涨趋势确认，有色金属矿业股（铜、铝、铅锌）将直接受益。需关注期货市场联动效应。"
      },
      {
        "information_id": "INFO-cf890f144003",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "企业物价指数上涨（08-13），CPI同比上涨（08-11），央行暂停购金（08-12）",
        "insight": "PPI和CPI同比上涨印证经济回暖预期，但央行暂停购金显示央行对黄金储备态度微调。通胀预期升温对黄金等避险资产短期偏空，对有色金属（抗通胀属性）偏多。"
      },
      {
        "information_id": "INFO-b71c8939fcbf",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "多家公司业绩预喜/预增（08-13、08-14），包含龙头企业业绩预告",
        "insight": "业绩预喜确认了企业盈利修复趋势，对股价有正向催化作用。龙头企业业绩向好有望带动行业估值修复。但需区分：已充分price in的预喜公告冲击有限，需结合市场预期差判断。"
      },
      {
        "information_id": "INFO-74205ab561d9",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "汉缆股份中标项目（08-13），中达安中标风电项目（08-11），万加门窗动工总部基地（08-13）",
        "insight": "订单中标属于实质性利好，确认公司市场份额和执行力。对汉缆股份（电线电缆）、中达安（工程监理）营收有直接贡献，中标金额需重点关注。"
      },
      {
        "information_id": "INFO-310b4b494640",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "中国加快核电建设（08-12），公募REITs反弹上涨（08-12），大基建板块上涨（08-13）",
        "insight": "核电建设加速利好核电设备、核燃料供应商。REITs反弹反映市场对基础设施资产关注度提升。大基建板块上涨与政策加码预期相关，若专项债发行提速，基建股估值修复空间犹存。"
      },
      {
        "information_id": "INFO-a0dd360ffbbf",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "社保基金买入资源股（08-11），国海证券给予行业增持评级（08-11）",
        "insight": "社保基金作为长期价值投资风向标，其买入资源股释放积极信号，代表机构对资源板块低估值和基本面改善的认可。券商增持评级进一步强化市场信心，对股价形成短期催化。"
      }
    ]
  },
  "final_memory_set": [
    {
      "memory_id": "reflection_2024-08-01_3557661871794807746",
      "created_at": "2024-08-01T15:30:00+08:00",
      "applicability_condition": "市场状态=下跌趋势_量能正常; 趋势=下跌趋势; 来源预测=涨",
      "content": "[复盘] 预测:涨 | 实际:跌 | 理由:【对比分析】成功案例 SUCC_1(7月10日) 和 SUCC_2(1月17日) 的5日涨跌幅均为负值(-1.35%, -3.19%)，而今日为+2.65%——这是一个关键差异点。今日实际上是上涨的，与成功案例的负向动量背景不符。失败案例 FAIL_1(7月26日) 和 FAIL_2(6月14日) 均在空头排列下误判为跌但实际上涨，它们的教训提示：当5日涨跌幅出现反向异动（明明在下跌趋势中却出现短期反弹）时，空头排列可能被诱多陷阱所利用。【核心矛盾】当前5日涨跌幅为+2.65%，表明虽然中长期趋势向下，但短期存在反弹动能，这与成功案例的纯下跌动量环境不同。【决策】优先采信离当前日期最近且亏损后果最严重的 FAIL_1 案例的警示，即使宏观技术锚点为空头排列，但短期正向异动应被视为警示信号而非继续追空的依据。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-08-01",
        "outcome_label": "跌",
        "reference_prediction": "涨",
        "reference_correct": false,
        "observed_at": "2024-08-01T15:30:00+08:00"
      },
      "fixed_tokens": 336
    }
  ]
}
