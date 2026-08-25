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
    "task_id": "FIN-601600-2024-09-13",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-09-13T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-09-12",
      "trend": "下跌趋势",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "空头排列",
      "return_5d_pct": -2.1459
    },
    "visible_information_ids": [
      "INFO-b0e5df0e0ca7",
      "INFO-46c893be22eb",
      "INFO-2e6d08a863ba",
      "INFO-70f34430e78d",
      "INFO-8b799ab89f08",
      "INFO-d146db2645b1",
      "INFO-688713f5f2a4",
      "INFO-dab13be28f55"
    ],
    "visible_information": [
      {
        "information_id": "INFO-b0e5df0e0ca7",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "特朗普重申关税政策",
        "insight": "外部贸易摩擦升级风险升温，若关税政策落地将对铝等出口依赖型品种形成直接冲击，间接影响国内电解铝供需平衡。"
      },
      {
        "information_id": "INFO-46c893be22eb",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "碳市场纳入/扩围电解铝行业、协会预计电解铝行业提前碳达峰、兴业证券看好电解铝行情",
        "insight": "碳市场覆盖电解铝正式落地，行业成本曲线重构在即。头部企业具备碳配额优势，中长期受益于供给侧约束趋严。券商首次公开看多增强市场信心。"
      },
      {
        "information_id": "INFO-2e6d08a863ba",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "PPI同比下降、红利板块下跌",
        "insight": "PPI连续负增长确认工业通缩格局，压制有色金属等周期性行业盈利预期。红利板块补跌往往是市场底信号之一，暗示悲观情绪接近尾声。"
      },
      {
        "information_id": "INFO-70f34430e78d",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "中国铝业预计氧化铝价格维持高位、中国铝业预测铝价高位运行",
        "insight": "行业龙头公开表态价格将维持高位，具备一定价格指引作用，但实际走势仍取决于供需边际。"
      },
      {
        "information_id": "INFO-8b799ab89f08",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "融资余额创4年新低、融资资金净买入/净流出、有色金属净流出/获资金净流入、中国铝业资金净流出",
        "insight": "多空交织：融资余额持续萎缩反映杠杆资金风险偏好降至冰点，但09-11出现融资客净买入，09-11-12有色金属板块资金流向频繁切换表明短线博弈激烈，不具趋势指向性。"
      },
      {
        "information_id": "INFO-d146db2645b1",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "安靠智电签署/签订合同、中标项目",
        "insight": "电力设备公司持续斩获订单，09-12-13密集披露合同签订，验证下游需求释放，对短期股价形成正向催化。"
      },
      {
        "information_id": "INFO-688713f5f2a4",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "有色金属价格回落、涨跌不一、板块上涨/拉升回暖",
        "insight": "价格短期波动无趋势性指示意义，需结合供需边际变化判断。当前价格回落与碳成本上升形成博弈，行业景气度仍待验证。"
      },
      {
        "information_id": "INFO-dab13be28f55",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "C919扩大商业运营、海亮股份提升铜箔订单效能、报告显示指数提升",
        "insight": "高端制造国产替代持续推进，铜箔、航材等细分赛道景气度边际改善，对相关上游金属材料需求形成长期支撑。"
      }
    ]
  },
  "used_memories": [
    {
      "memory_id": "reflection_2024-09-06_3595911188535953507",
      "created_at": "2024-09-06T15:30:00+08:00",
      "applicability_condition": "市场状态=下跌趋势_缩量阴跌; 趋势=下跌趋势; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【核心矛盾分析】当前环境与SUCC案例的相似点：(1)空头排列✓ (2)下跌趋势✓，技术面支持做空。但关键差异在于量能状态——当前为「缩量阴跌」，而FAIL_1/FAIL_2的复盘理由中提到「缩量诱多」可能是导致误判的核心因素。缩量阴跌在技术分析中具有双重含义：既可理解为卖压衰竭（见底信号），也可理解为多头不参与（惯性下跌）。从FAIL_1/FAIL_2的实际结果看，即使空头排列+下跌趋势，缩量环境下仍可能发生反转。【正方权重】SUCC案例全部发生在空头排列，技术派做空逻辑有效。【反方权重】FAIL案例的关键差异在于「量能细节」，当前缩量阴跌与失败案例更相似。【决策】鉴于最接近的失败案例(FAIL_1 2024-08-06)与当前背景高度吻合，且缩量环境增加了反转概率，应降低置信度并进行防御性决策。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-09-06",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-09-06T15:30:00+08:00"
      },
      "fixed_tokens": 335
    },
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
    }
  ],
  "task_prediction": {
    "prediction": "跌",
    "rationale": "当前市场处于下跌趋势、空头排列，技术面偏空。宏观方面特朗普重申关税政策带来贸易摩擦升级风险，压制出口依赖型铝需求；PPI同比下降确认工业通缩，压制有色金属盈利预期。行业层面虽有利好（碳市场纳入电解铝、券商看多、公司预测价格高位），但多为中长期或预期性因素，短期难以扭转技术弱势。资金面融资余额创4年新低，杠杆资金风险偏好极低，中国铝业资金净流出，缺乏增量资金支撑。历史记忆显示在空头排列和下跌趋势下，预测下跌的成功案例居多，且当前量能正常而非缩量，反转风险较低。综合判断当日方向为跌。"
  },
  "outcome_observation": {
    "outcome_id": "OUT-601600-2024-09-13",
    "task_id": "FIN-601600-2024-09-13",
    "observed_at": "2024-09-13T15:30:00+08:00",
    "matured": true,
    "outcome_label": "涨",
    "task_score": {
      "reference_prediction": "跌",
      "correct": false,
      "pct_change": 0.1461988304093609
    },
    "source_ref": "中国铝业_rolling_log_v7.xlsx#row=29"
  },
  "state_assessment": {
    "task_id": "FIN-601600-2024-09-13",
    "assessments": [
      {
        "memory_id": "reflection_2024-09-06_3595911188535953507",
        "status": "effective",
        "confidence": 0.85,
        "evidence_refs": [
          "INFO-8b799ab89f08",
          "INFO-688713f5f2a4",
          "market_state.return_5d_pct"
        ],
        "rationale": "当前下跌趋势、空头排列与记忆条件匹配，且9月6日预测跌成功，资金净流出与价格回落支持延续。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-06-07_641018742717260774",
        "status": "effective",
        "confidence": 0.7,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor",
          "INFO-688713f5f2a4"
        ],
        "rationale": "空头排列、下跌趋势与记忆条件一致，6月7日预测跌成功，但量能状态不同，置信度中等。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-17_1639958207187386258",
        "status": "condition_mismatch",
        "confidence": 0.3,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为震荡横盘，当前为下跌趋势，趋势状态不匹配，且5日跌幅更大，参考价值有限。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-16_4828899746964504446",
        "status": "condition_mismatch",
        "confidence": 0.3,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为震荡横盘，当前为下跌趋势，趋势不匹配，且5日跌幅差异大，不适用。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-05-08_4041824082676815685",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为上涨趋势、多头排列，当前为下跌趋势、空头排列，环境完全相反，不适用。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-07-12_6053883166118803132",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为震荡横盘、多头排列，当前为下跌趋势、空头排列，趋势与锚点均不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-06-14_2353265536331580954",
        "status": "condition_mismatch",
        "confidence": 0.3,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为震荡横盘，当前为下跌趋势，趋势不匹配，且该记忆预测失败，参考价值低。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-22_3090751369469101843",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为上涨趋势、多头排列，当前为下跌趋势、空头排列，环境相反，不适用。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-08_7900531323572241136",
        "status": "condition_mismatch",
        "confidence": 0.3,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为震荡横盘，当前为下跌趋势，趋势不匹配，且5日涨跌幅差异大，不适用。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-11_5616035655818008788",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为上涨趋势、多头排列，当前为下跌趋势、空头排列，环境相反，不适用。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-06-28_4082160741577564961",
        "status": "condition_mismatch",
        "confidence": 0.3,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为震荡横盘，当前为下跌趋势，趋势不匹配，且该记忆预测失败，参考价值低。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-02_3850292946405872382",
        "status": "condition_mismatch",
        "confidence": 0.2,
        "evidence_refs": [
          "market_state.trend",
          "market_state.technical_anchor"
        ],
        "rationale": "记忆条件为上涨趋势、多头排列，当前为下跌趋势、空头排列，环境相反，不适用。",
        "assessment_version": "finance-state-selector-v1"
      }
    ],
    "selected_memory_ids": [
      "reflection_2024-09-06_3595911188535953507",
      "reflection_2024-06-07_641018742717260774"
    ],
    "set_sufficiency": "sufficient",
    "missing_information": []
  }
}
