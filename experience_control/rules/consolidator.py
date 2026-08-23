from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Mapping, Sequence

from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    RuleText,
    RuleUpdateResult,
    ValidationEvidence,
)
from experience_control.rules.store import UsageRuleStore


class RuleConsolidator:
    def __init__(
        self,
        store: UsageRuleStore,
        *,
        max_persisted_rules_per_task: int = 3,
        max_active_rules_per_memory: int = 20,
        retire_after_contradictions: int = 2,
    ):
        self.store = store
        self.max_persisted_rules_per_task = max_persisted_rules_per_task
        self.max_active_rules_per_memory = max_active_rules_per_memory
        self.retire_after_contradictions = retire_after_contradictions

    def consolidate(
        self,
        proposals: Sequence[ConditionalUsageRule],
        *,
        task_id: str,
        texts: Mapping[str, Sequence[RuleText]] | None = None,
        evidence: Sequence[ValidationEvidence] = (),
    ) -> RuleUpdateResult:
        if len(proposals) > self.max_persisted_rules_per_task:
            proposals = proposals[: self.max_persisted_rules_per_task]
        latest = self.store.latest_rules(include_retired=True)
        by_signature = {rule.signature(): rule for rule in latest}
        written = []
        retired = []
        skipped = []
        validation_ids = []
        for proposal in proposals:
            previous = by_signature.get(proposal.signature())
            relevant = tuple(
                item
                for item in evidence
                if self._evidence_matches_rule(proposal, item)
            )
            support = sum(item.verdict == "supported" for item in relevant)
            contradictions = sum(item.verdict == "contradicted" for item in relevant)
            if previous is None and any(
                self.store.active_count(participant.memory_id)
                >= self.max_active_rules_per_memory
                for participant in proposal.participants
            ):
                skipped.append(proposal.rule_id)
                continue
            base = previous or proposal
            status = base.status
            if support and status != "retired":
                status = "validated"
            contradiction_count = base.contradiction_count + contradictions
            if (
                contradiction_count >= self.retire_after_contradictions
                or self._is_expired(base)
            ):
                status = "retired"
            validation_support_count = base.validation_support_count + support
            observation_count = (
                base.observation_count + 1
                if previous
                else max(1, base.observation_count)
            )
            confidence = min(
                1.0,
                max(0.0, base.confidence + 0.1 * support - 0.15 * contradictions),
            )
            rule = replace(
                base,
                rule_id=base.rule_id,
                confidence=confidence,
                support_count=validation_support_count,
                observation_count=observation_count,
                validation_support_count=validation_support_count,
                contradiction_count=contradiction_count,
                status=status,
                provenance_task_ids=tuple(
                    dict.fromkeys((*base.provenance_task_ids, task_id))
                ),
                validation_ids=tuple(
                    dict.fromkeys(
                        (*base.validation_ids, *(item.validation_id for item in relevant))
                    )
                ),
                version=(base.version + 1 if previous else base.version),
            )
            rule_texts = tuple((texts or {}).get(proposal.rule_id, ()))
            if previous:
                rule_texts = rule_texts or self.store.texts(
                    previous.rule_id, previous.version
                )
            self.store.append_rule(rule, texts=rule_texts)
            for item in relevant:
                self.store.append_evidence(rule, item)
                validation_ids.append(item.validation_id)
            written.append(rule)
            if status == "retired":
                retired.append(rule.rule_id)
            by_signature[rule.signature()] = rule
        return RuleUpdateResult(
            written_rules=tuple(written),
            retired_rule_ids=tuple(retired),
            skipped_rule_ids=tuple(skipped),
            validation_ids=tuple(dict.fromkeys(validation_ids)),
        )

    @staticmethod
    def _is_expired(rule: ConditionalUsageRule) -> bool:
        if not rule.valid_until:
            return False
        try:
            return date.fromisoformat(rule.valid_until[:10].replace("/", "-")) < date.today()
        except ValueError:
            return False

    @staticmethod
    def _evidence_matches_rule(
        rule: ConditionalUsageRule, evidence: ValidationEvidence
    ) -> bool:
        expected_types = {
            "combine": {"combination"},
            "replace": {"replacement"},
            "prefer": {"deletion", "replacement"},
            "avoid": {"deletion", "addition"},
            "downweight": {"deletion", "addition"},
        }[rule.action]
        participant_ids = {
            participant.memory_id for participant in rule.participants
        }
        return (
            evidence.validation_type in expected_types
            and set(evidence.participant_memory_ids) == participant_ids
        )


__all__ = ["RuleConsolidator"]
