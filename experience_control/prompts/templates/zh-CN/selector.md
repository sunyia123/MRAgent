# 当前动态输入

## 当前任务

{question}

## 当前任务—环境状态

{context}

## 候选经验

{candidates}

## 当前匹配的使用规则

{matched_rules}

## 固定预算

- 选择目标：{selection_objective}
- 最大经验条数：{max_selected_memories}
- 最大上下文 token：{max_selected_tokens}
- 最大关系声明：{max_relation_claims}

每条入选经验都必须提供其他入选经验未完全覆盖的必要事实或约束；若删除它仍能覆盖全部所需信息，则必须省略。任务—环境状态是约束，不是答案证据。

# 固定输出格式

## 最终经验集合
- M-ID

## 集合充分性
充分 | 不充分 | 不确定

## 选择置信度
0.82

## 每条入选经验的独有贡献
- M1：仅由 M1 提供的一项必要事实或约束
- 无

## 关系声明
- 成员：M1, M2 | 关系：互补 | 置信度：0.80 | 条件：task_intent eq temporal | 依据：一句话
- 无

## 采用的规则 ID
- RULE-ID
- 无

## 仍缺信息
- 一项缺失信息
- 无

## 建议集合验证
是 | 否

## 验证原因
一句话
