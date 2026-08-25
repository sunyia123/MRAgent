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
    "task_id": "FIN-600519-2024-03-13",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-03-13T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-03-12",
      "trend": "震荡横盘",
      "volatility": "正常波动",
      "volume": "放量异常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 2.6539
    },
    "visible_information": [
      {
        "information_id": "INFO-b54eb7150875",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "03-12白酒公司回购增持、贵州茅台股价上涨；03-11贵州茅台分红总额超融资总额、王莉入选榜单；03-12水晶剑价格倒挂加剧。"
      },
      {
        "information_id": "INFO-74b3c0e9cdce",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "03-11/12白酒板块集体上涨、白酒股逆势拉升；03-11/12食品饮料指数/行业上涨；03-11/12消费ETF大涨吸金；03-10光瓶酒市场规模增长。"
      },
      {
        "information_id": "INFO-94c08eb4d3cf",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "03-11 CPI正增长；03-10两会释放促消费信号；03-10政府部署扩需求促消费；03-11消费促进经济增长；03-10乘用车市场零售低迷。"
      },
      {
        "information_id": "INFO-be2d362868c4",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "03-10政府部署扩需求促消费。"
      },
      {
        "information_id": "INFO-4306592ba7c5",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "03-12北向资金加仓食品饮料、外资净买入贵州茅台；03-10/11北向资金净卖出/减持贵州茅台；03-12食品饮料净流出及融资余额减少；03-11外资净买入板块。"
      },
      {
        "information_id": "INFO-9e9d55360780",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "03-10投研人士看好投资机会；03-11 ETF涨幅扩大。"
      },
      {
        "information_id": "INFO-ac62ebcabbe4",
        "topic": "噪音",
        "temporal_type": "滞后",
        "summary": "03-11天府新区酒类活动、颜涛政策建议、刘永好畜牧业建议、茅台高管薪酬披露、国资委市值管理考核、基金发行收官、直播电商促进实体经济、黄金ETF涨幅领先、新闻未提茅台等13条。"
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
