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
    "task_id": "FIN-600519-2024-10-24",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-10-24T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-10-23",
      "trend": "上涨趋势",
      "volatility": "高波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 2.5883
    },
    "visible_information_ids": [
      "INFO-d58dfff3a2b8",
      "INFO-1bec9f2e35f4",
      "INFO-4e26c7693388",
      "INFO-1bbfb11b38a0",
      "INFO-9612c9862182",
      "INFO-f1134124fd79",
      "INFO-018fb9928a6f",
      "INFO-18c89b1789cc"
    ],
    "visible_information": [
      {
        "information_id": "INFO-d58dfff3a2b8",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "10-22政治局会议部署促消费+10-23 LPR下调+10-22社零总额增长",
        "insight": "宏观政策三连发：货币宽松叠加消费刺激政策，形成量价双宽格局。LPR下调降低融资成本，政治局定调促消费直接利好消费品，直接提振白酒板块估值预期。"
      },
      {
        "information_id": "INFO-1bec9f2e35f4",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "经销商降价销售茅台/飞天茅台(10-21~22)、茅台价格下行(10-22)、电商冲击终端市场(10-23)、茅台保健酒厂查处违规销售(10-21)、员工讨薪(10-23)",
        "insight": "终端价格体系出现松动信号，经销商降价反映需求端疲软或库存压力。茅台保健酒违规销售被查叠加员工讨薪，暴露局部管理问题，需评估是否蔓延至主业。"
      },
      {
        "information_id": "INFO-4e26c7693388",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台遭融资净卖出(10-23)、融资减持贵州茅台(10-24)、融券余额居首(10-21)、主力资金净流出(10-21)、两融余额增加(10-22~23)",
        "insight": "融资净卖出与融券余额居首反映短期做空动能积聚，但两融余额整体增加显示市场杠杆情绪回暖。外资加仓贵州茅台与国内融资净卖出形成对比，内外资短期分歧明显。"
      },
      {
        "information_id": "INFO-1bbfb11b38a0",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台发生大宗交易(10-23)、外资加仓贵州茅台(10-24)、北向资金成交贵州茅台(10-22)、位列沪股通前三(10-23)",
        "insight": "外资逆势加仓释放积极信号，大宗交易需关注买卖双方背景。外资动向与国内杠杆资金形成对冲，中长期外资判断更值得关注。"
      },
      {
        "information_id": "INFO-9612c9862182",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "茅台酱香系列酒增加授权电商(10-24)、茅台调整渠道稳定市场(10-21)",
        "insight": "茅台主动调整渠道策略，扩授权电商应对终端压力，属于被动优化。短期难以快速扭转价格体系颓势，但长期有助于渠道扁平化。"
      },
      {
        "information_id": "INFO-f1134124fd79",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "食品饮料板块拉升/上涨/上扬(10-22)、酿酒板块走强(10-22)、消费ETF上涨(10-22)、ETF成交额突破/净申购(10-22)、消费ETF成交活跃(10-21)",
        "insight": "板块整体强势表现，ETF资金净申购显示机构投资者积极布局，情绪回暖信号明显，短期有望延续。"
      },
      {
        "information_id": "INFO-018fb9928a6f",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "食品饮料行业下跌(10-21)、贵州茅台股价下跌(10-21)",
        "insight": "10-21出现明显回调，与后续上涨形成V型走势，短期波动不改中期趋势。"
      },
      {
        "information_id": "INFO-18c89b1789cc",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "珍酒新增产能(10-22)",
        "insight": "酱酒产能持续扩张，中期可能加剧行业竞争，对价格体系形成潜在压力。"
      }
    ]
  },
  "used_memories": [
    {
      "memory_id": "reflection_2024-10-23_4050054826048652724",
      "created_at": "2024-10-23T15:30:00+08:00",
      "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:涨 | 理由:【核心对比】当前环境：上涨趋势+高波动+量能正常+多头排列+5日涨2.59%。成功案例SUCC_1(2024-10-21)预测跌成功，背景为高波动+缩量阴跌+短期下跌动能强，与今日高波动环境高度一致；SUCC_2(2024-04-02)量能正常+多头排列+接近零轴涨跌幅，与今日也有一定相似度。失败案例FAIL_1(2024-10-22)和FAIL_2(2024-04-03)均为低波动环境，而今日是【高波动】——这一关键差异显著降低了失败案例的参考价值。【正方强化】高波动环境下阴跌后空头动能易加速释放，5日涨幅2.59%累积了回调压力。【反方削弱】虽然多头排列+上涨趋势构成支撑，但高波动本身就是双刃剑，不构成否决跌的理由。【最终裁定】高波动是今日的核心特征，而成功案例SUCC_1正是高波动环境下跌预测成功的典型，逻辑链成立，维持初步直觉：跌。",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-10-23",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false,
        "observed_at": "2024-10-23T15:30:00+08:00"
      },
      "fixed_tokens": 350
    },
    {
      "memory_id": "reflection_2024-10-21_779796899074584066",
      "created_at": "2024-10-21T15:30:00+08:00",
      "applicability_condition": "市场状态=上涨趋势_缩量阴跌; 趋势=上涨趋势; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正方评估（支持初步直觉：跌）】(1) 5日跌幅-4.03%显示短期下跌动能较强；(2) 缩量阴跌表明抛压不重但买盘同样消极，符合惯性下跌特征；(3) 高波动环境下，阴跌后随时可能加速释放空头动能。【反方评估（反对初步直觉：跌）】(1) 上涨趋势+多头排列的技术形态对价格形成支撑，与SUCC_1的背景相似度较高（趋势、均线一致）；(2) SUCC_2中5日近乎持平（-0.09%）的案例与今日-4.03%不同，不能简单套用；(3) 缩量阴跌可能是主力压盘吸筹而非真正看空。【关键矛盾】当前环境与成功案例的相似度仅为中等（趋势和均线一致，但量能、波动、涨跌幅方向均有差异），而与失败案例FAIL_1的核心差异在于量能（今天缩量vs案例正常），这一点反而降低了今日继续下跌的确定性。【综合判断】今日的高波动+缩量阴跌组合历史上出现频率较低，正反证据强度相当但均不充分，倾向于保守决策。由于初始直觉与失败案例的失败逻辑（误判缩量为看空信号）存在潜在冲突，应保持谨慎。",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-10-21",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-10-21T15:30:00+08:00"
      },
      "fixed_tokens": 426
    },
    {
      "memory_id": "reflection_2024-10-22_327221554797109457",
      "created_at": "2024-10-22T15:30:00+08:00",
      "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:涨 | 理由:【对比分析】\n\n1. **与失败案例FAIL_1（2024-04-03）的相似度分析**：\n   - 量能正常✓、多头排列✓、上涨趋势✓\n   - **关键差异**：FAIL_1是**低波动**，今日是**高波动**\n   - → 波动状态不一致，降低失败案例的参考权重\n\n2. **与成功案例SUCC_1（2024-10-21）的相似度分析**：\n   - **时间最近**：仅相隔1天，市场记忆新鲜\n   - 高波动✓、量能正常✓、空头动能惯性✓\n   - 5日跌幅-0.64%虽小于SUCC_1的-4.03%，但性质相同（惯性下跌）\n   - → 今日环境与最近成功案例高度吻合\n\n3. **矛盾点**：\n   - 反方（FAIL_1）的宏观结构（多头排列+上涨趋势）与当前一致\n   - 但波动状态这一**关键变量**差异显著\n   - 高波动环境≠低波动环境，FAIL_1的失败教训不能直接套用\n\n4. **决策**：\n   - 优先采信**时间最近**的SUCC_1\n   - 高波动+阴跌惯性的组合支持做空判断\n   - 多头排列下做空属于**逆势短空**，需严格止损",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-10-22",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false,
        "observed_at": "2024-10-22T15:30:00+08:00"
      },
      "fixed_tokens": 389
    },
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
  ],
  "task_prediction": {
    "prediction": "跌",
    "rationale": "当前市场处于上涨趋势、高波动、量能正常且多头排列，但5日涨幅2.59%已积累回调压力。最新新闻显示终端价格松动（经销商降价、电商冲击）、融资净卖出与融券余额居首，短期做空动能积聚；尽管宏观政策利好与外资加仓形成对冲，但高波动环境下空头动能更易释放。历史记忆显示，10-21高波动缩量阴跌预测跌成功，而10-22和10-23高波动环境下预测跌均失败（实际涨），说明高波动下惯性下跌逻辑并不稳定。综合权衡，当前负面经营信号与资金流出压力占优，倾向短期回调。"
  },
  "outcome_observation": {
    "outcome_id": "OUT-600519-2024-10-24",
    "task_id": "FIN-600519-2024-10-24",
    "observed_at": "2024-10-24T15:30:00+08:00",
    "matured": true,
    "outcome_label": "跌",
    "task_score": {
      "reference_prediction": "涨",
      "correct": false,
      "pct_change": -0.8578327449308976
    },
    "source_ref": "贵州茅台_rolling_log_v7.xlsx#row=31"
  },
  "state_assessment": {
    "task_id": "FIN-600519-2024-10-24",
    "assessments": [
      {
        "memory_id": "reflection_2024-10-23_4050054826048652724",
        "status": "effective",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility",
          "INFO-1bec9f2e35f4"
        ],
        "rationale": "市场状态与当前一致（上涨趋势、高波动、量能正常、多头排列），且该记忆基于昨日实际结果，时间最近，直接相关。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-10-21_779796899074584066",
        "status": "effective",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility",
          "INFO-018fb9928a6f"
        ],
        "rationale": "同为上涨趋势+高波动，且该记忆成功预测下跌，与当前环境相似，但时间稍远，置信度略低。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-10-22_327221554797109457",
        "status": "effective",
        "confidence": 0.6,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility",
          "INFO-1bec9f2e35f4"
        ],
        "rationale": "市场状态匹配（上涨趋势、高波动、量能正常），但该记忆预测失败，作为反例参考，置信度中等。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-10-10_7032584342337263909",
        "status": "effective",
        "confidence": 0.5,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility",
          "INFO-f1134124fd79"
        ],
        "rationale": "市场状态匹配（上涨趋势、高波动、量能正常），且预测成功，但时间较远，置信度较低。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-09-12_4500470771916009414",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "当前为上涨趋势，该记忆为下跌趋势，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-16_7502515926522000817",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "当前为上涨趋势，该记忆为震荡横盘，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-03-15_4685346538742197820",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "当前为上涨趋势，该记忆为震荡横盘，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-08-15_358192349004704507",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "当前为上涨趋势，该记忆为下跌趋势，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-17_4736126699247637828",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "当前为上涨趋势，该记忆为震荡横盘，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-08_3742419553348374178",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "当前为上涨趋势，该记忆为震荡横盘，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-06-04_6740374571127830668",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "当前为上涨趋势，该记忆为下跌趋势，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-24_5716056444231656532",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "当前为高波动，该记忆为正常波动，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      }
    ],
    "selected_memory_ids": [
      "reflection_2024-10-23_4050054826048652724",
      "reflection_2024-10-21_779796899074584066",
      "reflection_2024-10-22_327221554797109457",
      "reflection_2024-10-10_7032584342337263909"
    ],
    "set_sufficiency": "sufficient",
    "missing_information": []
  }
}
