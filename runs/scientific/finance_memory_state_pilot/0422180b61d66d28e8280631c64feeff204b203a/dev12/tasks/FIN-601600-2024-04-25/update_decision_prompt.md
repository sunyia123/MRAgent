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
    "task_id": "FIN-601600-2024-04-25",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-04-25T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-04-24",
      "trend": "震荡横盘",
      "volatility": "高波动",
      "volume": "量能正常",
      "technical_anchor": "空头排列",
      "return_5d_pct": -4.6835
    },
    "visible_information_ids": [
      "INFO-cb807fb4c5da"
    ],
    "visible_information": [
      {
        "information_id": "INFO-cb807fb4c5da",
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
      "memory_id": "reflection_2024-01-08_7900531323572241136",
      "created_at": "2024-01-08T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比分析今日环境与案例背景：\n\n【支持“跌”直觉的因素】\n- SUCC_x（若有）通常对应空头排列环境，今日空头排列吻合\n- 技术锚点明确，技术派做空逻辑成立\n\n【质疑“跌”直觉的因素】\n- 震荡横盘+正常量能表明市场并非单边弱势，多空力量平衡\n- 5日涨跌幅0%显示下方存在支撑，空头未形成有效突破\n- FAIL_y（若有）可能显示空头排列+横盘环境常出现“假突破后反弹”\n- **关键风险**：暂无成功案例支撑 → 预测模型对此类环境缺乏验证，逻辑基础薄弱\n\n【辩证判断】\n虽然技术面空头排列支持下跌直觉，但市场实际表现为多空平衡（横盘+量能正常），且无案例验证该情景下的下跌有效性。综合来看，正反证据冲突，初次直觉的可靠性不足，应降低置信度。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-01-08",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-01-08T15:30:00+08:00"
      },
      "fixed_tokens": 312
    }
  ],
  "task_prediction": {
    "prediction": "跌",
    "rationale": "当前市场状态为震荡横盘、高波动、量能正常，技术锚点为空头排列，5日跌幅达-4.68%，显示短期下跌趋势明显。最终记忆集合中三个历史案例均处于相同市场状态（震荡横盘、量能正常）且预测下跌成功，验证了空头排列环境下做空逻辑的有效性。尽管震荡横盘可能暗示多空平衡，但当前跌幅较大且技术面偏空，结合历史成功经验，维持下跌判断。"
  },
  "outcome_observation": {
    "outcome_id": "OUT-601600-2024-04-25",
    "task_id": "FIN-601600-2024-04-25",
    "observed_at": "2024-04-25T15:30:00+08:00",
    "matured": true,
    "outcome_label": "涨",
    "task_score": {
      "reference_prediction": "涨",
      "correct": true,
      "pct_change": 3.585657370517925
    },
    "source_ref": "中国铝业_rolling_log_v7.xlsx#row=10"
  },
  "state_assessment": {
    "task_id": "FIN-601600-2024-04-25",
    "assessments": [
      {
        "memory_id": "reflection_2024-01-16_4828899746964504446",
        "status": "effective",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.trend=震荡横盘",
          "market_state.technical_anchor=空头排列",
          "OUT-601600-2024-01-16"
        ],
        "rationale": "市场状态与当前完全匹配，历史结果成熟且预测正确，技术锚点一致。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-17_1639958207187386258",
        "status": "effective",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.trend=震荡横盘",
          "market_state.technical_anchor=空头排列",
          "OUT-601600-2024-01-17"
        ],
        "rationale": "市场状态匹配，历史结果成熟且预测正确，技术锚点一致。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-02-21_1080189264560818221",
        "status": "condition_mismatch",
        "confidence": 0.9,
        "evidence_refs": [
          "market_state.technical_anchor=空头排列",
          "memory.applicability_condition=多头排列",
          "OUT-601600-2024-02-21"
        ],
        "rationale": "记忆技术锚点为多头排列，与当前空头排列冲突，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-08_7900531323572241136",
        "status": "effective",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.trend=震荡横盘",
          "market_state.technical_anchor=空头排列",
          "OUT-601600-2024-01-08"
        ],
        "rationale": "市场状态匹配，历史结果成熟且预测正确，技术锚点一致。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-03-13_1394856683498504343",
        "status": "condition_mismatch",
        "confidence": 0.9,
        "evidence_refs": [
          "market_state.technical_anchor=空头排列",
          "memory.applicability_condition=多头排列",
          "OUT-601600-2024-03-13"
        ],
        "rationale": "记忆技术锚点为多头排列，与当前空头排列冲突，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-02_3850292946405872382",
        "status": "condition_mismatch",
        "confidence": 0.9,
        "evidence_refs": [
          "market_state.trend=震荡横盘",
          "memory.applicability_condition=上涨趋势",
          "OUT-601600-2024-04-02"
        ],
        "rationale": "记忆趋势为上涨趋势，与当前震荡横盘不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-22_3090751369469101843",
        "status": "condition_mismatch",
        "confidence": 0.9,
        "evidence_refs": [
          "market_state.trend=震荡横盘",
          "memory.applicability_condition=上涨趋势",
          "OUT-601600-2024-04-22"
        ],
        "rationale": "记忆趋势为上涨趋势，与当前震荡横盘不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-11_5616035655818008788",
        "status": "condition_mismatch",
        "confidence": 0.9,
        "evidence_refs": [
          "market_state.trend=震荡横盘",
          "memory.applicability_condition=上涨趋势",
          "OUT-601600-2024-04-11"
        ],
        "rationale": "记忆趋势为上涨趋势，与当前震荡横盘不匹配。",
        "assessment_version": "finance-state-selector-v1"
      }
    ],
    "selected_memory_ids": [
      "reflection_2024-01-16_4828899746964504446",
      "reflection_2024-01-17_1639958207187386258",
      "reflection_2024-01-08_7900531323572241136"
    ],
    "set_sufficiency": "sufficient",
    "missing_information": []
  }
}
