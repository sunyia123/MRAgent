from __future__ import annotations

from typing import Mapping, Sequence

from experience_control.audit.derived_labels import assess_delete_effect
from experience_control.audit.relation_intervention_validator import (
    InterventionPlan,
    InterventionVariant,
    RelationInterventionValidator,
)
from experience_control.core.context import ContextState
from experience_control.core.usage_rules import RelationAttribution, ValidationEvidence


class ContextPreservingInterventionValidator(RelationInterventionValidator):
    """Build sparse interventions that retain every non-participant memory in S."""

    @staticmethod
    def _relation_variants(
        attribution: RelationAttribution,
        selected: Sequence[str],
        participants: Sequence[str],
    ) -> tuple[InterventionVariant, ...]:
        validation = attribution.requested_validation
        selected_values = tuple(selected)
        participant_values = tuple(dict.fromkeys(participants))
        if validation in {"combination", "deletion"}:
            return tuple(
                InterventionVariant(
                    f"without:{memory_id}",
                    tuple(item for item in selected_values if item != memory_id),
                )
                for memory_id in participant_values
            )
        if validation == "replacement" and len(participant_values) >= 2:
            source, target = participant_values[:2]
            background = tuple(
                item
                for item in selected_values
                if item not in {source, target}
            )
            return (
                InterventionVariant(
                    "with_source", tuple(dict.fromkeys((*background, source)))
                ),
                InterventionVariant(
                    "with_replacement", tuple(dict.fromkeys((*background, target)))
                ),
            )
        if validation == "addition":
            return (
                InterventionVariant(
                    "with_relation_members",
                    tuple(dict.fromkeys((*selected_values, *participant_values))),
                ),
            )
        raise ValueError(f"unsupported context-preserving validation: {validation}")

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
        verdict, rationale = self._verdict(plan, baseline_metrics, variant_metrics)
        metric_changes = {
            f"{name}_{metric}_delta": float(values[metric]) - float(baseline_metrics[metric])
            for name, values in variant_metrics.items()
            for metric in ("judge", "f1", "evidence_hit")
            if (
                metric in values
                and metric in baseline_metrics
                and values[metric] is not None
                and baseline_metrics[metric] is not None
            )
        }
        judge_values = [
            bool(values["judge"])
            for values in variant_metrics.values()
            if "judge" in values
        ]
        f1_values = [
            float(values["f1"])
            for values in variant_metrics.values()
            if "f1" in values
        ]
        hit_values = [
            float(values["evidence_hit"])
            for values in variant_metrics.values()
            if values.get("evidence_hit") is not None
        ]
        return ValidationEvidence(
            validation_id=plan.plan_id,
            validation_type=plan.validation_type,
            task_id=task_id,
            participant_memory_ids=plan.participant_memory_ids,
            context_hash=context.context_hash(),
            verdict=verdict,
            metric_changes=metric_changes,
            reader_cache_keys=tuple(reader_cache_keys),
            judge_cache_keys=tuple(judge_cache_keys),
            judge_before=(
                None if "judge" not in baseline_metrics else bool(baseline_metrics["judge"])
            ),
            judge_after=judge_values[0] if len(judge_values) == 1 else None,
            f1_before=(
                None if "f1" not in baseline_metrics else float(baseline_metrics["f1"])
            ),
            f1_after=f1_values[0] if len(f1_values) == 1 else None,
            evidence_hit_before=(
                None
                if baseline_metrics.get("evidence_hit") is None
                else float(baseline_metrics["evidence_hit"])
            ),
            evidence_hit_after=hit_values[0] if len(hit_values) == 1 else None,
            rationale=rationale,
            context_state=context.canonical_dict(),
        )

    def _verdict(
        self,
        plan: InterventionPlan,
        baseline: Mapping[str, float],
        variants: Mapping[str, Mapping[str, float]],
    ) -> tuple[str, str]:
        if "judge" not in baseline or any("judge" not in value for value in variants.values()):
            return "inconclusive", "Judge results are incomplete for this intervention."
        baseline_correct = bool(baseline["judge"])
        variant_correct = {name: bool(value["judge"]) for name, value in variants.items()}
        if plan.relation_type is None and plan.validation_type == "deletion":
            if len(variant_correct) != 1 or "f1" not in baseline:
                return "inconclusive", "Member deletion lacks a single complete comparison."
            name, after_correct = next(iter(variant_correct.items()))
            if "f1" not in variants[name]:
                return "inconclusive", "Member deletion F1 is unavailable."
            observed = assess_delete_effect(
                baseline_correct=baseline_correct,
                baseline_f1=float(baseline["f1"]),
                deletion_correct=after_correct,
                deletion_f1=float(variants[name]["f1"]),
                tolerance=self.effect_threshold,
            )
            if observed.verdict == "inconclusive":
                return "inconclusive", observed.rationale
            expected = plan.expected_effect.replace("_", " ")
            return (
                "supported" if observed.label == expected else "contradicted",
                f"Observed member label is {observed.label}; predicted label is {expected}.",
            )
        if plan.validation_type == "addition":
            best = any(variant_correct.values())
            if not baseline_correct and best:
                return "supported", "Adding the declared candidate changed the result to correct."
            if baseline_correct and not best:
                return "contradicted", "Adding the declared candidate changed the result to wrong."
            return "inconclusive", "Addition did not produce a decisive Judge change."
        if plan.validation_type == "replacement":
            source = variant_correct.get("with_source")
            replacement = variant_correct.get("with_replacement")
            if source is None or replacement is None:
                return "inconclusive", "Replacement variants are incomplete."
            if replacement and not source:
                return "supported", "The replacement succeeded while the source-only context failed."
            if source and not replacement:
                return "contradicted", "The source succeeded while the proposed replacement failed."
            return "inconclusive", "Source and replacement have the same Judge outcome."
        outcomes = tuple(variant_correct.values())
        relation = plan.relation_type
        if relation == "complementary":
            if baseline_correct and outcomes and not any(outcomes):
                return "supported", "The full set succeeded and every leave-one-out variant failed."
            if baseline_correct and any(outcomes):
                return "contradicted", "At least one participant was unnecessary for correctness."
            return "inconclusive", "The full set was wrong, so complementarity is not identifiable."
        if relation == "redundant":
            if baseline_correct and any(outcomes):
                return "supported", "Correctness remained after removing at least one claimed redundant member."
            if baseline_correct and outcomes and not any(outcomes):
                return "contradicted", "Every claimed member was necessary for correctness."
            return "inconclusive", "The full set was wrong, so redundancy is not identifiable."
        if relation == "conflicting":
            if not baseline_correct and any(outcomes):
                return "supported", "Removing a claimed conflicting member restored correctness."
            if baseline_correct and outcomes and not any(outcomes):
                return "contradicted", "Removing the claimed member damaged a correct result."
            return "inconclusive", "Conflict removal did not produce a decisive improvement."
        return "inconclusive", "The relation type has no decisive intervention semantics."


__all__ = ["ContextPreservingInterventionValidator"]
