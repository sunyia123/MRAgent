from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Mapping, Sequence

from experience_control.core.models import MemoryBundle
from experience_control.core.usage_rules import (
    RelationClaim,
    RuleCondition,
    SetSelectionResult,
    SetVerificationResult,
)
from experience_control.prompts.locale import RELATION_LABELS, normalize_locale
from experience_control.rendering.memory_card import render_memory_card
from experience_control.selection.common import MarkdownParseError
from experience_control.selection.token_counter import fixed_token_count


_HEADINGS = {
    "en-US": {
        "set": "Final experience set",
        "sufficiency": "Sufficiency",
        "confidence": "Confidence",
        "contributions": "Unique contribution of each selected experience",
        "relations": "Relation claims",
        "rules": "Matched rule IDs used",
        "missing": "Missing information",
        "recommend": "Recommend verification",
        "reason": "Verification reason",
        "conclusion": "Verification conclusion",
        "removed": "Removed experiences",
        "added": "Added experiences",
        "replacements": "Replacements",
    },
    "zh-CN": {
        "set": "最终经验集合",
        "sufficiency": "集合充分性",
        "confidence": "选择置信度",
        "contributions": "每条入选经验的独有贡献",
        "relations": "关系声明",
        "rules": "采用的规则 ID",
        "missing": "仍缺信息",
        "recommend": "建议集合验证",
        "reason": "验证原因",
        "conclusion": "验证结论",
        "removed": "删除经验",
        "added": "新增经验",
        "replacements": "替换关系",
    },
}


def _sections(markdown: str) -> dict[str, str]:
    headers = list(re.finditer(r"^##\s+(.+?)\s*$", markdown, re.MULTILINE))
    values = {}
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(markdown)
        values[header.group(1).strip()] = markdown[header.end() : end].strip()
    return values


def _required(sections: Mapping[str, str], heading: str) -> str:
    value = sections.get(heading)
    if value is None:
        raise MarkdownParseError(f"missing Markdown section: {heading}")
    return value.strip()


def _bullet_values(value: str) -> tuple[str, ...]:
    if value.strip() in {"", "None", "none", "无"}:
        return ()
    raw_bullets = tuple(
        match.group(1).strip()
        for match in re.finditer(r"^-\s*(.+?)\s*$", value, re.MULTILINE)
    )
    if not raw_bullets:
        raise MarkdownParseError("section must use Markdown bullet lines")
    return tuple(item for item in raw_bullets if item not in {"None", "none", "无"})


def _scalar(value: str):
    stripped = value.strip()
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        lowered = stripped.casefold()
        if lowered in {"true", "yes"}:
            return True
        if lowered in {"false", "no"}:
            return False
        return stripped
    if isinstance(parsed, list):
        return tuple(parsed)
    return parsed


def parse_conditions(value: str) -> tuple[RuleCondition, ...]:
    if value.strip() in {"", "None", "none", "无"}:
        return ()
    conditions = []
    for item in value.split(";"):
        match = re.match(
            r"^([A-Za-z0-9_.-]+)\s+"
            r"(eq|neq|in|not_in|gte|lte|between|exists|semantic_match)\s+(.+)$",
            item.strip(),
        )
        if not match:
            raise MarkdownParseError(f"invalid rule condition: {item}")
        conditions.append(RuleCondition(match.group(1), match.group(2), _scalar(match.group(3))))
    return tuple(conditions)


def _parse_relation_conditions(value: str) -> tuple[RuleCondition, ...]:
    conditions = []
    for item in value.split(";"):
        stripped = item.strip()
        if not stripped or stripped in {"None", "none", "无"}:
            continue
        try:
            conditions.extend(parse_conditions(stripped))
        except MarkdownParseError:
            conditions.append(
                RuleCondition("relation_context", "semantic_match", stripped)
            )
    return tuple(conditions)


