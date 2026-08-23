from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Mapping, Sequence, cast

from experience_control.core.context import Scalar


RuleAction = Literal["combine", "prefer", "replace", "avoid", "downweight"]
RuleStatus = Literal["tentative", "validated", "retired"]
ValidationVerdict = Literal["supported", "contradicted", "inconclusive"]
ParticipantRole = Literal[
    "member", "preferred", "replaced", "alternative", "target"
]
ConditionOperator = Literal[
    "eq",
    "neq",
    "in",
    "not_in",
    "gte",
    "lte",
    "between",
    "exists",
    "semantic_match",
]
RelationType = Literal[
    "complementary", "redundant", "replacement", "conflicting", "independent"
]

RULE_ACTIONS = {"combine", "prefer", "replace", "avoid", "downweight"}
RULE_STATUSES = {"tentative", "validated", "retired"}
PARTICIPANT_ROLES = {
    "member",
    "preferred",
    "replaced",
    "alternative",
    "target",
}
CONDITION_OPERATORS = {
    "eq",
    "neq",
    "in",
    "not_in",
    "gte",
    "lte",
    "between",
    "exists",
    "semantic_match",
}
RELATION_TYPES = {
    "complementary",
    "redundant",
    "replacement",
    "conflicting",
    "independent",
}


@dataclass(frozen=True)
class RuleCondition:
    field: str
    operator: ConditionOperator
    value: Scalar | tuple[Scalar, ...]

    def __post_init__(self) -> None:
        if not self.field:
            raise ValueError("rule condition field must be non-empty")
        if self.operator not in CONDITION_OPERATORS:
            raise ValueError(f"unsupported rule condition operator: {self.operator}")
        if self.operator == "between" and (
            not isinstance(self.value, tuple) or len(self.value) != 2
        ):
            raise ValueError("between requires exactly two boundary values")

    def canonical_dict(self) -> dict[str, object]:
        value: object = list(self.value) if isinstance(self.value, tuple) else self.value
        return {"field": self.field, "operator": self.operator, "value": value}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "RuleCondition":
        raw = value.get("value")
        if isinstance(raw, list):
            raw = tuple(raw)
        return cls(
            field=str(value["field"]),
            operator=cast(ConditionOperator, value["operator"]),
            value=raw,
        )


@dataclass(frozen=True)
class RuleParticipant:
    memory_id: str
    role: ParticipantRole = "member"

    def __post_init__(self) -> None:
        if not self.memory_id:
            raise ValueError("rule participant memory_id must be non-empty")
        if self.role not in PARTICIPANT_ROLES:
            raise ValueError(f"unsupported participant role: {self.role}")

    def canonical_dict(self) -> dict[str, str]:
        return {"memory_id": self.memory_id, "role": self.role}


