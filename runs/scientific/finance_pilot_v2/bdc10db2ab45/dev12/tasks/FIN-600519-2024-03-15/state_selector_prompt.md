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
    "task_id": "FIN-600519-2024-03-15",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-03-15T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-03-14",
      "trend": "震荡横盘",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 1.7658
    },
    "visible_information": [
      {
        "information_id": "INFO-fd09f1401415",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "03-12白酒板块逆势拉升，白酒股集体上涨，食品饮料指数上涨，主要消费ETF大涨，贵州茅台等龙头股股价上涨。",
        "insight": "白酒板块逆势上涨且有公司发布回购增持公告，显示产业资本对板块估值认可。回购增持释放积极信号，有望提振市场信心，对股价形成正面支撑。不过需关注上涨持续性，若无基本面配合可能昙花一现。"
      },
      {
        "information_id": "INFO-99e983301f32",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "03-12至03-14期间，北向资金对贵州茅台的操作出现明显分歧：12日外资净买入贵州茅台，13日持续加仓净买入，但14日转为净卖出。",
        "insight": "北向资金短期转向净卖出，反映外资对贵州茅台短期走势存在分歧。虽然此前连续净买入显示中期布局意图，但14日的净卖出可能加剧市场短线恐慌情绪，对股价形成短期压力。不过考虑到净卖出规模有限，且此前持续净买入形成支撑，预计冲击可控。"
      },
      {
        "information_id": "INFO-6e8686c61111",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "03-12至03-14期间，食品饮料行业连续出现净流出，融资余额持续减少。其中03-13和03-14食品饮料净流出，融资余额下降。",
        "insight": "行业层面资金持续净流出且融资余额减少，显示机构资金对食品饮料板块短期信心不足。这可能与消费复苏不及预期、行业估值偏高有关。资金持续撤离将对板块整体估值形成压制，尤其是缺乏业绩支撑的个股。"
      },
      {
        "information_id": "INFO-5936a552f0c7",
        "topic": "噪音",
        "temporal_type": "滞后",
        "summary": "03-14媒体曝光假酒事件，主播销售贴牌酒。",
        "insight": "假酒和贴牌酒事件反映白酒行业渠道乱象，可能短期影响消费者购买信心。但由于曝光主体分散、规模有限，对整体板块冲击较小，更多体现为个股或品牌层面的负面影响。"
      },
      {
        "information_id": "INFO-247bcb757d22",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "03-13专家分析消费趋势；基金经理推荐布局核心资产；机构给予评级。",
        "insight": "专家分析和基金经理推荐包含对消费趋势的前瞻判断，反映机构对核心资产的中长期配置信心。机构评级调整作为重要参考依据，可能影响后续资金流向。这些事件虽描述过去，但包含对未来走势的预判，属于超前信号。"
      },
      {
        "information_id": "INFO-788b0b820540",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "03-14国资委推动动能转换、部署深化改革；03-13A股指数涨跌互现，红利资产受资金青睐；03-12指数上涨。",
        "insight": "国资改革持续推进，政策面向好但属于长期利好，短期对股价直接影响有限。A股指数表现平淡，红利资产受青睐反映市场风险偏好谨慎。整体宏观环境对白酒板块中性偏正面。"
      },
      {
        "information_id": "INFO-577d95535503",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "03-14泸州老窖举行营销会议；03-12水晶剑价格倒挂加剧。",
        "insight": "泸州老窖营销会议具体内容尚不明确，若为积极信号或有正面影响；但水晶剑价格倒挂反映次高端白酒动销压力，行业竞争加剧。对泸州老窖短期估值形成负面影响，但影响有限。"
      },
      {
        "information_id": "INFO-be9ac4bfd812",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "03-14五粮液打假电商平台；媒体曝光假酒事件；赤水河酒重新上架产品。",
        "insight": "五粮液打假属于企业常规品牌保护行为，对经营实质影响有限。假酒曝光可能短期影响消费者信心，但有利于行业长期健康发展。赤水河酒重新上架属正常经营调整，影响中性。"
      }
    ]
  },
  "candidate_memories": [
    {
      "rank": 1,
      "memory_id": "reflection_2024-01-08_3742419553348374178",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:基于正反辩证法进行对比分析：\n\n**支持跌的论点**：\n1. 空头排列 - 这是明确的技术看空信号，通常预示后续下跌概率较大\n2. 震荡横盘 - 横盘后向下选择方向的概率在空头排列背景下更高\n3. 5日涨跌幅为0% - 显示市场在该位置犹豫，可能在积蓄下跌动能\n\n**不支持跌的论点**：\n1. 量能正常 - 没有出现下跌所需的放量确认信号\n2. 波动状态正常 - 没有恐慌性波动支撑大幅下跌预判\n3. **关键风险**：无任何成功案例（SUCC）支撑该判断，逻辑成立的基础薄弱\n\n**辩证结论**：\n虽然技术面呈现空头排列，但三大关键问题导致初步直觉可靠性不足：①无成功案例验证空头排列在当前环境下的有效性；②量能未配合；③无…",
      "created_at": "2024-01-08T15:30:00+08:00",
      "state_facts": {
        "memory_id": "reflection_2024-01-08_3742419553348374178",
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
      "rank": 2,
      "memory_id": "reflection_2024-01-16_7502515926522000817",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正方评估（支持初步直觉：涨）】(1) 5日涨跌幅仅-0.09%，几乎持平于零轴，表明下跌动能衰竭；(2) 量能正常，非缩量诱多格局，多方力量未被消耗；(3) 波动状态正常，排除暴跌前异常平静的陷阱。【反方评估（反对初步直觉：涨）】(1) 宏观/技术锚点为空头排列，这是明确的趋势性看空信号，与当前直觉方向直接冲突；(2) 趋势状态为震荡横盘，而非底部蓄势形态，上涨缺乏趋势依托；(3) 最关键：成功案例(SUCC)缺失，无法验证「震荡横盘+空头排列+微跌」之后上涨的逻辑可靠性。【辩证结论】空头排列构成的系统性风险权重远超微幅下跌带来的反弹预期。在没有成功案例支撑的情况下，自我否决…",
      "created_at": "2024-01-16T15:30:00+08:00",
      "state_facts": {
        "memory_id": "reflection_2024-01-16_7502515926522000817",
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
      "rank": 3,
      "memory_id": "reflection_2024-01-17_4736126699247637828",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比SUCC_1和SUCC_2两个成功案例与今日背景的相似度：**【相似度分析】**\n\n**与SUCC_1的差异**：\n- SUCC_1的5日涨跌幅为-0.09%（几乎持平），表明下跌动能衰竭；今日5日涨跌幅为-3.53%，已有明显下跌\n- SUCC_1量能状态为【正常】，今日为【放量异常】——这是关键差异，放量可能意味着抛压沉重或机构对倒\n\n**与SUCC_2的高度相似**：\n- 两者均处于【空头排列】（宏观/技术锚点一致）\n- 两者均为【震荡横盘】走势\n- SUCC_2也是下跌预测且实际成功\n\n**【核心矛盾】**：\n今日放量异常是最大不确定性。在SUCC_1中明确指出\"量能正常，非缩量诱多格局\"是支持看多的重要依据；而今日【放量异常】打破了这一逻辑支撑…",
      "created_at": "2024-01-17T15:30:00+08:00",
      "state_facts": {
        "memory_id": "reflection_2024-01-17_4736126699247637828",
        "applicability_status": "condition_mismatch",
        "structured_condition_match": "mismatch",
        "structured_applicability": {
          "market_regime": "震荡横盘_放量异常",
          "trend": "震荡横盘",
          "volume": "放量异常"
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
            "expected": "放量异常",
            "actual": "量能正常",
            "match": false
          }
        ],
        "content_environment_attributes": {
          "trend": [
            "震荡横盘"
          ],
          "volume": [
            "量能正常",
            "放量异常"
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
      "rank": 4,
      "memory_id": "reflection_2024-03-13_635726521797968249",
      "content": "[复盘] 预测:跌 | 实际:跌 | 理由:**正反辩证分析：**\n\n[支持涨的逻辑]\n1. 5日涨跌幅为+2.51%，显示近期有正向动能\n2. 今日环境与FAIL_1的量能、波动、趋势特征高度吻合（震荡横盘+量能正常+波动正常），这些特征也匹配成功案例\n\n[反方关键风险]\n1. **锚点矛盾是致命隐患**：FAIL_1明确复盘教训——'量能正常、波动正常与SUCC_1一致'，但因锚点矛盾（多头排列 vs 空头排列）导致误判。今日宏观锚点同样为【多头排列】\n2. **时间就近原则**：FAIL_1发生在2024-03-06，距今仅7天，市场环境记忆最深刻，应优先采信\n3. **历史重演风险**：FAIL_1在类似环境（震荡横盘+量能正常）下预测涨但实际跌，今日高度相似\n\n[最终判断]\n虽然今…",
      "created_at": "2024-03-13T15:30:00+08:00",
      "state_facts": {
        "memory_id": "reflection_2024-03-13_635726521797968249",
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
            "多头排列",
            "空头排列"
          ],
          "volatility": [
            "波动正常"
          ]
        },
        "historical_reliability": "supported",
        "historical_outcome_matured": true,
        "supported_direction": "跌",
        "precedence_version": "finance-state-precedence-v2"
      }
    },
    {
      "rank": 5,
      "memory_id": "reflection_2024-03-06_2756138722399187841",
      "content": "[复盘] 预测:涨 | 实际:跌 | 理由:【对比分析】今日环境与两个成功案例高度吻合：(1)量能正常、波动正常与SUCC_1一致；(2)震荡横盘、5日涨跌幅接近零轴(-0.05% vs -0.09%)与两个案例一致。然而存在关键矛盾——今日宏观/技术锚点为【多头排列】，而SUCC_2为【空头排列】。这提示需谨慎。\n\n【矛盾评估】多头排列通常支持上涨，但当前5日涨跌几乎为零、量能正常却未放量突破，反映多头力量并未真正启动。横盘震荡+多头排列+微幅下跌(-0.05%)的组合，历史上更像是【上涨中继洗盘】，而非空头反转信号。\n\n【最终判断】尽管直觉预测下跌且有两个成功案例支撑，但多头排列是强支撑信号，预测下跌的置信度应降低。当前市场背景更接…",
      "created_at": "2024-03-06T15:30:00+08:00",
      "state_facts": {
        "memory_id": "reflection_2024-03-06_2756138722399187841",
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
            "多头排列",
            "空头排列"
          ],
          "volatility": [
            "波动正常"
          ]
        },
        "historical_reliability": "contradicted",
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