def _relation_fields(line: str, locale: str) -> dict[str, str]:
    fields = {}
    for part in line.removeprefix("-").strip().split("|"):
        match = re.match(r"^([^:：]+)[：:]\s*(.+)$", part.strip())
        if not match:
            raise MarkdownParseError(f"invalid relation field: {part}")
        fields[match.group(1).strip().casefold()] = match.group(2).strip()
    keys = {
        "en-US": {
            "participants": "participants",
            "relation": "relation",
            "confidence": "confidence",
            "conditions": "conditions",
            "rationale": "rationale",
        },
        "zh-CN": {
            "成员": "participants",
            "关系": "relation",
            "置信度": "confidence",
            "条件": "conditions",
            "依据": "rationale",
        },
    }[locale]
    normalized = {keys[key]: value for key, value in fields.items() if key in keys}
    if set(normalized) != {"participants", "relation", "confidence", "conditions", "rationale"}:
        raise MarkdownParseError("relation claim is missing required fields")
    return normalized


def parse_relation_claims(
    value: str,
    *,
    locale: str,
    allowed_memory_ids: set[str],
    max_claims: int,
) -> tuple[RelationClaim, ...]:
    if value.strip() in {"", "None", "none", "无", "- None", "- 无"}:
        return ()
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    if len(lines) > max_claims:
        raise MarkdownParseError("relation claims exceed the fixed budget")
    claims = []
    for line in lines:
        fields = _relation_fields(line, locale)
        participants = tuple(
            item.strip() for item in fields["participants"].split(",") if item.strip()
        )
        if len(set(participants)) < 2 or any(
            memory_id not in allowed_memory_ids for memory_id in participants
        ):
            raise MarkdownParseError("relation claim contains invalid participants")
        relation_value = fields["relation"].casefold()
        relation_type = RELATION_LABELS[locale].get(relation_value)
        if relation_type is None:
            relation_type = RELATION_LABELS[locale].get(fields["relation"])
        if relation_type is None:
            raise MarkdownParseError("relation claim has an invalid relation type")
        try:
            confidence = float(fields["confidence"])
        except ValueError as error:
            raise MarkdownParseError("relation confidence is not numeric") from error
        claims.append(
            RelationClaim(
                participant_memory_ids=participants,
                relation_type=relation_type,
                context_conditions=_parse_relation_conditions(fields["conditions"]),
                confidence=confidence,
                rationale=fields["rationale"],
            )
        )
    return tuple(claims)


def _selected(
    value: str,
    *,
    locale: str,
    candidates: Sequence[MemoryBundle],
    max_selected_memories: int,
    max_selected_tokens: int,
) -> tuple[str, ...]:
    selected = _bullet_values(value)
    allowed = {candidate.memory_id for candidate in candidates}
    if len(set(selected)) != len(selected) or any(item not in allowed for item in selected):
        raise MarkdownParseError("selected set contains duplicate or unknown memory IDs")
    if len(selected) > max_selected_memories:
        raise MarkdownParseError("selected set exceeds the memory-count budget")
    by_id = {candidate.memory_id: candidate for candidate in candidates}
    token_count = sum(
        fixed_token_count(render_memory_card(by_id[memory_id], locale=locale))
        for memory_id in selected
    )
    if token_count > max_selected_tokens:
        raise MarkdownParseError("selected set exceeds the context-token budget")
    return selected


def _sufficiency(value: str, locale: str) -> str:
    labels = {
        "en-US": {"sufficient": "sufficient", "insufficient": "insufficient", "uncertain": "uncertain"},
        "zh-CN": {"充分": "sufficient", "不充分": "insufficient", "不确定": "uncertain"},
    }[locale]
    result = labels.get(value.strip())
    if result is None:
        raise MarkdownParseError("invalid sufficiency label")
    return result


def _confidence(value: str) -> float:
    try:
        result = float(value.strip())
    except ValueError as error:
        raise MarkdownParseError("confidence is not numeric") from error
    if not 0 <= result <= 1:
        raise MarkdownParseError("confidence must be between 0 and 1")
    return result


