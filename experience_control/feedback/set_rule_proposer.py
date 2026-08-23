from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Sequence

from experience_control.core.usage_rules import (
    ConditionalUsageRule,
    RuleText,
    SetContributionReview,
)
from experience_control.feedback.leakage_sanitizer import LeakageSanitizer


@dataclass(frozen=True)
class RuleProposalBundle:
    rules: tuple[ConditionalUsageRule, ...]
    texts: dict[str, tuple[RuleText, ...]]


class SetRuleProposer:
    """Validate and normalize reviewer proposals without another model call."""

    def __init__(self, *, max_rules: int = 3):
        if max_rules <= 0:
            raise ValueError("max_rules must be positive")
        self.max_rules = max_rules
        self.sanitizer = LeakageSanitizer()

    def propose(
        self,
        review: SetContributionReview,
        *,
        task_id: str,
        selected_memory_ids: Sequence[str],
        locale: str,
        forbidden_texts: Iterable[str],
    ) -> RuleProposalBundle:
        allowed = set(selected_memory_ids)
        if len(review.proposed_rules) > self.max_rules:
            raise ValueError("review proposed more rules than the fixed limit")
        narrative = [
            value
            for item in review.member_attributions
            for value in (item.rationale, item.usage_guidance)
        ] + [item.rationale for item in review.relation_attributions]
        narrative.extend(
            value
            for rule in review.proposed_rules
            for value in (
                *rule.task_scope,
                *(condition.field for condition in rule.conditions),
                *(str(condition.value) for condition in rule.conditions),
            )
        )
        self.sanitizer.validate(narrative, forbidden_texts=forbidden_texts)
        guidance = {
            item.memory_id: item.usage_guidance
            for item in review.member_attributions
        }
        rules = []
        texts: dict[str, tuple[RuleText, ...]] = {}
        signatures = set()
        for proposal in review.proposed_rules:
            participant_ids = {
                participant.memory_id for participant in proposal.participants
            }
            if not participant_ids or not participant_ids.issubset(allowed):
                raise ValueError("rule proposal references an unselected memory")
            if proposal.status != "tentative":
                raise ValueError("reviewer proposals must be tentative")
            if not proposal.conditions and not proposal.task_scope:
                raise ValueError("usage rules must be task- or environment-conditional")
            if proposal.action == "combine" and len(participant_ids) < 2:
                raise ValueError("combine rules require at least two members")
            normalized = replace(
                proposal,
                rule_id="pending",
                support_count=0,
                observation_count=1,
                validation_support_count=0,
                contradiction_count=0,
                status="tentative",
                provenance_task_ids=(task_id,),
                validation_ids=(),
                version=1,
            )
            signature = normalized.signature()
            if signature in signatures:
                continue
            signatures.add(signature)
            normalized = replace(
                normalized,
                rule_id=f"rule-{task_id}-{signature[:12]}",
            )
            rules.append(normalized)
            note = " ".join(
                guidance[memory_id]
                for memory_id in sorted(participant_ids)
                if guidance.get(memory_id)
            )
            texts[normalized.rule_id] = (
                RuleText(normalized.rule_id, locale, note),
            ) if note else ()
        return RuleProposalBundle(tuple(rules), texts)


__all__ = ["RuleProposalBundle", "SetRuleProposer"]
