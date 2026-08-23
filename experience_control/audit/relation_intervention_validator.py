from __future__ import annotations

import hashlib
import itertools
from dataclasses import dataclass
from typing import Mapping, Sequence

from experience_control.core.context import ContextState
from experience_control.core.models import CandidatePool
from experience_control.core.usage_rules import (
    MemberAttribution,
    RelationAttribution,
    SetContributionReview,
    ValidationEvidence,
)


@dataclass(frozen=True)
class InterventionVariant:
    name: str
    active_memory_ids: tuple[str, ...]


@dataclass(frozen=True)
class InterventionPlan:
    plan_id: str
    validation_type: str
    participant_memory_ids: tuple[str, ...]
    variants: tuple[InterventionVariant, ...]
    expected_effect: str
    relation_type: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "plan_id": self.plan_id,
            "validation_type": self.validation_type,
            "participant_memory_ids": list(self.participant_memory_ids),
            "variants": [
                {"name": variant.name, "active_memory_ids": list(variant.active_memory_ids)}
                for variant in self.variants
            ],
            "expected_effect": self.expected_effect,
            "relation_type": self.relation_type,
        }


def _plan_id(task_id: str, validation_type: str, participants: Sequence[str]) -> str:
    payload = f"{task_id}|{validation_type}|{'|'.join(participants)}"
    return f"validation-{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16]}"


class RelationInterventionValidator:
    """Create and score sparse controlled interventions without model calls."""

    def __init__(self, *, effect_threshold: float = 0.01):
        if effect_threshold < 0:
            raise ValueError("effect_threshold must be non-negative")
        self.effect_threshold = effect_threshold

    def build_plans(
        self,
        task_id: str,
        pool: CandidatePool,
        selected_memory_ids: Sequence[str],
        review: SetContributionReview,
        *,
        addition_memory_ids: Sequence[str] = (),
    ) -> tuple[InterventionPlan, ...]:
        selected = tuple(selected_memory_ids)
        allowed = {bundle.memory_id for bundle in pool.candidates}
        if not set(selected).issubset(allowed) or not set(addition_memory_ids).issubset(allowed):
            raise ValueError("intervention IDs must belong to the frozen candidate pool")
        plans = []
        for attribution in review.member_attributions:
            if attribution.memory_id not in selected or not attribution.evidence_sufficient:
                continue
            active = tuple(item for item in selected if item != attribution.memory_id)
            plans.append(
                InterventionPlan(
                    _plan_id(task_id, "deletion", (attribution.memory_id,)),
                    "deletion",
                    (attribution.memory_id,),
                    (InterventionVariant("without_member", active),),
                    attribution.label,
                )
            )
        for memory_id in addition_memory_ids:
            if memory_id in selected:
                continue
            plans.append(
                InterventionPlan(
                    _plan_id(task_id, "addition", (memory_id,)),
                    "addition",
                    (memory_id,),
                    (InterventionVariant("with_added_member", (*selected, memory_id)),),
                    "improve_or_restore",
                )
            )
        for relation in review.relation_attributions:
            if relation.requested_validation == "none":
                continue
            participants = relation.participant_memory_ids
            if not set(participants).issubset(allowed):
                raise ValueError("relation attribution references an unknown memory")
            variants = self._relation_variants(
                relation, selected, participants
            )
            plans.append(
                InterventionPlan(
                    _plan_id(task_id, relation.requested_validation, participants),
                    relation.requested_validation,
                    participants,
                    variants,
                    relation.assessment,
                    relation.relation_type,
                )
            )
        unique = {}
        for plan in plans:
            unique.setdefault(plan.plan_id, plan)
        return tuple(unique.values())

    @staticmethod
    def _relation_variants(
        attribution: RelationAttribution,
        selected: Sequence[str],
        participants: Sequence[str],
    ) -> tuple[InterventionVariant, ...]:
        validation = attribution.requested_validation
        if validation == "combination":
            variants = [
                InterventionVariant(f"member:{memory_id}", (memory_id,))
                for memory_id in participants
            ]
            if len(participants) > 2:
                variants.extend(
                    InterventionVariant(
                        "subset:" + "+".join(subset), tuple(subset)
                    )
                    for size in range(2, len(participants))
                    for subset in itertools.combinations(participants, size)
                )
            variants.append(InterventionVariant("joint", tuple(participants)))
            return tuple(variants)
        if validation == "replacement" and len(participants) >= 2:
            source, target = participants[:2]
            without_source = tuple(item for item in selected if item != source)
            replacement = tuple(dict.fromkeys((*without_source, target)))
            return (
                InterventionVariant("without_replaced", without_source),
                InterventionVariant("with_replacement", replacement),
            )
        if validation == "deletion":
            return tuple(
                InterventionVariant(
                    f"without:{memory_id}",
                    tuple(item for item in selected if item != memory_id),
                )
                for memory_id in participants
            )
        if validation == "addition":
            return (
                InterventionVariant(
                    "with_relation_members",
                    tuple(dict.fromkeys((*selected, *participants))),
                ),
            )
        raise ValueError(f"unsupported relation validation: {validation}")

    def assess(
        self,
        plan: InterventionPlan,
        *,
        task_id: str,
        context: ContextState,
        baseline_metrics: Mapping[str, float],
        variant_metrics: Mapping[str, Mapping[str, float]],
        reader_cache_keys: Sequence[str],
        judge_cache_keys: Sequence[str],
    ) -> ValidationEvidence:
        missing = {variant.name for variant in plan.variants}.difference(variant_metrics)
        if missing:
            raise ValueError(f"intervention metrics are incomplete: {sorted(missing)}")
        metric = "judge" if "judge" in baseline_metrics else "f1"
        if metric not in baseline_metrics:
            raise ValueError("baseline metrics must contain judge or f1")
        baseline = float(baseline_metrics[metric])
        values = {
            name: float(metrics[metric])
            for name, metrics in variant_metrics.items()
        }
        changes = {f"{name}_{metric}_delta": value - baseline for name, value in values.items()}
        supported = self._supported(plan, baseline, values)
        return ValidationEvidence(
            validation_id=plan.plan_id,
            validation_type=plan.validation_type,
            task_id=task_id,
            participant_memory_ids=plan.participant_memory_ids,
            context_hash=context.context_hash(),
            supported=supported,
            metric_changes=changes,
            reader_cache_keys=tuple(reader_cache_keys),
            judge_cache_keys=tuple(judge_cache_keys),
        )

    def _supported(
        self,
        plan: InterventionPlan,
        baseline: float,
        values: Mapping[str, float],
    ) -> bool:
        threshold = self.effect_threshold
        if plan.validation_type == "deletion":
            delta = next(iter(values.values())) - baseline
            if plan.expected_effect == "helpful":
                return delta < -threshold
            if plan.expected_effect == "misleading":
                return delta > threshold
            return abs(delta) <= threshold
        if plan.validation_type == "addition":
            return max(values.values()) - baseline > threshold
        if plan.validation_type == "replacement":
            return values.get("with_replacement", float("-inf")) >= baseline - threshold
        if plan.validation_type == "combination":
            joint = values.get("joint", float("-inf"))
            proper = [value for name, value in values.items() if name != "joint"]
            interaction = joint - max(proper, default=baseline)
            if plan.relation_type == "complementary":
                return interaction > threshold
            if plan.relation_type == "redundant":
                return interaction <= threshold
            if plan.relation_type == "conflicting":
                return interaction < -threshold
            return joint >= baseline - threshold
        return False


__all__ = [
    "InterventionPlan",
    "InterventionVariant",
    "RelationInterventionValidator",
]
