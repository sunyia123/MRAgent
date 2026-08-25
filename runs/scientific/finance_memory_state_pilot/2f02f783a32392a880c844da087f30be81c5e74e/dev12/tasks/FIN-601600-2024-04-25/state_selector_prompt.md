## system

你是金融持续任务中的记忆状态审计器。你需要判断历史反思记忆在当前任务条件下是否适用，并直接选择规模受控的最终记忆集合。

状态定义：
- effective：记忆的任务条件与当前任务匹配，并且输入中存在决策时点前已经成熟的历史结果支持；
- condition_mismatch：记忆内容和来源真实，但标的、事件阶段、预测期限或市场状态与当前任务不匹配；
- insufficient_evidence：来源链路不完整，或输入证据不足以区分前两类。

只能使用当前任务、任务时可见状态、候选记忆以及输入中明确给出的历史成熟结果。当前任务的实际结果、未来行情、旧流程正确性和离线分层标签不可见。

对全部候选一次完成判断。最终集合可以为空、单条或多条，最多4条，且记忆上下文不得超过2048个固定预算词元。单条已经足够时不要增加第二条；证据不足或条件不匹配的记忆不得仅因语义相似而纳入。

每个判断必须引用输入中的task字段、memory_id或outcome_id。assessment_version固定输出finance-state-selector-v1。只输出符合所附JSON Schema的JSON对象，不要输出Markdown代码围栏或补充说明。

## user

