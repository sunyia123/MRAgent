from __future__ import annotations

import re
from typing import Mapping, Sequence

from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    MemberAttribution,
    RelationAttribution,
    RuleCondition,
    RuleParticipant,
    SetContributionReview,
)
from experience_control.prompts.locale import MEMBER_LABELS, normalize_locale
from experience_control.selection.common import MarkdownParseError
from experience_control.selection.set_parser import parse_conditions


_ACTION_LABELS = {
    "en-US": {
        "combine": "combine",
        "prefer": "prefer",
        "replace": "replace",
        "avoid": "avoid",
        "downweight": "downweight",
    },
    "zh-CN": {
        "联合使用": "combine",
        "优先使用": "prefer",
        "替代": "replace",
        "避免使用": "avoid",
        "降低优先级": "downweight",
    },
}
_RELATION_LABELS = {
    "en-US": {
        "complementary": "complementary",
        "redundant": "redundant",
        "replacement": "replacement",
        "conflicting": "conflicting",
    },
    "zh-CN": {
        "互补": "complementary",
        "冗余": "redundant",
        "替代": "replacement",
        "冲突": "conflicting",
    },
}
_ASSESSMENT_LABELS = {
    "en-US": {
        "likely supported": "likely_supported",
        "insufficient evidence": "insufficient_evidence",
        "likely unsupported": "likely_unsupported",
    },
    "zh-CN": {
        "可能得到支持": "likely_supported",
        "证据不足": "insufficient_evidence",
        "可能不受支持": "likely_unsupported",
    },
}
_CONFIDENCE_LABELS = {
    "en-US": {"high": "high", "medium": "medium", "low": "low"},
    "zh-CN": {"高": "high", "中": "medium", "低": "low"},
}
_VALIDATION_LABELS = {
    "en-US": {
        "deletion": "deletion",
        "addition": "addition",
        "replacement": "replacement",
        "combination": "combination",
        "none": "none",
    },
    "zh-CN": {
        "删除": "deletion",
        "添加": "addition",
        "替换": "replacement",
        "组合": "combination",
        "无": "none",
    },
}


def _blocks(markdown: str) -> tuple[tuple[str, str, str], ...]:
    headers = list(
        re.finditer(r"^##\s+(Member|Relation|Proposed rule|成员|关系|提议规则)\s+(.+?)\s*$", markdown, re.MULTILINE)
    )
    values = []
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(markdown)
        values.append((header.group(1), header.group(2).strip(), markdown[header.end():end]))
    return tuple(values)


def _fields(block: str) -> dict[str, str]:
    values = {}
    for line in block.splitlines():
        match = re.match(r"^([^:：]+)[：:]\s*(.*?)\s*$", line.strip())
        if match:
            values[match.group(1).strip().casefold()] = match.group(2).strip()
    return values


def _required(fields: Mapping[str, str], name: str) -> str:
    value = fields.get(name.casefold())
    if value is None or not value:
        raise MarkdownParseError(f"review field is missing: {name}")
    return value


def _conditions(value: str):
    conditions = []
    for item in value.split(";"):
        stripped = item.strip()
        if not stripped or stripped in {"None", "none", "无"}:
            continue
        try:
            conditions.extend(parse_conditions(stripped))
        except (MarkdownParseError, ValueError):
            conditions.append(
                RuleCondition("task_context", "semantic_match", stripped)
            )
    return tuple(conditions)


def _resolve_memory_id(
    value: str,
    expected_memory_ids: Sequence[str],
) -> str:
    memory_id = value.strip()
    if memory_id in expected_memory_ids:
        return memory_id
    for expected in expected_memory_ids:
        if expected.startswith("RT-") and memory_id == f"M-{expected[3:]}":
            return expected
    alias = re.fullmatch(r"M-?(\d+)", memory_id, re.IGNORECASE)
    if alias is not None:
        index = int(alias.group(1)) - 1
        if 0 <= index < len(expected_memory_ids):
            return expected_memory_ids[index]
    return memory_id


def _participants(
    value: str,
    expected_memory_ids: Sequence[str],
) -> tuple[RuleParticipant, ...]:
    allowed = set(expected_memory_ids)
    participants = []
    for item in value.split(","):
        parts = item.strip().split(":", 1)
        memory_id = _resolve_memory_id(parts[0], expected_memory_ids)
        role = parts[1].strip() if len(parts) == 2 else "member"
        if role.casefold() in {
            "helpful",
            "no clear effect",
            "no_clear_effect",
            "misleading",
            "redundant",
        }:
            role = "member"
        if memory_id not in allowed:
            raise MarkdownParseError("proposed rule contains an unselected memory")
        try:
            participants.append(RuleParticipant(memory_id, role))
        except ValueError as error:
            raise MarkdownParseError(str(error)) from error
    if not participants:
        raise MarkdownParseError("proposed rule has no participants")
    return tuple(participants)


