from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Sequence

from experience_control.audit.relation_intervention_validator import (
    InterventionPlan,
    InterventionVariant,
)
from experience_control.core.models import CandidatePool
from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    RelationClaim,
    RuleParticipant,
)


@dataclass(frozen=True)
class RuleValidationPlan:
    rule: ConditionalUsageRule
    priority: int
    intervention: InterventionPlan

    def to_dict(self) -> dict[str, object]:
        return {
            "rule": self.rule.canonical_dict(),
            "priority": self.priority,
            "intervention": self.intervention.to_dict(),
        }


def _plan_id(task_id: str, rule_id: str) -> str:
    digest = hashlib.sha256(f"{task_id}|{rule_id}".encode("utf-8")).hexdigest()
    return f"rule-validation-{digest[:16]}"


def _memory_id(
    participants: Sequence[RuleParticipant],
    role: str,
) -> str | None:
    return next(
        (participant.memory_id for participant in participants if participant.role == role),
        None,
    )


class RuleValidationOrchestrator:
    """Choose one key proposed rule and at most three unique interventions."""

    def __init__(self, *, max_intervention_sets: int = 3):
        if max_intervention_sets <= 0:
            raise ValueError("max_intervention_sets must be positive")
        self.max_intervention_sets = max_intervention_sets

    def plan(
        self,
        *,
        task_id: str,
        pool: CandidatePool,
        selected_memory_ids: Sequence[str],
        proposed_rules: Sequence[ConditionalUsageRule],
        selection_relation_claims: Sequence[RelationClaim] = (),
    ) -> RuleValidationPlan | None:
        selected = tuple(dict.fromkeys(selected_memory_ids))
        allowed = {bundle.memory_id for bundle in pool.candidates}
        if not set(selected).issubset(allowed):
            raise ValueError("selected memories must belong to the frozen pool")
        aligned_combinations = {
            frozenset(claim.participant_memory_ids)
            for claim in selection_relation_claims
            if claim.relation_type == "complementary"
        }
        ranked: list[tuple[int, int, ConditionalUsageRule]] = []
        for index, rule in enumerate(proposed_rules):
            participants = frozenset(
                participant.memory_id for participant in rule.participants
            )
            if not participants.issubset(allowed):
                continue
            if rule.action == "combine" and participants in aligned_combinations:
                priority = 1
            elif rule.action in {"replace", "avoid"}:
                priority = 2
            elif rule.action in {"prefer", "downweight"}:
                priority = 3
            else:
                continue
            ranked.append((priority, index, rule))
        for priority, _, rule in sorted(ranked, key=lambda item: (item[0], item[1])):
            intervention = self._build_intervention(task_id, rule, selected)
            if intervention is not None:
                return RuleValidationPlan(rule, priority, intervention)
        return None

    def _build_intervention(
        self,
        task_id: str,
        rule: ConditionalUsageRule,
        selected: tuple[str, ...],
    ) -> InterventionPlan | None:
        participant_ids = tuple(
            dict.fromkeys(participant.memory_id for participant in rule.participants)
        )
        relation_type: str | None
        validation_type: str
        expected_effect: str
        variants: tuple[InterventionVariant, ...]
        if rule.action == "combine":
            if not set(participant_ids).issubset(selected) or len(participant_ids) < 2:
                return None
            validation_type = "combination"
            relation_type = "complementary"
            expected_effect = "likely_supported"
            variants = tuple(
                InterventionVariant(
                    f"without:{memory_id}",
                    tuple(value for value in selected if value != memory_id),
                )
                for memory_id in participant_ids
            )
        elif rule.action in {"replace", "prefer"}:
            if rule.action == "replace":
                source = _memory_id(rule.participants, "replaced")
                target = _memory_id(rule.participants, "alternative")
            else:
                source = _memory_id(rule.participants, "alternative")
                target = _memory_id(rule.participants, "preferred")
            if source is None or target is None or source not in selected:
                return None
            background = tuple(
                value for value in selected if value not in {source, target}
            )
            validation_type = "replacement"
            relation_type = "replacement"
            expected_effect = "likely_supported"
            variants = (
                InterventionVariant("with_source", (*background, source)),
                InterventionVariant("with_replacement", (*background, target)),
            )
        else:
            target = _memory_id(rule.participants, "target") or participant_ids[0]
            if target not in selected:
                return None
            validation_type = "deletion"
            relation_type = "conflicting"
            expected_effect = "likely_supported"
            variants = (
                InterventionVariant(
                    f"without:{target}",
                    tuple(value for value in selected if value != target),
                ),
            )
        unique: dict[tuple[str, ...], InterventionVariant] = {}
        for variant in variants:
            unique.setdefault(variant.active_memory_ids, variant)
        bounded = tuple(unique.values())[: self.max_intervention_sets]
        if not bounded:
            return None
        return InterventionPlan(
            plan_id=_plan_id(task_id, rule.rule_id),
            validation_type=validation_type,
            participant_memory_ids=participant_ids,
            variants=bounded,
            expected_effect=expected_effect,
            relation_type=relation_type,
        )


__all__ = ["RuleValidationOrchestrator", "RuleValidationPlan"]