输出JSON Schema：
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "finance-memory-state-pilot/memory-state-assessment-v1",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "task_id",
    "assessments",
    "selected_memory_ids",
    "set_sufficiency",
    "missing_information"
  ],
  "properties": {
    "task_id": {
      "type": "string"
    },
    "assessments": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "memory_id",
          "status",
          "confidence",
          "evidence_refs",
          "rationale",
          "assessment_version"
        ],
        "properties": {
          "memory_id": {
            "type": "string"
          },
          "status": {
            "enum": [
              "effective",
              "condition_mismatch",
              "insufficient_evidence"
            ]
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
          "assessment_version": {
            "const": "finance-state-selector-v1"
          }
        }
      }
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
    "missing_information": {
      "type": "array",
      "items": {
        "type": "string"
      }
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
  "candidate_memories": [
    {
      "memory": {
        "memory_id": "reflection_2024-01-16_4828899746964504446",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比分析今日环境与SUCC_1案例：\n\n【支持“跌”直觉的因素】\n- 空头排列环境完全吻合，SUCC_1案例在相同技术锚点下预测下跌成功，逻辑成立\n- 5日涨跌幅-0.50%延续小幅回调趋势，符合技术派做空预期\n- 宏观/技术锚点明确，做空逻辑有技术支撑\n\n【质疑“跌”直觉的因素】\n- 震荡横盘+正常量能状态与SUCC_1背景存在差异——SUCC_1案例中实际市场走势未被完整记录，无法确认其真实市场特征\n- 多空力量在震荡横盘格局下相对平衡，单边下跌概率降低\n- 正常波动+正常量能表明市场未出现恐慌性抛售，做空动能不足\n\n【关键矛盾】\n空头排列支持做空，但震荡横盘特征与单边下跌环境不符。正反证据冲突严重。\n\n【决策】\n尽管空头排列技术面偏空，但结合震荡横盘格局，预测单边下跌的置信度应降低。综合判断：最终方向维持“跌”，但因多空平衡特征显著，置信度设置为55%（低于60%阈值）。",
        "derived_from": [
          "FIN-601600-2024-01-16",
          "OUT-601600-2024-01-16"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-01-16T15:30:00+08:00",
        "version_id": "MV-c07a94d9ea2011ad"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-01-16",
        "task_id": "FIN-601600-2024-01-16",
        "observed_at": "2024-01-16T15:30:00+08:00",
        "matured": true,
        "outcome_label": "跌",
        "task_score": {
          "reference_prediction": "跌",
          "correct": true,
          "pct_change": 0.0
        },
        "source_ref": "中国铝业_rolling_log_v7.xlsx#row=3"
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-01-17_1639958207187386258",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正方（支持“跌”）】历史成功案例SUCC_1（1月16日）和SUCC_2（1月8日）均在空头排列环境下预测下跌成功，技术逻辑完全吻合今日市场背景。当前宏观/技术锚点为\"空头排列\"，技术派做空逻辑成立。5日涨跌幅-3.19%显示短期下跌趋势延续，空头动能未衰竭。\n\n【反方（质疑“跌”）】成功案例背景存在关键差异：SUCC_1的5日涨跌幅仅-0.50%（小幅回调），SUCC_2未披露涨跌幅数据。而当前5日涨跌幅已达-3.19%，说明下跌已发生且跌幅显著，\"追空\"风险收益比下降。更重要的是，当前趋势状态为\"震荡横盘\"而非单边下跌，正常量能+正常波动表明多空力量相对平衡，市场并未呈现SUCC案例中的单边空头格局。\n\n【辩证结论】当前市场更接近\"下跌后的震荡消化\"而非\"持续单边下跌\"。空头排列的技术压力确实存在，但-3.19%的跌幅已部分释放做空动能，追空胜率下降。正反证据冲突，置信度需下调。",
        "derived_from": [
          "FIN-601600-2024-01-17",
          "OUT-601600-2024-01-17"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-01-17T15:30:00+08:00",
        "version_id": "MV-76ec5163964d094b"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-01-17",
        "task_id": "FIN-601600-2024-01-17",
        "observed_at": "2024-01-17T15:30:00+08:00",
        "matured": true,
        "outcome_label": "跌",
        "task_score": {
          "reference_prediction": "跌",
          "correct": true,
          "pct_change": -3.187919463087252
        },
        "source_ref": "中国铝业_rolling_log_v7.xlsx#row=4"
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-02-21_1080189264560818221",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【核心矛盾识别】经过严谨对比分析，发现当前环境与历史成功案例(SUCC_1、SUCC_2)存在**根本性矛盾**：\n\n1. **技术锚点冲突**：\n   - SUCC_1/SUCC_2的技术锚点 = **空头排列**（看跌背景）\n   - 当前环境的技术锚点 = **多头排列**（看涨背景）\n   - 两者完全相反，历史成功经验**完全不适用**\n\n2. **趋势状态矛盾**：\n   - SUCC案例背景：明确下跌趋势\n   - 当前环境：震荡横盘（非单边下跌）\n\n3. **涨幅状态矛盾**：\n   - SUCC案例：5日涨跌幅为负（-0.50%、-3.19%），下跌趋势延续\n   - 当前环境：5日涨跌幅+6.07%，**已积累较大涨幅**，存在回调压力但非单边看跌\n\n4. **高波动环境风险**：\n   - 高波动+多头排列组合下，急涨后容易出现**报复性反弹**，而非持续下跌\n\n【反方证据优先原则】：当成功案例背景与当前环境存在根本性冲突时，应优先采信当前市场信号。当前多头排列+正涨幅环境下，预测下跌的逻辑基础已被破坏。",
        "derived_from": [
          "FIN-601600-2024-02-21",
          "OUT-601600-2024-02-21"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=涨",
        "created_at": "2024-02-21T15:30:00+08:00",
        "version_id": "MV-bfa6a15384a382e9"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-02-21",
        "task_id": "FIN-601600-2024-02-21",
        "observed_at": "2024-02-21T15:30:00+08:00",
        "matured": true,
        "outcome_label": "涨",
        "task_score": {
          "reference_prediction": "涨",
          "correct": true,
          "pct_change": 1.889763779527565
        },
        "source_ref": "中国铝业_rolling_log_v7.xlsx#row=5"
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-01-08_7900531323572241136",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比分析今日环境与案例背景：\n\n【支持“跌”直觉的因素】\n- SUCC_x（若有）通常对应空头排列环境，今日空头排列吻合\n- 技术锚点明确，技术派做空逻辑成立\n\n【质疑“跌”直觉的因素】\n- 震荡横盘+正常量能表明市场并非单边弱势，多空力量平衡\n- 5日涨跌幅0%显示下方存在支撑，空头未形成有效突破\n- FAIL_y（若有）可能显示空头排列+横盘环境常出现“假突破后反弹”\n- **关键风险**：暂无成功案例支撑 → 预测模型对此类环境缺乏验证，逻辑基础薄弱\n\n【辩证判断】\n虽然技术面空头排列支持下跌直觉，但市场实际表现为多空平衡（横盘+量能正常），且无案例验证该情景下的下跌有效性。综合来看，正反证据冲突，初次直觉的可靠性不足，应降低置信度。",
        "derived_from": [
          "FIN-601600-2024-01-08",
          "OUT-601600-2024-01-08"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-01-08T15:30:00+08:00",
        "version_id": "MV-0446d88246aac56a"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-01-08",
        "task_id": "FIN-601600-2024-01-08",
        "observed_at": "2024-01-08T15:30:00+08:00",
        "matured": true,
        "outcome_label": "跌",
        "task_score": {
          "reference_prediction": "跌",
          "correct": true,
          "pct_change": 0.0
        },
        "source_ref": "中国铝业_rolling_log_v7.xlsx#row=2"
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-03-13_1394856683498504343",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【正反辩证分析】\n\n**正面证据（支持涨）：**\n- 当前技术锚点：多头排列（顺势看涨背景）\n- 量能状态正常，趋势稳定\n- 5日涨幅2.53%显示市场温和上行\n- 波动状态正常，无异常风险信号\n\n**反面证据（警示风险）：**\n- 历史成功案例(SUCC_1/SUCC_2)的核心逻辑是**空头排列下的逆势做多**\n- 当前环境是**多头排列**（性质相反）\n- 复盘已明确指出存在「根本性矛盾」：成功案例在空头背景中预测涨，而当前是多头背景\n\n**辩证结论：**\n成功案例(SUCC_1)的成功逻辑是「在空头背景中逆势做多」，而当前环境是「多头背景下的顺势做多」，两者本质不同，不可简单类比。当前环境应采用**顺势逻辑**而非逆向参考。\n\n**风险评级：** 中等（因技术锚点与成功案例存在本质冲突）",
        "derived_from": [
          "FIN-601600-2024-03-13",
          "OUT-601600-2024-03-13"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=涨",
        "created_at": "2024-03-13T15:30:00+08:00",
        "version_id": "MV-b32f24175da70cb5"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-03-13",
        "task_id": "FIN-601600-2024-03-13",
        "observed_at": "2024-03-13T15:30:00+08:00",
        "matured": true,
        "outcome_label": "涨",
        "task_score": {
          "reference_prediction": "涨",
          "correct": true,
          "pct_change": 1.174743024963298
        },
        "source_ref": "中国铝业_rolling_log_v7.xlsx#row=6"
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-04-02_3850292946405872382",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【关键矛盾识别】经过严谨对比分析，发现当前环境与历史成功案例(SUCC_1、SUCC_2)存在**根本性矛盾**：\n\n**1. 技术锚点冲突：**\n- SUCC_1/SUCC_2的成功背景 = **空头排列**（看跌背景下的反弹预测）\n- 当前环境的技术锚点 = **多头排列**（看涨背景）\n\n**2. 趋势状态冲突：**\n- SUCC_1/SUCC_2的案例 = 逆势看涨（空头市场中预测上涨）\n- 当前环境 = 顺势看涨（多头市场中预测上涨）\n\n**3. 置信度修正：**\n历史成功案例虽预测准确，但它们是在**不利背景**（空头排列）中成功，这种成功经验在**有利背景**（多头排列）下的可复制性存疑。\n\n**最终判断：**\n当前环境的**顺势特征**（多头排列+上涨趋势+量能正常）提供了独立的看涨依据，与历史案例背景虽不同，但方向一致。尽管历史成功逻辑无法直接套用，但当前环境的正面证据仍然充分。建议维持看涨判断，但置信度需适度下调。",
        "derived_from": [
          "FIN-601600-2024-04-02",
          "OUT-601600-2024-04-02"
        ],
        "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=涨",
        "created_at": "2024-04-02T15:30:00+08:00",
        "version_id": "MV-4d03f0d15994882c"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-04-02",
        "task_id": "FIN-601600-2024-04-02",
        "observed_at": "2024-04-02T15:30:00+08:00",
        "matured": true,
        "outcome_label": "涨",
        "task_score": {
          "reference_prediction": "涨",
          "correct": true,
          "pct_change": 0.1303780964797996
        },
        "source_ref": "中国铝业_rolling_log_v7.xlsx#row=7"
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-04-22_3090751369469101843",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【关键矛盾识别】经过严谨对比分析，发现当前环境与历史成功案例(SUCC_1、SUCC_2)存在根本性矛盾：\n\n**核心冲突：**\n- SUCC_1/SUCC_2的成功背景 = 空头排列（逆势反弹预测，看跌背景下的低点做多策略）\n- 当前环境的技术锚点 = 多头排列（顺势上涨趋势）\n\n**本质差异：**\n成功案例是'逆境求胜'型（下跌趋势中找反弹买点），而当前是'顺势而为'型（上涨趋势中继续看多）。两者虽预测方向相同，但底层逻辑完全相反，不能简单类比。\n\n**风险提示：**\n当前5日跌幅-3.36%，属于正常回调还是趋势反转信号尚不明朗。在多头排列的上涨趋势中，出现短期回调是正常现象，但历史成功案例的空头背景无法为当前顺势做多提供有效支撑。\n\n**辩证结论：**\n基于当前环境（上涨趋势+多头排列），初步直觉'看涨'方向合理，但支撑逻辑并非来自SUCC_1/SUCC_2案例。置信度需适度下调。",
        "derived_from": [
          "FIN-601600-2024-04-22",
          "OUT-601600-2024-04-22"
        ],
        "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=涨",
        "created_at": "2024-04-22T15:30:00+08:00",
        "version_id": "MV-7727ec264474b505"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-04-22",
        "task_id": "FIN-601600-2024-04-22",
        "observed_at": "2024-04-22T15:30:00+08:00",
        "matured": true,
        "outcome_label": "涨",
        "task_score": {
          "reference_prediction": "涨",
          "correct": true,
          "pct_change": 0.1290322580645098
        },
        "source_ref": "中国铝业_rolling_log_v7.xlsx#row=9"
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-04-11_5616035655818008788",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:经过严谨对比分析，发现当前环境与历史成功案例(SUCC_1、SUCC_2)存在**根本性矛盾**：\n\n**核心冲突：**\n- SUCC_1/SUCC_2的成功背景 = **空头排列**（逆势反弹预测，看跌背景下的低点做多）\n- 当前环境的技术锚点 = **多头排列**（顺势看涨背景）\n\n**关键差异：**\n| 维度 | SUCC_1/2 成功背景 | 当前环境 |\n|------|------------------|----------|\n| 趋势 | 空头排列（下跌趋势） | 多头排列（上涨趋势） |\n| 性质 | 逆势反弹预测 | 顺势延续预测 |\n| 风险 | 左侧交易风险高 | 右侧交易风险低 |\n\n**辩证结论：**\n虽然SUCC_1/2预测均成功，但成功逻辑建立在\"超跌反弹\"基础上。当前多头排列环境属于**不同交易范式**，直接套用历史成功率存在逻辑缺陷。当前环境的正确参照物应为：顺势上涨趋势下的量价配合，而非空头反弹案例。\n\n**修正判断：**\n当前环境（多头排列+量能正常+趋势稳定）本身支持看涨，无需依赖\"反弹逻辑\"。这是优势而非风险。但鉴于参照案例范式不匹配，置信度需适度下调。",
        "derived_from": [
          "FIN-601600-2024-04-11",
          "OUT-601600-2024-04-11"
        ],
        "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=涨",
        "created_at": "2024-04-11T15:30:00+08:00",
        "version_id": "MV-1ff472ed091a848d"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-04-11",
        "task_id": "FIN-601600-2024-04-11",
        "observed_at": "2024-04-11T15:30:00+08:00",
        "matured": true,
        "outcome_label": "涨",
        "task_score": {
          "reference_prediction": "涨",
          "correct": true,
          "pct_change": 1.302083333333348
        },
        "source_ref": "中国铝业_rolling_log_v7.xlsx#row=8"
      }
    }
  ],
  "budget": {
    "max_memories": 4,
    "max_memory_tokens": 2048
  }
}