@dataclass(frozen=True)
class ConditionalUsageRule:
    rule_id: str
    participants: tuple[RuleParticipant, ...]
    action: RuleAction
    conditions: tuple[RuleCondition, ...]
    task_scope: tuple[str, ...]
    confidence: float
    support_count: int
    contradiction_count: int
    status: RuleStatus
    valid_from: str | None
    valid_until: str | None
    provenance_task_ids: tuple[str, ...]
    validation_ids: tuple[str, ...]
    version: int
    observation_count: int = 0
    validation_support_count: int = 0

    def __post_init__(self) -> None:
        if not self.rule_id or not self.participants:
            raise ValueError("usage rule requires an ID and at least one participant")
        participant_keys = tuple(
            (participant.memory_id, participant.role)
            for participant in self.participants
        )
        if len(set(participant_keys)) != len(participant_keys):
            raise ValueError("usage rule participants must be unique")
        if self.action not in RULE_ACTIONS or self.status not in RULE_STATUSES:
            raise ValueError("usage rule action or status is invalid")
        if not 0 <= self.confidence <= 1:
            raise ValueError("usage rule confidence must be between 0 and 1")
        if (
            self.support_count < 0
            or self.observation_count < 0
            or self.validation_support_count < 0
            or self.contradiction_count < 0
        ):
            raise ValueError("usage rule evidence counts cannot be negative")
        if self.validation_support_count == 0 and self.support_count > 0:
            # Compatibility for pre-v2 constructors and persisted payloads.
            object.__setattr__(self, "validation_support_count", self.support_count)
        elif self.support_count != self.validation_support_count:
            raise ValueError(
                "legacy support_count must mirror validation_support_count"
            )
        if self.version <= 0:
            raise ValueError("usage rule version must be positive")

    def canonical_dict(self) -> dict[str, object]:
        return {
            "rule_id": self.rule_id,
            "participants": [
                participant.canonical_dict() for participant in self.participants
            ],
            "action": self.action,
            "conditions": [condition.canonical_dict() for condition in self.conditions],
            "task_scope": list(self.task_scope),
            "confidence": self.confidence,
            "support_count": self.support_count,
            "observation_count": self.observation_count,
            "validation_support_count": self.validation_support_count,
            "contradiction_count": self.contradiction_count,
            "status": self.status,
            "valid_from": self.valid_from,
            "valid_until": self.valid_until,
            "provenance_task_ids": list(self.provenance_task_ids),
            "validation_ids": list(self.validation_ids),
            "version": self.version,
        }

    def signature_payload(self) -> dict[str, object]:
        return {
            "action": self.action,
            "participants": sorted(
                (participant.canonical_dict() for participant in self.participants),
                key=lambda item: (item["role"], item["memory_id"]),
            ),
            "conditions": sorted(
                (condition.canonical_dict() for condition in self.conditions),
                key=lambda item: json.dumps(
                    item, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ),
            ),
            "task_scope": sorted(set(self.task_scope)),
        }

    def signature(self) -> str:
        payload = json.dumps(
            self.signature_payload(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ConditionalUsageRule":
        legacy_support = int(value.get("support_count", 0))
        validation_support = int(
            value.get("validation_support_count", legacy_support)
        )
        observation_count = int(
            value.get(
                "observation_count",
                1 if value.get("provenance_task_ids") else 0,
            )
        )
        return cls(
            rule_id=str(value["rule_id"]),
            participants=tuple(
                RuleParticipant(
                    memory_id=str(item["memory_id"]),
                    role=cast(ParticipantRole, item.get("role", "member")),
                )
                for item in value.get("participants", ())
            ),
            action=cast(RuleAction, value["action"]),
            conditions=tuple(
                RuleCondition.from_dict(item)
                for item in value.get("conditions", ())
            ),
            task_scope=tuple(str(item) for item in value.get("task_scope", ())),
            confidence=float(value["confidence"]),
            support_count=validation_support,
            contradiction_count=int(value.get("contradiction_count", 0)),
            status=cast(RuleStatus, value["status"]),
            valid_from=value.get("valid_from"),
            valid_until=value.get("valid_until"),
            provenance_task_ids=tuple(
                str(item) for item in value.get("provenance_task_ids", ())
            ),
            validation_ids=tuple(
                str(item) for item in value.get("validation_ids", ())
            ),
            version=int(value["version"]),
            observation_count=observation_count,
            validation_support_count=validation_support,
        )


@dataclass(frozen=True)
class RuleText:
    rule_id: str
    locale: Literal["zh-CN", "en-US"]
    note: str


@dataclass(frozen=True)
class RuleMatch:
    rule: ConditionalUsageRule
    match_score: float
    matched_conditions: tuple[RuleCondition, ...]
    mismatched_conditions: tuple[RuleCondition, ...]


@dataclass(frozen=True)
class RelationClaim:
    participant_memory_ids: tuple[str, ...]
    relation_type: RelationType
    context_conditions: tuple[RuleCondition, ...]
    confidence: float
    rationale: str

    def __post_init__(self) -> None:
        if len(set(self.participant_memory_ids)) < 2:
            raise ValueError("relation claims require at least two distinct memories")
        if self.relation_type not in RELATION_TYPES:
            raise ValueError(f"unsupported relation type: {self.relation_type}")
        if not 0 <= self.confidence <= 1 or not self.rationale:
            raise ValueError("relation claim confidence or rationale is invalid")


@dataclass(frozen=True)
class SetSelectionResult:
    selected_memory_ids: tuple[str, ...]
    sufficiency: Literal["sufficient", "insufficient", "uncertain"]
    confidence: float
    relation_claims: tuple[RelationClaim, ...]
    matched_rule_ids: tuple[str, ...]
    missing_information: tuple[str, ...]
    recommend_verification: bool
    verification_reason: str
    raw_markdown: str
    unique_contributions: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class SetVerificationResult:
    conclusion: Literal["keep", "revise"]
    selected_memory_ids: tuple[str, ...]
    removed_memory_ids: tuple[str, ...]
    added_memory_ids: tuple[str, ...]
    replacement_pairs: tuple[tuple[str, str], ...]
    relation_claims: tuple[RelationClaim, ...]
    sufficiency: Literal["sufficient", "insufficient", "uncertain"]
    confidence: float
    missing_information: tuple[str, ...]
    raw_markdown: str


@dataclass(frozen=True)
class MemberAttribution:
    memory_id: str
    label: Literal["helpful", "no_clear_effect", "misleading"]
    confidence: Literal["high", "medium", "low"]
    evidence_sufficient: bool
    rationale: str
    applicable_context: tuple[RuleCondition, ...]
    inapplicable_context: tuple[RuleCondition, ...]
    usage_guidance: str


@dataclass(frozen=True)
class RelationAttribution:
    participant_memory_ids: tuple[str, ...]
    relation_type: Literal[
        "complementary", "redundant", "replacement", "conflicting"
    ]
    assessment: Literal[
        "likely_supported", "insufficient_evidence", "likely_unsupported"
    ]
    confidence: Literal["high", "medium", "low"]
    rationale: str
    applicable_context: tuple[RuleCondition, ...]
    requested_validation: Literal[
        "deletion", "addition", "replacement", "combination", "none"
    ]


@dataclass(frozen=True)
class SetContributionReview:
    member_attributions: tuple[MemberAttribution, ...]
    relation_attributions: tuple[RelationAttribution, ...]
    proposed_rules: tuple[ConditionalUsageRule, ...]
    raw_markdown: str
    raw_attempts: tuple[str, ...] = ()
    prompt_version: str = "contextual-set-contribution-review-v1"

    @property
    def model_call_count(self) -> int:
        return len(self.raw_attempts)

    def canonical_dict(self) -> dict[str, object]:
        return {
            "member_attributions": [asdict(item) for item in self.member_attributions],
            "relation_attributions": [
                asdict(item) for item in self.relation_attributions
            ],
            "proposed_rules": [rule.canonical_dict() for rule in self.proposed_rules],
            "raw_markdown": self.raw_markdown,
            "raw_attempts": list(self.raw_attempts),
            "prompt_version": self.prompt_version,
            "model_call_count": self.model_call_count,
        }


@dataclass(frozen=True)
class ValidationEvidence:
    validation_id: str
    validation_type: Literal[
        "deletion", "addition", "replacement", "combination"
    ]
    task_id: str
    participant_memory_ids: tuple[str, ...]
    context_hash: str
    verdict: ValidationVerdict
    metric_changes: Mapping[str, float]
    reader_cache_keys: tuple[str, ...]
    judge_cache_keys: tuple[str, ...]
    judge_before: bool | None = None
    judge_after: bool | None = None
    f1_before: float | None = None
    f1_after: float | None = None
    evidence_hit_before: float | None = None
    evidence_hit_after: float | None = None
    rationale: str = ""
    context_state: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.verdict not in {"supported", "contradicted", "inconclusive"}:
            raise ValueError(f"unsupported validation verdict: {self.verdict}")

    @property
    def supported(self) -> bool | None:
        if self.verdict == "inconclusive":
            return None
        return self.verdict == "supported"

    def canonical_dict(self) -> dict[str, object]:
        return {
            **asdict(self),
            "metric_changes": {
                key: float(self.metric_changes[key])
                for key in sorted(self.metric_changes)
            },
        }


@dataclass(frozen=True)
class RuleUpdateResult:
    written_rules: tuple[ConditionalUsageRule, ...]
    retired_rule_ids: tuple[str, ...]
    skipped_rule_ids: tuple[str, ...]
    validation_ids: tuple[str, ...]


def canonical_rule_hash(rules: Sequence[ConditionalUsageRule]) -> str:
    payload = [rule.canonical_dict() for rule in rules]
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


__all__ = [
    "CONDITION_OPERATORS",
    "PARTICIPANT_ROLES",
    "RELATION_TYPES",
    "RULE_ACTIONS",
    "RULE_STATUSES",
    "ConditionalUsageRule",
    "MemberAttribution",
    "RelationAttribution",
    "RelationClaim",
    "RuleCondition",
    "RuleMatch",
    "RuleParticipant",
    "RuleText",
    "RuleUpdateResult",
    "ValidationVerdict",
    "SetContributionReview",
    "SetSelectionResult",
    "SetVerificationResult",
    "ValidationEvidence",
    "canonical_rule_hash",
]
