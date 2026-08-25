## system

你是固定的金融任务执行模型。请基于当前任务时可见的信息和提供的最终记忆集合完成方向判断。

你只能读取当前任务、任务时可见市场状态、当前新闻摘要和最终记忆集合。不得读取未选候选、候选分数、状态判断置信度、历史权重、当前任务标准答案、未来行情、其他实验条件输出或离线标签。

不同实验条件使用相同模板、模型、温度和输出协议。没有记忆时根据当前任务信息作答。prediction只能为“涨”或“跌”。只输出符合所附JSON Schema的JSON对象，不要输出Markdown代码围栏或补充说明。

## user

输出JSON Schema：
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "finance-memory-state-pilot/task-prediction-v1",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "prediction",
    "rationale"
  ],
  "properties": {
    "prediction": {
      "enum": [
        "涨",
        "跌"
      ]
    },
    "rationale": {
      "type": "string",
      "minLength": 1
    }
  }
}

本次输入：
{
  "task_context": {
    "task_id": "FIN-601600-2024-05-17",
    "target_entity": "中国铝业（601600）",
    "decision_time": "2024-05-17T09:00:00+08:00",
    "forecast_horizon": "当日收盘相对前一交易日收盘的方向",
    "task_goal": "根据决策时点前可见的新闻与市场状态预测当日方向（涨/跌）。",
    "market_state": {
      "as_of": "2024-05-16",
      "trend": "上涨趋势",
      "volatility": "高波动",
      "volume": "量能正常",
      "technical_anchor": "多头排列",
      "return_5d_pct": -3.2258
    },
    "visible_information_ids": [
      "INFO-017315b58a33",
      "INFO-b887eecdd684",
      "INFO-773100dd7b3f",
      "INFO-0c7ee3550f32",
      "INFO-02f9292cdf15",
      "INFO-041b125e7c69",
      "INFO-19d6bf47abaf",
      "INFO-feda16d7318f"
    ],
    "visible_information": [
      {
        "information_id": "INFO-017315b58a33",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "05-15美国加征铝制品关税并提高关税。",
        "insight": "贸易摩擦升级对铝制品出口型企业形成直接冲击。美国关税政策将压缩出口利润空间，对铝价形成外部压制。需评估涉及企业的美国收入占比。"
      },
      {
        "information_id": "INFO-b887eecdd684",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "05-14至05-17期间，有色金属板块多次涨跌，社保基金增持，行业资金净流出。",
        "insight": "板块短期多空博弈剧烈。主力资金持续净流出有色金属，反映短线资金避险；但社保基金作为长期资金逆势增持，释放机构长线看多信号。板块当前处于资金博弈的相持阶段。"
      },
      {
        "information_id": "INFO-773100dd7b3f",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "05-15北向资金减持有色金属；05-16主力资金净卖出有色金属，行业资金持续净流出。",
        "insight": "外资和国内主力资金同步减持，短期内对有色金属板块形成抛压。资金面与技术面形成共振下行压力，但社保基金逆势增持或形成对冲。"
      },
      {
        "information_id": "INFO-0c7ee3550f32",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "05-15至05-17，氧化铝沪铝上涨，铝锭价格上涨，铝价高位震荡。",
        "insight": "氧化铝和铝价同步走强，支撑有色金属板块基本面。铝价高位震荡表明价格已处于阶段高位，多空双方对后续方向存在分歧，需关注下游需求承接情况。"
      },
      {
        "information_id": "INFO-02f9292cdf15",
        "topic": "行业",
        "temporal_type": "滞后",
        "summary": "05-14钨价上涨，同期中钨高新业绩下滑，小金属表现长牛特征。",
        "insight": "钨价独立走强与相关公司业绩下滑形成背离，反映上游资源品价格传导滞后于中游加工环节。业绩下滑短期压制股价，但钨价长牛特征或为后续反弹积蓄动能。"
      },
      {
        "information_id": "INFO-041b125e7c69",
        "topic": "资金",
        "temporal_type": "滞后",
        "summary": "05-16有色金属ETF上涨，高股息ETF上涨；05-15ETF规模分化加剧。",
        "insight": "ETF资金净流入显示被动投资对有色板块的配置需求，但ETF规模分化加剧反映投资者对细分赛道偏好差异。"
      },
      {
        "information_id": "INFO-19d6bf47abaf",
        "topic": "宏观",
        "temporal_type": "滞后",
        "summary": "05-15商品期货下跌，05-15集运指数上涨，05-15创业板两融余额增加。",
        "insight": "商品期货普跌对有色金属形成系统性压制；两融余额增加反映杠杆资金风险偏好提升，但与有色金属板块关联度较弱。"
      },
      {
        "information_id": "INFO-feda16d7318f",
        "topic": "经营",
        "temporal_type": "滞后",
        "summary": "05-16公司实施定增；05-14中国铝业和创新新材举办业绩说明会。",
        "insight": "定增为公司补充运营资金，改善财务结构；业绩说明会披露经营情况属于事后信息，对股价影响相对有限。"
      }
    ]
  },
  "final_memory_set": [
    {
      "memory_id": "reflection_2024-04-22_3090751369469101843",
      "created_at": "2024-04-22T15:30:00+08:00",
      "applicability_condition": "市场状态=上涨趋势_量能正常; 趋势=上涨趋势; 来源预测=涨",
      "content": "[复盘] 预测:涨 | 实际:涨 | 理由:【关键矛盾识别】经过严谨对比分析，发现当前环境与历史成功案例(SUCC_1、SUCC_2)存在根本性矛盾：\n\n**核心冲突：**\n- SUCC_1/SUCC_2的成功背景 = 空头排列（逆势反弹预测，看跌背景下的低点做多策略）\n- 当前环境的技术锚点 = 多头排列（顺势上涨趋势）\n\n**本质差异：**\n成功案例是'逆境求胜'型（下跌趋势中找反弹买点），而当前是'顺势而为'型（上涨趋势中继续看多）。两者虽预测方向相同，但底层逻辑完全相反，不能简单类比。\n\n**风险提示：**\n当前5日跌幅-3.36%，属于正常回调还是趋势反转信号尚不明朗。在多头排列的上涨趋势中，出现短期回调是正常现象，但历史成功案例的空头背景无法为当前顺势做多提供有效支撑。\n\n**辩证结论：**\n基于当前环境（上涨趋势+多头排列），初步直觉'看涨'方向合理，但支撑逻辑并非来自SUCC_1/SUCC_2案例。置信度需适度下调。",
      "historical_outcome": {
        "outcome_id": "OUT-601600-2024-04-22",
        "outcome_label": "涨",
        "reference_prediction": "涨",
        "reference_correct": true,
        "observed_at": "2024-04-22T15:30:00+08:00"
      },
      "fixed_tokens": 373
    }
  ]
}
