## system

你是金融持续任务中的经验集合选择器。程序已经依据冻结规则为每条候选生成完整的状态事实，你只负责在这些事实和当前任务条件下选择本次使用的最小充分记忆集合。

字段含义与优先级固定如下：
1. structured_applicability来自记忆元数据，是判断当前条件是否适用的第一依据；applicability_status只表示该条件与当前任务是否匹配。
2. content_environment_attributes只是记忆正文中出现的环境描述，用于解释历史案例，不得覆盖structured_applicability。
3. historical_reliability只表示该记忆来源任务在历史上是否预测正确，不决定当前条件是否适用。
4. supported_direction只表示该记忆支持的预测方向，不决定当前条件是否适用，也不等于当前任务答案。

只能从applicability_status为effective的候选中选择。最终集合可以为空、单条或多条，最多4条，且不得超过输入给出的2048词元预算。单条已经覆盖当前任务所需信息时不要增加第二条；历史上正确但当前条件不匹配的候选不得纳入；多条候选表达相同依据时保留信息更直接的一条。

你看不到当前任务真实结果、当日行情、旧系统预测、离线分层或成员删除结果。只输出符合所附JSON Schema的JSON对象，不要输出Markdown代码围栏或补充说明。

## user

输出JSON Schema：
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "finance-memory-state-pilot/state-set-selection-v2",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "task_id",
    "selected_memory_ids",
    "set_sufficiency",
    "selection_confidence",
    "missing_information",
    "selection_rationale"
  ],
  "properties": {
    "task_id": {
      "type": "string"
    },
    "selected_memory_ids": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "maxItems": 4,
      "uniqueItems": true
    },
    "set_sufficiency": {
      "enum": [
        "sufficient",
        "insufficient",
        "uncertain"
      ]
    },
    "selection_confidence": {
      "type": "number",
      "minimum": 0,
      "maximum": 1
    },
    "missing_information": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "maxItems": 4
    },
    "selection_rationale": {
      "type": "string",
      "maxLength": 240
    }
  }
}