def parse_contextual_set_review(
    markdown: str,
    *,
    locale: str,
    expected_memory_ids: Sequence[str],
    task_id: str,
    max_proposed_rules: int = 3,
) -> SetContributionReview:
    normalized = normalize_locale(locale)
    labels = {
        "en-US": {
            "member": "Member",
            "relation": "Relation",
            "rule": "Proposed rule",
            "label": "label",
            "confidence": "confidence",
            "evidence": "evidence sufficient",
            "rationale": "rationale",
            "applicable": "applicable context",
            "inapplicable": "inapplicable context",
            "guidance": "usage guidance",
            "type": "type",
            "assessment": "assessment",
            "validation": "requested validation",
            "participants": "participants",
            "action": "action",
            "conditions": "conditions",
            "scope": "task scope",
            "status": "status",
        },
        "zh-CN": {
            "member": "成员",
            "relation": "关系",
            "rule": "提议规则",
            "label": "判断",
            "confidence": "置信度",
            "evidence": "证据充分",
            "rationale": "依据",
            "applicable": "适用环境",
            "inapplicable": "不适用环境",
            "guidance": "使用说明",
            "type": "类型",
            "assessment": "评估",
            "validation": "请求验证",
            "participants": "参与经验",
            "action": "动作",
            "conditions": "条件",
            "scope": "任务范围",
            "status": "状态",
        },
    }[normalized]
    expected = tuple(expected_memory_ids)
    allowed = set(expected)
    members = []
    relations = []
    rules = []
    for kind, identifier, block in _blocks(markdown):
        fields = _fields(block)
        if kind == labels["member"]:
            identifier = _resolve_memory_id(identifier, expected)
            if identifier not in allowed:
                continue
            raw_label = _required(fields, labels["label"]).casefold()
            label = MEMBER_LABELS[normalized].get(raw_label)
            confidence = _CONFIDENCE_LABELS[normalized].get(
                _required(fields, labels["confidence"]).casefold()
            )
            evidence = _required(fields, labels["evidence"]).casefold()
            evidence_labels = {"yes": True, "no": False, "是": True, "否": False}
            if label is None or confidence is None or evidence not in evidence_labels:
                raise MarkdownParseError("member attribution contains an invalid label")
            members.append(
                MemberAttribution(
                    identifier,
                    label,
                    confidence,
                    evidence_labels[evidence],
                    _required(fields, labels["rationale"]),
                    _conditions(_required(fields, labels["applicable"])),
                    _conditions(_required(fields, labels["inapplicable"])),
                    _required(fields, labels["guidance"]),
                )
            )
        elif kind == labels["relation"]:
            participant_ids = tuple(
                _resolve_memory_id(item, expected)
                for item in identifier.split(",")
                if item.strip()
            )
            if len(set(participant_ids)) < 2:
                if participant_ids and set(participant_ids).issubset(allowed):
                    continue
                raise MarkdownParseError("relation attribution contains invalid participants")
            if any(item not in allowed for item in participant_ids):
                continue
            relation_type = _RELATION_LABELS[normalized].get(
                _required(fields, labels["type"]).casefold()
            )
            assessment = _ASSESSMENT_LABELS[normalized].get(
                _required(fields, labels["assessment"]).casefold()
            )
            confidence = _CONFIDENCE_LABELS[normalized].get(
                _required(fields, labels["confidence"]).casefold()
            )
            validation = _VALIDATION_LABELS[normalized].get(
                _required(fields, labels["validation"]).casefold()
            )
            if None in {relation_type, assessment, confidence, validation}:
                raise MarkdownParseError("relation attribution contains an invalid label")
            relations.append(
                RelationAttribution(
                    participant_ids,
                    relation_type,
                    assessment,
                    confidence,
                    _required(fields, labels["rationale"]),
                    _conditions(_required(fields, labels["applicable"])),
                    validation,
                )
            )
        elif kind == labels["rule"]:
            if len(rules) >= max_proposed_rules:
                raise MarkdownParseError("proposed rules exceed the fixed per-task limit")
            status = _required(fields, labels["status"]).casefold()
            if status not in {"tentative", "临时"}:
                raise MarkdownParseError("the reviewer may propose tentative rules only")
            action = _ACTION_LABELS[normalized].get(
                _required(fields, labels["action"]).casefold()
            )
            if action is None:
                raise MarkdownParseError("proposed rule action is invalid")
            try:
                confidence = float(_required(fields, labels["confidence"]))
            except ValueError as error:
                raise MarkdownParseError("proposed rule confidence is not numeric") from error
            scope_value = _required(fields, labels["scope"])
            task_scope = tuple(
                item.strip() for item in scope_value.split(",") if item.strip() and item.strip() not in {"None", "none", "无"}
            )
            try:
                participants = _participants(
                    _required(fields, labels["participants"]), expected
                )
            except MarkdownParseError as error:
                if str(error) == "proposed rule contains an unselected memory":
                    continue
                raise
            rules.append(
                ConditionalUsageRule(
                    rule_id=identifier,
                    participants=participants,
                    action=action,
                    conditions=_conditions(_required(fields, labels["conditions"])),
                    task_scope=task_scope,
                    confidence=confidence,
                    support_count=0,
                    contradiction_count=0,
                    status="tentative",
                    valid_from=None,
                    valid_until=None,
                    provenance_task_ids=(task_id,),
                    validation_ids=(),
                    version=1,
                )
            )
    actual = tuple(item.memory_id for item in members)
    if len(set(actual)) != len(actual) or set(actual) != allowed:
        raise MarkdownParseError("the review must cover every selected memory exactly once")
    if len({rule.rule_id for rule in rules}) != len(rules):
        raise MarkdownParseError("proposed rule IDs must be unique")
    return SetContributionReview(
        tuple(members), tuple(relations), tuple(rules), markdown
    )


__all__ = ["parse_contextual_set_review"]
