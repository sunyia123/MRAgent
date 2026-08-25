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
    "task_id": "FIN-601600-2024-07-26",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-07-26T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-07-25",
      "trend": "下跌趋势",
      "volatility": "高波动",
      "volume": "量能正常",
      "technical_anchor": "空头排列",
      "return_5d_pct": -8.0666
    },
    "visible_information_ids": [
      "INFO-8300a59c3efc",
      "INFO-b86f9d0ad851",
      "INFO-c138a82c6592",
      "INFO-250aa22d6f2f",
      "INFO-2ce13ad81afc",
      "INFO-be217af583e3",
      "INFO-351ed91febbe",
      "INFO-e948743f6137"
    ],
    "visible_information": [
      {
        "information_id": "INFO-8300a59c3efc",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "07-25贵金属和铜价暴跌，有色金属板块连续3天下跌(07-23-07-25)，中国铝业股价同步下跌",
        "insight": "大宗商品价格下跌直接压缩有色金属企业利润空间，短期内对板块形成戴维斯双杀效应。但高盛同日看涨金价，市场存在分歧。"
      },
      {
        "information_id": "INFO-b86f9d0ad851",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "07-23至07-25期间，有色金属板块持续出现资金净流出，包括ETF主力资金净流出和个股资金外流，累计超过10次重复报告",
        "insight": "短期资金持续撤离反映市场对该板块短期走势悲观，可能由贵金属铜价暴跌驱动。资金面与技术面形成负反馈循环，若无重大利好难以快速反转。"
      },
      {
        "information_id": "INFO-c138a82c6592",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "07-24五部门联合发布电解铝节能降碳专项行动计划，07-25发布降碳计划/节能降碳计划，国家发改委同步发布专项行动计划",
        "insight": "政策层面推动电解铝行业供给侧改革，中长期将提升行业集中度与龙头定价权。短期内部分高耗能产能可能面临技改压力。"
      },
      {
        "information_id": "INFO-250aa22d6f2f",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "07-24五部门推动电解铝行业数字化升级，生态环境部加快纳入铝冶炼行业至碳排放管控",
        "insight": "监管趋严将增加中小企业合规成本，行业头部化趋势加速。数字智能化改造短期增加资本开支，中长期降本增效。"
      },
      {
        "information_id": "INFO-2ce13ad81afc",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "07-23北向资金增持有色金属板块(2次重复)，与同期板块下跌形成背离",
        "insight": "北向资金逆势抄底可能反映外资对板块长期配置价值的判断，与国内资金短期悲观形成对比，需观察后续持续性。"
      },
      {
        "information_id": "INFO-be217af583e3",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "07-24国资委公布考核结果，中国铝业获评A级企业(07-24)",
        "insight": "A级评定提升企业融资便利性和市场信誉，短期对股价有正向催化，但属于确认性利好，冲击力有限。"
      },
      {
        "information_id": "INFO-351ed91febbe",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "07-25蜀道集团入主宏达股份，实控人变更",
        "insight": "国企入主通常带来资源整合预期和信用背书，但宏达股份基本面改善需观察资产注入进展，当前属于事件驱动型机会。"
      },
      {
        "information_id": "INFO-e948743f6137",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "07-24风电股逆市上涨，07-25创业板公司业绩预增",
        "insight": "新能源细分赛道独立于大盘走强，反映资金调仓迹象。创业板业绩预增若超预期可能带动成长风格回暖。"
      }
    ]
  },
  "used_memories": [
    {
      "memory_id": "reflection_2024-06-07_641018742717260774",
      "created_at": "2024-06-07T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【对比分析】今日环境（空头排列、震荡横盘、高波动、量能正常、5日跌幅-3.13%）与FAIL_1（2024-05-08，空头排列，预测涨→实际跌）高度相似。关键相似点：①同为空头排列宏观锚点；②5日均为负收益（FAIL_1未明确数值但描述为短期回调风险）；③高波动环境下出现短期反弹诱惑。SUCC_2（2024-05-29）虽同为空头排列，但距今已超过1个月，且其在空头排列下成功的原因是'逆势反弹策略'，依赖的是技术派做空信号过度后的修复，这种时机难以精确把握。FAIL_1的失败教训明确指出：'在空头排列中预测上涨是高风险行为，缩量诱多特征明显'。今日高波动状态（未在成功案例中出现）进一步增加了假突破风险。【核心判断】当前环境更像FAIL_1而非SUCC_x。初步直觉'涨'与失败教训直接冲突，必须自我否决。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-06-07",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-06-07T15:30:00+08:00"
      },
      "fixed_tokens": 339
    },
    {
      "memory_id": "reflection_2024-06-14_2353265536331580954",
      "created_at": "2024-06-14T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:涨 | 理由:<think>\n让我分析这个任务：\n\n1. **当前环境**：\n   - 趋势状态: 震荡横盘\n   - 波动状态: 高波动\n   - 量能状态: 量能正常\n   - 宏观/技术锚点: 空头排列\n   - 5日涨跌幅: -2.50%\n\n2. **初步直觉**：预测方向为\"跌\"\n\n3. **历史成功案例分析**：\n   - SUCC_1 (2024-06-07): 预测跌 -> 实际跌\n     - 背景：空头排列、震荡横盘、高波动、量能正常、5日跌幅-3.13%\n     - 与今日相似度极高（空头排列、震荡横盘、高波动、量能正常）\n   \n   - SUCC_2 (2024-01-08): 预测跌 -> 实际跌\n     - 背景：空头排列环境\n     - 支持因素：空头排列吻合\n\n4. **失败案例**：暂无显著的同类误判案例\n\n5. **关键对比**：\n   - SUCC_1 的背景与今日高度相似：\n     - ✅ 空头排列（完全一致）\n     - ✅ 震荡横盘（完全一致）\n     - ✅ 高波动（完全一致）\n     - ✅ 量能正常（完全一致）\n     - 5日跌幅接近（-3.13% vs -2.50%）\n   \n   - 今日市场特征明确指向下跌趋势\n   - 历史案例高度吻合，验证了初步判断\n   - 置信度显著提升，达到80%\n</think>\n\n```json\n{\n    \"dialectical_analysis\": \"【正反辩证分析】\\n\\n支持\"跌\"的强力证据：\\n1. SUCC_1（2024-06-07）与今日背景高度吻合：\\n   - 相同：空头排列 + 震荡横盘 + 高波动 + 量能正常\\n   - 接近：5日跌幅-3.13%（案例）vs -2.50%（今日）\\n   → 关键逻辑：在空头排列下，震荡横盘+高波动+正常量能构成\"抵抗式下跌\"结构，多空短暂平衡后最终选择向下突破。\\n\\n2. SUCC_2（2024-01-08）同样在空头排列环境下成功预测下跌，技术派做空逻辑成立。\\n\\n质疑\"跌\"的弱证据：\\n- 震荡横盘+正常量能本可解读为多空平衡，但历史案例证明此组合在空头排列下更可能是\"下跌中继\"而非\"底部反转\"。\\n\\n【失败案例排查】\\n- 暂无FAIL案例与今日背景相似，风险可控。\\n\\n【最终裁决】\\nSUCC_1的背景与今日几乎完全一致，且是近期案例（时效性强），自我否决理由不成立。维持\"跌\"的判断。\",\n    \"confidence\": 80,\n    \"final_prediction\": \"跌\"\n}\n```",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-06-14",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false,
        "observed_at": "2024-06-14T15:30:00+08:00"
      },
      "fixed_tokens": 809
    }
  ],
  "task_prediction": {
    "prediction": "跌",
    "rationale": "当前市场处于下跌趋势、高波动、空头排列，5日跌幅达-8.07%，技术面明确偏空。可见信息中，贵金属和铜价暴跌导致有色金属板块连续下跌，资金持续净流出，形成负反馈。虽有政策利好和北向资金增持等正面因素，但短期难以扭转下跌动能。历史记忆显示，在空头排列且高波动环境下，预测下跌的成功案例居多，而预测上涨的失败教训明确。综合技术面、资金面和历史经验，判断当日继续下跌。"
  },
  "outcome_observation": {
    "outcome_id": "OUT-601600-2024-07-26",
    "task_id": "FIN-601600-2024-07-26",
    "observed_at": "2024-07-26T15:30:00+08:00",
    "matured": true,
    "outcome_label": "涨",
    "task_score": {
      "reference_prediction": "跌",
      "correct": false,
      "pct_change": 2.367688022284131
    },
    "source_ref": "中国铝业_rolling_log_v7.xlsx#row=20"
  },
  "state_assessment": {
    "task_id": "FIN-601600-2024-07-26",
    "assessments": [
      {
        "memory_id": "reflection_2024-06-07_641018742717260774",
        "status": "effective",
        "confidence": 0.85,
        "evidence_refs": [
          "market_state.technical_anchor",
          "market_state.return_5d_pct",
          "INFO-8300a59c3efc"
        ],
        "rationale": "当前空头排列、高波动、5日跌幅-8.07%与记忆环境高度吻合，且历史结果验证预测跌成功，支持下跌方向。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-06-14_2353265536331580954",
        "status": "effective",
        "confidence": 0.8,
        "evidence_refs": [
          "market_state.technical_anchor",
          "market_state.volatility",
          "INFO-8300a59c3efc"
        ],
        "rationale": "空头排列、高波动、量能正常与当前一致，但历史结果预测跌失败（实际涨），提示高波动下下跌风险，需谨慎参考。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-07-12_6053883166118803132",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.technical_anchor",
          "market_state.volume",
          "INFO-8300a59c3efc"
        ],
        "rationale": "记忆环境为多头排列、放量异常，与当前空头排列、量能正常不符，且历史结果预测涨成功，但条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-05-08_4041824082676815685",
        "status": "condition_mismatch",
        "confidence": 0.65,
        "evidence_refs": [
          "market_state.technical_anchor",
          "market_state.return_5d_pct",
          "INFO-8300a59c3efc"
        ],
        "rationale": "记忆环境为多头排列、缩量阴跌，与当前空头排列、量能正常不符，且历史结果预测涨失败，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      }
    ],
    "selected_memory_ids": [
      "reflection_2024-06-07_641018742717260774",
      "reflection_2024-06-14_2353265536331580954"
    ],
    "set_sufficiency": "sufficient",
    "missing_information": []
  }
}
