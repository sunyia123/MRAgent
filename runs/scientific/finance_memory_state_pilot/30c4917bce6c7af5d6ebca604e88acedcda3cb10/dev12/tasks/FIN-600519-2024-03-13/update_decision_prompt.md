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
    "visible_information_ids": [
      "INFO-b54eb7150875",
      "INFO-74b3c0e9cdce",
      "INFO-94c08eb4d3cf",
      "INFO-be2d362868c4",
      "INFO-4306592ba7c5",
      "INFO-9e9d55360780",
      "INFO-ac62ebcabbe4"
    ],
    "visible_information": [
      {
        "information_id": "INFO-b54eb7150875",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "03-12白酒公司回购增持、贵州茅台股价上涨；03-11贵州茅台分红总额超融资总额、王莉入选榜单；03-12水晶剑价格倒挂加剧。",
        "insight": "茅台股东回报持续优化，分红总额超越融资总额体现长期价值；公司回购增持释放估值底部信号；水晶剑价格倒挂反映渠道库存压力，对五粮液短期业绩形成压制。茅台自身经营稳健，但子品牌存在价格秩序问题。"
      },
      {
        "information_id": "INFO-74b3c0e9cdce",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "03-11/12白酒板块集体上涨、白酒股逆势拉升；03-11/12食品饮料指数/行业上涨；03-11/12消费ETF大涨吸金；03-10光瓶酒市场规模增长。",
        "insight": "白酒板块呈明显超跌反弹特征，在指数整体修复中领涨。消费ETF大幅吸金显示机构资金逆势布局。政策催化（两会促消费）+估值修复需求驱动短期行情，但光瓶酒结构性增长与高端白酒景气度背离，需区分。"
      },
      {
        "information_id": "INFO-94c08eb4d3cf",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "03-11 CPI正增长；03-10两会释放促消费信号；03-10政府部署扩需求促消费；03-11消费促进经济增长；03-10乘用车市场零售低迷。",
        "insight": "CPI转正确认消费端通胀压力缓解，为政策发力提供空间。两会政策定调积极，扩需求、促消费成核心议题，指向消费板块基本面中长期向好。但乘用车零售低迷反映可选消费仍承压，白酒作为高端可选品需观察真实需求回暖节奏。"
      },
      {
        "information_id": "INFO-be2d362868c4",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "03-10政府部署扩需求促消费。",
        "insight": "两会期间政策部署属于超前信号，指向Q2可能出台消费刺激配套政策（如消费券、以旧换新补贴等），对食品饮料、白酒等消费品需求有潜在拉动作用，属于前瞻性宏观利好。"
      },
      {
        "information_id": "INFO-4306592ba7c5",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "03-12北向资金加仓食品饮料、外资净买入贵州茅台；03-10/11北向资金净卖出/减持贵州茅台；03-12食品饮料净流出及融资余额减少；03-11外资净买入板块。",
        "insight": "资金面呈现分歧格局：外资日内虽有净买入茅台，但北向资金整体在03-10/11净卖出茅台；同时国内融资余额减少、主力净流出，显示短期获利了结压力。综合看多空对冲，短期资金面偏中性。"
      },
      {
        "information_id": "INFO-9e9d55360780",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "03-10投研人士看好投资机会；03-11 ETF涨幅扩大。",
        "insight": "机构研报前瞻性看好消费板块，叠加ETF规模持续扩大，反映专业投资者认为当前位置具备配置价值，对股价有正向预期引导作用。但研报不构成实质利好，属于情绪催化。"
      },
      {
        "information_id": "INFO-ac62ebcabbe4",
        "topic": "噪音",
        "temporal_type": "滞后",
        "summary": "03-11天府新区酒类活动、颜涛政策建议、刘永好畜牧业建议、茅台高管薪酬披露、国资委市值管理考核、基金发行收官、直播电商促进实体经济、黄金ETF涨幅领先、新闻未提茅台等13条。",
        "insight": "均为低信息量事件：地方活动、政策建议属于信息传达而非实质利好/利空；薪酬披露、考核政策为中性事件；基金发行收官属于程序性公告；黄金ETF走强与白酒无直接关联；新闻未提茅台无实质意义。"
      }
    ]
  },
  "used_memories": [
    {
      "memory_id": "reflection_2024-01-17_4736126699247637828",
      "created_at": "2024-01-17T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_放量异常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比SUCC_1和SUCC_2两个成功案例与今日背景的相似度：**【相似度分析】**\n\n**与SUCC_1的差异**：\n- SUCC_1的5日涨跌幅为-0.09%（几乎持平），表明下跌动能衰竭；今日5日涨跌幅为-3.53%，已有明显下跌\n- SUCC_1量能状态为【正常】，今日为【放量异常】——这是关键差异，放量可能意味着抛压沉重或机构对倒\n\n**与SUCC_2的高度相似**：\n- 两者均处于【空头排列】（宏观/技术锚点一致）\n- 两者均为【震荡横盘】走势\n- SUCC_2也是下跌预测且实际成功\n\n**【核心矛盾】**：\n今日放量异常是最大不确定性。在SUCC_1中明确指出\"量能正常，非缩量诱多格局\"是支持看多的重要依据；而今日【放量异常】打破了这一逻辑支撑。放量在空头排列背景下通常解读为：空方动能充沛、抛压未衰竭，而非底部吸筹。\n\n**【结论】**：虽然量能异常增加风险，但空头排列+震荡横盘+放量（加速赶底概率高于反弹）的组合仍支持下跌判断。置信度应下调至55%（低于60%），以反映正反证据的部分冲突。",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-01-17",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-01-17T15:30:00+08:00"
      },
      "fixed_tokens": 421
    }
  ],
  "task_prediction": {
    "prediction": "涨",
    "rationale": "综合当前可见信息，白酒板块整体呈超跌反弹态势，政策面（两会促消费）与资金面（外资净买入茅台）形成共振，且技术面呈多头排列，5日涨幅为正，短期动能偏多。尽管存在资金分歧和子品牌价格倒挂等扰动，但整体利好因素占优，预计当日收盘上涨。"
  },
  "outcome_observation": {
    "outcome_id": "OUT-600519-2024-03-13",
    "task_id": "FIN-600519-2024-03-13",
    "observed_at": "2024-03-13T15:30:00+08:00",
    "matured": true,
    "outcome_label": "跌",
    "task_score": {
      "reference_prediction": "跌",
      "correct": true,
      "pct_change": -0.9092802467913663
    },
    "source_ref": "贵州茅台_rolling_log_v7.xlsx#row=6"
  },
  "state_assessment": {
    "task_id": "FIN-600519-2024-03-13",
    "assessments": [
      {
        "memory_id": "reflection_2024-01-08_3742419553348374178",
        "status": "condition_mismatch",
        "confidence": 0.6,
        "evidence_refs": [
          "market_state.volume",
          "market_state.technical_anchor",
          "reflection_2024-01-08_3742419553348374178.applicability_condition"
        ],
        "rationale": "记忆条件为量能正常、空头排列，当前为放量异常、多头排列，市场状态不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-16_7502515926522000817",
        "status": "condition_mismatch",
        "confidence": 0.6,
        "evidence_refs": [
          "market_state.volume",
          "market_state.technical_anchor",
          "reflection_2024-01-16_7502515926522000817.applicability_condition"
        ],
        "rationale": "记忆条件为量能正常、空头排列，当前为放量异常、多头排列，市场状态不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-17_4736126699247637828",
        "status": "effective",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.volume",
          "market_state.trend",
          "reflection_2024-01-17_4736126699247637828.historical_outcome"
        ],
        "rationale": "记忆条件为震荡横盘、放量异常，与当前市场状态匹配，且历史结果成熟支持。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-03-06_2756138722399187841",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.volume",
          "market_state.technical_anchor",
          "reflection_2024-03-06_2756138722399187841.applicability_condition"
        ],
        "rationale": "记忆条件为量能正常、多头排列，当前为放量异常、多头排列，量能状态不匹配。",
        "assessment_version": "finance-state-selector-v1"
      }
    ],
    "selected_memory_ids": [
      "reflection_2024-01-17_4736126699247637828"
    ],
    "set_sufficiency": "sufficient",
    "missing_information": []
  }
}
