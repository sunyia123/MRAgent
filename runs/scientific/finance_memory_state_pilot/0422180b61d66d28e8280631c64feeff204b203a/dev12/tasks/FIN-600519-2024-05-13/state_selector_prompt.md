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
    "visible_information": [
      {
        "information_id": "INFO-455b9e800847",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "5月9日，主力资金净卖出贵州茅台，食品饮料行业整体遭遇主力撤离"
      },
      {
        "information_id": "INFO-b8e14261de1e",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "2024年5月8日至13日期间，北向资金连续多个交易日净买入贵州茅台，累计买入规模显著"
      },
      {
        "information_id": "INFO-e79ec9e7cb0b",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "张德芹主持召开经销商座谈会，强化厂商关系，强调反腐与合作"
      },
      {
        "information_id": "INFO-f553afba42b6",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "五粮液、洋河股份发布财报；贵州茅台实现业绩增长"
      },
      {
        "information_id": "INFO-1ec4a0012ca9",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "行业迎来估值修复，食品饮料行业获融资净买入"
      },
      {
        "information_id": "INFO-27409b985fbb",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "5月13日融资客增持食品饮料行业；5月8日融资净买入行业"
      },
      {
        "information_id": "INFO-927f7c209a1e",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台股价5月9日下跌，5月8日再度调整下跌"
      },
      {
        "information_id": "INFO-d75b865826e2",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "港交所调整北向资金披露规则；资金加仓A股"
      }
    ]
  },
  "candidate_memories": [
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
    },
    {
      "memory": {
        "memory_id": "reflection_2024-03-13_635726521797968249",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:**正反辩证分析：**\n\n[支持涨的逻辑]\n1. 5日涨跌幅为+2.51%，显示近期有正向动能\n2. 今日环境与FAIL_1的量能、波动、趋势特征高度吻合（震荡横盘+量能正常+波动正常），这些特征也匹配成功案例\n\n[反方关键风险]\n1. **锚点矛盾是致命隐患**：FAIL_1明确复盘教训——'量能正常、波动正常与SUCC_1一致'，但因锚点矛盾（多头排列 vs 空头排列）导致误判。今日宏观锚点同样为【多头排列】\n2. **时间就近原则**：FAIL_1发生在2024-03-06，距今仅7天，市场环境记忆最深刻，应优先采信\n3. **历史重演风险**：FAIL_1在类似环境（震荡横盘+量能正常）下预测涨但实际跌，今日高度相似\n\n[最终判断]\n虽然今…",
        "derived_from": [
          "FIN-600519-2024-03-13",
          "OUT-600519-2024-03-13"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-03-13T15:30:00+08:00",
        "version_id": "MV-71f98b482ad3b30e"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-03-13",
        "observed_at": "2024-03-13T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-04-17_4673355664552629448",
        "content": "[复盘] 预测:涨 | 实际:跌 | 理由:【正反辩证分析】\n\n**一、失败教训深度剖析：**\nFAIL_1（2024-03-06）预测涨但实际跌，其核心教训是：当时【多头排列】看似有利环境，但与SUCC_2（空头排列）产生矛盾，最终失败。这说明即使环境指标表面向好，若与成功案例的锚点特征不一致，预测可信度大打折扣。\n\n**二、当前环境与失败案例对比：**\n- 当前宏观/技术锚点：【空头排列】\n- FAIL_1当时锚点：【多头排列】\n- 相似度：★☆☆☆☆（关键矛盾点不同）\n\n**三、当前环境与成功案例对比：**\n- 当前空头排列 → 与SUCC_2锚点特征一致\n- 震荡横盘+低波动+量能正常 → 与成功案例背景吻合\n- 5日涨跌幅1.04% → 处于正常波动范围，非极端行情\n\n**四、辩证结论：…",
        "derived_from": [
          "FIN-600519-2024-04-17",
          "OUT-600519-2024-04-17"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=涨",
        "created_at": "2024-04-17T15:30:00+08:00",
        "version_id": "MV-34bb03ab0f811524"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-04-17",
        "observed_at": "2024-04-17T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "涨",
        "reference_correct": false
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-04-25_704950242226685425",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正反辩证核心矛盾】今日环境呈现高度警示信号：(1)量能状态为【缩量阴跌】——这与SUCC_1的'量能正常'形成本质差异，而与FAIL_2的失败教训高度吻合（缩量环境下的上涨预测往往失败）；(2)波动状态为【低波动】——与SUCC_1的'正常波动'不符，横盘低波动+缩量阴跌是典型的诱多陷阱特征；(3)趋势状态为【震荡横盘】——而非SUCC_1的'上涨趋势'。关键矛盾：虽然宏观锚点同为'多头排列'，但SUCC_1成功时是【上涨趋势+量能正常+正常波动】的共振环境，而今日是【横盘+缩量+低波动】的空头蓄力环境。根据FAIL_2的教训，当环境指标与成功案例的核心条件（量能正常）不符时，多头排列不能作为决定性依据…",
        "derived_from": [
          "FIN-600519-2024-04-25",
          "OUT-600519-2024-04-25"
        ],
        "applicability_condition": "市场状态=震荡横盘_缩量阴跌; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-04-25T15:30:00+08:00",
        "version_id": "MV-d702d42005c0035a"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-04-25",
        "observed_at": "2024-04-25T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-04-22_2216353719530194033",
        "content": "[复盘] 预测:跌 | 实际:涨 | 理由:【正方（支持SUCC逻辑）】今日环境与SUCC_1（2024-01-08）高度吻合：(1)宏观/技术锚点均为【空头排列】——这是最核心的判断依据，空头排列下做空胜率显著高于做多；(2)趋势状态均为【震荡横盘】——横盘后向下选择方向的概率在空头排列中更大；(3)量能状态均为【量能正常】——排除诱多陷阱。【反方（支持FAIL逻辑）】FAIL_1和FAIL_2虽然都预测失败，但关键区别在于其宏观锚点均为【多头排列】——这与当前【空头排列】环境截然相反。历史证明，宏观锚点的方向性是判断胜败的核心变量：空头排列+震荡横盘=SUCC_1成功模式；多头排列=FAIL_1/FAIL_2失败模式。因此，当前环境更贴近SUCC_1的成功逻辑，初步直觉【跌…",
        "derived_from": [
          "FIN-600519-2024-04-22",
          "OUT-600519-2024-04-22"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-04-22T15:30:00+08:00",
        "version_id": "MV-f1c7183200203af9"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-04-22",
        "observed_at": "2024-04-22T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-04-02_1182856768940555462",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【对比分析】当前环境与 FAIL_1 (2024-03-06) 存在极高的相似性：(1)量能状态相同——都是'量能正常'；(2)5日涨跌幅相近——当前0.25% vs FAIL_1约-0.05%，都接近零轴；(3)宏观/技术锚点相同——都是【多头排列】。最关键的是，FAIL_1就是在'量能正常+波动正常+多头排列+5日涨跌幅接近零'的组合下预测涨，但实际却跌了。FAIL_1的复盘结论明确指出：当时环境与成功案例吻合，但因宏观锚点矛盾（多头排列 vs 空头排列）导致判断失误。而当前环境的宏观锚点同样是【多头排列】，与FAIL_1完全一致。虽然当前趋势是上涨趋势，但鉴于：①无成功案例支撑；②失败案例背景高度相似；③FAIL_1明确警示过类似…",
        "derived_from": [
          "FIN-600519-2024-04-02",
          "OUT-600519-2024-04-02"
        ],
        "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=跌",
        "created_at": "2024-04-02T15:30:00+08:00",
        "version_id": "MV-f6d330013c1473b4"
      },
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-04-02",
        "observed_at": "2024-04-02T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    }
  ],
  "budget": {
    "max_memories": 4,
    "max_memory_tokens": 2048
  }
}
