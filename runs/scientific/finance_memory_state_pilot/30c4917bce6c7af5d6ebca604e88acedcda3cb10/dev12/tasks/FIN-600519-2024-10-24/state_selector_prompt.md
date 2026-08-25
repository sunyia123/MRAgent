## system

你是金融持续任务中的记忆状态审计器。你需要判断历史反思记忆在当前任务条件下是否适用，并直接选择规模受控的最终记忆集合。

状态定义：
- effective：记忆的任务条件与当前任务匹配，并且输入中存在决策时点前已经成熟的历史结果支持；
- condition_mismatch：记忆内容和来源真实，但标的、事件阶段、预测期限或市场状态与当前任务不匹配；
- insufficient_evidence：来源链路不完整，或输入证据不足以区分前两类。

只能使用当前任务、任务时可见状态、候选记忆以及输入中明确给出的历史成熟结果。当前任务的实际结果、未来行情、旧流程正确性和离线分层标签不可见。

对全部候选一次完成判断。最终集合可以为空、单条或多条，最多4条，且记忆上下文不得超过2048个固定预算词元。单条已经足够时不要增加第二条；证据不足或条件不匹配的记忆不得仅因语义相似而纳入。

每个判断最多引用3项输入字段或ID，理由控制在80个汉字以内。assessment_version固定输出finance-state-selector-v1。只输出符合所附JSON Schema的JSON对象，不要输出Markdown代码围栏或补充说明。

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
            "maxItems": 3,
            "uniqueItems": true
          },
          "rationale": {
            "type": "string",
            "maxLength": 160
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
    "visible_information": [
      {
        "information_id": "INFO-d58dfff3a2b8",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "10-22政治局会议部署促消费+10-23 LPR下调+10-22社零总额增长"
      },
      {
        "information_id": "INFO-1bec9f2e35f4",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "经销商降价销售茅台/飞天茅台(10-21~22)、茅台价格下行(10-22)、电商冲击终端市场(10-23)、茅台保健酒厂查处违规销售(10-21)、员工讨薪(10-23)"
      },
      {
        "information_id": "INFO-4e26c7693388",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台遭融资净卖出(10-23)、融资减持贵州茅台(10-24)、融券余额居首(10-21)、主力资金净流出(10-21)、两融余额增加(10-22~23)"
      },
      {
        "information_id": "INFO-1bbfb11b38a0",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台发生大宗交易(10-23)、外资加仓贵州茅台(10-24)、北向资金成交贵州茅台(10-22)、位列沪股通前三(10-23)"
      },
      {
        "information_id": "INFO-9612c9862182",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "茅台酱香系列酒增加授权电商(10-24)、茅台调整渠道稳定市场(10-21)"
      },
      {
        "information_id": "INFO-f1134124fd79",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "食品饮料板块拉升/上涨/上扬(10-22)、酿酒板块走强(10-22)、消费ETF上涨(10-22)、ETF成交额突破/净申购(10-22)、消费ETF成交活跃(10-21)"
      },
      {
        "information_id": "INFO-018fb9928a6f",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "食品饮料行业下跌(10-21)、贵州茅台股价下跌(10-21)"
      },
      {
        "information_id": "INFO-18c89b1789cc",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "珍酒新增产能(10-22)"
      }
    ]
  },
  "candidate_memories": [
    {
      "memory": {
        "memory_id": "reflection_2024-10-23_4050054826048652724",
        "content": "[复盘] 预测:跌 | 实际:涨 | 理由:【核心对比】当前环境：上涨趋势+高波动+量能正常+多头排列+5日涨2.59%。成功案例SUCC_1(2024-10-21)预测跌成功，背景为高波动+缩量阴跌+短期下跌动能强，与今日高波动环境高度一致；SUCC_2(2024-04-02)量能正常+多头排列+接近零轴涨跌幅，与今日也有一定相似度。失败案例FAIL_1(2024-10-22)和FAIL_2(2024-04-03)均为低波动环境，而今日是【高波动】——这一关键差异显著降低了失败案例的参考价值。【正方强化】高波动环境下阴跌后空头动能易加速释放，5日涨幅2.59%累积了回调压力。【反方削弱】虽然多头排列+上涨趋势构成支撑，但高波动本身就是双刃剑，不构成否决跌的理由。【最终裁定】…",
        "derived_from": [
          "FIN-600519-2024-10-23",
          "OUT-600519-2024-10-23"
        ],
        "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=跌",
        "created_at": "2024-10-23T15:30:00+08:00",
        "version_id": "MV-18f01665994e38b0"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-10-23",
        "observed_at": "2024-10-23T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-09-12_4500470771916009414",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:<think>\n让我仔细分析这个任务：\n\n**当前环境分析：**\n- 趋势状态: 下跌趋势\n- 波动状态: 正常波动\n- 量能状态: 放量异常\n- 宏观/技术锚点: 空头排列\n- 5日涨跌幅: -4.31%\n\n**初步直觉：跌**\n\n**成功案例分析：**\n\nSUCC_1 (2024-06-21):\n- 背景：上涨趋势+多头排列+5日涨幅+1.44%\n- 预测跌成功\n- 逻辑：指出当前环境与SUCC_1高度矛盾（趋势方向、均线排列、涨跌幅方向全面相反）\n- 当前环境：下跌趋势+空头排列+5日跌幅-4.31%\n- **相似度分析**：与SUCC_1几乎完全相反\n\nSUCC_2 (2024-07-10):\n- 背景：空头排列+下跌趋势+5日跌幅接近零轴附近（-0.62%）\n- 预测跌成功\n- 当前环境：空头排列+…",
        "derived_from": [
          "FIN-600519-2024-09-12",
          "OUT-600519-2024-09-12"
        ],
        "applicability_condition": "市场状态=下跌趋势_放量异常; 趋势=下跌趋势; 来源预测=跌",
        "created_at": "2024-09-12T15:30:00+08:00",
        "version_id": "MV-3f27cd253b63a651"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-09-12",
        "observed_at": "2024-09-12T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-10-21_779796899074584066",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正方评估（支持初步直觉：跌）】(1) 5日跌幅-4.03%显示短期下跌动能较强；(2) 缩量阴跌表明抛压不重但买盘同样消极，符合惯性下跌特征；(3) 高波动环境下，阴跌后随时可能加速释放空头动能。【反方评估（反对初步直觉：跌）】(1) 上涨趋势+多头排列的技术形态对价格形成支撑，与SUCC_1的背景相似度较高（趋势、均线一致）；(2) SUCC_2中5日近乎持平（-0.09%）的案例与今日-4.03%不同，不能简单套用；(3) 缩量阴跌可能是主力压盘吸筹而非真正看空。【关键矛盾】当前环境与成功案例的相似度仅为中等（趋势和均线一致，但量能、波动、涨跌幅方向均有差异），而与失败案例FAIL_1的核心差…",
        "derived_from": [
          "FIN-600519-2024-10-21",
          "OUT-600519-2024-10-21"
        ],
        "applicability_condition": "市场状态=上涨趋势_缩量阴跌; 趋势=上涨趋势; 来源预测=跌",
        "created_at": "2024-10-21T15:30:00+08:00",
        "version_id": "MV-ff8cb55c24699be0"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-10-21",
        "observed_at": "2024-10-21T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-01-16_7502515926522000817",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正方评估（支持初步直觉：涨）】(1) 5日涨跌幅仅-0.09%，几乎持平于零轴，表明下跌动能衰竭；(2) 量能正常，非缩量诱多格局，多方力量未被消耗；(3) 波动状态正常，排除暴跌前异常平静的陷阱。【反方评估（反对初步直觉：涨）】(1) 宏观/技术锚点为空头排列，这是明确的趋势性看空信号，与当前直觉方向直接冲突；(2) 趋势状态为震荡横盘，而非底部蓄势形态，上涨缺乏趋势依托；(3) 最关键：成功案例(SUCC)缺失，无法验证「震荡横盘+空头排列+微跌」之后上涨的逻辑可靠性。【辩证结论】空头排列构成的系统性风险权重远超微幅下跌带来的反弹预期。在没有成功案例支撑的情况下，自我否决…",
        "derived_from": [
          "FIN-600519-2024-01-16",
          "OUT-600519-2024-01-16"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-01-16T15:30:00+08:00",
        "version_id": "MV-c2e0dfb01a305a1b"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-01-16",
        "observed_at": "2024-01-16T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-03-15_4685346538742197820",
        "content": "[复盘] 预测:跌 | 实际:涨 | 理由:【正方评估（支持直觉反方向：涨）】5日涨跌幅+2.48%显示短期正向动能；宏观/技术锚点为多头排列，支撑价格。【反方评估（支持直觉：跌）】核心逻辑：今日环境与SUCC_1（2024-03-13）的市场背景高度吻合——趋势（震荡横盘）、波动（正常波动）、量能（量能正常）三项核心指标完全一致。SUCC_1在相似背景下成功预测下跌，理由为'锚点矛盾是致命风险点'。当前宏观锚点虽为多头排列，但与震荡横盘趋势形成内部矛盾（强势多头排列应推动趋势上行，而非横盘），这正是SUCC_1所识别的关键风险。今日5日涨幅（+2.48%）甚至高于SUCC_1当时的+2.51%，说明短期获利回吐压力更大。【决策权重】近期案例（SUCC_1…",
        "derived_from": [
          "FIN-600519-2024-03-15",
          "OUT-600519-2024-03-15"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-03-15T15:30:00+08:00",
        "version_id": "MV-1fe3a42666ed9182"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-03-15",
        "observed_at": "2024-03-15T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-10-22_327221554797109457",
        "content": "[复盘] 预测:跌 | 实际:涨 | 理由:【对比分析】\n\n1. **与失败案例FAIL_1（2024-04-03）的相似度分析**：\n   - 量能正常✓、多头排列✓、上涨趋势✓\n   - **关键差异**：FAIL_1是**低波动**，今日是**高波动**\n   - → 波动状态不一致，降低失败案例的参考权重\n\n2. **与成功案例SUCC_1（2024-10-21）的相似度分析**：\n   - **时间最近**：仅相隔1天，市场记忆新鲜\n   - 高波动✓、量能正常✓、空头动能惯性✓\n   - 5日跌幅-0.64%虽小于SUCC_1的-4.03%，但性质相同（惯性下跌）\n   - → 今日环境与最近成功案例高度吻合\n\n3. **矛盾点**：\n   - 反方（FAIL_1）的宏观结构（多头排列+上涨趋势）与当前一致\n   - 但波动状态这一**关键变量**差异显著\n   - 高波…",
        "derived_from": [
          "FIN-600519-2024-10-22",
          "OUT-600519-2024-10-22"
        ],
        "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=跌",
        "created_at": "2024-10-22T15:30:00+08:00",
        "version_id": "MV-b9c3a7684fc26394"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-10-22",
        "observed_at": "2024-10-22T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-08-15_358192349004704507",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【正反辩证对比分析】关键在于最近的失败案例FAIL_1(2024-08-05)与今日环境高度吻合：FAIL_1的背景为空头排列+下跌趋势+5日涨跌幅接近零轴（相似度85%），最终预测跌却实际涨。今日5日涨跌幅为-0.23%，与FAIL_1的零轴附近特征完全一致。而SUCC_1(2024-07-10)虽也是空头排列+下跌趋势+5日跌幅接近零轴，但时间较远（相差1个月+）。核心矛盾点在于：(1) FAIL_1发生于10天前，是距今最近的案例；(2) 在5日涨跌幅接近零轴的特殊节点，空头排列+下跌趋势的环境下，市场容易出现反向波动（缩量诱多或止损盘出清后的反弹）；(3) 量能正常+波动正常说明没有明显恐慌抛售，下跌动能有限。综合判断：…",
        "derived_from": [
          "FIN-600519-2024-08-15",
          "OUT-600519-2024-08-15"
        ],
        "applicability_condition": "市场状态=下跌趋势_量能正常; 趋势=下跌趋势; 来源预测=涨",
        "created_at": "2024-08-15T15:30:00+08:00",
        "version_id": "MV-e9dc17aa34cd4bec"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-08-15",
        "observed_at": "2024-08-15T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-01-17_4736126699247637828",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比SUCC_1和SUCC_2两个成功案例与今日背景的相似度：**【相似度分析】**\n\n**与SUCC_1的差异**：\n- SUCC_1的5日涨跌幅为-0.09%（几乎持平），表明下跌动能衰竭；今日5日涨跌幅为-3.53%，已有明显下跌\n- SUCC_1量能状态为【正常】，今日为【放量异常】——这是关键差异，放量可能意味着抛压沉重或机构对倒\n\n**与SUCC_2的高度相似**：\n- 两者均处于【空头排列】（宏观/技术锚点一致）\n- 两者均为【震荡横盘】走势\n- SUCC_2也是下跌预测且实际成功\n\n**【核心矛盾】**：\n今日放量异常是最大不确定性。在SUCC_1中明确指出\"量能正常，非缩量诱多格局\"是支持看多的重要依据；而今日【放量异常】打破了这一逻辑支撑…",
        "derived_from": [
          "FIN-600519-2024-01-17",
          "OUT-600519-2024-01-17"
        ],
        "applicability_condition": "市场状态=震荡横盘_放量异常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-01-17T15:30:00+08:00",
        "version_id": "MV-6efb536ef1ed6a3b"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-01-17",
        "observed_at": "2024-01-17T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-01-08_3742419553348374178",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:基于正反辩证法进行对比分析：\n\n**支持跌的论点**：\n1. 空头排列 - 这是明确的技术看空信号，通常预示后续下跌概率较大\n2. 震荡横盘 - 横盘后向下选择方向的概率在空头排列背景下更高\n3. 5日涨跌幅为0% - 显示市场在该位置犹豫，可能在积蓄下跌动能\n\n**不支持跌的论点**：\n1. 量能正常 - 没有出现下跌所需的放量确认信号\n2. 波动状态正常 - 没有恐慌性波动支撑大幅下跌预判\n3. **关键风险**：无任何成功案例（SUCC）支撑该判断，逻辑成立的基础薄弱\n\n**辩证结论**：\n虽然技术面呈现空头排列，但三大关键问题导致初步直觉可靠性不足：①无成功案例验证空头排列在当前环境下的有效性；②量能未配合；③无…",
        "derived_from": [
          "FIN-600519-2024-01-08",
          "OUT-600519-2024-01-08"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-01-08T15:30:00+08:00",
        "version_id": "MV-87e6f3b0cc1e6ad0"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-01-08",
        "observed_at": "2024-01-08T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-06-04_6740374571127830668",
        "content": "[复盘] 预测:跌 | 实际:涨 | 理由:今日环境与SUCC_1（2024-01-08）高度吻合：(1)宏观/技术锚点均为【空头排列】——这是核心判断依据；(2)趋势状态均为【下跌趋势】；(3)5日涨跌幅均接近零轴（SUCC_1为0%，今日为-0.62%），显示下跌动能衰竭但尚未反转。关键差异在于：FAIL_1（2024-04-22）虽也出现空头排列+震荡横盘，但事后证明是误判——其本质是横盘后的方向选择陷阱。然而，对比FAIL_1与今日，FAIL_1的5日跌幅未明确提及，而今日-0.62%的微幅下跌更接近SUCC_2的-0.09%（几乎持平零轴），表明当前市场与成功案例的量价特征更一致。FAIL_2的失败本质是趋势判断错误（误以为下跌趋势，实为上涨趋势中的回调），与今日明确的下…",
        "derived_from": [
          "FIN-600519-2024-06-04",
          "OUT-600519-2024-06-04"
        ],
        "applicability_condition": "市场状态=下跌趋势_量能正常; 趋势=下跌趋势; 来源预测=跌",
        "created_at": "2024-06-04T15:30:00+08:00",
        "version_id": "MV-45b2b69f8fd8088c"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-06-04",
        "observed_at": "2024-06-04T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-04-24_5716056444231656532",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:<think>\n让我仔细分析这个任务：\n\n当前环境：\n- 趋势状态: 上涨趋势\n- 波动状态: 正常波动\n- 量能状态: 量能正常\n- 宏观/技术锚点: 多头排列\n- 5日涨跌幅: 1.44%\n\n初步直觉：涨\n\n历史案例分析：\n- FAIL_1 (2024-04-17): 预测涨但实际跌，失败原因是\"当时【多头排列】看似有利环境，但与SUCC_2（空头排列）产生矛盾\"\n- FAIL_2 (2024-03-06): 预测涨但实际跌，失败原因明确指出\"今日宏观/技术锚点为【多头排列】，而SUCC_2为【空头排列】\"\n\n关键发现：\n1. 两个失败案例(FAIL_1和FAIL_2)都是在【多头排列】环境下预测涨但实际跌\n2. 成功案例SUCC_2是在【空头排列】环境下成功\n3. 当前环境正好也是【多头排列】\n\n这是一个非常危险…",
        "derived_from": [
          "FIN-600519-2024-04-24",
          "OUT-600519-2024-04-24"
        ],
        "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=涨",
        "created_at": "2024-04-24T15:30:00+08:00",
        "version_id": "MV-0df61da718c0b1e0"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-04-24",
        "observed_at": "2024-04-24T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-10-10_7032584342337263909",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【正反辩证对比分析】今日环境与历史案例的对比呈现复杂特征：\n\n**有利因素（支持涨）：**\n1. 趋势状态（上涨趋势）与SUCC_1一致，与FAIL_1/FAIL_2（未明确趋势）不同\n2. 量能正常与SUCC_1完全吻合\n3. 宏观/技术锚点（多头排列）虽然与SUCC_2（空头排列）相反，但历史上SUCC_2预测涨成功\n4. 今日5日涨跌幅6.36%已属明显上涨，延续趋势的概率存在\n\n**不利因素（警示风险）：**\n1. 波动状态为【高波动】，与SUCC_1（正常波动）完全相反——这是关键差异\n2. FAIL_1的失败教训明确指出：即使多头排列看似有利，若与成功案例锚点不一致则风险大\n3. 6.36%的5日涨幅已属高位，高波动环境下积累的利润可能引发兑现压力\n\n…",
        "derived_from": [
          "FIN-600519-2024-10-10",
          "OUT-600519-2024-10-10"
        ],
        "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=涨",
        "created_at": "2024-10-10T15:30:00+08:00",
        "version_id": "MV-871c7b91e1510fd0"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-10-10",
        "observed_at": "2024-10-10T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true
      }
    }
  ],
  "budget": {
    "max_memories": 4,
    "max_memory_tokens": 2048
  }
}
