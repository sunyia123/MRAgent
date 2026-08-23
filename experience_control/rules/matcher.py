from __future__ import annotations

import re
from datetime import datetime
from typing import Iterable

from experience_control.core.context import ContextState, Scalar
from experience_control.core.feature_flags import MethodFeatures
from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    RuleCondition,
    RuleMatch,
)


MATCHER_VERSION = "deterministic-rule-matcher-v1"


def _sequence(value: object) -> tuple[object, ...]:
    if isinstance(value, tuple):
        return value
    if isinstance(value, list):
        return tuple(value)
    return (value,)


def _semantic_match(actual: Scalar, expected: object) -> bool:
    if actual is None:
        return False
    left = set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", str(actual).casefold()))
    right = set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", str(expected).casefold()))
    return bool(left and right and left.intersection(right))


def condition_matches(condition: RuleCondition, context: ContextState) -> bool:
    actual = context.field_value(condition.field)
    expected = condition.value
    if condition.operator == "eq":
        return actual == expected
    if condition.operator == "neq":
        return actual != expected
    if condition.operator == "in":
        return actual in _sequence(expected)
    if condition.operator == "not_in":
        return actual not in _sequence(expected)
    if condition.operator == "exists":
        return (actual is not None) is bool(expected)
    if condition.operator == "semantic_match":
        return _semantic_match(actual, expected)
    if actual is None:
        return False
    try:
        if condition.operator == "gte":
            return actual >= expected  # type: ignore[operator]
        if condition.operator == "lte":
            return actual <= expected  # type: ignore[operator]
        if condition.operator == "between":
            lower, upper = _sequence(expected)
            return lower <= actual <= upper  # type: ignore[operator]
    except TypeError:
        return False
    return False


def _in_valid_window(rule: ConditionalUsageRule, context: ContextState) -> bool:
    if not context.temporal_anchor:
        return True
    try:
        current = datetime.fromisoformat(context.temporal_anchor.replace("/", "-"))
        start = (
            None
            if rule.valid_from is None
            else datetime.fromisoformat(rule.valid_from.replace("/", "-"))
        )
        end = (
            None
            if rule.valid_until is None
            else datetime.fromisoformat(rule.valid_until.replace("/", "-"))
        )
    except ValueError:
        return True
    return (start is None or start <= current) and (end is None or current <= end)


class RuleMatcher:
    def __init__(self, *, max_matches: int = 8):
        if max_matches <= 0:
            raise ValueError("max_matches must be positive")
        self.max_matches = max_matches

    def match(
        self,
        context: ContextState,
        rules: Iterable[ConditionalUsageRule],
        *,
        features: MethodFeatures | None = None,
    ) -> tuple[RuleMatch, ...]:
        flags = features or MethodFeatures(locale=context.language)
        if not flags.use_usage_rules:
            return ()
        matches = []
        for rule in rules:
            if rule.status == "retired" or (
                flags.require_validated_rules and rule.status != "validated"
            ):
                continue
            if rule.task_scope and not {
                context.domain,
                context.task_intent,
            }.intersection(rule.task_scope):
                continue
            if not _in_valid_window(rule, context):
                continue
            matched = tuple(
                condition
                for condition in rule.conditions
                if condition_matches(condition, context)
            )
            mismatched = tuple(
                condition for condition in rule.conditions if condition not in matched
            )
            if flags.use_rule_conditions and mismatched:
                continue
            condition_ratio = (
                len(matched) / len(rule.conditions) if rule.conditions else 1.0
            )
            status_weight = 1.0 if rule.status == "validated" else 0.5
            matches.append(
                RuleMatch(
                    rule=rule,
                    match_score=rule.confidence * condition_ratio * status_weight,
                    matched_conditions=matched,
                    mismatched_conditions=mismatched,
                )
            )
        matches.sort(
            key=lambda value: (
                value.rule.status != "validated",
                -value.match_score,
                value.rule.rule_id,
            )
        )
        return tuple(matches[: self.max_matches])


__all__ = ["MATCHER_VERSION", "RuleMatcher", "condition_matches"]