def _unique_contributions(
    value: str, selected_memory_ids: Sequence[str]
) -> tuple[tuple[str, str], ...]:
    selected = tuple(selected_memory_ids)
    if not selected:
        if value.strip() not in {"", "None", "none", "无", "- None", "- 无"}:
            raise MarkdownParseError(
                "empty selections must report no unique contributions"
            )
        return ()
    parsed: list[tuple[str, str]] = []
    for line in value.splitlines():
        if not line.strip():
            continue
        match = re.match(r"^-\s*([^:\s：]+)\s*[：:]\s*(.+?)\s*$", line.strip())
        if not match:
            raise MarkdownParseError("invalid unique-contribution line")
        memory_id, contribution = match.group(1).strip(), match.group(2).strip()
        if not contribution or contribution.casefold() in {"none", "无"}:
            raise MarkdownParseError(
                "each selected experience needs a unique contribution"
            )
        parsed.append((memory_id, contribution))
    actual = tuple(memory_id for memory_id, _ in parsed)
    if len(set(actual)) != len(actual) or set(actual) != set(selected):
        raise MarkdownParseError(
            "unique contributions must cover each selected experience exactly once"
        )
    return tuple(parsed)


def parse_set_selection(
    markdown: str,
    *,
    locale: str,
    candidates: Sequence[MemoryBundle],
    matched_rule_ids: Sequence[str],
    max_selected_memories: int,
    max_selected_tokens: int,
    max_relation_claims: int,
) -> SetSelectionResult:
    normalized = normalize_locale(locale)
    sections = _sections(markdown)
    headings = _HEADINGS[normalized]
    selected = _selected(
        _required(sections, headings["set"]),
        locale=normalized,
        candidates=candidates,
        max_selected_memories=max_selected_memories,
        max_selected_tokens=max_selected_tokens,
    )
    allowed = {candidate.memory_id for candidate in candidates}
    claims = parse_relation_claims(
        _required(sections, headings["relations"]),
        locale=normalized,
        allowed_memory_ids=allowed,
        max_claims=max_relation_claims,
    )
    used_rules = _bullet_values(_required(sections, headings["rules"]))
    if len(set(used_rules)) != len(used_rules) or any(
        rule_id not in set(matched_rule_ids) for rule_id in used_rules
    ):
        raise MarkdownParseError("output references an unmatched usage rule")
    recommendation = _required(sections, headings["recommend"]).casefold()
    yes_values = {"yes", "是"}
    no_values = {"no", "否"}
    if recommendation not in yes_values | no_values:
        raise MarkdownParseError("invalid verification recommendation")
    return SetSelectionResult(
        selected_memory_ids=selected,
        sufficiency=_sufficiency(_required(sections, headings["sufficiency"]), normalized),
        confidence=_confidence(_required(sections, headings["confidence"])),
        relation_claims=claims,
        matched_rule_ids=used_rules,
        missing_information=_bullet_values(_required(sections, headings["missing"])),
        recommend_verification=recommendation in yes_values,
        verification_reason=_required(sections, headings["reason"]),
        raw_markdown=markdown,
        unique_contributions=_unique_contributions(
            _required(sections, headings["contributions"]), selected
        ),
    )


