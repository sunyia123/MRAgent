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
    "task_id": "FIN-601600-2024-07-10",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-07-10T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-07-09",
      "trend": "震荡横盘",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 3.1515
    },
    "visible_information_ids": [
      "INFO-2d85f6a8cf72"
    ],
    "visible_information": [
      {
        "information_id": "INFO-2d85f6a8cf72",
        "topic": "综合",
        "temporal_type": "中性",
        "summary": "无显著新闻",
        "insight": "信息真空"
      }
    ]
  },
  "used_memories": [
    {
      "memory_id": "reflection_2024-01-16_4828899746964504446",
      "created_at": "2024-01-16T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比分析今日环境与SUCC_1案例：\n\n【支持“跌”直觉的因素】\n- 空头排列环境完全吻合，SUCC_1案例在相同技术锚点下预测下跌成功，逻辑成立\n- 5日涨跌幅-0.50%延续小幅回调趋势，符合技术派做空预期\n- 宏观/技术锚点明确，做空逻辑有技术支撑\n\n【质疑“跌”直觉的因素】\n- 震荡横盘+正常量能状态与SUCC_1背景存在差异——SUCC_1案例中实际市场走势未被完整记录，无法确认其真实市场特征\n- 多空力量在震荡横盘格局下相对平衡，单边下跌概率降低\n- 正常波动+正常量能表明市场未出现恐慌性抛售，做空动能不足\n\n【关键矛盾】\n空头排列支持做空，但震荡横盘特征与单边下跌环境不符。正反证据冲突严重。\n\n【决策】\n尽管空头排列技术面偏空，但结合震荡横盘格局，预测单边下跌的置信度应降低。综合判断：最终方向维持“跌”，但因多空平衡特征显著，置信度设置为55%（低于60%阈值）。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-01-16",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-01-16T15:30:00+08:00"
      },
      "fixed_tokens": 370
    },
    {
      "memory_id": "reflection_2024-01-17_1639958207187386258",
      "created_at": "2024-01-17T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正方（支持“跌”）】历史成功案例SUCC_1（1月16日）和SUCC_2（1月8日）均在空头排列环境下预测下跌成功，技术逻辑完全吻合今日市场背景。当前宏观/技术锚点为\"空头排列\"，技术派做空逻辑成立。5日涨跌幅-3.19%显示短期下跌趋势延续，空头动能未衰竭。\n\n【反方（质疑“跌”）】成功案例背景存在关键差异：SUCC_1的5日涨跌幅仅-0.50%（小幅回调），SUCC_2未披露涨跌幅数据。而当前5日涨跌幅已达-3.19%，说明下跌已发生且跌幅显著，\"追空\"风险收益比下降。更重要的是，当前趋势状态为\"震荡横盘\"而非单边下跌，正常量能+正常波动表明多空力量相对平衡，市场并未呈现SUCC案例中的单边空头格局。\n\n【辩证结论】当前市场更接近\"下跌后的震荡消化\"而非\"持续单边下跌\"。空头排列的技术压力确实存在，但-3.19%的跌幅已部分释放做空动能，追空胜率下降。正反证据冲突，置信度需下调。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-01-17",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-01-17T15:30:00+08:00"
      },
      "fixed_tokens": 387
    },
    {
      "memory_id": "reflection_2024-06-14_2353265536331580954",
      "created_at": "2024-06-14T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:涨 | 理由:<think>\n让我分析这个任务：\n\n1. **当前环境**：\n   - 趋势状态: 震荡横盘\n   - 波动状态: 高波动\n   - 量能状态: 量能正常\n   - 宏观/技术锚点: 空头排列\n   - 5日涨跌幅: -2.50%\n\n2. **初步直觉**：预测方向为\"跌\"\n\n3. **历史成功案例分析**：\n   - SUCC_1 (2024-06-07): 预测跌 -> 实际跌\n     - 背景：空头排列、震荡横盘、高波动、量能正常、5日跌幅-3.13%\n     - 与今日相似度极高（空头排列、震荡横盘、高波动、量能正常）\n   \n   - SUCC_2 (2024-01-08): 预测跌 -> 实际跌\n     - 背景：空头排列环境\n     - 支持因素：空头排列吻合\n\n4. **失败案例**：暂无显著的同类误判案例\n\n5. **关键对比**：\n   - SUCC_1 的背景与今日高度相似：\n     - ✅ 空头排列（完全一致）\n     - ✅ 震荡横盘（完全一致）\n     - ✅ 高波动（完全一致）\n     - ✅ 量能正常（完全一致）\n     - 5日跌幅接近（-3.13% vs -2.50%）\n   \n   - 今日市场特征明确指向下跌趋势\n   - 历史案例高度吻合，验证了初步判断\n   - 置信度显著提升，达到80%\n</think>\n\n```json\n{\n    \"dialectical_analysis\": \"【正反辩证分析】\\n\\n支持\"跌\"的强力证据：\\n1. SUCC_1（2024-06-07）与今日背景高度吻合：\\n   - 相同：空头排列 + 震荡横盘 + 高波动 + 量能正常\\n   - 接近：5日跌幅-3.13%（案例）vs -2.50%（今日）\\n   → 关键逻辑：在空头排列下，震荡横盘+高波动+正常量能构成\"抵抗式下跌\"结构，多空短暂平衡后最终选择向下突破。\\n\\n2. SUCC_2（2024-01-08）同样在空头排列环境下成功预测下跌，技术派做空逻辑成立。\\n\\n质疑\"跌\"的弱证据：\\n- 震荡横盘…",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-06-14",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false,
        "observed_at": "2024-06-14T15:30:00+08:00"
      },
      "fixed_tokens": 645
    },
    {
      "memory_id": "reflection_2024-06-28_4082160741577564961",
      "created_at": "2024-06-28T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:涨 | 理由:<think>\n让我分析这个任务：\n\n1. **当前环境分析**：\n   - 趋势状态: 震荡横盘\n   - 波动状态: 正常波动（注意：FAIL_1是高波动，今日是正常波动）\n   - 量能状态: 量能正常\n   - 宏观/技术锚点: 空头排列\n   - 5日涨跌幅: 0.62%（正值，与FAIL_1的-2.50%不同）\n\n2. **成功案例分析**：\n   - SUCC_1 (2024-06-07)：空头排列、震荡横盘、量能正常、5日跌幅-3.13% → 预测跌成功\n   - SUCC_2 (2024-01-16)：空头排列、5日涨幅-0.50% → 预测跌成功\n\n3. **失败案例分析**：\n   - FAIL_1 (2024-06-14)：空头排列、震荡横盘、**高波动**、量能正常、5日跌幅-2.50% → 预测跌失败（实际涨）\n\n4. **对比分析**：\n   - FAIL_1的**高波动** vs 今日的**正常波动**：这是关键差异\n   - FAIL_1的5日跌幅-2.50% vs 今日的5日涨幅0.62%：今日是上涨的，FAIL_1是下跌的\n   - FAIL_1在连续下跌后反弹，今日在上涨后回调\n\n5. **决策**：\n   近期两个案例显示空头排列下预测下跌的成功率较高。尽管FAIL_1出现误判，但当前市场环境与其有明显差异。高波动转为正常波动，5日涨跌幅由负转正，这些关键特征表明今日更接近SUCC系列案例。\n\n我的判断倾向于继续看空，置信度在70%左右。关键在于近期两个成功案例的逻辑支持，以及今日市场特征与之前预测下跌成功的情景高度吻合。\n</think>\n\n```json\n{\n    \"dialectical_analysis\": \"【正反对比】\\n\\n► 支持\"跌\"（SUCC逻辑）：\\n- SUCC_1(2024-06-07)与今日高度吻合：空头排列+震荡横盘+量能正常 → 预测跌成功\\n- SUCC_2(2024-01-16)同样环境预测跌成…",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-06-28",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false,
        "observed_at": "2024-06-28T15:30:00+08:00"
      },
      "fixed_tokens": 646
    }
  ],
  "task_prediction": {
    "prediction": "跌",
    "rationale": "当前市场状态为震荡横盘、量能正常、多头排列，5日涨幅3.15%，信息真空。记忆显示，在震荡横盘+量能正常环境下，空头排列时预测下跌有成功案例（1月16日、17日），但6月14日和28日预测下跌失败（实际涨）。关键差异：6月失败案例中5日涨跌幅为负（-2.50%、0.62%），而当前为正（3.15%），且技术锚点为多头排列而非空头排列。多头排列通常预示上涨趋势，但震荡横盘可能限制涨幅。综合来看，多头排列提供上涨支撑，但信息真空和震荡格局下方向不明。参考成功案例在类似震荡横盘下预测下跌成功，但当前技术锚点相反，故倾向跟随技术锚点看涨，但记忆中的失败案例警示风险。最终选择跌，因震荡横盘下多头排列可能已反映在价格中，且无新信息推动突破。"
  },
  "outcome_observation": {
    "outcome_id": "OUT-601600-2024-07-10",
    "task_id": "FIN-601600-2024-07-10",
    "observed_at": "2024-07-10T15:30:00+08:00",
    "matured": true,
    "outcome_label": "跌",
    "task_score": {
      "reference_prediction": "跌",
      "correct": true,
      "pct_change": -5.875440658049358
    },
    "source_ref": "中国铝业_rolling_log_v7.xlsx#row=18"
  },
  "state_assessment": {
    "task_id": "FIN-601600-2024-07-10",
    "assessments": [
      {
        "memory_id": "reflection_2024-01-16_4828899746964504446",
        "status": "effective",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility",
          "OUT-601600-2024-01-16"
        ],
        "rationale": "市场状态（震荡横盘、正常波动、量能正常）与当前完全匹配，且历史结果成熟（预测跌、实际跌），支持当前方向判断。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-06-14_2353265536331580954",
        "status": "effective",
        "confidence": 0.6,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility",
          "OUT-601600-2024-06-14"
        ],
        "rationale": "市场状态匹配，但历史结果（预测跌、实际涨）显示失败，提供反向警示，仍具参考价值。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-06-28_4082160741577564961",
        "status": "effective",
        "confidence": 0.6,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility",
          "OUT-601600-2024-06-28"
        ],
        "rationale": "市场状态匹配，历史结果（预测跌、实际涨）失败，但内容分析正常波动与当前一致，提供失败案例参考。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-17_1639958207187386258",
        "status": "effective",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility",
          "OUT-601600-2024-01-17"
        ],
        "rationale": "市场状态匹配，历史结果（预测跌、实际跌）成功，且5日涨跌幅正值与当前相似，支持方向判断。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-08_7900531323572241136",
        "status": "effective",
        "confidence": 0.6,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility",
          "OUT-601600-2024-01-08"
        ],
        "rationale": "市场状态匹配，历史结果（预测跌、实际跌）成功，但5日涨跌幅0%与当前3.15%有差异，参考价值略低。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-06-07_641018742717260774",
        "status": "effective",
        "confidence": 0.6,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility",
          "OUT-601600-2024-06-07"
        ],
        "rationale": "市场状态匹配，历史结果（预测跌、实际跌）成功，但内容提及高波动，与当前正常波动有差异，参考价值中等。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-02-21_1080189264560818221",
        "status": "condition_mismatch",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.technical_anchor",
          "market_state.return_5d_pct"
        ],
        "rationale": "当前技术锚点为多头排列，但该记忆内容强调空头排列与当前相反，且5日涨幅差异大，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-02_3850292946405872382",
        "status": "condition_mismatch",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.technical_anchor",
          "market_state.trend"
        ],
        "rationale": "该记忆适用条件为上涨趋势，而当前为震荡横盘，趋势状态不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-05-17_7057742626486240564",
        "status": "condition_mismatch",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.technical_anchor",
          "market_state.trend"
        ],
        "rationale": "该记忆适用条件为上涨趋势，当前为震荡横盘，趋势不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-03-13_1394856683498504343",
        "status": "effective",
        "confidence": 0.6,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility",
          "OUT-601600-2024-03-13"
        ],
        "rationale": "市场状态匹配，历史结果（预测涨、实际涨）成功，但内容强调多头排列与当前一致，提供顺势参考。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-05-08_4041824082676815685",
        "status": "condition_mismatch",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.trend",
          "market_state.volatility"
        ],
        "rationale": "该记忆适用条件为上涨趋势和缩量阴跌，当前为震荡横盘和正常波动，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-05-29_2868348131788737488",
        "status": "condition_mismatch",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.technical_anchor",
          "market_state.trend"
        ],
        "rationale": "该记忆适用条件为上涨趋势，当前为震荡横盘，趋势不匹配。",
        "assessment_version": "finance-state-selector-v1"
      }
    ],
    "selected_memory_ids": [
      "reflection_2024-01-16_4828899746964504446",
      "reflection_2024-01-17_1639958207187386258",
      "reflection_2024-06-14_2353265536331580954",
      "reflection_2024-06-28_4082160741577564961"
    ],
    "set_sufficiency": "sufficient",
    "missing_information": []
  }
}