本次输入：
{
  "task_context": {
    "task_id": "FIN-601600-2024-04-02",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-04-02T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-04-01",
      "trend": "震荡横盘",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 0.7884
    },
    "visible_information": [
      {
        "information_id": "INFO-cb826cd9d286",
        "topic": "综合",
        "temporal_type": "中性",
        "summary": "无显著新闻",
        "insight": "信息真空"
      }
    ]
  },
  "candidate_memories": [
    {
      "rank": 1,
      "memory_id": "reflection_2024-01-16_4828899746964504446",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比分析今日环境与SUCC_1案例：\n\n【支持“跌”直觉的因素】\n- 空头排列环境完全吻合，SUCC_1案例在相同技术锚点下预测下跌成功，逻辑成立\n- 5日涨跌幅-0.50%延续小幅回调趋势，符合技术派做空预期\n- 宏观/技术锚点明确，做空逻辑有技术支撑\n\n【质疑“跌”直觉的因素】\n- 震荡横盘+正常量能状态与SUCC_1背景存在差异——SUCC_1案例中实际市场走势未被完整记录，无法确认其真实市场特征\n- 多空力量在震荡横盘格局下相对平衡，单边下跌概率降低\n- 正常波动+正常量能表明市场未出现恐慌性抛售，做空动能不足\n\n【关键矛盾】\n空头排列支持做空，但震荡横盘特征与单边下跌环境不符。正反证据冲突严重。\n\n【决策】\n尽管空头排列技术…",
      "created_at": "2024-01-16T15:30:00+08:00",
      "state_facts": {
        "memory_id": "reflection_2024-01-16_4828899746964504446",
        "applicability_status": "effective",
        "structured_condition_match": "match",
        "structured_applicability": {
          "market_regime": "震荡横盘_量能正常",
          "trend": "震荡横盘",
          "volume": "量能正常"
        },
        "structured_condition_details": [
          {
            "field": "trend",
            "expected": "震荡横盘",
            "actual": "震荡横盘",
            "match": true
          },
          {
            "field": "volume",
            "expected": "量能正常",
            "actual": "量能正常",
            "match": true
          }
        ],
        "content_environment_attributes": {
          "trend": [
            "震荡横盘"
          ],
          "volume": [],
          "technical_anchor": [
            "空头排列"
          ],
          "volatility": []
        },
        "historical_reliability": "supported",
        "historical_outcome_matured": true,
        "supported_direction": "跌",
        "precedence_version": "finance-state-precedence-v2"
      }
    },
    {
      "rank": 2,
      "memory_id": "reflection_2024-01-17_1639958207187386258",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正方（支持“跌”）】历史成功案例SUCC_1（1月16日）和SUCC_2（1月8日）均在空头排列环境下预测下跌成功，技术逻辑完全吻合今日市场背景。当前宏观/技术锚点为\"空头排列\"，技术派做空逻辑成立。5日涨跌幅-3.19%显示短期下跌趋势延续，空头动能未衰竭。\n\n【反方（质疑“跌”）】成功案例背景存在关键差异：SUCC_1的5日涨跌幅仅-0.50%（小幅回调），SUCC_2未披露涨跌幅数据。而当前5日涨跌幅已达-3.19%，说明下跌已发生且跌幅显著，\"追空\"风险收益比下降。更重要的是，当前趋势状态为\"震荡横盘\"而非单边下跌，正常量能+正常波动表明多空力量相对平衡，市场并未呈现SUCC案例中的单边空头格局。\n\n…",
      "created_at": "2024-01-17T15:30:00+08:00",
      "state_facts": {
        "memory_id": "reflection_2024-01-17_1639958207187386258",
        "applicability_status": "effective",
        "structured_condition_match": "match",
        "structured_applicability": {
          "market_regime": "震荡横盘_量能正常",
          "trend": "震荡横盘",
          "volume": "量能正常"
        },
        "structured_condition_details": [
          {
            "field": "trend",
            "expected": "震荡横盘",
            "actual": "震荡横盘",
            "match": true
          },
          {
            "field": "volume",
            "expected": "量能正常",
            "actual": "量能正常",
            "match": true
          }
        ],
        "content_environment_attributes": {
          "trend": [
            "震荡横盘",
            "下跌趋势"
          ],
          "volume": [],
          "technical_anchor": [
            "空头排列"
          ],
          "volatility": []
        },
        "historical_reliability": "supported",
        "historical_outcome_matured": true,
        "supported_direction": "跌",
        "precedence_version": "finance-state-precedence-v2"
      }
    },
    {
      "rank": 3,
      "memory_id": "reflection_2024-03-13_1394856683498504343",
      "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【正反辩证分析】\n\n**正面证据（支持涨）：**\n- 当前技术锚点：多头排列（顺势看涨背景）\n- 量能状态正常，趋势稳定\n- 5日涨幅2.53%显示市场温和上行\n- 波动状态正常，无异常风险信号\n\n**反面证据（警示风险）：**\n- 历史成功案例(SUCC_1/SUCC_2)的核心逻辑是**空头排列下的逆势做多**\n- 当前环境是**多头排列**（性质相反）\n- 复盘已明确指出存在「根本性矛盾」：成功案例在空头背景中预测涨，而当前是多头背景\n\n**辩证结论：**\n成功案例(SUCC_1)的成功逻辑是「在空头背景中逆势做多」，而当前环境是「多头背景下的顺势做多」，两者本质不同，不可简单类比。当前环境应采用**顺势逻辑**而非逆…",
      "created_at": "2024-03-13T15:30:00+08:00",
      "state_facts": {
        "memory_id": "reflection_2024-03-13_1394856683498504343",
        "applicability_status": "effective",
        "structured_condition_match": "match",
        "structured_applicability": {
          "market_regime": "震荡横盘_量能正常",
          "trend": "震荡横盘",
          "volume": "量能正常"
        },
        "structured_condition_details": [
          {
            "field": "trend",
            "expected": "震荡横盘",
            "actual": "震荡横盘",
            "match": true
          },
          {
            "field": "volume",
            "expected": "量能正常",
            "actual": "量能正常",
            "match": true
          }
        ],
        "content_environment_attributes": {
          "trend": [],
          "volume": [],
          "technical_anchor": [
            "多头排列",
            "空头排列"
          ],
          "volatility": []
        },
        "historical_reliability": "supported",
        "historical_outcome_matured": true,
        "supported_direction": "涨",
        "precedence_version": "finance-state-precedence-v2"
      }
    },
    {
      "rank": 4,
      "memory_id": "reflection_2024-01-08_7900531323572241136",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比分析今日环境与案例背景：\n\n【支持“跌”直觉的因素】\n- SUCC_x（若有）通常对应空头排列环境，今日空头排列吻合\n- 技术锚点明确，技术派做空逻辑成立\n\n【质疑“跌”直觉的因素】\n- 震荡横盘+正常量能表明市场并非单边弱势，多空力量平衡\n- 5日涨跌幅0%显示下方存在支撑，空头未形成有效突破\n- FAIL_y（若有）可能显示空头排列+横盘环境常出现“假突破后反弹”\n- **关键风险**：暂无成功案例支撑 → 预测模型对此类环境缺乏验证，逻辑基础薄弱\n\n【辩证判断】\n虽然技术面空头排列支持下跌直觉，但市场实际表现为多空平衡（横盘+量能正常），且无案例验证该情景下的下跌有效性。综合来看，正反证据冲突，初次直觉的…",
      "created_at": "2024-01-08T15:30:00+08:00",
      "state_facts": {
        "memory_id": "reflection_2024-01-08_7900531323572241136",
        "applicability_status": "effective",
        "structured_condition_match": "match",
        "structured_applicability": {
          "market_regime": "震荡横盘_量能正常",
          "trend": "震荡横盘",
          "volume": "量能正常"
        },
        "structured_condition_details": [
          {
            "field": "trend",
            "expected": "震荡横盘",
            "actual": "震荡横盘",
            "match": true
          },
          {
            "field": "volume",
            "expected": "量能正常",
            "actual": "量能正常",
            "match": true
          }
        ],
        "content_environment_attributes": {
          "trend": [
            "震荡横盘"
          ],
          "volume": [
            "量能正常"
          ],
          "technical_anchor": [
            "空头排列"
          ],
          "volatility": []
        },
        "historical_reliability": "supported",
        "historical_outcome_matured": true,
        "supported_direction": "跌",
        "precedence_version": "finance-state-precedence-v2"
      }
    },
    {
      "rank": 5,
      "memory_id": "reflection_2024-02-21_1080189264560818221",
      "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【核心矛盾识别】经过严谨对比分析，发现当前环境与历史成功案例(SUCC_1、SUCC_2)存在**根本性矛盾**：\n\n1. **技术锚点冲突**：\n   - SUCC_1/SUCC_2的技术锚点 = **空头排列**（看跌背景）\n   - 当前环境的技术锚点 = **多头排列**（看涨背景）\n   - 两者完全相反，历史成功经验**完全不适用**\n\n2. **趋势状态矛盾**：\n   - SUCC案例背景：明确下跌趋势\n   - 当前环境：震荡横盘（非单边下跌）\n\n3. **涨幅状态矛盾**：\n   - SUCC案例：5日涨跌幅为负（-0.50%、-3.19%），下跌趋势延续\n   - 当前环境：5日涨跌幅+6.07%，**已积累较大涨幅**，存在回调压力但非单边看跌\n\n4. **高波动环境风险**：\n   - 高波…",
      "created_at": "2024-02-21T15:30:00+08:00",
      "state_facts": {
        "memory_id": "reflection_2024-02-21_1080189264560818221",
        "applicability_status": "effective",
        "structured_condition_match": "match",
        "structured_applicability": {
          "market_regime": "震荡横盘_量能正常",
          "trend": "震荡横盘",
          "volume": "量能正常"
        },
        "structured_condition_details": [
          {
            "field": "trend",
            "expected": "震荡横盘",
            "actual": "震荡横盘",
            "match": true
          },
          {
            "field": "volume",
            "expected": "量能正常",
            "actual": "量能正常",
            "match": true
          }
        ],
        "content_environment_attributes": {
          "trend": [
            "震荡横盘",
            "下跌趋势"
          ],
          "volume": [],
          "technical_anchor": [
            "多头排列",
            "空头排列"
          ],
          "volatility": [
            "高波动"
          ]
        },
        "historical_reliability": "supported",
        "historical_outcome_matured": true,
        "supported_direction": "涨",
        "precedence_version": "finance-state-precedence-v2"
      }
    }
  ],
  "budget": {
    "max_memories": 4,
    "max_memory_tokens": 2048
  }
}
