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
    "task_id": "FIN-600519-2024-10-15",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-10-15T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-10-14",
      "trend": "上涨趋势",
      "volatility": "高波动",
      "volume": "缩量",
      "technical_anchor": "多头排列",
      "return_5d_pct": -7.434
    },
    "visible_information": [
      {
        "information_id": "INFO-004be4c69863",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "财政部推出增量政策(10-13)；央行创设互换便利(10-10)"
      },
      {
        "information_id": "INFO-d1e7cc8af637",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "飞天茅台价格连续下跌(10-13/14)，但10-10曾上涨；茅台价差缩小(10-13)"
      },
      {
        "information_id": "INFO-1623bcc0bf11",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台主力资金净流入(10-10)、融资净卖出(10-11)；食品饮料行业融资余额增减分化(10-10/14)；融资减仓食品饮料(10-14)；融券余额创新低(10-14)"
      },
      {
        "information_id": "INFO-3475649e43e9",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台股价10-14多次下跌，10-10/11出现上涨；贵州茅台回购股份(10-10)"
      },
      {
        "information_id": "INFO-91728b85f383",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "美容护理跌幅最大(10-14)；建筑装饰涨幅最大(10-10)；ETF涨跌分化"
      },
      {
        "information_id": "INFO-fae40af9d009",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "茅台扩产新产能(10-14)；贵州珍酒增加产能(10-10)；行业探讨数智化应用"
      },
      {
        "information_id": "INFO-f890c5c5fec5",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "贵州茅台位列成交前三(10-10)；股东减持股份(10-13)；天风证券给予买入评级"
      },
      {
        "information_id": "INFO-cc6cf305f522",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "今世缘/国台/毛戈平发布新品或递交招股资料(10-13/14)"
      }
    ]
  },
  "candidate_memories": [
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
        "memory_id": "reflection_2024-04-03_4559315218613513144",
        "content": "[复盘] 预测:跌 | 实际:涨 | 理由:【正反辩证分析】\n\n1. **与FAIL_1（2024-03-06）的相似度极高**：\n   - 量能状态一致（量能正常）\n   - 波动状态一致（低波动）\n   - 宏观/技术锚点一致（多头排列）\n   - 趋势环境一致（上涨趋势）\n   → 今日环境与失败案例背景高度吻合，这是强烈警示信号。\n\n2. **初步直觉的致命缺陷**：\n   - FAIL_1的复盘教训明确指出：\"量能正常、波动正常\"看似利好，但最终仍下跌。\n   - 关键教训：在多头排列+量能正常的\"安全\"表象下，市场仍可反向运行。\n\n3. **成功案例缺失**：任务明确指出\"暂无高度相似的成功案例支撑\"，无法找到今天背景完全匹配的SUCC案例来对冲风险。\n\n4. **5日涨跌幅差异**：\n   - FAIL_1当日：接近零轴（-0.…",
        "derived_from": [
          "FIN-600519-2024-04-03",
          "OUT-600519-2024-04-03"
        ],
        "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=跌",
        "created_at": "2024-04-03T15:30:00+08:00",
        "version_id": "MV-d1d549ea5fd2c3a2"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-04-03",
        "observed_at": "2024-04-03T15:30:00+08:00",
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
        "memory_id": "reflection_2024-08-05_8244439383522853281",
        "content": "[复盘] 预测:跌 | 实际:涨 | 理由:【对比分析】SUCC_2(2024-07-10)与FAIL_2(2024-06-04)的背景高度相似：均为空头排列+下跌趋势+5日涨跌幅接近零轴，区别在于SUCC_2预测跌成功、FAIL_2预测跌失败。今日环境与这两个案例的相似度达85%（空头排列+下跌趋势），但存在一个关键差异：今日5日涨跌幅为+0.74%（已转正），而SUCC_2和FAIL_2当时均为负值（-0.62%至-3.64%）。这一细微差异意味着：当前可能处于下跌趋势中的技术性反弹阶段，反弹后可能恢复下跌，但也存在反弹延续的可能性。综合判断：虽然趋势方向指向跌，但不确定性较高，置信度应适度下调。",
        "derived_from": [
          "FIN-600519-2024-08-05",
          "OUT-600519-2024-08-05"
        ],
        "applicability_condition": "市场状态=下跌趋势_量能正常; 趋势=下跌趋势; 来源预测=跌",
        "created_at": "2024-08-05T15:30:00+08:00",
        "version_id": "MV-c5fc16e1d55796c8"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-08-05",
        "observed_at": "2024-08-05T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-03-06_2756138722399187841",
        "content": "[复盘] 预测:涨 | 实际:跌 | 理由:【对比分析】今日环境与两个成功案例高度吻合：(1)量能正常、波动正常与SUCC_1一致；(2)震荡横盘、5日涨跌幅接近零轴(-0.05% vs -0.09%)与两个案例一致。然而存在关键矛盾——今日宏观/技术锚点为【多头排列】，而SUCC_2为【空头排列】。这提示需谨慎。\n\n【矛盾评估】多头排列通常支持上涨，但当前5日涨跌几乎为零、量能正常却未放量突破，反映多头力量并未真正启动。横盘震荡+多头排列+微幅下跌(-0.05%)的组合，历史上更像是【上涨中继洗盘】，而非空头反转信号。\n\n【最终判断】尽管直觉预测下跌且有两个成功案例支撑，但多头排列是强支撑信号，预测下跌的置信度应降低。当前市场背景更接…",
        "derived_from": [
          "FIN-600519-2024-03-06",
          "OUT-600519-2024-03-06"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=涨",
        "created_at": "2024-03-06T15:30:00+08:00",
        "version_id": "MV-0a2cc0b2abdf9ee8"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-03-06",
        "observed_at": "2024-03-06T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "涨",
        "reference_correct": false
      }
    }
  ],
  "budget": {
    "max_memories": 4,
    "max_memory_tokens": 2048
  }
}