def parse_set_verification(
    markdown: str,
    *,
    locale: str,
    candidates: Sequence[MemoryBundle],
    initial_memory_ids: Sequence[str],
    max_selected_memories: int,
    max_selected_tokens: int,
    max_relation_claims: int,
) -> SetVerificationResult:
    normalized = normalize_locale(locale)
    sections = _sections(markdown)
    headings = _HEADINGS[normalized]
    selected = _selected(
        _required(sections, headings["set"]),
        locale=normalized,
        candidates=candidates,
        max_selected_memories=max_selected_memories,
        max_selected_tokens=max_selected_tokens,
    )
    allowed = {candidate.memory_id for candidate in candidates}
    declared_removed = _bullet_values(_required(sections, headings["removed"]))
    declared_added = _bullet_values(_required(sections, headings["added"]))
    if any(item not in allowed for item in (*declared_removed, *declared_added)):
        raise MarkdownParseError("verification revisions contain unknown IDs")
    before = set(initial_memory_ids)
    after = set(selected)
    removed = tuple(memory_id for memory_id in initial_memory_ids if memory_id not in after)
    added = tuple(memory_id for memory_id in selected if memory_id not in before)
    if (
        declared_removed and set(declared_removed) != set(removed)
    ) or (
        declared_added and set(declared_added) != set(added)
    ):
        raise MarkdownParseError("removed/added sections do not match the final set")
    replacements = []
    for value in _bullet_values(_required(sections, headings["replacements"])):
        match = re.match(r"^(\S+)\s*->\s*(\S+)$", value)
        if not match or match.group(1) not in removed or match.group(2) not in added:
            raise MarkdownParseError("invalid replacement pair")
        replacements.append((match.group(1), match.group(2)))
    conclusion_value = _required(sections, headings["conclusion"]).casefold()
    conclusion_labels = {"keep": "keep", "revise": "revise", "保留": "keep", "修订": "revise"}
    if conclusion_labels.get(conclusion_value) is None:
        raise MarkdownParseError("invalid verification conclusion")
    conclusion = "keep" if set(initial_memory_ids) == after else "revise"
    return SetVerificationResult(
        conclusion=conclusion,
        selected_memory_ids=selected,
        removed_memory_ids=removed,
        added_memory_ids=added,
        replacement_pairs=tuple(replacements),
        relation_claims=parse_relation_claims(
            _required(sections, headings["relations"]),
            locale=normalized,
            allowed_memory_ids=allowed,
            max_claims=max_relation_claims,
        ),
        sufficiency=_sufficiency(_required(sections, headings["sufficiency"]), normalized),
        confidence=_confidence(_required(sections, headings["confidence"])),
        missing_information=_bullet_values(_required(sections, headings["missing"])),
        raw_markdown=markdown,
    )


@dataclass(frozen=True)
class RelationBlindScore:
    memory_id: str
    score: int
    rationale: str


def parse_relation_blind_scores(
    markdown: str,
    *,
    locale: str,
    expected_memory_ids: Sequence[str],
) -> tuple[RelationBlindScore, ...]:
    normalized = normalize_locale(locale)
    word = "Experience" if normalized == "en-US" else "经验"
    score_label = "Score" if normalized == "en-US" else "分值"
    reason_label = "Rationale" if normalized == "en-US" else "依据"
    headers = list(re.finditer(rf"^##\s+{word}\s+(\S+)\s*$", markdown, re.MULTILINE))
    values = []
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(markdown)
        block = markdown[header.end() : end]
        score = re.search(rf"^{score_label}\s*[：:]\s*(-?\d+)\s*$", block, re.MULTILINE)
        rationale = re.search(rf"^{reason_label}\s*[：:]\s*(.+?)\s*$", block, re.MULTILINE)
        if not score or int(score.group(1)) not in {-1, 0, 1, 2, 3} or not rationale:
            raise MarkdownParseError(f"invalid relation-blind score for {header.group(1)}")
        values.append(RelationBlindScore(header.group(1), int(score.group(1)), rationale.group(1).strip()))
    actual = tuple(value.memory_id for value in values)
    expected = tuple(expected_memory_ids)
    if len(set(actual)) != len(actual) or set(actual) != set(expected):
        raise MarkdownParseError("relation-blind output must cover every candidate once")
    return tuple(values)


__all__ = [
    "RelationBlindScore",
    "parse_conditions",
    "parse_relation_blind_scores",
    "parse_relation_claims",
    "parse_set_selection",
    "parse_set_verification",
]
