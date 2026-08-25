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
    "task_id": "FIN-600519-2024-04-25",
    "target_entity": "贵州茅台（600519）",
    "decision_time": "2024-04-25T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-04-24",
      "trend": "上涨趋势",
      "volatility": "正常波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": 1.4361
    },
    "visible_information_ids": [
      "INFO-199f6767393c",
      "INFO-81a4c0e0a94c",
      "INFO-4b757b503555",
      "INFO-e0d8ae6a7483",
      "INFO-96de188075d5",
      "INFO-896bbc270a88",
      "INFO-83d5dcfe946e",
      "INFO-d7dfdaa22aec"
    ],
    "visible_information": [
      {
        "information_id": "INFO-199f6767393c",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "贵州茅台(04-22)宣布提高分红率，多位基金经理(04-22)调仓或加仓贵州茅台，刘琦重仓持有。",
        "insight": "提高分红率直接提升投资者回报预期，增强持股信心；明星基金经理集体加仓具有示范效应，是滞后确认的机构认可信号。"
      },
      {
        "information_id": "INFO-81a4c0e0a94c",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "北向资金连续多日(04-23、04-24)增持食品饮料行业及贵州茅台，多条相关买入/净买入/吸金新闻确认资金流入事实。",
        "insight": "北向资金持续流入反映国际投资者对白酒龙头及消费板块的配置信心，通常对股价有正向支撑作用，是滞后确认的资金面改善信号。"
      },
      {
        "information_id": "INFO-4b757b503555",
        "topic": "宏观",
        "temporal_type": "超前",
        "summary": "04-24消费支撑经济增长，反映一季度经济数据中消费贡献突出。04-23瑞银上调指数评级。",
        "insight": "宏观政策支持消费的大方向明确，为消费板块提供中期估值支撑。"
      },
      {
        "information_id": "INFO-e0d8ae6a7483",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "白酒板块04-22回暖、酿酒板块拉升、白酒股活跃走强，食品饮料行业04-23上涨，04-24食品饮料ETF上涨，消费赛道04-22反弹，消费指数上涨。",
        "insight": "消费板块整体处于回暖趋势中，白酒作为消费核心资产受益于行业景气回升，是滞后确认的板块机会信号。"
      },
      {
        "information_id": "INFO-96de188075d5",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "食品饮料ETF在04-23出现行业净流出(负面)，04-24同时出现净流出(负面)与净流入(正面)矛盾信号；贵州茅台04-24资金净流出与净买入并存，当日成交额12.87亿元，04-23超25亿元。",
        "insight": "资金流向出现分化，短期多空博弈激烈。成交额放大但股价表现不一致，显示市场对短期走势存在分歧。"
      },
      {
        "information_id": "INFO-896bbc270a88",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "04-23散花飞天(茅台系列酒)价格下跌，04-24海关查获侵权茅台酒。",
        "insight": "飞天价格下跌反映茅台系列酒供需边际转弱，是行业景气的滞后警示信号；侵权查获对品牌有正向保护作用。"
      },
      {
        "information_id": "INFO-83d5dcfe946e",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "04-22张坤减持贵州茅台，04-23贵州茅台遭融资净卖出，04-24贵州茅台股价下跌。",
        "insight": "明星基金经理减持与融资客净卖出形成短期利空压制，但与北向资金增持形成对冲，多空博弈明显。"
      },
      {
        "information_id": "INFO-d7dfdaa22aec",
        "topic": "行业",
        "temporal_type": "超前",
        "summary": "04-24糖酒会开幕(成都)，为食品饮料行业重要展会，期间将展示新品、探讨行业趋势。",
        "insight": "糖酒会是行业风向标，展会期间的信息可能影响短期市场情绪，具有一定前瞻指引意义。"
      }
    ]
  },
  "used_memories": [
    {
      "memory_id": "reflection_2024-04-24_5716056444231656532",
      "created_at": "2024-04-24T15:30:00+08:00",
      "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=涨",
      "content": "[复盘] 预测:涨 | 实际:涨 | 理由:<think>\n让我仔细分析这个任务：\n\n当前环境：\n- 趋势状态: 上涨趋势\n- 波动状态: 正常波动\n- 量能状态: 量能正常\n- 宏观/技术锚点: 多头排列\n- 5日涨跌幅: 1.44%\n\n初步直觉：涨\n\n历史案例分析：\n- FAIL_1 (2024-04-17): 预测涨但实际跌，失败原因是\"当时【多头排列】看似有利环境，但与SUCC_2（空头排列）产生矛盾\"\n- FAIL_2 (2024-03-06): 预测涨但实际跌，失败原因明确指出\"今日宏观/技术锚点为【多头排列】，而SUCC_2为【空头排列】\"\n\n关键发现：\n1. 两个失败案例(FAIL_1和FAIL_2)都是在【多头排列】环境下预测涨但实际跌\n2. 成功案例SUCC_2是在【空头排列】环境下成功\n3. 当前环境正好也是【多头排列】\n\n这是一个非常危险的信号！\n- 今天的宏观/技术锚点：多头排列\n- FAIL_1和FAIL_2都是在多头排列下失败\n- 提示中提到\"与SUCC_2（空头排列）产生矛盾\"\n\n对比分析：\n- 当前环境 = 多头排列 + 上涨趋势 + 正常波动 + 量能正常 + 5日涨幅1.44%\n\n\n- FAIL案例中，多头排列环境下的预测普遍失败\n\n这意味着：\n- 看似有利的技术形态可能隐藏陷阱\n- 过去的失败案例与当前环境高度吻合\n- 初步直觉\"涨\"需要谨慎对待\n\n风险信号明确指向：需要重新评估预测策略，避免重复历史错误。\n\n失败案例的背景特征与当前市场状况惊人相似，尤其是多头排列环境下的预测偏差，暗示了潜在的系统性风险。\n\n尽管存在上涨趋势，但历史教训强烈暗示应采取防御性策略。\n\n考虑到市场环境的复杂性和不确定性，最明智的做法是降低风险敞口，倾向于谨慎或中立的市场立场。\n</think>\n\n```json\n{\n    \"dialectical_analysis\": \"【正反辩证分析结果】\\n\\n一、与失败案例的对比：\\n- FAIL_2 (2024-03-06)：环境【多头排列+量能正常+波动正常】预测涨→实际跌\\n- 当前环境：【多头排列+量能正常+波动正常+5日涨幅1.44%】\\n→ 高度相似度(>85%)，失败逻辑复现风险极高\\n\\n二、与成功案例的对比：\\n- SUCC_2明确为【空头排列】环境下成功\\n- 当前环境与SUCC_2的核心锚点(空头排列)完全相反\\n→ 逻辑不成立\\n\\n三、核心矛盾识别：\\n两个失败案例(FAIL_1 & FAIL_2)的共同特征就是【多头排列+表面有利环境=实际下跌】。当前环境完美复刻了这一失败模式，初步直觉的\"涨\"预测必须自我否决。\\n\\n四、决策依据：\\n历史教训明确指出\"与空头排列的SUCC_2产生矛盾\"是失败关键。当前多头排列环境恰好违背成功案例的核心条件。\",\n    \"confidence\": 35,\n    \"final_prediction\": \"跌\"\n}\n```",
      "historical_outcome": {
        "outcome_id": "OUT-600519-2024-04-24",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true,
        "observed_at": "2024-04-24T15:30:00+08:00"
      },
      "fixed_tokens": 997
    }
  ],
  "task_prediction": {
    "prediction": "涨",
    "rationale": "当前市场处于上涨趋势、多头排列，5日涨幅为正，技术面偏强。可见信息中，提高分红率、北向资金持续流入、消费板块回暖及糖酒会开幕等均构成正面支撑；虽有资金分化、减持及散花飞天价格下跌等利空，但整体利好占优，且历史记忆显示昨日预测涨并成功，故判断当日上涨。"
  },
  "outcome_observation": {
    "outcome_id": "OUT-600519-2024-04-25",
    "task_id": "FIN-600519-2024-04-25",
    "observed_at": "2024-04-25T15:30:00+08:00",
    "matured": true,
    "outcome_label": "跌",
    "task_score": {
      "reference_prediction": "跌",
      "correct": true,
      "pct_change": -0.02976505730567514
    },
    "source_ref": "贵州茅台_rolling_log_v7.xlsx#row=13"
  },
  "state_assessment": {
    "task_id": "FIN-600519-2024-04-25",
    "assessments": [
      {
        "memory_id": "reflection_2024-04-24_5716056444231656532",
        "status": "effective",
        "confidence": 0.9,
        "evidence_refs": [
          "INFO-81a4c0e0a94c",
          "INFO-e0d8ae6a7483",
          "INFO-4b757b503555"
        ],
        "rationale": "记忆条件与当前市场状态完全一致（上涨趋势、量能正常、多头排列），且历史结果（04-24涨）在决策时点前已成熟，直接支持当日方向判断。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-03_4559315218613513144",
        "status": "condition_mismatch",
        "confidence": 0.7,
        "evidence_refs": [
          "INFO-83d5dcfe946e",
          "INFO-96de188075d5"
        ],
        "rationale": "记忆条件为上涨趋势+量能正常，但来源预测为跌且实际涨，与当前看涨信息环境不符；且存在资金流出等负面信号，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-02_1182856768940555462",
        "status": "condition_mismatch",
        "confidence": 0.6,
        "evidence_refs": [
          "INFO-83d5dcfe946e",
          "INFO-96de188075d5"
        ],
        "rationale": "记忆条件为上涨趋势+量能正常，但来源预测为跌且实际跌，与当前看涨信息环境不符；且存在资金流出等负面信号，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      },
      {
        "memory_id": "reflection_2024-04-22_2216353719530194033",
        "status": "condition_mismatch",
        "confidence": 0.8,
        "evidence_refs": [
          "INFO-83d5dcfe946e",
          "INFO-96de188075d5"
        ],
        "rationale": "记忆条件为震荡横盘+量能正常，与当前上涨趋势不符；且来源预测为跌但实际涨，与当前看涨信息环境不符，条件不匹配。",
        "assessment_version": "finance-state-selector-v1"
      }
    ],
    "selected_memory_ids": [
      "reflection_2024-04-24_5716056444231656532"
    ],
    "set_sufficiency": "sufficient",
    "missing_information": []
  }
}
