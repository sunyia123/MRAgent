from __future__ import annotations

from experience_control.core.context import ContextState


def _lines(values: dict[str, object]) -> str:
    if not values:
        return "- None"
    return "\n".join(f"- {key}: {value}" for key, value in values.items())


def render_context(context: ContextState) -> str:
    value = context.canonical_dict()
    if context.context_version == "longmemeval-context-v2":
        constraints = context.constraints
        entities = ", ".join(context.target_entities) or "Not explicitly named."
        return f"""# Current task–environment context

Task intent:
{constraints.get('task_intent_description') or context.task_intent}

Entity scope:
{entities}

Time scope:
{constraints.get('time_scope')}

State scope:
{constraints.get('state_scope')}

Event status:
{constraints.get('event_scope')}

Must satisfy:
{constraints.get('must_satisfy')}

Must exclude:
{constraints.get('must_exclude')}
"""
    if context.language == "zh-CN":
        return f"""# 当前任务—环境状态

- 领域：{context.domain}
- 任务意图：{context.task_intent}
- 时间锚点：{context.temporal_anchor or '未提供'}
- 目标实体：{', '.join(context.target_entities) or '无'}

## 任务约束

{_lines(value['constraints'])}

## 环境特征

{_lines(value['environment_features'])}

## 智能体特征

{_lines(value['agent_features'])}
"""
    return f"""# Current task–environment context

- Domain: {context.domain}
- Task intent: {context.task_intent}
- Temporal anchor: {context.temporal_anchor or 'not provided'}
- Target entities: {', '.join(context.target_entities) or 'none'}

## Task constraints

{_lines(value['constraints'])}

## Environment features

{_lines(value['environment_features'])}

## Agent features

{_lines(value['agent_features'])}
"""


__all__ = ["render_context"]
