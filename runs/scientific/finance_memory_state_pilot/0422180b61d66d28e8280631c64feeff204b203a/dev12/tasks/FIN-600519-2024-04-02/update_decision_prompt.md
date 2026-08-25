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
    "task_id": "FIN-600519-2024-04-02",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-04-02T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-04-01",
      "trend": "震荡横盘",
      "volatility": "低波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 1.7244
    },
    "visible_information_ids": [
      "INFO-0f397457ea66",
      "INFO-b1971b443af7",
      "INFO-929e64dbd166",
      "INFO-2fc99ad85b7d",
      "INFO-1eb879c28c4d",
      "INFO-25c3b24addc7",
      "INFO-68cd58297847",
      "INFO-a414bfcc364a"
    ],
    "visible_information": [
      {
        "information_id": "INFO-0f397457ea66",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台于03-31发布2023年度报告，同日珍酒李渡披露财报，04-01有公司发布高管变动和财报。",
        "insight": "年报发布是核心经营数据的正式披露，贵州茅台作为白酒龙头，其年报直接影响市场对其盈利能力、现金流、分红预期的判断。财报超预期则利好股价，不及预期则形成压力。同时高管变动可能影响公司治理预期。"
      },
      {
        "information_id": "INFO-b1971b443af7",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "北向资金（沪深港通）在03-31加仓食品饮料行业，04-01持续加仓贵州茅台，显示出外资对消费板块的配置偏好。",
        "insight": "北向资金持续净流入反映外资对贵州茅台及食品饮料板块的长期看好。作为'聪明钱'的持续买入，对短期股价形成支撑，同时传递积极信号。但需注意这是滞后数据，实际买入时点早于公布时间。"
      },
      {
        "information_id": "INFO-929e64dbd166",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "03-28和04-01食品饮料行业融资余额连续减少，03-28两融余额连续缩水，市场杠杆资金风险偏好下降。",
        "insight": "融资余额减少表明杠杆资金在减仓，对食品饮料板块短期形成负面压力，反映市场情绪谨慎。需警惕融资平仓风险，但同时也可能是市场出清的过程。"
      },
      {
        "information_id": "INFO-2fc99ad85b7d",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "03-28沪指失守3000点关口，股指涨跌不一，食品饮料板块和多个行业板块出现下跌，市场波动加剧。",
        "insight": "沪指失守3000点反映市场情绪脆弱，风险偏好下降。板块普跌显示系统性压力，食品饮料作为防御性板块相对抗跌，但在弱势市场中亦难独善其身。波动加剧增加投资难度。"
      },
      {
        "information_id": "INFO-1eb879c28c4d",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "04-01贵州茅台入选非遗保护基地名单，同时四特酒荣膺青酌奖，茅台冰淇淋营收增长。",
        "insight": "入选非遗名单提升品牌文化价值，强化稀缺性属性，有利于品牌溢价和长期估值逻辑。冰淇淋业务增长显示茅台在年轻化、产品多元化方面的探索成效，属于正面催化剂。"
      },
      {
        "information_id": "INFO-25c3b24addc7",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "03-28九部门联合发文支持餐饮业高质量发展，涉及政策扶持、消费券发放、优化营商环境等措施。",
        "insight": "政策端利好餐饮业复苏，间接带动食品饮料上游供应链需求。白酒消费场景（宴席、商务）有望受益，但政策落地效果需时间验证，属于中期利好。"
      },
      {
        "information_id": "INFO-68cd58297847",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "04-01上证综指ETF上涨、沪深300指数上涨，03-28中证A50指数上涨，ETF持续净流入。",
        "insight": "宽基指数上涨反映市场整体风险偏好回升，ETF净流入显示机构投资者通过被动投资方式加码A股。指数上涨对食品饮料板块形成联动效应，但属于β收益，非行业特异性的α机会。"
      },
      {
        "information_id": "INFO-a414bfcc364a",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "04-01上海红酒交易中心、贵州白酒交易所等平台出现茅台酒、飞天茅台挂牌转让交易。",
        "insight": "挂牌转让属于二级市场流通行为，可能反映持有者变现意愿增强。若转让量较大，对现货价格形成压力；但正常流通属于市场常态，需结合转让价格和规模综合判断。"
      }
    ]
  },
  "used_memories": [
    {
      "memory_id": "reflection_2024-01-08_3742419553348374178",
      "created_at": "2024-01-08T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:基于正反辩证法进行对比分析：\n\n**支持跌的论点**：\n1. 空头排列 - 这是明确的技术看空信号，通常预示后续下跌概率较大\n2. 震荡横盘 - 横盘后向下选择方向的概率在空头排列背景下更高\n3. 5日涨跌幅为0% - 显示市场在该位置犹豫，可能在积蓄下跌动能\n\n**不支持跌的论点**：\n1. 量能正常 - 没有出现下跌所需的放量确认信号\n2. 波动状态正常 - 没有恐慌性波动支撑大幅下跌预判\n3. **关键风险**：无任何成功案例（SUCC）支撑该判断，逻辑成立的基础薄弱\n\n**辩证结论**：\n虽然技术面呈现空头排列，但三大关键问题导致初步直觉可靠性不足：①无成功案例验证空头排列在当前环境下的有效性；②量能未配合；③无失败案例作为反向警示。按照'无案例支撑时降低置信度'的原则，且当前环境与任何已验证策略不匹配，必须将置信度降至60以下。最终决策：谨慎选择跌，但明确标注低置信度。",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-01-08",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-01-08T15:30:00+08:00"
      },
      "fixed_tokens": 379
    },
    {
      "memory_id": "reflection_2024-01-16_7502515926522000817",
      "created_at": "2024-01-16T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正方评估（支持初步直觉：涨）】(1) 5日涨跌幅仅-0.09%，几乎持平于零轴，表明下跌动能衰竭；(2) 量能正常，非缩量诱多格局，多方力量未被消耗；(3) 波动状态正常，排除暴跌前异常平静的陷阱。【反方评估（反对初步直觉：涨）】(1) 宏观/技术锚点为空头排列，这是明确的趋势性看空信号，与当前直觉方向直接冲突；(2) 趋势状态为震荡横盘，而非底部蓄势形态，上涨缺乏趋势依托；(3) 最关键：成功案例(SUCC)缺失，无法验证「震荡横盘+空头排列+微跌」之后上涨的逻辑可靠性。【辩证结论】空头排列构成的系统性风险权重远超微幅下跌带来的反弹预期。在没有成功案例支撑的情况下，自我否决初步直觉更为审慎。当前环境更倾向于「诱多失败后再下台阶」或「弱势反弹后继续探底」，而非直接反转上涨。",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-01-16",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-01-16T15:30:00+08:00"
      },
      "fixed_tokens": 349
    },
    {
      "memory_id": "reflection_2024-03-13_635726521797968249",
      "created_at": "2024-03-13T15:30:00+08:00",
      "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:**正反辩证分析：**\n\n[支持涨的逻辑]\n1. 5日涨跌幅为+2.51%，显示近期有正向动能\n2. 今日环境与FAIL_1的量能、波动、趋势特征高度吻合（震荡横盘+量能正常+波动正常），这些特征也匹配成功案例\n\n[反方关键风险]\n1. **锚点矛盾是致命隐患**：FAIL_1明确复盘教训——'量能正常、波动正常与SUCC_1一致'，但因锚点矛盾（多头排列 vs 空头排列）导致误判。今日宏观锚点同样为【多头排列】\n2. **时间就近原则**：FAIL_1发生在2024-03-06，距今仅7天，市场环境记忆最深刻，应优先采信\n3. **历史重演风险**：FAIL_1在类似环境（震荡横盘+量能正常）下预测涨但实际跌，今日高度相似\n\n[最终判断]\n虽然今日有+2.51%涨幅背景，但FAIL_1的核心教训就是'锚点矛盾导致失败'。当前多头排列+震荡横盘组合在历史上已证明是陷阱信号（FAIL_1）。谨慎起见，应**自我否决**初步直觉，改为中性偏谨慎。",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-03-13",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true,
        "observed_at": "2024-03-13T15:30:00+08:00"
      },
      "fixed_tokens": 389
    }
  ],
  "task_prediction": {
    "prediction": "跌",
    "rationale": "综合当前市场状态与可见信息，贵州茅台面临多空因素交织。技术面呈多头排列且5日涨幅为正，但市场整体处于震荡横盘、低波动状态，且沪指曾失守3000点，显示系统性压力。资金面上，北向资金持续加仓构成支撑，但融资余额连续减少反映杠杆资金风险偏好下降。经营层面，年报发布及品牌文化利好（非遗入选、冰淇淋增长）为正面催化，但挂牌转让可能暗示变现意愿。最终记忆集合中，三条复盘均指向在震荡横盘、量能正常环境下，即使技术面看似有利（如多头排列），实际结果仍为跌，且多次强调锚点矛盾或缺乏成功案例支撑时需谨慎。当前环境与记忆中的失败案例高度相似，故遵循历史教训，选择谨慎看跌。"
  },
  "outcome_observation": {
    "outcome_id": "OUT-600519-2024-04-02",
    "task_id": "FIN-600519-2024-04-02",
    "observed_at": "2024-04-02T15:30:00+08:00",
    "matured": true,
    "outcome_label": "跌",
    "task_score": {
      "reference_prediction": "跌",
      "correct": true,
      "pct_change": -0.3849710958523822
    },
    "source_ref": "贵州茅台_rolling_log_v7.xlsx#row=8"
  },
  "state_assessment": {
    "task_id": "FIN-600519-2024-04-02",
    "assessments": [
      {
        "memory_id": "reflection_2024-03-15_4685346538742197820",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "INFO-2fc99ad85b7d",
          "INFO-929e64dbd166",
          "INFO-68cd58297847"
        ],
        "rationale": "市场状态同为震荡横盘、量能正常，但当前可见信息显示杠杆资金减少、沪指失守，与记忆中的多头排列矛盾，且该记忆预测失败，不适用。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-08_3742419553348374178",
        "status": "effective",
        "confidence": 0.8,
        "evidence_refs": [
          "INFO-2fc99ad85b7d",
          "INFO-929e64dbd166"
        ],
        "rationale": "市场状态匹配（震荡横盘、量能正常），且历史结果成功预测下跌，当前可见信息中杠杆资金减少、沪指失守支持下跌方向。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-16_7502515926522000817",
        "status": "effective",
        "confidence": 0.75,
        "evidence_refs": [
          "INFO-2fc99ad85b7d",
          "INFO-929e64dbd166"
        ],
        "rationale": "市场状态匹配，历史成功预测下跌，当前信息中融资余额减少和沪指下跌与记忆中的空头排列逻辑一致。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-01-17_4736126699247637828",
        "status": "condition_mismatch",
        "confidence": 0.6,
        "evidence_refs": [
          "INFO-929e64dbd166"
        ],
        "rationale": "记忆条件为放量异常，当前市场状态为量能正常，条件不匹配，且当前信息无放量证据。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-03-13_635726521797968249",
        "status": "effective",
        "confidence": 0.85,
        "evidence_refs": [
          "INFO-2fc99ad85b7d",
          "INFO-929e64dbd166"
        ],
        "rationale": "市场状态匹配，历史成功预测下跌，且记忆强调锚点矛盾风险，当前多头排列与震荡横盘矛盾，支持下跌。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-03-06_2756138722399187841",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "INFO-2fc99ad85b7d"
        ],
        "rationale": "该记忆预测失败，且当前市场状态虽匹配但信息显示杠杆资金减少，与记忆中的多头排列支撑上涨逻辑不符。",
        "assessment_version": "finance-state-selector-v1"
      }
    ],
    "selected_memory_ids": [
      "reflection_2024-01-08_3742419553348374178",
      "reflection_2024-01-16_7502515926522000817",
      "reflection_2024-03-13_635726521797968249"
    ],
    "set_sufficiency": "sufficient",
    "missing_information": []
  }
}
