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
    "task_id": "FIN-600519-2024-05-13",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-05-13T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-05-10",
      "trend": "上涨趋势",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 1.7977
    },
    "visible_information_ids": [
      "INFO-455b9e800847",
      "INFO-b8e14261de1e",
      "INFO-e79ec9e7cb0b",
      "INFO-f553afba42b6",
      "INFO-1ec4a0012ca9",
      "INFO-27409b985fbb",
      "INFO-927f7c209a1e",
      "INFO-d75b865826e2"
    ],
    "visible_information": [
      {
        "information_id": "INFO-455b9e800847",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "5月9日，主力资金净卖出贵州茅台，食品饮料行业整体遭遇主力撤离",
        "insight": "主力资金大幅流出通常意味着机构投资者短期看淡，存在抛压风险。但需结合流出时机判断是否为调仓行为，而非基本面恶化。"
      },
      {
        "information_id": "INFO-b8e14261de1e",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "2024年5月8日至13日期间，北向资金连续多个交易日净买入贵州茅台，累计买入规模显著",
        "insight": "北向资金持续流入反映海外投资者对贵州茅台的信心增强，通常被视为股价的积极信号。这类资金流向具有领先指标的参考价值，可能预示短期反弹机会。"
      },
      {
        "information_id": "INFO-e79ec9e7cb0b",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "张德芹主持召开经销商座谈会，强化厂商关系，强调反腐与合作",
        "insight": "新任领导通过座谈会稳定渠道信心，体现管理层对市场掌控的积极态度。经销商关系改善有助于维护价格体系稳定，对未来销量和业绩具有正面预期作用。"
      },
      {
        "information_id": "INFO-f553afba42b6",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "五粮液、洋河股份发布财报；贵州茅台实现业绩增长",
        "insight": "头部酒企业绩增长验证行业景气度，但股价表现与业绩背离反映市场对高估值下增长持续性的担忧。财报属于滞后指标，对短期股价影响有限。"
      },
      {
        "information_id": "INFO-1ec4a0012ca9",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "行业迎来估值修复，食品饮料行业获融资净买入",
        "insight": "估值修复预期反映市场情绪拐点，若配合资金持续流入，行业可能迎来阶段性反弹机会。"
      },
      {
        "information_id": "INFO-27409b985fbb",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "5月13日融资客增持食品饮料行业；5月8日融资净买入行业",
        "insight": "杠杆资金加仓显示散户及激进资金对行业反弹的预期，可作为情绪回暖的滞后验证信号。"
      },
      {
        "information_id": "INFO-927f7c209a1e",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台股价5月9日下跌，5月8日再度调整下跌",
        "insight": "股价下跌是结果而非原因，反映短期市场抛压。需结合资金流向判断下跌性质——恐慌抛售还是正常调整。"
      },
      {
        "information_id": "INFO-d75b865826e2",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "港交所调整北向资金披露规则；资金加仓A股",
        "insight": "制度性调整影响信息披露透明度，属于市场基础设施变化，对个股直接影响有限。"
      }
    ]
  },
  "used_memories": [
    {
      "memory_id": "reflection_2024-04-24_5716056444231656532",
      "created_at": "2024-04-24T15:30:00+08:00",
      "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=涨",
      "content": "[复盘] 预测:涨 | 实际:涨 | 理由:<think>\n让我仔细分析这个任务：\n\n当前环境：\n- 趋势状态: 上涨趋势\n- 波动状态: 正常波动\n- 量能状态: 量能正常\n- 宏观/技术锚点: 多头排列\n- 5日涨跌幅: 1.44%\n\n初步直觉：涨\n\n历史案例分析：\n- FAIL_1 (2024-04-17): 预测涨但实际跌，失败原因是\"当时【多头排列】看似有利环境，但与SUCC_2（空头排列）产生矛盾\"\n- FAIL_2 (2024-03-06): 预测涨但实际跌，失败原因明确指出\"今日宏观/技术锚点为【多头排列】，而SUCC_2为【空头排列】\"\n\n关键发现：\n1. 两个失败案例(FAIL_1和FAIL_2)都是在【多头排列】环境下预测涨但实际跌\n2. 成功案例SUCC_2是在【空头排列】环境下成功\n3. 当前环境正好也是【多头排列】\n\n这是一个非常危险的信号！\n- 今天的宏观/技术锚点：多头排列\n- FAIL_1和FAIL_2都是在多头排列下失败\n- 提示中提到\"与SUCC_2（空头排列）产生矛盾\"\n\n对比分析：\n- 当前环境 = 多头排列 + 上涨趋势 + 正常波动 + 量能正常 + 5日涨幅1.44%\n\n\n- FAIL案例中，多头排列环境下的预测普遍失败\n\n这意味着：\n- 看似有利的技术形态可能隐藏陷阱\n- 过去的失败案例与当前环境高度吻合\n- 初步直觉\"涨\"需要谨慎对待\n\n风险信号明确指向：需要重新评估预测策略，避免重复历史错误。\n\n失败案例的背景特征与当前市场状况惊人相似，尤其是多头排列环境下的预测偏差，暗示了潜在的系统性风险。\n\n尽管存在上涨趋势，但历史教训强烈暗示应采取防御性策略。\n\n考虑到市场环境的复杂性和不确定性，最明智的做法是降低风险敞口，倾向于谨慎或中立的市场立场。\n</think>\n\n```json\n{\n    \"dialectical_analysis\": \"【正反辩证分析结果】\\n\\n一、与失败案例的对比：\\n- FAIL_2 (2024-03-06)：环境【多头排列+量能正常+波动正常】预测涨→实际跌\\n- 当前环境：【多头排列+量能正常+波动正常+5日涨幅1.44%】\\n→ 高度相似度(>85%)，失败逻辑复现风险极高\\n\\n二、与成功案例的对比：\\n- SUCC_2明确为【空头排列】环境下成功\\n- 当前环境与SUCC_2的核心锚点(空头排列)完全相反\\n→ 逻辑不成立\\n\\n三、核心矛盾识别：\\n两个失败案例(FAIL_1 & FAIL_2)的共同特征就是【多头排列+表面有利环境=实际下跌】。当前环境完美复刻了这一失败模式，初步直觉的\"涨\"预测必须自我否决。\\n\\n四、决策依据：\\n历史教训明确指出\"与空头排列的SUCC_2产生矛盾\"是失败关键。当前多头排列环境恰好违背成功案例的核心条件。\",\n    \"confidence\": 35,\n    \"final_prediction\": \"跌\"\n}\n```",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-04-24",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true,
        "observed_at": "2024-04-24T15:30:00+08:00"
      },
      "fixed_tokens": 997
    },
    {
      "memory_id": "reflection_2024-04-02_1182856768940555462",
      "created_at": "2024-04-02T15:30:00+08:00",
      "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【对比分析】当前环境与 FAIL_1 (2024-03-06) 存在极高的相似性：(1)量能状态相同——都是'量能正常'；(2)5日涨跌幅相近——当前0.25% vs FAIL_1约-0.05%，都接近零轴；(3)宏观/技术锚点相同——都是【多头排列】。最关键的是，FAIL_1就是在'量能正常+波动正常+多头排列+5日涨跌幅接近零'的组合下预测涨，但实际却跌了。FAIL_1的复盘结论明确指出：当时环境与成功案例吻合，但因宏观锚点矛盾（多头排列 vs 空头排列）导致判断失误。而当前环境的宏观锚点同样是【多头排列】，与FAIL_1完全一致。虽然当前趋势是上涨趋势，但鉴于：①无成功案例支撑；②失败案例背景高度相似；③FAIL_1明确警示过类似环境的误判风险。综合判断，初步直觉'涨'存在重大隐患，应自我否决。",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-04-02",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-04-02T15:30:00+08:00"
      },
      "fixed_tokens": 332
    }
  ],
  "task_prediction": {
    "prediction": "跌",
    "rationale": "当前市场状态为上涨趋势、多头排列，但历史记忆显示在多头排列环境下预测上涨多次失败（FAIL_1、FAIL_2），而成功案例SUCC_2发生在空头排列环境。当前环境与失败案例高度相似，存在系统性风险。尽管北向资金流入和行业估值修复提供积极信号，但主力资金流出和近期股价下跌表明短期抛压仍存。综合历史教训和资金面分歧，倾向于防御性判断，预测当日下跌。"
  },
  "outcome_observation": {
    "outcome_id": "OUT-600519-2024-05-13",
    "task_id": "FIN-600519-2024-05-13",
    "observed_at": "2024-05-13T15:30:00+08:00",
    "matured": true,
    "outcome_label": "跌",
    "task_score": {
      "reference_prediction": "跌",
      "correct": true,
      "pct_change": -1.713996708944276
    },
    "source_ref": "贵州茅台_rolling_log_v7.xlsx#row=14"
  },
  "state_assessment": {
    "task_id": "FIN-600519-2024-05-13",
    "assessments": [
      {
        "memory_id": "reflection_2024-04-24_5716056444231656532",
        "status": "effective",
        "confidence": 0.85,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-1ec4a0012ca9"
        ],
        "rationale": "市场状态与记忆条件完全匹配，且历史结果正确，支持当前上涨方向判断。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-02_1182856768940555462",
        "status": "effective",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-27409b985fbb"
        ],
        "rationale": "条件匹配且历史结果正确，提供上涨趋势下看跌的警示，需结合资金面。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-03_4559315218613513144",
        "status": "condition_mismatch",
        "confidence": 0.6,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-927f7c209a1e"
        ],
        "rationale": "条件匹配但历史结果错误，且当前资金面偏多，不适用。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-08_3742419553348374178",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-455b9e800847"
        ],
        "rationale": "记忆条件为震荡横盘，与当前上涨趋势不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-17_4736126699247637828",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-455b9e800847"
        ],
        "rationale": "记忆条件为震荡横盘，与当前上涨趋势不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-16_7502515926522000817",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-455b9e800847"
        ],
        "rationale": "记忆条件为震荡横盘，与当前上涨趋势不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-03-15_4685346538742197820",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-455b9e800847"
        ],
        "rationale": "记忆条件为震荡横盘，与当前上涨趋势不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-03-06_2756138722399187841",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-455b9e800847"
        ],
        "rationale": "记忆条件为震荡横盘，与当前上涨趋势不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-03-13_635726521797968249",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-455b9e800847"
        ],
        "rationale": "记忆条件为震荡横盘，与当前上涨趋势不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-17_4673355664552629448",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-455b9e800847"
        ],
        "rationale": "记忆条件为震荡横盘，与当前上涨趋势不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-25_704950242226685425",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-455b9e800847"
        ],
        "rationale": "记忆条件为震荡横盘，与当前上涨趋势不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-22_2216353719530194033",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend=上涨趋势",
          "market_state.technical_anchor=多头排列",
          "INFO-455b9e800847"
        ],
        "rationale": "记忆条件为震荡横盘，与当前上涨趋势不匹配。",
        "assessment_version": "finance-state-selector-v1"
      }
    ],
    "selected_memory_ids": [
      "reflection_2024-04-24_5716056444231656532",
      "reflection_2024-04-02_1182856768940555462"
    ],
    "set_sufficiency": "sufficient",
    "missing_information": []
  }
}
