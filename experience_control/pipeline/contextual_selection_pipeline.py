from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Mapping, Sequence

from experience_control.core.context import ContextState
from experience_control.core.feature_flags import MethodFeatures
from experience_control.core.models import CandidatePool, MemoryBundle, OnlineTask
from experience_control.core.usage_rules import ConditionalUsageRule, RuleMatch
from experience_control.rules.matcher import MATCHER_VERSION, RuleMatcher
from experience_control.selection.contextual_set_selector import (
    ContextualSetSelectionRun,
    ContextualSetSelector,
)
from experience_control.selection.contextual_set_verifier import (
    ContextualSetVerificationRun,
    ContextualSetVerifier,
)


PREPARATION_VERSION = "contextual-candidate-preparation-v1"


@dataclass(frozen=True)
class CandidatePreparationResult:
    context: ContextState
    candidate_pool: CandidatePool
    matched_rules: tuple[RuleMatch, ...]
    expanded_memory_ids: tuple[str, ...]
    retrieval_trace: Mapping[str, object]
    preparation_version: str = PREPARATION_VERSION
    matcher_version: str = MATCHER_VERSION


@dataclass(frozen=True)
class ContextualSelectionPipelineResult:
    preparation: CandidatePreparationResult
    selection: ContextualSetSelectionRun
    verification: ContextualSetVerificationRun
    final_bundles: tuple[MemoryBundle, ...]


def _rule_delta(rule: ConditionalUsageRule, memory_id: str, step: float) -> float:
    participant = next(
        (value for value in rule.participants if value.memory_id == memory_id), None
    )
    if participant is None:
        return 0.0
    if rule.action == "prefer":
        return step if participant.role in {"preferred", "member"} else 0.0
    if rule.action == "replace":
        if participant.role in {"preferred", "alternative"}:
            return step
        if participant.role in {"replaced", "target"}:
            return -step
    if rule.action in {"avoid", "downweight"}:
        return -step
    return 0.0


