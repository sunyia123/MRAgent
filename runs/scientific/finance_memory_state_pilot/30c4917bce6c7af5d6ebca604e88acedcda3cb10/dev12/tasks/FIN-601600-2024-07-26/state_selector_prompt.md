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
    "visible_information": [
      {
        "information_id": "INFO-8300a59c3efc",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "07-25贵金属和铜价暴跌，有色金属板块连续3天下跌(07-23-07-25)，中国铝业股价同步下跌"
      },
      {
        "information_id": "INFO-b86f9d0ad851",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "07-23至07-25期间，有色金属板块持续出现资金净流出，包括ETF主力资金净流出和个股资金外流，累计超过10次重复报告"
      },
      {
        "information_id": "INFO-c138a82c6592",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "07-24五部门联合发布电解铝节能降碳专项行动计划，07-25发布降碳计划/节能降碳计划，国家发改委同步发布专项行动计划"
      },
      {
        "information_id": "INFO-250aa22d6f2f",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "07-24五部门推动电解铝行业数字化升级，生态环境部加快纳入铝冶炼行业至碳排放管控"
      },
      {
        "information_id": "INFO-2ce13ad81afc",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "07-23北向资金增持有色金属板块(2次重复)，与同期板块下跌形成背离"
      },
      {
        "information_id": "INFO-be217af583e3",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "07-24国资委公布考核结果，中国铝业获评A级企业(07-24)"
      },
      {
        "information_id": "INFO-351ed91febbe",
        "topic": "经营",
        "temporal_type": "超前",
        "summary": "07-25蜀道集团入主宏达股份，实控人变更"
      },
      {
        "information_id": "INFO-e948743f6137",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "07-24风电股逆市上涨，07-25创业板公司业绩预增"
      }
    ]
  },
  "candidate_memories": [
    {
      "memory": {
        "memory_id": "reflection_2024-05-08_4041824082676815685",
        "content": "[复盘] 预测:涨 | 实际:跌 | 理由:【关键矛盾识别】成功案例(SUCC_1/SUCC_2)的技术背景均为\"空头排列\"环境，其预测下跌成功的核心逻辑依赖于空头排列下的技术派做空信号。然而，当前环境明确标注为\"多头排列\"，这与成功案例存在根本性环境差异。多头排列意味着中长期趋势向上，短期回调的幅度和持续性通常有限。【量能矛盾】当前\"缩量阴跌\"表明卖压不重，属于健康的技术性调整；而成功案例描述为\"震荡横盘+正常量能\"，显示多空平衡。当前缩量特征不支持持续下跌。【趋势矛盾】当前\"上涨趋势\"与成功案例所处弱势环境(隐含空头背景)明显不同。【风险评估】在多头排列环境下预判下跌，成功案例的参考价值大打折扣，强行套用可能导致…",
        "derived_from": [
          "FIN-601600-2024-05-08",
          "OUT-601600-2024-05-08"
        ],
        "applicability_condition": "市场状态=上涨趋势_缩量阴跌; 趋势=上涨趋势; 来源预测=涨",
        "created_at": "2024-05-08T15:30:00+08:00",
        "version_id": "MV-dce5b43627c0d3df"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-05-08",
        "observed_at": "2024-05-08T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "涨",
        "reference_correct": false
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-06-07_641018742717260774",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【对比分析】今日环境（空头排列、震荡横盘、高波动、量能正常、5日跌幅-3.13%）与FAIL_1（2024-05-08，空头排列，预测涨→实际跌）高度相似。关键相似点：①同为空头排列宏观锚点；②5日均为负收益（FAIL_1未明确数值但描述为短期回调风险）；③高波动环境下出现短期反弹诱惑。SUCC_2（2024-05-29）虽同为空头排列，但距今已超过1个月，且其在空头排列下成功的原因是'逆势反弹策略'，依赖的是技术派做空信号过度后的修复，这种时机难以精确把握。FAIL_1的失败教训明确指出：'在空头排列中预测上涨是高风险行为，缩量诱多特征明显'。今日高波动状态（未在成功案例中出现）进一步增加了假突破风险。【核心…",
        "derived_from": [
          "FIN-601600-2024-06-07",
          "OUT-601600-2024-06-07"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-06-07T15:30:00+08:00",
        "version_id": "MV-b8a083ccf94780e5"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-06-07",
        "observed_at": "2024-06-07T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-06-28_4082160741577564961",
        "content": "[复盘] 预测:跌 | 实际:涨 | 理由:<think>\n让我分析这个任务：\n\n1. **当前环境分析**：\n   - 趋势状态: 震荡横盘\n   - 波动状态: 正常波动（注意：FAIL_1是高波动，今日是正常波动）\n   - 量能状态: 量能正常\n   - 宏观/技术锚点: 空头排列\n   - 5日涨跌幅: 0.62%（正值，与FAIL_1的-2.50%不同）\n\n2. **成功案例分析**：\n   - SUCC_1 (2024-06-07)：空头排列、震荡横盘、量能正常、5日跌幅-3.13% → 预测跌成功\n   - SUCC_2 (2024-01-16)：空头排列、5日涨幅-0.50% → 预测跌成功\n\n3. **失败案例分析**：\n   - FAIL_1 (2024-06-14)：空头排列、震荡横盘、**高波动**、量能正常、5日跌幅-2.50% → 预测跌失败（实际涨）\n\n4. **对比分析**：\n   - FAIL_1的…",
        "derived_from": [
          "FIN-601600-2024-06-28",
          "OUT-601600-2024-06-28"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-06-28T15:30:00+08:00",
        "version_id": "MV-69c03000d106c8f2"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-06-28",
        "observed_at": "2024-06-28T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-01-17_1639958207187386258",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:【正方（支持“跌”）】历史成功案例SUCC_1（1月16日）和SUCC_2（1月8日）均在空头排列环境下预测下跌成功，技术逻辑完全吻合今日市场背景。当前宏观/技术锚点为\"空头排列\"，技术派做空逻辑成立。5日涨跌幅-3.19%显示短期下跌趋势延续，空头动能未衰竭。\n\n【反方（质疑“跌”）】成功案例背景存在关键差异：SUCC_1的5日涨跌幅仅-0.50%（小幅回调），SUCC_2未披露涨跌幅数据。而当前5日涨跌幅已达-3.19%，说明下跌已发生且跌幅显著，\"追空\"风险收益比下降。更重要的是，当前趋势状态为\"震荡横盘\"而非单边下跌，正常量能+正常波动表明多空力量相对平衡，市场并未呈现SUCC案例中的单边空头格局。\n\n…",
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
        "observed_at": "2024-01-17T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-06-14_2353265536331580954",
        "content": "[复盘] 预测:跌 | 实际:涨 | 理由:<think>\n让我分析这个任务：\n\n1. **当前环境**：\n   - 趋势状态: 震荡横盘\n   - 波动状态: 高波动\n   - 量能状态: 量能正常\n   - 宏观/技术锚点: 空头排列\n   - 5日涨跌幅: -2.50%\n\n2. **初步直觉**：预测方向为\"跌\"\n\n3. **历史成功案例分析**：\n   - SUCC_1 (2024-06-07): 预测跌 -> 实际跌\n     - 背景：空头排列、震荡横盘、高波动、量能正常、5日跌幅-3.13%\n     - 与今日相似度极高（空头排列、震荡横盘、高波动、量能正常）\n   \n   - SUCC_2 (2024-01-08): 预测跌 -> 实际跌\n     - 背景：空头排列环境\n     - 支持因素：空头排列吻合\n\n4. **失败案例**：暂无显著的同类误判案例\n\n5. **关键对比**：\n   - SUCC_1 的背景与今日高度相似：\n     - ✅ …",
        "derived_from": [
          "FIN-601600-2024-06-14",
          "OUT-601600-2024-06-14"
        ],
        "applicability_condition": "市场状态=震荡横盘_量能正常; 趋势=震荡横盘; 来源预测=跌",
        "created_at": "2024-06-14T15:30:00+08:00",
        "version_id": "MV-9437f06e429cbaa6"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-06-14",
        "observed_at": "2024-06-14T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "跌",
        "reference_correct": false
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-07-12_6053883166118803132",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:<think>\n让我仔细分析这个任务：\n\n当前环境：\n- 趋势状态: 震荡横盘\n- 波动状态: 正常波动\n- 量能状态: 放量异常\n- 宏观/技术锚点: 多头排列\n- 5日涨跌幅: 2.83%\n\n初步直觉：预测涨\n\n成功案例分析：\n- SUCC_1 (2024-05-17): 预测涨 -> 实际涨，但背景是\"空头排列\"\n- SUCC_2 (2024-05-29): 预测涨 -> 实际涨，但背景是\"空头排列\"\n\n失败案例分析：\n- FAIL_1 (2024-05-08): 预测涨 -> 实际跌\n\n关键矛盾识别：\n用户已经给出了关键判断：\n1. SUCC_1和SUCC_2的技术背景都是\"空头排列\"，而当前是\"多头排列\"——环境完全相反\n2. FAIL_1的失败教训揭示了环境差异问题\n3. 当前环境是\"多头排列\"，这与成功案例存在根本性环境差异\n\n用户…",
        "derived_from": [
          "FIN-601600-2024-07-12",
          "OUT-601600-2024-07-12"
        ],
        "applicability_condition": "市场状态=震荡横盘_放量异常; 趋势=震荡横盘; 来源预测=涨",
        "created_at": "2024-07-12T15:30:00+08:00",
        "version_id": "MV-f34108662d959b15"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-07-12",
        "observed_at": "2024-07-12T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-01-16_4828899746964504446",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比分析今日环境与SUCC_1案例：\n\n【支持“跌”直觉的因素】\n- 空头排列环境完全吻合，SUCC_1案例在相同技术锚点下预测下跌成功，逻辑成立\n- 5日涨跌幅-0.50%延续小幅回调趋势，符合技术派做空预期\n- 宏观/技术锚点明确，做空逻辑有技术支撑\n\n【质疑“跌”直觉的因素】\n- 震荡横盘+正常量能状态与SUCC_1背景存在差异——SUCC_1案例中实际市场走势未被完整记录，无法确认其真实市场特征\n- 多空力量在震荡横盘格局下相对平衡，单边下跌概率降低\n- 正常波动+正常量能表明市场未出现恐慌性抛售，做空动能不足\n\n【关键矛盾】\n空头排列支持做空，但震荡横盘特征与单边下跌环境不符。正反证据冲突严重。\n\n【决策】\n尽管空头排列技术…",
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
        "observed_at": "2024-01-16T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-04-22_3090751369469101843",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【关键矛盾识别】经过严谨对比分析，发现当前环境与历史成功案例(SUCC_1、SUCC_2)存在根本性矛盾：\n\n**核心冲突：**\n- SUCC_1/SUCC_2的成功背景 = 空头排列（逆势反弹预测，看跌背景下的低点做多策略）\n- 当前环境的技术锚点 = 多头排列（顺势上涨趋势）\n\n**本质差异：**\n成功案例是'逆境求胜'型（下跌趋势中找反弹买点），而当前是'顺势而为'型（上涨趋势中继续看多）。两者虽预测方向相同，但底层逻辑完全相反，不能简单类比。\n\n**风险提示：**\n当前5日跌幅-3.36%，属于正常回调还是趋势反转信号尚不明朗。在多头排列的上涨趋势中，出现短期回调是正常现象，但历史成功案例的空头背景无法为当前顺势做…",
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
        "observed_at": "2024-04-22T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-01-08_7900531323572241136",
        "content": "[复盘] 预测:跌 | 实际:跌 | 理由:对比分析今日环境与案例背景：\n\n【支持“跌”直觉的因素】\n- SUCC_x（若有）通常对应空头排列环境，今日空头排列吻合\n- 技术锚点明确，技术派做空逻辑成立\n\n【质疑“跌”直觉的因素】\n- 震荡横盘+正常量能表明市场并非单边弱势，多空力量平衡\n- 5日涨跌幅0%显示下方存在支撑，空头未形成有效突破\n- FAIL_y（若有）可能显示空头排列+横盘环境常出现“假突破后反弹”\n- **关键风险**：暂无成功案例支撑 → 预测模型对此类环境缺乏验证，逻辑基础薄弱\n\n【辩证判断】\n虽然技术面空头排列支持下跌直觉，但市场实际表现为多空平衡（横盘+量能正常），且无案例验证该情景下的下跌有效性。综合来看，正反证据冲突，初次直觉的…",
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
        "observed_at": "2024-01-08T15:30:00+08:00",
        "outcome_label": "跌",
        "reference_prediction": "跌",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-02-21_1080189264560818221",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【核心矛盾识别】经过严谨对比分析，发现当前环境与历史成功案例(SUCC_1、SUCC_2)存在**根本性矛盾**：\n\n1. **技术锚点冲突**：\n   - SUCC_1/SUCC_2的技术锚点 = **空头排列**（看跌背景）\n   - 当前环境的技术锚点 = **多头排列**（看涨背景）\n   - 两者完全相反，历史成功经验**完全不适用**\n\n2. **趋势状态矛盾**：\n   - SUCC案例背景：明确下跌趋势\n   - 当前环境：震荡横盘（非单边下跌）\n\n3. **涨幅状态矛盾**：\n   - SUCC案例：5日涨跌幅为负（-0.50%、-3.19%），下跌趋势延续\n   - 当前环境：5日涨跌幅+6.07%，**已积累较大涨幅**，存在回调压力但非单边看跌\n\n4. **高波动环境风险**：\n   - 高波…",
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
        "observed_at": "2024-02-21T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-04-25_2407593479191332281",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:**核心矛盾识别：** 经过严谨对比分析，发现当前环境与历史成功案例(SUCC_1、SUCC_2)存在**根本性冲突**。SUCC_1/SUCC_2的成功背景是**空头排列**下的逆势反弹策略（看跌背景下的低点做多），而当前环境的技术锚点是**多头排列**下的顺势环境。这两种背景的操作逻辑完全相反：逆势反弹靠的是'跌多了要涨'的均值回归，而顺势做多靠的是'趋势延续'的动能效应。当前5日微跌0.13%且处于高波动状态，在多头排列中更像是正常的回调整理，而非空头趋势的逆转信号。**结论：** 历史成功案例的逻辑背景与今日**不匹配**，不能简单采信。顺势环境下的下跌，更可能演绎为'盘整后继续上涨'或…",
        "derived_from": [
          "FIN-601600-2024-04-25",
          "OUT-601600-2024-04-25"
        ],
        "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=涨",
        "created_at": "2024-04-25T15:30:00+08:00",
        "version_id": "MV-d1d71c010f51ae25"
      },
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-04-25",
        "observed_at": "2024-04-25T15:30:00+08:00",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true
      }
    },
    {
      "memory": {
        "memory_id": "reflection_2024-04-11_5616035655818008788",
        "content": "[复盘] 预测:涨 | 实际:涨 | 理由:经过严谨对比分析，发现当前环境与历史成功案例(SUCC_1、SUCC_2)存在**根本性矛盾**：\n\n**核心冲突：**\n- SUCC_1/SUCC_2的成功背景 = **空头排列**（逆势反弹预测，看跌背景下的低点做多）\n- 当前环境的技术锚点 = **多头排列**（顺势看涨背景）\n\n**关键差异：**\n| 维度 | SUCC_1/2 成功背景 | 当前环境 |\n|------|------------------|----------|\n| 趋势 | 空头排列（下跌趋势） | 多头排列（上涨趋势） |\n| 性质 | 逆势反弹预测 | 顺势延续预测 |\n| 风险 | 左侧交易风险高 | 右侧交易风险低 |\n\n**辩证结论：**\n虽然SUCC_1/2预测均成功，但成功逻辑建立在\"超跌反弹\"基础…",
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
        "observed_at": "2024-04-11T15:30:00+08:00",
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
