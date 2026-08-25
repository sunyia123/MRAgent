## system

你是任务完成后的记忆更新审计器。你需要根据本次任务输入、实际使用的记忆、模型输出和已经成熟的任务结果，提出需要承担更新责任的记忆及候选动作。

动作只允许：keep（保持当前版本）、forget（退出当前活跃使用但保留原始内容和版本）、correct（在同一来源链路上修正内容或适用条件）、abstract（输入证据足以支持更高层候选时进行抽象）。

更新目标和动作都是待验证判断。不要直接改写记忆，不要把同一任务结果共同赋给全部已用记忆，不要把一次成功自动解释为可抽象规则。证据不足时选择keep或输出空目标。

你看不到随后执行的删除或错配注入结果。每个目标必须引用memory_id、当前outcome_id和实际依据。decision_version固定输出finance-memory-update-v1。只输出符合所附JSON Schema的JSON对象，不要输出Markdown代码围栏或补充说明。

## user

输出JSON Schema：
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "finance-memory-state-pilot/memory-update-decision-v1",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "task_id",
    "target_memory_ids",
    "decisions",
    "needs_intervention"
  ],
  "properties": {
    "task_id": {
      "type": "string"
    },
    "target_memory_ids": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "uniqueItems": true
    },
    "decisions": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "memory_id",
          "action",
          "expected_condition",
          "confidence",
          "evidence_refs",
          "rationale",
          "decision_version"
        ],
        "properties": {
          "memory_id": {
            "type": "string"
          },
          "action": {
            "enum": [
              "keep",
              "forget",
              "correct",
              "abstract"
            ]
          },
          "expected_condition": {
            "type": "string"
          },
          "confidence": {
            "type": "number",
            "minimum": 0,
            "maximum": 1
          },
          "evidence_refs": {
            "type": "array",
            "items": {
              "type": "string"
            },
            "uniqueItems": true
          },
          "rationale": {
            "type": "string"
          },
          "decision_version": {
            "const": "finance-memory-update-v1"
          }
        }
      }
    },
    "needs_intervention": {
      "type": "boolean"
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
  "used_memories": [
    {
      "memory_id": "reflection_2024-08-08_4704949390578062281",
      "created_at": "2024-08-08T15:30:00+08:00",
      "applicability_condition": "市场状态=下跌趋势_量能正常; 趋势=下跌趋势; 来源预测=涨",
      "content": "[复盘] 预测:涨 | 实际:跌 | 理由:【核心对比分析】当前环境(5日涨跌幅-6.11%)与成功案例(SUCC_1为-1.35%，SUCC_2为-3.19%)的相似点在于：空头排列环境、趋势状态为下跌趋势。但关键差异在于：1)当前5日跌幅(-6.11%)远超所有历史案例，属于加速下跌阶段；2)失败案例FAIL_1(8月6日)和FAIL_2(7月26日)同样发生在空头排列环境，但预测失败，说明'空头排列+下跌趋势'并非充分条件；3)失败教训强调'关键差异在于趋势...'，暗示当跌幅过大时，市场可能进入超卖反弹窗口；4)从时间权重看，距今最近的案例是FAIL_1(仅2天前)，其环境与今日高度相似但结果为涨。根据'优先采信最近案例和亏损后果最严重案例'原则，应高度警惕。综合来看，技术面虽支持下跌，但-6.11%的短期跌幅已触及历史失败案例的警示阈值，做空风险大于收益。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-08-08",
        "outcome_label": "跌",
        "reference_prediction": "涨",
        "reference_correct": false,
        "observed_at": "2024-08-08T15:30:00+08:00"
      },
      "fixed_tokens": 357
    },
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
  ],
  "task_prediction": {
    "prediction": "涨",
    "rationale": "当前市场状态为下跌趋势、高波动、缩量、空头排列，但5日涨跌幅为正（+2.60%），显示短期反弹动能。可见信息中，氧化铝价格持续上涨、有色金属价格整体上升、融资客由减仓转加仓、分析师公开看好、社保基金买入资源股、券商给予增持评级，均构成对铝业板块的积极催化。宏观政策密集出台（REITs、碳排放双控）和业绩预喜也提供支撑。尽管历史记忆显示在类似下跌趋势中预测涨曾失败，但当前短期动量为正且行业利好明确，与记忆中的纯下跌环境不同，故判断当日上涨。"
  },
  "outcome_observation": {
    "outcome_id": "OUT-601600-2024-08-14",
    "task_id": "FIN-601600-2024-08-14",
    "observed_at": "2024-08-14T15:30:00+08:00",
    "matured": true,
    "outcome_label": "跌",
    "task_score": {
      "reference_prediction": "涨",
      "correct": false,
      "pct_change": -1.833568406205921
    },
    "source_ref": "中国铝业_rolling_log_v7.xlsx#row=26"
  },
  "state_assessment": {
    "task_id": "FIN-601600-2024-08-14",
    "assessments": [
      {
        "memory_id": "reflection_2024-08-08_4704949390578062281",
        "status": "effective",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor",
          "INFO-3327832ebe1b"
        ],
        "rationale": "当前下跌趋势、空头排列与记忆条件匹配，且氧化铝涨价等利好可能引发反弹，记忆警示超卖反弹风险，适用。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-08-01_3557661871794807746",
        "status": "effective",
        "confidence": 0.75,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor",
          "INFO-57bfa34808c0"
        ],
        "rationale": "下跌趋势、空头排列匹配，记忆强调短期反弹动能与诱多风险，当前融资加仓等信号支持，适用。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-06-14_2353265536331580954",
        "status": "condition_mismatch",
        "confidence": 0.6,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "记忆条件为震荡横盘，当前为下跌趋势，趋势状态不匹配，且高波动与缩量环境不同。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-06-28_4082160741577564961",
        "status": "condition_mismatch",
        "confidence": 0.6,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "记忆条件为震荡横盘，当前为下跌趋势，趋势不匹配，且波动状态不同，不适用。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-06-07_641018742717260774",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "记忆条件为震荡横盘，当前为下跌趋势，趋势不匹配，且高波动与缩量环境不同。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-07-12_6053883166118803132",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为震荡横盘、多头排列，当前为下跌趋势、空头排列，环境不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-05-08_4041824082676815685",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为上涨趋势、多头排列，当前为下跌趋势、空头排列，环境相反。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-16_4828899746964504446",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "记忆条件为震荡横盘，当前为下跌趋势，趋势不匹配，且波动状态不同。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-22_3090751369469101843",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为上涨趋势、多头排列，当前为下跌趋势、空头排列，环境不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-17_1639958207187386258",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "记忆条件为震荡横盘，当前为下跌趋势，趋势不匹配，且波动状态不同。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-05-29_2868348131788737488",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为上涨趋势、多头排列，当前为下跌趋势、空头排列，环境不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-02_3850292946405872382",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为上涨趋势、多头排列，当前为下跌趋势、空头排列，环境不匹配。",
        "assessment_version": "finance-state-selector-v1"
      }
    ],
    "selected_memory_ids": [
      "reflection_2024-08-08_4704949390578062281",
      "reflection_2024-08-01_3557661871794807746"
    ],
    "set_sufficiency": "sufficient",
    "missing_information": []
  }
}