class ContextualSelectionPipeline:
    def __init__(
        self,
        selector: ContextualSetSelector,
        verifier: ContextualSetVerifier,
        *,
        matcher: RuleMatcher | None = None,
        candidate_k: int = 12,
        priority_step: float = 0.0001,
        relation_expansion_window: int = 50,
        max_relation_expansion_candidates: int = 4,
    ):
        self.selector = selector
        self.verifier = verifier
        self.matcher = matcher or RuleMatcher(max_matches=8)
        self.candidate_k = candidate_k
        self.priority_step = priority_step
        self.relation_expansion_window = relation_expansion_window
        self.max_relation_expansion_candidates = max_relation_expansion_candidates

    def prepare(
        self,
        context: ContextState,
        pool: CandidatePool,
        rules: Sequence[ConditionalUsageRule],
        *,
        features: MethodFeatures,
        ranked_candidates: Sequence[MemoryBundle] = (),
        retrieval_trace: Mapping[str, object] | None = None,
    ) -> CandidatePreparationResult:
        effective_context = context
        if not features.use_context_state:
            effective_context = replace(
                effective_context,
                task_intent="unspecified",
                target_entities=(),
                constraints={"question_time": effective_context.temporal_anchor},
                environment_features={},
                agent_features={},
            )
        if not features.use_temporal_anchor:
            effective_context = replace(
                effective_context,
                temporal_anchor=None,
                constraints={
                    key: value
                    for key, value in effective_context.constraints.items()
                    if key not in {"question_time", "temporal_reasoning_required"}
                },
            )
        matches = self.matcher.match(effective_context, rules, features=features)
        executable = tuple(
            match.rule for match in matches if match.rule.status == "validated"
        )
        enriched = []
        for index, bundle in enumerate(pool.candidates):
            delta = sum(
                _rule_delta(rule, bundle.memory_id, self.priority_step)
                for rule in executable
            )
            base = float(bundle.retrieval_scores.get("rrf", 0.0))
            matched_ids = tuple(
                rule.rule_id
                for rule in executable
                if any(
                    participant.memory_id == bundle.memory_id
                    for participant in rule.participants
                )
            )
            enriched.append(
                (
                    index,
                    replace(
                        bundle,
                        retrieval_scores={
                            **bundle.retrieval_scores,
                            "rule_priority_delta": delta,
                            "rule_adjusted_rrf": base + delta,
                        },
                        metadata={
                            **bundle.metadata,
                            "matched_usage_rule_ids": matched_ids,
                        },
                    ),
                )
            )
        enriched.sort(
            key=lambda item: (
                -float(item[1].retrieval_scores["rule_adjusted_rrf"]),
                item[0],
            )
        )
        selected = [bundle for _, bundle in enriched[: self.candidate_k]]
        if features.permute_candidate_order:
            selected.reverse()
        selected_ids = {bundle.memory_id for bundle in selected}
        expanded = []
        if features.allow_relation_expansion:
            expansion_by_id = {
                bundle.memory_id: bundle
                for bundle in tuple(ranked_candidates)[: self.relation_expansion_window]
            }
            for rule in executable:
                if rule.action != "combine":
                    continue
                participant_ids = [
                    participant.memory_id for participant in rule.participants
                ]
                if not selected_ids.intersection(participant_ids):
                    continue
                for memory_id in participant_ids:
                    if (
                        memory_id not in selected_ids
                        and memory_id in expansion_by_id
                        and len(expanded) < self.max_relation_expansion_candidates
                    ):
                        expanded.append(memory_id)
                        selected_ids.add(memory_id)
            for memory_id in expanded:
                if len(selected) >= self.candidate_k:
                    selected.pop()
                source = expansion_by_id[memory_id]
                selected.append(
                    replace(
                        source,
                        metadata={
                            **source.metadata,
                            "expanded_by_validated_rule": True,
                        },
                    )
                )
        adjusted = CandidatePool(
            task_id=pool.task_id,
            candidates=tuple(selected),
            candidate_k=self.candidate_k,
            retrieval_policy=f"{pool.retrieval_policy}+usage-rules-v1",
            source_commit=pool.source_commit,
        )
        return CandidatePreparationResult(
            context=effective_context,
            candidate_pool=adjusted,
            matched_rules=matches,
            expanded_memory_ids=tuple(expanded),
            retrieval_trace=dict(retrieval_trace or {}),
        )

    def run(
        self,
        task: OnlineTask,
        preparation: CandidatePreparationResult,
        *,
        features: MethodFeatures,
        max_selected_memories: int = 4,
        max_selected_tokens: int = 2048,
        max_relation_claims: int = 4,
    ) -> ContextualSelectionPipelineResult:
        selection = self.selector.select(
            task,
            preparation.context,
            preparation.candidate_pool,
            preparation.matched_rules,
            max_selected_memories=max_selected_memories,
            max_selected_tokens=max_selected_tokens,
            max_relation_claims=(max_relation_claims if features.expose_relation_claims else 0),
            require_minimal_set=features.enforce_minimal_set,
        )
        if features.use_set_verifier:
            verification = self.verifier.verify(
                task,
                preparation.context,
                preparation.candidate_pool,
                preparation.matched_rules,
                selection,
                max_selected_memories=max_selected_memories,
                max_selected_tokens=max_selected_tokens,
                max_relation_claims=(max_relation_claims if features.expose_relation_claims else 0),
            )
        else:
            verification = self.verifier.unchanged(selection)
        return ContextualSelectionPipelineResult(
            preparation=preparation,
            selection=selection,
            verification=verification,
            final_bundles=verification.selected_bundles,
        )


__all__ = [
    "PREPARATION_VERSION",
    "CandidatePreparationResult",
    "ContextualSelectionPipeline",
    "ContextualSelectionPipelineResult",
]
