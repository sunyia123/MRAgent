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
    "task_id": "FIN-601600-2024-09-06",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-09-06T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-09-05",
      "trend": "下跌趋势",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "空头排列",
      "return_5d_pct": -5.156
    },
    "visible_information_ids": [
      "INFO-fcbb62650404",
      "INFO-8a0aea13d271",
      "INFO-c660bcde665d",
      "INFO-95856c7ae8db",
      "INFO-c0975e164bae",
      "INFO-6832b9441253",
      "INFO-b2e452304c92",
      "INFO-b56e43b1abc6"
    ],
    "visible_information": [
      {
        "information_id": "INFO-fcbb62650404",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "09-03中国发起反歧视调查（负面），可能涉及贸易伙伴相关政策。",
        "insight": "反歧视调查通常指向贸易壁垒或制裁措施，可能影响相关进出口企业。若涉及铝等有色金属，将直接影响行业供需格局，属于重大不确定性事件。"
      },
      {
        "information_id": "INFO-8a0aea13d271",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "09-04至09-05期间，有色金属板块连续出现资金净流出、ETF主力资金净流出、股价下跌等多重负面信号，09-04沪指失守2800点、创业板指下跌，09-06大宗商品价格下跌，整体呈现下行趋势。",
        "insight": "有色金属板块短期内遭受资金大规模撤离，与大盘指数破位形成共振。资金持续净流出反映机构投资者悲观情绪，短期技术面承压。但需注意09-05同时出现融资净买入，显示多空分歧。09-06大宗商品下跌可能进一步压制板块情绪。"
      },
      {
        "information_id": "INFO-c660bcde665d",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "09-05氧化铝价格上涨、水电增产吸引电解铝复产；09-03铝价上涨；09-05研报看好铝业。",
        "insight": "铝价及氧化铝价格上行，水电增产降低电解铝生产成本，叠加行业复产预期，形成量价齐升逻辑。研报背书增强市场信心，短期对铝业公司股价形成正向催化。"
      },
      {
        "information_id": "INFO-95856c7ae8db",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "09-04中国铝业股价跟跌，资金净流出；09-03高毅资产重仓中国铝业（正面）；09-05研报看好铝业（正面）。",
        "insight": "中国铝业作为有色金属龙头股，短期受板块拖累下跌，但获得头部私募高毅资产重仓及研报看好，基本面支撑较强。需关注高毅持仓成本，若已大幅下跌则可能存在补仓或护盘压力。"
      },
      {
        "information_id": "INFO-c0975e164bae",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "09-03公司化解风险（正面），09-03高毅资产重仓中国铝业（正面）。",
        "insight": "企业成功化解风险属重大利好，但具体公司未披露，风险事件性质不明。高毅资产作为头部私募，其重仓行为具有风向标意义，可关注后续持仓变化。"
      },
      {
        "information_id": "INFO-6832b9441253",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "09-04电解铝期现价格出现分歧，A股指数下跌，有色金属行业下跌。",
        "insight": "期现背离显示现货市场与二级市场预期不一致，可能反映期货市场对远期供需预期更乐观或悲观。需结合现货成交情况判断方向，当前A股下跌背景下偏负面解读。"
      },
      {
        "information_id": "INFO-b2e452304c92",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "09-05计算机行业净流入资金（中性）；09-05商贸零售行业资金净流出（中性）；09-04主力资金净流出（负面）。",
        "insight": "资金结构性分化，计算机获流入反映市场轮动至科技板块；商贸零售持续流出显示消费行业承压。全市场主力净流出背景下，存量博弈特征明显。"
      },
      {
        "information_id": "INFO-b56e43b1abc6",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "09-05中触媒公布业绩增长（中性）；09-04公司撤销风险警示（中性）。",
        "insight": "业绩增长属正面信号但已被市场预期；撤销风险警示消除退市风险，提升流动性，属边际利好。需结合估值判断交易价值。"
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
