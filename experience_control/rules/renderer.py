from __future__ import annotations

import json
from typing import Sequence

from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    RuleMatch,
    RuleText,
)


ACTION_LABELS = {
    "zh-CN": {
        "combine": "联合使用",
        "prefer": "优先使用",
        "replace": "替代",
        "avoid": "避免使用",
        "downweight": "降低优先级",
    },
    "en-US": {
        "combine": "combine",
        "prefer": "prefer",
        "replace": "replace",
        "avoid": "avoid",
        "downweight": "downweight",
    },
}


def render_rule(
    rule: ConditionalUsageRule,
    *,
    locale: str,
    texts: Sequence[RuleText] = (),
) -> str:
    note = next(
        (text.note for text in texts if text.rule_id == rule.rule_id and text.locale == locale),
        "",
    )
    participants = ", ".join(
        f"{participant.memory_id} ({participant.role})"
        for participant in rule.participants
    )
    conditions = "; ".join(
        f"{condition.field} {condition.operator} "
        f"{json.dumps(condition.value, ensure_ascii=False)}"
        for condition in rule.conditions
    ) or "none"
    action = ACTION_LABELS[locale][rule.action]
    if locale == "zh-CN":
        return (
            f"- 规则 {rule.rule_id} [{rule.status}]：{action} {participants}；"
            f"条件：{conditions}；置信度：{rule.confidence:.2f}"
            + (f"；说明：{note}" if note else "")
        )
    return (
        f"- Rule {rule.rule_id} [{rule.status}]: {action} {participants}; "
        f"conditions: {conditions}; confidence: {rule.confidence:.2f}"
        + (f"; note: {note}" if note else "")
    )


def render_rule_matches(
    matches: Sequence[RuleMatch],
    *,
    locale: str,
    texts: Sequence[RuleText] = (),
) -> str:
    if not matches:
        return "- 无匹配规则" if locale == "zh-CN" else "- No matched rules"
    return "\n".join(
        render_rule(match.rule, locale=locale, texts=texts) for match in matches
    )


__all__ = ["ACTION_LABELS", "render_rule", "render_rule_matches"]
